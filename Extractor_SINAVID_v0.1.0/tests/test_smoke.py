import tempfile
import unittest
from pathlib import Path
from datetime import date
import pymupdf
from extractor_sinavid.bootstrap import build_extractor
from extractor_sinavid.domain.models import Page
from extractor_sinavid.sinavid.parser import SinavidParser
from extractor_sinavid.infrastructure.pdf_reader import PdfReader


class SmokeTest(unittest.TestCase):
    def test_digital_pdf(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.pdf"
            with pymupdf.open() as doc:
                page = doc.new_page()
                page.insert_text((50, 50), "Historial de cotizacion\nDependencia: Institucion de prueba\n01/01/2020 31/12/2020")
                doc.save(path)
            result = build_extractor().run(path)
            self.assertEqual(len(result.periods), 1)
            self.assertEqual(result.periods[0].start_date, date(2020, 1, 1))
            self.assertFalse(result.pages[0].used_ocr)
            self.assertTrue(result.pages[0].words)

    def test_fovissste_exclusion(self):
        text = "Historial de cotizacion\nDependencia: Ejemplo\n01/01/2020 31/12/2020\nHistorial de cotizacion FOVISSSTE\n01/01/2021 31/12/2021"
        records, _ = SinavidParser().parse([Page(1, text)])
        self.assertEqual(len(records), 1)

    def test_ocr_dispatch(self):
        class FakeOCR:
            def read(self, page):
                return Page(page.number + 1, "Texto reconocido", used_ocr=True)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "blank.pdf"
            with pymupdf.open() as doc:
                doc.new_page()
                doc.save(path)
            pages, warnings = PdfReader(ocr=FakeOCR()).read(path)
            self.assertTrue(pages[0].used_ocr)
            self.assertFalse(warnings)


if __name__ == "__main__":
    unittest.main()
