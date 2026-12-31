"""Leitura de PDF DAS/SN pelo fallback pypdf.

Comparação local pypdf 6.21.4 × 7.4.2, fora do repositório, com PDFs reais
apontados por CCP_DAS_FIXTURES_DIR (não commitar esses arquivos):

  pip install 'pypdf==6.21.4'
  CCP_DAS_FIXTURES_DIR=/caminho/das-reais python3 -m pytest tests/test_das_read_pdf.py -k real_das -v
  pip install 'pypdf==7.4.2'
  CCP_DAS_FIXTURES_DIR=/caminho/das-reais python3 -m pytest tests/test_das_read_pdf.py -k real_das -v

Windows (PowerShell):

  pip install 'pypdf==6.21.4'
  $env:CCP_DAS_FIXTURES_DIR='C:\\das-reais'; python -m pytest tests/test_das_read_pdf.py -k real_das -v
  pip install 'pypdf==7.4.2'
  $env:CCP_DAS_FIXTURES_DIR='C:\\das-reais'; python -m pytest tests/test_das_read_pdf.py -k real_das -v

Sem CCP_DAS_FIXTURES_DIR, ou com pasta vazia/inexistente, o teste real_das
é ignorado. Os valores esperados dos PDFs reais vêm da comparação entre o
caminho principal (pdfplumber) e o fallback pypdf. Um JSON lateral opcional
`<arquivo>.pdf.json` pode fixar month, year, revenue, rbt12 e due; CNPJ,
nomes e o texto do PDF não entram nas mensagens de falha.
"""
import json
import os
import re
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import das_report
try:
    from tests.generate_synthetic_das import (
        CNPJ, DUE, JUROS, LINHA, MONTH, MULTA, PERIOD, PRINCIPAL, RBT12,
        REVENUE, TOTAL, VENCIMENTO, YEAR, write_synthetic_das_pdf,
    )
except ImportError:
    from generate_synthetic_das import (
        CNPJ, DUE, JUROS, LINHA, MONTH, MULTA, PERIOD, PRINCIPAL, RBT12,
        REVENUE, TOTAL, VENCIMENTO, YEAR, write_synthetic_das_pdf,
    )

NUM = r'\d[\d.]*,\d+'
SAFE_FIELDS = ('month', 'year', 'revenue', 'rbt12', 'due', 'principal', 'multa', 'juros', 'total', 'vencimento', 'periodo')


def real_das_dir():
    raw = (os.environ.get('CCP_DAS_FIXTURES_DIR') or '').strip()
    if not raw:
        return None, 'CCP_DAS_FIXTURES_DIR não definida; PDFs reais ficam fora do repositório'
    folder = Path(raw)
    if not folder.is_dir():
        return None, 'CCP_DAS_FIXTURES_DIR inexistente ou não é uma pasta'
    pdfs = sorted(p for p in folder.glob('*.pdf') if p.is_file())
    if not pdfs:
        return None, 'CCP_DAS_FIXTURES_DIR sem arquivos PDF'
    return pdfs, None


def money(text):
    return Decimal(text.replace('.', '').replace(',', '.'))


def extract_public_fields(text):
    def one(pattern):
        match = re.search(pattern, text, re.I)
        return match.group(1).strip() if match else None

    period = one(r'Período:\s*(\d{2}/\d{4})') or one(r'Competência:\s*(\d{2}/\d{4})')
    month = year = None
    if period:
        month, year = period.split('/')
        month, year = int(month), int(year)
    fields = {
        'periodo': period,
        'month': month,
        'year': year,
        'revenue': one(r'Regime de Competência\s+(' + NUM + r')'),
        'rbt12': one(r'ao período de apuração \(RBT12\)\s+(' + NUM + r')'),
        'due': one(r'Simples Nacional a recolher:\s*(' + NUM + r')'),
        'principal': one(r'Principal:\s*(' + NUM + r')'),
        'multa': one(r'Multa:\s*(' + NUM + r')'),
        'juros': one(r'Juros:\s*(' + NUM + r')'),
        'total': one(r'(?m)^Total:\s*(' + NUM + r')'),
        'vencimento': one(r'Vencimento:\s*(\d{2}/\d{2}/\d{4})'),
    }
    return fields


def plumber_text(path):
    import pdfplumber
    with pdfplumber.open(path) as reader:
        return das_report.main_report_pages([page.extract_text() or '' for page in reader.pages])


