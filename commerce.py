"""Shared CCP portfolio, invoice routing and monthly archival status."""
import json
from pathlib import Path
from decimal import Decimal

import registry
from bridge_control import write
from organizer_scan import normalizar, conferencias

ACTIVITIES = ('SERVIÇO', 'COMÉRCIO', 'COMÉRCIO/SERVIÇO')
TAG = '[FATURAMENTO INFORMADO] '
LINK = 'organizador.json'


def read(path):
    data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    manual = data.get('faturamento_informado', [])
    if not isinstance(manual, list) or any(type(code) is not int for code in manual):
        raise ValueError('Confira a lista faturamento_informado.')
    if not data.get('empresas'):
        raise ValueError('Cadastro CCP sem empresas.')
    profiles = {}
    rows = []
    for company in data['empresas']:
        code = company['codigo']
        if not isinstance(company.get('documentos'),list) or not company.get('regime'):
            raise ValueError('Confira regime e documentos por empresa.')
        if type(code) is not int or company['atividade'] not in ACTIVITIES:
            raise ValueError('Confira o código e a atividade no cadastro CCP.')
        row = registry.entry(str(code), company['nome'], company['cnpj'])
        if not row['cnpj'] or row['cnpj'] != company['cnpj']:
            raise ValueError('Use CNPJ com 14 dígitos no cadastro CCP.')
        rows.append(row)
        profiles[row['cnpj']] = dict(company, manual=code in manual)
    registry.validate(rows)
    data.setdefault('codigos_compartilhados', [])
    return data, profiles


def names(profiles):
    return {c: f"{p['codigo']}-{p['nome']}" for c,p in profiles.items()}


def label(p):
    return (TAG if p['manual'] else '') + p['nome'] + ' · ' + p['atividade']


def route(p):
    if not p:
        return 'NFS-e'
    if p['manual']:
        return 'Manual'
    return {'SERVIÇO':'NFS-e', 'COMÉRCIO':'SAT', 'COMÉRCIO/SERVIÇO':'NFS-e + SAT'}[p['atividade']]


def query(base, cfg, profile, run, args):
    from sat import sync
    from sat_batch import company_result, period_key
    from sat_export import export_xml
    mode = route(profile)
    if mode == 'Manual':
        raise ValueError('Empresa de faturamento informado.')
    if mode == 'NFS-e':
        return run(cfg, *args)
    if cfg['env'] != 'Produção':
        raise ValueError('Selecione Produção para consultar SAT-SEF.')
    cnpj = cfg['cnpj']
    control = args[-1]
    period = period_key(cfg['year'], cfg['month'])
    control.checkpoint()
    status, until, rows = sync(base, cfg['cert'], cfg['password'], cnpj, period, True, control)
    sat = company_result(cnpj, period, status, until, rows)
    control.checkpoint()
    count = 0
    download = cfg['format'] == 'XML'
    if download and sat['complete']:
        count = export_xml(rows, cfg['out'], cnpj, period, folders=cfg['folders'])
    service = run(cfg, *args) if 'NFS-e' in mode else None
    complete = sat['complete'] and (service is None or service['complete'])
    sales = Decimal(str(sat['sales'] or 0))
    if service:
        sales += Decimal(str(service['totals']['NORMAL']))
    # Only the original NFS-e response is eligible as evidence for service revenue.
    return dict(cnpj=cnpj, month=int(cfg['month']), year=int(cfg['year']), env=cfg['env'],
                company=label(profile), complete=complete, download=download,
                imported=count + (service or {}).get('imported', 0),
                counts=(service or {}).get('counts', {}), totals={'NORMAL': sales},
                rows=rows + (service or {}).get('rows', []), service=service, sat=sat)


