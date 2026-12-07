"""Exercise the new desktop analysis without a real Tk window."""
import csv
import tempfile
import unittest
from concurrent.futures import Future
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

from extractor_sinavid.domain.models import Page, Period, Result
from extractor_sinavid.presentation.desktop import Desktop


class DesktopPositionsTest(unittest.TestCase):
    def setUp(self):
        self.desktop = Desktop.__new__(Desktop)
        self.desktop.source_path = Path("synthetic.pdf")
        for name in ("root", "table", "table_tab", "tabs", "raw", "warnings",
                     "status", "open_btn", "json_btn", "save_btn", "csv_btn",
                     "moves_table", "moves_csv_btn", "positions_table",
                     "positions_csv_btn", "gaps_table", "gaps_csv_btn"):
            setattr(self.desktop, name, Mock())
        for name in ("table", "moves_table", "positions_table", "gaps_table"):
            getattr(self.desktop, name).get_children.return_value = ()

    def complete(self):
        items = [
            Period("Institucion A", date(2020, 1, 1), date(2020, 4, 14), 1, "", Decimal("100"), "Unidad A"),
            Period("Institucion A", date(2020, 4, 15), date(2020, 6, 30), 1, "", Decimal("120"), "Unidad A"),
            Period("Institucion A", date(2020, 7, 16), None, 2, "", Decimal("130"), "Unidad A"),
        ]
        future = Future()
        future.set_result(Result([Page(1, "Sintetico")], items, []))
        self.desktop.poll(future)

    def test_populate_export_and_reset(self):
        self.complete()
        self.assertEqual(len(self.desktop.frame), 3)
        self.assertEqual(len(self.desktop.movements_frame), 2)
        self.assertEqual(len(self.desktop.positions_frame), 3)
        self.assertEqual(self.desktop.positions_table.insert.call_count, 3)
        self.assertEqual(len(self.desktop.gaps_frame), 2)
        self.desktop.positions_csv_btn.configure.assert_called_with(state="normal")
        self.desktop.gaps_csv_btn.configure.assert_called_with(state="normal")
        self.assertEqual(self.desktop.positions_frame.iloc[1].motivo_inicio,
                         "POSIBLE_CAMBIO_PUESTO_NIVEL_RETABULACION")
        self.assertEqual(self.desktop.gaps_frame.iloc[0].dias, 15)
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / "positions.csv", Path(folder) / "gaps.csv"]
            for save, path, count in ((self.desktop.save_positions, paths[0], 3),
                                      (self.desktop.save_gaps, paths[1], 2)):
                with patch("extractor_sinavid.presentation.desktop.filedialog.asksaveasfilename",
                           return_value=str(path)):
                    save()
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    self.assertEqual(len(list(csv.DictReader(stream))), count)
        self.desktop._clear_position_analysis()
        self.assertIsNone(self.desktop.positions_frame)
        self.assertIsNone(self.desktop.gaps_frame)
        self.desktop.positions_csv_btn.configure.assert_called_with(state="disabled")
        self.desktop.gaps_csv_btn.configure.assert_called_with(state="disabled")

    def test_new_analysis_failure_preserves_original_history(self):
        with patch("extractor_sinavid.presentation.desktop.analyze_positions",
                   side_effect=ValueError("Error sintetico")):
            self.complete()
        self.assertEqual(len(self.desktop.frame), 3)
        self.assertIsNone(self.desktop.positions_frame)
        self.desktop.csv_btn.configure.assert_called_with(state="normal")
        self.desktop.positions_csv_btn.configure.assert_called_with(state="disabled")
        self.assertIn("Error sintetico", self.desktop.warnings.insert.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
