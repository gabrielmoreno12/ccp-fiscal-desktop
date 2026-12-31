"""Read-only archive index and local exports. No portal or transmission commands."""
from functools import cached_property
from archive_checks import accessible, inspect_pair, LIMIT
import csv
import io
import os
import re
import tempfile
import zipfile
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import bridge_monitor as journal
from fiscal_stats import amount, PERIOD, normalized
import pgdas_documents as reader


@dataclass(frozen=True)
class Package:
    job: str
    company: str
    cnpj: str
    period: str
    das: Decimal | None
    stamp: float
    paths: tuple
    states: tuple
    previous: bool = False

    @property
    def complete(self):
        return self.states == ('Localizado', 'Localizada') or (self.das == 0 and self.states == ('Localizado','Não se aplica'))

    @property
    def date(self):
        return datetime.fromtimestamp(self.stamp).strftime('%d/%m/%Y %H:%M')

    @cached_property
    def search_text(self):
        return normalized(self.company+' '+self.period+' '+self.job)

    @cached_property
    def cells(self):
        return (self.company, self.cnpj, self.period, money(self.das), *self.states,
                self.date, 'Anterior' if self.previous else 'Atual')


HEADERS = ('Empresa', 'CNPJ', 'Competência', 'DAS registrado', 'Recibo PGDAS-D', 'Guia DAS', 'Registro', 'Versão')


def money(n):
    return '—' if n is None else format(n, ',.2f').translate(str.maketrans(',.', '.,'))


def load():
    with closing(journal.connect()) as db:
        records = db.execute("""SELECT job,cnpj,period,das,company,stamp,kind,path
            FROM documents ORDER BY stamp DESC,job,kind""").fetchall()
    groups = {}
    for job, cnpj, period, das, company, stamp, kind, path in records:
        key = (cnpj, period, amount(das))
        group = groups.setdefault(job, (key, company, stamp, {}))
        if key != group[0] or kind not in ('receipt', 'guide'):
            raise ValueError('Metadados incompatíveis no pacote')
        if path:
            group[3][kind] = Path(path)
    seen = set()
    result = []
    for job, ((cnpj, period, das), company, stamp, files) in groups.items():
        paths = files.get('receipt'), files.get('guide')
        valid, duplicate = inspect_pair(files)
        states = tuple(ok if kind in valid else 'Indisponível' if kind in files else 'Sem registro'
                       for kind, ok in [('receipt','Localizado'), ('guide','Localizada')])
        if das == 0 and 'guide' not in files:
            states = (states[0], 'Não se aplica')
        if duplicate:
            states = ('Conferir', 'Conferir')
        key = cnpj, period
        result.append(Package(job, company or '—', cnpj, period, das, stamp, paths, states, key in seen))
        seen.add(key)
    return result


def filtered(rows, query='', period='', status='', history=False):
    term = normalized(query.strip())
    digits = re.sub(r'[./\s-]', '', term)
    return [r for r in rows if (history or not r.previous) and (not period or r.period == period)
            and (not term or term in r.search_text
                 or (digits.isdigit() and digits in r.cnpj))
            and (not status or (status == 'ok' and r.complete)
                 or (status == 'missing' and not r.complete)
                 or (status == 'receipt' and r.states[0] != 'Localizado')
                 or (status == 'guide' and r.states[1] not in ('Localizada','Não se aplica')))]


def summary(rows):
    current = [r for r in rows if not r.previous]
    total = sum((r.das for r in current if r.das is not None), Decimal(0))
    unknown = sum(r.das is None for r in current)
    complete = sum(r.complete for r in current)
    return (f'{len(current)} atuais  •  {complete} com a documentação completa  •  {len(current)-complete} incompletos'
            f'  •  DAS registrado: {money(total)}' + (f' ({unknown} sem valor)' if unknown else '')
            + (f'  •  {len(rows)-len(current)} anteriores fora dos totais' if len(rows)>len(current) else ''))


def spreadsheet(rows, delimiter=';'):
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, delimiter=delimiter)
    writer.writerow((*HEADERS, 'Pacote'))
    for row in rows:
        writer.writerow(["'"+v if v.lstrip().startswith(('=', '+', '-', '@')) else v
                         for v in (*row.cells, row.job)])
    return stream.getvalue()


