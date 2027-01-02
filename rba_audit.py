"""Local, read-only fiscal diagnostics. All money values are integer cents."""
from contextlib import closing
from decimal import Decimal
import json
import re

import rba


def periods(pa):
    month, year = map(int, pa.split('/'))
    # CGSN 140, arts. 21 and 26. From 2027 exclude the immediately prior month.
    end = year * 12 + month - 1
    return [f'{i % 12 + 1:02}/{i // 12:04}' for i in range(end - 12 - int(year >= 2027), end + 1)]


def calendar_periods(pa):
    month, year = map(int, pa.split('/'))
    return ([f'{m:02}/{year-1}' for m in range(1, 13)] +
            [f'{m:02}/{year}' for m in range(1, month+1)])


def latest(pa):
    """Use the newest run per company and month, even after partial batches."""
    months = sorted(set(periods(pa) + calendar_periods(pa)))
    result = {}
    with closing(rba.connect()) as db:
        query = 'SELECT period,payload FROM runs WHERE period IN (' + ','.join('?' * len(months)) + ') ORDER BY stamp DESC,id DESC'
        for month, payload in db.execute(query, months):
            for row in json.loads(payload)['rows']:
                if 'dominio' in row:
                    result.setdefault(row['cnpj'], {}).setdefault(month, row)
    return result


def factor_fields(text):
    fields = {}
    section = re.search(r'(?is)Folha de Salarios Anteriores\s*\(R\$\)(.*?)Total de Folhas de Salarios Anteriores', text)
    if section:
        payroll = {}
        for month, value in re.findall('(' + rba.PERIOD + r')\s*([\d.]+,\d{2})', section[1]):
            if payroll.setdefault(month, rba.cents(value)) != rba.cents(value):
                fields['conflict'] = True
        fields['payroll'] = payroll
    for key, pattern in (
        ('fs', r'(?:Total de Folhas de Salarios Anteriores|FS12\b)\s*(?:\(R\$\))?[: =]*(?:R\$ *)?(' + rba.MONEY + ')'),
        ('factor', r'Fator *["“]?r["”]? *[:=] *(\d+,\d+)\s*(%?)'),
        ('annex', r'Fator *["“]?r["”]? *[:=] *\d+,\d+ *%? *- *Anexo +(III|V)\b|Anexo: *Anexo +(III|V)\b[^\n]*\n?\s*Tabela +\d+ *- *Sujeitos ao fator')):
        values = set()
        for match in re.finditer(pattern, text, re.I):
            if key == 'annex':
                values.add((match[1] or match[2]).upper())
            elif key == 'factor':
                value = Decimal(match[1].replace(',', '.'))
                values.add(int(value if match[2] else value * 100))
            else:
                values.add(rba.cents(match[1]))
        if len(values) == 1:
            fields[key] = values.pop()
        elif values:
            fields['conflict'] = True
    if re.search(r'(?i)(?<!nao )\bsujeit[ao]s? ao fator', text):
        fields['subject'] = True
    return fields


def factor_percent(fs, revenue):
    if revenue == 0:
        return 28 if fs else 1
    return fs * 100 // revenue if fs else 1


