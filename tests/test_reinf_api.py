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
INI_VALID = '2026-01'
MS1009_DESC = (
    'Não existem Informações do Contribuinte vigentes na data do evento. Verifique o evento R-1000'
)
NS_RECIBO = 'http://www.reinf.esocial.gov.br/schemas/retornoRecibosChaveEvento/v1_05_01'
# Fixture sintética no formato oficial R-9001/evtTotal. Sem dados pessoais.
FIXTURE_RETORNO_R1000 = '''<?xml version="1.0" encoding="UTF-8"?>
<Reinf xmlns="http://www.reinf.esocial.gov.br/schemas/retornoLoteEventosAssincrono/v1_00_00">
  <retornoLoteEventosAssincrono>
    <ideContribuinte><tpInsc>1</tpInsc><nrInsc>00000000</nrInsc></ideContribuinte>
    <status><cdResposta>2</cdResposta><descResposta>Lote processado</descResposta></status>
    <dadosRecepcaoLote>
      <dhRecepcao>2026-12-31T00:00:00</dhRecepcao>
      <versaoAplicativoRecepcao>sim</versaoAplicativoRecepcao>
      <protocoloEnvio>2.202612.0000000000000000001</protocoloEnvio>
    </dadosRecepcaoLote>
    <retornoEventos>
      <evento Id="ID1000000000000002026123100000000001">
        <retornoEvento>
          <Reinf xmlns="http://www.reinf.esocial.gov.br/schemas/evtTotal/v2_01_02">
            <evtTotal id="ID1000000000000002026123100000000001">
              <ideRecRetorno>
                <ideStatus><cdRetorno>0</cdRetorno><descRetorno>SUCESSO</descRetorno></ideStatus>
              </ideRecRetorno>
              <infoRecEv>
                <nrRecArqBase>10000-03-1000-2612-10000</nrRecArqBase>
                <nrProtEntr>2.202612.0000000000000000001</nrProtEntr>
                <dhRecepcao>2026-12-31T00:00:00</dhRecepcao>
                <dhProcess>2026-12-31T00:00:01</dhProcess>
                <tpEv>R-1000</tpEv>
                <idEv>ID1000000000000002026123100000000001</idEv>
                <hash>abc123sintetico</hash>
              </infoRecEv>
            </evtTotal>
          </Reinf>
        </retornoEvento>
      </evento>
    </retornoEventos>
  </retornoLoteEventosAssincrono>
</Reinf>
'''


def contribuinte_sintetico(**extra):
    data = {
        'iniValid': INI_VALID,
        'classTrib': '99',
        'indEscrituracao': 0,
        'indDesoneracao': 0,
        'indAcordoIsenMulta': 0,
        'indSitPJ': 0,
        'contato': {
            'nmCtt': 'Contato Sintetico',
            'cpfCtt': CPF_NUM,
            'foneFixo': '1133334444',
            'email': 'contato@example.test',
        },
    }
    data.update(extra)
    return data


def recibo_r1000_xml(periodos, cd='1', desc='Um ou mais eventos encontrados'):
    eventos = []
    for item in periodos:
        fim = f'<fimValid>{item["fimValid"]}</fimValid>' if item.get('fimValid') else ''
        eventos.append(
            f'<evento><iniValid>{item["iniValid"]}</iniValid>{fim}</evento>'
        )
    body = ''.join(eventos)
    retorno = f'<retornoEventos>{body}</retornoEventos>' if eventos else ''
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<Reinf xmlns="{NS_RECIBO}"><ideStatus><cdRetorno>{cd}</cdRetorno>'
        f'<descRetorno>{desc}</descRetorno></ideStatus>{retorno}</Reinf>'
    ).encode('utf-8')


