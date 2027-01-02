"""Monthly comparison of locally imported tax evidence, with integer cents."""
import calendar
from contextlib import closing
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
import uuid

from bridge_control import root

MONEY = r'(?<![\d.,])-?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}(?![\d.,])'
PERIOD = r'(?:0[1-9]|1[0-2])/\d{4}'


def normal(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text) if not unicodedata.combining(c))


def cents(value):
    return int(Decimal(value.replace('.', '').replace(',', '.')) * 100)


def money(value, signed=False):
    if value is None:
        return '—'
    prefix = '+' if signed and value > 0 else ''
    return prefix + format(Decimal(value) / 100, ',.2f').translate(str.maketrans(',.', '.,'))


def unique(matches, label, required=True):
    values = set(matches)
    if len(values) != 1:
        if not values and not required:
            return None
        raise ValueError(label + ' ausente ou conflitante')
    return values.pop()


def triple(line):
    values = re.findall(MONEY, line)
    if len(values) != 3:
        raise ValueError('Esperadas três colunas monetárias (interno, externo e total)')
    a, b, total = map(cents, values)
    if min(a, b, total) < 0 or a + b != total:
        raise ValueError('Total monetário inconsistente')
    return total


def metric(text, code, required=False):
    labels = {
        'RBA': r'(?:Receita bruta acumulada no ano[- ]calendario\s+)?corrente\s*\(RBA\)',
        'RBAA': r'(?:Receita bruta acumulada no ano[- ]calendario\s+)?anterior\s*\(RBAA?\)',
        'RBT12': r'(?:ao periodo de apuracao\s*)?\(RBT12\)',
    }
    # A wrapped heading may end on the following line, followed by three amounts.
    pattern = labels[code] + r'[^\d\n]*(?:\n[ \t]*)?(' + MONEY + r'[ \t]+' + MONEY + r'[ \t]+' + MONEY + ')'
    return unique([triple(m) for m in re.findall(pattern, text, re.I)], code, required)


