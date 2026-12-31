"""Shared local PGDAS execution ledger. Submission locks live separately."""
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from bridge_control import root
import bridge_monitor as journal

SCHEMA = """CREATE TABLE IF NOT EXISTS pgdas_runs(
    job TEXT PRIMARY KEY, company TEXT, cnpj TEXT, period TEXT, mode TEXT,
    started REAL, sent REAL, confirmed REAL, finished REAL, stage TEXT,
    attempts INTEGER, error TEXT, payroll TEXT)"""
ERRORS = {
    'blocked':'Tela ambígua ou não reconhecida', 'existing':'Tentativa anterior ou retificação não reconhecida',
    'identity':'Dados do portal incompatíveis', 'payroll':'Formato inesperado na folha',
    'divergent':'DAS divergente', 'unknown':'Resultado incerto. Confira o e-CAC',
    'captcha':'Resolva o CAPTCHA no e-CAC', 'waiting':'Mantenha uma única aba do e-CAC aberta',
    'paused':'Pausado', 'cancelled':'Encerrado pelo operador', 'expired':'Pacote interrompido ou expirado',
    'retry':'Retomada após perda de sincronização'
}
INDICATORS = ('Sucesso','Pendente','Pulado','Erro','Intervenção','PDFs recuperados')
HEADERS = ['Razão social / cadastro','CNPJ','PA','Início','Envio local','Confirmação do portal','Conclusão','Situação','Tentativas','Detalhes','Folha original (posição e valor)']

@contextmanager
def serialized():
    with closing(sqlite3.connect(root()/'publisher.sqlite3', timeout=3)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        yield

def record(j, stage, *, payroll=None, company=None, sent=None, detail=None):
    if j['mode']=='pilot':return
    now=time.time()
    with closing(journal.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute(SCHEMA)
        db.execute("""INSERT OR IGNORE INTO pgdas_runs VALUES (?,?,?,?,?,?,NULL,NULL,NULL,'started',1,'','')""",
                   (j['id'],j.get('companyName',''),j['cnpj'],j['period'],j['mode'],now))
        token=j['id']
        if payroll is not None:
            if not isinstance(payroll,list) or not 1<=len(payroll)<=13 or any(
                v is not None and (not isinstance(v,str) or not re.fullmatch(r'[0-9]{1,15}\.\d{2}',v)) for v in payroll):
                raise ValueError('Folha inválida')
            values=' | '.join(f'{i+1} = '+v.replace('.',',') for i,v in enumerate(payroll) if v is not None)
            if values:
                db.execute("UPDATE pgdas_runs SET payroll=? WHERE job=? AND payroll=''",(values,token))
                db.execute('INSERT INTO events(stamp,job,stage,detail) VALUES(?,?,?,?)',(now,token,'Folha preservada',values))
        if isinstance(company,str) and company.strip():
            db.execute('UPDATE pgdas_runs SET company=? WHERE job=?',(company.strip()[:160],token))
        if stage=='sent' and j['mode']=='pgdas-v2':
            stamp=sent/1000 if isinstance(sent,(int,float)) and abs(sent/1000-now)<900 else now
            db.execute('UPDATE pgdas_runs SET sent=coalesce(sent,?) WHERE job=?',(stamp,token))
        if stage in ('confirmed','complete') and j['mode']=='pgdas-v2':
            db.execute('UPDATE pgdas_runs SET confirmed=coalesce(confirmed,?) WHERE job=?',(now,token))
        if stage=='complete':
            db.execute('UPDATE pgdas_runs SET finished=? WHERE job=?',(now,token))
        error=ERRORS.get(stage,'')
        if error and isinstance(detail,str) and detail.strip():error=detail.strip()[:180]
        db.execute("""UPDATE pgdas_runs SET stage=?,error=?,attempts=attempts+
                   CASE WHEN ?='retry' AND stage!='retry' THEN 1 ELSE 0 END
                   WHERE job=?""",(stage,error,stage,token))

def snapshot(limit=None):
    from bridge_job import active
    current=(active() or {}).get('id')
    with closing(journal.connect(max_wait=journal.UI_MAX_WAIT)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='pgdas_runs'").fetchone():return []
        db.row_factory=sqlite3.Row
        rows=db.execute('SELECT * FROM pgdas_runs ORDER BY started DESC LIMIT ?',(-1 if limit is None else limit,)).fetchall()
    def stamp(t):
        return time.strftime('%d/%m/%Y %H:%M:%S',time.localtime(t)) if t else '—'
    result=[]
    for r in rows:
        stage=r['stage']
        error=r['error']
        if stage=='complete':status='Sucesso' if r['mode']=='pgdas-v2' else 'PDFs recuperados'
        elif stage=='skipped':status='Pulado'
        elif stage in ('blocked','identity','payroll','divergent'):status='Erro'
        elif stage in ('captcha','existing','unknown','waiting','paused'):status='Intervenção'
        elif stage!='cancelled' and r['job']!=current:
            status='Intervenção'
            error=ERRORS['expired']
        else:status='Pendente'
        result.append([r['company'] or '—',r['cnpj'],r['period'],stamp(r['started']),stamp(r['sent']),
                       stamp(r['confirmed']),stamp(r['finished']),status,r['attempts'],error,r['payroll']])
    return result

def clear(scope):
    from bridge_job import active
    import lot_store
    if scope not in ('events','results','all'):raise ValueError('Escopo inválido')
    with serialized(), lot_store.transaction(max_wait=journal.UI_MAX_WAIT) as db:
        if active() or db.execute('SELECT 1 FROM pending_lot').fetchone():
            raise ValueError('Encerre o pacote e finalize ou descarte a fila salva primeiro.')
        if scope in ('events','all'):
            db.execute("DELETE FROM events WHERE stage IN ('PDF arquivado','PDF pendente','Áudio indisponível') OR job IN (SELECT job FROM documents) OR length(job)=32 AND job NOT GLOB '*[^a-f0-9]*'")
        if scope in ('results','all'):
            db.execute(SCHEMA)
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='manual_approvals'").fetchone():
                db.execute('DELETE FROM manual_approvals')
            db.execute('DELETE FROM annotations WHERE job IN (SELECT job FROM documents UNION SELECT job FROM pgdas_runs)')
            for table in ('pgdas_runs','validated_pdf','documents'):
                db.execute('DELETE FROM '+table)


def export():
    with closing(journal.connect()) as db:
        events=db.execute("""SELECT stamp,job,stage,detail FROM events
            WHERE stage IN ('PDF arquivado','PDF pendente','Áudio indisponível') OR job IN (SELECT job FROM documents) OR length(job)=32 AND job NOT GLOB '*[^a-f0-9]*'
            ORDER BY seq""").fetchall()
    return dict(columns=HEADERS,runs=snapshot(),events=events)
