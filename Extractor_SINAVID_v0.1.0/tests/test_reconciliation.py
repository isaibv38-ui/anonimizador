"""Synthetic reconciliation cases, without personal histories."""
import csv
import json
import random
import tempfile
import unittest
from concurrent.futures import Future
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

from extractor_sinavid.domain.models import Page, Period, Result
from extractor_sinavid.reconciliation import reconcile_documents, reconcile
from extractor_sinavid.reconciliation.export import export_table, TABLES
from extractor_sinavid.reconciliation.models import Evidence, Hint, HEADERS
from extractor_sinavid.reconciliation.normalization import Equivalence, read_equivalences, read_pef
from extractor_sinavid.reconciliation.sources import read_rusp, read_sinavid
from extractor_sinavid.rusp.trajectory import analyze_rusp_rows
from extractor_sinavid.presentation.reconciliation_tab import ReconciliationTab

D = date.fromisoformat
M = Decimal
ID = "AAAA800101HDFBBB01"  # structurally valid synthetic identifier, no real person
OTHER = "BBBB800101HDFBBB02"
VERIFIED = "VERIFICADA_IDENTIFICADOR"
HEADER = ("institucion", "nombre_puesto", "sueldo_base_tab", "compensacion_garantizada", "anio", "mes", "quincena",
          "ur_reportada", "nivel_tab_pagado", "fecha_ingreso_apf", "fecha_ingreso_institucion", "fecha_alta_ultimo_puesto",
          "id_ramo", "id_ur", "id_ur_reportada", "curp")


def raw(month, q, *, year=2024, inst="Institucion A", puesto="Analista", nivel="N21", basic=100, comp=50,
        ur="Area A", alta="01/01/2020", identity=ID):
    return (inst, puesto, basic, comp, year, month, q, ur, nivel, "01/01/2010", "01/01/2020", alta,
            "01", "U1", "U2", identity)


def period(start, end, *, inst="Institución A", unit="Nomina A", basic=100, page=1):
    return Period(inst, D(start), D(end) if end else None, page, "", M(basic), unit)


def doc(*periods, identity=ID, ocr=False):
    return Result([Page(1, "CURP: " + identity if identity else "", used_ocr=ocr)], list(periods), [])


def run(periods, *rows, **kwargs):
    return reconcile_documents(doc(*periods), [HEADER, *rows], **kwargs)


