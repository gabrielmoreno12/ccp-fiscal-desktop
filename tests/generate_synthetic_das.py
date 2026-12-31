"""Gera um PDF sintético de relatório SN + campos de DAS. Sem dados de clientes."""
from pathlib import Path

CNPJ_FORMATTED = '00.000.000/0001-91'
CNPJ = '00000000000191'
PERIOD = '11/2026'
MONTH = 11
YEAR = 2026
REVENUE = '1.000,00'
RBT12 = '100.000,00'
DUE = '60,00'
PRINCIPAL = '60,00'
MULTA = '1,20'
JUROS = '0,80'
TOTAL = '62,00'
VENCIMENTO = '20/12/2026'
LINHA = '85800000000-6 20000000000-1 00000000000-0 00000000000-0'
START = '01/01/2020'

LINES = [
    'RELATORIO SN SINTETICO',
    'Empresa: EMPRESA FICTICIA CCP',
    f'CNPJ: {CNPJ_FORMATTED}',
    f'Periodo: {PERIOD}',
    f'Período: {PERIOD}',
    f'Início das atividades: {START}',
    'SIMPLES NACIONAL',
    f'Regime de Competência {REVENUE} 0,00 {REVENUE}',
    f'ao período de apuração (RBT12) {RBT12} 0,00 {RBT12}',
    'Anexo: Anexo III - Serviços',
    'Tabela: Tabela 2 - Não sujeitos ao fator "r" - Sem retenção ou substituição tributária, com ISS devido ao próprio Município',
    f'Receita Tributada Total: {REVENUE}',
    'Valor: 2,40 2,10 7,69 1,67 26,04 20,10',
    'Outros Acréscimos: 0,00',
    'Outras Deduções: 0,00',
    'Valor Diferido: 0,00',
    'Valor Fixo ICMS: 0,00',
    'Valor Fixo ISS: 0,00',
    f'Simples Nacional a recolher: {DUE}',
    'DOCUMENTO DE ARRECADAÇÃO DO SIMPLES NACIONAL',
    f'Competência: {PERIOD}',
    f'Vencimento: {VENCIMENTO}',
    f'Principal: {PRINCIPAL}',
    f'Multa: {MULTA}',
    f'Juros: {JUROS}',
    f'Total: {TOTAL}',
    f'Linha digitável: {LINHA}',
    f'Código de barras: {LINHA.replace("-", "").replace(" ", "")}',
]


def write_synthetic_das_pdf(path):
    from reportlab.pdfgen.canvas import Canvas
    path = Path(path)
    canvas = Canvas(str(path))
    canvas.setFont('Helvetica', 9)
    y = 800
    for line in LINES:
        canvas.drawString(36, y, line)
        y -= 14
    canvas.save()
    return path
