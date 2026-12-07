"""Synthetic RUSP cases; no personal histories committed."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

from extractor_sinavid.rusp.trajectory import (
    DATE_FIELDS, REQUIRED, analyze_rusp, export_rusp_csv, fortnight_bounds, load_rusp,
)


def row(year, month, q, *, position="Puesto A", level="N21", unit="U1", alta="01/01/2024", **extra):
    return dict(anio=year, mes=month, quincena=q, id_ramo="01", id_ur="T00",
                institucion="Institución A", id_ur_reportada=unit, ur_reportada="Área A",
                nombre_puesto=position, nivel_tab_pagado=level, fecha_ingreso_apf="01/01/2024",
                fecha_ingreso_institucion="01/01/2024", fecha_alta_ultimo_puesto=alta, **extra)


def analyze(*rows, **kwargs):
    return analyze_rusp(pd.DataFrame(rows), **kwargs)


class RuspTest(unittest.TestCase):
    def test_original_offset_and_calendar(self):
        self.assertEqual(fortnight_bounds(2026, 1, 1), (date(2025, 12, 17), date(2025, 12, 31)))
        self.assertEqual(fortnight_bounds(2024, 2, 2), (date(2024, 2, 1), date(2024, 2, 14)))
        self.assertEqual(fortnight_bounds(2025, 2, 2, 0), (date(2025, 2, 16), date(2025, 2, 28)))
        for args in [(2024, 13, 1), (2024, 1, 3), (2024, 1, 1, -1)]:
            with self.assertRaises(ValueError):
                fortnight_bounds(*args)

    def test_same_position_changed_alta(self):
        data = analyze(row(2024, 10, 2, alta="01/10/2024"), row(2024, 10, 1), row(2024, 9, 2))
        self.assertEqual(len(data.trajectory), 1)
        r = data.trajectory.iloc[0]
        self.assertEqual((r.fecha_inicio, r.fecha_termino), (date(2024, 9, 1), date(2024, 10, 16)))
        self.assertEqual((r.primer_reporte, r.ultimo_reporte), (date(2024, 9, 16), date(2024, 10, 31)))
        self.assertEqual((r.quincenas, r.registros), (3, 3))
        self.assertEqual(data.events.campo.tolist(), [DATE_FIELDS[2]])
        self.assertEqual(data.events.periodo_reporte.tolist(), [date(2024, 10, 16)])
        self.assertTrue(data.gaps.empty)

    def test_year_rollover_and_normalization(self):
        a, b = row(2024, 12, 2), row(2025, 1, 1)
        b["institucion"] = " INSTITUCION   A "
        b["id_ramo"] = 1
        result = analyze(a, b)
        self.assertEqual(len(result.trajectory), 1)
        self.assertEqual(result.trajectory.iloc[0].quincenas, 2)
        self.assertEqual(result.trajectory.iloc[0].fecha_termino, date(2024, 12, 31))

    def test_separate_by_position_level_and_unit(self):
        result = analyze(row(2024, 3, 1), row(2024, 3, 2, level="N22"),
                         row(2024, 4, 1, position="Puesto B", level="N22"),
                         row(2024, 4, 2, position="Puesto B", level="N22", unit="U2"))
        self.assertEqual(len(result.trajectory), 4)
        self.assertTrue(result.gaps.empty)

    def test_reappearance_and_global_gaps(self):
        result = analyze(row(2024, 1, 1), row(2024, 2, 2))
        self.assertEqual(len(result.trajectory), 2)
        g = result.gaps.iloc[0]
        self.assertEqual((g.inicio_sin_reporte, g.termino_sin_reporte, g.quincenas, g.dias),
                         (date(2024, 1, 16), date(2024, 2, 15), 2, 31))
        self.assertEqual((g.inicio_estimado, g.termino_estimado), (date(2024, 1, 1), date(2024, 1, 31)))

    def test_parallel_positions_and_duplicates(self):
        a, b = row(2024, 1, 1), row(2024, 1, 2)
        result = analyze(a, a.copy(), b, row(2024, 1, 2, position="Puesto B"))
        self.assertEqual(len(result.trajectory), 2)
        self.assertEqual(result.trajectory.registros.tolist(), [3, 1])
        self.assertTrue(result.gaps.empty)

    def test_same_quincena_conflicting_dates(self):
        result = analyze(row(2024, 1, 1), row(2024, 1, 1, alta="02/01/2024"))
        self.assertEqual(len(result.trajectory), 1)
        self.assertEqual(result.events.tipo_evento.tolist(), ["VALORES_CONFLICTIVOS_EN_QUINCENA"])

    def test_declared_dates_do_not_extend_coverage(self):
        result = analyze(row(2025, 3, 2, alta="01/01/2024"))
        r = result.trajectory.iloc[0]
        self.assertEqual(r.fecha_inicio, date(2025, 3, 1))
        self.assertEqual(r.fecha_termino, date(2025, 3, 16))
        self.assertEqual(r.alta_declarada_inicial, "2024-01-01")
        self.assertEqual(r.estado, "ULTIMO_REPORTADO_VIGENCIA_NO_CONFIRMADA")

    def test_requested_columns_and_salary_changes(self):
        a = row(2024, 9, 2, sueldo_base_tab="$12,345.67", sueldo="99999")
        b = row(2024, 10, 1, sueldobasetab="13000.00", alta="01/10/2024")
        result = analyze(a, b)
        self.assertEqual(len(result.trajectory), 1)
        r = result.trajectory.iloc[0]
        self.assertEqual(r.fecha_ingreso_apf, "2024-01-01")
        self.assertEqual(r.fecha_ingreso_institucion, "2024-01-01")
        self.assertEqual(r.fecha_alta_ultimo_puesto, "2024-10-01")
        self.assertEqual(r.sueldo_inicio, "12345.67")
        self.assertEqual(r.sueldo, "13000.00")
        self.assertEqual(result.events.campo.tolist(), ["fecha_alta_ultimo_puesto", "sueldo"])
        self.assertEqual(result.events.valor_anterior.tolist(), ["2024-01-01", "12345.67"])

    def test_missing_and_conflicting_salary(self):
        result = analyze(row(2024, 1, 1, sueldo=100), row(2024, 1, 1, sueldo=200), row(2024, 1, 2))
        self.assertEqual(len(result.trajectory), 1)
        self.assertEqual(result.trajectory.iloc[0].sueldo_inicio, "100.00; 200.00")
        self.assertEqual(result.trajectory.iloc[0].sueldo, "")
        self.assertEqual(result.events.tipo_evento.tolist(), ["SUELDOS_CONFLICTIVOS_EN_QUINCENA", "ACTUALIZACION_SUELDO"])
        with self.assertRaisesRegex(ValueError, "Sueldo básico inválido"):
            analyze(row(2024, 1, 1, sueldo="incorrecto"))

    def test_bad_data_rejected(self):
        with self.assertRaisesRegex(ValueError, "Faltan columnas"):
            analyze_rusp(pd.DataFrame([{"anio": 2024}]))
        with self.assertRaisesRegex(ValueError, "Fila 2"):
            analyze(row(2024, 1, 3))
        with self.assertRaisesRegex(ValueError, "Fila 2"):
            analyze(row(2024, 1, 1, alta="31/02/2024"))
        with self.assertRaisesRegex(ValueError, "más de una persona"):
            analyze(row(2024, 1, 1, rfc="PERSONA_A"), row(2024, 1, 2, rfc="PERSONA_B"))

    def test_empty(self):
        result = analyze_rusp(pd.DataFrame(columns=REQUIRED))
        self.assertTrue(result.trajectory.empty and result.events.empty and result.gaps.empty)

    def test_import_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frame = pd.DataFrame([row(2024, 1, 1)])
            path = root / "input.csv"
            frame.to_csv(path, sep=";", index=False, encoding="utf-8-sig")
            result = load_rusp(path)
            self.assertEqual(len(result.trajectory), 1)
            out = root / "output.csv"
            export_rusp_csv(result.trajectory, out)
            self.assertTrue(out.read_bytes().startswith(b"\xef\xbb\xbf"))
            with self.assertRaises(FileExistsError):
                export_rusp_csv(result.trajectory, out)
            xlsx = root / "input.xlsx"
            frame.to_excel(xlsx, index=False)
            self.assertEqual(len(load_rusp(xlsx).trajectory), 1)


if __name__ == "__main__":
    unittest.main()
