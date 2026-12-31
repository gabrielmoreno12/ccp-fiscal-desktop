"""Offline EFD-Reinf tests: in-process simulator, no Receita calls, no local HTTP port."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization.pkcs12 import serialize_key_and_certificates
from cryptography.x509.oid import NameOID

import fiscal_backup as backup
from reinf_api.engine import (
    ProductionBlocked, ReinfError, recover_pending, resolve_environment, send_lote, send_r2099_sem_movimento,
)
from reinf_api.events import build_r2099_sem_movimento, build_r4010, wrap_lote
from reinf_api.identity import event_id, normalize_inscricao
from reinf_api.retorno import parse_retorno
from reinf_api.schema import SchemaError, validate_event, validate_lote_envio
from reinf_api.sign import load_a1, sign_event, verify_event
from reinf_api.simulator import LocalSimulator, _retorno
from reinf_api.transport import HttpResult, RequestsTransport, UncertainPost
from reinf_api import store
from reinf_api.timeutil import sao_paulo_tz
import requests
from unittest.mock import Mock

PASSWORD = 'test-password'
CNPJ_NUM = '00000000000191'
CNPJ_ALFA = '12ABC3450001Z9'
COMP = '2026-11'
# Homologação Produção Restrita, protocolo 2.202612.34424884.
# Os Ids abaixo correspondem ao CNPJ 51845383000130 (raiz 51845383).
# O pedido cita 15184538000130 como equivalente de regra, não desses Ids.
HOMOLOG_CNPJ = '51845383000130'
HOMOLOG_WHEN = datetime(2026, 12, 30, 20, 56, 6, tzinfo=sao_paulo_tz())
HOMOLOG_EVENT_ID = 'ID1518453830000002026123020560600001'
NAMED_CNPJ = '15184538000130'
NAMED_EVENT_ID = 'ID1151845380000002026123020560600001'
CPF_NUM = '39053344705'


def _retorno_ocorrencias(event_ident, protocolo, nr_insc, ocorrencias):
    regs = []
    for item in ocorrencias:
        regs.append(
            '<regOcorrs><tpOcorr>1</tpOcorr>'
            f'<codResp>{item["cod"]}</codResp>'
            f'<dscResp>{item["desc"]}</dscResp></regOcorrs>'
        )
    inner = (
        '<Reinf><retornoEvento><ideStatus>'
        '<cdRetorno>1</cdRetorno><descRetorno>ERRO</descRetorno>'
        + ''.join(regs) +
        '</ideStatus>'
        f'<infoRecEv><idEv>{event_ident}</idEv></infoRecEv>'
        '</retornoEvento></Reinf>'
    )
    return _retorno(
        3, 'Lote processado com ocorrencias', protocolo,
        [{'id': event_ident, 'xml': inner}], nr_insc=nr_insc,
    )


def synthetic_pfx(path, password=PASSWORD):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Synthetic Reinf')])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    data = serialize_key_and_certificates(
        b'reinf', key, cert, None, serialization.BestAvailableEncryption(password.encode('utf-8')))
    Path(path).write_bytes(data)
    return data


def rewrite_backup_db(copy, name, builder):
    path = copy / name
    path.unlink(missing_ok=True)
    for extra in copy.glob(name + '*'):
        extra.unlink()
    builder(path)
    manifest = json.loads((copy / backup.MANIFEST).read_text(encoding='utf-8'))
    digest = sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    manifest['files'][name] = digest.hexdigest()
    (copy / backup.MANIFEST).write_text(json.dumps(manifest), encoding='utf-8')


class ReinfApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, LOCALAPPDATA=self.tmp.name)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.base = Path(self.tmp.name) / 'CCP-NFSe'
        self.base.mkdir()
        self.pfx = Path(self.tmp.name) / 'synthetic.pfx'
        synthetic_pfx(self.pfx)
        self.logs = []

    def log(self, message):
        self.logs.append(str(message))

    def cfg(self, simulator, **extra):
        data = dict(cert=str(self.pfx), password=PASSWORD, cnpj=CNPJ_NUM, nr_insc=CNPJ_NUM,
                    competencia=COMP, transport=simulator, reinf_env='restrita')
        data.update(extra)
        return data

    def test_normalize_keeps_alphanumeric_cnpj(self):
        self.assertEqual(normalize_inscricao('12.ABC.345/0001-Z9'), CNPJ_ALFA)
        self.assertNotEqual(normalize_inscricao(CNPJ_ALFA), '1234500019')

    def test_event_id_cnpj_uses_eight_digit_root(self):
        self.assertEqual(
            event_id(1, HOMOLOG_CNPJ, when=HOMOLOG_WHEN, seq=1),
            HOMOLOG_EVENT_ID,
        )
        self.assertEqual(
            event_id(1, NAMED_CNPJ, when=HOMOLOG_WHEN, seq=1),
            NAMED_EVENT_ID,
        )
        self.assertNotIn(HOMOLOG_CNPJ, HOMOLOG_EVENT_ID)
        self.assertEqual(
            event_id(2, CPF_NUM, when=HOMOLOG_WHEN, seq=1),
            'ID2' + CPF_NUM.ljust(14, '0') + '2026123020560600001',
        )

    def test_r2099_event_id_uses_cnpj_root(self):
        event = build_r2099_sem_movimento(
            HOMOLOG_CNPJ, '2026-12', tp_amb=2, when=HOMOLOG_WHEN, seq=1)
        self.assertEqual(event['id'], HOMOLOG_EVENT_ID)
        self.assertIn(HOMOLOG_EVENT_ID.encode(), event['xml'])
        self.assertNotIn(HOMOLOG_CNPJ.encode(), event['id'].encode())
        named = build_r2099_sem_movimento(
            NAMED_CNPJ, '2026-12', tp_amb=2, when=HOMOLOG_WHEN, seq=1)
        self.assertEqual(named['id'], NAMED_EVENT_ID)
        cpf_event = build_r2099_sem_movimento(
            CPF_NUM, '2026-12', tp_amb=2, tp_insc=2, when=HOMOLOG_WHEN, seq=1)
        self.assertEqual(
            cpf_event['id'],
            'ID2' + CPF_NUM.ljust(14, '0') + '2026123020560600001',
        )
        self.assertIn(CPF_NUM.encode(), cpf_event['xml'])

    def test_retorno_persists_occurrence_code_and_description(self):
        ocorrencias = [
            {'cod': 'MS1010', 'desc': 'ID inválido'},
            {'cod': 'MS1007', 'desc': 'CNPJ deve ter 8 dígitos'},
        ]

        class RejectMs1010(LocalSimulator):
            def get_lote(inner, protocolo):
                inner.gets += 1
                stored = inner.lotes.get(protocolo) or {'ids': [HOMOLOG_EVENT_ID]}
                event_ident = stored['ids'][0]
                body = _retorno_ocorrencias(
                    event_ident, protocolo, CNPJ_NUM[:8], ocorrencias)
                return HttpResult(200, body, {})

        sim = RejectMs1010('success', nr_insc=CNPJ_NUM[:8])
        result = send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(result['status'], 'rejected')
        row = store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)
        stored = store.event_results(row['id'], self.base)
        self.assertEqual(len(stored), 1)
        blob = (row.get('error') or '') + ' ' + (stored[0].get('error') or '')
        self.assertIn('MS1010', blob)
        self.assertIn('ID inválido', blob)
        self.assertIn('MS1007', blob)
        self.assertIn('CNPJ deve ter 8 dígitos', blob)
        self.assertNotEqual((stored[0].get('error') or '').strip(), 'ERRO')
        parsed = parse_retorno(
            _retorno_ocorrencias(
                stored[0]['event_id'], '2.202612.1', CNPJ_NUM[:8], ocorrencias),
            validate=True,
        )
        self.assertIn('MS1010', parsed['eventos'][0]['error'])
        logs = '\n'.join(self.logs)
        self.assertNotIn('<Reinf', logs)
        self.assertNotIn('evtFechaEvPer', logs)
        self.assertNotIn('regOcorrs', logs)

    def test_xsd_accepts_alphanumeric_cnpj_after_signature(self):
        _data, key, cert = load_a1(self.pfx, PASSWORD)
        event = build_r2099_sem_movimento(CNPJ_ALFA, COMP, tp_amb=2)
        self.assertIn(b'12ABC345', event['xml'])
        self.assertNotIn(b'12345000', event['xml'])
        signed = sign_event(event['xml'], key, cert)
        verify_event(signed, cert)
        validate_event(signed, 'R-2099')
        lote = wrap_lote(1, event['nr_insc'][:8], [dict(event, xml=signed)])
        validate_lote_envio(lote)
        self.assertIn(CNPJ_ALFA[:8].encode(), lote)

    def test_sign_and_verify_with_synthetic_pfx(self):
        _data, key, cert = load_a1(self.pfx, PASSWORD)
        event = build_r2099_sem_movimento(CNPJ_NUM, COMP)
        signed = sign_event(event['xml'], key, cert)
        self.assertTrue(verify_event(signed, cert))
        self.assertIn(b'rsa-sha256', signed)
        self.assertIn(b'REC-xml-c14n-20010315', signed)

    def test_success_confirms_receipt(self):
        sim = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        result = send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(result['status'], 'accepted')
        self.assertEqual(sim.posts, 1)
        self.assertGreaterEqual(sim.gets, 1)
        self.assertTrue(result['eventos'][0]['receipt'])
        row = store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)
        self.assertEqual(row['status'], 'accepted')
        self.assertTrue(row['protocol'])
        self.assertTrue(row['payload_hash'])
        self.assertGreater(row['payload_size'], 0)
        self.assertIn('-03:00', row['synced_at'] or '') or self.assertTrue(row['synced_at'])

    def test_crash_after_post_does_not_write_again(self):
        sim = LocalSimulator('crash_after_post', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError):
            send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        row = store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)
        self.assertEqual(row['status'], 'uncertain')
        with self.assertRaises(ReinfError):
            send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        recovered = recover_pending(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        self.assertTrue(recovered)
        self.assertEqual(store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)['status'], 'uncertain')

    def test_crash_during_consult_recovers_by_get(self):
        sim = LocalSimulator('crash_during_consult', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError):
            send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        row = store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)
        self.assertEqual(row['status'], 'processing')
        self.assertTrue(row['protocol'])
        sim.mode = 'success'
        recovered = recover_pending(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        self.assertGreaterEqual(sim.gets, 2)
        self.assertEqual(recovered[-1]['status'], 'accepted')

    def test_lote_rejection(self):
        sim = LocalSimulator('reject_lote', nr_insc=CNPJ_NUM[:8])
        result = send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(result['status'], 'rejected')
        self.assertEqual(sim.posts, 1)
        self.assertEqual(store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)['status'], 'rejected')

    def test_partial_lote_confirms_each_event(self):
        sim = LocalSimulator('partial', nr_insc=CNPJ_NUM[:8])
        first = build_r2099_sem_movimento(CNPJ_NUM, COMP, seq=1)
        second = build_r2099_sem_movimento(CNPJ_NUM, COMP, seq=2)
        result = send_lote([first, second], self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(result['status'], 'partial')
        statuses = {item['event_id']: item['status'] for item in result['eventos']}
        self.assertEqual(sorted(statuses.values()), ['accepted', 'rejected'])
        self.assertEqual(sim.posts, 1)

    def test_restore_keeps_pending_uncertain(self):
        sim = LocalSimulator('crash_after_post', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError):
            send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        copy = backup.snapshot(self.base)
        (self.base / backup.REINF).unlink()
        for extra in self.base.glob(backup.REINF + '*'):
            extra.unlink()
        backup.restore(self.base, copy, backup.REINF)
        pending = store.pending(self.base)
        self.assertTrue(pending)
        self.assertIn(pending[0]['status'], store.UNCERTAIN)
        sim.posts = 0
        recover_pending(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 0)

    def test_old_backup_without_reinf_tables_still_restores(self):
        from sat_storage import sat_database
        with sat_database(self.base) as db:
            db.execute('INSERT INTO docs VALUES (?,?,?)', (CNPJ_NUM, 1, b'<nfe/>'))
            db.commit()
        copy = backup.snapshot(self.base)
        self.assertNotIn(backup.REINF, backup.verify(copy))
        backup.restore(self.base, copy, backup.SAT)
        with sat_database(self.base) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM docs').fetchone()[0], 1)

        def without_new_tables(path):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('PRAGMA user_version=0')

        with store.connect(self.base):
            pass
        copy = backup.snapshot(self.base)
        rewrite_backup_db(copy, backup.REINF, without_new_tables)
        self.assertIn(backup.REINF, backup.verify(copy))
        backup.restore(self.base, copy, backup.REINF)
        with store.connect(self.base) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({'attempts', 'event_results', 'leases'} <= tables)

    def test_production_blocked_by_default(self):
        sim = LocalSimulator('success')
        with self.assertRaises(ProductionBlocked):
            send_r2099_sem_movimento(self.cfg(sim, reinf_env='producao'), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 0)
        result = send_r2099_sem_movimento(
            self.cfg(sim, reinf_env='producao', allow_production=True), log=self.log, base=self.base)
        self.assertEqual(result['status'], 'accepted')

    def test_second_executor_same_competencia_is_refused(self):
        owner = store.acquire_lease(CNPJ_NUM[:8], COMP, owner='first', base=self.base)
        busy = []

        def other():
            try:
                store.acquire_lease(CNPJ_NUM[:8], COMP, owner='second', base=self.base)
            except store.LeaseBusy:
                busy.append(True)

        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        self.assertEqual(busy, [True])
        store.release_lease(CNPJ_NUM[:8], COMP, owner, self.base)
        sim = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        held = store.acquire_lease(CNPJ_NUM[:8], COMP, owner='holder', base=self.base)
        with self.assertRaises(store.LeaseBusy):
            send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 0)
        store.release_lease(CNPJ_NUM[:8], COMP, held, self.base)

    def test_logs_omit_secrets_and_xml(self):
        sim = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        blob = '\n'.join(self.logs)
        self.assertNotIn(PASSWORD, blob)
        self.assertNotIn('PRIVATE KEY', blob)
        self.assertNotIn('<Reinf', blob)
        self.assertNotIn('evtFechaEvPer', blob)
        from reinf_api.logging import sanitize
        self.assertEqual(sanitize('senha=' + PASSWORD + ' password'), 'mensagem omitida por segurança')
        self.assertEqual(sanitize('<Reinf><evtFechaEvPer/></Reinf>'), 'mensagem omitida por segurança')

    def test_r4010_r4020_are_not_implemented(self):
        with self.assertRaises(NotImplementedError):
            build_r4010()

    def test_attempt_is_written_before_post(self):
        seen = []

        class Probe(LocalSimulator):
            def post_lote(inner, payload):
                row = store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)
                seen.append(row['status'] if row else None)
                return super().post_lote(payload)

        sim = Probe('success', nr_insc=CNPJ_NUM[:8])
        send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(seen, ['posting'])

    def test_synced_at_uses_sao_paulo(self):
        stamp = store.synced_at()
        parsed = datetime.fromisoformat(stamp)
        self.assertIsNotNone(parsed.tzinfo)
        offset = parsed.utcoffset()
        self.assertEqual(offset, datetime.now(sao_paulo_tz()).utcoffset())
        # NTFS clock skew: two stamps a few seconds apart remain ordered by ISO text.
        later = (parsed + timedelta(seconds=2)).isoformat(timespec='seconds')
        self.assertLessEqual(stamp, later)

    def test_transport_converts_request_exception_on_post_and_get(self):
        transport = RequestsTransport.__new__(RequestsTransport)
        transport.env = 'restrita'
        transport.host = 'https://pre-reinf.receita.economia.gov.br'
        transport.timeout = (1, 1)
        transport.log = None
        transport.session = Mock()
        transport.session.post.side_effect = requests.exceptions.SSLError('ssl')
        transport.session.get.side_effect = requests.exceptions.Timeout('timeout')
        with self.assertRaises(UncertainPost):
            transport.post_lote(b'<lote/>')
        with self.assertRaises(UncertainPost):
            transport.get_lote('2.202612.1')

    def test_network_failure_on_one_pending_does_not_block_others(self):
        first, *_ = store.insert_attempt(CNPJ_NUM[:8], '2026-10', 'ID-A', 'R-2099', b'lote-a', 'restrita', base=self.base)
        second, *_ = store.insert_attempt(CNPJ_NUM[:8], '2026-12', 'ID-B', 'R-2099', b'lote-b', 'restrita', base=self.base)
        store.update_attempt(first, status='processing', protocol='P-A', base=self.base)
        store.update_attempt(second, status='processing', protocol='P-B', base=self.base)

        class BoomThenOk(LocalSimulator):
            def get_lote(inner, protocolo):
                inner.gets += 1
                if protocolo == 'P-A':
                    raise requests.exceptions.SSLError('ssl boom')
                eventos = [{'id': 'ID-B', 'xml': (
                    '<Reinf><retornoEvento><ideStatus><cdRetorno>0</cdRetorno>'
                    '<descRetorno>Sucesso</descRetorno></ideStatus>'
                    '<infoRecEv><nrRecibo>1.2.RECIBO</nrRecibo><idEv>ID-B</idEv></infoRecEv>'
                    '</retornoEvento></Reinf>')}]
                return HttpResult(200, _retorno(2, 'Lote processado', protocolo, eventos, nr_insc=CNPJ_NUM[:8]), {})

        sim = BoomThenOk('success', nr_insc=CNPJ_NUM[:8])
        recovered = recover_pending(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 0)
        statuses = {row['protocol']: row['status'] for row in store.pending(self.base)}
        self.assertEqual(store.attempts_for(CNPJ_NUM[:8], '2026-10', self.base)[-1]['status'], 'processing')
        self.assertEqual(store.attempts_for(CNPJ_NUM[:8], '2026-12', self.base)[-1]['status'], 'accepted')
        self.assertTrue(recovered)

    def test_allow_production_only_boolean_true_unlocks(self):
        for value in ('false', 'true', 1, '1'):
            with self.assertRaises(ProductionBlocked):
                resolve_environment({'reinf_env': 'producao', 'allow_production': value})
        env, tp_amb = resolve_environment({'reinf_env': 'producao', 'allow_production': True})
        self.assertEqual((env, tp_amb), ('producao', 1))

    def test_wrap_lote_rejects_dtd_and_external_entities(self):
        payload = (
            b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            b'<Reinf>&xxe;</Reinf>'
        )
        with self.assertRaises(SchemaError):
            wrap_lote(1, CNPJ_NUM[:8], [{'id': 'ID' + '0' * 34, 'xml': payload}])

    def test_consult_404_cd9_preserves_description_without_changing_status(self):
        attempt, *_ = store.insert_attempt(
            CNPJ_NUM[:8], COMP, 'ID-404', 'R-2099', b'lote', 'restrita', base=self.base)
        store.update_attempt(attempt, status='processing', protocol='MISSING', base=self.base)

        class NotFound(LocalSimulator):
            def get_lote(inner, protocolo):
                inner.gets += 1
                return HttpResult(404, _retorno(9, 'Lote nao encontrado XYZ', nr_insc=CNPJ_NUM[:8]), {})

        sim = NotFound()
        recover_pending(self.cfg(sim), log=self.log, base=self.base)
        row = store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)
        self.assertEqual(row['status'], 'processing')
        self.assertEqual(row['error'], 'Lote nao encontrado XYZ')
        self.assertEqual(sim.posts, 0)


if __name__ == '__main__':
    unittest.main()
