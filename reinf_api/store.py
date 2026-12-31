"""Transactional SQLite registry for Reinf attempts, receipts and leases."""
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
import os
import sqlite3
import uuid

from reinf_api.timeutil import synced_at

DATABASE = 'reinf.sqlite'
LEASE_SECONDS = 15 * 60
SCHEMA = '''
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    company TEXT NOT NULL,
    competencia TEXT NOT NULL,
    event_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    payload_hash TEXT NOT NULL,
    payload_size INTEGER NOT NULL,
    protocol TEXT,
    receipt TEXT,
    error TEXT,
    status TEXT NOT NULL,
    env TEXT NOT NULL,
    created_at TEXT NOT NULL,
    posted_at TEXT,
    synced_at TEXT,
    ini_valid TEXT,
    fim_valid TEXT
);
CREATE TABLE IF NOT EXISTS event_results (
    attempt_id INTEGER NOT NULL,
    event_id TEXT NOT NULL,
    receipt TEXT,
    status TEXT NOT NULL,
    error TEXT,
    synced_at TEXT,
    PRIMARY KEY (attempt_id, event_id)
);
CREATE TABLE IF NOT EXISTS leases (
    company TEXT NOT NULL,
    competencia TEXT NOT NULL,
    owner TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    expires_at REAL NOT NULL,
    PRIMARY KEY (company, competencia)
);
CREATE TABLE IF NOT EXISTS r1000_periodos (
    company TEXT NOT NULL,
    ini_valid TEXT NOT NULL,
    fim_valid TEXT,
    receipt TEXT,
    event_id TEXT,
    status TEXT NOT NULL,
    synced_at TEXT,
    PRIMARY KEY (company, ini_valid)
);
CREATE TABLE IF NOT EXISTS r1000_consultas (
    company TEXT NOT NULL,
    ini_valid TEXT NOT NULL,
    fim_valid TEXT,
    http INTEGER NOT NULL,
    cd_retorno INTEGER NOT NULL,
    synced_at TEXT NOT NULL,
    PRIMARY KEY (company, ini_valid)
);
CREATE TABLE IF NOT EXISTS r1000_marcacoes (
    company TEXT NOT NULL,
    ini_valid TEXT NOT NULL,
    fim_valid TEXT,
    marked_by TEXT NOT NULL,
    marked_at TEXT NOT NULL,
    PRIMARY KEY (company, ini_valid)
);
CREATE TABLE IF NOT EXISTS batch_leases (
    competencia TEXT NOT NULL,
    env TEXT NOT NULL,
    owner TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    expires_at REAL NOT NULL,
    PRIMARY KEY (competencia, env)
);
CREATE TABLE IF NOT EXISTS batch_items (
    competencia TEXT NOT NULL,
    env TEXT NOT NULL,
    company TEXT NOT NULL,
    selected INTEGER NOT NULL,
    status TEXT NOT NULL,
    receipt TEXT,
    protocol TEXT,
    error TEXT,
    attempt_id INTEGER,
    synced_at TEXT NOT NULL,
    pdf_status TEXT,
    pdf_path TEXT,
    pdf_error TEXT,
    pdf_receipt TEXT,
    claim_token TEXT,
    PRIMARY KEY (competencia, env, company)
);
CREATE TABLE IF NOT EXISTS batch_stages (
    competencia TEXT NOT NULL,
    env TEXT NOT NULL,
    company TEXT NOT NULL,
    stage TEXT NOT NULL,
    status TEXT NOT NULL,
    receipt TEXT,
    path TEXT,
    error TEXT,
    synced_at TEXT NOT NULL,
    PRIMARY KEY (competencia, env, company, stage)
);
'''
UNCERTAIN = ('sent', 'posting', 'uncertain', 'processing', 'incomplete')
FINAL = ('accepted', 'rejected', 'partial', 'already_exists', 'superseded')
POST_REACHED = ('sent', 'posting', 'uncertain', 'processing', 'incomplete', 'accepted', 'partial', 'already_exists')
SCHEMA_VERSION = 7
STAGES = ('send', 'pdf', 'dctfweb')
BATCH_BUSY = 'Já existe um lote EFD-Reinf nesta competência'


