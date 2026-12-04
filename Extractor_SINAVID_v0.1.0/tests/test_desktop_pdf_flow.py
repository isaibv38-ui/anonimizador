"""Exercise the real PDF extraction through the desktop's loading workflow."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from extractor_sinavid.presentation.desktop import Desktop
from test_sinavid_pipeline import write_synthetic_pdf


class DesktopPdfFlowTest(unittest.TestCase):
    def test_selecting_pdf_automatically_displays_its_rows_without_json_file(self):
        desktop = Desktop.__new__(Desktop)
        desktop.root = Mock()
        desktop.result = None
        desktop.frame = None
        desktop.source_path = None
        for name in ("table", "open_btn", "json_btn", "save_btn", "csv_btn", "status",
                     "raw", "warnings", "tabs", "table_tab"):
            setattr(desktop, name, Mock())
        desktop.table.get_children.return_value = ()

        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "historial_ficticio.pdf"
            write_synthetic_pdf(pdf_path)
            # Only Tk widgets and the file chooser are simulated; PDF reading,
            # JSON construction, parsing and DataFrame formatting are real.
            with ThreadPoolExecutor(max_workers=1) as pool:
                desktop.pool = pool
                with patch("extractor_sinavid.presentation.desktop.filedialog.askopenfilename",
                           return_value=str(pdf_path)):
                    desktop.open()
            # The worker has completed; execute the callback scheduled on Tk.
            desktop.root.after.call_args.args[1]()

            self.assertEqual(len(desktop.result.periods), 3)
            self.assertFalse(desktop.result.warnings)
            self.assertEqual(desktop.source_path, pdf_path)
            self.assertEqual(list(desktop.frame.columns),
                             ["institucion", "pagaduria", "fecha_inicio", "fecha_termino", "sueldo_basico"])
            self.assertEqual(
                [call.kwargs["values"] for call in desktop.table.insert.call_args_list],
                [("SECRETARÍA DE PRUEBA", "UNIDAD DE PAGO SUR", "01/01/2019", "A LA FECHA", "$14,850.01"),
                 ("INSTITUTO DE EJEMPLO", "UNIDAD DE PAGO NORTE", "01/01/2018", "31/12/2018", "$13,005.50"),
                 ("INSTITUTO DE EJEMPLO", "UNIDAD DE PAGO NORTE", "01/02/2017", "31/12/2017", "$12,450.37")],
            )
            desktop.tabs.select.assert_called_with(desktop.table_tab)
            desktop.open_btn.configure.assert_called_with(state="normal")
            desktop.json_btn.configure.assert_called_with(state="normal")
            desktop.csv_btn.configure.assert_called_with(state="normal")
            self.assertIn(pdf_path.name, desktop.status.set.call_args.args[0])
            self.assertEqual({path.name for path in Path(directory).iterdir()}, {pdf_path.name})


if __name__ == "__main__":
    unittest.main()
