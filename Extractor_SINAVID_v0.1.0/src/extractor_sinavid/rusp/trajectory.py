"""Compatibility adapter for the original RUSP engine (Python v0.2.0).

Dates, position grouping and representative salary are produced by the original
rusp.py. Additional fields and report gaps are evidence, not new grouping rules.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import groupby, pairwise
from pathlib import Path

import pandas as pd

from . import rusp as original
from .formatting import amount, normalized
from .models import CURRENT


KEY_FIELDS = ("id_ramo", "id_ur", "institucion", "id_ur_reportada", "ur_reportada",
              "nombre_puesto", "nivel_tab_pagado")
DATE_FIELDS = ("fecha_ingreso_apf", "fecha_ingreso_institucion", "fecha_alta_ultimo_puesto")
TRAJECTORY_COLUMNS = (
    "id", *KEY_FIELDS, *DATE_FIELDS, "sueldo", "sueldo_base_tab", "compensacion_garantizada",
    "fecha_inicio", "fecha_termino", "primer_reporte", "ultimo_reporte",
    "alta_declarada_inicial", "sueldo_inicio", "quincenas", "registros", "estado", "observaciones",
)
EVENT_COLUMNS = ("id_trayectoria", "periodo_reporte", "campo", "valor_anterior", "valor_nuevo", "tipo_evento")
GAP_COLUMNS = ("inicio_sin_reporte", "termino_sin_reporte", "inicio_estimado", "termino_estimado", "quincenas", "dias")
DAY = timedelta(days=1)


@dataclass(frozen=True)
class RuspAnalysis:
    trajectory: pd.DataFrame
    events: pd.DataFrame
    gaps: pd.DataFrame


def _text(value):
    return "" if value is None or pd.isna(value) else " ".join(str(value).split())


def _header(value):
    return normalized(_text(value)).replace(" ", "_")


def _code(value):
    s = _text(value)
    return s[:-2] if s.endswith(".0") and s[:-2].isdigit() else s


def _declared_date(value):
    if not _text(value):
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(_text(value), fmt).date().isoformat()
        except ValueError:
            pass
    return _text(value)  # Preserve an unparseable declared value for review.


def _money(value):
    number = amount(value)
    return "" if number is None or not number.is_finite() else format(number, ".2f")


def _report_index(record):
    report = record.start + 15 * DAY
    return report.year * 24 + (report.month - 1) * 2 + (report.day == 16)


def _report_bounds(index):
    from calendar import monthrange
    year, remainder = divmod(index, 24)
    month, q = divmod(remainder, 2)
    month += 1
    return date(year, month, 1 if q == 0 else 16), date(year, month, 15 if q == 0 else monthrange(year, month)[1])


def _join(rows, field):
    return "; ".join(sorted({r[field] for r in rows if r[field] != ""}))


def _sum_salary_rows(rows):
    values = {format(r["record"].salary, ".2f") for r in rows if r["sueldo_base_tab"] or r["compensacion_garantizada"]}
    return "; ".join(sorted(values))


def _prepare(rows):
    rows = [tuple("" if v is None or pd.isna(v) else v for v in row) for row in rows]
    if not rows:
        raise ValueError("La primera hoja del Excel está vacía.")
    # Use the legacy header detector (first 50 rows). Salary/compensation may be
    # absent in a metadata-only export: supply empty columns, not invented money.
    candidates = [original.column_indexes(row) for row in rows[:50]]
    idx = max(range(len(candidates)), key=lambda i: sum(candidates[i][f] is not None for f in original.REQUIRED))
    header = list(rows[idx])
    if candidates[idx]["salary"] is None and "sueldo_basico" in [_header(h) for h in header]:
        header[[_header(h) for h in header].index("sueldo_basico")] = "sueldo_base_tab"
    columns = original.column_indexes(header)
    body = [list(row[:len(header)]) + [""] * max(0, len(header) - len(row)) for row in rows[idx + 1:] if any(_text(v) for v in row)]
    for field in ("salary", "compensation"):
        if columns[field] is None:
            header.append(original.RUSP_COLUMNS[field][0])
            for row in body:
                row.append("")
    columns = original.column_indexes(header)
    metadata = {_header(h): i for i, h in enumerate(header) if _header(h)}
    if len(metadata) != sum(bool(_header(h)) for h in header):
        raise ValueError("El archivo contiene encabezados duplicados.")
    return header, body, columns, metadata


def _source_records(body, columns, metadata):
    evidence = []
    for values in body:
        record = original.rusp_record(values, columns)
        if record is None:
            continue  # parse_rusp counts omissions, as in the original.
        def field(key):
            i = metadata.get(key)
            return values[i] if i is not None else ""
        def original_field(key):
            i = columns.get(key)
            return values[i] if i is not None else ""
        item = {k: _text(field(k)) for k in KEY_FIELDS}
        item.update(institucion=record.institution, nombre_puesto=record.position, ur_reportada=record.unit)
        for key in ("id_ramo", "id_ur", "id_ur_reportada", "nivel_tab_pagado"):
            item[key] = _code(field(key))
        if item["id_ramo"].isdigit():
            item["id_ramo"] = item["id_ramo"].zfill(2)
        item.update({k: _declared_date(field(k)) for k in DATE_FIELDS})
        item.update(record=record, report=_report_index(record),
                    sueldo_base_tab=_money(original_field("salary")),
                    compensacion_garantizada=_money(original_field("compensation")))
        evidence.append(item)
    return evidence


def _trace_groups(periods, evidence):
    """Mirror only the membership/order of the two legacy groupby passes.

    No dates, salaries or official output rows are recalculated here.
    """
    blocks = [list(group) for _, group in groupby(evidence, key=lambda r: (r["record"].person, r["record"].employment))]
    by_person = defaultdict(list)
    for period, block in zip(periods, blocks, strict=True):
        by_person[period.person].append((period, block))
    traced = []
    for items in by_person.values():
        ascending = sum(a[0].start < b[0].start for a, b in pairwise(items))
        descending = sum(a[0].start > b[0].start for a, b in pairwise(items))
        groups = []
        for _, group in groupby(sorted(items, key=lambda x: x[0].start), key=lambda x: x[0].employment):
            groups.append([r for _, block in group for r in block])
        traced.extend(groups if ascending > descending else reversed(groups))
    return traced


def _gap_rows(indices):
    result = []
    for a, b in pairwise(sorted(indices)):
        if b == a + 1:
            continue
        start, _ = _report_bounds(a + 1)
        _, end = _report_bounds(b - 1)
        result.append((start, end, original.fortnight_boundary(start - 15 * DAY),
                       original.fortnight_boundary(end - 15 * DAY, closing=True), b - a - 1, (end - start).days + 1))
    return result


def analyze_rusp_rows(rows) -> RuspAnalysis:
    header, body, columns, metadata = _prepare(rows)
    periods, invalid = original.parse_rusp([header, *body])
    evidence = _source_records(body, columns, metadata)
    if len({r["record"].person for r in evidence}) > 1:
        raise ValueError("El archivo contiene más de una identidad; seleccione un solo expediente RUSP.")
    official = original.rusp_output(periods)
    traced = _trace_groups(periods, evidence)
    observed = {r["report"] for r in evidence}
    trajectory, events = [], []
    for identifier, (row, members) in enumerate(zip(official, traced, strict=True), 1):
        by_report = defaultdict(list)
        for member in members:
            by_report[member["report"]].append(member)
        indices = sorted(by_report)
        first, last = indices[0], indices[-1]
        first_rows, last_rows = by_report[first], by_report[last]
        notes = [row.notes] if row.notes else []
        if invalid:
            notes.append(f"Filas omitidas por el lector original: {invalid}")
        if len(members) > len(indices):
            notes.append("MULTIPLES_REGISTROS_EN_QUINCENA")
        if len(indices) != last - first + 1:
            notes.append("HUECOS_EN_TRAMO_ORIGINAL_REVISAR")
        if not any(m["sueldo_base_tab"] or m["compensacion_garantizada"] for m in members):
            notes.append("SUELDO_NO_INFORMADO")
        for key in (*KEY_FIELDS, *DATE_FIELDS, "sueldo_base_tab", "compensacion_garantizada"):
            previous = None
            for i in indices:
                items = by_report[i]
                current = _join(items, key)
                unique = {m[key] for m in items if m[key]}
                if len(unique) > 1:
                    events.append((identifier, _report_bounds(i)[0], key, "", current, "VALORES_CONFLICTIVOS_EN_QUINCENA"))
                if previous is not None and current != previous:
                    kind = "ACTUALIZACION_FECHA_DECLARADA" if key in DATE_FIELDS else "CAMBIO_DATO_ORIGINAL"
                    if key in ("sueldo_base_tab", "compensacion_garantizada"):
                        kind = "ACTUALIZACION_SUELDO"
                    events.append((identifier, _report_bounds(i)[0], key, previous, current, kind))
                    notes.append(f"CAMBIO_{key.upper()}_CONSERVADO")
                previous = current
        if row.end == CURRENT:
            state = "VIGENCIA_SUPUESTA_POR_MODULO_ORIGINAL_NO_CONFIRMADA"
        else:
            state = "TERMINO_ESTIMADO_MODULO_ORIGINAL"
        salary = format(row.salary, ".2f") if "SUELDO_NO_INFORMADO" not in notes else ""
        # Display the last reported metadata, not the representative salary row.
        values = [_join(last_rows, k) for k in KEY_FIELDS]
        values[2], values[5] = row.employer, row.position
        trajectory.append((identifier, *values, *(_join(last_rows, k) for k in DATE_FIELDS),
                           salary, _join(last_rows, "sueldo_base_tab"), _join(last_rows, "compensacion_garantizada"),
                           row.start, row.end, _report_bounds(first)[0], _report_bounds(last)[1],
                           _join(first_rows, DATE_FIELDS[2]), _sum_salary_rows(first_rows),
                           len(indices), len(members), state, "; ".join(dict.fromkeys(notes))))
    return RuspAnalysis(pd.DataFrame(trajectory, columns=TRAJECTORY_COLUMNS, dtype=object),
                        pd.DataFrame(events, columns=EVENT_COLUMNS, dtype=object),
                        pd.DataFrame(_gap_rows(observed), columns=GAP_COLUMNS, dtype=object))


def analyze_rusp(frame: pd.DataFrame, *, offset_days: int = 15) -> RuspAnalysis:
    if offset_days != 15:
        raise ValueError("El módulo original utiliza un desfase fijo de 15 días.")
    return analyze_rusp_rows([tuple(frame.columns), *frame.itertuples(index=False, name=None)])


def load_rusp(path: Path, *, offset_days: int = 15) -> RuspAnalysis:
    if offset_days != 15:
        raise ValueError("El módulo original utiliza un desfase fijo de 15 días.")
    path = Path(path)
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            sample = stream.read(16384)
            stream.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            return analyze_rusp_rows(list(csv.reader(stream, dialect)))
    if path.suffix.lower() in (".xlsx", ".xls"):
        frame = pd.read_excel(path, dtype=object, keep_default_na=False, sheet_name=0, header=None)
        return analyze_rusp_rows(frame.itertuples(index=False, name=None))
    raise ValueError("Seleccione un archivo CSV, XLSX o XLS de RUSP.")


def export_rusp_csv(frame: pd.DataFrame, path: Path) -> None:
    if tuple(frame.columns) not in (TRAJECTORY_COLUMNS, EVENT_COLUMNS, GAP_COLUMNS):
        raise ValueError("Esquema de tabla RUSP no válido.")
    path = Path(path)
    created = False
    try:
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            created = True
            writer = csv.writer(stream)
            writer.writerow(frame.columns)
            writer.writerows(frame.itertuples(index=False, name=None))
    except BaseException:
        if created:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        raise