def audit(pa, row, history):
    months = periods(pa)
    window = months[:12]
    notes, issues, gaps = [], [], []
    series = {}
    docs = {s: row.get(s) or {} for s in ('dominio', 'pgdas')}
    labels = {'dominio': 'Domínio', 'pgdas': 'PGDAS-D'}
    for source, doc in docs.items():
        data = dict(doc.get('months', {}))
        for month in sorted(set(months[:-1] + calendar_periods(pa)[:-1])):
            prior = (history.get(month, {}).get(source) or {}).get('months', {}).get(month)
            if prior is not None:
                if data.setdefault(month, prior) != prior:
                    issues.append(f'{month} · {labels[source]} histórico {rba.money(data[month])} ≠ relatório do mês {rba.money(prior)}')
                data[month] = prior
        series[source] = data

    def check(label, real, expected):
        if real is None or expected is None:
            return
        if real != expected:
            issues.append(f'{label} · {rba.money(real)} ≠ {rba.money(expected)} (Δ {rba.money(real-expected, True)})')

    first = ''
    missing = []
    for month in months:
        d, p = (series[s].get(month) for s in docs)
        delta = None if d is None or p is None else p - d
        if delta is None:
            missing.append(month)
        elif delta:
            first = first or month
            issues.append(f'{month} · receita PGDAS-D − Domínio {rba.money(delta, True)}')
        notes.append(f'{month}  {rba.money(d):>16}  {rba.money(p):>16}  {rba.money(delta, True):>14}')
    if missing:
        gaps.append('Sem comparação mensal em ' + ', '.join(missing))
    if first:
        notes.insert(0, 'Primeira diferença observada · ' + first)
    totals = {}
    summary = [f'RBT12 · {window[0]} a {window[-1]}']
    for source, doc in docs.items():
        values = series[source]
        count = sum(m in values for m in window)
        total = sum(values[m] for m in window) if count == 12 else None
        totals[source] = total
        declared = doc.get('RBT12')
        label = labels[source]
        summary.append(f'{label} · soma {rba.money(total)} ({count}/12) · informado {rba.money(declared)}')
        check('RBT12 soma × informado ' + label, total, declared)
        if declared is None or total is None:
            gaps.append('RBT12 incompleta · ' + label)
    d, p = docs.values()
    check('RBT12 informada PGDAS-D × Domínio', p.get('RBT12'), d.get('RBT12'))
    check('RBT12 recalculada PGDAS-D × Domínio', totals['pgdas'], totals['dominio'])
    if row.get('manual'):
        summary.insert(0, rba.manual_text(row))
        if not d:
            gaps.append('RBA manual sem PDF Domínio')
        elif p and p['RBA'] != d['RBA']:
            issues.append('RBA dos PDFs antes do ajuste · ' + rba.money(p['RBA'] - d['RBA'], True))
    if row.get('diff'):
        issues.append('RBA · ' + rba.money(row['diff'], True))
    factors = {s: doc.get('factor_data', {}) for s, doc in docs.items()}
    factor = 'Sem indicação'
    if any(factors.values()):
        summary.append('Fator R · referência para atividades sujeitas ao fator, limite de 28%')
        check('FS12 PGDAS-D × Domínio', factors['pgdas'].get('fs'), factors['dominio'].get('fs'))
        for source in ('pgdas', 'dominio'):
            f = factors[source]
            label = labels[source]
            if f.get('conflict'):
                gaps.append('Dados de Fator R conflitantes · ' + label)
                continue
            payroll = f.get('payroll', {})
            fs = f.get('fs')
            if all(m in payroll for m in window):
                amount = sum(payroll[m] for m in window)
                check('Folha mensal × FS12 ' + label, amount, fs)
                fs = amount
            elif source == 'pgdas' or payroll:
                gaps.append('Folha mensal incompleta · ' + label)
            revenue = totals[source]
            if revenue is None:
                gaps.append('Base mensal insuficiente · validar início de atividade e Fator R ' + label)
                if source == 'pgdas':
                    factor = 'Pendente'
                continue
            if source == 'dominio' and fs is None and f:
                fs = factors['pgdas'].get('fs')
                gaps.append('FS12 do Domínio ausente · usada a folha PGDAS-D para simulação')
            if fs is None or min(fs, revenue) < 0:
                gaps.append('FS12 ou receita indisponível · ' + label)
                if source == 'pgdas':
                    factor = 'Pendente'
                continue
            pct = factor_percent(fs, revenue)
            annex = 'III' if pct >= 28 else 'V'
            expected = f'{pct}% · Anexo {annex}'
            if source == 'pgdas':
                factor = expected
                if factors['dominio'].get('annex') not in (None, annex):
                    issues.append(f"Anexo Domínio {factors['dominio']['annex']} ≠ calculado pelo PGDAS-D {annex}")
            summary.append(f'{label} · FS12 {rba.money(fs)} / receita {rba.money(revenue)} → {expected}')
            for key, value, title in [('factor', pct, 'Fator R (%)'), ('annex', annex, 'Anexo')]:
                if key not in f:
                    gaps.append(title + ' ausente · ' + label)
                elif f[key] != value:
                    issues.append(f'{title} {label} · informado {f[key]} ≠ calculado {value}')
        for key, title in [('annex', 'Anexo'), ('factor', 'Fator R (%)')]:
            a, b = (f.get(key) for f in factors.values())
            if a is not None and b is not None and a != b:
                issues.append(f'{title} PGDAS-D {b} ≠ Domínio {a}')
    for source, label in labels.items():
        calendar = calendar_periods(pa)
        for code, subset in [('RBA', calendar[12:]), ('RBAA', calendar[:12])]:
            data = series[source]
            value = sum(data[m] for m in subset) if all(m in data for m in subset) else None
            summary.append(f'{label} · {code} por soma mensal {rba.money(value)} · informado {rba.money(docs[source].get(code))}')
            check(code + ' soma × informado ' + label, value, docs[source].get(code))
    from das_simulation import compare as simulate
    estimates, impact, detail = simulate(pa, docs, series, totals, window)
    summary = detail + summary
    if impact:
        issues.append('Impacto no DAS estimado · ' + rba.money(impact, True))
    state = 'Divergente' if issues else 'Incompleta' if gaps else 'Conferida'
    lines = ['AUDITORIA · ' + state, *issues, *summary, *gaps,
             'Mês              Domínio          PGDAS-D       Diferença', *notes]
    return dict(estimates=estimates, impact=impact, state=state, first=first, factor=factor, totals=totals, issues=issues, lines=lines)


def warnings(keys):
    alerts = []
    by_period = {}
    for cnpj, pa in keys:
        if pa not in by_period:
            by_period[pa] = latest(pa)
        history = by_period[pa].get(cnpj, {})
        for month in periods(pa):
            if month not in history:
                continue
            row = history[month]
            result = audit(pa, row, history) if month == pa else row.get('audit', {})
            reasons = result.get('issues', []) or (['RBA ' + rba.money(row['diff'], True)] if row.get('diff') else [])
            if reasons:
                alerts.append(f'{cnpj} · {month} · ' + ' / '.join(reasons))
    return alerts