@contextmanager
def new_file(target):
    target = Path(target)
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    fd, name = tempfile.mkstemp(prefix='.ccp-', suffix='.tmp', dir=target.parent)
    os.close(fd)
    temp = Path(name)
    try:
        yield temp
        if not temp.stat().st_size:
            raise OSError('Arquivo vazio')
        if os.name == 'nt':
            temp.rename(target)  # Windows refuses to replace an existing file.
        else:
            os.link(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def checked_pdf(row, index):
    path = row.paths[index]
    if not accessible(path):
        raise ValueError('Arquivo indisponível')
    with path.open('rb') as stream:
        data = stream.read(LIMIT+1)
    if len(data) > LIMIT or not data.startswith(b'%PDF-'):
        raise ValueError('PDF inválido')
    # Parse the exact bytes that will be included, even on a synchronized drive.
    text = reader.read_text(io.BytesIO(data))
    context = dict(cnpj=row.cnpj, period=row.period)
    if index == 0:
        receipt = reader.receipt(text, context)
        if row.das == 0 and receipt['revenue'] != 0:raise ValueError('Receita divergente')
        principal = receipt['debt']
    else:
        reader.identity(text, context)
        months = re.findall(r'\b('+'|'.join(reader.MONTHS)+r')/(\d{4})\b',text,re.I)
        periods = {f'{reader.MONTHS.index(m.lower())+1:02d}/{y}' for m,y in months}
        totals = re.findall(r'^\s*Totais\s+(.+)$', text, re.M)
        amounts = re.findall(reader.M, totals[0]) if len(totals)==1 else []
        if (periods != {row.period} or 'Composição do Documento de Arrecadação' not in text
                or 'Simples Nacional' not in text or len(amounts)<2):
            raise ValueError('Guia ou competência não reconhecida')
        principal = reader.parse_money(amounts[0])
    if principal != row.das:
        raise ValueError('DAS divergente')
    return data


def bundle(target, rows):
    if not rows or any(r.previous or not r.complete or r.das is None
                       or not re.fullmatch('[0-9]{14}', r.cnpj) or not PERIOD.fullmatch(r.period)
                       for r in rows):
        raise ValueError('Selecione apenas pacotes atuais com a documentação completa e valor registrado.')
    if len({(r.cnpj, r.period) for r in rows}) != len(rows):
        raise ValueError('Competência duplicada para a mesma empresa.')
    with new_file(target) as temp, zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for row in rows:
            month, year = row.period.split('/')
            for index, title in enumerate(('RECIBO PGDAS', 'GUIA DAS')):
                if index == 1 and row.states[1] == 'Não se aplica':continue
                try:
                    data = checked_pdf(row, index)
                except Exception as exc:
                    raise ValueError(f'Confira {title} • {row.cnpj} • {row.period}. '
                                     'Arquivo indisponível, incompatível ou divergente.') from exc
                archive.writestr(f'{row.cnpj}/{year}/{month}-{year}/{title} {row.cnpj} {month}-{year}.pdf', data)
        archive.writestr('Documentos.csv',spreadsheet(rows).encode('utf-8-sig'))


def report_pdf(path, rows):
    """A4 landscape. Use PDF core fonts so headless exports remain searchable."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen.canvas import Canvas
    width, height = landscape(A4)
    pdf = Canvas(str(path),pagesize=(width,height),pageCompression=1)
    pdf.setTitle('CCP Fiscal | Documentos por competência')
    pdf.setAuthor('CCP Fiscal')
    per_page = 21
    pages = (len(rows)+per_page-1)//per_page
    created = datetime.now().strftime('%d/%m/%Y %H:%M')
    total = summary(rows)
    navy = '#193854'

    def line(top, cells, heading=False):
        x = 24
        for i,(fraction, value) in enumerate(zip((24,13,10,13,10,10,13,7),cells)):
            span = (width-48)*fraction/100
            font = 'Helvetica-Bold' if heading else 'Helvetica'
            size = 8 if heading or i==6 else 9
            value = ' '.join(value.split())
            if pdf.stringWidth(value,font,size)>span-9:
                if i==0:
                    value = value[:60]
                    while value and pdf.stringWidth(value+'...',font,size)>span-9:
                        value = value[:-1]
                    value += '...'
                else:
                    size *= (span-9)/pdf.stringWidth(value,font,size)
            pdf.setFont(font,size)
            if i==3:
                pdf.drawRightString(x+span-5,height-top-13,value)
            else:
                pdf.drawString(x+4,height-top-13,value)
            x += span

    for page in range(pages):
        pdf.setFillColor(navy)
        pdf.setFont('Helvetica-Bold',15)
        pdf.drawString(28,height-36,'CCP Fiscal   /   Documentos por competência')
        pdf.setFont('Helvetica',10)
        pdf.drawString(28,height-56,total)
        pdf.setFillColor('#e6edf5')
        pdf.rect(24,height-92,width-48,20,fill=1,stroke=0)
        pdf.setFillColor(navy)
        line(72,HEADERS,True)
        for i, row in enumerate(rows[page*per_page:(page+1)*per_page]):
            top = 92+i*21
            if i%2:
                pdf.setFillColor('#f3f6f9')
                pdf.rect(24,height-top-21,width-48,21,fill=1,stroke=0)
                pdf.setFillColor(navy)
            line(top,row.cells)
        pdf.setFillColor('#475569')
        pdf.setFont('Helvetica',9)
        pdf.drawString(28,27,'Relatório gerencial em reais. A presença dos arquivos não comprova pagamento.')
        pdf.drawRightString(width-28,27,f'{created}    •    {page+1}/{pages}')
        pdf.showPage()
    pdf.save()
