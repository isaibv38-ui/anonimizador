"""Reconstruct employment episodes from single-person RUSP fortnightly reports."""
from __future__ import annotations

import csv
import re
import unicodedata
from calendar import monthrange
from collections import defaultdict
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pandas as pd


KEY_FIELDS = (
    "id_ramo", "id_ur", "institucion", "id_ur_reportada", "ur_reportada",
    "nombre_puesto", "nivel_tab_pagado",
)
DATE_FIELDS = ("fecha_ingreso_apf", "fecha_ingreso_institucion", "fecha_alta_ultimo_puesto")
SALARY_FIELDS = ("sueldo_base_tab", "sueldobasetab", "sueldo_base", "sueldo_basico", "sueldo")
REQUIRED = ("anio", "mes", "quincena", *KEY_FIELDS)
TRAJECTORY_COLUMNS = (
    "id", *KEY_FIELDS, *DATE_FIELDS, "sueldo",
    "fecha_inicio", "fecha_termino", "primer_reporte", "ultimo_reporte",
    "alta_declarada_inicial", "sueldo_inicio",
    "quincenas", "registros", "estado", "observaciones",
)
EVENT_COLUMNS = ("id_trayectoria", "periodo_reporte", "campo", "valor_anterior", "valor_nuevo", "tipo_evento")
GAP_COLUMNS = ("inicio_sin_reporte", "termino_sin_reporte", "inicio_estimado", "termino_estimado", "quincenas", "dias")
DAY = timedelta(days=1)


@dataclass(frozen=True)
class RuspAnalysis:
    trajectory: pd.DataFrame
    events: pd.DataFrame
    gaps: pd.DataFrame


def _text(value) -> str:
    return "" if value is None or pd.isna(value) else " ".join(str(value).split())


def _norm(value) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", _text(value).casefold())
                   if not unicodedata.combining(c))


def _header(value) -> str:
    return _norm(value).replace(" ", "_")


def _code(value) -> str:
    text = _text(value)
    return text[:-2] if text.endswith(".0") and text[:-2].isdigit() else text


def _integer(value, name) -> int:
    text = _code(value)
    if not text.isdigit():
        raise ValueError(f"{name} debe ser un entero.")
    return int(text)