class ReconciliationTest(unittest.TestCase):
    def test_original_quincena_and_last_metadata(self):
        a, b = raw(2, 2), raw(3, 1, basic=120, alta="01/02/2024")
        r = run([period("2024-02-01", "2024-02-29")], a, b)
        self.assertEqual(len(r.rows), 1)
        t = r.rows[0]
        self.assertEqual((t[3], t[4], t[5], t[13]), (D("2024-02-01"), D("2024-02-29"), M(170), "B"))
        self.assertEqual(t[12], "01/02/2024")
        self.assertEqual(len(r.evidence), 3)
        self.assertIn("FECHA_DECLARADA_MODIFICADA", {i[0] for i in r.issues})
        self.assertIn("DIFERENCIA_SUELDO_BASE", {i[0] for i in r.issues})
        self.assertEqual(analyze_rusp_rows([HEADER, a, b]).source_rows, (HEADER, a, b))

    def test_no_fill_missing_quincenas_or_current(self):
        r = run([period("2024-01-01", "2024-03-31")], raw(1, 2), raw(3, 2))
        self.assertEqual([(t[3], t[4], t[6]) for t in r.rows], [
            (D("2024-01-01"), D("2024-01-15"), "RUSP / SINAVID"),
            (D("2024-01-16"), D("2024-02-29"), "SINAVID"),
            (D("2024-03-01"), D("2024-03-15"), "RUSP / SINAVID"),
            (D("2024-03-16"), D("2024-03-31"), "SINAVID")])
        self.assertEqual(r.rows[1][2], "No identificado")

    def test_identity_not_checked(self):
        p = period("2024-02-01", "2024-02-15")
        for identity in (ID, OTHER, ""):
            r = run([p], raw(2, 2, identity=identity))
            self.assertEqual(r.rows[0][13], "B")
            self.assertEqual(r.identity, "NO_VERIFICADA")
            self.assertIn("IDENTIDAD_NO_VERIFICADA", {i[0] for i in r.issues})
            self.assertNotIn(ID, str(r))
            self.assertNotIn(OTHER, str(r))
        # The old manual flag is accepted but does not change the outcome.
        self.assertEqual(run([p], raw(2, 2, identity=OTHER), manual=True),
                         run([p], raw(2, 2, identity=OTHER)))
        mixed = run([p], raw(2, 2), raw(3, 1, identity=OTHER))
        self.assertEqual(mixed.identity, "NO_VERIFICADA")

    def test_ambiguous_same_institution_never_assigns(self):
        p = period("2024-02-01", "2024-02-15")
        r = run([p], raw(2, 2), raw(2, 2, puesto="Jefe"))
        self.assertEqual(len(r.rows), 3)
        self.assertEqual({t[13] for t in r.rows}, {"E"})
        self.assertNotIn("RUSP / SINAVID", {t[6] for t in r.rows})
        self.assertIn("CORRESPONDENCIA_AMBIGUA", {i[0] for i in r.issues})

    def test_identical_duplicates_and_conflicting_values(self):
        p = period("2024-02-01", "2024-02-15")
        a = raw(2, 2)
        r = run([p], a, a)
        self.assertEqual(len(r.rows), 1)
        self.assertEqual(len(r.evidence), 3)
        r = run([p], a, raw(2, 2, basic=101))
        self.assertEqual({t[13] for t in r.rows}, {"E"})
        self.assertTrue(all(t[5] is None for t in r.rows))

    def test_partial_coverage_and_ocr(self):
        r = run([period("2024-02-05", "2024-02-15")], raw(2, 2))
        self.assertEqual([(t[6], t[13]) for t in r.rows], [("RUSP", "C"), ("RUSP / SINAVID", "B")])
        s = doc(period("2024-02-01", "2024-02-15"), ocr=True)
        self.assertEqual(reconcile_documents(s, [HEADER, raw(2, 2)]).rows[0][13], "B")

    def test_catalog_suggestions_and_scoped_approval(self):
        p = period("2024-02-01", "2024-02-29", inst="SIGLA A")
        pef = (("01", 2024, 2024, "institucion matriz", "sigla a"),)
        r = run([p], raw(2, 2), raw(3, 1), pef=pef)
        self.assertNotIn("RUSP / SINAVID", {t[6] for t in r.rows})
        self.assertIn("EQUIVALENCIA_PENDIENTE", {i[0] for i in r.issues})
        eq = Equivalence("SIGLA A", "Institucion A", D("2024-02-01"), D("2024-02-15"), "Revisado")
        r = run([p], raw(2, 2), raw(3, 1), pef=pef, equivalences=[eq])
        paired = [t for t in r.rows if t[6] == "RUSP / SINAVID"]
        self.assertEqual([(t[3], t[4]) for t in paired], [(D("2024-02-01"), D("2024-02-15"))])

    def test_approved_unit_mapping_resolves_only_its_scope(self):
        p = period("2024-02-01", "2024-02-15")
        eq = Equivalence("Institución A", "Institucion A", D("2024-02-01"), D("2024-02-15"), "Revisado", "Nomina A", "Area A")
        r = run([p], raw(2, 2), raw(2, 2, puesto="Jefe", ur="Area B"), equivalences=[eq])
        self.assertEqual({(t[2], t[6]) for t in r.rows}, {("Analista", "RUSP / SINAVID"), ("Jefe", "RUSP")})

    def test_level_and_salary_indication(self):
        s = doc(period("2024-02-01", "2024-02-15"), period("2024-02-16", "2024-02-29", basic=150))
        rs, _ = read_rusp([HEADER, raw(2, 2), raw(3, 1, nivel="N22")])
        ss = read_sinavid(s, None)
        hint = Hint("Institución A", "Nomina A", D("2024-02-16"), D("2024-02-29"), M(50))
        r = reconcile(ss, rs, VERIFIED, hints=[hint])
        self.assertEqual([t[9] for t in r.rows], ["N21", "N22"])
        self.assertIn("CAMBIO_RUSP_REPORTADO", {i[0] for i in r.issues})
        self.assertTrue(any("coincide con cambio RUSP" in i[4] for i in r.issues))
        only = reconcile(ss, rs[:1], VERIFIED, hints=[hint])
        self.assertEqual(only.rows[-1][13], "D")
        self.assertEqual(only.rows[-1][2], "No identificado")

    def test_same_position_salary_hint_does_not_split(self):
        s = doc(period("2024-02-01", "2024-02-15"), period("2024-02-16", "2024-02-29", basic=150))
        rs, _ = read_rusp([HEADER, raw(2, 2), raw(3, 1)])
        hint = Hint("Institución A", "Nomina A", D("2024-02-16"), None, M(50))
        r = reconcile(read_sinavid(s, None), rs, VERIFIED, hints=[hint])
        self.assertEqual(len(r.rows), 1)
        self.assertTrue(any("posible retabulación" in i[4] for i in r.issues))

    def test_open_cutoff_and_global_union_gaps(self):
        p = period("2024-01-01", None)
        with self.assertRaisesRegex(ValueError, "fecha de corte"):
            run([p], raw(3, 2))
        r = run([p], raw(3, 2), cutoff=D("2024-01-31"))
        gap = [i for i in r.issues if i[0] == "SIN_EVIDENCIA"]
        self.assertEqual([(i[1], i[2]) for i in gap], [(D("2024-02-01"), D("2024-02-29"))])
        self.assertEqual(r.rows[0][4], D("2024-01-31"))
        self.assertIsNone(r.evidence[0][5])

    def test_no_salary_or_compensation_invented(self):
        r = run([period("2024-02-01", "2024-02-15")], raw(2, 2, basic=None, comp=None))
        self.assertEqual(r.rows[0][5], M(100))
        self.assertIn("Sueldo básico SINAVID", r.rows[0][7])

    def test_export_and_review_notes(self):
        r = run([period("2024-02-01", "2024-02-15")], raw(2, 2, puesto="=FORMULA()"))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for key, headers in TABLES.items():
                target = root / (key + ".csv")
                export_table(r, key, target, {0: "Revisado"})
                with target.open(encoding="utf-8-sig", newline="") as stream:
                    rows = list(csv.reader(stream))
                self.assertEqual(rows[0], list(headers) + (["revision_manual"] if key == "issues" else []))
                self.assertTrue(all(len(row) == len(rows[0]) for row in rows))
                if key == "rows":
                    self.assertEqual(rows[1][2], "'=FORMULA()")
                self.assertNotIn(ID, target.read_text())
                with self.assertRaises(FileExistsError):
                    export_table(r, key, target)

    def test_catalog_files_require_approval_and_fiscal_years(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cat.json"
            row = dict(sinavid="A", rusp="B", inicio="2024-01-01", fin="2024-12-31", justificacion="Revisado", aprobada=False)
            path.write_text(json.dumps({"equivalencias": [row]}))
            with self.assertRaises(ValueError):
                read_equivalences(path)
            row["aprobada"] = True
            path.write_text(json.dumps({"equivalencias": [row]}))
            self.assertEqual(len(read_equivalences(path)), 1)
            path.write_text(json.dumps({"metadata": {"ejercicio_de_corte": 2026}, "ramos": [{"id_ramo": "01", "historial": [{"inicio": 2020, "fin": None, "nombre": "A", "siglas": "A"}]}]}))
            self.assertEqual(read_pef(path)[0][:3], ("01", 2020, 2026))

    def test_randomized_day_level_traceability(self):
        rng = random.Random(2026)
        origin = D("2024-01-01")
        day = timedelta(days=1)
        for _ in range(100):
            records = []
            for i in range(12):
                source = "SINAVID" if i < 6 else "RUSP"
                start = origin + rng.randrange(25) * day
                end = start + rng.randrange(1, 12) * day
                records.append(Evidence(str(i), source, str(i), rng.choice(("A", "B")),
                                        rng.choice(("U1", "U2")), start, end, start, end,
                                        position="Puesto A" if source == "RUSP" else "", level="N21", basic=M(100)))
            result = reconcile(records[:6], records[6:], VERIFIED)
            linked = {}
            for row in result.evidence:
                days = linked.setdefault(row[1], [])
                days.extend(row[8] + i * day for i in range((row[9] - row[8]).days + 1))
            for e in records:
                expected = [e.start + i * day for i in range((e.end - e.start).days + 1)]
                self.assertEqual(sorted(linked[e.ref]), expected)
            self.assertTrue(all(len(row) == len(HEADERS) for row in result.rows))

    def test_detector_reused_automatically(self):
        r = run([period("2024-02-01", "2024-02-15"), period("2024-02-16", "2024-02-29", basic=150)], raw(2, 2), raw(3, 1, nivel="N22"))
        self.assertTrue(any("coincide con cambio RUSP" in i[4] for i in r.issues))

    def test_cutoff_reset_for_new_sources(self):
        tab = ReconciliationTab.__new__(ReconciliationTab)
        tab.cutoff, tab.invalidate = Mock(), Mock()
        tab.source_changed(sinavid=True)
        tab.cutoff.set.assert_called_once_with("")
        tab.invalidate.assert_called_once()

    def test_desktop_discards_old_result(self):
        tab = ReconciliationTab.__new__(ReconciliationTab)
        tab.generation = 5
        tab.result = None
        future = Future()
        future.set_result(run([period("2024-02-01", "2024-02-15")], raw(2, 2)))
        tab.poll(future, 4)
        self.assertIsNone(tab.result)
        tab.generate_button, tab.notebook, tab.status = Mock(), Mock(), Mock()
        tab.tables = {key: (Mock(), Mock()) for key in TABLES}
        for table, _ in tab.tables.values():
            table.get_children.return_value = ()
        tab.poll(future, 5)
        self.assertEqual(tab.result, future.result())
        self.assertEqual(tab.tables["rows"][0].insert.call_count, 1)
        tab.invalidate()
        self.assertIsNone(tab.result)
        self.assertEqual(tab.generation, 6)


if __name__ == "__main__":
    unittest.main()
