"""Original RUSP output enriched only with metadata from the closing record."""
import csv
from collections import defaultdict
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import date
from itertools import groupby, pairwise
from pathlib import Path

import pandas as pd

from .formatting import cells, normalized
from .models import CURRENT, HEADERS
from .rusp import REQUIRED, column_indexes, fortnight_boundary, parse_rusp, rusp_output, rusp_record


EXTRA_HEADERS = (
    "ur_reportada", "nivel_tab_pagado", "fecha_ingreso_apf",
    "fecha_ingreso_institucion", "fecha_alta_ultimo_puesto",
)
OUTPUT_HEADERS = HEADERS + EXTRA_HEADERS


@dataclass(frozen=True)
class RuspResult:
    rows: list[tuple]
    invalid_rows: int
    source_rows: tuple = field(default=(), compare=False, repr=False)


def _metadata(value):
    return None if value is None or pd.isna(value) else value


def _source_groups(rows, periods):
    """Trace membership in the two legacy grouping passes, without changing their output."""
    candidates = [column_indexes(row) for row in rows[:50]]
    header = max(range(len(candidates)), key=lambda i: sum(candidates[i][f] is not None for f in REQUIRED))
    columns = candidates[header]
    names = [normalized(cell).replace(" ", "_") for cell in rows[header]]
    indexes = [names.index(name) if name in names else None for name in EXTRA_HEADERS]
    evidence = []
    for row in rows[header + 1:]:
        record = rusp_record(row, columns)
        if record is not None:
            values = tuple(_metadata(row[i]) if i is not None and i < len(row) else None for i in indexes)
            evidence.append((record, values))

    blocks = [list(group) for _, group in groupby(evidence, key=lambda r: (r[0].person, r[0].employment))]
    by_person = defaultdict(list)
    for period, block in zip(periods, blocks, strict=True):
        by_person[period.person].append((period, block))

    for items in by_person.values():
        ascending = sum(a[0].start < b[0].start for a, b in pairwise(items))
        descending = sum(a[0].start > b[0].start for a, b in pairwise(items))
        groups = []
        for _, group in groupby(sorted(items, key=lambda r: r[0].start), key=lambda r: r[0].employment):
            groups.append([entry for _, block in group for entry in block])
        yield from (groups if ascending > descending else reversed(groups))


def _closing_metadata(output, members):
    """Choose one source row, not individual values from different reports.

    Match the legacy adjusted end date; for an inferred end, use the latest
    report ending on or before it. For CURRENT use the latest report in the
    same episode. Equal dates use the first encountered source row.
    """
    eligible = members
    if isinstance(output.end, date):
        eligible = [entry for entry in members
                    if fortnight_boundary(entry[0].end, closing=True) <= output.end]
    elif output.end != CURRENT:
        eligible = []
    if not eligible:
        return (None,) * len(EXTRA_HEADERS)
    return max(eligible, key=lambda entry: entry[0].end)[1]


def analyze_rusp_rows(rows) -> RuspResult:
    rows = [tuple(row) for row in rows]
    periods, invalid = parse_rusp(rows)
    original = rusp_output(periods)
    members = _source_groups(rows, periods)
    enriched = [(*row, *_closing_metadata(row, group))
                for row, group in zip(original, members, strict=True)]
    return RuspResult(enriched, invalid, tuple(rows))


def load_rusp(path: Path) -> RuspResult:
    path = Path(path)
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            sample = stream.read(16384)
            stream.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            return analyze_rusp_rows(csv.reader(stream, dialect))
    if path.suffix.lower() in (".xlsx", ".xls"):
        frame = pd.read_excel(path, dtype=object, keep_default_na=False, sheet_name=0, header=None)
        return analyze_rusp_rows(frame.itertuples(index=False, name=None))
    raise ValueError("Seleccione un archivo CSV, XLSX o XLS de RUSP.")


def export_rusp_csv(rows: list[tuple], path: Path) -> None:
    """Export the original eight columns followed by the five closing fields."""
    path = Path(path)
    created = False
    try:
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            created = True
            writer = csv.writer(stream)
            writer.writerow(OUTPUT_HEADERS)
            writer.writerows(cells(row) for row in rows)
    except BaseException:
        if created:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        raise
