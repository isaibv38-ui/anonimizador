"""Synthetic SINAVID variants; no institution or value comes from a real file."""
from datetime import date
from decimal import Decimal
from itertools import permutations
import unittest

from extractor_sinavid.sinavid.parser import SinavidParser
from test_sinavid_parser import block, cell, document, headings, history, row


class SinavidVariantsTest(unittest.TestCase):
    def setUp(self):
        self.parser = SinavidParser()

    def test_semantic_columns_accept_every_order_and_currency_header(self):
        labels = {"start": "Fecha de Ingreso", "end": "Fecha de Fin", "salary": "Salario Base ($)"}
        values = {"start": "1-2-2016", "end": "3-4-2017", "salary": "$9,875.30"}
        for order in permutations(labels):
            with self.subTest(order=order):
                positions = dict(zip(order, (220, 350, 480)))
                data = document(
                    block(cell("HISTORIAL DE COTIZACIÓN", 180, 20)),
                    block(cell("CENTRO DE PRUEBA", 270, 50)),
                    block(cell("Tipo de Periodo", 90, 80),
                          *(cell(labels[field], positions[field], 80) for field in order)),
                    block(cell("CERTIFICADO DyE", 90, 110),
                          *(cell(values[field], positions[field] + 15, 110) for field in order)),
                )
                periods, warnings = self.parser.parse_json(data)
                self.assertFalse(warnings)
                self.assertEqual(len(periods), 1)
                actual = periods[0]
                self.assertEqual((actual.institution, actual.start_date, actual.end_date, actual.base_salary),
                                 ("CENTRO DE PRUEBA", date(2016, 2, 1), date(2017, 4, 3), Decimal("9875.30")))

    def test_missing_type_header_does_not_include_type_text_in_dates(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        data["pages"][0]["blocks"][3]["lines"] = data["pages"][0]["blocks"][3]["lines"][1:]
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(len(periods), 1)
        self.assertEqual(periods[0].start_date, date(2018, 1, 1))

    def test_wrapped_aliases_and_open_term(self):
        data = document(
            block(cell("Historial de Cotización", 180, 20)),
            block(cell("Institución: Centro de Prueba", 220, 45)),
            block(cell("Tipo de", 90, 75), cell("Fecha de", 230, 75),
                  cell("Fecha de", 350, 75), cell("Salario", 480, 75)),
            block(cell("Periodo", 90, 88), cell("Alta", 230, 88),
                  cell("Baja", 350, 88), cell("Básico", 480, 88)),
            block(cell("CERTIFICADO DyE", 90, 115), cell("2/3/2019", 245, 115),
                  cell("VIGENTE", 365, 115), cell("7200.05", 495, 115)),
        )
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(periods[0].institution, "Centro de Prueba")
        self.assertEqual(periods[0].start_date, date(2019, 3, 2))
        self.assertIsNone(periods[0].end_date)
        self.assertEqual(periods[0].base_salary, Decimal("7200.05"))

    def test_centered_multiline_institution_keeps_its_complete_name(self):
        def centered(text, y):
            return cell(text, 350 - len(text) * 2.5, y)

        data = document(
            block(cell("Historial de Cotización", 180, 20)),
            block(centered("UNIVERSIDAD", 45)),
            block(centered("DE PRUEBA REGIONAL", 60)),
            headings(85), row("1/1/2018", "31/12/2018", "$6,400.25", 110),
        )
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(periods[0].institution, "UNIVERSIDAD DE PRUEBA REGIONAL")

    def test_explicit_long_institution_without_repeated_columns(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        name = "Centro de Prueba " + " ".join(f"Unidad{i}" for i in range(25))
        data["pages"][0]["blocks"].extend([
            block(cell("Dependencia: " + name, 30, 150)),
            row("1-1-2020", "31-12-2020", "$8,300.00", 180),
        ])
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(len(periods), 2)
        self.assertEqual(periods[-1].institution, name)

    def test_repeated_section_title_keeps_columns_until_fovissste(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        data["pages"][0]["blocks"].append(block(cell("Sello Digital", 20, 800)))
        data["pages"].append(document(
            block(cell("EXPEDIENTE ELECTRÓNICO ÚNICO", 150, 20)),
            block(cell("HISTORIAL DE COTIZACIÓN (CONTINUACIÓN)", 160, 50)),
            row("1-1-2019", "31-12-2019", "$7,200.00", 85),
            block(cell("HISTORIAL DE COTIZACIÓN FOVISSSTE", 150, 140)),
            row("1-1-2019", "31-12-2019", "$7,200.00", 175),
            number=2,
        )["pages"][0])
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual([period.source_page for period in periods], [1, 2])
        self.assertEqual([period.institution for period in periods], ["INSTITUTO DE PRUEBA"] * 2)

    def test_alias_table_outside_history_is_not_a_contribution_record(self):
        data = document(
            block(cell("PLAZAS TRABAJADOR", 180, 20)),
            block(cell("Dependencia: Centro de Prueba", 30, 45)),
            block(cell("Fecha de Alta", 230, 75), cell("Fecha de Baja", 350, 75),
                  cell("Salario Base", 480, 75)),
            row("01/01/2018", "31/12/2018", "$6,400.25", 110),
        )
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(periods)
        self.assertTrue(warnings)

    def test_ambiguous_header_cannot_silently_fall_back_to_text_dates(self):
        data = document(
            block(cell("Historial de Cotización", 180, 20)),
            block(cell("Institución: CENTRO DE PRUEBA", 30, 45)),
            block(cell("Tipo de Periodo", 100, 85), cell("Fecha de Inicio", 230, 85),
                  cell("Fecha de Inicio", 340, 85), cell("Sueldo Básico", 470, 85)),
            row("01/01/2018", "31/12/2018", "$6,400.25", 110),
        )
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(periods)
        self.assertTrue(any("encabezados" in warning for warning in warnings))

    def test_explicit_institution_can_wrap_before_header_or_data(self):
        data = document(
            block(cell("Historial de Cotización", 180, 20)),
            block(cell("Institución: SECRETARÍA", 30, 45)),
            block(cell("DE EJEMPLO", 30, 60)), headings(85),
            row("01/01/2018", "31/12/2018", "$6,400.25", 110),
            block(cell("Dependencia: CENTRO", 30, 150)),
            block(cell("DE PRUEBA REGIONAL", 30, 165)),
            row("01/01/2019", "31/12/2019", "$7,200.00", 190),
        )
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual([period.institution for period in periods],
                         ["SECRETARÍA DE EJEMPLO", "CENTRO DE PRUEBA REGIONAL"])

    def test_new_date_formats_still_reject_invalid_or_missing_terms(self):
        data = history(
            row("31-2-2018", "31-12-2018", "$6,400.25", 110),
            row("1/1/2019", "31/12/2018", "$6,400.25", 135),
            row("1/1/2019", "", "$6,400.25", 160),
            row("1/1/19", "31/12/19", "$6,400.25", 185),
            row("1-1/2019", "31/12/2019", "$6,400.25", 210),
        )
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(periods)
        self.assertEqual(sum("fechas" in warning for warning in warnings), 5)


if __name__ == "__main__":
    unittest.main()
