"""File I/O for the original RUSP engine; no additional analysis columns."""
import csv
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .formatting import cells
from .models import HEADERS, Row
from .rusp import parse_rusp, rusp_output


@dataclass(frozen=True)
class RuspResult:
    rows: list[Row]
    invalid_rows: int


def analyze_rusp_rows(rows) -> RuspResult:
    periods, invalid = parse_rusp(rows)
    return RuspResult(rusp_output(periods), invalid)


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


def export_rusp_csv(rows: list[Row], path: Path) -> None:
    """Export only the original headers and rows, without overwriting a file."""
    path = Path(path)
    created = False
    try:
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            created = True
            writer = csv.writer(stream)
            writer.writerow(HEADERS)
            writer.writerows(cells(row) for row in rows)
    except BaseException:
        if created:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        raise
