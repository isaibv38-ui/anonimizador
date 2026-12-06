"""Synthetic regression tests for SINAVID movement rules."""
import csv
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from extractor_sinavid.domain.models import Period
from extractor_sinavid.sinavid.movements import (
    MOVEMENT_COLUMNS, MovementConfig, detect_movements, movements_to_frame,
    display_movement_rows, export_movements_csv,
)


def record(start, end, salary, institution="Institucion A", unit="Pagaduria A", page=1):
    return Period(institution, date.fromisoformat(start),
                  date.fromisoformat(end) if end else None,
                  page, "Registro sintetico", Decimal(str(salary)) if salary is not None else None,
                  payroll_unit=unit)


class MovementDetectionTest(unittest.TestCase):
    def test_empty_and_single_period(self):
        self.assertEqual(detect_movements([]), [])
        self.assertEqual(detect_movements([record("2024-01-01", None, 100)]), [])
        self.assertEqual(list(movements_to_frame([]).columns), list(MOVEMENT_COLUMNS))

    def test_unsorted_input_and_original_untouched(self):
        items = [record("2024-11-01", None, 160), record("2024-01-01", "2024-10-31", 100)]
        snapshot = list(items)
        result = detect_movements(items)
        self.assertEqual(items, snapshot)
        self.assertEqual(result[0].current.start_date, date(2024, 11, 1))
        self.assertEqual(movements_to_frame(items).at[0, "fecha_movimiento"], date(2024, 11, 1))

    def test_large_nonannual_salary_change_is_only_candidate(self):
        change = detect_movements([
            record("2024-03-01", "2024-10-31", 100),
            record("2024-11-01", None, 160),
        ])[0]
        self.assertEqual(change.gap_days, 0)
        self.assertEqual(change.salary_change_pct, Decimal("60"))
        self.assertIn("CAMBIO_SALARIAL", change.event_types)
        self.assertIn("POSIBLE_CAMBIO_NIVEL", change.event_types)
        self.assertTrue(change.possible_position_change)

    def test_annual_cut_does_not_claim_promotion(self):
        change = detect_movements([
            record("2023-01-01", "2023-12-31", 100),
            record("2024-01-01", None, 150),
        ])[0]
        self.assertIn("AJUSTE_ANUAL_POSIBLE", change.event_types)
        self.assertFalse(change.possible_position_change)

    def test_same_salary_and_continuous_dates(self):
        change = detect_movements([
            record("2006-01-01", "2006-06-30", 100),
            record("2006-07-01", "2006-12-31", 100),
        ])[0]
        self.assertIn("CONTINUIDAD_SIN_CAMBIO_SALARIAL", change.event_types)
        self.assertFalse(change.possible_position_change)

    def test_short_record_transition(self):
        change = detect_movements([
            record("2024-02-16", "2024-02-17", 100),
            record("2024-02-18", None, 104),
        ])[0]
        self.assertIn("PERIODO_CORTO_PREVIO", change.event_types)
        self.assertIn("CAMBIO_SALARIAL", change.event_types)
        self.assertFalse(change.possible_position_change)

    def test_payroll_and_institution_change_are_not_promotion(self):
        change = detect_movements([
            record("2024-03-01", "2024-03-15", 100),
            record("2024-03-16", None, 150, institution="Institucion B", unit="Pagaduria B"),
        ])[0]
        self.assertIn("CAMBIO_INSTITUCION", change.event_types)
        self.assertIn("CAMBIO_PAGADURIA", change.event_types)
        self.assertFalse(change.possible_position_change)
        self.assertEqual(change.segment_id, 2)

    def test_missing_payroll_is_unknown_not_changed(self):
        change = detect_movements([
            record("2024-01-01", "2024-03-31", 100, unit=None),
            record("2024-04-01", None, 160),
        ])[0]
        self.assertNotIn("CAMBIO_PAGADURIA", change.event_types)
        self.assertFalse(change.possible_position_change)

    def test_name_normalization_only_case_accents_and_spaces(self):
        change = detect_movements([
            record("2024-01-01", "2024-03-31", 100, institution="SECRETARÍA  DE PRUEBA", unit="ÁREA A"),
            record("2024-04-01", None, 105, institution="secretaria de prueba", unit="area a"),
        ])[0]
        self.assertNotIn("CAMBIO_INSTITUCION", change.event_types)
        self.assertNotIn("CAMBIO_PAGADURIA", change.event_types)

    def test_gap_days_and_overlap(self):
        gap = detect_movements([
            record("2024-02-01", "2024-10-15", 100),
            record("2025-01-01", None, 200),
        ])[0]
        self.assertEqual(gap.gap_days, 77)
        self.assertIn("INTERRUPCION", gap.event_types)
        self.assertFalse(gap.possible_position_change)
        overlap = detect_movements([
            record("2024-01-01", "2024-03-20", 100),
            record("2024-03-15", None, 150),
        ])[0]
        self.assertEqual(overlap.gap_days, -6)
        self.assertIn("SUPERPOSICION", overlap.event_types)

    def test_duplicate_and_previous_open_end(self):
        item = record("2024-01-01", "2024-03-31", 100)
        duplicate = detect_movements([item, item])[0]
        self.assertEqual(duplicate.event_types, ("REGISTRO_DUPLICADO",))
        open_end = detect_movements([
            record("2024-01-01", None, 100),
            record("2024-04-01", "2024-04-30", 120),
        ])[0]
        self.assertIsNone(open_end.gap_days)
        self.assertIn("PERIODO_ANTERIOR_ABIERTO", open_end.event_types)
        self.assertFalse(open_end.possible_position_change)

    def test_zero_salary_and_configurable_threshold(self):
        changes = detect_movements([
            record("2024-03-01", "2024-03-31", 0),
            record("2024-04-01", None, 100),
        ])
        self.assertIsNone(changes[0].salary_change_pct)
        items = [record("2024-03-01", "2024-03-31", 100),
                 record("2024-04-01", None, 110)]
        self.assertFalse(detect_movements(items)[0].possible_position_change)
        self.assertTrue(detect_movements(items, MovementConfig(unusual_salary_pct=Decimal(9)))[0].possible_position_change)

    def test_invalid_dates_and_threshold(self):
        with self.assertRaises(ValueError):
            detect_movements([record("2024-03-02", "2024-03-01", 100)])
        with self.assertRaises(ValueError):
            MovementConfig(unusual_salary_pct=Decimal(0))

    def test_csv_and_ui_preview_do_not_overwrite(self):
        items = [record("2024-03-01", "2024-03-31", "100.01"),
                 record("2024-04-01", None, "160.07", page=2)]
        frame = movements_to_frame(items)
        self.assertEqual(len(display_movement_rows(frame)), 1)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "movimientos.csv"
            export_movements_csv(frame, target)
            self.assertTrue(target.read_bytes().startswith(b"\xef\xbb\xbf"))
            with target.open(encoding="utf-8-sig", newline="") as stream:
                row = list(csv.DictReader(stream))[0]
            self.assertEqual(row["sueldo_anterior"], "100.01")
            self.assertEqual(row["sueldo_actual"], "160.07")
            self.assertEqual(row["pagina_actual"], "2")
            self.assertEqual(row["posible_cambio_puesto"], "SI")
            with self.assertRaises(FileExistsError):
                export_movements_csv(frame, target)


if __name__ == "__main__":
    unittest.main()
