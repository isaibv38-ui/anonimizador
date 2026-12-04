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
        text(page, 50, 130, "UNIDAD DE PAGO NORTE")
        header(page, 155)
        row(page, 180, "01/02/2017", "31/12/2017", "$12,450.37")
        row(page, 200, "01/01/2018", "31/12/2018", "$13,005.50")
        text(page, 40, 235, "SECRETARÍA DE PRUEBA (SP)")
        text(page, 50, 250, "UNIDAD DE PAGO SUR")
        header(page, 275)
        row(page, 300, "01/01/2019", "A LA FECHA", "$14,850.01")
        page = pdf.new_page(width=612, height=792)
        text(page, 140, 60, "HISTORIAL DE COTIZACIÓN FOVISSSTE")
        text(page, 40, 85, "INSTITUTO DE EJEMPLO (IE)")
        header(page, 110)
        row(page, 135, "01/02/2017", "31/12/2017", "$12,450.37")
        pdf.save(path)


def write_reordered_pdf(path):
    """A different page size, centered institution and salary-first columns."""
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=720, height=900)
        for x, y, value in (
            (220, 45, "Historial de Cotización"),
            (185, 80, "Institución: Centro de Prueba Regional"),
            (80, 115, "Salario básico"), (300, 115, "Fecha de Alta"), (470, 115, "Fecha de Baja"),
            (95, 145, "$9,100.30"), (305, 145, "2-3-2011"), (480, 145, "31-12-2011"),
            (95, 170, "$9,900.15"), (305, 170, "1-1-2012"), (480, 170, "VIGENTE"),
        ):
            page.insert_text((x, y), value, fontsize=9)
        pdf.save(path)


def write_continued_pdf(path):
    """A repeated section title without repeating the table's columns."""
    def text(page, x, y, value):
        page.insert_text((x, y), value, fontsize=9)

    def row(page, y, start, end, salary):
        for x, value in ((100, "CERTIFICADO"), (250, start), (360, end), (485, salary)):
            text(page, x, y, value)

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=612, height=792)
        text(page, 180, 40, "HISTORIAL DE COTIZACIÓN")
        text(page, 40, 70, "Dependencia: INSTITUTO DE EJEMPLO NORTE")
        text(page, 40, 85, "Pagaduría: UNIDAD DE PAGO CONTINUA")
        for x, label in ((100, "Tipo de Periodo"), (245, "Fecha de Inicio"),
                         (350, "Fecha de Término"), (470, "Sueldo Básico")):
            text(page, x, 100, label)
        row(page, 130, "01/01/2015", "31/12/2015", "$8,200.00")
        text(page, 20, 750, "Sello Digital")

        page = pdf.new_page(width=612, height=792)
        text(page, 180, 45, "HISTORIAL DE COTIZACIÓN (CONTINUACIÓN)")
        row(page, 80, "01/01/2016", "31/12/2016", "$8,900.00")
        text(page, 40, 120, "Institución: ORGANISMO DE PRUEBA SUR")
        row(page, 150, "01/01/2017", "A LA FECHA", "$10,500.20")
        pdf.save(path)


class SinavidPipelineTest(unittest.TestCase):
    def test_different_documents_reuse_the_same_extractor_and_roundtrip_json(self):
        expected = (
            (write_synthetic_pdf,
             ["INSTITUTO DE EJEMPLO", "INSTITUTO DE EJEMPLO", "SECRETARÍA DE PRUEBA"],
             ["UNIDAD DE PAGO NORTE", "UNIDAD DE PAGO NORTE", "UNIDAD DE PAGO SUR"],
             [Decimal("12450.37"), Decimal("13005.50"), Decimal("14850.01")], [1, 1, 1]),
            (write_reordered_pdf,
             ["Centro de Prueba Regional"] * 2,
             [None, None],
             [Decimal("9100.30"), Decimal("9900.15")], [1, 1]),
            (write_continued_pdf,
             ["INSTITUTO DE EJEMPLO NORTE"] * 2 + ["ORGANISMO DE PRUEBA SUR"],
             ["UNIDAD DE PAGO CONTINUA", "UNIDAD DE PAGO CONTINUA", None],
             [Decimal("8200.00"), Decimal("8900.00"), Decimal("10500.20")], [1, 2, 2]),
        )
        extractor = build_extractor()
        with tempfile.TemporaryDirectory() as directory:
            for index, (writer, institutions, payroll_units, salaries, pages) in enumerate(expected):
                with self.subTest(document=writer.__name__):
                    path = Path(directory) / f"variant_{index}.pdf"
                    writer(path)
                    result = extractor.run(path)
                    self.assertFalse(result.warnings)
                    self.assertEqual([p.institution for p in result.periods], institutions)
                    self.assertEqual([p.payroll_unit for p in result.periods], payroll_units)
                    self.assertEqual([p.base_salary for p in result.periods], salaries)
                    self.assertEqual([p.source_page for p in result.periods], pages)
                    self.assertIsNone(result.periods[-1].end_date)
                    if writer is write_reordered_pdf:
                        self.assertEqual(result.periods[0].start_date, date(2011, 3, 2))
                    json_path = Path(directory) / f"variant_{index}.json"
                    export_json(result, json_path)
                    self.assertEqual([p["payroll_unit"] for p in result_to_dict(result)["periods"]],
                                     payroll_units)
                    self.assertEqual(extractor.run(json_path).periods, result.periods)
                    pd.testing.assert_frame_equal(
                        dataframe_from_json(result_to_dict(result)), periods_to_frame(result.periods)
                    )
            first = extractor.run(Path(directory) / "variant_0.pdf")
            self.assertEqual([p.institution for p in first.periods], expected[0][1])

    def test_native_pdf_export_and_json_import_produce_identical_table(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.pdf"
            write_synthetic_pdf(path)
            result = build_extractor().run(path)
            self.assertFalse(result.warnings)
            self.assertEqual(len(result.periods), 3)
            self.assertEqual([period.institution for period in result.periods],
                             ["INSTITUTO DE EJEMPLO", "INSTITUTO DE EJEMPLO", "SECRETARÍA DE PRUEBA"])
            self.assertEqual([period.payroll_unit for period in result.periods],
                             ["UNIDAD DE PAGO NORTE", "UNIDAD DE PAGO NORTE", "UNIDAD DE PAGO SUR"])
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
            original["periods"] = [{"institution": "STALE VALUE MUST NOT BE USED",
                                    "payroll_unit": "STALE PAYROLL MUST NOT BE USED"}]
            old_path = Path(directory) / "old_schema.json"
            save_json(original, old_path)
            self.assertEqual(ExtractHistory(reader, SinavidParser()).run(old_path).periods, result.periods)


if __name__ == "__main__":
    unittest.main()
