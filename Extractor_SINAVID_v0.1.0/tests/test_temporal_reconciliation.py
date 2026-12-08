"""Regression and invariants for date-only reconciliation."""
from collections import Counter
from concurrent.futures import Future
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
import random
import unittest
from unittest.mock import Mock, patch

from extractor_sinavid.reconciliation import reconcile_documents, reconcile
from extractor_sinavid.reconciliation.models import Evidence, HEADERS, Hint
from extractor_sinavid.reconciliation.normalization import Equivalence
from extractor_sinavid.presentation.reconciliation_tab import ReconciliationTab
from test_reconciliation import raw, period, doc, HEADER

D = date.fromisoformat
DAY = timedelta(days=1)


def run(periods, *rows, **kwargs):
    return reconcile_documents(doc(*periods), [HEADER, *rows], method="temporal", **kwargs)


def evidence(ref, start, end, source, name="Institucion A"):
    return Evidence(ref, source, ref, name, "Unidad", D(start), D(end), D(start), D(end),
                    position="Analista" if source == "RUSP" else "", level="N21", basic=Decimal(100))


class TemporalTest(unittest.TestCase):
    def test_names_and_salary_not_matching_criteria(self):
        p = period("2024-02-01", "2024-02-29", inst="Nombre SINAVID", basic=300)
        a, b = raw(2, 2, inst="Nombre RUSP"), raw(3, 1, inst="Nombre RUSP", basic=9999)
        with patch("extractor_sinavid.sinavid.positions.analyze_positions", side_effect=AssertionError("Not used")):
            result = run([p], a, b)
        self.assertEqual(result.method, "temporal")
        self.assertEqual(len(result.rows), 1)
        row = result.rows[0]
        self.assertEqual((row[1], row[3], row[4], row[5], row[6], row[13]),
                         ("Nombre RUSP", D("2024-02-01"), D("2024-02-29"), Decimal(10049), "RUSP / SINAVID", "B"))
        self.assertIn("Nombre SINAVID", row[7])
        self.assertNotIn("DIFERENCIA_SUELDO_BASE", {i[0] for i in result.issues})
        self.assertNotIn("INDICIO_SINAVID", {i[0] for i in result.issues})
        integral = reconcile_documents(doc(p), [HEADER, a, b])
        self.assertNotIn("RUSP / SINAVID", {t[6] for t in integral.rows})

    def test_intersections_and_source_only(self):
        s = period("2024-02-05", "2024-02-20", inst="S")
        result = run([s], raw(2, 2, inst="R"), raw(3, 1, inst="R", puesto="Jefe"))
        self.assertEqual([(x[2], x[3], x[4], x[6]) for x in result.rows], [
            ("Analista", D("2024-02-01"), D("2024-02-04"), "RUSP"),
            ("Analista", D("2024-02-05"), D("2024-02-15"), "RUSP / SINAVID"),
            ("Jefe", D("2024-02-16"), D("2024-02-20"), "RUSP / SINAVID"),
            ("Jefe", D("2024-02-21"), D("2024-02-29"), "RUSP")])
        coverage = [i for i in result.issues if i[0] == "COBERTURA_TEMPORAL"]
        self.assertEqual(len(coverage), 2)
        self.assertIn("68.75%", coverage[0][4])
        self.assertIn("73.33%", coverage[0][4])

    def test_coverage_kinds(self):
        cases = [("2024-02-01", "2024-02-15", "Exacta"),
                 ("2024-01-01", "2024-02-29", "RUSP contenido en SINAVID"),
                 ("2024-02-03", "2024-02-07", "SINAVID contenido en RUSP"),
                 ("2024-02-05", "2024-02-20", "Parcial")]
        for start, end, label in cases:
            with self.subTest(label=label):
                result = run([period(start, end)], raw(2, 2))
                detail = next(i[4] for i in result.issues if i[0] == "COBERTURA_TEMPORAL")
                self.assertTrue(detail.startswith(label + ":"))

    def test_ambiguous_even_with_matching_institution_or_duplicates(self):
        p = period("2024-02-01", "2024-02-15")
        a = raw(2, 2)
        for b in (raw(2, 2, inst="Otra", puesto="Jefe"), a):
            result = run([p], a, b)
            self.assertEqual(len(result.rows), 3)
            self.assertTrue(all(t[13] == "E" and t[5] is None for t in result.rows))
            self.assertNotIn("RUSP / SINAVID", {t[6] for t in result.rows})
            self.assertEqual(len(result.evidence), 3)
        result = run([p, replace(p, institution="Otra")], a)
        self.assertEqual(len(result.rows), 3)
        self.assertEqual({t[13] for t in result.rows}, {"E"})

    def test_adjacent_without_overlap_tolerance_does_not_link(self):
        p = period("2024-02-01", "2024-02-15")
        result = run([p], raw(3, 2), tolerance_days=15)
        self.assertEqual({t[6] for t in result.rows}, {"SINAVID", "RUSP"})
        self.assertTrue(any(i[0] == "LIMITES_TEMPORALES_CERCANOS" for i in result.issues))
        self.assertTrue(any(i[0] == "SIN_EVIDENCIA" and i[1] == D("2024-02-16") and i[2] == D("2024-02-29") for i in result.issues))
        strict = run([p], raw(3, 2), tolerance_days=14)
        self.assertEqual(result.rows, strict.rows)
        self.assertNotIn("LIMITES_TEMPORALES_CERCANOS", {i[0] for i in strict.issues})
        zero = run([p], raw(3, 2), tolerance_days=0)
        self.assertEqual(zero.rows, result.rows)
        for value in (-1, 31, 1.5, True):
            with self.assertRaisesRegex(ValueError, "tolerancia"):
                run([p], raw(3, 2), tolerance_days=value)

    def test_original_quincena_no_filling_and_cutoff(self):
        p = period("2024-01-01", None)
        with self.assertRaisesRegex(ValueError, "fecha de corte"):
            run([p], raw(2, 2))
        result = run([p], raw(1, 2), raw(3, 2), cutoff=D("2024-03-20"))
        self.assertEqual([(t[3], t[4], t[6]) for t in result.rows], [
            (D("2024-01-01"), D("2024-01-15"), "RUSP / SINAVID"),
            (D("2024-01-16"), D("2024-02-29"), "SINAVID"),
            (D("2024-03-01"), D("2024-03-15"), "RUSP / SINAVID"),
            (D("2024-03-16"), D("2024-03-20"), "SINAVID")])
        self.assertIsNone(next(e for e in result.evidence if e[2] == "SINAVID")[5])

    def test_catalog_and_salary_hints_ignored(self):
        s = evidence("S", "2024-02-01", "2024-02-15", "SINAVID", "Distinta")
        r = evidence("R", "2024-02-01", "2024-02-15", "RUSP", "Otra")
        result = reconcile([s], [r], "NO_VERIFICADA", method="temporal")
        eq = Equivalence("Distinta", "Tercera", s.start, s.end, "Prueba")
        hint = Hint("Distinta", "Unidad", s.start, s.end, Decimal(50))
        with patch("extractor_sinavid.reconciliation.consolidation.link_reason", side_effect=AssertionError("Not used")), patch("extractor_sinavid.reconciliation.consolidation.suggestion", side_effect=AssertionError("Not used")):
            other = reconcile([s], [r], "NO_VERIFICADA", method="temporal", equivalences=[eq], hints=[hint], pef=[None])
        self.assertEqual(result, other)

    def test_randomized_conservation_and_exclusive_matching(self):
        rng = random.Random(2026)
        origin = D("2024-01-01")
        for _ in range(100):
            records = []
            for n in range(12):
                source = "SINAVID" if n < 6 else "RUSP"
                start = origin + rng.randrange(30) * DAY
                end = start + rng.randrange(1, 10) * DAY
                records.append(evidence(str(n), str(start), str(end), source, rng.choice(("A", "B"))))
            result = reconcile(records[:6], records[6:], "NO_VERIFICADA", method="temporal")
            counts = Counter((e[1], e[8] + i*DAY) for e in result.evidence for i in range((e[9]-e[8]).days+1))
            expected = Counter((e.ref, e.start + i*DAY) for e in records for i in range((e.end-e.start).days+1))
            self.assertEqual(counts, expected)
            self.assertTrue(all(len(t) == len(HEADERS) for t in result.rows))
            for row in result.rows:
                if row[6] == "RUSP / SINAVID":
                    for i in range((row[4]-row[3]).days+1):
                        day = row[3] + i*DAY
                        self.assertEqual(sum(e.start <= day <= e.end for e in records[:6]), 1)
                        self.assertEqual(sum(e.start <= day <= e.end for e in records[6:]), 1)

    def test_desktop_mode_change_and_dispatch(self):
        tab = ReconciliationTab.__new__(ReconciliationTab)
        for name in ("method", "tolerance", "cutoff", "eq_button", "pef_button", "tolerance_input", "generate_button", "status", "pool", "frame"):
            setattr(tab, name, Mock())
        tab.method.get.return_value = "temporal"
        tab.tolerance.get.return_value = "15"
        tab.cutoff.get.return_value = ""
        tab.invalidate = Mock()
        tab.generation = 1
        tab.equivalences, tab.pef = (), ()
        s = doc(period("2024-02-01", "2024-02-15"))
        r = Mock(source_rows=(HEADER, raw(2, 2)))
        tab.get_sources = lambda: (s, r, None)
        tab.method_changed()
        tab.eq_button.configure.assert_called_with(state="disabled")
        tab.tolerance_input.configure.assert_called_with(state="normal")
        tab.generate()
        self.assertEqual(tab.pool.submit.call_args.kwargs["method"], "temporal")
        self.assertEqual(tab.pool.submit.call_args.kwargs["tolerance_days"], 15)
        tab.method.get.return_value = "integral"
        tab.method_changed()
        tab.eq_button.configure.assert_called_with(state="normal")
        tab.tolerance_input.configure.assert_called_with(state="disabled")
        tab.generate()
        self.assertEqual(tab.pool.submit.call_args.kwargs["method"], "integral")
        self.assertEqual(tab.invalidate.call_count, 4)


if __name__ == "__main__":
    unittest.main()
