"""Regression tests for the original RUSP output and its desktop adapter."""
import csv
import tempfile
import unittest
from concurrent.futures import Future
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

from openpyxl import Workbook

from extractor_sinavid.presentation.rusp_tab import RuspTab
from extractor_sinavid.rusp.formatting import cells
from extractor_sinavid.rusp.models import CURRENT, HEADERS
from extractor_sinavid.rusp.rusp import parse_rusp, rusp_output
from extractor_sinavid.rusp.trajectory import analyze_rusp_rows, export_rusp_csv, load_rusp


HEADER = ("institucion", "nombre_puesto", "sueldo_base_tab", "compensacion_garantizada",
          "anio", "mes", "quincena", "nivel_tab_pagado", "fecha_alta_ultimo_puesto", "id_ur_reportada")
DATA = [HEADER,
        ("Inst B", "Puesto B", 600, 50, 2024, 9, 2, "N22", "01/09/2024", "U2"),
        ("Inst A", "Puesto A", 300, 100, 2024, 5, 2, "N21", "01/05/2024", "U1"),
        ("Inst A", "Puesto A", 200, 100, 2024, 1, 2, "N20", "01/01/2024", "U3")]


class RuspOriginalOutputTest(unittest.TestCase):
    def test_exact_original_schema_and_values(self):
        periods, invalid = parse_rusp(DATA)
        result = analyze_rusp_rows(DATA)
        self.assertEqual(result.rows, rusp_output(periods))
        self.assertEqual(result.invalid_rows, invalid)
        self.assertEqual(HEADERS, ("Sector", "Emp-Inst", "Puesto", "F-Ini", "F-Fin", "Sueldo", "Fuente(s)", "Observaciones"))
        self.assertTrue(all(len(row) == 8 for row in result.rows))
        self.assertEqual(len(result.rows), 2)
        self.assertEqual(result.rows[0].end, CURRENT)
        self.assertEqual(result.rows[1].end, date(2024, 5, 15))
        self.assertEqual(result.rows[1].salary, Decimal("400.00"))
        self.assertIn("inactividad", result.rows[0].notes)

    def test_additional_input_columns_do_not_change_output(self):
        without = [r[:7] for r in DATA]
        self.assertEqual(analyze_rusp_rows(DATA), analyze_rusp_rows(without))

    def test_original_validation(self):
        bad = (*DATA[1][:6], 3, *DATA[1][7:])
        result = analyze_rusp_rows([*DATA, bad])
        self.assertEqual(result.invalid_rows, 1)
        with self.assertRaisesRegex(ValueError, "Faltan columnas RUSP"):
            analyze_rusp_rows([("institucion",), ("A",)])

    def test_csv_excel_import_and_original_export_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            expected = analyze_rusp_rows(DATA)
            xlsx = folder / "input.xlsx"
            wb = Workbook()
            wb.active.append(["Encabezado informativo"])
            for row in DATA:
                wb.active.append(row)
            wb.save(xlsx)
            wb.close()
            self.assertEqual(load_rusp(xlsx), expected)
            csv_path = folder / "input.csv"
            with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
                csv.writer(stream, delimiter=";").writerows(DATA)
            self.assertEqual(load_rusp(csv_path), expected)
            output = folder / "output.csv"
            export_rusp_csv(expected.rows, output)
            with output.open(encoding="utf-8-sig", newline="") as stream:
                exported = list(csv.reader(stream))
            self.assertEqual(exported, [list(HEADERS), *(list(cells(r)) for r in expected.rows)])
            with self.assertRaises(FileExistsError):
                export_rusp_csv(expected.rows, output)

    def test_desktop_renders_and_exports_only_original_rows(self):
        tab = RuspTab.__new__(RuspTab)
        for field in ("load_button", "save_button", "status", "table"):
            setattr(tab, field, Mock())
        result = analyze_rusp_rows(DATA)
        future = Future()
        future.set_result(result)
        tab.poll(future)
        self.assertEqual(tab.result, result)
        self.assertEqual([c.kwargs["values"] for c in tab.table.insert.call_args_list], [cells(r) for r in result.rows])
        tab.save_button.configure.assert_called_with(state="normal")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "output.csv"
            with patch("extractor_sinavid.presentation.rusp_tab.filedialog.asksaveasfilename", return_value=str(path)):
                tab.save()
            with path.open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(next(csv.reader(stream)), list(HEADERS))


if __name__ == "__main__":
    unittest.main()