def scan(folder, period, data, control):
    checks, warnings = conferencias(Path(folder), period.replace('/', '-'), data, control)
    results = {}
    for company, message, errors, docs, movement in checks:
        if normalizar(company['regime']) != 'SIMPLES NACIONAL':
            continue
        found = {normalizar(name): state for name,state,_,_ in docs}
        required = ['RECIBO PGDAS', 'GUIA DAS']
        if 'COMÉRCIO' in company['atividade'] and 'SINTEGRA' in found:
            required.append('SINTEGRA')
        missing = [k for k in required if found.get(k) not in ('presente', 'dispensado')]
        uncertain = any(found.get(k) in (None, 'incerto') for k in missing)
        star = missing == ['SINTEGRA'] and not uncertain and not errors
        status = 'Pendente' if missing else 'Concluída'
        detail = [message, *errors, movement[2]]
        if missing:
            detail.insert(0, 'Verificar · ' + ', '.join(missing))
        detail.extend(f'{name} · {state} {note}' for name,state,note,_ in docs)
        if star:
            detail.insert(0, '* Falta somente o SINTEGRA')
        results[company['cnpj']] = dict(status=status, star=star,
            sintegra=found.get('SINTEGRA') == 'presente', receipt=found.get('RECIBO PGDAS') == 'presente',
            detail='\n'.join(filter(None, detail)), waived=found.get('GUIA DAS') == 'dispensado')
    return results, warnings


def update_profile(path, original, cnpj, activity, manual):
    data, profiles = read(path)
    if data != original or cnpj not in profiles:
        raise ValueError('O cadastro mudou. Reabra a empresa.')
    if activity not in ACTIVITIES:
        raise ValueError('Selecione a atividade.')
    company = next(p for p in data['empresas'] if p['cnpj'] == cnpj)
    company['atividade'] = activity
    codes = set(data.get('faturamento_informado', []))
    if manual:
        codes.add(company['codigo'])
    else:
        codes.discard(company['codigo'])
    data['faturamento_informado'] = sorted(codes)
    write(Path(path), data, indent=2)



def entered_report(report, profile, amounts):
    import pgdas_adjustment as adjust
    base = adjust.original(report).split('\nOrigem informada: ', 1)[0]
    if set(amounts) != set(profile['atividade'].split('/')):
        raise ValueError('Confira as atividades da empresa.')
    base += '\nOrigem informada: ' + profile['atividade']
    for name, value in amounts.items():
        base += f'\nInformado {name}: {adjust.monetary(value):.2f}'
    total = sum(amounts.values())
    data = adjust.fields(base)
    if 'Receita Domínio' not in data:
        return base
    if all(amounts.values()) and len(amounts) > 1:
        return base + '\nAtividade mista: comércio e serviço informados separadamente'
    annex = 'I' if amounts.get('COMÉRCIO') else 'III'
    if not total:
        annex = data.get('Anexo', 'Não aplicável')
    if data.get('Anexo') not in (annex, 'Não aplicável', ''):
        return base + '\nApuração bloqueada: atividade informada incompatível com o anexo do SN'
    return adjust.proposal(base, total, annex)


def revenue_file(base, cnpj, period):
    return base / 'faturamento' / (cnpj + '-' + period.replace('/', '-') + '.json')


def save_revenue(base, report, profile, amounts):
    import pgdas_adjustment as adjust
    data = adjust.fields(report)
    final = entered_report(report, profile, amounts)
    path = revenue_file(base, data['CNPJ'], data['Competência'])
    path.parent.mkdir(parents=True, exist_ok=True)
    from pgdas_manual import revoke_period
    revoke_period(data['CNPJ'],data['Competência'])
    write(path, {k: str(v) for k,v in amounts.items()})
    if adjust.MARKER in final:
        adjust.approve(final, confirmed=True)
    return final


def restore_revenue(base, report, profile):
    import pgdas_adjustment as adjust
    data = adjust.fields(report)
    path = revenue_file(base, data['CNPJ'], data['Competência'])
    if not path.exists():
        return report
    values = json.loads(path.read_text(encoding='utf8'))
    if set(values) != set(profile['atividade'].split('/')):
        return report
    final = entered_report(report, profile, {k:adjust.monetary(v) for k,v in values.items()})
    if adjust.MARKER in final and adjust.MARKER not in report:
        adjust.approve(final, confirmed=True)
    return final