def parse(text, source):
    if source not in ('dominio', 'pgdas'):
        raise ValueError('Fonte inválida')
    text = re.sub(r'[ \t]+', ' ', normal(text))
    # PGDAS-D centers money between the two lines of a wrapped heading.
    text = re.sub(r'(?im)(corrente|anterior|doze meses anteriores) *\n *([0-9., -]+)\n *((?:ao PA )?\(RBAA?\)|ao PA \(RBT12\))',
                  r'\1 \3 \2', text)
    id_label = r'CNPJ\s*(?:da\s+)?Matriz' if source == 'pgdas' else r'CNPJ'
    cnpj = unique([re.sub(r'\D', '', x) for x in re.findall(
        r'(?im)^\s*' + id_label + r'\s*:\s*([\d./-]+)', text)], 'CNPJ da matriz')
    if not re.fullmatch(r'\d{14}', cnpj):
        raise ValueError('Identificação incompatível do CNPJ')
    if source == 'dominio':
        period = unique(re.findall(r'(?im)^\s*Periodo:\s*(' + PERIOD + ')', text), 'Competência')
    else:
        ranges = re.findall(r'(?i)Periodo de Apuracao:\s*(\d{2}/\d{2}/\d{4})\s+a\s+(\d{2}/\d{2}/\d{4})', text)
        periods = []
        for start, end in ranges:
            a, b = datetime.strptime(start, '%d/%m/%Y'), datetime.strptime(end, '%d/%m/%Y')
            if a.day != 1 or a.year != b.year or a.month != b.month or b.day != calendar.monthrange(b.year, b.month)[1]:
                raise ValueError('Competência incompatível')
            periods.append(a.strftime('%m/%Y'))
        period = unique(periods, 'Competência')
    result = dict(cnpj=cnpj, period=period, source=source, name=cnpj, number=None, transmission=None)
    try:
        if source == 'pgdas' and (re.search(r'(?i)recibo de (?:entrega|transmissao)', text)
                                  or not re.search(r'(?i)declaracao', text)):
            raise ValueError('Importe a declaração transmitida, com RBA')
        names = re.findall(r'(?im)^\s*(?:Empresa|Nome Empresarial|Razao Social)\s*:\s*(.+)', text)
        result['name'] = re.split(r'(?i) Pagina:', names[0])[0].strip() if names else cnpj
        numbers = re.findall(r'(?i)(?:Numero (?:da )?Declaracao|N[ºo°.]\s*(?:da )?Declaracao)\s*:?\s*(\d{17})', text)
        result['number'] = unique(numbers, 'Número da declaração', False)
        dates = re.findall(r'(?i)(?:Data e horario da transmissao da Declaracao|Data(?:/hora)? (?:da |de )?Transmissao|Transmitida em|Declaracao transmitida em)\s*:?\s*(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2})', text)
        date = unique(dates, 'Data de transmissão', False)
        result['transmission'] = datetime.strptime(date, '%d/%m/%Y %H:%M:%S').isoformat() if date else None
        if source == 'pgdas' and re.search(r'(?i)rascunho|nao transmitida|previa da declaracao', text):
            raise ValueError('Declaração não transmitida')
        if source == 'pgdas' and result['number']:
            expected = cnpj[:8] + period[3:] + period[:2]
            if not result['number'].startswith(expected):
                raise ValueError('Número da declaração incompatível com CNPJ/competência')
        result.update({code: metric(text, code, code == 'RBA') for code in ('RBA', 'RBAA', 'RBT12')})
        months = {}
        # The prior-revenue table has multiple adjacent month/value pairs,
        # repeated separately for domestic and foreign receipts.
        sections = re.split(r'(?i)Receitas Brutas Anteriores', text, maxsplit=1)
        for month, line in re.findall(r'(?m)^ *(' + PERIOD + r') +([^\n]+)', sections[0]):
            amounts = re.findall(MONEY, line)
            if len(amounts) not in (1, 3):
                continue
            value = triple(line) if len(amounts) == 3 else cents(amounts[0])
            if month in months and months[month] != value:
                raise ValueError('Receitas mensais conflitantes')
            months[month] = value
        if source == 'dominio':
            lines = re.findall(r'(?im)^\s*Regime de Competencia\s+([^\n]+)', text)
            if lines:
                months[period] = unique([triple(x) for x in lines], 'Receita do mês')
        else:
            current = re.findall(r'(?im)^ *Receita Bruta do PA \(RPA\) - Competencia +([^\n]+)', text)
            if current:
                months[period] = unique([triple(x) for x in current], 'Receita do mes')
            if len(sections) == 2:
                markets = re.findall(r'(?im)^ *\d+\.\d+\.\d+\) Mercado (Interno|Externo) *\n((?: *\d{2}/\d{4}[^\n]*\n?)+)', sections[1])
                values = {}
                for market, lines in markets:
                    for key, amount in re.findall('(' + PERIOD + r') *([\d.]+,\d{2})', lines):
                        if values.setdefault(key, {}).setdefault(market.lower(), cents(amount)) != cents(amount):
                            raise ValueError('Receitas mensais conflitantes')
                for key, parts in values.items():
                    if len(parts) == 2 and (key[3:], key[:2]) < (period[3:], period[:2]):
                        months[key] = sum(parts.values())
        from rba_audit import factor_fields
        try:
            result['factor_data'] = factor_fields(text)
        except (ValueError, ArithmeticError):
            result['factor_data'] = {'conflict': True}
        result['months'] = months
    except (ValueError, OverflowError) as exc:
        result['error'] = str(exc)
    return result