class StoreError(RuntimeError):
    pass


class LeaseBusy(StoreError):
    pass


class LeaseLost(StoreError):
    pass


R1000_CACHE_TTL_SECONDS = 30 * 60
R1000_CACHE_SKEW_SECONDS = 120
CLAIMABLE = (
    'pending', 'failed', 'rejected', 'cancelled', 'Pendente R-1000',
    'incomplete', 'desmarcada',
)
PROTECTED_ABORT = (
    'accepted', 'already_exists', 'uncertain', 'rejected', 'processing',
    'posting', 'sent',
)
GUARD_HOOK = None


def base_dir(base=None):
    if base is not None:
        return Path(base)
    return Path(os.getenv('LOCALAPPDATA', str(Path.home()))) / 'CCP-NFSe'


def db_path(base=None):
    return base_dir(base) / DATABASE


def digest_payload(payload):
    raw = payload if isinstance(payload, (bytes, bytearray)) else bytes(payload)
    return sha256(raw).hexdigest(), len(raw)


def initialize(db):
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript(SCHEMA)
    cols = {row[1] for row in db.execute('PRAGMA table_info(attempts)')}
    if 'ini_valid' not in cols:
        db.execute('ALTER TABLE attempts ADD COLUMN ini_valid TEXT')
    if 'fim_valid' not in cols:
        db.execute('ALTER TABLE attempts ADD COLUMN fim_valid TEXT')
    item_cols = {row[1] for row in db.execute('PRAGMA table_info(batch_items)')}
    for column in ('pdf_status', 'pdf_path', 'pdf_error', 'pdf_receipt', 'claim_token'):
        if item_cols and column not in item_cols:
            db.execute('ALTER TABLE batch_items ADD COLUMN %s TEXT' % column)
    db.execute(
        '''CREATE TABLE IF NOT EXISTS batch_stages (
            competencia TEXT NOT NULL,
            env TEXT NOT NULL,
            company TEXT NOT NULL,
            stage TEXT NOT NULL,
            status TEXT NOT NULL,
            receipt TEXT,
            path TEXT,
            error TEXT,
            synced_at TEXT NOT NULL,
            PRIMARY KEY (competencia, env, company, stage)
        )'''
    )
    db.execute('PRAGMA user_version=%d' % SCHEMA_VERSION)


@contextmanager
def connect(base=None):
    path = db_path(base)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=10)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA busy_timeout=10000')
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA synchronous=FULL')
        initialize(db)
        yield db
    finally:
        db.close()


@contextmanager
def transaction(base=None):
    with connect(base) as db:
        db.execute('BEGIN IMMEDIATE')
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise


def acquire_lease(company, competencia, owner=None, now=None, base=None):
    import time
    owner = owner or uuid.uuid4().hex
    now = time.time() if now is None else now
    with transaction(base) as db:
        row = db.execute(
            'SELECT owner, expires_at FROM leases WHERE company=? AND competencia=?',
            (company, competencia),
        ).fetchone()
        if row and row['expires_at'] > now and row['owner'] != owner:
            raise LeaseBusy('Já existe um envio Reinf nesta competência')
        db.execute(
            'INSERT OR REPLACE INTO leases(company,competencia,owner,acquired_at,expires_at) VALUES (?,?,?,?,?)',
            (company, competencia, owner, synced_at(), now + LEASE_SECONDS),
        )
    return owner


def release_lease(company, competencia, owner, base=None):
    with transaction(base) as db:
        db.execute(
            'DELETE FROM leases WHERE company=? AND competencia=? AND owner=?',
            (company, competencia, owner),
        )


def next_attempt_number(db, company, competencia, event_id):
    row = db.execute(
        'SELECT MAX(attempt) FROM attempts WHERE company=? AND competencia=? AND event_id=?',
        (company, competencia, event_id),
    ).fetchone()
    return int(row[0] or 0) + 1


