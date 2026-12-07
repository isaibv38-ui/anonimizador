"""Reconstruct hypothetical positions and uncovered contribution intervals.

Rules are screening heuristics, not proof of promotions or unemployment.
The original Period objects and existing movement analysis are not modified.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pandas as pd

from ..domain.models import Period
from .movements import _normalized_name, _validate


POSITION_COLUMNS = (
    "id", "institucion", "pagaduria", "fecha_inicio", "fecha_termino",
    "motivo_inicio", "sueldo_inicio", "sueldo_final", "variacion_inicio_pct",
    "dias_sin_cotizacion_pagaduria", "registros_agrupados", "paginas_origen",
    "observaciones",
)
GAP_COLUMNS = (
    "alcance", "institucion", "pagaduria", "fecha_inicio", "fecha_termino",
    "dias", "dias_sin_cotizacion_global",
)
DAY = timedelta(days=1)


@dataclass(frozen=True)
class PositionConfig:
    min_increase_pct: Decimal = Decimal("10")
    reversal_days: int = 30

    def __post_init__(self):
        if not self.min_increase_pct.is_finite() or self.min_increase_pct <= 0:
            raise ValueError("El umbral de aumento debe ser positivo y finito.")
        if not isinstance(self.reversal_days, int) or self.reversal_days < 0:
            raise ValueError("La ventana de reversión debe ser un entero no negativo.")


@dataclass
class _Record:
    period: Period
    pages: list[int]


@dataclass
class _Segment:
    records: list[_Record]
    reason: str
    pct: Decimal | None = None
    gap: int | None = None
    notes: list[str] = field(default_factory=list)


def _days_between(end: date, start: date) -> int:
    return (start - end).days - 1


def _pct(a: Period, b: Period) -> Decimal | None:
    x, y = a.base_salary, b.base_salary
    if x is None or y is None or x <= 0 or y < 0:
        return None
    return (y - x) * 100 / x


def _holes(periods: list[Period]) -> list[tuple[date, date]]:
    """Complement of interval union, only between observed periods."""
    ordered = sorted(periods, key=lambda p: p.start_date)
    if not ordered:
        return []
    frontier = ordered[0].end_date
    holes = []
    for p in ordered[1:]:
        if frontier is None:
            break
        if _days_between(frontier, p.start_date) > 0:
            holes.append((frontier + DAY, p.start_date - DAY))
        frontier = None if p.end_date is None else max(frontier, p.end_date)
    return holes


def _reversal_indices(records: list[_Record], days: int) -> set[int]:
    indices = set()
    for i in range(1, len(records) - 1):
        a, b, c = (r.period for r in records[i-1:i+2])
        if (a.end_date is not None and b.end_date is not None
                and _days_between(a.end_date, b.start_date) == 0
                and _days_between(b.end_date, c.start_date) == 0
                and a.base_salary is not None and a.base_salary > 0
                and b.base_salary is not None and b.base_salary >= 0
                and a.base_salary == c.base_salary != b.base_salary
                and (c.start_date - b.start_date).days <= days):
            indices.update((i, i + 1))
    return indices


def _segments(records: list[_Record], cfg: PositionConfig) -> list[_Segment]:
    first = records[0].period
    unknown = _normalized_name(first.payroll_unit) is None
    result = [_Segment([records[0]], "PAGADURIA_NO_INFORMADA" if unknown else "PRIMER_REGISTRO_PAGADURIA")]
    frontier = first.end_date
    prior_overlap = False
    reversals = _reversal_indices(records, cfg.reversal_days)
    for i in range(1, len(records)):
        prev, curr = records[i-1].period, records[i].period
        gap = None if frontier is None else _days_between(frontier, curr.start_date)
        pct = _pct(prev, curr)
        reason = None
        notes = []
        if gap is None:
            reason = "PERIODO_ABIERTO_PREVIO_REVISAR"
        elif gap < 0:
            reason = "SUPERPOSICION_REVISAR"
        elif gap > 0:
            reason = "REINGRESO_PAGADURIA"
        elif prior_overlap or prev.end_date != frontier:
            reason = "CONTINUIDAD_AMBIGUA_REVISAR"
        elif i in reversals:
            notes.append("VARIACION_TRANSITORIA_RETORNO_SALARIAL")
        elif pct is None:
            notes.append("SUELDO_NO_COMPARABLE")
        elif curr.start_date.month == 1 and curr.start_date.day == 1:
            if pct != 0:
                notes.append("AJUSTE_ANUAL_EXTRAORDINARIO_REVISAR" if abs(pct) >= cfg.min_increase_pct else "AJUSTE_ANUAL_POSIBLE")
        elif pct >= cfg.min_increase_pct and curr.start_date.day in (1, 15, 16):
            reason = "POSIBLE_CAMBIO_PUESTO_NIVEL_RETABULACION"
        elif pct >= cfg.min_increase_pct:
            notes.append("AUMENTO_FUERA_DE_CORTE_REVISAR")
        elif pct <= -cfg.min_increase_pct:
            notes.append("DISMINUCION_SALARIAL_REVISAR")
        elif pct != 0:
            notes.append("AJUSTE_SALARIAL_POSIBLE")
        if reason:
            comparable = reason == "POSIBLE_CAMBIO_PUESTO_NIVEL_RETABULACION"
            result.append(_Segment([records[i]], reason, pct if comparable else None,
                                   gap if gap is not None and gap >= 0 else None))
        else:
            result[-1].records.append(records[i])
        for note in notes:
            detail = f"{curr.start_date.isoformat()}: {note}"
            if pct is not None:
                detail += f" ({pct:+.2f}%)"
            result[-1].notes.append(detail)
        prior_overlap = gap is None or gap < 0
        frontier = None if frontier is None or curr.end_date is None else max(frontier, curr.end_date)
    return result


def analyze_positions(periods: list[Period], config: PositionConfig | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return consolidated candidates and exact payroll/global gaps.

    Partition by normalized institution and known payroll unit, not by the
    interleaved global order. Unknown payrolls stay separate. Exact duplicates
    within known units are counted as source rows but not extra boundaries.
    """
    cfg = config or PositionConfig()
    groups = defaultdict(list)
    for index, p in enumerate(periods):
        _validate(p)
        institution, unit = _normalized_name(p.institution), _normalized_name(p.payroll_unit)
        groups[(institution, unit or "", index if unit is None else -1)].append(p)
    global_holes = _holes(periods)
    gap_rows = [("GLOBAL", "", "", start, end, (end-start).days+1, (end-start).days+1)
                for start, end in global_holes]
    positions = []
    for key, items in sorted(groups.items()):
        items.sort(key=lambda p: p.start_date)
        records = []
        seen = {}
        for p in items:
            identity = (p.start_date, p.end_date, p.base_salary)
            if identity in seen:
                seen[identity].pages.append(p.source_page)
            else:
                record = _Record(p, [p.source_page])
                records.append(record)
                seen[identity] = record
        label = items[0]
        for start, end in _holes(items):
            uncovered = sum(max(0, (min(end, b)-max(start, a)).days+1) for a, b in global_holes)
            gap_rows.append(("PAGADURIA", label.institution, label.payroll_unit,
                             start, end, (end-start).days+1, uncovered))
        for segment in _segments(records, cfg):
            a, b = segment.records[0].period, segment.records[-1].period
            pages = [page for r in segment.records for page in r.pages]
            positions.append((len(positions)+1, a.institution, a.payroll_unit, a.start_date, b.end_date,
                              segment.reason, a.base_salary, b.base_salary, segment.pct, segment.gap,
                              len(pages), ", ".join(map(str, sorted(set(pages)))), "; ".join(segment.notes)))
    return (pd.DataFrame(positions, columns=POSITION_COLUMNS, dtype=object),
            pd.DataFrame(gap_rows, columns=GAP_COLUMNS, dtype=object))


