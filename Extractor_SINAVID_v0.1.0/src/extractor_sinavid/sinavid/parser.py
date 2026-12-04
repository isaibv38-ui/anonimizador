"""SINAVID history extraction from word geometry, with a legacy text adapter."""
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from ..domain.models import Page, Period
from .layout import PositionedWord, VisualRow, fallback_text, page_number, visual_rows


def normalized(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))


DATE = re.compile(r"\b(?:\d{1,2}/\d{1,2}/\d{4}|\d{1,2}-\d{1,2}-\d{4})\b")
INSTITUTION = re.compile(r"^(?:dependencia|institucion)\s*:\s*(.+)$", re.I)

OPEN_END = {"alafecha", "vigente", "actual", "actualidad", "enactivo"}
MONEY = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?")
SECTION_END = ("regimen pensionario", "datos de familiares", "datos personales",
               "datos generales", "plazas trabajador", "informacion adicional")


@dataclass(frozen=True)
class Columns:
    # Ranges remain in semantic order (start, end, salary), regardless of
    # their left-to-right order in this document's headings.
    ranges: tuple[tuple[float, float], ...]

    def cells(self, row: VisualRow) -> tuple[str, str, str]:
        values = [[], [], []]
        for word in row.words:
            for index, (left, right) in enumerate(self.ranges):
                if left <= word.cx < right:
                    values[index].append(word.text)
                    break
        return tuple(" ".join(parts) for parts in values)


def _anchor(words: list[PositionedWord], *labels: str):
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(label) for label in labels) + r")\b")
    matches = [word for word in words if pattern.search(normalized(word.text))]
    # Ambiguous headings must not silently assign dates to the wrong column.
    return matches[0] if len(matches) == 1 else None


def _header(rows: list[VisualRow], index: int):
    """Recognize complete or vertically wrapped headings, without fixed x positions."""
    first = rows[index]
    key = normalized(first.text)
    if INSTITUTION.match(key) or not re.search(r"\b(fecha|inicio|ingreso|alta|termino|fin|baja|sueldo|salario|tipo)\b", key):
        return None
    if _name_candidate(first) and not re.search(r"\b(fecha|sueldo|salario|tipo)\b", key):
        return None
    incomplete = None
    for count in (1, 2, 3):
        window = rows[index:index + count]
        if len(window) != count or window[-1].y0 - first.y0 > first.height * 2.8:
            break
        words = [word for row in window for word in row.words]
        text = " ".join(normalized(word.text) for word in words)
        if DATE.search(text):
            break
        if (re.search(r"\b(sueldo|salario)\b", text) and re.search(r"\b(basico|base)\b", text)
                and re.search(r"\b(fecha|inicio|ingreso|alta|termino|fin|baja)\b", text)):
            incomplete = count
        start = _anchor(words, "inicio", "ingreso", "alta")
        end = _anchor(words, "termino", "fin", "baja")
        salary, basic = _anchor(words, "sueldo", "salario"), _anchor(words, "basico", "base")
        if not all(item is not None for item in (start, end, salary, basic)):
            continue
        anchors = sorted((word.cx, field) for field, word in enumerate((start, end, salary)))
        if min(anchors[i + 1][0] - anchors[i][0] for i in range(2)) < first.height * 1.5:
            continue
        kind = _anchor(words, "tipo")
        if kind:
            anchors.append((kind.cx, None))
            anchors.sort(key=lambda item: item[0])
        ranges = [None, None, None]
        for position, (center, field) in enumerate(anchors):
            if field is None:
                continue
            left = ((anchors[position - 1][0] + center) / 2 if position
                    else center - (anchors[1][0] - center) / 2)
            right = (center + anchors[position + 1][0]) / 2 if position + 1 < len(anchors) else float("inf")
            ranges[field] = (left, right)
        return Columns(tuple(ranges)), count
    # A recognizable but ambiguous table must not be interpreted as the older
    # unstructured format, which would silently discard its salary column.
    return (None, incomplete) if incomplete is not None else None


def _history_heading(rows: list[VisualRow], index: int):
    """Return a main/FOVISSSTE heading and its row count, including wrapped titles."""
    first = rows[index]
    if not normalized(first.text).startswith("historial"):
        return None
    for count in (1, 2, 3):
        window = rows[index:index + count]
        if len(window) != count or window[-1].y0 - first.y0 > first.height * 3:
            break
        key = " ".join(normalized(row.text) for row in window)
        if not key.startswith("historial de cotizacion"):
            continue
        fovissste = "fovissste" in key
        following = index + count
        if not fovissste and following < len(rows):
            suffix = rows[following]
            if (suffix.y0 - window[-1].y0 <= first.height * 3
                    and re.fullmatch(r"(?:del?\s+)?fovissste", normalized(suffix.text))):
                fovissste = True
                count += 1
        return fovissste, count
    return None


