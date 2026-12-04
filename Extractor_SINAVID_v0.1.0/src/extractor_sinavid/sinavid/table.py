"""SINAVID history table with exact monetary values and source references."""
from __future__ import annotations

import csv
from contextlib import suppress
from datetime import date
from pathlib import Path

import pandas as pd

from ..domain.models import Period
from .parser import SinavidParser


TABLE_COLUMNS = ("institucion", "pagaduria", "fecha_inicio", "fecha_termino", "sueldo_basico")


def periods_to_frame(periods: list[Period], warnings=()) -> pd.DataFrame:
    """Order rows by newest start date, keeping exact dates and monetary values.

    Object columns avoid converting currency to binary floats or imposing the
    limited nanosecond datetime range on dates printed in a document.
    """
    ordered = sorted(periods, key=lambda period: period.start_date, reverse=True)
    frame = pd.DataFrame(
        [(p.institution, p.payroll_unit, p.start_date, p.end_date, p.base_salary) for p in ordered],
        columns=TABLE_COLUMNS,
        dtype=object,
    )
    frame.attrs["warnings"] = list(warnings)
    frame.attrs["source_pages"] = [p.source_page for p in ordered]
    return frame


def dataframe_from_json(document: dict) -> pd.DataFrame:
    """Extract the main contribution history from the PDF word-structure JSON.

    This does not trust an existing periods array: the table is rebuilt from
    the source pages. Inspect frame.attrs['warnings'] for incomplete records.
    """
    periods, warnings = SinavidParser().parse_json(document)
    source_warnings = document.get("warnings", [])
    if not isinstance(source_warnings, list) or not all(isinstance(item, str) for item in source_warnings):
        raise ValueError("El campo 'warnings' debe ser una lista de textos.")
    return periods_to_frame(periods, list(dict.fromkeys(source_warnings + warnings)))


def display_rows(frame: pd.DataFrame) -> list[tuple[str, str, str, str, str]]:
    """Human-readable rows for Tkinter and an explicitly requested CLI preview."""
    rows = []
    for institution, payroll_unit, start, end, salary in frame.loc[:, TABLE_COLUMNS].itertuples(index=False, name=None):
        rows.append((
            institution,
            "" if payroll_unit is None else payroll_unit,
            start.strftime("%d/%m/%Y"),
            "A LA FECHA" if end is None else end.strftime("%d/%m/%Y"),
            "" if salary is None else f"${salary:,.2f}",
        ))
    return rows


def export_table_csv(frame: pd.DataFrame, path: Path) -> None:
    """Write an Excel-compatible UTF-8 CSV without replacing an existing file.

    Dates are ISO, open terms are A LA FECHA, and decimal salaries have no
    currency or thousands separators. Missing payroll units and salaries remain blank.
    """
    path = Path(path)
    # Build and validate all rows before creating an output.
    rows = []
    for institution, payroll_unit, start, end, salary in frame.loc[:, TABLE_COLUMNS].itertuples(index=False, name=None):
        if not isinstance(start, date) or (end is not None and not isinstance(end, date)):
            raise ValueError("La tabla contiene una fecha no válida.")
        rows.append((institution, "" if payroll_unit is None else payroll_unit,
                     start.isoformat(), end.isoformat() if end else "A LA FECHA",
                     "" if salary is None else format(salary, ".2f")))
    path.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            created = True
            writer = csv.writer(stream)
            writer.writerow(TABLE_COLUMNS)
            writer.writerows(rows)
    except BaseException:
        if created:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        raise
