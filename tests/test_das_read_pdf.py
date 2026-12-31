"""DAS PDF reading through the pypdf fallback. Uses repository fixtures when present."""
import unittest
from pathlib import Path
from unittest.mock import patch

import das_report

FIXTURES = Path(__file__).resolve().parent / 'fixtures'
PDFS = sorted(FIXTURES.glob('*.pdf')) if FIXTURES.is_dir() else []


def pypdf_fields(path):
    from pypdf import PdfReader
    reader = PdfReader(path)
    text = das_report.main_report_pages(
        [page.extract_text(extraction_mode='layout') or '' for page in reader.pages]
    )
    return das_report.parse(text, preview=True), text


class DasReadPdfTests(unittest.TestCase):
    def test_pypdf_layout_api_still_extracts_text(self):
        from pypdf import PdfReader
        from reportlab.pdfgen.canvas import Canvas
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'layout.pdf'
            canvas = Canvas(str(path))
            canvas.drawString(72, 720, 'Periodo competencia 11/2026')
            canvas.drawString(72, 700, 'CNPJ: 00.000.000/0000-21')
            canvas.save()
            reader = PdfReader(path)
            text = reader.pages[0].extract_text(extraction_mode='layout') or ''
            self.assertIn('11/2026', text)
            self.assertIn('00.000.000/0000-21', text)

    @unittest.skipUnless(PDFS, 'Nenhum PDF real de DAS em tests/fixtures')
    def test_real_das_pdfs_pypdf_fallback_matches_fields(self):
        for path in PDFS:
            with self.subTest(pdf=path.name):
                expected, text = pypdf_fields(path)
                with patch('pdfplumber.open', side_effect=RuntimeError('forcar fallback pypdf')):
                    got = das_report.read_pdf(path, preview=True)
                for key in ('cnpj', 'month', 'year', 'revenue', 'rbt12', 'due'):
                    self.assertEqual(got[key], expected[key], key)
                self.assertIn('Período:', text)
                self.assertRegex(text, r'CNPJ:\s*[\d./-]+')
