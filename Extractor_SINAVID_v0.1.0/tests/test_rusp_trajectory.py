"""Regression checks for restored original RUSP engine and metadata adapter."""
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
from openpyxl import Workbook

from extractor_sinavid.rusp import rusp as original
from extractor_sinavid.rusp.models import CURRENT
from extractor_sinavid.rusp.trajectory import analyze_rusp, analyze_rusp_rows, export_rusp_csv, load_rusp


def row(year, month, q, *, puesto="Puesto A", nivel="N21", alta="01/01/2024", sueldo=100, comp=25, **extra):
    return dict(anio=year, mes=month, quincena=q, id_ramo="01", id_ur="T00",
                institucion="Institución A", id_ur_reportada="U1", ur_reportada="Área A",
                nombre_puesto=puesto, nivel_tab_pagado=nivel, fecha_ingreso_apf="01/01/2024",
                fecha_ingreso_institucion="01/01/2024", fecha_alta_ultimo_puesto=alta,
                sueldo_base_tab=sueldo, compensacion_garantizada=comp, **extra)


def analyze(*rows):
    return analyze_rusp(pd.DataFrame(rows))


class LegacyRuspTest(unittest.TestCase):
    def test_raw_shift_then_boundary(self):
        frame = pd.DataFrame([row(2017, 10, 2), row(2017, 10, 1)])
        columns = original.column_indexes(frame.columns)
        record = original.rusp_record(tuple(frame.iloc[0]), columns)
        self.assertEqual(record.end, date(2017, 10, 16))
        self.assertEqual(original.fortnight_boundary(record.end, closing=True), date(2017, 10, 15))
        self.assertEqual(original.fortnight_boundary(date(2024, 2, 14), closing=True), date(2024, 2, 15))

    def test_exact_original_output(self):
        frame = pd.DataFrame([row(2024, 9, 2, puesto="Puesto B", sueldo=600, comp=50),
                              row(2024, 5, 2, sueldo=300, comp=100), row(2024, 1, 2, sueldo=200, comp=100)])
        periods, invalid = original.parse_rusp([tuple(frame.columns), *frame.itertuples(index=False, name=None)])
        expected = original.rusp_output(periods)
        result = analyze_rusp(frame).trajectory
        self.assertEqual(invalid, 0)
        self.assertEqual(list(result.fecha_inicio), [r.start for r in expected])
        self.assertEqual(list(result.fecha_termino), [r.end for r in expected])
        self.assertEqual(list(result.sueldo), [str(r.salary) for r in expected])
        self.assertEqual(result.iloc[1].fecha_termino, date(2024, 5, 15))
        self.assertEqual(result.iloc[1].sueldo, "400.00")

    def test_declared_and_level_changes_are_preserved_not_new_grouping(self):
        result = analyze(row(2024, 10, 2, alta="01/10/2024", nivel="N22"), row(2024, 10, 1))
        self.assertEqual(len(result.trajectory), 1)
        r = result.trajectory.iloc[0]
        self.assertEqual(r.fecha_inicio, date(2024, 9, 16))
        self.assertEqual(r.fecha_termino, CURRENT)
        self.assertEqual(r.fecha_alta_ultimo_puesto, "2024-10-01")
        self.assertEqual(r.alta_declarada_inicial, "2024-01-01")
        self.assertEqual(r.nivel_tab_pagado, "N22")
        self.assertEqual(set(result.events.campo), {"nivel_tab_pagado", "fecha_alta_ultimo_puesto"})
        self.assertEqual(r.fecha_ingreso_apf, "2024-01-01")
        self.assertEqual(r.fecha_ingreso_institucion, "2024-01-01")

    def test_legacy_salary_endpoint_and_latest_components(self):
        result = analyze(row(2024, 4, 2, sueldo=100, comp=50), row(2024, 4, 1, sueldo=250, comp=50))
        r = result.trajectory.iloc[0]
        self.assertEqual(r.sueldo, "300.00")
        self.assertEqual(r.sueldo_base_tab, "100.00")
        self.assertEqual(r.compensacion_garantizada, "50.00")
        self.assertEqual(r.sueldo_inicio, "300.00")
        self.assertEqual(result.events.campo.tolist(), ["sueldo_base_tab"])

    def test_legacy_bridges_gap_but_adapter_reports_it(self):
        result = analyze(row(2024, 1, 2), row(2024, 3, 2))
        self.assertEqual(len(result.trajectory), 1)
        self.assertEqual(result.gaps.iloc[0].quincenas, 3)
        self.assertIn("HUECOS_EN_TRAMO_ORIGINAL_REVISAR", result.trajectory.iloc[0].observaciones)

    def test_requested_columns_and_missing_pay(self):
        a = row(2024, 1, 2)
        a.pop("sueldo_base_tab")
        a.pop("compensacion_garantizada")
        r = analyze(a).trajectory.iloc[0]
        self.assertEqual(r.sueldo, "")
        self.assertEqual(r.id_ur_reportada, "U1")
        self.assertEqual(r.ur_reportada, "Área A")
        self.assertIn("SUELDO_NO_INFORMADO", r.observaciones)

    def test_input_order_and_legacy_inactivity(self):
        a, b = row(2024, 1, 2), row(2024, 9, 2, puesto="Puesto B")
        forward = analyze(a, b).trajectory
        backward = analyze(b, a).trajectory
        self.assertEqual(list(forward.fecha_inicio), list(reversed(backward.fecha_inicio)))
        self.assertEqual(forward.iloc[0].fecha_termino, date(2024, 8, 31))

    def test_duplicates_and_conflicts(self):
        result = analyze(row(2024, 1, 2), row(2024, 1, 2, nivel="N22"))
        self.assertEqual(result.trajectory.iloc[0].registros, 2)
        self.assertEqual(result.trajectory.iloc[0].quincenas, 1)
        self.assertIn("VALORES_CONFLICTIVOS_EN_QUINCENA", result.events.tipo_evento.tolist())

    def test_original_invalid_rows_and_identity(self):
        result = analyze(row(2024, 1, 2), row(2024, 13, 2))
        self.assertIn("Filas omitidas", result.trajectory.iloc[0].observaciones)
        with self.assertRaisesRegex(ValueError, "más de una identidad"):
            analyze(row(2024, 1, 2, rfc="A"), row(2024, 2, 2, rfc="B"))
        with self.assertRaisesRegex(ValueError, "Faltan columnas"):
            analyze_rusp_rows([["institucion"], ["Prueba"]])

    def test_header_search_and_excel_csv(self):
        frame = pd.DataFrame([row(2024, 1, 2)])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.xlsx"
            wb = Workbook()
            wb.active.append(["Exportación de prueba"])
            wb.active.append(list(frame.columns))
            wb.active.append(list(frame.iloc[0]))
            wb.save(path)
            wb.close()
            result = load_rusp(path)
            self.assertEqual(len(result.trajectory), 1)
            csv_path = Path(directory) / "input.csv"
            frame.to_csv(csv_path, index=False, sep=";")
            self.assertEqual(len(load_rusp(csv_path).trajectory), 1)
            out = Path(directory) / "output.csv"
            export_rusp_csv(result.trajectory, out)
            self.assertTrue(out.read_bytes().startswith(b"\xef\xbb\xbf"))
            with self.assertRaises(FileExistsError):
                export_rusp_csv(result.trajectory, out)

    def test_original_person_separation(self):
        frame = pd.DataFrame([row(2024, 1, 2, rfc="A"), row(2024, 1, 2, rfc="B")])
        periods, _ = original.parse_rusp([tuple(frame.columns), *frame.itertuples(index=False, name=None)])
        self.assertEqual(len(original.rusp_output(periods)), 2)


if __name__ == "__main__":
    unittest.main()
