"""Explainable SINAVID movement candidates; never infer a confirmed job title.

Each source period remains untouched. Adjacent periods are compared in ascending
start-date order, independently from the descending history shown in the GUI.
"""
from __future__ import annotations

import csv
from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
import unicodedata

import pandas as pd

from ..domain.models import Period


MOVEMENT_COLUMNS = (
    "fecha_movimiento", "institucion", "pagaduria", "inicio_anterior",
    "termino_anterior", "sueldo_anterior", "sueldo_actual",
    "variacion_salarial_pct", "dias_sin_cotizacion", "continuidad",
    "corte_habitual", "tipo_evento", "posible_cambio_puesto", "motivos",
    "pagina_anterior", "pagina_actual", "grupo_laboral",
)

DISPLAY_MOVEMENT_COLUMNS = (
    "fecha_movimiento", "tipo_evento", "variacion_salarial_pct",
    "dias_sin_cotizacion", "posible_cambio_puesto", "institucion",
    "pagaduria", "motivos",
)


@dataclass(frozen=True)
class MovementConfig:
    # Adjustable screening rule, not a verified probability or promotion cutoff.
    unusual_salary_pct: Decimal = Decimal("15")
    short_period_days: int = 3

    def __post_init__(self) -> None:
        if not self.unusual_salary_pct.is_finite() or self.unusual_salary_pct <= 0:
            raise ValueError("El umbral salarial debe ser positivo y finito.")
        if not isinstance(self.short_period_days, int) or self.short_period_days < 1:
            raise ValueError("La duración máxima de un período corto debe ser positiva.")


@dataclass(frozen=True)
class Movement:
    previous: Period
    current: Period
    event_types: tuple[str, ...]
    reasons: tuple[str, ...]
    salary_change_pct: Decimal | None
    gap_days: int | None
    possible_position_change: bool
    segment_id: int


