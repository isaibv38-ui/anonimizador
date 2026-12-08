"""Conservative identity gate. Never export the actual identifiers."""
import re

from .normalization import norm

PATTERNS = {
    "curp": r"[A-Z]{4}[0-9]{6}[A-Z]{6}[A-Z0-9][0-9]",
    "rfc": r"[A-Z\u00d1&]{4}[0-9]{6}[A-Z0-9]{3}",
}
GENERIC = {"XAXX010101000", "XEXX010101000"}


def valid(kind, value):
    value = str(value or "").strip().upper()
    return value if value not in GENERIC and re.fullmatch(PATTERNS[kind], value) else ""


def sinavid_ids(pages):
    result = {kind: set() for kind in PATTERNS}
    for page in pages:
        for kind, pattern in PATTERNS.items():
            # Only a value directly adjacent to a labelled field, not an arbitrary ID in prose.
            for match in re.finditer(r"\b" + kind + r"\s*:?\s*(" + pattern + r")\b", page.text, re.I):
                if value := valid(kind, match[1]):
                    result[kind].add(value)
    return result


def verify_identity(sinavid, rusp_rows, manual=False):
    """Each RUSP row needs a shared valid ID for automatic validation.

    Conflicting IDs/multiple people block even when manual is selected. Manual
    confirmation covers missing/invalid identifiers, never known contradictions.
    """
    shared = {}
    for kind in PATTERNS:
        left = set(sinavid.get(kind, ()))
        right_raw = {str(row.get(kind) or "").strip().upper() for row in rusp_rows} - {"", *GENERIC}
        right = {v for value in right_raw if (v := valid(kind, value))}
        if len(left) > 1 or len(right_raw) > 1:
            raise ValueError("Identidad ambigua: hay identificadores diferentes en un mismo documento.")
        if left and right and left != right:
            raise ValueError("Los identificadores de SINAVID y RUSP no coinciden. Revise el expediente.")
        shared[kind] = left & right
    if rusp_rows and all(any(valid(kind, row.get(kind)) in shared[kind] for kind in PATTERNS) for row in rusp_rows):
        return "VERIFICADA_IDENTIFICADOR"
    if len({norm(row.get("name")) for row in rusp_rows if norm(row.get("name"))}) > 1:
        raise ValueError("RUSP contiene nombres diferentes sin identidad comprobada; separe los expedientes.")
    if not manual:
        raise ValueError("No se pudo comprobar la identidad en todas las filas. Verifique los documentos y confirme manualmente.")
    return "CONFIRMADA_MANUALMENTE"
