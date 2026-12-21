"""Read-only archive index and local exports. No portal or transmission commands."""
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
        return self.states == ('Localizado', 'Localizada')

    @property
    def date(self):
        return datetime.fromtimestamp(self.stamp).strftime('%d/%m/%Y %H:%M')

    @property
    def cells(self):
        return (self.company, self.cnpj, self.period, money(self.das), *self.states,
                self.date, 'Anterior' if self.previous else 'Atual')


HEADERS = ('Empresa', 'CNPJ', 'Competência', 'DAS registrado', 'Recibo PGDAS-D', 'Guia DAS', 'Registro', 'Versão')
LIMIT = 30 * 1024 * 1024


def money(n):
    return '—' if n is None else format(n, ',.2f').translate(str.maketrans(',.', '.,'))


def accessible(path):
    try:
        return (path is not None and path.is_absolute() and path.suffix.lower() == '.pdf'
                and not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= LIMIT)
    except (OSError, ValueError):
        return False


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
        states = tuple(ok if accessible(p) else 'Indisponível' if p else 'Sem registro'
                       for p, ok in zip(paths, ('Localizado', 'Localizada')))
        if paths[0] and paths[0] == paths[1]:
            states = ('Conferir', 'Conferir')
        key = cnpj, period
        result.append(Package(job, company or '—', cnpj, period, das, stamp, paths, states, key in seen))
        seen.add(key)
    return result


def filtered(rows, query='', period='', status='', history=False):
    term = normalized(query.strip())
    digits = re.sub(r'[./\s-]', '', term)
    return [r for r in rows if (history or not r.previous) and (not period or r.period == period)
            and (term in normalized(r.company+' '+r.period+' '+r.job)
                 or (digits.isdigit() and digits in r.cnpj))
            and (not status or (status == 'ok' and r.complete)
                 or (status == 'missing' and not r.complete)
                 or (status == 'receipt' and r.states[0] != 'Localizado')
                 or (status == 'guide' and r.states[1] != 'Localizada'))]


def summary(rows):
    current = [r for r in rows if not r.previous]
    total = sum((r.das for r in current if r.das is not None), Decimal(0))
    unknown = sum(r.das is None for r in current)
    complete = sum(r.complete for r in current)
    return (f'{len(current)} atuais  •  {complete} com ambos os PDFs  •  {len(current)-complete} incompletos'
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
        principal = reader.receipt(text, context)['debt']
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
        raise ValueError('Selecione apenas pacotes atuais com ambos os PDFs e valor registrado.')
    if len({(r.cnpj, r.period) for r in rows}) != len(rows):
        raise ValueError('Competência duplicada para a mesma empresa.')
    with new_file(target) as temp, zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for row in rows:
            month, year = row.period.split('/')
            for index, title in enumerate(('RECIBO PGDAS', 'GUIA DAS')):
                try:
                    data = checked_pdf(row, index)
                except Exception as exc:
                    raise ValueError(f'Confira {title} • {row.cnpj} • {row.period}. '
                                     'Arquivo indisponível, incompatível ou divergente.') from exc
                archive.writestr(f'{row.cnpj}/{year}/{month}-{year}/{title} {row.cnpj} {month}-{year}.pdf', data)
        archive.writestr('Documentos.csv',spreadsheet(rows).encode('utf-8-sig'))