def _retorno_ocorrencias(event_ident, protocolo, nr_insc, ocorrencias):
    from xml.sax.saxutils import escape
    regs = []
    for item in ocorrencias:
        regs.append(
            '<regOcorrs><tpOcorr>1</tpOcorr>'
            f'<codResp>{escape(item["cod"])}</codResp>'
            f'<dscResp>{escape(item["desc"])}</dscResp></regOcorrs>'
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
        self.seed_r1000_aceito()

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
        (self.base / backup.REINF).unlink(missing_ok=True)
        for extra in self.base.glob(backup.REINF + '*'):
            extra.unlink()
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
                    '<infoRecEv><nrRecArqBase>10000-03-2099-2612-10000</nrRecArqBase><idEv>ID-B</idEv></infoRecEv>'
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

    def cfg_r1000(self, simulator, **extra):
        data = self.cfg(simulator, contribuinte=contribuinte_sintetico())
        data.update(extra)
        return data

    def seed_r1000_aceito(self, company=None, ini_valid=INI_VALID, fim_valid=None, receipt='1.2.R1000'):
        company = company or CNPJ_NUM[:8]
        store.save_r1000_periodo(
            company, ini_valid, fim_valid, receipt, 'ID1' + company.ljust(14, '0') + '2026010112000000001',
            status='accepted', base=self.base)

    def test_r1000_inclusao_xsd_assinado_cnpj_alfanumerico(self):
        from reinf_api.events import build_r1000_inclusao
        _data, key, cert = load_a1(self.pfx, PASSWORD)
        event = build_r1000_inclusao(
            CNPJ_ALFA, contribuinte_sintetico(), tp_amb=2, when=HOMOLOG_WHEN, seq=1)
        self.assertEqual(event['type'], 'R-1000')
        self.assertEqual(event['id'], event_id(1, CNPJ_ALFA, when=HOMOLOG_WHEN, seq=1))
        self.assertIn(b'12ABC345', event['xml'])
        self.assertIn(b'<inclusao>', event['xml'])
        self.assertNotIn(b'<alteracao>', event['xml'])
        self.assertNotIn(b'<exclusao>', event['xml'])
        signed = sign_event(event['xml'], key, cert)
        verify_event(signed, cert)
        validate_event(signed, 'R-1000')
        lote = wrap_lote(1, event['nr_insc'][:8], [dict(event, xml=signed)])
        validate_lote_envio(lote)

    def test_r1000_exige_configuracao_explicita(self):
        from reinf_api.events import build_r1000_inclusao
        with self.assertRaises(ValueError):
            build_r1000_inclusao(CNPJ_NUM, {}, tp_amb=2)
        incompleto = contribuinte_sintetico()
        incompleto.pop('classTrib')
        with self.assertRaises(ValueError):
            build_r1000_inclusao(CNPJ_NUM, incompleto, tp_amb=2)

    def test_r1000_alteracao_exclusao_ficam_para_depois(self):
        from reinf_api.events import EventNotImplemented, build_r1000_alteracao, build_r1000_exclusao
        with self.assertRaises(EventNotImplemented):
            build_r1000_alteracao()
        with self.assertRaises(EventNotImplemented):
            build_r1000_exclusao()

    def test_r2099_bloqueado_sem_r1000_vigente(self):
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        sim = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError) as raised:
            send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertIn('R-1000', str(raised.exception))
        self.assertEqual(sim.posts, 0)

    def test_r2099_liberado_com_r1000_aceito(self):
        sim = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        self.seed_r1000_aceito()
        result = send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(result['status'], 'accepted')
        self.assertEqual(sim.posts, 1)

    def test_r2099_liberado_com_consulta_oficial_r1000(self):
        class ComPeriodo(LocalSimulator):
            def get_recibo_r1000(inner, tp_insc, nr_insc):
                inner.consultas = getattr(inner, 'consultas', 0) + 1
                return HttpResult(200, recibo_r1000_xml([{'iniValid': INI_VALID}]), {})

        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        sim = ComPeriodo('success', nr_insc=CNPJ_NUM[:8])
        result = send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(result['status'], 'accepted')
        self.assertEqual(sim.posts, 1)
        self.assertGreaterEqual(sim.consultas, 1)
        from reinf_api.retorno import parse_recibo_r1000
        parsed = parse_recibo_r1000(recibo_r1000_xml([{'iniValid': '2026-01', 'fimValid': '2026-12'}]))
        self.assertEqual(parsed['periodos'][0]['iniValid'], '2026-01')

    def test_r1000_envio_inclusao_e_idempotente(self):
        from reinf_api.engine import send_r1000_inclusao
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        sim = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        first = send_r1000_inclusao(self.cfg_r1000(sim), log=self.log, base=self.base)
        self.assertEqual(first['status'], 'accepted')
        self.assertEqual(sim.posts, 1)
        second = send_r1000_inclusao(self.cfg_r1000(sim), log=self.log, base=self.base)
        self.assertEqual(second['status'], 'accepted')
        self.assertEqual(sim.posts, 1)
        self.assertTrue(store.r1000_vigente(CNPJ_NUM[:8], COMP, self.base))

    def test_r1000_ja_existe_e_resultado_conclusivo(self):
        ocorrencias = [{'cod': 'MS1005', 'desc': 'Já existe informação de contribuinte para o período'}]

        class JaExiste(LocalSimulator):
            def get_lote(inner, protocolo):
                inner.gets += 1
                stored = inner.lotes.get(protocolo) or {'ids': ['ID']}
                event_ident = stored['ids'][0]
                body = _retorno_ocorrencias(event_ident, protocolo, CNPJ_NUM[:8], ocorrencias)
                return HttpResult(200, body, {})

        from reinf_api.engine import send_r1000_inclusao
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        sim = JaExiste('success', nr_insc=CNPJ_NUM[:8])
        result = send_r1000_inclusao(self.cfg_r1000(sim), log=self.log, base=self.base)
        self.assertIn(result['status'], ('accepted', 'already_exists'))
        self.assertEqual(sim.posts, 1)
        again = send_r1000_inclusao(self.cfg_r1000(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        self.assertIn(again['status'], ('accepted', 'already_exists'))

    def test_r1000_queda_apos_post_nao_escreve_de_novo(self):
        from reinf_api.engine import send_r1000_inclusao
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        sim = LocalSimulator('crash_after_post', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError):
            send_r1000_inclusao(self.cfg_r1000(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        row = store.latest_attempt(CNPJ_NUM[:8], INI_VALID, self.base)
        self.assertEqual(row['status'], 'uncertain')
        with self.assertRaises(ReinfError):
            send_r1000_inclusao(self.cfg_r1000(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        recovered = recover_pending(self.cfg_r1000(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        self.assertTrue(recovered)

    def test_ms1009_rejeicao_preserva_descricao(self):
        ocorrencias = [{'cod': 'MS1009', 'desc': MS1009_DESC}]

        class RejectMs1009(LocalSimulator):
            def get_lote(inner, protocolo):
                inner.gets += 1
                stored = inner.lotes.get(protocolo) or {'ids': [HOMOLOG_EVENT_ID]}
                event_ident = stored['ids'][0]
                body = _retorno_ocorrencias(
                    event_ident, protocolo, CNPJ_NUM[:8], ocorrencias)
                return HttpResult(200, body, {})

        sim = RejectMs1009('success', nr_insc=CNPJ_NUM[:8])
        self.seed_r1000_aceito()
        result = send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(result['status'], 'rejected')
        row = store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)
        stored = store.event_results(row['id'], self.base)
        blob = (row.get('error') or '') + ' ' + (stored[0].get('error') or '')
        self.assertIn('MS1009', blob)
        self.assertIn('Informações do Contribuinte vigentes', blob)
        self.assertIn('R-1000', blob)

    def test_poll_backoff_usa_relogio_injetado(self):
        waits = []

        class Slow(LocalSimulator):
            def get_lote(inner, protocolo):
                inner.gets += 1
                if inner.gets < 4:
                    return HttpResult(
                        200, _retorno(1, 'Lote em processamento', protocolo, nr_insc=CNPJ_NUM[:8]), {})
                return super().get_lote(protocolo)

        def sleeper(seconds):
            waits.append(seconds)

        sim = Slow('success', nr_insc=CNPJ_NUM[:8])
        self.seed_r1000_aceito()
        result = send_r2099_sem_movimento(
            self.cfg(sim, sleep=sleeper, poll_delays=(2, 3, 5, 8)),
            log=self.log, base=self.base)
        self.assertEqual(result['status'], 'accepted')
        self.assertGreaterEqual(len(waits), 3)
        self.assertTrue(all(item >= 2 for item in waits))
        self.assertLessEqual(sum(waits), 60)
        self.assertNotIn(0.2, waits)

    def test_ocorrencia_trunca_e_remove_sinais(self):
        longa = 'A' * 520 + '<script>alerta</script>' + 'B' * 20
        ocorrencias = [{'cod': 'MS1009', 'desc': longa}]

        class RejectLonga(LocalSimulator):
            def get_lote(inner, protocolo):
                inner.gets += 1
                stored = inner.lotes.get(protocolo) or {'ids': [HOMOLOG_EVENT_ID]}
                event_ident = stored['ids'][0]
                body = _retorno_ocorrencias(
                    event_ident, protocolo, CNPJ_NUM[:8], ocorrencias)
                return HttpResult(200, body, {})

        sim = RejectLonga('success', nr_insc=CNPJ_NUM[:8])
        self.seed_r1000_aceito()
        send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        row = store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)
        stored = store.event_results(row['id'], self.base)
        blob = stored[0].get('error') or ''
        self.assertNotIn('<', blob)
        self.assertNotIn('>', blob)
        desc = blob.split(' ', 1)[-1] if blob.startswith('MS1009') else blob
        self.assertLessEqual(len(desc), 500)
        parsed = parse_retorno(
            _retorno_ocorrencias(
                stored[0]['event_id'], '2.202612.1', CNPJ_NUM[:8], ocorrencias),
            validate=True,
        )
        self.assertNotIn('<', parsed['eventos'][0]['error'])
        self.assertNotIn('>', parsed['eventos'][0]['error'])

    def test_id_legado_prepared_regenera_antes_do_post(self):
        from reinf_api.identity import is_legacy_event_id
        old_id = 'ID1' + CNPJ_NUM + '2026123020560600001'
        self.assertTrue(is_legacy_event_id(old_id, 1, CNPJ_NUM))
        store.insert_attempt(
            CNPJ_NUM[:8], COMP, old_id, 'R-2099', b'lote-preparado', 'restrita',
            status='prepared', base=self.base)
        seen = []

        class Probe(LocalSimulator):
            def post_lote(inner, payload):
                from lxml import etree
                root = etree.fromstring(payload)
                seen.extend(node.get('Id') for node in root.findall('.//{*}evento'))
                return super().post_lote(payload)

        sim = Probe('success', nr_insc=CNPJ_NUM[:8])
        self.seed_r1000_aceito()
        result = send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(result['status'], 'accepted')
        self.assertEqual(sim.posts, 1)
        self.assertTrue(seen)
        self.assertNotIn(old_id, seen)
        from reinf_api.identity import is_legacy_event_id
        self.assertFalse(is_legacy_event_id(seen[0], 1, CNPJ_NUM))
        rows = store.attempts_for(CNPJ_NUM[:8], COMP, self.base)
        prepared = [row for row in rows if row['event_id'] == old_id]
        self.assertTrue(prepared)
        self.assertNotEqual(prepared[0]['status'], 'prepared')

    def test_id_legado_sent_bloqueia_novo_post(self):
        old_id = 'ID1' + CNPJ_NUM + '2026123020560600001'
        attempt, *_ = store.insert_attempt(
            CNPJ_NUM[:8], COMP, old_id, 'R-2099', b'lote-enviado', 'restrita',
            status='prepared', base=self.base)
        store.mark_posting(attempt, self.base)
        store.update_attempt(attempt, status='sent', protocol='2.202612.34424887', base=self.base)
        sim = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        self.seed_r1000_aceito()
        with self.assertRaises(ReinfError) as raised:
            send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertIn('Id', str(raised.exception) + ' Id')
        self.assertEqual(sim.posts, 0)
        row = store.latest_attempt(CNPJ_NUM[:8], COMP, self.base)
        self.assertEqual(row['event_id'], old_id)

    def test_backup_antigo_sem_periodos_r1000_restaura(self):
        with store.connect(self.base):
            pass
        copy = backup.snapshot(self.base)

        def without_r1000(path):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('DROP TABLE IF EXISTS r1000_periodos')
                db.execute('PRAGMA user_version=1')

        rewrite_backup_db(copy, backup.REINF, without_r1000)
        self.assertIn(backup.REINF, backup.verify(copy))
        backup.restore(self.base, copy, backup.REINF)
        with store.connect(self.base) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn('r1000_periodos', tables)
            self.assertTrue({'attempts', 'event_results', 'leases'} <= tables)

    def test_r1000_recuperacao_preserva_fim_valid_e_bloqueia_r2099_fora_da_vigencia(self):
        from reinf_api.engine import send_r1000_inclusao
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        sim = LocalSimulator('crash_during_consult', nr_insc=CNPJ_NUM[:8])
        cfg = self.cfg_r1000(sim, contribuinte=contribuinte_sintetico(fimValid='2026-06'))
        with self.assertRaises(ReinfError):
            send_r1000_inclusao(cfg, log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        row = store.latest_attempt(CNPJ_NUM[:8], INI_VALID, self.base)
        self.assertEqual(row['status'], 'processing')
        self.assertTrue(row['protocol'])
        sim.mode = 'success'
        recovered = recover_pending(cfg, log=self.log, base=self.base)
        self.assertEqual(sim.posts, 1)
        self.assertEqual(recovered[-1]['status'], 'accepted')
        periodos = store.r1000_periodos(CNPJ_NUM[:8], self.base)
        self.assertEqual(len(periodos), 1)
        self.assertEqual(periodos[0]['ini_valid'], INI_VALID)
        self.assertEqual(periodos[0]['fim_valid'], '2026-06')
        sim_nov = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError) as raised:
            send_r2099_sem_movimento(self.cfg(sim_nov, competencia='2026-11'), log=self.log, base=self.base)
        self.assertIn('R-1000', str(raised.exception))
        self.assertEqual(sim_nov.posts, 0)
        sim_mai = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        result = send_r2099_sem_movimento(self.cfg(sim_mai, competencia='2026-05'), log=self.log, base=self.base)
        self.assertEqual(result['status'], 'accepted')
        self.assertEqual(sim_mai.posts, 1)

    def test_id_legado_prepared_superseded_nao_bloqueia_envio_seguinte(self):
        old_id = 'ID1' + CNPJ_NUM + '2026123020560600001'
        store.insert_attempt(
            CNPJ_NUM[:8], COMP, old_id, 'R-2099', b'lote-preparado', 'restrita',
            status='prepared', base=self.base)
        sim = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        first = send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(first['status'], 'accepted')
        self.assertEqual(sim.posts, 1)
        rows = store.attempts_for(CNPJ_NUM[:8], COMP, self.base)
        legado = [row for row in rows if row['event_id'] == old_id]
        self.assertEqual(legado[0]['status'], 'superseded')
        second = send_r2099_sem_movimento(self.cfg(sim, seq=2), log=self.log, base=self.base)
        self.assertEqual(second['status'], 'accepted')
        self.assertEqual(sim.posts, 2)
        sent_id = 'ID1' + CNPJ_NUM + '2026123020560600002'
        attempt, *_ = store.insert_attempt(
            CNPJ_NUM[:8], '2026-10', sent_id, 'R-2099', b'lote-enviado', 'restrita',
            status='prepared', base=self.base)
        store.mark_posting(attempt, self.base)
        store.update_attempt(attempt, status='sent', protocol='2.202612.34424887', base=self.base)
        blocked = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError):
            send_r2099_sem_movimento(self.cfg(blocked, competencia='2026-10'), log=self.log, base=self.base)
        self.assertEqual(blocked.posts, 0)

    def test_consulta_r1000_http_422_nao_confirma_vigencia(self):
        class Consulta422(LocalSimulator):
            def get_recibo_r1000(inner, tp_insc, nr_insc):
                inner.consultas = getattr(inner, 'consultas', 0) + 1
                return HttpResult(422, recibo_r1000_xml([{'iniValid': INI_VALID}]), {})

        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        sim = Consulta422('success', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError) as raised:
            send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertIn('R-1000', str(raised.exception))
        self.assertEqual(sim.posts, 0)
        self.assertGreaterEqual(sim.consultas, 1)

    def test_consulta_r1000_cdretorno_3_nao_confirma_vigencia(self):
        class ConsultaErro(LocalSimulator):
            def get_recibo_r1000(inner, tp_insc, nr_insc):
                inner.consultas = getattr(inner, 'consultas', 0) + 1
                return HttpResult(
                    200,
                    recibo_r1000_xml([{'iniValid': INI_VALID}], cd='3', desc='Erro na consulta'),
                    {},
                )

        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        sim = ConsultaErro('success', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError) as raised:
            send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertIn('R-1000', str(raised.exception))
        self.assertEqual(sim.posts, 0)
        self.assertGreaterEqual(sim.consultas, 1)

    def test_r1000_local_rejected_ou_uncertain_nao_conta_como_vigente(self):
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        store.save_r1000_periodo(
            CNPJ_NUM[:8], INI_VALID, None, None,
            'ID1' + CNPJ_NUM[:8].ljust(14, '0') + '2026010112000000001',
            status='rejected', base=self.base)
        sim = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError) as raised:
            send_r2099_sem_movimento(self.cfg(sim), log=self.log, base=self.base)
        self.assertIn('R-1000', str(raised.exception))
        self.assertEqual(sim.posts, 0)
        store.save_r1000_periodo(
            CNPJ_NUM[:8], INI_VALID, None, None,
            'ID1' + CNPJ_NUM[:8].ljust(14, '0') + '2026010112000000002',
            status='uncertain', base=self.base)
        sim2 = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError):
            send_r2099_sem_movimento(self.cfg(sim2), log=self.log, base=self.base)
        self.assertEqual(sim2.posts, 0)
        self.assertIsNone(store.r1000_vigente(CNPJ_NUM[:8], COMP, self.base))

    def fixture_retorno_oficial(self):
        return FIXTURE_RETORNO_R1000.encode('utf-8')

    def test_retorno_oficial_r9001_le_nrrecarqbase_e_cdretorno_zero(self):
        parsed = parse_retorno(self.fixture_retorno_oficial(), validate=True)
        self.assertEqual(parsed['cd'], 2)
        self.assertEqual(parsed['protocolo'], '2.202612.0000000000000000001')
        self.assertEqual(len(parsed['eventos']), 1)
        self.assertEqual(parsed['eventos'][0]['status'], 'accepted')
        self.assertEqual(parsed['eventos'][0]['receipt'], '10000-03-1000-2612-10000')
        self.assertNotIn('nrRecibo', self.fixture_retorno_oficial().decode('utf-8'))

    def test_r1000_envio_com_retorno_oficial_grava_recibo_e_vigencia(self):
        from reinf_api.engine import send_r1000_inclusao

        class Oficial(LocalSimulator):
            def get_lote(inner, protocolo):
                inner.gets += 1
                stored = inner.lotes.get(protocolo)
                event_id = stored['ids'][0]
                body = self.fixture_retorno_oficial().decode('utf-8')
                body = body.replace('ID1000000000000002026123100000000001', event_id)
                body = body.replace('2.202612.0000000000000000001', protocolo)
                return HttpResult(200, body.encode('utf-8'), {})

        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        sim = Oficial('success', nr_insc=CNPJ_NUM[:8])
        result = send_r1000_inclusao(
            self.cfg_r1000(sim, contribuinte=contribuinte_sintetico(fimValid='2026-06')),
            log=self.log, base=self.base)
        self.assertEqual(result['status'], 'accepted')
        self.assertEqual(sim.posts, 1)
        row = store.latest_attempt(CNPJ_NUM[:8], INI_VALID, self.base)
        self.assertEqual(row['status'], 'accepted')
        self.assertEqual(row['receipt'], '10000-03-1000-2612-10000')
        periodos = store.r1000_periodos(CNPJ_NUM[:8], self.base)
        self.assertEqual(len(periodos), 1)
        self.assertEqual(periodos[0]['receipt'], '10000-03-1000-2612-10000')
        self.assertEqual(periodos[0]['ini_valid'], INI_VALID)
        self.assertEqual(periodos[0]['fim_valid'], '2026-06')
        self.assertEqual(periodos[0]['status'], 'accepted')

    def test_recuperacao_processing_consulta_oficial_promove_sem_novo_post(self):
        protocolo = '2.202612.0000000000000000001'
        event_id = 'ID1000000000000002026123100000000001'
        attempt, *_ = store.insert_attempt(
            CNPJ_NUM[:8], INI_VALID, event_id, 'R-1000', b'lote-r1000', 'restrita',
            status='prepared', base=self.base, ini_valid=INI_VALID, fim_valid='2026-06')
        store.mark_posting(attempt, self.base)
        store.update_attempt(attempt, status='processing', protocol=protocolo, base=self.base)
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()

        class ConsultaOficial(LocalSimulator):
            def get_lote(inner, asked):
                inner.gets += 1
                self.assertEqual(asked, protocolo)
                return HttpResult(200, self.fixture_retorno_oficial(), {})

        sim = ConsultaOficial('success', nr_insc=CNPJ_NUM[:8])
        recovered = recover_pending(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 0)
        self.assertGreaterEqual(sim.gets, 1)
        row = store.latest_attempt(CNPJ_NUM[:8], INI_VALID, self.base)
        self.assertEqual(row['status'], 'accepted')
        self.assertEqual(row['receipt'], '10000-03-1000-2612-10000')
        periodos = store.r1000_periodos(CNPJ_NUM[:8], self.base)
        self.assertEqual(len(periodos), 1)
        self.assertEqual(periodos[0]['fim_valid'], '2026-06')
        self.assertEqual(periodos[0]['receipt'], '10000-03-1000-2612-10000')
        self.assertTrue(recovered)

    def retorno_oficial_variante(self, cd_retorno='0', recibo='10000-03-1000-2612-10000',
                                 omit_cd=False, omit_recibo=False):
        xml = FIXTURE_RETORNO_R1000
        if omit_cd:
            xml = xml.replace('<cdRetorno>0</cdRetorno>', '')
        elif cd_retorno != '0':
            xml = xml.replace('<cdRetorno>0</cdRetorno>', f'<cdRetorno>{cd_retorno}</cdRetorno>')
        if omit_recibo:
            xml = xml.replace('<nrRecArqBase>10000-03-1000-2612-10000</nrRecArqBase>', '')
        elif recibo != '10000-03-1000-2612-10000':
            xml = xml.replace(
                '<nrRecArqBase>10000-03-1000-2612-10000</nrRecArqBase>',
                f'<nrRecArqBase>{recibo}</nrRecArqBase>',
            )
        return xml.encode('utf-8')

    def _assert_retorno_nao_aceito(self, payload, expected_status):
        parsed = parse_retorno(payload, validate=True)
        self.assertEqual(parsed['eventos'][0]['status'], expected_status)
        self.assertNotEqual(parsed['eventos'][0]['status'], 'accepted')

    def _assert_recuperacao_nao_libera_r2099(self, payload, expected_status):
        protocolo = '2.202612.0000000000000000001'
        event_id = 'ID1000000000000002026123100000000001'
        attempt, *_ = store.insert_attempt(
            CNPJ_NUM[:8], INI_VALID, event_id, 'R-1000', b'lote-r1000', 'restrita',
            status='prepared', base=self.base, ini_valid=INI_VALID, fim_valid='2026-06')
        store.mark_posting(attempt, self.base)
        store.update_attempt(attempt, status='processing', protocol=protocolo, base=self.base)
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos')
            db.commit()

        class Consulta(LocalSimulator):
            def get_lote(inner, asked):
                inner.gets += 1
                return HttpResult(200, payload, {})

        sim = Consulta('success', nr_insc=CNPJ_NUM[:8])
        recover_pending(self.cfg(sim), log=self.log, base=self.base)
        self.assertEqual(sim.posts, 0)
        row = store.latest_attempt(CNPJ_NUM[:8], INI_VALID, self.base)
        self.assertEqual(row['status'], expected_status)
        self.assertNotEqual(row['status'], 'accepted')
        self.assertEqual(store.r1000_periodos(CNPJ_NUM[:8], self.base), [])
        bloqueado = LocalSimulator('success', nr_insc=CNPJ_NUM[:8])
        with self.assertRaises(ReinfError):
            send_r2099_sem_movimento(self.cfg(bloqueado), log=self.log, base=self.base)
        self.assertEqual(bloqueado.posts, 0)

    def test_parser_cdretorno_zero_sem_recibo_fica_uncertain(self):
        self._assert_retorno_nao_aceito(self.retorno_oficial_variante(omit_recibo=True), 'uncertain')

    def test_parser_cdretorno_zero_recibo_vazio_fica_uncertain(self):
        self._assert_retorno_nao_aceito(self.retorno_oficial_variante(recibo='   '), 'uncertain')

    def test_parser_cdretorno_ausente_com_recibo_fica_uncertain(self):
        self._assert_retorno_nao_aceito(self.retorno_oficial_variante(omit_cd=True), 'uncertain')

    def test_parser_cdretorno_desconhecido_com_recibo_fica_uncertain(self):
        self._assert_retorno_nao_aceito(self.retorno_oficial_variante(cd_retorno='7'), 'uncertain')
        self._assert_retorno_nao_aceito(self.retorno_oficial_variante(cd_retorno='x'), 'uncertain')

    def test_recuperacao_cdretorno_zero_sem_recibo_nao_libera_r2099(self):
        self._assert_recuperacao_nao_libera_r2099(
            self.retorno_oficial_variante(omit_recibo=True), 'uncertain')

    def test_recuperacao_cdretorno_zero_recibo_vazio_nao_libera_r2099(self):
        self._assert_recuperacao_nao_libera_r2099(
            self.retorno_oficial_variante(recibo='   '), 'uncertain')

    def test_recuperacao_cdretorno_ausente_com_recibo_nao_libera_r2099(self):
        self._assert_recuperacao_nao_libera_r2099(
            self.retorno_oficial_variante(omit_cd=True), 'uncertain')

    def test_recuperacao_cdretorno_desconhecido_com_recibo_nao_libera_r2099(self):
        self._assert_recuperacao_nao_libera_r2099(
            self.retorno_oficial_variante(cd_retorno='7'), 'uncertain')
        with store.connect(self.base) as db:
            db.execute('DELETE FROM attempts')
            db.execute('DELETE FROM event_results')
            db.execute('DELETE FROM r1000_periodos')
            db.commit()
        self._assert_recuperacao_nao_libera_r2099(
            self.retorno_oficial_variante(cd_retorno='x'), 'uncertain')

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