def _clean_institution(text: str) -> str:
    match = INSTITUTION.match(normalized(text))
    if match:
        text = text.split(":", 1)[1]
    # Remove a terminal acronym, not arbitrary parenthetical descriptive text.
    text = re.sub(r"\s+\([A-ZÁÉÍÓÚÑ0-9&._ -]{2,50}\)\s*$", "", text)
    return " ".join(text.split())


def _name_candidate(row: VisualRow) -> bool:
    text = normalized(row.text)
    if DATE.search(text) or "$" in text:
        return False
    if re.search(r"\b(fecha|sueldo|salario|cotizacion|certificado|inicio|termino|basico|periodo)\b", text):
        return False
    if text.startswith(("tipo de periodo", "pagina ", "sello digital", "expediente electronico",
                        "sistema nacional de afiliacion", "direccion de incorporacion",
                        "subdireccion de afiliacion", "lo mostrado", "la informacion")):
        return False
    words = [word for word in row.text.split() if any(char.isalpha() for char in word)]
    return len(words) >= 2 or (len(words) == 1 and len(words[0]) >= 3 and words[0].isupper())


def _institution(candidates: list[VisualRow], header: VisualRow) -> str:
    nearby = [row for row in candidates
              if header.y0 - row.y1 <= header.height * 8
              and _name_candidate(row)]
    if not nearby:
        return ""
    explicit = [row for row in nearby if INSTITUTION.match(normalized(row.text))]
    if explicit:
        selected = [explicit[-1]]
        for row in nearby[nearby.index(explicit[-1]) + 1:]:
            if (abs(row.x0 - selected[0].x0) > header.height * 0.5
                    or row.y0 - selected[-1].y1 > header.height * 1.5):
                break
            selected.append(row)
    else:
        # Exterior headings may be left-aligned or centered and wrap over lines.
        left = min(row.x0 for row in nearby)
        selected = [row for row in nearby if abs(row.x0 - left) <= header.height * 0.5]
        centers = [(row.x0 + max(word.x1 for word in row.words)) / 2 for row in nearby]
        if max(centers) - min(centers) <= header.height * 0.5:
            selected = nearby
    parts = []
    for row in selected:
        cleaned = _clean_institution(row.text)
        if not parts or normalized(cleaned) != normalized(parts[-1]):
            parts.append(cleaned)
    return _clean_institution(" ".join(parts))


def _date(text: str):
    compact = re.sub(r"\s+", "", text)
    if not DATE.fullmatch(compact):
        raise ValueError("Fecha ausente o ilegible")
    return datetime.strptime(compact.replace("-", "/"), "%d/%m/%Y").date()


def _is_open(text: str) -> bool:
    return re.sub(r"\s+", "", normalized(text)) in OPEN_END


