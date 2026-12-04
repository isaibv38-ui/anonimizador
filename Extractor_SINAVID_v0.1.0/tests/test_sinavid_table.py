"""Table, JSON-input and CLI contracts using entirely synthetic records."""
import contextlib
import csv
import io
import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

from extractor_sinavid.application.extract import ExtractHistory
from extractor_sinavid.domain.models import Page, Period, Word
from extractor_sinavid.extraction_cli import main
from extractor_sinavid.infrastructure.json_reader import load_document
from extractor_sinavid.sinavid.table import (
    TABLE_COLUMNS,
    dataframe_from_json,
    display_rows,
    export_table_csv,
    periods_to_frame,
)


EXPECTED_COLUMNS = ["institucion", "pagaduria", "fecha_inicio", "fecha_termino", "sueldo_basico"]


def sample_periods():
    return [
        Period('Institución de prueba, Área "A"', date(2000, 2, 1), date(2005, 12, 31),
               2, "Registro sintético cerrado", Decimal("1234.56"),
               payroll_unit='Pagaduría Norte, Área "A"'),
        Period("Institución de prueba B", date(2006, 1, 1), None,
               2, "Registro sintético vigente", Decimal("98765432109876543210.09"),
               payroll_unit="Unidad de pago B"),
        Period("Institución de prueba C", date(2010, 3, 1), date(2010, 3, 31),
               3, "Registro sintético sin sueldo", None),
    ]


def sample_document():
    return {
        "metadata": {"filename": "documento_ficticio.pdf"},
        "warnings": ["Advertencia sintética de lectura"],
        "pages": [{
            "page": 2, "width": 612, "height": 792, "rotation": 0,
            "method": "native", "blocks": [{"lines": [{"words": [{
                "text": "Prueba", "x0": 30, "y0": 40, "x1": 65, "y1": 52,
            }]}]}],
        }],
    }


class TemporaryFolderTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)


class SinavidTableTest(TemporaryFolderTest):
    def test_frame_has_exact_columns_and_preserves_date_decimal_and_none(self):
        periods = sample_periods()
        warnings = ["Revisar sueldo ausente"]
        frame = periods_to_frame(periods, warnings)
        self.assertEqual(list(TABLE_COLUMNS), EXPECTED_COLUMNS)
        self.assertEqual(list(frame.columns), EXPECTED_COLUMNS)
        self.assertEqual(frame.shape, (3, 5))
        self.assertTrue(all(dtype == object for dtype in frame.dtypes))
        self.assertEqual(frame["fecha_inicio"].tolist(),
                         [date(2010, 3, 1), date(2006, 1, 1), date(2000, 2, 1)])
        self.assertEqual(frame["pagaduria"].tolist(),
                         [None, "Unidad de pago B", 'Pagaduría Norte, Área "A"'])
        self.assertIsInstance(frame.at[0, "fecha_inicio"], date)
        self.assertIsInstance(frame.at[0, "fecha_termino"], date)
        self.assertIsNone(frame.at[1, "fecha_termino"])
        self.assertIsInstance(frame.at[1, "sueldo_basico"], Decimal)
        self.assertEqual(frame.at[1, "sueldo_basico"], Decimal("98765432109876543210.09"))
        self.assertIsNone(frame.at[0, "sueldo_basico"])
        self.assertEqual(frame.attrs["warnings"], warnings)
        self.assertEqual(frame.attrs["source_pages"], [3, 2, 2])
        self.assertEqual(periods, sample_periods())

    def test_empty_frame_keeps_the_same_schema_and_warnings(self):
        frame = periods_to_frame([], ["No hay registros completos"])
        self.assertEqual(list(frame.columns), EXPECTED_COLUMNS)
        self.assertTrue(frame.empty)
        self.assertEqual(display_rows(frame), [])
        self.assertEqual(frame.attrs["warnings"], ["No hay registros completos"])
        self.assertEqual(frame.attrs["source_pages"], [])

    def test_display_uses_local_dates_currency_and_explicit_open_term(self):
        rows = display_rows(periods_to_frame(sample_periods()))
        self.assertEqual(rows[0], (
            "Institución de prueba C", "", "01/03/2010", "31/03/2010", "",
        ))
        self.assertEqual(rows[1][1:], (
            "Unidad de pago B", "01/01/2006", "A LA FECHA", "$98,765,432,109,876,543,210.09",
        ))
        self.assertEqual(rows[2], (
            'Institución de prueba, Área "A"', 'Pagaduría Norte, Área "A"',
            "01/02/2000", "31/12/2005", "$1,234.56",
        ))

    def test_csv_preserves_exact_values_bom_and_five_columns(self):
        output = self.root / "salidas" / "historial.csv"
        export_table_csv(periods_to_frame(sample_periods()), output)
        self.assertTrue(output.read_bytes().startswith(b"\xef\xbb\xbf"))
        with output.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows, [
            EXPECTED_COLUMNS,
            ["Institución de prueba C", "", "2010-03-01", "2010-03-31", ""],
            ["Institución de prueba B", "Unidad de pago B", "2006-01-01", "A LA FECHA", "98765432109876543210.09"],
            ['Institución de prueba, Área "A"', 'Pagaduría Norte, Área "A"',
             "2000-02-01", "2005-12-31", "1234.56"],
        ])

    def test_csv_does_not_replace_an_existing_file(self):
        output = self.root / "existente.csv"
        original = b"contenido que debe conservarse\n"
        output.write_bytes(original)
        with self.assertRaises(FileExistsError):
            export_table_csv(periods_to_frame(sample_periods()), output)
        self.assertEqual(output.read_bytes(), original)

    def test_csv_rejects_invalid_dates_before_creating_output(self):
        frame = periods_to_frame(sample_periods())
        frame.at[0, "fecha_inicio"] = "fecha incompleta"
        output = self.root / "invalido.csv"
        with self.assertRaises(ValueError):
            export_table_csv(frame, output)
        self.assertFalse(output.exists())

    def test_json_dataframe_helper_uses_source_parser_and_preserves_warnings(self):
        document = sample_document()
        document["warnings"] = ["OCR incompleto en página sintética"]
        document["periods"] = [{"institution": "Resumen que debe recalcularse"}]
        with patch("extractor_sinavid.sinavid.table.SinavidParser.parse_json",
                   return_value=(sample_periods(), ["OCR incompleto en página sintética",
                                                    "Revisar registro sintético"])) as parser:
            frame = dataframe_from_json(document)
        parser.assert_called_once_with(document)
        self.assertEqual(frame.at[0, "institucion"], sample_periods()[2].institution)
        self.assertEqual(frame.attrs["warnings"], [
            "OCR incompleto en página sintética", "Revisar registro sintético",
        ])

    def test_json_dataframe_helper_rejects_malformed_source_warnings(self):
        for value in ("No es una lista", [42], None):
            with self.subTest(warnings=value):
                document = sample_document()
                document["warnings"] = value
                with patch("extractor_sinavid.sinavid.table.SinavidParser.parse_json",
                           return_value=(sample_periods(), [])):
                    with self.assertRaisesRegex(ValueError, "warnings"):
                        dataframe_from_json(document)


