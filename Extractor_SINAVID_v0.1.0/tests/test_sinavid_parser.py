"""Synthetic layout fixtures; no personal document is included in the repository."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
import unittest

from extractor_sinavid.domain.models import Page
from extractor_sinavid.sinavid.parser import SinavidParser


def cell(text, x, y):
    words = []
    for index, part in enumerate(text.split()):
        width = len(part) * 5
        words.append({"word": index, "text": part, "x0": x, "y0": y,
                      "x1": x + width, "y1": y + 10})
        x += width + 5
    return {"text": text, "words": words}


def block(*lines):
    return {"lines": list(lines)}


def headings(y):
    return block(cell("Tipo de Periodo", 100, y), cell("Fecha de Inicio", 230, y),
                 cell("Fecha de Término", 340, y), cell("Sueldo Básico", 470, y))


def row(start, end, salary, y):
    return block(cell("CERTIFICADO DyE", 100, y), cell(start, 245, y),
                 cell(end, 355, y), cell(salary, 480, y))


def document(*blocks, number=1):
    return {"metadata": {"filename": "synthetic.pdf"},
            "pages": [{"page": number, "width": 700, "height": 900, "blocks": list(blocks)}]}


def history(*data_rows):
    return document(
        block(cell("HISTORIAL DE COTIZACIÓN", 180, 20)),
        block(cell("INSTITUTO DE PRUEBA (IP)", 30, 45)),
        block(cell("INSTITUTO DE PRUEBA", 45, 60)), headings(85), *data_rows,
    )


class StructuredSinavidTest(unittest.TestCase):
    def setUp(self):
        self.parser = SinavidParser()

    def test_geometric_rows_ignore_array_order_and_keep_exact_money(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110),
                       row("01/01/2019", "A LA FECHA", "$7,100.00", 130))
        data["pages"][0]["blocks"].reverse()
        for item in data["pages"][0]["blocks"]:
            item["lines"].reverse()
            for line in item["lines"]:
                line["words"].reverse()
        before = deepcopy(data)
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(len(periods), 2)
        self.assertEqual(periods[0].institution, "INSTITUTO DE PRUEBA")
        self.assertEqual(periods[0].start_date, date(2018, 1, 1))
        self.assertEqual(periods[0].end_date, date(2018, 12, 31))
        self.assertEqual(periods[0].base_salary, Decimal("6400.25"))
        self.assertIsNone(periods[1].end_date)
        self.assertEqual(periods[1].source_page, 1)
        self.assertIn("CERTIFICADO", periods[1].raw_text)
        self.assertEqual(data, before)

    def test_institutions_are_separate_and_fovissste_is_excluded(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        data["pages"][0]["blocks"].extend([
            block(cell("SECRETARÍA DE EJEMPLO (SEJ)", 30, 150)),
            block(cell("SECRETARÍA DE EJEMPLO", 45, 165)), headings(190),
            row("01/01/2020", "31/12/2020", "$8,300.00", 215),
            block(cell("HISTORIAL DE COTIZACIÓN FOVISSSTE", 150, 250)),
            block(cell("SECRETARÍA DE EJEMPLO (SEJ)", 30, 275)), headings(300),
            row("01/01/2020", "31/12/2020", "$8,300.00", 325),
        ])
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual([period.institution for period in periods],
                         ["INSTITUTO DE PRUEBA", "SECRETARÍA DE EJEMPLO"])

    def test_scale_and_translation_do_not_change_extracted_values(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        for item in data["pages"][0]["blocks"]:
            for line in item["lines"]:
                for word in line["words"]:
                    for key in ("x0", "x1"):
                        word[key] = word[key] * 1.7 + 42
                    for key in ("y0", "y1"):
                        word[key] = word[key] * 1.7 + 23
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(len(periods), 1)
        self.assertEqual(periods[0].base_salary, Decimal("6400.25"))

    def test_wrapped_main_and_fovissste_titles_do_not_duplicate_rows(self):
        data = document(
            block(cell("HISTORIAL DE", 180, 20)), block(cell("COTIZACIÓN", 180, 33)),
            block(cell("INSTITUTO DE PRUEBA (IP)", 30, 55)), headings(85),
            row("01/01/2018", "31/12/2018", "$6,400.25", 110),
            block(cell("HISTORIAL DE COTIZACIÓN", 180, 160)),
            block(cell("FOVISSSTE", 180, 175)),
            block(cell("INSTITUTO DE PRUEBA (IP)", 30, 200)), headings(225),
            row("01/01/2018", "31/12/2018", "$6,400.25", 250),
        )
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(len(periods), 1)

    def test_wrapped_institution_keeps_single_word_first_line(self):
        data = document(
            block(cell("Historial de Cotización", 180, 20)),
            block(cell("UNIVERSIDAD", 30, 45)), block(cell("DE EJEMPLO", 30, 60)),
            headings(85), row("01/01/2018", "31/12/2018", "$6,400.25", 110),
        )
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(periods[0].institution, "UNIVERSIDAD DE EJEMPLO")

    def test_new_institution_without_column_headings_does_not_inherit_old_name(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        data["pages"][0]["blocks"].extend([
            block(cell("SECRETARÍA DE EJEMPLO (SEJ)", 30, 150)),
            row("01/01/2020", "31/12/2020", "$8,300.00", 180),
        ])
        periods, warnings = self.parser.parse_json(data)
        self.assertEqual(len(periods), 1)
        self.assertTrue(any("sin institución" in warning for warning in warnings))

    def test_wrapped_column_headings_are_recognized(self):
        data = document(
            block(cell("Historial de Cotización", 180, 20)),
            block(cell("INSTITUTO DE PRUEBA (IP)", 30, 45)),
            block(cell("Tipo de", 100, 70), cell("Fecha de", 230, 70),
                  cell("Fecha de", 340, 70), cell("Sueldo", 470, 70)),
            block(cell("Periodo", 100, 83), cell("Inicio", 230, 83),
                  cell("Término", 340, 83), cell("Básico", 470, 83)),
            row("01/01/2018", "31/12/2018", "$6,400.25", 110),
        )
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(len(periods), 1)

    def test_continuation_keeps_institution_after_footer_and_repeated_heading(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        data["pages"][0]["blocks"].append(block(cell("Sello Digital", 20, 800)))
        continuation = document(
            block(cell("EXPEDIENTE ELECTRÓNICO ÚNICO", 150, 20)),
            block(cell("HISTORIAL DE COTIZACIÓN", 180, 50)), headings(75),
            row("01/01/2019", "31/12/2019", "$7,100.00", 100), number=2,
        )["pages"][0]
        data["pages"] = [continuation, data["pages"][0]]
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual([period.source_page for period in periods], [1, 2])
        self.assertEqual(len({period.institution for period in periods}), 1)

    def test_non_history_tables_and_explanatory_title_do_not_add_rows(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        unrelated = document(headings(20), row("01/01/2000", "31/12/2000", "$5,000.00", 50), number=1)["pages"][0]
        data["pages"][0]["page"] = 2
        explanation = document(block(cell("Historial de Cotización", 200, 20)),
                               block(cell("Información explicativa sin tabla de datos.", 30, 50)), number=3)["pages"][0]
        data["pages"] = [unrelated, data["pages"][0], explanation]
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(len(periods), 1)
        self.assertEqual(periods[0].source_page, 2)

    def test_unknown_institution_does_not_invent_a_value(self):
        data = document(block(cell("HISTORIAL DE COTIZACIÓN", 180, 20)), headings(50),
                        row("01/01/2018", "31/12/2018", "$6,400.25", 80))
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(periods)
        self.assertTrue(any("sin institución" in warning for warning in warnings))

    def test_missing_invalid_and_inverted_dates_are_reported_and_skipped(self):
        data = history(
            row("01/01/2018", "", "$6,400.25", 110),
            row("31/02/2018", "31/12/2018", "$6,400.25", 130),
            row("01/01/2019", "31/12/2018", "$6,400.25", 150),
            row("ilegible", "ilegible", "$6,400.25", 170),
        )
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(periods)
        self.assertEqual(sum("fechas" in warning for warning in warnings), 4)

    def test_missing_and_malformed_salary_keep_the_period_with_warning(self):
        data = history(row("01/01/2018", "31/12/2018", "", 110),
                       row("01/01/2019", "31/12/2019", "$6,40.25", 130),
                       row("01/01/2020", "31/12/2020", "6$400.25", 150))
        periods, warnings = self.parser.parse_json(data)
        self.assertEqual(len(periods), 3)
        self.assertTrue(all(period.base_salary is None for period in periods))
        self.assertEqual(sum("sueldo básico" in warning for warning in warnings), 3)

    def test_date_and_money_tokens_can_be_separated_by_spaces(self):
        data = history(row("01 / 01 / 2018", "31 / 12 / 2018", "$ 6,400.25", 110))
        # Wide tokens still remain inside their respective dynamically found columns.
        for line in data["pages"][0]["blocks"][-1]["lines"]:
            for word in line["words"]:
                if word["x0"] >= 245 and word["x0"] < 340:
                    word["x0"] = 245 + (word["x0"] - 245) * 0.7
                    word["x1"] = 245 + (word["x1"] - 245) * 0.7
                elif 355 <= word["x0"] < 470:
                    word["x0"] = 355 + (word["x0"] - 355) * 0.7
                    word["x1"] = 355 + (word["x1"] - 355) * 0.7
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(periods[0].start_date, date(2018, 1, 1))
        self.assertEqual(periods[0].base_salary, Decimal("6400.25"))

    def test_legacy_labels_still_work_without_table_headings(self):
        text = "Historial de cotizacion\nDependencia: Institucion de prueba\n01/01/2020 31/12/2020"
        data = {"pages": [{"page": 1, "text": text}]}
        actual = self.parser.parse_json(data)
        self.assertEqual(actual, self.parser.parse([Page(1, text)]))
        self.assertEqual(len(actual[0]), 1)

    def test_legacy_geometry_joins_dates_on_the_same_visual_row(self):
        data = document(block(cell("Historial de cotizacion", 30, 20)),
                        block(cell("Dependencia: Institucion de prueba", 30, 40)),
                        block(cell("01/01/2020", 30, 60), cell("31/12/2020", 100, 60)))
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(warnings)
        self.assertEqual(len(periods), 1)

    def test_bad_coordinates_do_not_produce_a_partially_invented_row(self):
        data = history(row("01/01/2018", "31/12/2018", "$6,400.25", 110))
        data["pages"][0]["blocks"][-1]["lines"][2]["words"][0]["x0"] = "invalid"
        periods, warnings = self.parser.parse_json(data)
        self.assertFalse(periods)
        self.assertTrue(any("coordenadas" in warning for warning in warnings))

    def test_malformed_document_shape_is_rejected(self):
        for data in ({}, [], {"pages": {}}, {"pages": [None]},
                     {"pages": [{"page": False}]}, {"pages": [{"page": 1, "number": 2}]},
                     {"pages": [{"page": 1, "number": True}]},
                     {"pages": [{"blocks": "invalid"}]}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.parser.parse_json(data)


if __name__ == "__main__":
    unittest.main()