def insert_attempt(company, competencia, event_id, event_type, payload, env, status='prepared',
                   base=None, ini_valid=None, fim_valid=None):
    sha, size = digest_payload(payload)
    stamp = synced_at()
    with transaction(base) as db:
        number = next_attempt_number(db, company, competencia, event_id)
        cursor = db.execute(
            '''INSERT INTO attempts(company,competencia,event_id,event_type,attempt,payload_hash,
               payload_size,status,env,created_at,synced_at,ini_valid,fim_valid)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (company, competencia, event_id, event_type, number, sha, size, status, env, stamp, stamp,
             ini_valid, fim_valid),
        )
        return cursor.lastrowid, number, sha, size


def mark_posting(attempt_id, base=None):
    stamp = synced_at()
    with transaction(base) as db:
        db.execute(
            "UPDATE attempts SET status='posting', posted_at=?, synced_at=? WHERE id=?",
            (stamp, stamp, attempt_id),
        )


def update_attempt(attempt_id, *, status, protocol=None, receipt=None, error=None, base=None):
    stamp = synced_at()
    with transaction(base) as db:
        current = db.execute('SELECT protocol, receipt, error FROM attempts WHERE id=?', (attempt_id,)).fetchone()
        if current is None:
            raise StoreError('Tentativa inexistente')
        db.execute(
            '''UPDATE attempts SET status=?, protocol=?, receipt=?, error=?, synced_at=? WHERE id=?''',
            (status,
             protocol if protocol is not None else current['protocol'],
             receipt if receipt is not None else current['receipt'],
             error if error is not None else current['error'],
             stamp, attempt_id),
        )


def save_event_result(attempt_id, event_id, status, receipt=None, error=None, base=None):
    stamp = synced_at()
    with transaction(base) as db:
        db.execute(
            '''INSERT OR REPLACE INTO event_results(attempt_id,event_id,receipt,status,error,synced_at)
               VALUES (?,?,?,?,?,?)''',
            (attempt_id, event_id, receipt, status, error, stamp),
        )


def latest_attempt(company, competencia, base=None):
    with connect(base) as db:
        row = db.execute(
            '''SELECT * FROM attempts WHERE company=? AND competencia=?
               ORDER BY id DESC LIMIT 1''',
            (company, competencia),
        ).fetchone()
        return dict(row) if row else None


def pending(base=None):
    with connect(base) as db:
        rows = db.execute(
            f"SELECT * FROM attempts WHERE status IN ({','.join('?' * len(UNCERTAIN))}) ORDER BY id",
            UNCERTAIN,
        ).fetchall()
        return [dict(row) for row in rows]


def attempts_for(company, competencia, base=None):
    with connect(base) as db:
        return [dict(row) for row in db.execute(
            'SELECT * FROM attempts WHERE company=? AND competencia=? ORDER BY id',
            (company, competencia),
        )]


def event_results(attempt_id, base=None):
    with connect(base) as db:
        return [dict(row) for row in db.execute(
            'SELECT * FROM event_results WHERE attempt_id=? ORDER BY event_id',
            (attempt_id,),
        )]


def mark_uncertain_on_restore(db):
    """A restored snapshot cannot prove that a POST never left the machine."""
    db.execute(
        "UPDATE attempts SET status='uncertain' WHERE status IN ('posting','prepared','sent')"
    )
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'batch_items' in tables:
        db.execute(
            "UPDATE batch_items SET status='uncertain' WHERE status IN ('posting','processing','sending')"
        )


def save_r1000_periodo(company, ini_valid, fim_valid, receipt, event_id, status='accepted', base=None):
    stamp = synced_at()
    with transaction(base) as db:
        db.execute(
            '''INSERT OR REPLACE INTO r1000_periodos(
                   company,ini_valid,fim_valid,receipt,event_id,status,synced_at)
               VALUES (?,?,?,?,?,?,?)''',
            (company, ini_valid, fim_valid, receipt, event_id, status, stamp),
        )


def r1000_periodos(company, base=None):
    with connect(base) as db:
        return [dict(row) for row in db.execute(
            'SELECT * FROM r1000_periodos WHERE company=? ORDER BY ini_valid',
            (company,),
        )]


def r1000_vigente(company, competencia, base=None):
    from reinf_api.contribuinte import periodo_cobre
    for row in r1000_periodos(company, base):
        if row['status'] in ('accepted', 'already_exists') and periodo_cobre(
                row['ini_valid'], row['fim_valid'], competencia):
            return row
    return None


def r1000_pendente(company, ini_valid, base=None):
    with connect(base) as db:
        rows = db.execute(
            '''SELECT * FROM attempts WHERE company=? AND competencia=? AND event_type='R-1000'
               ORDER BY id''',
            (company, ini_valid),
        ).fetchall()
        return [dict(row) for row in rows]


def retire_prepared_legacy(attempt_id, base=None):
    """Prepared never reached the Receita; retire the old Id so a new one can be sent."""
    stamp = synced_at()
    with transaction(base) as db:
        current = db.execute('SELECT status FROM attempts WHERE id=?', (attempt_id,)).fetchone()
        if current is None:
            raise StoreError('Tentativa inexistente')
        if current['status'] != 'prepared':
            raise StoreError('Só tentativa prepared pode ter o Id regenerado')
        db.execute(
            '''UPDATE attempts SET status='superseded', error=?, synced_at=? WHERE id=?''',
            ('Id legado em prepared; substituído sem POST pelo formato novo', stamp, attempt_id),
        )


def legacy_post_reached(company, competencia, tp_insc, nr_insc, base=None):
    from reinf_api.identity import is_legacy_event_id
    found = []
    for row in attempts_for(company, competencia, base):
        if row['status'] in POST_REACHED and is_legacy_event_id(row['event_id'], tp_insc, nr_insc):
            found.append(row)
    return found


def prepared_legacy(company, competencia, tp_insc, nr_insc, base=None):
    from reinf_api.identity import is_legacy_event_id
    found = []
    for row in attempts_for(company, competencia, base):
        if row['status'] == 'prepared' and is_legacy_event_id(row['event_id'], tp_insc, nr_insc):
            found.append(row)
    return found


def acquire_batch_lease(competencia, env, owner=None, now=None, base=None):
    import time
    owner = owner or uuid.uuid4().hex
    now = time.time() if now is None else now
    with transaction(base) as db:
        row = db.execute(
            'SELECT owner, expires_at FROM batch_leases WHERE competencia=? AND env=?',
            (competencia, env),
        ).fetchone()
        if row and row['expires_at'] > now and row['owner'] != owner:
            raise LeaseBusy(BATCH_BUSY)
        db.execute(
            '''INSERT OR REPLACE INTO batch_leases(competencia,env,owner,acquired_at,expires_at)
               VALUES (?,?,?,?,?)''',
            (competencia, env, owner, synced_at(), now + LEASE_SECONDS),
        )
    return owner


def heartbeat_batch_lease(competencia, env, owner, now=None, base=None):
    import time
    now = time.time() if now is None else now
    with transaction(base) as db:
        row = db.execute(
            'SELECT owner, expires_at FROM batch_leases WHERE competencia=? AND env=?',
            (competencia, env),
        ).fetchone()
        if not row or row['owner'] != owner:
            raise LeaseLost('A trava do lote EFD-Reinf não pertence mais a este envio')
        db.execute(
            'UPDATE batch_leases SET expires_at=? WHERE competencia=? AND env=? AND owner=?',
            (now + LEASE_SECONDS, competencia, env, owner),
        )
    return owner


def batch_lease_held(competencia, env, owner, now=None, base=None):
    import time
    now = time.time() if now is None else now
    with connect(base) as db:
        row = db.execute(
            'SELECT owner, expires_at FROM batch_leases WHERE competencia=? AND env=?',
            (competencia, env),
        ).fetchone()
        return bool(row and row['owner'] == owner and row['expires_at'] > now)


def guard_pre_post(company, competencia, env, owner, now=None, base=None):
    """In one BEGIN IMMEDIATE transaction: recheck, then atomically claim the item."""
    import time
    now = time.time() if now is None else now
    with transaction(base) as db:
        lease = db.execute(
            'SELECT owner, expires_at FROM batch_leases WHERE competencia=? AND env=?',
            (competencia, env),
        ).fetchone()
        if not lease or lease['owner'] != owner or lease['expires_at'] <= now:
            raise LeaseLost('A trava do lote EFD-Reinf não pertence mais a este envio')
        rows = db.execute(
            '''SELECT status, receipt, event_type FROM attempts
               WHERE company=? AND competencia=? ORDER BY id''',
            (company, competencia),
        ).fetchall()
        for row in rows:
            if row['event_type'] != 'R-2099':
                continue
            if row['status'] in ('accepted', 'already_exists') and row['receipt']:
                return 'accepted'
            if row['status'] in ('uncertain', 'processing', 'posting', 'sent', 'incomplete', 'prepared'):
                return row['status']
        current = db.execute(
            '''SELECT status, claim_token FROM batch_items
               WHERE competencia=? AND env=? AND company=?''',
            (competencia, env, company),
        ).fetchone()
        if current is None:
            db.execute(
                '''INSERT INTO batch_items(
                       competencia,env,company,selected,status,synced_at,claim_token)
                   VALUES (?,?,?,?,?,?,?)''',
                (competencia, env, company, 1, 'pending', synced_at(), None),
            )
        if GUARD_HOOK:
            GUARD_HOOK()
        placeholders = ','.join('?' for _ in CLAIMABLE)
        claimed = db.execute(
            f'''UPDATE batch_items
                SET status='processing', claim_token=?, synced_at=?
                WHERE competencia=? AND env=? AND company=?
                  AND status IN ({placeholders})
                  AND (claim_token IS NULL OR claim_token=?)''',
            (owner, synced_at(), competencia, env, company, *CLAIMABLE, owner),
        )
        if claimed.rowcount != 1:
            current = db.execute(
                '''SELECT status, claim_token FROM batch_items
                   WHERE competencia=? AND env=? AND company=?''',
                (competencia, env, company),
            ).fetchone()
            if current and current['status'] in ('accepted', 'already_exists'):
                return 'accepted'
            return (current['status'] if current else None) or 'claimed'
        db.execute(
            'UPDATE batch_leases SET expires_at=? WHERE competencia=? AND env=? AND owner=?',
            (now + LEASE_SECONDS, competencia, env, owner),
        )
        return 'ok'


def assert_claim_owner(company, competencia, env, owner, now=None, base=None):
    """Immediately before POST: item token and batch lease must still belong to this lote."""
    import time
    now = time.time() if now is None else now
    with transaction(base) as db:
        lease = db.execute(
            'SELECT owner, expires_at FROM batch_leases WHERE competencia=? AND env=?',
            (competencia, env),
        ).fetchone()
        if not lease or lease['owner'] != owner or lease['expires_at'] <= now:
            raise LeaseLost('A trava do lote EFD-Reinf não pertence mais a este envio')
        item = db.execute(
            '''SELECT status, claim_token FROM batch_items
               WHERE competencia=? AND env=? AND company=?''',
            (competencia, env, company),
        ).fetchone()
        if not item or item['claim_token'] != owner:
            raise LeaseLost('O item do lote EFD-Reinf não pertence mais a este envio')
        return True


def claim_lote_morto(competencia, env, token, now=None, base=None):
    import time
    if not token:
        return True
    now = time.time() if now is None else now
    with connect(base) as db:
        row = db.execute(
            'SELECT owner, expires_at FROM batch_leases WHERE competencia=? AND env=?',
            (competencia, env),
        ).fetchone()
        return (not row) or row['owner'] != token or row['expires_at'] <= now


def mark_dead_claim_uncertain(competencia, env, company, base=None):
    stamp = synced_at()
    with transaction(base) as db:
        db.execute(
            '''UPDATE batch_items
               SET status='uncertain', claim_token=NULL, error=?, synced_at=?
               WHERE competencia=? AND env=? AND company=?''',
            ('lote anterior morreu; consulta oficial obrigatória', stamp, competencia, env, company),
        )


def abort_owned_pending(competencia, env, company, owner, base=None):
    """Downgrade only this lote's non-terminal claim. Never overwrite accepted."""
    stamp = synced_at()
    protected = ','.join('?' for _ in PROTECTED_ABORT)
    with transaction(base) as db:
        db.execute(
            f'''UPDATE batch_items
                SET status='pending', error=NULL, synced_at=?
                WHERE competencia=? AND env=? AND company=?
                  AND claim_token=?
                  AND status NOT IN ({protected})''',
            (stamp, competencia, env, company, owner, *PROTECTED_ABORT),
        )


def release_batch_lease(competencia, env, owner, base=None):
    with transaction(base) as db:
        db.execute(
            'DELETE FROM batch_leases WHERE competencia=? AND env=? AND owner=?',
            (competencia, env, owner),
        )


_KEEP = object()


def save_batch_item(competencia, env, company, *, selected, status, receipt=_KEEP, protocol=_KEEP,
                    error=_KEEP, attempt_id=_KEEP, base=None):
    stamp = synced_at()
    with transaction(base) as db:
        current = db.execute(
            '''SELECT receipt, protocol, error, attempt_id, pdf_status, pdf_path, pdf_error, pdf_receipt,
                      claim_token
               FROM batch_items WHERE competencia=? AND env=? AND company=?''',
            (competencia, env, company),
        ).fetchone()
        db.execute(
            '''INSERT OR REPLACE INTO batch_items(
                   competencia,env,company,selected,status,receipt,protocol,error,attempt_id,synced_at,
                   pdf_status,pdf_path,pdf_error,pdf_receipt,claim_token)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (competencia, env, company, 1 if selected else 0, status,
             (current['receipt'] if current else None) if receipt is _KEEP else receipt,
             (current['protocol'] if current else None) if protocol is _KEEP else protocol,
             (current['error'] if current else None) if error is _KEEP else error,
             (current['attempt_id'] if current else None) if attempt_id is _KEEP else attempt_id,
             stamp,
             current['pdf_status'] if current else None,
             current['pdf_path'] if current else None,
             current['pdf_error'] if current else None,
             current['pdf_receipt'] if current else None,
             current['claim_token'] if current else None),
        )
    save_stage(
        competencia, env, company, 'send', status=status,
        receipt=(current['receipt'] if current else None) if receipt is _KEEP else receipt,
        error=(current['error'] if current else None) if error is _KEEP else error,
        base=base)