def import_pdf(path, source):
    from pgdas_documents import read_text
    path = Path(path)
    evidence = dict(path=str(path.resolve()), source=source)
    try:
        data = path.read_bytes()
        if len(data) > 30 * 1024 * 1024 or not data.startswith(b'%PDF-'):
            raise ValueError('PDF inválido ou muito grande')
        evidence['sha256'] = hashlib.sha256(data).hexdigest()
        raw = read_text(path)
        evidence.update(parse(raw, source))
        if source == 'dominio' and not evidence.get('error'):
            from das_report import read_pdf as read_tax_pdf
            try:
                report = read_tax_pdf(path, preview=True, simulation=True)
                if (report['cnpj'], f"{report['month']:02}/{report['year']}") != (evidence['cnpj'], evidence['period']):
                    raise ValueError('Identificação divergente na segregação')
                calc = report.get('calculation')
                if not calc:
                    raise ValueError(report.get('block_reason') or 'Exercício sem tabela validada')
                evidence['tax_profile'] = dict(annex=calc.get('annex'), segments=calc.get('segments', []),
                                               due=int(report['due'] * 100))
            except Exception as exc:
                evidence['tax_reason'] = str(exc)
    except Exception as exc:
        evidence['error'] = 'PDF ilegível ou identificação incompatível · ' + str(exc)
    return evidence


def choose(records, source):
    if not records:
        return None, 'PDF ausente · ' + source
    if any(r.get('error') for r in records):
        return None, '; '.join(sorted({r['error'] for r in records if r.get('error')}))
    if source == 'pgdas' and len(records) > 1:
        if any(not r.get('number') for r in records) and all(r.get('transmission') for r in records):
            latest = max(r['transmission'] for r in records)
            records = [r for r in records if r['transmission'] == latest]
        numbers = {r.get('number') for r in records}
        if len(numbers) > 1:
            if None in numbers:
                return None, 'Duplicatas conflitantes · ordem de transmissão não confirmada'
            # The official 17-digit number embeds issuer root, year, month and revision.
            newest = max(numbers)
            if all(r.get('transmission') for r in records):
                latest_date = max(r['transmission'] for r in records)
                if any(r['number'] != newest and r['transmission'] == latest_date for r in records):
                    return None, 'Duplicatas conflitantes · número e data de transmissão'
            records = [r for r in records if r['number'] == newest]
        elif None in numbers and len({r.get('sha256') for r in records}) > 1:
            return None, 'Duplicatas conflitantes · número da declaração ausente'
    signature = lambda r: (r.get('RBA'), r.get('RBAA'), r.get('RBT12'), r.get('transmission'), json.dumps([r.get('months', {}), r.get('factor_data', {}), r.get('tax_profile'), r.get('tax_reason')], sort_keys=True))
    if len({signature(r) for r in records}) > 1:
        return None, 'Duplicatas conflitantes · ' + source
    return records[0], ''


