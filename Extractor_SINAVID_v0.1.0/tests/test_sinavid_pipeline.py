"""Real PDF-to-JSON-to-table integration, using entirely fictitious records."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import pandas as pd
import pymupdf

from extractor_sinavid.application.extract import ExtractHistory
from extractor_sinavid.bootstrap import build_extractor
from extractor_sinavid.infrastructure.export import export_json, result_to_dict, save_json
from extractor_sinavid.sinavid.parser import SinavidParser
from extractor_sinavid.sinavid.table import dataframe_from_json, periods_to_frame


def write_synthetic_pdf(path):
    def text(page, x, y, value):
        page.insert_text((x, y), value, fontsize=9)

    def header(page, y):
        for x, value in ((100, "Tipo de Periodo"), (245, "Fecha de Inicio"),
                         (350, "Fecha de Término"), (470, "Sueldo Básico")):
            text(page, x, y, value)

    def row(page, y, start, end, salary):
        for x, value in ((100, "CERTIFICADO DyE"), (250, start), (360, end), (485, salary)):
            text(page, x, y, value)

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=612, height=792)
        text(page, 40, 30, "PLAZAS TRABAJADOR")
        text(page, 40, 50, "Fecha de Alta: 01/01/2000    Sueldo Básico: $99,999.00")
        text(page, 170, 90, "HISTORIAL DE COTIZACIÓN")
        text(page, 40, 115, "INSTITUTO DE EJEMPLO (IE)")
        text(page, 50, 130, "INSTITUTO DE EJEMPLO")
        header(page, 155)
        row(page, 180, "01/02/2017", "31/12/2017", "$12,450.37")
        row(page, 200, "01/01/2018", "31/12/2018", "$13,005.50")
        text(page, 40, 235, "SECRETARÍA DE PRUEBA (SP)")
        text(page, 50, 250, "SECRETARÍA DE PRUEBA")
        header(page, 275)
        row(page, 300, "01/01/2019", "A LA FECHA", "$14,850.01")
        page = pdf.new_page(width=612, height=792)
        text(page, 140, 60, "HISTORIAL DE COTIZACIÓN FOVISSSTE")
        text(page, 40, 85, "INSTITUTO DE EJEMPLO (IE)")
        header(page, 110)
        row(page, 135, "01/02/2017", "31/12/2017", "$12,450.37")
        pdf.save(path)


class SinavidPipelineTest(unittest.TestCase):
    def test_native_pdf_export_and_json_import_produce_identical_table(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.pdf"
            write_synthetic_pdf(path)
            result = build_extractor().run(path)
            self.assertFalse(result.warnings)
            self.assertEqual(len(result.periods), 3)
            self.assertEqual([period.institution for period in result.periods],
                             ["INSTITUTO DE EJEMPLO", "INSTITUTO DE EJEMPLO", "SECRETARÍA DE PRUEBA"])
            self.assertEqual(result.periods[0].start_date, date(2017, 2, 1))
            self.assertEqual([period.base_salary for period in result.periods],
                             [Decimal("12450.37"), Decimal("13005.50"), Decimal("14850.01")])
            self.assertIsNone(result.periods[-1].end_date)
            self.assertEqual({period.source_page for period in result.periods}, {1})
            self.assertTrue(all(not page.used_ocr for page in result.pages))

            json_path = Path(directory) / "synthetic_estructura.json"
            export_json(result, json_path)
            reader = Mock()
            reader.read.side_effect = AssertionError("JSON must not reopen the PDF")
            from_json = ExtractHistory(reader, SinavidParser()).run(json_path)
            reader.read.assert_not_called()
            self.assertEqual(from_json.periods, result.periods)
            self.assertEqual(from_json.warnings, result.warnings)
            pd.testing.assert_frame_equal(periods_to_frame(from_json.periods), periods_to_frame(result.periods))

            # Earlier raw-word exports lack schema_version and periods.
            original = result_to_dict(result)
            original.pop("schema_version")
            original.pop("periods")
            for page in original["pages"]:
                page.pop("number")
                page.pop("used_ocr")
            before = deepcopy(original)
            table = dataframe_from_json(original)
            pd.testing.assert_frame_equal(table, periods_to_frame(result.periods))
            self.assertEqual(original, before)
            original["periods"] = [{"institution": "STALE VALUE MUST NOT BE USED"}]
            old_path = Path(directory) / "old_schema.json"
            save_json(original, old_path)
            self.assertEqual(ExtractHistory(reader, SinavidParser()).run(old_path).periods, result.periods)


if __name__ == "__main__":
    unittest.main()