def save_stage(competencia, env, company, stage, *, status, receipt=None, path=None,
               error=None, base=None):
    if stage not in STAGES:
        raise StoreError('Etapa de lote inválida')
    stamp = synced_at()
    with transaction(base) as db:
        db.execute(
            '''INSERT OR REPLACE INTO batch_stages(
                   competencia,env,company,stage,status,receipt,path,error,synced_at)
               VALUES (?,?,?,?,?,?,?,?,?)''',
            (competencia, env, company, stage, status, receipt, path, error, stamp),
        )


def batch_stage(competencia, env, company, stage, base=None):
    with connect(base) as db:
        row = db.execute(
            '''SELECT * FROM batch_stages
               WHERE competencia=? AND env=? AND company=? AND stage=?''',
            (competencia, env, company, stage),
        ).fetchone()
        return dict(row) if row else None


def batch_stages(competencia, env, company, base=None):
    with connect(base) as db:
        return [dict(row) for row in db.execute(
            '''SELECT * FROM batch_stages
               WHERE competencia=? AND env=? AND company=? ORDER BY stage''',
            (competencia, env, company),
        )]


def save_pdf_state(competencia, env, company, *, pdf_status, pdf_path=None, pdf_error=None,
                   pdf_receipt=None, base=None):
    """Update only PDF fields. Never changes the R-2099 send status."""
    stamp = synced_at()
    with transaction(base) as db:
        current = db.execute(
            '''SELECT status FROM batch_items WHERE competencia=? AND env=? AND company=?''',
            (competencia, env, company),
        ).fetchone()
        if current is None:
            raise StoreError('Item de lote inexistente para o PDF')
        db.execute(
            '''UPDATE batch_items SET pdf_status=?, pdf_path=?, pdf_error=?, pdf_receipt=?, synced_at=?
               WHERE competencia=? AND env=? AND company=?''',
            (pdf_status, pdf_path, pdf_error, pdf_receipt, stamp, competencia, env, company),
        )
    save_stage(
        competencia, env, company, 'pdf', status=pdf_status, receipt=pdf_receipt,
        path=pdf_path, error=pdf_error, base=base)