def compare(period, evidence, companies=(), previous=()):
    if not re.fullmatch(PERIOD, period):
        raise ValueError('Competência inválida')
    aliases = {r['cnpj']: r['alias'] for r in companies if r.get('cnpj')}
    groups, rejected = {}, []
    for r in evidence:
        if not r.get('cnpj') or r.get('period') != period:
            rejected.append(dict(cnpj=r.get('cnpj', ''), name=Path(r['path']).name, status='Pendente',
                                 reason=r.get('error') or 'Identificação incompatível com a competência',
                                 sources=[r], diff=None))
            continue
        groups.setdefault(r['cnpj'], []).append(r)
    old = {r['cnpj']: r for r in previous if r.get('cnpj') and 'dominio' in r}
    rows = []
    for cnpj in sorted(set(groups) | set(aliases)):
        records = groups.get(cnpj, [])
        dom, reason_d = choose([r for r in records if r['source'] == 'dominio'], 'dominio')
        official = [r for r in records if r['source'] == 'pgdas']
        indexes = [r for r in records if r['source'] == 'portal-index']
        if indexes:
            expected = max(indexes, key=lambda r: r.get('number') or '')
            if expected.get('missing'):
                pgdas, reason_p = None, 'Portal sem declaração transmitida para esta competência'
            elif expected.get('number') and not any((r.get('number') or '') >= expected['number'] for r in official):
                pgdas, reason_p = None, 'PDF ausente da última declaração transmitida · ' + expected['number']
            elif any(r.get('number') == expected.get('number') and r.get('transmission')
                     and expected.get('transmission') and r['transmission'] != expected['transmission']
                     for r in official):
                pgdas, reason_p = None, 'Identificação incompatível · transmissão do portal e do PDF'
            else:
                for r in official:
                    if r.get('number') == expected.get('number') and not r.get('transmission'):
                        r['transmission'] = expected.get('transmission')
                pgdas, reason_p = choose(official, 'pgdas')
        else:
            pgdas, reason_p = choose(official, 'pgdas')
        row = dict(cnpj=cnpj, name=aliases.get(cnpj) or (dom or pgdas or {}).get('name', cnpj),
                   reason=' · '.join(x for x in (reason_d, reason_p) if x),
                   dominio=dom, pgdas=pgdas, sources=records)
        prior = old.get(cnpj)
        if prior and prior.get('manual') and prior['manual'].get('period') == period:
            # A new source supersedes a local correction, even at the same amount.
            if can_edit(row) and source_key(row) == source_key(prior):
                row['manual'] = prior['manual']
        classify(row, prior)
        rows.append(row)
    return rows + rejected


def can_edit(row):
    return ('dominio' in row and bool(re.fullmatch(r'\d{14}', row.get('cnpj', '')))
            and (bool(row['dominio']) or not any(s['source'] == 'dominio' for s in row['sources'])))


def source_key(row):
    doc = row.get('dominio') or {}
    return doc.get('sha256'), doc.get('RBA')


def effective(row):
    return row['manual']['value'] if row.get('manual') else (row.get('dominio') or {}).get('RBA')


def classify(row, prior):
    value, pgdas = effective(row), row['pgdas']
    diff = pgdas['RBA'] - value if pgdas and value is not None else None
    status = 'Pendente' if diff is None else 'Divergente' if diff else 'Sem diferença'
    change = ''
    if status == 'Divergente':
        change = 'Nova' if not prior or prior['status'] != status else 'Alterada' if prior.get('diff') != diff else ''
    elif prior and prior['status'] == 'Divergente' and status == 'Sem diferença':
        change = 'Resolvida'
    row.update(diff=diff, status=status, change=change)


def manual_text(row):
    m = row.get('manual')
    if not m:
        return ''
    return ('RBA manual · ' + money(m['value']) + ' · Domínio original ' +
            money((row.get('dominio') or {}).get('RBA')) + ' · ' + m['stamp'] +
            (' · ' + m['note'] if m['note'] else ''))


class InvalidAmount(ValueError):
    pass


def adjust(period, run_id, cnpj, text, note=''):
    """Append a new snapshot, preserving all raw evidence. None restores the source."""
    import rba_audit
    runs = history(period)
    if not runs or runs[0]['id'] != run_id:
        raise ValueError('Selecione a conferência mais recente desta competência.')
    rows = runs[0]['rows']
    row = next((r for r in rows if r['cnpj'] == cnpj and can_edit(r)), None)
    if not row:
        raise ValueError('Confira a identificação e os PDFs conflitantes antes de ajustar.')
    prior = row.copy()
    if text is None:
        if not row.pop('manual', None):
            raise ValueError('Não há ajuste para remover.')
    else:
        value = text.strip()
        if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]{1,2})?', value) or len(value) > 22:
            raise InvalidAmount('Informe um valor em reais, como 12.345,67, sem sinal.')
        row['manual'] = dict(value=cents(value), period=period, stamp=datetime.now().isoformat(timespec='seconds'),
                             note=' '.join(note.split())[:200])
    classify(row, prior)
    row['audit'] = rba_audit.audit(period, row, rba_audit.latest(period).get(cnpj, {}))
    return save(period, rows, expected=run_id)


