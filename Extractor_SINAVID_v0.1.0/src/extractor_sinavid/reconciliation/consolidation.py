"""Deterministic interval reconciliation. No fuzzy match can create a link."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from .models import Evidence, Reconciliation
from .normalization import link_reason, norm, suggestion
from .temporal import coverage_detail, nearby_issues, validate_tolerance

DAY = timedelta(days=1)


def s_key(e):
    return norm(e.institution), norm(e.unit) or e.ref


def r_key(e):
    return (norm(e.institution), norm(e.unit), norm(e.position) or e.ref, norm(e.level),
            e.ramo, e.ur_code, e.reported_ur_code, e.plaza)


def _group(records, key):
    groups = defaultdict(list)
    for e in records:
        groups[key(e)].append(e)
    return dict(groups)


def _signature(e):
    return (e.original_start, e.original_end, e.basic, e.compensation, e.apf, e.entry, e.alta)


def _conflict(records):
    return len({_signature(e) for e in records}) > 1


def _covers(records, start, end):
    frontier = start
    for e in sorted(records, key=lambda e: e.start):
        if e.end < frontier:
            continue
        if e.start > frontier:
            return False
        frontier = e.end + DAY
        if frontier > end:
            return True
    return False


def _refs(records):
    return ", ".join(sorted({e.ref for e in records}))


def _latest(records):
    return max(records, key=lambda e: (e.end, e.start, e.ref)) if records and not _conflict(records) else None


def _salary(s, r):
    if r and r.basic is not None and r.compensation is not None:
        return r.basic + r.compensation, "Sueldo RUSP: base + compensación, último registro del tramo"
    if r and r.basic is not None:
        return r.basic, "Sueldo básico RUSP; compensación no informada"
    if s and s.basic is not None:
        return s.basic, "Sueldo básico SINAVID, último registro del tramo"
    return None, "Sueldo no informado o ambiguo"


@dataclass
class _Draft:
    start: date
    end: date
    s: list[Evidence]
    r: list[Evidence]
    grade: str
    reason: str
    notes: set[str] = field(default_factory=set)
    members: dict = field(default_factory=dict)

    def __post_init__(self):
        self.members.update((e.ref, e) for e in self.s + self.r)

    def extend(self, newer):
        self.end = newer.end
        self.s, self.r = newer.s, newer.r
        self.notes.update(newer.notes)
        self.members.update(newer.members)


def reconcile(sinavid, rusp, identity, *, equivalences=(), pef=(), hints=(), initial_issues=(), method="integral", tolerance_days=15):
    """Split at actual source boundaries; merge only adjacent equivalent slices.

    A/B corroborate institutional/temporal evidence, not a legally verified job.
    C is one source, D a SINAVID-only movement hypothesis, E an ambiguity.
    """
    if identity not in ("VERIFICADA_IDENTIFICADOR", "CONFIRMADA_MANUALMENTE", "NO_VERIFICADA"):
        raise ValueError("Estado de evidencia de identidad desconocido.")
    if method not in ("integral", "temporal"):
        raise ValueError("Método de conciliación desconocido.")
    temporal = method == "temporal"
    if temporal:
        validate_tolerance(tolerance_days)
        equivalences, pef, hints = (), (), ()
    s_all, r_all = list(sinavid), list(rusp)
    all_records = s_all + r_all
    if not all_records:
        raise ValueError("No hay evidencia laboral para conciliar.")
    if len({e.ref for e in all_records}) != len(all_records):
        raise ValueError("Referencias de origen duplicadas.")
    if any(e.end < e.start or e.end == date.max or e.start == date.min for e in all_records):
        raise ValueError("Intervalo de evidencia inválido.")
    if any(e.source != "SINAVID" for e in s_all) or any(e.source != "RUSP" for e in r_all):
        raise ValueError("Fuente de evidencia incorrecta.")
    equivalences, pef, hints = tuple(equivalences), tuple(pef), tuple(hints)
    starts, stops = defaultdict(list), defaultdict(list)
    for e in all_records:
        starts[e.start].append(e)
        stops[e.end + DAY].append(e.ref)
    lo, hi = min(starts), max(stops)
    boundaries = set(starts) | set(stops)
    for eq in equivalences:
        boundaries.update(v for v in (eq.start, eq.end + DAY if eq.end < date.max else hi) if lo < v < hi)
    for h in hints:
        boundaries.update(v for v in (h.start, h.end + DAY if h.end and h.end < date.max else hi) if lo < v < hi)
    # Fiscal-year boundaries make historical catalog suggestions date-correct.
    boundaries.update(date(y, 1, 1) for y in range(lo.year + 1, hi.year + 1) if date(y, 1, 1) < hi)
    points = sorted(boundaries)
    active = {}
    drafts, latest = [], {}
    issues = list(initial_issues)
    s_index = _group(s_all, s_key) if not temporal else {}
    linked_days = defaultdict(int)
    source_refs = {e.ref: e for e in all_records}

    def issue(kind, start, end, records, detail):
        issues.append((kind, start, end, _refs(records), detail))

    def emit(start, end, s, r, grade, reason, notes, marker=None):
        # Salary changes do not themselves split a corroborated position.
        key = (s_key(s[0]) if s else (), r_key(r[0]) if r else (), grade, reason, marker)
        if temporal and grade == "E":
            # Each ambiguous original is retained, even when its descriptive fields match another.
            key = (*key, tuple(e.ref for e in s + r))
        notes = set(notes)
        if temporal:
            notes.add("Método temporal: instituciones, identidad y puesto no validados por el cruce")
        notes.update(e.notes for e in s + r if e.notes)
        notes.add("Identidad: " + identity)
        if temporal and s and r:
            notes.add("Coincidencia de fechas exclusivamente; puesto e institución reportados por RUSP")
            notes.add("Institución SINAVID: " + s[0].institution)
        elif s and r:
            notes.add("Coincidencia institucional y temporal; puesto reportado por RUSP")
            if any(x.basic is not None and y.basic is not None and x.basic != y.basic for x in s for y in r):
                notes.add("Importes básicos distintos; revisar conceptos y periodicidad")
        candidate = _Draft(start, end, s, r, grade, reason, notes)
        if key in latest and latest[key].end + DAY == start:
            latest[key].extend(candidate)
        else:
            drafts.append(candidate)
            latest[key] = candidate

    for start, following in zip(points, points[1:]):
        for ref in stops[start]:
            active.pop(ref, None)
        for e in starts[start]:
            active[e.ref] = e
        end = following - DAY
        if not active:
            continue
        # Matching in temporal mode depends only on coverage and number of active source rows.
        # Descriptive source keys are used solely to consolidate adjacent output slices.
        sg = _group((e for e in active.values() if e.source == "SINAVID"), (lambda e: e.ref) if temporal else s_key)
        rg = _group((e for e in active.values() if e.source == "RUSP"), (lambda e: e.ref) if temporal else r_key)
        edges, s_links, r_links = {}, defaultdict(list), defaultdict(list)
        pending_s, pending_r = set(), set()
        for sk, ss in sg.items():
            for rk, rr in rg.items():
                reason = "Coincidencia temporal" if temporal else link_reason(ss[0], rr[0], start, end, equivalences)
                if reason:
                    edges[sk, rk] = reason
                    s_links[sk].append(rk)
                    r_links[rk].append(sk)
                elif why := suggestion(ss[0], rr[0], rr[0].original_start.year, pef):
                    pending_s.add(sk)
                    pending_r.add(rk)
                    issue("EQUIVALENCIA_PENDIENTE", start, end, ss + rr,
                          f"{ss[0].institution} / {rr[0].institution}: {why}")
        paired_s, paired_r = set(), set()
        for (sk, rk), reason in edges.items():
            ss, rr = sg[sk], rg[rk]
            if len(s_links[sk]) != 1 or len(r_links[rk]) != 1 or _conflict(ss) or _conflict(rr):
                issue("CORRESPONDENCIA_AMBIGUA", start, end, ss + rr, "No se asignó un puesto a una cotización de forma automática")
                continue
            notes = [reason]
            if temporal:
                linked_days[ss[0].ref, rr[0].ref] += (end-start).days + 1
                emit(start, end, ss, rr, "B", reason, notes)
                paired_s.add(sk)
                paired_r.add(rk)
                continue
            partial = any(not _covers(s_index[sk], e.start, e.end) for e in rr)
            if reason.startswith("Equivalencia aprobada:"):
                partial = partial or any(not any(eq.matches(ss[0], e, e.start, e.end) for eq in equivalences) for e in rr)
            if partial:
                notes.append("Cobertura SINAVID parcial de la quincena RUSP")
                issue("COBERTURA_PARCIAL", start, end, ss + rr, notes[-1])
            incomplete = not all((ss[0].unit, rr[0].position, rr[0].level, rr[0].unit))
            uncertain = any("OCR" in e.notes for e in ss)
            if incomplete:
                notes.append("Adscripción, puesto o nivel incompleto")
            grade = "B" if partial or incomplete or uncertain or identity != "VERIFICADA_IDENTIFICADOR" else "A"
            if any(x.basic is not None and y.basic is not None and x.basic != y.basic for x in ss for y in rr):
                issue("DIFERENCIA_SUELDO_BASE", start, end, ss + rr, "Importes básicos distintos; revisar conceptos y periodicidad, no se comparan con compensación")
            emit(start, end, ss, rr, grade, reason, notes)
            paired_s.add(sk)
            paired_r.add(rk)
        for sk, ss in sg.items():
            if sk in paired_s:
                continue
            ambiguous = bool(s_links[sk] or sk in pending_s or _conflict(ss))
            if temporal and len(sg) > 1:
                ambiguous = True
            matching_hints = [h for h in hints if norm(h.institution) == norm(ss[0].institution)
                              and norm(h.unit) == norm(ss[0].unit) and h.start <= start and (h.end is None or end <= h.end)]
            hint = max(matching_hints, key=lambda h: h.start) if matching_hints else None
            grade = "E" if ambiguous else "D" if hint else "C"
            notes = ["Puesto no identificado por RUSP"]
            if hint:
                notes.append("Posible cambio de puesto/nivel/retabulación SINAVID; no confirmado")
            if ambiguous:
                notes.append("Coincidencias temporales simultáneas; revisar" if temporal else "Correspondencia institucional o laboral pendiente de revisión")
            if rg and not s_links[sk]:
                notes.append("RUSP reporta otra institución o adscripción simultáneamente; revisar sin presumir conflicto")
                issue("OTRA_ADSCRIPCION_SIMULTANEA", start, end, ss + [e for rr in rg.values() for e in rr], notes[-1])
            emit(start, end, ss, [], grade, "SINAVID", notes, hint.start if hint else None)
            issue("SOLO_SINAVID" if not ambiguous else "SINAVID_REVISAR", start, end, ss, notes[0])
        for rk, rr in rg.items():
            if rk in paired_r:
                continue
            ambiguous = bool(r_links[rk] or rk in pending_r or _conflict(rr) or (not temporal and not norm(rr[0].institution)))
            if temporal and len(rg) > 1:
                ambiguous = True
            notes = ["Puesto reportado solo por RUSP; cotización no corroborada"]
            if ambiguous:
                notes.append("Coincidencias temporales simultáneas; revisar" if temporal else "Correspondencia o registros RUSP ambiguos")
            if sg and not r_links[rk]:
                notes.append("SINAVID reporta otra institución o adscripción simultáneamente; revisar sin presumir conflicto")
            emit(start, end, [], rr, "E" if ambiguous else "C", "RUSP", notes)
            issue("RUSP_REVISAR" if ambiguous else "SOLO_RUSP", start, end, rr, notes[0])

    if temporal:
        for (sref, rref), days in sorted(linked_days.items()):
            s, r = source_refs[sref], source_refs[rref]
            issue("COBERTURA_TEMPORAL", max(s.start, r.start), min(s.end, r.end), [s, r],
                  coverage_detail(s, r, days))
        issues.extend(nearby_issues(s_all, r_all, tolerance_days))

    # Global gaps are the complement of the union, never the sum of source gaps.
    frontier = lo - DAY
    for e in sorted(all_records, key=lambda e: e.start):
        if e.start > frontier + DAY:
            issues.append(("SIN_EVIDENCIA", frontier + DAY, e.start - DAY, "", "Sin registros en ninguna fuente; no acredita desempleo"))
        frontier = max(frontier, e.end)

    # Administrative and reported position/level changes from individual RUSP rows.
    transitions = []
    by_inst = _group(r_all, lambda e: norm(e.institution))
    for records in by_inst.values():
        by_start = _group(records, lambda e: e.start)
        groups = [by_start[k] for k in sorted(by_start)]
        for old, new in zip(groups, groups[1:]):
            if len({r_key(e) for e in old}) != 1 or len({r_key(e) for e in new}) != 1 or _conflict(old) or _conflict(new):
                continue
            a, b = old[0], new[0]
            if a.end + DAY != b.start:
                continue
            if r_key(a) != r_key(b):
                transitions.append((a, b))
                issue("CAMBIO_RUSP_REPORTADO", b.start, b.start, old + new,
                      f"Cambio RUSP (fecha ajustada): {a.position} / {a.level} / {a.unit} → {b.position} / {b.level} / {b.unit}")
            elif (a.apf, a.entry, a.alta) != (b.apf, b.entry, b.alta):
                issue("FECHA_DECLARADA_MODIFICADA", b.start, b.start, old + new,
                      f"APF/institución/alta: {(a.apf, a.entry, a.alta)} → {(b.apf, b.entry, b.alta)}; sin cambio de puesto/nivel/adscripción")
    for h in hints:
        ss = [e for e in s_all if norm(e.institution) == norm(h.institution) and norm(e.unit) == norm(h.unit) and e.start <= h.start <= e.end]
        if not ss:
            continue
        def matching(day):
            return [r for r in r_all if r.start <= day <= r.end and link_reason(ss[0], r, day, day, equivalences)]
        before, after = matching(h.start - DAY), matching(h.start)
        keys_before, keys_after = {r_key(e) for e in before}, {r_key(e) for e in after}
        detail = "Indicio salarial SINAVID sin cambio RUSP inequívoco; revisar"
        if len(keys_before) == len(keys_after) == 1:
            detail = ("Indicio salarial coincide con cambio RUSP reportado" if keys_before != keys_after
                      else "Indicio salarial con mismo puesto/nivel/adscripción RUSP; posible retabulación")
        if h.pct is not None:
            detail += f" ({h.pct:+.2f}%)"
        issue("INDICIO_SINAVID", h.start, h.start, ss + before + after, detail)
        near = [(a, b) for a, b in transitions if 0 < abs((b.start - h.start).days) <= 15
                and link_reason(ss[0], b, h.start, h.start, equivalences)]
        if keys_before == keys_after and len(near) == 1:
            a, b = near[0]
            issue("INDICIO_CERCANO", min(h.start, b.start), max(h.start, b.start), ss + [a, b],
                  "Cambio RUSP a no más de 15 días del indicio SINAVID; solo sugerencia, no se desplazan fechas")

    rows, evidence = [], []
    for number, d in enumerate(sorted(drafts, key=lambda x: (x.start, x.end, norm((x.r or x.s)[0].institution), r_key(x.r[0]) if x.r else ())), 1):
        identifier = f"T{number:04d}"
        s, r = _latest(d.s), _latest(d.r)
        label = (d.r or d.s)[0]
        salary, basis = _salary(s, r) if d.grade != "E" else (None, "Sueldo no seleccionado en tramo ambiguo")
        notes = "; ".join(sorted(d.notes | {basis}))
        rows.append(("Público", label.institution, label.position or "No identificado" if d.r else "No identificado", d.start, d.end,
                     salary, "RUSP / SINAVID" if d.r and d.s else label.source, notes,
                     label.unit if d.r else "", label.level if d.r else "", r.apf if r else "", r.entry if r else "", r.alta if r else "",
                     d.grade, identifier))
        for e in sorted(d.members.values(), key=lambda x: (x.source, x.start, x.ref)):
            evidence.append((identifier, e.ref, e.source, e.origin, e.original_start, e.original_end,
                             e.start, e.end, max(d.start, e.start), min(d.end, e.end), e.institution, e.unit,
                             e.position, e.level, e.ramo, e.ur_code, e.reported_ur_code, e.plaza,
                             e.basic, e.compensation, e.apf, e.entry, e.alta, e.notes))
    unique_issues = tuple(sorted(set(issues), key=lambda x: (x[1] or date.min, x[2] or date.min, x[0], x[3], x[4])))
    return Reconciliation(tuple(rows), unique_issues, tuple(evidence), identity, method)
