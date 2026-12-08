"""Date-only matching diagnostics. These suggestions never change intervals."""
from bisect import bisect_left, bisect_right
from collections import defaultdict


def validate_tolerance(value):
    if type(value) is not int or not 0 <= value <= 30:
        raise ValueError("La tolerancia temporal debe ser un entero entre 0 y 30 días.")
    return value


def coverage_detail(s, r, linked_days):
    """Coverage of original adjusted intervals, not a probability of job identity."""
    overlap = (min(s.end, r.end) - max(s.start, r.start)).days + 1
    ds, dr = (s.end - s.start).days + 1, (r.end - r.start).days + 1
    if s.start == r.start and s.end == r.end:
        kind = "Exacta"
    elif s.start <= r.start and r.end <= s.end:
        kind = "RUSP contenido en SINAVID"
    elif r.start <= s.start and s.end <= r.end:
        kind = "SINAVID contenido en RUSP"
    else:
        kind = "Parcial"
    return (f"{kind}: {overlap} días de intersección; cobertura SINAVID {100*overlap/ds:.2f}%; "
            f"cobertura RUSP {100*overlap/dr:.2f}%; {linked_days} días vinculados sin ambigüedad. "
            "Porcentajes temporales, no de confianza; no valida institución ni puesto.")


def nearby_issues(sinavid, rusp, tolerance):
    """Index date boundaries to avoid scanning every pair of distant records."""
    if not validate_tolerance(tolerance):
        return []
    indexes = {}
    for edge in ("start", "end"):
        entries = sorted((getattr(r, edge).toordinal(), r.ref, r) for r in rusp)
        indexes[edge] = ([entry[0] for entry in entries], entries)
    result = []
    for s in sinavid:
        candidates = defaultdict(set)
        records = {}
        for left, right, label in (("start", "start", "inicios"), ("end", "end", "términos"),
                                   ("start", "end", "inicio SINAVID / término RUSP"),
                                   ("end", "start", "término SINAVID / inicio RUSP")):
            ordinal = getattr(s, left).toordinal()
            values, entries = indexes[right]
            lo, hi = bisect_left(values, ordinal-tolerance), bisect_right(values, ordinal+tolerance)
            for day, ref, r in entries[lo:hi]:
                distance = abs(day-ordinal)
                if not distance:
                    continue
                disjoint = s.end < r.start or r.end < s.start
                if left != right and not disjoint:
                    continue
                candidates[ref].add(f"{label}: {distance} días")
                records[ref] = r
        for ref, details in sorted(candidates.items()):
            r = records[ref]
            start, end = max(s.start, r.start), min(s.end, r.end)
            if end < start:
                start, end = end, start
            result.append(("LIMITES_TEMPORALES_CERCANOS", start, end, f"{s.ref}, {r.ref}",
                           "; ".join(sorted(details)) + ". Solo sugerencia; no se desplazan fechas ni se confirma un empleo."))
    return result