def batch_item(competencia, env, company, base=None):
    with connect(base) as db:
        row = db.execute(
            '''SELECT * FROM batch_items WHERE competencia=? AND env=? AND company=?''',
            (competencia, env, company),
        ).fetchone()
        return dict(row) if row else None


def batch_items(competencia, env, base=None):
    with connect(base) as db:
        return [dict(row) for row in db.execute(
            '''SELECT * FROM batch_items WHERE competencia=? AND env=? ORDER BY company''',
            (competencia, env),
        )]


def save_r1000_consulta(company, ini_valid, fim_valid, http, cd_retorno, base=None):
    stamp = synced_at()
    with transaction(base) as db:
        db.execute(
            '''INSERT OR REPLACE INTO r1000_consultas(
                   company,ini_valid,fim_valid,http,cd_retorno,synced_at)
               VALUES (?,?,?,?,?,?)''',
            (company, ini_valid, fim_valid, int(http), int(cd_retorno), stamp),
        )


def r1000_consultas(company, base=None):
    with connect(base) as db:
        return [dict(row) for row in db.execute(
            'SELECT * FROM r1000_consultas WHERE company=? ORDER BY ini_valid',
            (company,),
        )]


def r1000_consulta_vigente(company, competencia, base=None, now=None, ttl=None):
    from datetime import datetime
    from reinf_api.contribuinte import periodo_cobre
    from reinf_api.timeutil import sao_paulo_now, sao_paulo_tz
    ttl = R1000_CACHE_TTL_SECONDS if ttl is None else ttl
    current = now or sao_paulo_now()
    if isinstance(current, (int, float)):
        current = datetime.fromtimestamp(current, sao_paulo_tz())
    for row in r1000_consultas(company, base):
        if row['http'] != 200 or row['cd_retorno'] != 1:
            continue
        if not periodo_cobre(row['ini_valid'], row['fim_valid'], competencia):
            continue
        stamp = row.get('synced_at')
        if not stamp:
            continue
        try:
            cached = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if cached.tzinfo is None:
            cached = cached.replace(tzinfo=sao_paulo_tz())
        age = (current - cached).total_seconds()
        if age < -R1000_CACHE_SKEW_SECONDS or age > ttl:
            continue
        return row
    return None