def _salary(text: str):
    value = re.sub(r"\s+", "", text)
    if value.upper().startswith("MXN"):
        value = value[3:]
    elif value.upper().endswith("MXN"):
        value = value[:-3]
    if value.startswith("$"):
        value = value[1:]
    if not MONEY.fullmatch(value):
        return None
    try:
        return Decimal(value.replace(",", "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


class SinavidParser:
    def parse_json(self, document: dict) -> tuple[list[Period], list[str]]:
        """Extract history rows from a PDF structure JSON without mutating it.

        Only the main contribution-history section is used. FOVISSSTE is a
        separate section even when its rows happen to repeat the main history.
        """
        if not isinstance(document, dict) or not isinstance(document.get("pages"), list):
            raise ValueError("El JSON debe contener una lista pages con la estructura del PDF.")
        prepared, warnings = [], []
        for index, page in enumerate(document["pages"], 1):
            if not isinstance(page, dict):
                raise ValueError("Cada página del JSON debe ser un objeto.")
            number = page_number(page, index)
            rows, incomplete = visual_rows(page)
            if incomplete:
                warnings.append(f"Página {number}: hay palabras sin coordenadas válidas.")
            prepared.append((number, rows, fallback_text(page, rows)))
        prepared.sort(key=lambda item: item[0])

        active = False
        columns = None
        institution = ""
        found_table = False
        records = []
        for number, rows, _ in prepared:
            candidates = []
            index = 0
            while index < len(rows):
                row = rows[index]
                key = normalized(row.text).strip()
                if "fovissste" in key and "cotizacion" in key:
                    active, columns, institution = False, None, ""
                    candidates.clear()
                    index += 1
                    continue
                heading = _history_heading(rows, index)
                if heading:
                    fovissste, consumed = heading
                    if fovissste:
                        active, columns, institution = False, None, ""
                        candidates.clear()
                        index += consumed
                        continue
                    if not active:
                        institution, columns = "", None
                    # Repeated section titles on a continuation page need not
                    # repeat the column headings; retain the established layout.
                    active = True
                    candidates.clear()
                    index += consumed
                    continue
                if key.startswith(SECTION_END):
                    active, columns, institution = False, None, ""
                    candidates.clear()
                if not active:
                    index += 1
                    continue
                if key.startswith("sello digital"):
                    # End this page, preserving history state for a continuation.
                    break
                header = _header(rows, index)
                if header:
                    columns, consumed = header
                    found_table = True
                    if columns is None:
                        warnings.append(f"Página {number}: encabezados del historial ambiguos o incompletos; se omitió la tabla.")
                        candidates.clear()
                        index += consumed
                        continue
                    identified = _institution(candidates, row)
                    if identified:
                        institution = identified
                    candidates.clear()
                    index += consumed
                    continue
                if columns:
                    start_text, end_text, salary_text = columns.cells(row)
                    is_data = bool(DATE.search(re.sub(r"\s+", "", start_text))
                                   or DATE.search(re.sub(r"\s+", "", end_text))
                                   or _is_open(end_text)
                                   or re.search(r"\bcertificado\b", key)
                                   or ("$" in salary_text and (start_text or end_text)))
                    if is_data:
                        if candidates:
                            explicit = [candidate for candidate in candidates
                                        if INSTITUTION.match(normalized(candidate.text))]
                            institution = _institution(candidates, row) if explicit else ""
                        candidates.clear()
                        if not institution:
                            warnings.append(f"Página {number}: fila sin institución reconocida; se omitió.")
                            index += 1
                            continue
                        try:
                            start = _date(start_text)
                            end = None if _is_open(end_text) else _date(end_text)
                            if end is not None and start > end:
                                raise ValueError("Fechas invertidas")
                        except ValueError:
                            warnings.append(f"Página {number}: fechas ausentes, inválidas o invertidas; se omitió la fila.")
                            index += 1
                            continue
                        salary = _salary(salary_text)
                        if salary is None:
                            warnings.append(f"Página {number}: sueldo básico ausente o inválido; se conserva el período sin importe.")
                        records.append(Period(institution, start, end, number, row.text, salary))
                        index += 1
                        continue
                if _name_candidate(row):
                    # Resolve a new name at the next table heading or data row.
                    # Unlabelled candidates cannot inherit the previous employer.
                    candidates.append(row)
                    candidates = candidates[-8:]
                index += 1
        if found_table:
            if not records:
                warnings.append("Sin períodos reconocidos en las tablas del historial de cotización.")
            return records, warnings
        # Compatibility for earlier explicit-label documents. Do not combine
        # this result with geometry results, which would duplicate the rows.
        periods, legacy_warnings = self.parse([Page(number, text) for number, _, text in prepared])
        return periods, warnings + legacy_warnings

    def parse(self, pages: list[Page]) -> tuple[list[Period], list[str]]:
        records, warnings = [], []
        active = found = False
        institution = ""
        for page in pages:
            for line in page.text.splitlines():
                line = line.strip()
                key = normalized(line)
                if "fovissste" in key and "cotizacion" in key:
                    active = False
                    institution = ""
                    continue
                if key.startswith("historial de cotizacion"):
                    active = found = True
                    continue
                if key.startswith(("regimen pensionario", "sello digital", "datos de familiares")):
                    active = False
                    institution = ""
                if not active:
                    continue
                match = INSTITUTION.match(line) or INSTITUTION.match(key)
                if match:
                    institution = line.split(":", 1)[1].strip()
                    continue
                dates = DATE.findall(line)
                if len(dates) != 2:
                    if dates:
                        warnings.append(f"Pagina {page.number}: fila con fechas no reconocida.")
                    continue
                if not institution:
                    warnings.append(f"Pagina {page.number}: periodo sin dependencia explicita.")
                    continue
                try:
                    start, end = (_date(d) for d in dates)
                    if start > end:
                        raise ValueError("Fechas invertidas")
                except ValueError:
                    warnings.append(f"Pagina {page.number}: fechas invalidas o invertidas.")
                    continue
                records.append(Period(institution, start, end, page.number, line))
        if not found:
            warnings.append("No se identifico el encabezado del historial de cotizacion.")
        if not records:
            warnings.append("Sin periodos reconocidos; revise el texto original. Parser preliminar sin validar con SINAVID real.")
        return records, warnings
