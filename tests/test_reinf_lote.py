"""FEAT-007 batch R-2099 and official PDF phase. In-process simulator only."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization.pkcs12 import serialize_key_and_certificates
from cryptography.x509.oid import NameOID

import registry
from reinf_api.events import wrap_lote
from reinf_api.lote import execute_batch, resume_pdf_only
from reinf_api.pdf import (
    DEFAULT_NAME, PDF_DISABLED_MSG, download_company_pdf, pdf_filename, receipts_match,
)
from reinf_api.simulator import LocalSimulator, _retorno
from reinf_api.transport import HttpResult
from reinf_api import store
from tests.test_reinf_api import (
    COMP, CNPJ_NUM, INI_VALID, PASSWORD, recibo_r1000_xml, synthetic_pfx,
)

CNPJ_B = '11222333000181'
CNPJ_C = '04252011000110'
MINI_PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'


class FarmSimulator:
    """Routes lote traffic by contributor root. Never opens a local HTTP port."""

    def __init__(self):
        self.by_root = {}
        self.posts = 0
        self.gets = 0
        self.consultas = 0
        self.consultas_fechamento = 0
        self.fail_roots = set()
        self.reject_roots = {}
        self.missing_r1000 = set()
        self.r1000 = {}

    def _sim(self, root):
        if root not in self.by_root:
            sim = LocalSimulator('success', nr_insc=root)
            sim.r1000_periodos = self.r1000.get(root, [{'iniValid': INI_VALID}])
            self.by_root[root] = sim
        return self.by_root[root]

    def _root_from_lote(self, payload):
        from lxml import etree
        root = etree.fromstring(payload)
        node = root.find('.//{*}ideContribuinte/{*}nrInsc')
        return (node.text or '')[:8]

    def post_lote(self, payload):
        self.posts += 1
        root = self._root_from_lote(payload)
        if root in self.fail_roots:
            from reinf_api.transport import UncertainPost
            raise UncertainPost('queda simulada')
        if root in self.reject_roots:
            sim = self._sim(root)
            sim.posts += 1
            sim.seq += 1
            protocolo = f'2.202612.{sim.seq:019d}'
            from lxml import etree
            ids = [node.get('Id') for node in etree.fromstring(payload).findall('.//{*}evento')]
            sim.lotes[protocolo] = {'ids': ids, 'payload_sha': payload, 'protocolo': protocolo}
            return HttpResult(201, _retorno(1, 'Lote em processamento', protocolo, nr_insc=root), {})
        result = self._sim(root).post_lote(payload)
        return result

    def get_lote(self, protocolo):
        self.gets += 1
        for root, sim in self.by_root.items():
            if protocolo in sim.lotes:
                if root in self.reject_roots:
                    stored = sim.lotes[protocolo]
                    ocorr = self.reject_roots[root]
                    from tests.test_reinf_api import _retorno_ocorrencias
                    body = _retorno_ocorrencias(stored['ids'][0], protocolo, root, ocorr)
                    return HttpResult(200, body, {})
                return sim.get_lote(protocolo)
        return HttpResult(404, _retorno(9, 'Lote nao encontrado'), {})

    def consult_fechamento(self, nr_insc, competencia):
        self.consultas_fechamento += 1
        root = str(nr_insc)[:8]
        sim = self.by_root.get(root)
        if not sim or not sim.lotes:
            return {'found': False}
        protocolo = next(iter(sim.lotes))
        parsed = sim.get_lote(protocolo)
        from reinf_api.retorno import parse_retorno
        body = parse_retorno(parsed.content, validate=False)
        eventos = body.get('eventos') or []
        receipt = eventos[0].get('receipt') if eventos else None
        return {'found': True, 'protocolo': protocolo, 'receipt': receipt, 'parsed': body}

    def get_recibo_r1000(self, tp_insc, nr_insc):
        self.consultas += 1
        root = str(nr_insc)[:8]
        if root in self.missing_r1000:
            return LocalSimulator('success', nr_insc=root).get_recibo_r1000(tp_insc, nr_insc)
        sim = self._sim(root)
        sim.r1000_periodos = self.r1000.get(root, [{'iniValid': INI_VALID}])
        return sim.get_recibo_r1000(tp_insc, nr_insc)


class FakeBridge:
    def __init__(self, recibo=None, pdf=MINI_PDF, fail=False, support=True):
        self.recibo = recibo
        self.pdf = pdf
        self.fail = fail
        self.support = support
        self.calls = 0

    version = '0.13.0'

    def supports_reinf_pdf(self):
        return self.support

    def fetch_reinf_pdf(self, request):
        self.calls += 1
        if self.fail:
            raise RuntimeError('bridge-down')
        return {'recibo': self.recibo if self.recibo is not None else request['recibo'], 'pdf': self.pdf}


class ReinfLoteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, LOCALAPPDATA=self.tmp.name)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.base = Path(self.tmp.name) / 'CCP-NFSe'
        self.base.mkdir()
        self.out = Path(self.tmp.name) / 'docs'
        self.out.mkdir()
        self.pfx = Path(self.tmp.name) / 'synthetic.pfx'
        synthetic_pfx(self.pfx)
        self.registry_path = self.base / 'empresas.json'
        registry.save(self.registry_path, [
            {'code': '1', 'alias': 'Alpha', 'cnpj': CNPJ_NUM},
            {'code': '2', 'alias': 'Beta', 'cnpj': CNPJ_B},
            {'code': '3', 'alias': 'Gama', 'cnpj': CNPJ_C},
        ])
        self.companies = [
            {'code': '1', 'alias': 'Alpha', 'cnpj': CNPJ_NUM},
            {'code': '2', 'alias': 'Beta', 'cnpj': CNPJ_B},
            {'code': '3', 'alias': 'Gama', 'cnpj': CNPJ_C},
        ]
        for cnpj in (CNPJ_NUM, CNPJ_B, CNPJ_C):
            store.save_r1000_periodo(
                cnpj[:8], INI_VALID, None, '10000-03-1000-2612-10000',
                'ID1' + cnpj[:8].ljust(14, '0') + '2026010112000000001',
                status='accepted', base=self.base)
        self.logs = []

    def cfg(self, farm, **extra):
        data = dict(
            cert=str(self.pfx), password=PASSWORD, competencia=COMP,
            transport=farm, reinf_env='restrita', out=str(self.out),
            folders=registry.folder_map(registry.load(self.registry_path)),
            reinf_pdf_bridge=False, poll_delays=(0,), poll_budget=1, sleep=lambda _s: None,
        )
        data.update(extra)
        return data

    def log(self, message):
        self.logs.append(str(message))

    def test_lote_envia_selecionadas_e_grava_recibo(self):
        farm = FarmSimulator()
        results = execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM, CNPJ_B],
                                log=self.log, base=self.base)
        accepted = [row for row in results if row and row.get('status') == 'accepted']
        self.assertEqual(len(accepted), 2)
        self.assertTrue(all(row.get('receipt') for row in accepted))
        skipped = store.batch_item(COMP, 'restrita', CNPJ_C[:8], self.base)
        self.assertEqual(skipped['status'], 'desmarcada')
        self.assertEqual(farm.posts, 2)
        self.assertTrue(all(row.get('pdf_status') == 'pdf_pendente' for row in accepted))
        self.assertTrue(accepted[0].get('pdf_error'))
        send_stage = store.batch_stage(COMP, 'restrita', CNPJ_NUM[:8], 'send', self.base)
        pdf_stage = store.batch_stage(COMP, 'restrita', CNPJ_NUM[:8], 'pdf', self.base)
        self.assertEqual(send_stage['status'], 'accepted')
        self.assertEqual(pdf_stage['status'], 'pdf_pendente')
        self.assertIsNone(store.batch_stage(COMP, 'restrita', CNPJ_NUM[:8], 'dctfweb', self.base))

    def test_empresa_desmarcada_nao_envia(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], log=self.log, base=self.base)
        self.assertEqual(farm.posts, 1)
        self.assertIsNone(store.latest_attempt(CNPJ_B[:8], COMP, self.base))

    def test_falha_numa_empresa_nao_para_as_outras(self):
        farm = FarmSimulator()
        farm.fail_roots.add(CNPJ_B[:8])
        results = execute_batch(self.companies, self.cfg(farm), log=self.log, base=self.base)
        statuses = {row['company']: row['status'] for row in results}
        self.assertEqual(statuses[CNPJ_NUM[:8]], 'accepted')
        self.assertEqual(statuses[CNPJ_C[:8]], 'accepted')
        self.assertEqual(statuses[CNPJ_B[:8]], 'uncertain')

    def test_r1000_nao_confirmado_fica_pendente_sem_post(self):
        farm = FarmSimulator()
        farm.missing_r1000.add(CNPJ_B[:8])
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos WHERE company=?', (CNPJ_B[:8],))
            db.commit()
        results = execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_B],
                                log=self.log, base=self.base)
        self.assertEqual(results[0]['status'], 'Pendente R-1000')
        self.assertEqual(farm.posts, 0)
        self.assertIn('não envia R-1000', results[0]['error'])

    def test_rejeicao_procuracao_mostrada_por_empresa(self):
        farm = FarmSimulator()
        farm.reject_roots[CNPJ_B[:8]] = [{
            'cod': 'MS0015',
            'desc': 'procurador devidamente habilitado no sistema de Procuração Eletrônica',
        }]
        results = execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_B],
                                log=self.log, base=self.base)
        self.assertEqual(results[0]['status'], 'rejected')
        self.assertIn('MS0015', results[0]['error'])
        self.assertIn('procuração', results[0]['error'].lower() + results[0]['error'])

    def test_nao_reenvia_accepted(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], log=self.log, base=self.base)
        self.assertEqual(farm.posts, 1)
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], resume=True,
                      log=self.log, base=self.base)
        self.assertEqual(farm.posts, 1)

    def test_uncertain_nao_reenvia_sem_consulta(self):
        farm = FarmSimulator()
        farm.fail_roots.add(CNPJ_NUM[:8])
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], log=self.log, base=self.base)
        self.assertEqual(farm.posts, 1)
        farm.fail_roots.clear()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], resume=True,
                      log=self.log, base=self.base)
        self.assertEqual(farm.posts, 1)
        row = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(row['status'], 'uncertain')

    def test_dois_lotes_mesma_competencia_bloqueados_no_banco(self):
        owner = store.acquire_batch_lease(COMP, 'restrita', owner='first', base=self.base)
        busy = []

        def other():
            try:
                execute_batch(self.companies, self.cfg(FarmSimulator()), selected=[CNPJ_NUM],
                              base=self.base)
            except store.LeaseBusy:
                busy.append(True)

        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        self.assertEqual(busy, [True])
        store.release_batch_lease(COMP, 'restrita', owner, self.base)

    def test_wrap_lote_recusa_mais_de_50(self):
        events = [{'id': 'ID' + str(i), 'xml': b'<Reinf/>'} for i in range(51)]
        with self.assertRaises(ValueError):
            wrap_lote(1, CNPJ_NUM[:8], events)

    def test_sucesso_sem_recibo_nao_marca_accepted_no_lote(self):
        class NoReceipt(FarmSimulator):
            def get_lote(inner, protocolo):
                inner.gets += 1
                for root, sim in inner.by_root.items():
                    if protocolo in sim.lotes:
                        event_id = sim.lotes[protocolo]['ids'][0]
                        xml = (
                            '<Reinf xmlns="http://www.reinf.esocial.gov.br/schemas/evtTotal/v2_01_02">'
                            '<evtTotal><ideRecRetorno><ideStatus><cdRetorno>0</cdRetorno>'
                            '<descRetorno>SUCESSO</descRetorno></ideStatus></ideRecRetorno>'
                            '<infoRecEv><idEv>' + event_id + '</idEv></infoRecEv></evtTotal></Reinf>'
                        )
                        body = _retorno(2, 'Lote processado', protocolo,
                                        [{'id': event_id, 'xml': xml}], nr_insc=root)
                        return HttpResult(200, body, {})
                return HttpResult(404, _retorno(9, 'Lote nao encontrado'), {})

        farm = NoReceipt()
        results = execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM],
                                log=self.log, base=self.base)
        self.assertNotEqual(results[0]['status'], 'accepted')
        self.assertFalse(results[0].get('receipt'))

    def test_fase2_so_depois_do_envio_de_todas(self):
        farm = FarmSimulator()
        order = []

        class TrackingBridge(FakeBridge):
            def fetch_reinf_pdf(inner, request):
                order.append(('pdf', farm.posts))
                return super().fetch_reinf_pdf(request)

        original = farm.post_lote

        def wrapped(payload):
            order.append(('post', farm.posts + 1))
            return original(payload)

        farm.post_lote = wrapped
        bridge = TrackingBridge()
        execute_batch(self.companies, self.cfg(farm, reinf_pdf_bridge=True, bridge=bridge),
                      selected=[CNPJ_NUM, CNPJ_B], log=self.log, base=self.base)
        kinds = [item[0] for item in order]
        self.assertEqual(kinds[:2], ['post', 'post'])
        self.assertTrue(all(kind == 'pdf' for kind in kinds[2:]))
        self.assertEqual(order[2][1], 2)

    def test_pdf_recibo_divergente_nao_baixa(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], log=self.log, base=self.base)
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        bridge = FakeBridge(recibo='99999-03-2099-2612-99999')
        cfg = self.cfg(farm, reinf_pdf_bridge=True, bridge=bridge)
        updated = download_company_pdf(self.companies[0], cfg, COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(updated['status'], 'accepted')
        self.assertEqual(updated['pdf_status'], 'pdf_erro')
        self.assertIn('diverge', updated['pdf_error'])
        self.assertFalse(updated.get('pdf_path'))
        self.assertEqual(bridge.calls, 1)
        self.assertEqual(farm.posts, 1)

    def test_falha_bridge_nao_altera_envio(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], log=self.log, base=self.base)
        bridge = FakeBridge(fail=True)
        cfg = self.cfg(farm, reinf_pdf_bridge=True, bridge=bridge)
        updated = download_company_pdf(self.companies[0], cfg, COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(updated['status'], 'accepted')
        self.assertTrue(updated['receipt'])
        self.assertEqual(updated['pdf_status'], 'pdf_erro')
        self.assertEqual(farm.posts, 1)

    def test_retomada_pdf_nao_reenvia_evento(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], log=self.log, base=self.base)
        posts = farm.posts
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        bridge = FakeBridge(recibo=item['receipt'])
        cfg = self.cfg(farm, reinf_pdf_bridge=True, bridge=bridge)
        resume_pdf_only(self.companies, cfg, selected=[CNPJ_NUM], base=self.base)
        self.assertEqual(farm.posts, posts)
        done = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(done['status'], 'accepted')
        self.assertEqual(done['pdf_status'], 'pdf_ok')
        self.assertTrue(Path(done['pdf_path']).is_file())
        self.assertTrue(Path(done['pdf_path']).read_bytes().startswith(b'%PDF-'))

    def test_bridge_antiga_fica_pdf_pendente(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], log=self.log, base=self.base)
        cfg = self.cfg(farm, reinf_pdf_bridge=True, bridge=FakeBridge(support=False))
        updated = download_company_pdf(self.companies[0], cfg, COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(updated['status'], 'accepted')
        self.assertEqual(updated['pdf_status'], 'pdf_pendente')
        self.assertIn('Atualize a Bridge para 0.13.0', updated['pdf_error'])

    def test_nome_pdf_configuravel(self):
        name = pdf_filename('RELATORIO REINF {nome} {mm-aa}.pdf',
                            nome='Alpha', cnpj=CNPJ_NUM, competencia=COMP, codigo='1')
        self.assertEqual(name, 'RELATORIO REINF Alpha 11-26.pdf')
        custom = pdf_filename('{codigo}-{aaaa-mm}.pdf', nome='Alpha', cnpj=CNPJ_NUM,
                              competencia=COMP, codigo='1')
        self.assertEqual(custom, '1-2026-11.pdf')
        self.assertEqual(DEFAULT_NAME, 'RELATORIO REINF {nome} {mm-aa}.pdf')
        self.assertTrue(receipts_match('10000-03-2099-2612-10000', '10000-03-2099-2612-10000'))
        self.assertFalse(receipts_match('1', '2'))

    def test_backup_antigo_sem_colunas_pdf_restaura(self):
        import fiscal_backup as backup
        from tests.test_reinf_api import rewrite_backup_db
        import sqlite3
        from contextlib import closing
        with store.connect(self.base):
            pass
        copy = backup.snapshot(self.base)

        def without_pdf(path):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('PRAGMA user_version=4')

        rewrite_backup_db(copy, backup.REINF, without_pdf)
        backup.restore(self.base, copy, backup.REINF)
        with store.connect(self.base) as db:
            cols = {row[1] for row in db.execute('PRAGMA table_info(batch_items)')}
            self.assertTrue({'pdf_status', 'pdf_path', 'pdf_error', 'pdf_receipt'} <= cols)

    def test_logs_nao_trazem_nome_nem_xml(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], log=self.log, base=self.base)
        blob = '\n'.join(self.logs)
        self.assertNotIn('Alpha', blob)
        self.assertNotIn('<Reinf', blob)
        self.assertNotIn(PASSWORD, blob)