def pypdf_text(path):
    from pypdf import PdfReader
    reader = PdfReader(path)
    return das_report.main_report_pages(
        [page.extract_text(extraction_mode='layout') or '' for page in reader.pages]
    )


def parsed_or_none(text):
    try:
        return das_report.parse(text, preview=True), None
    except Exception as exc:
        return None, type(exc).__name__


def sidecar_expected(path):
    side = Path(str(path) + '.json')
    if not side.is_file():
        return None
    data = json.loads(side.read_text(encoding='utf-8'))
    return {key: data[key] for key in ('month', 'year', 'revenue', 'rbt12', 'due') if key in data}


class DasReadPdfTests(unittest.TestCase):
    def assert_field(self, filename, field, got, expected):
        if got != expected:
            self.fail(f'{filename}: campo divergente: {field}')

    def test_pypdf_layout_api_still_extracts_text(self):
        from pypdf import PdfReader
        from reportlab.pdfgen.canvas import Canvas
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'layout.pdf'
            canvas = Canvas(str(path))
            canvas.drawString(72, 720, 'Periodo competencia 11/2026')
            canvas.save()
            text = PdfReader(path).pages[0].extract_text(extraction_mode='layout') or ''
            self.assertIn('11/2026', text)

    def test_synthetic_das_pypdf_fallback_extracts_exact_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_synthetic_das_pdf(Path(tmp) / 'sintetico-das.pdf')
            with patch('pdfplumber.open', side_effect=RuntimeError('forcar fallback pypdf')):
                data = das_report.read_pdf(path, preview=True)
            self.assertEqual(data['cnpj'], CNPJ)
            self.assertEqual(data['month'], MONTH)
            self.assertEqual(data['year'], YEAR)
            self.assertEqual(data['revenue'], money(REVENUE))
            self.assertEqual(data['rbt12'], money(RBT12))
            self.assertEqual(data['due'], money(DUE))
            competencia = '%02d/%d' % (data['month'], data['year'])
            self.assertEqual(competencia, PERIOD)
            text = pypdf_text(path)
            fields = extract_public_fields(text)
            self.assertEqual(fields['periodo'], PERIOD)
            self.assertEqual(fields['principal'], PRINCIPAL)
            self.assertEqual(fields['multa'], MULTA)
            self.assertEqual(fields['juros'], JUROS)
            self.assertEqual(fields['total'], TOTAL)
            self.assertEqual(fields['vencimento'], VENCIMENTO)
            self.assertIn(LINHA, text)
            self.assertEqual(money(fields['principal']) + money(fields['multa']) + money(fields['juros']), money(fields['total']))

    def test_real_das_from_env_pypdf_fallback_matches_primary(self):
        pdfs, reason = real_das_dir()
        if not pdfs:
            self.skipTest(reason)
        for path in pdfs:
            with self.subTest(pdf=path.name):
                primary = extract_public_fields(plumber_text(path))
                fallback_text = pypdf_text(path)
                fallback = extract_public_fields(fallback_text)
                expected = sidecar_expected(path) or primary
                with patch('pdfplumber.open', side_effect=RuntimeError('forcar fallback pypdf')):
                    try:
                        got = das_report.read_pdf(path, preview=True)
                    except Exception:
                        got = None
                parsed_primary, primary_err = parsed_or_none(plumber_text(path))
                parsed_fallback, fallback_err = parsed_or_none(fallback_text)
                for field in SAFE_FIELDS:
                    if field in ('principal', 'multa', 'juros', 'total', 'vencimento') and primary.get(field) is None and fallback.get(field) is None:
                        continue
                    want = expected[field] if field in expected else primary.get(field)
                    self.assert_field(path.name, field, fallback.get(field), want)
                if parsed_primary is not None and parsed_fallback is not None:
                    for field in ('month', 'year', 'revenue', 'rbt12', 'due'):
                        self.assert_field(path.name, field, parsed_fallback[field], parsed_primary[field])
                    if got is None:
                        self.fail(f'{path.name}: campo divergente: parse')
                    for field in ('month', 'year', 'revenue', 'rbt12', 'due'):
                        self.assert_field(path.name, field, got[field], parsed_primary[field])
                elif parsed_primary is None and parsed_fallback is None:
                    self.assert_field(path.name, 'parse', fallback_err, primary_err)
                else:
                    self.fail(f'{path.name}: campo divergente: parse')
