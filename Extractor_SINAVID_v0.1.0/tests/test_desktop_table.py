"""Desktop workflow checks without opening a Tk window."""
import csv
import io
import tempfile
import unittest
from concurrent.futures import Future
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

from extractor_sinavid.domain.models import Page, Period, Result
from extractor_sinavid.presentation.desktop import Desktop


class DesktopTableTest(unittest.TestCase):
    def setUp(self):
        self.desktop = Desktop.__new__(Desktop)
        self.desktop.root = Mock()
        self.desktop.pool = Mock()
        self.desktop.result = None
        self.desktop.frame = None
        self.desktop.source_path = None
        for name in ("table", "tabs", "table_tab", "open_btn", "json_btn", "save_btn", "csv_btn", "status", "raw", "warnings"):
            setattr(self.desktop, name, Mock())
        self.desktop.table.get_children.return_value = ()

    @staticmethod
    def sample_result():
        period = Period(
            "Institución de prueba", date(2020, 1, 1), None, 2,
            "Fila ficticia", Decimal("1234.56"), payroll_unit="Pagaduría de prueba",
        )
        return Result([Page(2, "Texto ficticio")], [period], [])

    def complete(self, result):
        future = Future()
        future.set_result(result)
        self.desktop.poll(future)

    def test_completed_result_displays_five_fields_and_open_term(self):
        self.desktop.source_path = Path("historial.pdf")
        self.complete(self.sample_result())
        self.assertEqual(
            self.desktop.table.insert.call_args.kwargs["values"],
            ("Institución de prueba", "Pagaduría de prueba", "01/01/2020", "A LA FECHA", "$1,234.56"),
        )
        self.assertEqual(
            list(self.desktop.frame.columns),
            ["institucion", "pagaduria", "fecha_inicio", "fecha_termino", "sueldo_basico"],
        )
        self.desktop.csv_btn.configure.assert_called_with(state="normal")
        self.desktop.save_btn.configure.assert_called_with(state="normal")
        self.desktop.open_btn.configure.assert_called_with(state="normal")
        self.desktop.json_btn.configure.assert_called_with(state="normal")
        self.desktop.tabs.select.assert_called_once_with(self.desktop.table_tab)
        self.assertEqual(self.desktop.status.set.call_args.args[0],
                         "historial.pdf | 1 páginas | 1 filas de cotización | 0 advertencias")

    def test_empty_result_keeps_warnings_reviewable_and_csv_disabled(self):
        self.complete(Result([Page(1, "Sin tabla")], [], ["No se reconocieron filas."]))
        self.desktop.table.insert.assert_not_called()
        self.desktop.csv_btn.configure.assert_called_with(state="disabled")
        self.desktop.save_btn.configure.assert_called_with(state="normal")
        self.desktop.warnings.insert.assert_called_with("1.0", "No se reconocieron filas.")
        self.desktop.tabs.select.assert_called_once_with(self.desktop.table_tab)

    def test_failed_extraction_clears_result_and_disables_exports(self):
        future = Future()
        future.set_exception(ValueError("JSON inválido"))
        with patch("extractor_sinavid.presentation.desktop.messagebox.showerror") as error:
            self.desktop.poll(future)
        self.assertIsNone(self.desktop.result)
        self.assertIsNone(self.desktop.frame)
        self.desktop.csv_btn.configure.assert_called_with(state="disabled")
        self.desktop.save_btn.configure.assert_called_with(state="disabled")
        self.desktop.open_btn.configure.assert_called_with(state="normal")
        self.desktop.json_btn.configure.assert_called_with(state="normal")
        error.assert_called_once_with("Error", "JSON inválido")

    def test_open_json_clears_previous_table_and_uses_background_extraction(self):
        self.complete(self.sample_result())
        pending = Future()
        self.desktop.pool.submit.return_value = pending
        with patch("extractor_sinavid.presentation.desktop.filedialog.askopenfilename", return_value="estructura.json") as chooser:
            with patch("extractor_sinavid.presentation.desktop.build_extractor") as build:
                self.desktop.open_json()
                # Running the submitted worker simulates the executor, not the Tk thread.
                worker = self.desktop.pool.submit.call_args.args[0]
                worker()
                build.return_value.run.assert_called_once_with(Path("estructura.json"))
        chooser.assert_called_once_with(title="Importar JSON de extracción",
                                        filetypes=[("JSON de extracción", "*.json")])
        self.assertIsNone(self.desktop.result)
        self.assertIsNone(self.desktop.frame)
        self.desktop.csv_btn.configure.assert_called_with(state="disabled")
        self.desktop.save_btn.configure.assert_called_with(state="disabled")
        self.desktop.open_btn.configure.assert_called_with(state="disabled")
        self.desktop.json_btn.configure.assert_called_with(state="disabled")
        self.desktop.root.after.assert_called()

    def test_pdf_action_generates_visible_table_without_requesting_json(self):
        future = Future()
        self.desktop.pool.submit.return_value = future
        with patch("extractor_sinavid.presentation.desktop.filedialog.askopenfilename", return_value="historial.pdf") as chooser:
            with patch("extractor_sinavid.presentation.desktop.build_extractor") as build:
                build.return_value.run.return_value = self.sample_result()
                self.desktop.open()
                self.desktop.open_btn.configure.assert_called_with(state="disabled")
                self.desktop.json_btn.configure.assert_called_with(state="disabled")
                worker = self.desktop.pool.submit.call_args.args[0]
                future.set_result(worker())
                self.desktop.poll(future)
                build.return_value.run.assert_called_once_with(Path("historial.pdf"))
        chooser.assert_called_once_with(title="Cargar PDF SINAVID", filetypes=[("PDF SINAVID", "*.pdf")])
        self.desktop.table.insert.assert_called_once_with(
            "", "end", values=("Institución de prueba", "Pagaduría de prueba", "01/01/2020", "A LA FECHA", "$1,234.56"),
        )
        self.desktop.tabs.select.assert_called_once_with(self.desktop.table_tab)
        self.desktop.open_btn.configure.assert_called_with(state="normal")
        self.desktop.json_btn.configure.assert_called_with(state="normal")

    def test_save_csv_exports_the_displayed_dataframe(self):
        self.complete(self.sample_result())
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "tabla.csv"
            with patch("extractor_sinavid.presentation.desktop.filedialog.asksaveasfilename", return_value=str(output)):
                self.desktop.save_table()
            self.assertTrue(output.is_file())
            content = output.read_text(encoding="utf-8-sig")
            dialect = csv.Sniffer().sniff(content, delimiters=",;")
            rows = list(csv.reader(io.StringIO(content), dialect))
            self.assertEqual(len(rows), 2)
            self.assertEqual(len(rows[0]), 5)
            self.assertIn("Institución de prueba", rows[1])
            self.assertEqual(rows[1][1], "Pagaduría de prueba")
            self.assertIn("A LA FECHA", rows[1])
        self.assertIn("Tabla CSV exportada:", self.desktop.status.set.call_args.args[0])


    def test_movements_are_rendered_in_separate_tab_and_exported(self):
        self.desktop.moves_table = Mock()
        self.desktop.moves_csv_btn = Mock()
        self.desktop.moves_table.get_children.return_value = ()
        first = Period(
            "Institución de prueba", date(2020, 1, 1), date(2020, 10, 31),
            1, "Primera fila", Decimal("100.00"), payroll_unit="Pagaduría de prueba",
        )
        second = Period(
            "Institución de prueba", date(2020, 11, 1), None,
            2, "Segunda fila", Decimal("160.00"), payroll_unit="Pagaduría de prueba",
        )
        self.complete(Result([Page(1, "P1"), Page(2, "P2")], [first, second], []))
        self.assertEqual(len(self.desktop.frame), 2)
        self.assertEqual(len(self.desktop.movements_frame), 1)
        self.desktop.moves_table.insert.assert_called_once()
        inserted = self.desktop.moves_table.insert.call_args.kwargs["values"]
        self.assertEqual(inserted[0], "01/11/2020")
        self.assertIn("POSIBLE_CAMBIO_NIVEL", inserted[1])
        self.assertEqual(inserted[2], "+60.00%")
        self.assertEqual(inserted[4], "Revisar")
        self.desktop.moves_csv_btn.configure.assert_called_with(state="normal")
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "movimientos.csv"
            with patch("extractor_sinavid.presentation.desktop.filedialog.asksaveasfilename",
                       return_value=str(output)):
                self.desktop.save_movements()
            with output.open(encoding="utf-8-sig", newline="") as stream:
                exported = list(csv.DictReader(stream))
            self.assertEqual(len(exported), 1)
            self.assertEqual(exported[0]["tipo_evento"].split(", ")[-1], "POSIBLE_CAMBIO_NIVEL")
            self.assertEqual(exported[0]["fecha_movimiento"], "2020-11-01")

    def test_empty_movements_disable_export_without_changing_history(self):
        self.desktop.moves_table = Mock()
        self.desktop.moves_csv_btn = Mock()
        self.desktop.moves_table.get_children.return_value = ()
        self.complete(self.sample_result())
        self.assertEqual(len(self.desktop.frame), 1)
        self.assertTrue(self.desktop.movements_frame.empty)
        self.desktop.moves_csv_btn.configure.assert_called_with(state="disabled")
        self.desktop.moves_table.insert.assert_not_called()
        with patch("extractor_sinavid.presentation.desktop.filedialog.asksaveasfilename") as dialog:
            self.desktop.save_movements()
        dialog.assert_not_called()


if __name__ == "__main__":
    unittest.main()