def save_r1000_marcacao(company, ini_valid, marked_by, fim_valid=None, base=None):
    from reinf_api.identity import competencia_ok
    ini_valid = competencia_ok(ini_valid)
    if fim_valid:
        fim_valid = competencia_ok(fim_valid)
    marked_by = str(marked_by or '').strip()
    if not marked_by or len(marked_by) > 40:
        raise StoreError('Informe o perfil que marcou o R-1000 vigente')
    stamp = synced_at()
    with transaction(base) as db:
        db.execute(
            '''INSERT OR REPLACE INTO r1000_marcacoes(
                   company,ini_valid,fim_valid,marked_by,marked_at)
               VALUES (?,?,?,?,?)''',
            (company, ini_valid, fim_valid, marked_by, stamp),
        )
    return {'company': company, 'ini_valid': ini_valid, 'fim_valid': fim_valid,
            'marked_by': marked_by, 'marked_at': stamp}


def r1000_marcacoes(company, base=None):
    with connect(base) as db:
        return [dict(row) for row in db.execute(
            'SELECT * FROM r1000_marcacoes WHERE company=? ORDER BY ini_valid',
            (company,),
        )]


def r1000_marcado(company, competencia, base=None):
    from reinf_api.contribuinte import periodo_cobre
    for row in r1000_marcacoes(company, base):
        if periodo_cobre(row['ini_valid'], row['fim_valid'], competencia):
            return row
    return None


def r2099_accepted(company, competencia, base=None):
    """Latest conclusive R-2099 acceptance with a receipt, if any."""
    latest = None
    for row in attempts_for(company, competencia, base):
        if row['event_type'] == 'R-2099':
            latest = row
    if latest and latest['status'] in ('accepted', 'already_exists') and latest.get('receipt'):
        return latest
    return None
