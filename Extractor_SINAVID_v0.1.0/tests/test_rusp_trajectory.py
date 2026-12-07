"""Regression checks for unchanged legacy calculations and closing-row metadata."""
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
from extractor_sinavid.rusp.trajectory import EXTRA_HEADERS, OUTPUT_HEADERS, analyze_rusp_rows, export_rusp_csv, load_rusp


HEADER = ("institucion", "nombre_puesto", "sueldo_base_tab", "compensacion_garantizada",
          "anio", "mes", "quincena", *EXTRA_HEADERS)
OLD = ("Area inicial", "N20", "01/01/2010", "01/01/2024", "01/01/2024")
CLOSE = ("Area final", "N21", "01/02/2010", "02/01/2024", "01/05/2024")
LATEST = ("Area nueva", "N22", "01/03/2010", "01/09/2024", "01/09/2024")
DATA = [HEADER,
        ("Inst B", "Puesto B", 600, 50, 2024, 9, 2, *LATEST),
        ("Inst A", "Puesto A", 100, 50, 2024, 5, 2, *CLOSE),
        ("Inst A", "Puesto A", 300, 100, 2024, 1, 2, *OLD)]


class RuspClosingMetadataTest(unittest.TestCase):
    def assert_original(self, data):
        periods, invalid = parse_rusp(data)
        result = analyze_rusp_rows(data)
        self.assertEqual([r[:8] for r in result.rows], rusp_output(periods))
        self.assertEqual(result.invalid_rows, invalid)
        self.assertTrue(all(len(r) == 13 for r in result.rows))
        return result

    def test_original_values_and_closing_row_not_salary_row(self):
        result = self.assert_original(DATA)
        self.assertEqual(OUTPUT_HEADERS, HEADERS + EXTRA_HEADERS)
        self.assertEqual(len(result.rows), 2)
        self.assertEqual(result.rows[0][4], CURRENT)
        self.assertEqual(result.rows[0][8:], LATEST)
        self.assertEqual(result.rows[1][4], date(2024, 5, 15))
        self.assertEqual(result.rows[1][5], Decimal("400.00"))
        self.assertEqual(result.rows[1][8:], CLOSE)
        self.assertIn("inactividad", result.rows[0][7])

    def test_ascending_input_same_metadata(self):
        result = self.assert_original([HEADER, *reversed(DATA[1:])])
        self.assertEqual(result.rows[0][8:], CLOSE)
        self.assertEqual(result.rows[1][8:], LATEST)

    def test_return_to_same_position_and_inferred_end(self):
        data = [HEADER, ("Inst A", "Puesto A", 200, 0, 2024, 10, 2, *LATEST),
                DATA[1], DATA[3]]
        result = self.assert_original(data)
        self.assertEqual(len(result.rows), 3)
        self.assertEqual(result.rows[0][8:], LATEST)
        self.assertEqual(result.rows[-1][8:], OLD)
        self.assertEqual(result.rows[-1][4], date(2024, 8, 31))

    def test_consecutive_same_position_current_and_missing_values(self):
        data = [HEADER, ("Inst A", "Puesto A", 100, 0, 2024, 5, 2, None, "N21", None, None, None), DATA[3]]
        result = self.assert_original(data)
        self.assertEqual(result.rows[0][4], CURRENT)
        self.assertEqual(result.rows[0][8:], (None, "N21", None, None, None))
        missing = self.assert_original([r[:7] for r in DATA])
        self.assertTrue(all(r[8:] == (None,) * 5 for r in missing.rows))

    def test_same_quincena_uses_one_source_row(self):
        data = [HEADER, DATA[2], (*DATA[2][:7], *OLD), DATA[3]]
        self.assertEqual(self.assert_original(data).rows[0][8:], CLOSE)

    def test_person_boundaries(self):
        data = [(*HEADER, "rfc"), (*DATA[2], "A"), (*DATA[3], "B")]
        result = self.assert_original(data)
        self.assertEqual([r[8:] for r in result.rows], [CLOSE, OLD])

    def test_original_validation(self):
        bad = (*DATA[1][:6], 3, *DATA[1][7:])
        self.assertEqual(self.assert_original([*DATA, bad]).invalid_rows, 1)
        with self.assertRaisesRegex(ValueError, "Faltan columnas RUSP"):
            analyze_rusp_rows([("institucion",), ("A",)])

    def test_csv_excel_import_and_export(self):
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
            self.assertEqual([cells(r) for r in load_rusp(csv_path).rows], [cells(r) for r in expected.rows])
            output = folder / "output.csv"
            export_rusp_csv(expected.rows, output)
            with output.open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(list(csv.reader(stream)), [list(OUTPUT_HEADERS), *(list(cells(r)) for r in expected.rows)])
            with self.assertRaises(FileExistsError):
                export_rusp_csv(expected.rows, output)

    def test_desktop_display_and_export(self):
        tab = RuspTab.__new__(RuspTab)
        for field in ("load_button", "save_button", "status", "table"):
            setattr(tab, field, Mock())
        result = analyze_rusp_rows(DATA)
        future = Future()
        future.set_result(result)
        tab.poll(future)
        self.assertEqual([c.kwargs["values"] for c in tab.table.insert.call_args_list], [cells(r) for r in result.rows])
        tab.save_button.configure.assert_called_with(state="normal")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "output.csv"
            with patch("extractor_sinavid.presentation.rusp_tab.filedialog.asksaveasfilename", return_value=str(path)):
                tab.save()
            with path.open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(next(csv.reader(stream)), list(OUTPUT_HEADERS))


if __name__ == "__main__":
    unittest.main()
