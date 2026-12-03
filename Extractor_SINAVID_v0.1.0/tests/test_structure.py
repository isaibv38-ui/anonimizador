import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from extractor_sinavid.bootstrap import build_extractor
from extractor_sinavid.domain.models import Page, Word
from extractor_sinavid.extraction_cli import extract_pdf, main
from extractor_sinavid.infrastructure.export import export_json, result_to_dict
from extractor_sinavid.infrastructure.pdf_reader import PdfReader
from extractor_sinavid.infrastructure.structure import page_to_dict


class StructureTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def pdf(self, text=None, rotation=0):
        path = self.root / 'sample.pdf'
        text = text if text is not None else (
            'Historial de cotizacion\nDependencia: Institucion de prueba\n'
            '01/01/2020 31/12/2020'
        )
        with pymupdf.open() as doc:
            page = doc.new_page(width=400, height=600)
            page.insert_text((50, 50), text)
            page.set_rotation(rotation)
            doc.save(path)
        return path

    def test_desktop_and_manual_export_have_identical_full_schema(self):
        path = self.pdf()
        result = build_extractor().run(path)
        output = self.root / 'desktop.json'
        export_json(result, output)
        actual = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(actual, extract_pdf(path))
        self.assertEqual(actual['schema_version'], 2)
        self.assertEqual(actual['metadata']['filename'], 'sample.pdf')
        self.assertEqual(actual['periods'][0]['start_date'], '2020-01-01')
        self.assertEqual(actual['warnings'], result.warnings)
        page = actual['pages'][0]
        self.assertEqual((page['width'], page['height']), (400, 600))
        self.assertEqual(page['number'], page['page'])
        self.assertFalse(page['used_ocr'])
        self.assertEqual(page['method'], 'native')
        for block in page['blocks']:
            self.assertEqual(block['text'], '\n'.join(line['text'] for line in block['lines']))
            for line in block['lines']:
                self.assertEqual(line['text'], ' '.join(w['text'] for w in line['words']))
                self.assertEqual(line['word_count'], len(line['words']))
                self.assertTrue(all(key in line['words'][0] for key in ('x0', 'y0', 'x1', 'y1')))
        total = sum(line['word_count'] for block in page['blocks'] for line in block['lines'])
        self.assertEqual(total, page['word_count'])
        self.assertEqual(total, actual['metadata']['total_words'])

    def test_cli_text_option_uses_the_same_export(self):
        path = self.pdf()
        output = self.root / 'manual.json'
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main([str(path), '--output', str(output), '--texto'])
        self.assertEqual(code, 0)
        self.assertIn('Historial de cotizacion', stdout.getvalue())
        self.assertEqual(json.loads(output.read_text(encoding='utf-8')), extract_pdf(path))

    def test_rotated_native_page_uses_unrotated_dimensions_and_coordinates(self):
        path = self.pdf(rotation=90)
        result = extract_pdf(path)
        page = result['pages'][0]
        self.assertEqual(page['rotation'], 90)
        self.assertEqual((page['width'], page['height']), (400, 600))
        self.assertEqual(result['metadata']['coordinate_space'], 'unrotated')
        for block in page['blocks']:
            for line in block['lines']:
                for word in line['words']:
                    self.assertTrue(0 <= word['x0'] < word['x1'] <= page['width'])
                    self.assertTrue(0 <= word['y0'] < word['y1'] <= page['height'])

    def test_grouping_preserves_word_order_coordinates_and_empty_pages(self):
        page = Page(2, 'unused raw text', (
            Word('segundo', (50, 10, 90, 20), 0, 0, 1),
            Word('primero', (10, 10, 45, 20), 0, 0, 0),
            Word('otra linea', (10, 30, 80, 40), 0, 1, 0),
            Word('bloque', (10, 50, 80, 60), 1, 0, 0),
        ))
        payload = page_to_dict(page)
        self.assertEqual(payload['blocks'][0]['lines'][0]['text'], 'primero segundo')
        self.assertEqual(payload['blocks'][0]['bbox'], {'x0': 10, 'y0': 10, 'x1': 90, 'y1': 40})
        self.assertEqual(payload['block_count'], 2)
        self.assertEqual(payload['word_count'], 4)
        empty = page_to_dict(Page(1, ''))
        self.assertEqual(empty['blocks'], [])
        self.assertEqual(empty['word_count'], 0)

    def test_default_threshold_and_ocr_words_share_structure(self):
        class FakeOCR:
            calls = 0
            def read(self, page):
                self.calls += 1
                return Page(page.number + 1, 'Nombre: Persona',
                            (Word('Nombre:', (10, 20, 60, 30), 0, 0, 0),
                             Word('Persona', (65, 20, 100, 30), 0, 0, 1)), True)
        path = self.root / 'threshold.pdf'
        with pymupdf.open() as doc:
            for length in (39, 40):
                doc.new_page(width=400, height=600).insert_text((50, 50), 'A' * length)
            doc.save(path)
        ocr = FakeOCR()
        pages, warnings = PdfReader(ocr=ocr).read(path)
        self.assertEqual(ocr.calls, 1)
        self.assertFalse(warnings)
        self.assertTrue(pages[0].used_ocr)
        self.assertFalse(pages[1].used_ocr)
        payload = page_to_dict(pages[0])
        self.assertEqual(payload['method'], 'ocr')
        self.assertEqual((payload['width'], payload['height']), (400, 600))
        self.assertEqual(payload['blocks'][0]['lines'][0]['text'], 'Nombre: Persona')
        self.assertEqual(payload['blocks'][0]['lines'][0]['words'][1]['x0'], 65)

    def test_forced_ocr_and_fallback_preserve_page(self):
        class FailingOCR:
            calls = 0
            def read(self, page):
                self.calls += 1
                raise RuntimeError('simulated OCR failure')
        path = self.pdf()
        ocr = FailingOCR()
        pages, warnings = PdfReader(ocr=ocr, force_ocr=True).read(path)
        self.assertEqual(ocr.calls, 1)
        self.assertEqual(len(pages), 1)
        self.assertFalse(pages[0].used_ocr)
        self.assertIn('Historial de cotizacion', pages[0].text)
        self.assertTrue(pages[0].words)
        self.assertEqual(len(warnings), 1)
        self.assertIn('OCR no disponible o fallido', warnings[0])

    def test_outputs_never_replace_existing_files_or_pdf(self):
        path = self.pdf()
        original_pdf = path.read_bytes()
        result = build_extractor().run(path)
        output = self.root / 'existing.json'
        output.write_text('existing data', encoding='utf-8')
        with self.assertRaises(FileExistsError):
            export_json(result, output)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(path), '--output', str(path)]), 1)
            self.assertEqual(main([str(path), '--output', str(output)]), 1)
        self.assertEqual(path.read_bytes(), original_pdf)
        self.assertEqual(output.read_text(encoding='utf-8'), 'existing data')

    def test_invalid_input_has_nonzero_exit_and_no_output(self):
        output = self.root / 'no-result.json'
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(self.root / 'missing.pdf'), '--output', str(output)]), 1)
            invalid = self.root / 'invalid.pdf'
            invalid.write_text('This is not a PDF', encoding='utf-8')
            self.assertEqual(main([str(invalid), '--output', str(output)]), 1)
        self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