def connect():
    db = sqlite3.connect(root().parent / 'rba.sqlite3', timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, period TEXT, stamp TEXT, payload TEXT)')
    return db


def history(period):
    with closing(connect()) as db:
        return [dict(id=i, stamp=s, **json.loads(p)) for i, s, p in db.execute(
            'SELECT id,stamp,payload FROM runs WHERE period=? ORDER BY stamp DESC,id DESC', (period,))]


def save(period, rows, expected=None):
    stamp = datetime.now().isoformat(timespec='microseconds')
    with closing(connect()) as db, db:
        if expected is not None:
            db.execute('BEGIN IMMEDIATE')
            head = db.execute('SELECT id FROM runs WHERE period=? ORDER BY stamp DESC,id DESC LIMIT 1', (period,)).fetchone()
            if head != (expected,):
                raise ValueError('Conferência alterada. Reabra a competência.')
        db.execute('INSERT INTO runs VALUES(?,?,?,?)', (uuid.uuid4().hex, period, stamp,
                   json.dumps(dict(rows=rows), ensure_ascii=False)))
    return stamp


def export(period, rows, stamp):
    lines = ['CONFERÊNCIA MENSAL DE RBA · ' + period, 'Processamento: ' + stamp,
             'Referência: PGDAS-D. Diferença = PGDAS-D menos Domínio. Valores em reais.',
             'CNPJ               RBA DOMÍNIO         RBA PGDAS-D            DIFERENÇA  EMPRESA']
    if any(r.get('manual') for r in rows):
        lines.insert(3, 'A coluna Domínio e seus totais incluem ajustes manuais identificados abaixo.')
    for state in ('Divergente', 'Sem diferença', 'Pendente'):
        group = [r for r in rows if r['status'] == state]
        lines += ['', state.upper() + ' · ' + str(len(group))]
        for row in group:
            d, p = row.get('dominio') or {}, row.get('pgdas') or {}
            lines.append(f"{row['cnpj']:<14} {money(effective(row)):>20} {money(p.get('RBA')):>20} {money(row['diff'], True):>20}  {row['name']}")
            lines += ['  ' + x for x in [manual_text(row), row.get('reason'), row.get('change'),
                      'Declaração: ' + str(p.get('number') or 'não informada') + ' · Transmissão: ' + str(p.get('transmission') or 'não informada')] if x]
            lines.extend(line for line in row.get('audit', {}).get('lines', []) if line != manual_text(row))
            for r in row['sources']:
                info = ' · '.join(str(r[k]) for k in ('period','number','transmission') if r.get(k))
                lines.append('  Fonte ' + r['source'] + ': ' + r['path'] + ' · ' + info + ' · SHA256 ' + r.get('sha256', '—'))
            for month in sorted(set(d.get('months', {})) | set(p.get('months', {})), key=lambda x: (x[3:], x[:2])):
                lines.append(f"  Receita {month} · Domínio {money(d.get('months', {}).get(month)):>16} · PGDAS-D {money(p.get('months', {}).get(month)):>16}")
        complete = [r for r in group if r.get('diff') is not None]
        lines.append('Totais comparáveis · Domínio ' + money(sum(effective(r) for r in complete)) +
                     ' · PGDAS-D ' + money(sum(r['pgdas']['RBA'] for r in complete)) +
                     ' · Diferença ' + money(sum(r['diff'] for r in complete), True))
    matched = [r for r in rows if r.get('diff') is not None]
    lines.append('\nTOTAL COMPARÁVEL · Domínio ' + money(sum(effective(r) for r in matched)) +
                 ' · PGDAS-D ' + money(sum(r['pgdas']['RBA'] for r in matched)) +
                 ' · Diferença ' + money(sum(r['diff'] for r in matched), True))
    lines.append('Total de registros: ' + str(len(rows)))
    return '\n'.join(lines) + '\n'
