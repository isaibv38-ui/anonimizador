"""Adapt individual records, not legacy consolidated spans."""
from datetime import date, datetime, timedelta
from decimal import Decimal

from ..rusp.formatting import amount, normalized
from ..rusp.rusp import REQUIRED, column_indexes, fortnight_boundary, rusp_record
from .identity import sinavid_ids, verify_identity
from .models import Evidence, Hint

DAY = timedelta(days=1)


def _text(value):
    if value is None:
        return ""
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    return str(value).strip()


def _declared(value):
    text = _text(value)
    for pattern in ("%d/%m/%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, pattern).strftime("%d/%m/%Y")
        except ValueError:
            pass
    return text


def _code(value):
    s = _text(value)
    return s[:-2] if s.endswith(".0") and s[:-2].isdigit() else s


def read_rusp(rows):
    rows = tuple(rows)
    if not rows:
        raise ValueError("No hay registros originales RUSP.")
    candidates = [column_indexes(row) for row in rows[:50]]
    header = max(range(len(candidates)), key=lambda i: sum(candidates[i][f] is not None for f in REQUIRED))
    columns = candidates[header]
    if any(columns[f] is None for f in REQUIRED):
        raise ValueError("Faltan encabezados originales RUSP.")
    names = [normalized(cell).replace(" ", "_") for cell in rows[header]]
    if len([n for n in names if n]) != len({n for n in names if n}):
        raise ValueError("RUSP contiene encabezados duplicados; revise el archivo de origen.")
    evidence, identities, issues = [], [], []
    for number, row in enumerate(rows[header + 1:], header + 2):
        if not any(_text(v) for v in row):
            continue
        def at(i):
            return row[i] if i is not None and i < len(row) else None
        def field(name):
            return at(names.index(name)) if name in names else None
        def original(name):
            return at(columns[name])
        identities.append({kind: _text(original(kind)) for kind in ("curp", "rfc", "name")})
        ref = f"R{number}"
        record = rusp_record(row, columns)
        if record is None:
            issues.append(("FILA_RUSP_OMITIDA", None, None, ref, "Año, mes o quincena inválidos"))
            continue
        start, end = fortnight_boundary(record.start), fortnight_boundary(record.end, closing=True)
        if end < start or end == date.max:
            raise ValueError("Intervalo RUSP ajustado inválido.")
        basic, compensation = amount(original("salary")), amount(original("compensation"))
        ramo = _code(field("id_ramo"))
        plaza = next((_code(field(k)) for k in ("id_plaza", "num_plaza", "codigo_puesto", "id_puesto") if _text(field(k))), "")
        evidence.append(Evidence(ref, "RUSP", f"Fila {number}", record.institution, record.unit,
                                 start, end, record.start + 15 * DAY, record.end + 15 * DAY,
                                 record.position, _code(field("nivel_tab_pagado")), ramo.zfill(2) if ramo.isdigit() else ramo,
                                 _code(field("id_ur")), _code(field("id_ur_reportada")), plaza,
                                 basic, compensation, _declared(field("fecha_ingreso_apf")),
                                 _declared(field("fecha_ingreso_institucion")), _declared(field("fecha_alta_ultimo_puesto")),
                                 "Fechas estimadas por regla quincenal original"))
    if not evidence:
        raise ValueError("No hay quincenas RUSP válidas.")
    return evidence, identities, issues


def read_sinavid(result, cutoff):
    if cutoff is not None and not isinstance(cutoff, date):
        raise ValueError("Fecha de corte inválida.")
    if not result.periods:
        raise ValueError("No hay períodos SINAVID.")
    pages = {p.number: p for p in result.pages}
    evidence = []
    for number, p in enumerate(result.periods, 1):
        if p.end_date is None and cutoff is None:
            raise ValueError("Indique la fecha de corte del documento SINAVID para los períodos abiertos.")
        end = p.end_date or cutoff
        if end < p.start_date or end == date.max or p.start_date == date.min or not p.institution.strip():
            raise ValueError("Período SINAVID inválido.")
        if cutoff is not None and end > cutoff:
            raise ValueError("El corte indicado es anterior a un término SINAVID registrado.")
        notes = []
        if p.end_date is None:
            notes.append("Período abierto limitado al corte declarado")
        if pages.get(p.source_page) and pages[p.source_page].used_ocr:
            notes.append("OCR: verificar página")
        evidence.append(Evidence(f"S{number}", "SINAVID", f"Página {p.source_page}, período {number}",
                                 p.institution, p.payroll_unit or "", p.start_date, end, p.start_date,
                                 p.end_date, basic=p.base_salary, notes="; ".join(notes)))
    return evidence


def hints_from_frame(frame):
    if frame is None:
        return ()
    return tuple(Hint(row.institucion, row.pagaduria or "", row.fecha_inicio, row.fecha_termino,
                      row.variacion_inicio_pct) for row in frame.itertuples(index=False)
                 if row.motivo_inicio == "POSIBLE_CAMBIO_PUESTO_NIVEL_RETABULACION")


def prepare(result, rows, cutoff=None, manual=False):
    r, identities, issues = read_rusp(rows)
    identity = verify_identity(sinavid_ids(result.pages), identities, manual)
    s = read_sinavid(result, cutoff)
    if result.warnings:
        # Extraction warnings may contain private text; do not copy it into reports.
        issues.append(("ADVERTENCIA_EXTRACCION", None, None, "SINAVID", "Consultar advertencias del extractor original"))
    return s, r, identity, issues
