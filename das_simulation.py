"""DAS principal projected with the same monthly segregations for both sources."""
from decimal import Decimal, ROUND_HALF_UP
from das_tax import calculate, calculate_commerce, check_iss_distribution, TAXES
from exercises import rules_for
import rba

# LC 123/2006, Annex V, 2026 domestic services up to the sublimit.
ANNEX_V = (
    (180000, '0.155', 0, ('25','15','14.1','3.05','28.85','14')),
    (360000, '0.18', 4500, ('23','15','14.1','3.05','27.85','17')),
    (720000, '0.195', 9900, ('24','15','14.92','3.23','23.85','19')),
    (1800000, '0.205', 17100, ('21','15','15.74','3.41','23.85','21')),
    (3600000, '0.23', 62100, ('23','12.5','14.1','3.05','23.85','23.5')),
)


def calculate_v(amount, base, retained):
    for band, (limit, nominal, deduction, shares) in enumerate(ANNEX_V, 1):
        if base <= limit:
            rate = Decimal(nominal) - (Decimal(deduction) / base if base else 0)
            amounts = {tax: (amount * rate * Decimal(share) / 100).quantize(
                Decimal('0.01'), rounding=ROUND_HALF_UP) for tax, share in zip(TAXES, shares)}
            if retained:
                amounts['ISS'] = Decimal(0)
            return dict(band=band, effective=rate, amounts=amounts, total=sum(amounts.values()))
    raise ValueError('Sublimite exige revisão')


def scenario(pa, profile, base, monthly, fs, annual):
    from rba_audit import factor_percent
    year = int(pa[-4:])
    rules_for(year)
    if base is None or monthly is None:
        raise ValueError('Histórico mensal incompleto')
    if any(v is None for v in annual):
        raise ValueError('Confira RBA e RBAA para avaliar o sublimite')
    if min(base, monthly, *annual) < 0 or max(base, *annual) > 360000000:
        raise ValueError('Limites da apuração exigem revisão')
    segments = profile['segments']
    if sum(s['revenue'] for s in segments) != monthly:
        raise ValueError('Receita do mês difere da segregação disponível')
    lines = [f'Receita do mês {rba.money(monthly)} · RBT12 {rba.money(base)}']
    total = 0
    for s in segments:
        annex = profile['annex']
        if s['factor']:
            if fs is None or fs < 0:
                raise ValueError('FS12 ausente ou conflitante')
            pct = factor_percent(fs, base)
            annex = 'III' if pct >= 28 else 'V'
            lines.append(f'FS12 {rba.money(fs)} · Fator R {pct}%')
        amount, revenue = Decimal(s['revenue']) / 100, Decimal(base) / 100
        if annex == 'I':
            calc = calculate_commerce(amount, revenue, year)
        elif annex == 'III':
            calc = calculate(amount, revenue, year, iss_retained=s['retained'])
            full = calculate(amount, revenue, year)
            check_iss_distribution(amount, revenue, full['amounts'])
        elif annex == 'V':
            calc = calculate_v(amount, revenue, s['retained'])
        else:
            raise ValueError('Anexo não identificado')
        total += int(calc['total'] * 100)
        retention = ' · ISS retido' if s['retained'] else ''
        lines.append(f"Anexo {annex} · faixa {calc['band']} · alíquota efetiva {calc['effective']*100:.6f}% · receita {rba.money(s['revenue'])}{retention}")
        lines.append(' · '.join(f'{tax} {rba.money(int(value*100))}' for tax, value in calc['amounts'].items()))
    return total, lines


def compare(pa, docs, series, totals, window):
    lines = ['Simulação do DAS principal com as segregações do Domínio']
    results = {}
    profile = docs['dominio'].get('tax_profile')
    for source, label in [('dominio', 'Domínio'), ('pgdas', 'PGDAS-D')]:
        doc = docs[source]
        try:
            if profile is None:
                raise ValueError(docs['dominio'].get('tax_reason') or 'Reimporte o PDF SN com as segregações')
            f = doc.get('factor_data', {})
            fs = f.get('fs')
            payroll = f.get('payroll', {})
            if all(m in payroll for m in window):
                calculated = sum(payroll[m] for m in window)
                fs = calculated if fs in (None, calculated) else None
            if f.get('conflict'):
                fs = None
            total, detail = scenario(pa, profile, totals[source], series[source].get(pa), fs,
                                     (doc.get('RBA'), doc.get('RBAA')))
            results[source] = total
            lines.extend([label + ' · DAS estimado R$ ' + rba.money(total), *detail])
        except ValueError as exc:
            lines.append(label + ' · cálculo pendente · ' + str(exc))
    if profile is not None:
        lines.append('DAS informado no relatório SN · ' + rba.money(profile['due']))
    delta = results['pgdas'] - results['dominio'] if len(results) == 2 else None
    lines.append('Impacto estimado PGDAS-D − Domínio · ' + rba.money(delta, True))
    return results, delta, lines
