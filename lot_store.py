"""Durable Desktop checkpoint. Restoring this list never calls dispatch()."""
from contextlib import closing, contextmanager
from pathlib import Path
import re
import sqlite3

import bridge_monitor as journal
from exercises import approved_period


SCHEMA='''CREATE TABLE IF NOT EXISTS pending_lot (
            seq INTEGER PRIMARY KEY, cnpj TEXT UNIQUE NOT NULL, period TEXT NOT NULL,
            fingerprint TEXT NOT NULL, folder TEXT NOT NULL,
            phase TEXT NOT NULL CHECK(phase IN ('waiting','review','done')), job TEXT, das TEXT)'''


@contextmanager
def transaction(*, max_wait=None):
    with closing(journal.connect(max_wait=max_wait)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE')
        db.execute(SCHEMA)
        yield db


def snapshot(*, max_wait=None):
    with closing(journal.connect(max_wait=max_wait)) as db:
        db.row_factory = sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pending_lot'").fetchone():
            return []
        return [dict(r) for r in db.execute('SELECT * FROM pending_lot ORDER BY seq')]


def create(keys, folder):
    if not keys or len({key[1] for key,_ in keys}) != 1 or not folder:
        raise ValueError('Lote vazio ou com competências distintas')
    with transaction() as db:
        if db.execute('SELECT 1 FROM pending_lot').fetchone():
            raise ValueError('Existe um lote salvo. Retome ou descarte a fila anterior.')
        for i, ((cnpj, period), digest) in enumerate(keys):
            if not (approved_period(period) and re.fullmatch('[0-9]{14}',cnpj)
                    and re.fullmatch('[0-9a-f]{64}',digest)):
                raise ValueError('Identificação do lote inválida')
            db.execute("INSERT INTO pending_lot VALUES (?,?,?,?,?,'waiting',NULL,NULL)",
                       (i,cnpj,period,digest,str(Path(folder).resolve())))


def claim(job):
    # Record uncertainty BEFORE publishing a package to Chrome. On a crash
    # even a job which never reached Chrome must be reviewed separately.
    with transaction() as db:
        result=db.execute("""UPDATE pending_lot SET phase='review', job=?, das=?
            WHERE cnpj=? AND period=? AND fingerprint=? AND phase='waiting'
            AND seq=(SELECT MIN(seq) FROM pending_lot WHERE phase='waiting')""",
            (job['id'],job['das'],job['cnpj'],job['period'],job['fingerprint']))
        if result.rowcount != 1:
            raise ValueError('A fila salva mudou. Confira o lote.')


def has_pair(job, *, max_wait=None):
    return journal.archived_kinds(job, max_wait=max_wait) == journal.required_documents(job)


def finish(job, *, max_wait=None):
    if not has_pair(job, max_wait=max_wait):
        raise ValueError('Confira os documentos obrigatórios antes de continuar.')
    with transaction(max_wait=max_wait) as db:
        result=db.execute("""UPDATE pending_lot SET phase='done' WHERE job=? AND cnpj=?
          AND period=? AND das=? AND phase='review'""",
          (job['id'],job['cnpj'],job['period'],job['das']))
        if result.rowcount != 1:
            raise ValueError('O pacote não corresponde à fila salva.')
        if not db.execute("SELECT 1 FROM pending_lot WHERE phase!='done'").fetchone():
            db.execute('DELETE FROM pending_lot')


def reconcile(*, max_wait=None):
    for r in snapshot(max_wait=max_wait):
        if r['phase']=='review':
            job=dict(r,id=r['job'])
            if has_pair(job, max_wait=max_wait):
                finish(job, max_wait=max_wait)
    return snapshot(max_wait=max_wait)


def remaining(records, available, folder):
    if not records or not folder or Path(folder).resolve()!=Path(records[0]['folder']):
        raise ValueError('Selecione a superpasta original do lote.')
    current={(c['cnpj'],c['period']):c['fingerprint'] for c in available}
    keys=[]
    for r in records:
        if r['phase']!='waiting':
            continue
        key=(r['cnpj'],r['period'])
        if not approved_period(key[1]) or current.get(key)!=r['fingerprint']:
            raise ValueError(f'Confira e importe novamente {key[0]} em {key[1]}. Relatório ausente, alterado ou bloqueado.')
        keys.append((key,r['fingerprint']))
    if not keys:
        raise ValueError('Sem novas empresas. Confira as tentativas pendentes no e-CAC.')
    return keys


def discard():
    # Never remove attempts, shipment locks, audit records or files.
    with transaction() as db:
        db.execute('DELETE FROM pending_lot')


def skip(job, *, max_wait=None):
    with transaction(max_wait=max_wait) as db:
        row=db.execute("""DELETE FROM pending_lot WHERE job=? AND cnpj=? AND period=?
                          AND fingerprint=? AND phase='review'""",
                       (job['id'],job['cnpj'],job['period'],job['fingerprint']))
        if row.rowcount!=1:
            raise ValueError('O pacote não corresponde à fila salva.')
        if not db.execute("SELECT 1 FROM pending_lot WHERE phase!='done'").fetchone():
            db.execute('DELETE FROM pending_lot')
