"""Read-only reconciliation of local evidence. No tax calculation or transmission."""
from contextlib import closing
import csv
from pathlib import Path
import os
import json

import bridge_monitor as journal
import bridge_job
import fiscal_stats as stats
import registry
import lot_store
from exercises import approved_period


def available(path):
    try:
        p=Path(path)
        return p.suffix.lower()=='.pdf' and not p.is_symlink() and p.is_file() and p.stat().st_size>0
    except (OSError, ValueError):
        return False


def build_row(r, attempt=None, active=None):
    name=r['name']
    cnpj=r['cnpj']
    stage=(attempt or {}).get('phase')
    paths=r.get('paths',{})
    receipt=available(paths['receipt']) if 'receipt' in paths else False
    guide=available(paths['guide']) if 'guide' in paths else False
    if receipt and guide and os.path.normcase(os.path.abspath(paths['receipt']))==os.path.normcase(os.path.abspath(paths['guide'])):
        receipt=guide=False
    status=r.get('status','Sem conferência')
    state=stats.STATES.get(status,status)
    issued=r.get('issued')
    notes=str(issued) if issued is not None else '—'
    xml=str(r['exported']) if r.get('exported') is not None else '—'
    pending=bool(cnpj and bridge_job.lock_path(r).is_file())
    conflicting=False
    if pending and paths:
        try:
            lock=json.loads(bridge_job.lock_path(r).read_text(encoding='utf-8'))
            conflicting=not isinstance(lock,dict) or lock.get('id')!=r.get('package')
        except (OSError,ValueError):
            conflicting=True
    same_job=(not attempt or r.get('package')==attempt.get('job'))
    if not cnpj: action='Vincular CNPJ'
    elif active and (cnpj,r['period'])==(active['cnpj'],active['period']):action='Em processamento'
    elif stage=='review' and not (same_job and receipt and guide):action='Verificar tentativa no e-CAC'
    elif stage=='waiting':action='Na fila de retomada'
    elif status=='Divergência':action='Revisar divergência'
    elif not approved_period(r['period']):action='Exercício em prévia'
    elif conflicting:action='Verificar tentativa no e-CAC'
    elif status=='Bloqueado':action='Revisar bloqueio'
    elif paths and not (receipt and guide):action='Conferir PDFs'
    elif paths and r.get('das') is not None and r.get('package_das')!=r['das']:action='Conferir valor do pacote'
    elif receipt and guide:action='PDFs localizados'
    elif pending:action='Verificar tentativa no e-CAC'
    elif status==stats.AVAILABLE:action='Avaliar envio'
    elif issued is None:action='Consultar NFS-e'
    elif status=='Sem conferência':action='Importar SN'
    else:action='Revisar pendência'
    def pdf(kind,ok):
        return 'OK' if ok else 'Ausente' if kind in paths else '—'
    return (name,cnpj or '—',notes,xml,state,pdf('receipt',receipt),pdf('guide',guide),action)


def load_month(path,period,*,review=False):
    entries=registry.load(path)
    rows={r['cnpj']:r for r in stats.read_data(path).get(period,[])}
    unlinked=[]
    for entry in entries:
        cnpj=entry['cnpj']
        record=dict(name=entry['alias'],cnpj=cnpj,period=period)
        if cnpj:rows.setdefault(cnpj,record)
        else:unlinked.append(record)
    with closing(journal.connect()) as db:
        for key,count in db.execute('SELECT key, exported FROM stats_xml WHERE key LIKE ?',('%|'+period,)):
            if key[:14] in rows:rows[key[:14]]['exported']=count
    attempts={}
    for item in lot_store.snapshot():
        if item['period']==period:
            cnpj=item['cnpj']
            rows.setdefault(cnpj,dict(name=cnpj,cnpj=cnpj,period=period))
            attempts[cnpj]=item
    active=bridge_job.active()
    if review:
        from inconsistencies import collect
        return collect(entries,rows,attempts,active)
    result=[build_row(r,attempts.get(r['cnpj']),active) for r in [*rows.values(),*unlinked]]
    return sorted(result,key=lambda r:stats.normalized(r[0]))


HEADERS=['Empresa','CNPJ','NFS-e','XMLs','Conferência','Recibo','Guia DAS','Próxima ação']


def export(path,period,rows):
    def cell(value):
        return "'"+value if value.lstrip().startswith(('=','+','-','@')) else value
    with open(path,'w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream,delimiter=';')
        writer.writerow(['Competência',*HEADERS])
        for r in rows:writer.writerow([period,*map(cell,r)])
