"""Immutable source evidence and reconciliation output schemas."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..rusp.trajectory import OUTPUT_HEADERS

HEADERS = OUTPUT_HEADERS + ("Confiabilidad", "ID evidencia")
ISSUE_HEADERS = ("tipo", "inicio", "termino", "referencias", "detalle")
EVIDENCE_HEADERS = (
    "id_trayectoria", "referencia", "fuente", "origen", "inicio_original", "termino_original",
    "inicio_ajustado", "termino_ajustado", "inicio_vinculado", "termino_vinculado",
    "institucion", "pagaduria_o_ur", "puesto", "nivel", "ramo", "id_ur", "id_ur_reportada",
    "codigo_plaza", "sueldo_basico", "compensacion", "fecha_ingreso_apf",
    "fecha_ingreso_institucion", "fecha_alta_ultimo_puesto", "notas_fuente",
)


@dataclass(frozen=True)
class Evidence:
    ref: str
    source: str
    origin: str
    institution: str
    unit: str
    start: date
    end: date
    original_start: date
    original_end: date | None
    position: str = ""
    level: str = ""
    ramo: str = ""
    ur_code: str = ""
    reported_ur_code: str = ""
    plaza: str = ""
    basic: Decimal | None = None
    compensation: Decimal | None = None
    apf: str = ""
    entry: str = ""
    alta: str = ""
    notes: str = ""


@dataclass(frozen=True)
class Hint:
    institution: str
    unit: str
    start: date
    end: date | None
    pct: Decimal | None = None


@dataclass(frozen=True)
class Reconciliation:
    rows: tuple[tuple, ...]
    issues: tuple[tuple, ...]
    evidence: tuple[tuple, ...]
    identity: str
    method: str = "integral"
