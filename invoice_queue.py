"""One local, restartable NFS-e list. Never persist credentials or invoice payloads."""
from pathlib import Path
import json
from batch import parse_companies
from bridge_control import write
from core import HOSTS

FILE='fila-nfse.json'


def plan(cfg, companies, profile):
    xml=cfg['format']=='XML'
    return dict(month=cfg['month'], year=cfg['year'], env=cfg['env'], format=cfg['format'],
                out=str(Path(cfg['out']).resolve()) if xml else '', profile=profile,
                folders={c:cfg['folders'][c] for c in companies} if xml else {},
                companies=list(companies), done=[])


def read(base):
    path=base/FILE
    if not path.exists():return None
    data=json.loads(path.read_text(encoding='utf-8'))
    ids=data['companies']
    done=data['done']
    if (not isinstance(ids,list) or not ids or parse_companies('\n'.join(ids))!=ids
            or not isinstance(done,list) or not set(done)<=set(ids) or len(set(done))!=len(done)
            or data['env'] not in HOSTS or data['format'] not in ('XML','CONSULTA')
            or data['month'] not in [f'{m:02d}' for m in range(1,13)]
            or data['year'] not in map(str,range(2000,2101))):
        raise ValueError('Fila de consultas inválida')
    return data


def pending(data):
    completed=set(data['done'])
    return [c for c in data['companies'] if c not in completed]


def check(data,cfg,profile):
    ids=pending(data)
    if not ids:raise ValueError('Lote já concluído.')
    expected=plan(cfg,ids,profile)
    if (any(expected[k]!=data[k] for k in ('profile','env','format','year','month','out')) or
            any(data['folders'].get(c)!=folder for c,folder in expected['folders'].items())):
        raise ValueError('Confira o procurador, ambiente, competência, operação e pastas do lote original.')
    return ids


def save(base,data):
    write(base/FILE,data)


def complete(base,data,cnpj,result):
    if cnpj not in data['companies'] or cnpj in data['done']:
        raise ValueError('Empresa ausente ou já concluída na fila')
    if (result.get('complete') is not True or result.get('cnpj')!=cnpj
            or result.get('env')!=data['env'] or result.get('month')!=int(data['month'])
            or result.get('year')!=int(data['year']) or result.get('download')!=(data['format']=='XML')):
        raise ValueError('Consulta incompleta ou incompatível com a fila')
    updated=dict(data,done=data['done']+[cnpj])
    save(base,updated)
    data.update(updated)