def _format_value(column: str, value, *, display: bool) -> str:
    if value is None:
        return "A LA FECHA" if column == "fecha_termino" else ""
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y") if display else value.isoformat()
    if column == "variacion_inicio_pct":
        return f"{value:+.2f}%" if display else f"{value:.2f}"
    if column in ("sueldo_inicio", "sueldo_final"):
        return f"${value:,.2f}" if display else f"{value:.2f}"
    return str(value)


def display_analysis_rows(frame: pd.DataFrame) -> list[tuple[str, ...]]:
    return [tuple(_format_value(c, v, display=True) for c, v in zip(frame.columns, row))
            for row in frame.itertuples(index=False, name=None)]


def export_analysis_csv(frame: pd.DataFrame, path: Path) -> None:
    """UTF-8 BOM CSV; never overwrite an existing file."""
    if tuple(frame.columns) not in (POSITION_COLUMNS, GAP_COLUMNS):
        raise ValueError("Esquema de análisis no válido.")
    rows = [tuple(_format_value(c, v, display=False) for c, v in zip(frame.columns, row))
            for row in frame.itertuples(index=False, name=None)]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            created = True
            writer = csv.writer(stream)
            writer.writerow(frame.columns)
            writer.writerows(rows)
    except BaseException:
        if created:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        raise