def _normalized_name(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    text = unicodedata.normalize("NFKD", value)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(text.casefold().split())


def _validate(period: Period) -> None:
    if not isinstance(period.start_date, date):
        raise ValueError("Fecha de inicio inválida en un período SINAVID.")
    if period.end_date is not None:
        if not isinstance(period.end_date, date) or period.end_date < period.start_date:
            raise ValueError("Fecha de término inválida en un período SINAVID.")
    if not isinstance(period.institution, str) or not period.institution.strip():
        raise ValueError("Institución inválida en un período SINAVID.")
    if period.payroll_unit is not None and not isinstance(period.payroll_unit, str):
        raise ValueError("Pagaduría inválida en un período SINAVID.")
    if period.base_salary is not None:
        if not isinstance(period.base_salary, Decimal) or not period.base_salary.is_finite():
            raise ValueError("Sueldo básico inválido en un período SINAVID.")


def detect_movements(periods: list[Period], config: MovementConfig | None = None) -> list[Movement]:
    """Return evidence for transitions, not asserted job changes.

    Missing payroll-unit names are UNKNOWN, not proof of a payroll change.
    Overlapping/duplicate records are reported without claiming continuity.
    """
    config = config or MovementConfig()
    for period in periods:
        _validate(period)
    ordered = sorted(periods, key=lambda item: item.start_date)
    movements: list[Movement] = []
    segment_id = 1
    for previous, current in zip(ordered, ordered[1:]):
        events: list[str] = []
        reasons: list[str] = []
        name_a, name_b = _normalized_name(previous.institution), _normalized_name(current.institution)
        unit_a, unit_b = _normalized_name(previous.payroll_unit), _normalized_name(current.payroll_unit)
        institution_changed = name_a != name_b
        payroll_changed = unit_a is not None and unit_b is not None and unit_a != unit_b
        payroll_unknown = unit_a is None or unit_b is None
        gap = None if previous.end_date is None else (current.start_date - previous.end_date).days - 1
        continuous = gap == 0
        salary_a, salary_b = previous.base_salary, current.base_salary
        salary_changed = salary_a is not None and salary_b is not None and salary_a != salary_b
        salary_pct = None
        if salary_changed and salary_a != 0:
            salary_pct = (salary_b - salary_a) * Decimal(100) / salary_a
        standard_cut = current.start_date.day in (1, 16)
        annual_cut = (
            continuous and current.start_date.month == 1 and current.start_date.day == 1
            and previous.end_date is not None and previous.end_date.month == 12
            and previous.end_date.day == 31 and not institution_changed and not payroll_changed
            and not payroll_unknown
        )
        same_record = (
            previous.institution == current.institution
            and previous.payroll_unit == current.payroll_unit
            and previous.start_date == current.start_date
            and previous.end_date == current.end_date
            and previous.base_salary == current.base_salary
        )
        if same_record:
            events.append("REGISTRO_DUPLICADO")
            reasons.append("Los datos de ambos períodos son idénticos; revisar duplicidad.")
        else:
            if institution_changed:
                events.append("CAMBIO_INSTITUCION")
                reasons.append("Cambió la institución reportada.")
            if payroll_changed:
                events.append("CAMBIO_PAGADURIA")
                reasons.append("Cambió la pagaduría reportada.")
            if payroll_unknown:
                reasons.append("Pagaduría no informada en uno o ambos períodos; cambio indeterminado.")
            if gap is None:
                events.append("PERIODO_ANTERIOR_ABIERTO")
                reasons.append("El período anterior no tiene fecha de término; continuidad indeterminada.")
            elif gap > 0:
                events.append("INTERRUPCION")
                reasons.append(f"Hay {gap} días sin cotización entre períodos registrados.")
            elif gap < 0:
                events.append("SUPERPOSICION")
                reasons.append(f"Los períodos presentan {abs(gap)} días de superposición entre sus extremos.")
            if salary_changed:
                events.append("CAMBIO_SALARIAL")
                reasons.append("El sueldo básico cambió; no prueba cambio de puesto.")
            elif salary_a is None or salary_b is None:
                reasons.append("Falta sueldo básico para comparar ambos períodos.")
            if annual_cut and salary_changed:
                events.append("AJUSTE_ANUAL_POSIBLE")
                reasons.append("Cambio en el corte 31/12 a 01/01; posible actualización anual.")
            if continuous and previous.end_date is not None:
                days = (previous.end_date - previous.start_date).days + 1
                if days <= config.short_period_days:
                    events.append("PERIODO_CORTO_PREVIO")
                    reasons.append(f"El período anterior dura {days} día(s).")
            if continuous and not institution_changed and not payroll_changed and not salary_changed:
                events.append("CONTINUIDAD_SIN_CAMBIO_SALARIAL")
            if standard_cut:
                reasons.append("El nuevo período inicia el día 1 o 16 (corte administrativo frecuente).")
            else:
                reasons.append("El nuevo período comienza fuera de los días 1 y 16.")
        position_candidate = bool(
            not same_record and continuous and not institution_changed and not payroll_changed
            and not payroll_unknown and not annual_cut and salary_pct is not None
            and abs(salary_pct) >= config.unusual_salary_pct
        )
        if position_candidate:
            events.append("POSIBLE_CAMBIO_NIVEL")
            reasons.append("Variación salarial atípica dentro de la misma institución y pagaduría; requiere corroboración.")
        if not events:
            events.append("CAMBIO_REGISTRAL_SIN_CLASIFICAR")
        if not same_record and (not continuous or institution_changed or payroll_changed):
            segment_id += 1
        movements.append(Movement(previous, current, tuple(events), tuple(reasons), salary_pct,
                                  gap, position_candidate, segment_id))
    return movements


def movements_to_frame(periods: list[Period], config: MovementConfig | None = None) -> pd.DataFrame:
    """Tabular events in descending movement-date order (original history unchanged)."""
    movements = detect_movements(periods, config)
    rows = []
    for item in reversed(movements):
        p, c = item.previous, item.current
        rows.append((
            c.start_date, c.institution, c.payroll_unit, p.start_date, p.end_date,
            p.base_salary, c.base_salary, item.salary_change_pct,
            None if item.gap_days is None else max(0, item.gap_days),
            None if item.gap_days is None else item.gap_days == 0,
            c.start_date.day in (1, 16), ", ".join(item.event_types),
            item.possible_position_change, "; ".join(item.reasons),
            p.source_page, c.source_page, item.segment_id,
        ))
    return pd.DataFrame(rows, columns=MOVEMENT_COLUMNS, dtype=object)


def display_movement_rows(frame: pd.DataFrame) -> list[tuple[str, ...]]:
    """Return compact rows for the additional desktop tab."""
    rows = []
    for _, r in frame.iterrows():
        pct = r["variacion_salarial_pct"]
        gap = r["dias_sin_cotizacion"]
        rows.append((
            r["fecha_movimiento"].strftime("%d/%m/%Y"),
            r["tipo_evento"], "" if pct is None else f"{pct:+.2f}%",
            "" if gap is None else str(gap),
            "Revisar" if r["posible_cambio_puesto"] else "Sin confirmar",
            r["institucion"], r["pagaduria"] or "", r["motivos"],
        ))
    return rows


def export_movements_csv(frame: pd.DataFrame, path: Path) -> None:
    """Export exact values to a new UTF-8 BOM CSV without overwriting files."""
    rows = []
    date_fields = {"fecha_movimiento", "inicio_anterior", "termino_anterior"}
    salary_fields = {"sueldo_anterior", "sueldo_actual"}
    for record in frame.loc[:, MOVEMENT_COLUMNS].to_dict("records"):
        output = []
        for column in MOVEMENT_COLUMNS:
            value = record[column]
            if value is None:
                output.append("")
            elif column in date_fields:
                if not isinstance(value, date):
                    raise ValueError("La tabla de movimientos contiene una fecha inválida.")
                output.append(value.isoformat())
            elif column in salary_fields:
                output.append(format(value, ".2f"))
            elif column == "variacion_salarial_pct":
                output.append(format(value, ".2f"))
            elif isinstance(value, bool):
                output.append("SI" if value else "NO")
            else:
                output.append(str(value))
        rows.append(output)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            created = True
            writer = csv.writer(stream)
            writer.writerow(MOVEMENT_COLUMNS)
            writer.writerows(rows)
    except BaseException:
        if created:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        raise
