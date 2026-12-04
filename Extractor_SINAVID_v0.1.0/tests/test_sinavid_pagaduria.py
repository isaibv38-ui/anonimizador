"""Synthetic institution/pagaduria hierarchies; no real document data."""
from copy import deepcopy
import unittest

from extractor_sinavid.sinavid.parser import SinavidParser
from test_sinavid_parser import block, cell, document, headings, history, row


class SinavidPagaduriaTest(unittest.TestCase):
    def setUp(self):
        self.parser = SinavidParser()

    def test_indented_pagaduria_is_distinct_from_institution(self):
        source = document(
            block(cell("Historial de Cotización", 180, 20)),
            block(cell("CONGRESO DE EJEMPLO (CE)", 30, 45)),
            block(cell("AUDITORÍA DE PRUEBA", 45, 60)), headings(85),
            row("01/01/2018", "31/12/2018", "$6,400.25", 110),
        )
        for scale in (1, 1.7):
            with self.subTest(scale=scale):
                data = deepcopy(source)
                data["pages"][0]["blocks"].reverse()
                for item in data["pages"][0]["blocks"]:
                    for line in item["lines"]:
                        for word in line["words"]:
                            for coordinate in ("x0", "x1", "y0", "y1"):
                                word[coordinate] = word[coordinate] * scale + 25
                before = deepcopy(data)
                periods, warnings = self.parser.parse_json(data)
                self.assertFalse(warnings)
                self.assertEqual([(p.institution, p.payroll_unit) for p in periods],
                                 [("CONGRESO DE EJEMPLO", "AUDITORÍA DE PRUEBA")])
                self.assertEqual(data, before)

    def test_identical_names_remain_present_in_both_fields(self):
        periods, warnings = self.parser.parse_json(
            history(row("01/01/2018", "31/12/2018", "$6,400.25", 110)))
        self.assertFalse(warnings)
        self.assertEqual(periods[0].institution, "INSTITUTO DE PRUEBA")
        self.assertEqual(periods[0].payroll_unit, "INSTITUTO DE PRUEBA")

    def test_missing_pagaduria_and_wrapped_institution_are_not_invented(self):
        centered = lambda text, y: cell(text, 350 - len(text) * 2.5, y)
        variants = [
            (block(cell("UNIVERSIDAD DE EJEMPLO", 30, 45)),),
            (block(cell("UNIVERSIDAD", 30, 45)), block(cell("DE EJEMPLO", 30, 60))),
            (block(centered("UNIVERSIDAD", 45)), block(centered("DE EJEMPLO", 60))),
        ]
        for lines in variants:
            with self.subTest(lines=len(lines)):
                periods, warnings = self.parser.parse_json(document(
                    block(cell("Historial de Cotización", 180, 20)), *lines, headings(85),
                    row("01/01/2018", "31/12/2018", "$6,400.25", 110)))
                self.assertFalse(warnings)
                self.assertEqual(periods[0].institution, "UNIVERSIDAD DE EJEMPLO")
                self.assertIsNone(periods[0].payroll_unit)

    def test_both_hierarchy_levels_can_wrap(self):
        periods, warnings = self.parser.parse_json(document(
            block(cell("Historial de Cotización", 180, 20)),
            block(cell("CONGRESO", 30, 45)), block(cell("DE EJEMPLO", 30, 60)),
            block(cell("AUDITORÍA", 45, 75)), block(cell("DE PRUEBA", 45, 90)),
            headings(115), row("01/01/2018", "31/12/2018", "$6,400.25", 140)))
        self.assertFalse(warnings)
        self.assertEqual((periods[0].institution, periods[0].payroll_unit),
                         ("CONGRESO DE EJEMPLO", "AUDITORÍA DE PRUEBA"))

    def test_explicit_payroll_changes_preserve_ramo_and_new_ramo_clears_it(self):
        periods, warnings = self.parser.parse_json(document(
            block(cell("Historial de Cotización", 180, 20)),
            block(cell("Ramo: CONGRESO DE EJEMPLO", 30, 45)),
            block(cell("Pagaduría: AUDITORÍA DE PRUEBA", 30, 60)), headings(85),
            row("01/01/2018", "31/12/2018", "$6,400.25", 110),
            block(cell("Pagaduría: UNIDAD DE SUELDO BÁSICO", 30, 150)),
            row("01/01/2019", "31/12/2019", "$7,000.00", 180),
            block(cell("Ramo: CENTRO DE PRUEBA", 30, 220)),
            row("01/01/2020", "31/12/2020", "$8,000.00", 250)))
        self.assertFalse(warnings)
        self.assertEqual([(p.institution, p.payroll_unit) for p in periods], [
            ("CONGRESO DE EJEMPLO", "AUDITORÍA DE PRUEBA"),
            ("CONGRESO DE EJEMPLO", "UNIDAD DE SUELDO BÁSICO"),
            ("CENTRO DE PRUEBA", None),
        ])

    def test_new_indented_payroll_with_repeated_columns_preserves_outer_name(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        data["pages"][0]["blocks"].extend([
            block(cell("UNIDAD DE PRUEBA", 45, 150)), headings(180),
            row("01/01/2019", "31/12/2019", "$7,000.00", 210),
            block(cell("OTRA INSTITUCIÓN", 30, 250)), headings(280),
            row("01/01/2020", "31/12/2020", "$8,000.00", 310),
        ])
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual([(p.institution, p.payroll_unit) for p in periods], [
            ("INSTITUTO DE PRUEBA", "INSTITUTO DE PRUEBA"),
            ("INSTITUTO DE PRUEBA", "UNIDAD DE PRUEBA"),
            ("OTRA INSTITUCIÓN", None),
        ])

    def test_continuation_preserves_both_names_without_repeated_columns(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        data["pages"][0]["blocks"].append(block(cell("Sello Digital", 20, 800)))
        data["pages"].append(document(
            block(cell("HISTORIAL DE COTIZACIÓN (CONTINUACIÓN)", 180, 20)),
            row("01/01/2019", "31/12/2019", "$7,000.00", 55), number=2)["pages"][0])
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual([(p.institution, p.payroll_unit) for p in periods],
                         [("INSTITUTO DE PRUEBA", "INSTITUTO DE PRUEBA")] * 2)

    def test_section_boundaries_clear_both_names_and_exclude_fovissste(self):
        for section in ("HISTORIAL DE COTIZACIÓN FOVISSSTE", "DATOS DE FAMILIARES"):
            with self.subTest(section=section):
                data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
                data["pages"][0]["blocks"].extend([
                    block(cell(section, 180, 150)),
                    row("01/01/2019", "31/12/2019", "$7,000.00", 180),
                    block(cell("HISTORIAL DE COTIZACIÓN", 180, 220)), headings(250),
                    row("01/01/2020", "31/12/2020", "$8,000.00", 280),
                ])
                periods, warnings = self.parser.parse_json(data)
                self.assertEqual(len(periods), 1)
                self.assertEqual(periods[0].payroll_unit, "INSTITUTO DE PRUEBA")
                self.assertTrue(any("sin institución" in warning for warning in warnings))

    def test_explicit_labels_can_mix_with_geometric_headings(self):
        pairs = [
            ("CONGRESO DE EJEMPLO", "Pagaduría: AUDITORÍA DE PRUEBA", 30),
            ("Institución: CONGRESO DE EJEMPLO", "AUDITORÍA DE PRUEBA", 45),
        ]
        for outer, inner, inner_x in pairs:
            with self.subTest(outer=outer):
                periods, warnings = self.parser.parse_json(document(
                    block(cell("Historial de Cotización", 180, 20)),
                    block(cell(outer, 30, 45)), block(cell(inner, inner_x, 60)), headings(85),
                    row("01/01/2018", "31/12/2018", "$6,400.25", 110)))
                self.assertFalse(warnings)
                self.assertEqual((periods[0].institution, periods[0].payroll_unit),
                                 ("CONGRESO DE EJEMPLO", "AUDITORÍA DE PRUEBA"))

    def test_legacy_text_preserves_explicit_payroll_and_resets_on_new_institution(self):
        text = ("Historial de cotización\nRamo: CONGRESO DE EJEMPLO\n"
                "Pagaduría: AUDITORÍA DE PRUEBA\n01/01/2018 31/12/2018\n"
                "Dependencia: CENTRO DE PRUEBA\n01/01/2019 31/12/2019")
        periods, warnings = self.parser.parse_json({"pages": [{"page": 1, "text": text}]})
        self.assertFalse(warnings)
        self.assertEqual([(p.institution, p.payroll_unit) for p in periods], [
            ("CONGRESO DE EJEMPLO", "AUDITORÍA DE PRUEBA"), ("CENTRO DE PRUEBA", None)])

    def test_ambiguous_header_does_not_leave_previous_names_active(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        data["pages"][0]["blocks"].extend([
            block(cell("Pagaduría: OTRA UNIDAD", 45, 150)),
            block(cell("Fecha de Inicio", 230, 180), cell("Fecha de Inicio", 340, 180),
                  cell("Sueldo Básico", 470, 180)),
            row("01/01/2019", "31/12/2019", "$7,000.00", 210), headings(250),
            row("01/01/2020", "31/12/2020", "$8,000.00", 280),
        ])
        periods, warnings = self.parser.parse_json(data)
        self.assertEqual(len(periods), 1)
        self.assertTrue(any("encabezados" in warning for warning in warnings))
        self.assertTrue(any("sin institución" in warning for warning in warnings))


if __name__ == "__main__":
    unittest.main()