def _date(value) -> date | None:
    if not _text(value):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for pattern in ("%d/%m/%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(_text(value), pattern).date()
        except ValueError:
            pass
    raise ValueError("Fecha declarada inválida; use DD/MM/AAAA o AAAA-MM-DD.")


def _salary(raw) -> Decimal | None:
    """Prefer the explicit basic/tabular salary; missing values stay missing."""
    for field in SALARY_FIELDS:
        text = _text(raw.get(field))
        if not text:
            continue
        text = text.removeprefix("$").strip()
        if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?", text):
            raise ValueError("Sueldo básico inválido; use un número no negativo.")
        return Decimal(text.replace(",", ""))
    return None


def _salary_values(rows):
    return tuple(sorted({r["sueldo"] for r in rows if r["sueldo"] is not None}))


def _salary_text(values):
    return "; ".join(format(v, f".{max(2, -v.as_tuple().exponent)}f") for v in values)


def fortnight_bounds(year: int, month: int, fortnight: int, offset_days: int = 15) -> tuple[date, date]:
    """Q1: 1-15; Q2: 16-month end. Original RUSP rule shifts both by -15 days."""
    if not 1900 <= year <= 9998 or not 1 <= month <= 12 or fortnight not in (1, 2):
        raise ValueError("Año, mes o quincena fuera de rango.")
    if type(offset_days) is not int or not 0 <= offset_days <= 31:
        raise ValueError("El desfase debe ser un entero entre 0 y 31 días.")
    start = date(year, month, 1 if fortnight == 1 else 16)
    end = date(year, month, 15 if fortnight == 1 else monthrange(year, month)[1])
    shift = timedelta(days=offset_days)
    return start - shift, end - shift


def _index(year, month, fortnight):
    return year * 24 + (month - 1) * 2 + fortnight - 1


def _bounds(index, offset):
    year, remainder = divmod(index, 24)
    month, q = divmod(remainder, 2)
    return fortnight_bounds(year, month + 1, q + 1, offset)


def _date_values(rows, field):
    return tuple(sorted({r[field] for r in rows if r[field] is not None}))


def _dates_text(values):
    return "; ".join(v.isoformat() for v in values)


def _unique_person(frame):
    for field in ("rfc", "curp"):
        if field in frame:
            values = {_norm(v) for v in frame[field] if _text(v)}
            if len(values) > 1:
                raise ValueError("El archivo contiene más de una persona; filtre un solo expediente RUSP.")


def analyze_rusp(frame: pd.DataFrame, *, offset_days: int = 15) -> RuspAnalysis:
    """Group identical employment keys in consecutive reporting fortnights.

    Only reporting evidence defines estimated dates. Declared dates are separate;
    a changed last-position date alone never splits a continuous employment.
    Parallel keys are retained. One input file must represent a single person.
    """
    fortnight_bounds(2000, 1, 1, offset_days)
    source = frame.copy()
    source.columns = [_header(c) for c in source.columns]
    if source.columns.duplicated().any():
        raise ValueError("El archivo contiene encabezados duplicados.")
    missing = set(REQUIRED) - set(source.columns)
    if missing:
        raise ValueError("Faltan columnas RUSP: " + ", ".join(sorted(missing)))
    _unique_person(source)
    groups = defaultdict(lambda: defaultdict(list))
    observed = set()
    for row_number, raw in enumerate(source.to_dict("records"), 2):
        if not any(_text(v) for v in raw.values()):
            continue
        try:
            year, month, q = (_integer(raw[k], k) for k in REQUIRED[:3])
            fortnight_bounds(year, month, q, offset_days)
            row = {k: _text(raw[k]) for k in KEY_FIELDS}
            for k in ("id_ramo", "id_ur", "id_ur_reportada", "nivel_tab_pagado"):
                row[k] = _code(raw[k])
            if row["id_ramo"].isdigit():
                row["id_ramo"] = row["id_ramo"].zfill(2)
            if not all(row[k] for k in ("institucion", "nombre_puesto", "nivel_tab_pagado")):
                raise ValueError("Institución, puesto y nivel son obligatorios.")
            row.update({k: _date(raw.get(k)) for k in DATE_FIELDS})
            row["sueldo"] = _salary(raw)
        except ValueError as exc:
            raise ValueError(f"Fila {row_number}: {exc}") from exc
        index = _index(year, month, q)
        key = tuple(_norm(row[k]) for k in KEY_FIELDS)
        groups[key][index].append(row)
        observed.add(index)

    episodes = []
    for key, by_period in groups.items():
        run = []
        for index in sorted(by_period):
            if run and index != run[-1] + 1:
                episodes.append((key, run, by_period))
                run = []
            run.append(index)
        if run:
            episodes.append((key, run, by_period))
    episodes.sort(key=lambda e: (e[0][2], e[0][:2], e[1][0], e[0]))
    trajectory, events = [], []
    latest = max(observed, default=None)
    for number, (_, run, by_period) in enumerate(episodes, 1):
        first, last = run[0], run[-1]
        first_rows, last_rows = by_period[first], by_period[last]
        all_rows = [row for i in run for row in by_period[i]]
        notes = []
        previous = {}
        for i in run:
            for field in DATE_FIELDS:
                current = _date_values(by_period[i], field)
                if len(current) > 1:
                    events.append((number, _bounds(i, 0)[0], field, "", _dates_text(current), "VALORES_CONFLICTIVOS_EN_QUINCENA"))
                    notes.append("FECHAS_DECLARADAS_CONFLICTIVAS")
                if field in previous and previous[field] != current:
                    events.append((number, _bounds(i, 0)[0], field, _dates_text(previous[field]), _dates_text(current), "ACTUALIZACION_FECHA_DECLARADA"))
                    notes.append("FECHA_DECLARADA_MODIFICADA")
                previous[field] = current
            salary = _salary_values(by_period[i])
            if len(salary) > 1:
                events.append((number, _bounds(i, 0)[0], "sueldo", "", _salary_text(salary), "SUELDOS_CONFLICTIVOS_EN_QUINCENA"))
                notes.append("SUELDOS_CONFLICTIVOS_EN_QUINCENA")
            if "sueldo" in previous and previous["sueldo"] != salary:
                events.append((number, _bounds(i, 0)[0], "sueldo", _salary_text(previous["sueldo"]), _salary_text(salary), "ACTUALIZACION_SUELDO"))
                notes.append("SUELDO_MODIFICADO")
            previous["sueldo"] = salary
        if not any(r["sueldo"] is not None for r in all_rows):
            notes.append("SUELDO_NO_INFORMADO")
        if len(all_rows) > len(run):
            notes.append("MULTIPLES_REGISTROS_EN_QUINCENA")
        if not all(first_rows[0][k] for k in ("id_ramo", "id_ur", "id_ur_reportada")):
            notes.append("IDENTIFICADOR_INSTITUCIONAL_INCOMPLETO")
        trajectory.append((number, *(last_rows[0][k] for k in KEY_FIELDS),
                           *(_dates_text(_date_values(last_rows, k)) for k in DATE_FIELDS),
                           _salary_text(_salary_values(last_rows)),
                           _bounds(first, offset_days)[0], _bounds(last, offset_days)[1],
                           _bounds(first, 0)[0], _bounds(last, 0)[1],
                           _dates_text(_date_values(first_rows, DATE_FIELDS[2])),
                           _salary_text(_salary_values(first_rows)),
                           len(run), len(all_rows),
                           "ULTIMO_REPORTADO_VIGENCIA_NO_CONFIRMADA" if last == latest else "TERMINO_NO_CONFIRMADO",
                           "; ".join(sorted(set(notes)))))
    gaps = []
    ordered = sorted(observed)
    for previous, current in zip(ordered, ordered[1:]):
        if current > previous + 1:
            first, last = previous + 1, current - 1
            start, end = _bounds(first, 0)[0], _bounds(last, 0)[1]
            gaps.append((start, end, _bounds(first, offset_days)[0], _bounds(last, offset_days)[1],
                         current - previous - 1, (end - start).days + 1))
    return RuspAnalysis(pd.DataFrame(trajectory, columns=TRAJECTORY_COLUMNS, dtype=object),
                        pd.DataFrame(events, columns=EVENT_COLUMNS, dtype=object),
                        pd.DataFrame(gaps, columns=GAP_COLUMNS, dtype=object))


def load_rusp(path: Path, *, offset_days: int = 15) -> RuspAnalysis:
    """Load tabular RUSP; no guessing dates or extracting a PDF."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        frame = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig", sep=None, engine="python")
    elif suffix in (".xlsx", ".xls"):
        frame = pd.read_excel(path, dtype=object, keep_default_na=False, sheet_name=0)
    else:
        raise ValueError("Seleccione un archivo CSV, XLSX o XLS de RUSP.")
    return analyze_rusp(frame, offset_days=offset_days)


def export_rusp_csv(frame: pd.DataFrame, path: Path) -> None:
    """UTF-8 BOM CSV without replacing existing files."""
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
