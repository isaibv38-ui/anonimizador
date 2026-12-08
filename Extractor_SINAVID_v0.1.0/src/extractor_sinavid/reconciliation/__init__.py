"""Independent, evidence-preserving SINAVID / RUSP reconciliation."""
from .consolidation import reconcile
from .sources import prepare, hints_from_frame


def reconcile_documents(sinavid_result, rusp_rows, *, cutoff=None, manual=False, equivalences=(), pef=(), positions_frame=None):
    # manual remains accepted for compatibility; identity is not checked.
    s, r, identity, issues = prepare(sinavid_result, rusp_rows, cutoff)
    if positions_frame is None:
        from ..sinavid.positions import analyze_positions
        positions_frame, _ = analyze_positions(sinavid_result.periods)
    return reconcile(s, r, identity, equivalences=equivalences, pef=pef,
                     hints=hints_from_frame(positions_frame), initial_issues=issues)
