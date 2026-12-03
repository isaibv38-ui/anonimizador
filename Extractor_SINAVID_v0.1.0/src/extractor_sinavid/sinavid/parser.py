"""Parser preliminar: solo acepta patrones explicitos, no infiere datos."""
import re
import unicodedata
from datetime import datetime
from ..domain.models import Page, Period


def normalized(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))


DATE = re.compile(r"\b\d{2}/\d{2}/\d{4}\b")
INSTITUTION = re.compile(r"^(?:dependencia|institucion)\s*:\s*(.+)$", re.I)


class SinavidParser:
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
                    start, end = (datetime.strptime(d, "%d/%m/%Y").date() for d in dates)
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
