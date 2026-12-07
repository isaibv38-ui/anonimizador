"""Reglas para convertir filas RUSP en periodos institucionales."""

from calendar import monthrange
from collections import defaultdict
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from itertools import chain, groupby, islice, pairwise

from .formatting import amount, institutional_case, normalized
from .models import CURRENT, Row, RuspPeriod


DAY = timedelta(days=1)


RUSP_COLUMNS = {
    "institution": ("institucion", "nombre_institucion", "entidad", "inst"),
    "position": ("nombre_puesto", "nombrepuesto", "puesto"),
    "salary": ("sueldo_base_tab", "sueldobasetab", "sueldo_base", "sueldo"),
    "compensation": ("compensacion_garantizada", "compensaciongarantizada", "compensacion"),
    "year": ("anio", "ano", "year"),
    "month": ("mes", "month"),
    "fortnight": ("quincena", "fortnight"),
    "rfc": ("rfc",),
    "curp": ("curp",),
    "employee": ("num_empleado", "numero_empleado", "numeroempleado"),
    "name": ("nombre_persona", "nombre_completo", "nombreempleado", "nombre_empleado", "nombre"),
    "unit": ("ur_reportada", "urreportada", "ur", "ur reportada", "unidad_responsable", "unidadresponsable"),
}


REQUIRED = ("institution", "position", "salary", "compensation", "year", "month", "fortnight")


def fortnight_boundary(value, closing=False):
    if closing:
        last = monthrange(value.year, value.month)[1]
        day = last if last - value.day <= abs(value.day - 15) else 15
    else:
        day = 1 if value.day <= 8 else 16
    return value.replace(day=day)


def column_indexes(row):
    names = [normalized(cell) for cell in row]
    return {
        field: next((index for index, name in enumerate(names) if name in aliases), None)
        for field, aliases in RUSP_COLUMNS.items()
    }


def rusp_record(row, columns):
    def value(field):
        index = columns[field]
        return row[index] if index is not None and index < len(row) else None

    try:
        numbers = [Decimal(str(value(field)).strip()) for field in ("year", "month", "fortnight")]
        if any(not number.is_finite() or number != number.to_integral_value() for number in numbers):
            return None
        year, month, fortnight = map(int, numbers)
        if not 1900 <= year <= 9999 or fortnight not in (1, 2):
            raise ValueError
        start = date(year, month, 1 if fortnight == 1 else 16) - 15 * DAY
        end = date(year, month, 15 if fortnight == 1 else monthrange(year, month)[1]) - 15 * DAY
    except (InvalidOperation, OverflowError, TypeError, ValueError):
        return None

    person = next(
        (str(value(field)).strip().casefold() for field in ("rfc", "curp", "employee", "name") if value(field) is not None and str(value(field)).strip()),
        "",
    )
    institution, position, unit = (str(value(field) or "").strip() for field in ("institution", "position", "unit"))
    salary = (amount(value("salary")) or Decimal(0)) + (amount(value("compensation")) or Decimal(0))
    return RuspPeriod(person, institution, position, unit, start, end, salary.quantize(Decimal("0.01")))


def parse_rusp(rows):
    """Procesa las filas de una hoja RUSP y cuenta los registros omitidos."""
    rows = iter(rows)
    first_rows = list(islice(rows, 50))
    if not first_rows:
        raise ValueError("La primera hoja del Excel está vacía.")
    candidates = [column_indexes(row) for row in first_rows]
    header = max(range(len(candidates)), key=lambda i: sum(candidates[i][field] is not None for field in REQUIRED))
    columns = candidates[header]
    missing = [RUSP_COLUMNS[field][0] for field in REQUIRED if columns[field] is None]
    if missing:
        raise ValueError("Faltan columnas RUSP: " + ", ".join(missing))
    records = []
    invalid = 0
    for row in chain(first_rows[header + 1:], rows):
        if item := rusp_record(row, columns):
            records.append(item)
        elif any(cell not in (None, "") for cell in row):
            invalid += 1

    periods = []
    for _, group in groupby(records, key=lambda record: (record.person, record.employment)):
        block = list(group)
        older, newer = sorted((block[0], block[-1]), key=lambda item: item.start)
        representative = max((block[0], block[-1]), key=lambda item: item.salary)
        periods.append(replace(
            representative,
            start=fortnight_boundary(older.start),
            end=fortnight_boundary(newer.end, closing=True) if len(block) > 1 else None,
        ))
    if not periods:
        raise ValueError("No se encontraron filas con año, mes y quincena válidos.")
    return periods, invalid


def inactivity(previous_end, next_start):
    if not isinstance(previous_end, date) or previous_end >= next_start:
        return ""
    begin = previous_end + DAY
    months = (next_start.year - begin.year) * 12 + next_start.month - begin.month

    def anniversary(count):
        years, month = divmod(begin.month - 1 + count, 12)
        year = begin.year + years
        return date(year, month + 1, min(begin.day, monthrange(year, month + 1)[1]))

    if anniversary(months) > next_start:
        months -= 1
    if months < 1 or (months == 1 and anniversary(months) == next_start):
        return ""
    years, remaining = divmod(months, 12)
    parts = []
    if years:
        parts.append("un año" if years == 1 else f"{years} años")
    if remaining:
        parts.append("un mes" if remaining == 1 else f"{remaining} meses")
    qualifier = "mayor a" if anniversary(months) < next_start else "de"
    return f"Se detectó un periodo de inactividad laboral {qualifier} {' y '.join(parts)} respecto del empleo anterior."


def rusp_output(periods):
    by_person = defaultdict(list)
    for period in periods:
        by_person[period.person].append(period)

    output = []
    for items in by_person.values():
        ascending = sum(a.start < b.start for a, b in pairwise(items))
        descending = sum(a.start > b.start for a, b in pairwise(items))
        consolidated = []
        for _, group in groupby(sorted(items, key=lambda item: item.start), key=lambda item: item.employment):
            block = list(group)
            end = max((item.end for item in block if item.end is not None), default=None)
            consolidated.append(replace(block[0], end=end, salary=max(item.salary for item in block)))

        rows = []
        previous_end = None
        for index, period in enumerate(consolidated):
            end = CURRENT
            if index + 1 < len(consolidated):
                end = period.end or consolidated[index + 1].start - DAY
            rows.append(Row(
                "Público" if period.institution or period.position else "",
                institutional_case(period.institution),
                institutional_case(period.position),
                period.start, end, period.salary, "RUSP", inactivity(previous_end, period.start),
            ))
            previous_end = end
        output.extend(rows if ascending > descending else reversed(rows))
    return output
