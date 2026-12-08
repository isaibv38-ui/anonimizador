"""Date-scoped approved equivalences; fuzzy and PEF hints never create links."""
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher
import json
import unicodedata


def norm(value):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", str(value or "").casefold())
                           if not unicodedata.combining(c)).split())


@dataclass(frozen=True)
class Equivalence:
    sinavid: str
    rusp: str
    start: date
    end: date
    reason: str
    payroll: str = ""
    unit: str = ""
    ramo: str = ""
    ur_code: str = ""
    reported_ur_code: str = ""

    def __post_init__(self):
        if not all(norm(x) for x in (self.sinavid, self.rusp, self.reason)) or self.start > self.end:
            raise ValueError("Equivalencia inválida: requiere instituciones, vigencia y justificación.")

    def applies_s(self, s, start, end):
        return (self.start <= start <= end <= self.end and norm(s.institution) == norm(self.sinavid)
                and (not self.payroll or norm(s.unit) == norm(self.payroll)))

    def applies_r(self, r, start, end):
        return (self.start <= start <= end <= self.end and norm(r.institution) == norm(self.rusp)
                and (not self.unit or norm(r.unit) == norm(self.unit))
                and (not self.ramo or r.ramo == str(self.ramo).zfill(2))
                and (not self.ur_code or r.ur_code == str(self.ur_code))
                and (not self.reported_ur_code or r.reported_ur_code == str(self.reported_ur_code)))

    def matches(self, s, r, start, end):
        return self.applies_s(s, start, end) and self.applies_r(r, start, end)


def read_equivalences(path):
    with open(path, encoding="utf-8-sig") as stream:
        data = json.load(stream)
    result = []
    for row in data["equivalencias"]:
        if row.get("aprobada") is not True:
            raise ValueError("El catálogo de equivalencias solo debe contener relaciones revisadas y aprobadas.")
        result.append(Equivalence(row["sinavid"], row["rusp"], date.fromisoformat(row["inicio"]),
                                  date.fromisoformat(row["fin"]), row["justificacion"],
                                  row.get("pagaduria", ""), row.get("ur_reportada", ""), row.get("id_ramo", ""),
                                  row.get("id_ur", ""), row.get("id_ur_reportada", "")))
    return tuple(result)


def read_pef(path):
    with open(path, encoding="utf-8-sig") as stream:
        data = json.load(stream)
    cutoff = int(data["metadata"]["ejercicio_de_corte"])
    return tuple((str(r["id_ramo"]).zfill(2), int(h["inicio"]), int(h["fin"] or cutoff),
                  norm(h["nombre"]), norm(h.get("siglas"))) for r in data["ramos"] for h in r["historial"])


def link_reason(s, r, start, end, equivalences):
    if not norm(s.institution) or not norm(r.institution):
        return ""
    reasons = sorted({e.reason for e in equivalences if e.matches(s, r, start, end)})
    if reasons:
        return "Equivalencia aprobada: " + "; ".join(reasons)
    if any(e.applies_s(s, start, end) or e.applies_r(r, start, end) for e in equivalences):
        return ""  # An approved scoped mapping restricts automatic alternatives.
    return "Nombre institucional coincidente" if norm(s.institution) == norm(r.institution) else ""


def suggestion(s, r, year, pef):
    a, b = norm(s.institution), norm(r.institution)
    if not a or not b:
        return ""
    if any(code == r.ramo and lo <= year <= hi and a in (name, acronym)
           for code, lo, hi, name, acronym in pef):
        return "Nombre/sigla del ramo PEF en ese ejercicio; revisar institución y UR"
    if min(len(a), len(b)) >= 6 and SequenceMatcher(None, a, b).ratio() >= .80:
        return "Denominaciones parecidas; no constituye equivalencia"
    return ""
