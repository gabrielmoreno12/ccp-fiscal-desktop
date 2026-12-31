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
'''
UNCERTAIN = ('sent', 'posting', 'uncertain', 'processing', 'incomplete')
FINAL = ('accepted', 'rejected', 'partial', 'already_exists', 'superseded')
POST_REACHED = ('sent', 'posting', 'uncertain', 'processing', 'incomplete', 'accepted', 'partial', 'already_exists')
SCHEMA_VERSION = 3


class StoreError(RuntimeError):
    pass


class LeaseBusy(StoreError):
    pass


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
