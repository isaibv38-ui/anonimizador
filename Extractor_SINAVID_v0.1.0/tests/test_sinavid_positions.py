"""Synthetic tests for position segmentation; no real employment data."""
import csv
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from extractor_sinavid.domain.models import Period
from extractor_sinavid.sinavid.positions import (
    GAP_COLUMNS, POSITION_COLUMNS, PositionConfig, analyze_positions,
    display_analysis_rows, export_analysis_csv,
)


def p(start, end, salary, unit="Unidad A", institution="Institucion A", page=1):
    return Period(institution, date.fromisoformat(start), date.fromisoformat(end) if end else None,
                  page, "Sintetico", Decimal(str(salary)) if salary is not None else None, unit)


class PositionsTest(unittest.TestCase):
    def test_empty_and_single(self):
        positions, gaps = analyze_positions([])
        self.assertEqual(list(positions.columns), list(POSITION_COLUMNS))
        self.assertEqual(list(gaps.columns), list(GAP_COLUMNS))
        self.assertTrue(positions.empty and gaps.empty)
        positions, gaps = analyze_positions([p("2020-01-01", None, 100)])
        self.assertEqual(len(positions), 1)
        self.assertIsNone(positions.iloc[0].fecha_termino)
        self.assertTrue(gaps.empty)

    def test_cutoff_days_and_annual_adjustments(self):
        items = [p("2018-01-01", "2019-12-31", 100),
                 p("2020-01-01", "2020-04-14", 118),
                 p("2020-04-15", "2020-08-15", 200),
                 p("2020-08-16", "2020-10-31", 224),
                 p("2020-11-01", "2021-01-31", 250),
                 p("2021-02-01", None, 251)]
        original = list(reversed(items))
        positions, gaps = analyze_positions(original)
        self.assertEqual(original, list(reversed(items)))
        self.assertEqual(positions.fecha_inicio.tolist(), [items[i].start_date for i in (0, 2, 3, 4)])
        self.assertEqual(positions.fecha_termino.tolist(), [items[i].end_date for i in (1, 2, 3, 5)])
        self.assertEqual(positions.registros_agrupados.tolist(), [2, 1, 1, 2])
        self.assertIn("AJUSTE_ANUAL_EXTRAORDINARIO_REVISAR", positions.iloc[0].observaciones)
        self.assertEqual(positions.iloc[2].variacion_inicio_pct, Decimal("12"))
        self.assertTrue(gaps.empty)

    def test_threshold_and_small_adjustment(self):
        items = [p("2024-01-01", "2024-03-31", 100), p("2024-04-01", None, 110)]
        self.assertEqual(len(analyze_positions(items)[0]), 2)
        self.assertEqual(len(analyze_positions(items, PositionConfig(Decimal("12")))[0]), 1)
        with self.assertRaises(ValueError):
            PositionConfig(Decimal("0"))

    def test_reversal_is_not_two_promotions(self):
        items = [p("2024-01-01", "2024-05-31", 100),
                 p("2024-06-01", "2024-06-15", 50), p("2024-06-16", None, 100)]
        positions, _ = analyze_positions(items)
        self.assertEqual(len(positions), 1)
        self.assertEqual(positions.iloc[0].observaciones.count("VARIACION_TRANSITORIA_RETORNO_SALARIAL"), 2)

    def test_sustained_decrease_and_off_cut_increase_flagged(self):
        items = [p("2024-01-01", "2024-05-31", 100),
                 p("2024-06-01", "2024-07-02", 80), p("2024-07-03", None, 100)]
        positions, _ = analyze_positions(items)
        self.assertEqual(len(positions), 1)
        self.assertIn("DISMINUCION_SALARIAL_REVISAR", positions.iloc[0].observaciones)
        self.assertIn("AUMENTO_FUERA_DE_CORTE_REVISAR", positions.iloc[0].observaciones)

    def test_payroll_gap_covered_by_other_unit(self):
        items = [p("2020-01-01", "2020-01-31", 100),
                 p("2020-02-01", "2020-02-29", 200, unit="Unidad B"),
                 p("2020-03-01", None, 100)]
        positions, gaps = analyze_positions(items)
        self.assertEqual(len(positions), 3)
        self.assertEqual(positions.iloc[1].motivo_inicio, "REINGRESO_PAGADURIA")
        self.assertEqual(positions.iloc[1].dias_sin_cotizacion_pagaduria, 29)
        self.assertEqual(gaps.alcance.tolist(), ["PAGADURIA"])
        self.assertEqual(gaps.dias.tolist(), [29])
        self.assertEqual(gaps.dias_sin_cotizacion_global.tolist(), [0])

    def test_global_and_partial_coverage(self):
        items = [p("2024-01-01", "2024-01-31", 100),
                 p("2024-02-10", "2024-02-20", 200, unit="Unidad B"),
                 p("2024-03-01", None, 100)]
        _, gaps = analyze_positions(items)
        self.assertEqual(gaps.alcance.tolist(), ["GLOBAL", "GLOBAL", "PAGADURIA"])
        self.assertEqual(gaps.dias.tolist(), [9, 9, 29])
        self.assertEqual(gaps.dias_sin_cotizacion_global.tolist(), [9, 9, 18])

    def test_concurrent_units_compared_independently(self):
        items = [p("2024-01-01", "2024-06-30", 100),
                 p("2024-02-01", "2024-12-31", 15, unit="Unidad B"),
                 p("2024-07-01", None, 110)]
        positions, gaps = analyze_positions(items)
        self.assertEqual(len(positions), 3)
        self.assertEqual(positions.iloc[1].variacion_inicio_pct, Decimal(10))
        self.assertTrue(gaps.empty)

    def test_nested_overlaps_do_not_create_false_gaps(self):
        items = [p("2024-01-01", "2024-12-31", 100),
                 p("2024-02-01", "2024-03-31", 200),
                 p("2025-01-01", None, 200)]
        positions, gaps = analyze_positions(items)
        self.assertEqual(positions.motivo_inicio.tolist(), ["PRIMER_REGISTRO_PAGADURIA", "SUPERPOSICION_REVISAR", "CONTINUIDAD_AMBIGUA_REVISAR"])
        self.assertTrue(gaps.empty)

    def test_open_previous_period(self):
        items = [p("2024-01-01", None, 100), p("2024-02-01", "2024-02-28", 120)]
        positions, gaps = analyze_positions(items)
        self.assertEqual(positions.iloc[1].motivo_inicio, "PERIODO_ABIERTO_PREVIO_REVISAR")
        self.assertTrue(gaps.empty)

    def test_duplicate_preserved_as_source_count_and_normalization(self):
        items = [p("2024-01-01", "2024-03-31", 100, unit="Unidad A", page=1),
                 p("2024-01-01", "2024-03-31", 100, unit="UNIDAD  Á", page=2),
                 p("2024-04-01", None, 101, page=3)]
        positions, _ = analyze_positions(items)
        self.assertEqual(len(positions), 1)
        self.assertEqual(positions.iloc[0].registros_agrupados, 3)
        self.assertEqual(positions.iloc[0].paginas_origen, "1, 2, 3")

    def test_unknown_payroll_and_missing_salary(self):
        unknown = [p("2024-01-01", "2024-03-31", 100, unit=None), p("2024-04-01", None, 200, unit=None)]
        self.assertEqual(len(analyze_positions(unknown)[0]), 2)
        items = [p("2024-01-01", "2024-03-31", None), p("2024-04-01", "2024-04-30", 0),
                 p("2024-05-01", None, 200)]
        positions, _ = analyze_positions(items)
        self.assertEqual(len(positions), 1)
        self.assertIn("SUELDO_NO_COMPARABLE", positions.iloc[0].observaciones)

    def test_invalid_dates(self):
        with self.assertRaises(ValueError):
            analyze_positions([p("2024-01-02", "2024-01-01", 100)])

    def test_csv_export_and_display(self):
        positions, gaps = analyze_positions([p("2024-01-01", "2024-01-31", "100.01"), p("2024-03-01", None, "160.00")])
        self.assertEqual(display_analysis_rows(positions)[1][4], "A LA FECHA")
        with tempfile.TemporaryDirectory() as directory:
            for frame in (positions, gaps):
                target = Path(directory) / ("positions.csv" if frame is positions else "gaps.csv")
                export_analysis_csv(frame, target)
                self.assertTrue(target.read_bytes().startswith(b"\xef\xbb\xbf"))
                with target.open(encoding="utf-8-sig", newline="") as stream:
                    rows = list(csv.DictReader(stream))
                self.assertEqual(len(rows), len(frame))
                self.assertEqual(list(rows[0]), list(frame.columns))
                with self.assertRaises(FileExistsError):
                    export_analysis_csv(frame, target)


if __name__ == "__main__":
    unittest.main()