class JsonExtractionTest(TemporaryFolderTest):
    def test_json_input_uses_no_pdf_reader_and_retains_structure(self):
        document = sample_document()
        path = self.root / "estructura.JSON"
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8-sig")
        reader = Mock()
        reader.read.side_effect = AssertionError("El JSON no debe abrirse como PDF")
        parser = Mock()
        parser.parse_json.return_value = (
            sample_periods(),
            ["Advertencia sintética de lectura", "Advertencia sintética del parser"],
        )
        result = ExtractHistory(reader, parser).run(path)
        reader.read.assert_not_called()
        parser.parse_json.assert_called_once_with(document)
        self.assertEqual(result.source_filename, "documento_ficticio.pdf")
        self.assertEqual(result.periods, sample_periods())
        self.assertEqual(result.warnings, [
            "Advertencia sintética de lectura", "Advertencia sintética del parser",
        ])
        self.assertEqual(len(result.pages), 1)
        page = result.pages[0]
        self.assertEqual((page.number, page.width, page.height), (2, 612, 792))
        self.assertEqual(page.text, "Prueba")
        self.assertEqual(page.words, (Word("Prueba", (30, 40, 65, 52)),))

    def test_pdf_input_interprets_the_generated_word_structure_json(self):
        source = self.root / "ficticio.pdf"
        pages = [Page(1, "Prueba", (Word("Prueba", (10, 20, 40, 30)),),
                      False, 612, 792)]
        reader = Mock()
        reader.read.return_value = (pages, ["Advertencia de lectura"])
        parser = Mock()
        parser.parse_json.return_value = (sample_periods(), ["Advertencia de análisis"])
        result = ExtractHistory(reader, parser).run(source)
        reader.read.assert_called_once_with(source)
        parser.parse_json.assert_called_once()
        document = parser.parse_json.call_args.args[0]
        self.assertEqual(document["metadata"]["filename"], "ficticio.pdf")
        word = document["pages"][0]["blocks"][0]["lines"][0]["words"][0]
        self.assertEqual(word["text"], "Prueba")
        self.assertEqual([word[key] for key in ("x0", "y0", "x1", "y1")], [10, 20, 40, 30])
        self.assertEqual(result.pages, pages)
        self.assertEqual(result.periods, sample_periods())
        self.assertEqual(result.warnings, ["Advertencia de lectura", "Advertencia de análisis"])

    def test_json_loader_rejects_invalid_structure_and_nonfinite_numbers(self):
        invalid_documents = [
            "{", "[]", '{}', '{"pages": [1]}',
            '{"pages": [], "metadata": []}',
            '{"pages": [], "valor": NaN}',
            '{"pages": [], "valor": Infinity}',
        ]
        path = self.root / "invalido.json"
        for payload in invalid_documents:
            with self.subTest(payload=payload):
                path.write_text(payload, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_document(path)


class SinavidTableCliTest(TemporaryFolderTest):
    def setUp(self):
        super().setUp()
        self.source = self.root / "estructura.json"
        self.source.write_text(json.dumps(sample_document()), encoding="utf-8")

    def run_cli(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch("extractor_sinavid.extraction_cli.SinavidParser.parse_json",
                   return_value=(sample_periods(), [])) as parser, \
             patch("extractor_sinavid.extraction_cli.PdfReader.read",
                   side_effect=AssertionError("El JSON no debe abrirse como PDF")) as reader, \
             contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main([str(self.source), *map(str, args)])
        reader.assert_not_called()
        return code, stdout.getvalue(), stderr.getvalue(), parser

    def test_table_export_and_explicit_console_preview(self):
        output, csv_output = self.root / "resultado.json", self.root / "tabla.csv"
        code, stdout, stderr, parser = self.run_cli(
            "--output", output, "--tabla", csv_output, "--mostrar-tabla",
        )
        self.assertEqual(code, 0, stderr)
        parser.assert_called_once()
        self.assertIn("Filas del historial: 3", stdout)
        self.assertIn("Tabla CSV:", stdout)
        for column in EXPECTED_COLUMNS:
            self.assertIn(column, stdout)
        self.assertIn(sample_periods()[0].institution, stdout)
        self.assertIn("01/02/2000", stdout)
        self.assertIn("A LA FECHA", stdout)
        self.assertIn("$1,234.56", stdout)
        self.assertIn("Advertencia sintética de lectura", stderr)
        result = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(result["periods"][1]["base_salary"], "98765432109876543210.09")
        self.assertEqual(result["periods"][0]["payroll_unit"], sample_periods()[0].payroll_unit)
        self.assertTrue(csv_output.read_bytes().startswith(b"\xef\xbb\xbf"))
        with csv_output.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[0], EXPECTED_COLUMNS)
        self.assertEqual(rows[2][1], "Unidad de pago B")
        self.assertEqual(rows[2][3:], ["A LA FECHA", "98765432109876543210.09"])

    def test_table_rows_are_not_printed_without_the_preview_flag(self):
        code, stdout, stderr, _ = self.run_cli("--tabla", self.root / "tabla.csv")
        self.assertEqual(code, 0, stderr)
        self.assertTrue((self.root / "estructura_historial.json").exists())
        self.assertIn("Filas del historial: 3", stdout)
        self.assertNotIn(sample_periods()[0].institution, stdout)
        self.assertNotIn("$1,234.56", stdout)

    def test_destination_collisions_fail_before_reading_or_writing(self):
        original = self.source.read_bytes()
        output, csv_output = self.root / "resultado.json", self.root / "tabla.csv"
        cases = [
            ("--output", self.source, "--tabla", csv_output),
            ("--output", output, "--tabla", self.source),
            ("--output", output, "--tabla", output),
        ]
        for args in cases:
            with self.subTest(args=args):
                code, _, stderr, parser = self.run_cli(*args)
                self.assertEqual(code, 1)
                self.assertIn("diferentes", stderr)
                parser.assert_not_called()
                self.assertEqual(self.source.read_bytes(), original)
                self.assertFalse(output.exists())
                self.assertFalse(csv_output.exists())

    def test_existing_json_or_csv_remains_intact_and_creates_no_other_output(self):
        output, csv_output = self.root / "resultado.json", self.root / "tabla.csv"
        for existing, other in ((output, csv_output), (csv_output, output)):
            with self.subTest(existing=existing.name):
                original = b"contenido existente\n"
                existing.write_bytes(original)
                code, _, stderr, parser = self.run_cli("--output", output, "--tabla", csv_output)
                self.assertEqual(code, 1)
                self.assertIn("ya existe", stderr)
                parser.assert_not_called()
                self.assertEqual(existing.read_bytes(), original)
                self.assertFalse(other.exists())
                existing.unlink()

    def test_invalid_json_is_a_reported_error_with_no_output(self):
        invalid_documents = [
            b'{"pages": [',
            b'[]',
            b'{"pages": [{"blocks": "incorrecto"}]}',
            b'{"pages": [{"width": "ancho"}]}',
            b'{"pages": [], "warnings": "incorrecto"}',
            b'{"pages": [], "metadata": {"filename": []}}',
            b'{"pages": [], "valor": NaN}',
            b'\xff\xfe\xff',
        ]
        output, csv_output = self.root / "resultado.json", self.root / "tabla.csv"
        for payload in invalid_documents:
            with self.subTest(payload=payload):
                self.source.write_bytes(payload)
                code, stdout, stderr, _ = self.run_cli("--output", output, "--tabla", csv_output)
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertIn("Error de extraccion:", stderr)
                self.assertNotIn("Traceback", stderr)
                self.assertFalse(output.exists())
                self.assertFalse(csv_output.exists())

    def test_pdf_only_ocr_options_are_rejected_for_json_input(self):
        for args in (("--ocr",), ("--tessdata", "directorio-ficticio")):
            with self.subTest(args=args):
                code, _, stderr, parser = self.run_cli(*args)
                self.assertEqual(code, 1)
                self.assertIn("se aplican a entradas PDF", stderr)
                parser.assert_not_called()
                self.assertFalse((self.root / "estructura_historial.json").exists())


if __name__ == "__main__":
    unittest.main()
