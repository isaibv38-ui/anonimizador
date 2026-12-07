"""Datos que comparten los lectores, las reglas y la interfaz."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import NamedTuple


HEADERS = ("Sector", "Emp-Inst", "Puesto", "F-Ini", "F-Fin", "Sueldo", "Fuente(s)", "Observaciones")


CURRENT = "A la fecha"


class Row(NamedTuple):
    sector: str
    employer: str
    position: str
    start: date | None
    end: date | str | None
    salary: Decimal | None
    source: str
    notes: str


@dataclass(frozen=True)
class RuspPeriod:
    person: str
    institution: str
    position: str
    unit: str
    start: date
    end: date | None
    salary: Decimal

    @property
    def employment(self):
        return self.institution.casefold(), self.position.casefold()
