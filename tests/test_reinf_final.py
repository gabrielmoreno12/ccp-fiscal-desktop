"""Final ECO round: dead processing claims, staging PDF path, production lock."""
from pathlib import Path
import importlib.util
import os
import tempfile
import unittest
from unittest.mock import patch

import registry
from reinf_api.lote import execute_batch
from reinf_api import store
from tests.test_reinf_api import COMP, CNPJ_NUM, INI_VALID, PASSWORD, synthetic_pfx
from tests.test_reinf_lote import FarmSimulator

SPEC = importlib.util.spec_from_file_location(
    'native_final', Path(__file__).resolve().parents[1] / 'chrome-bridge' / 'native_host.py')
native = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native)
MINI_PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'


class DeadClaimTests(unittest.TestCase):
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
        ])
        self.companies = [{'code': '1', 'alias': 'Alpha', 'cnpj': CNPJ_NUM}]
        store.save_r1000_periodo(
            CNPJ_NUM[:8], INI_VALID, None, '10000-03-1000-2612-10000',
            'ID1' + CNPJ_NUM[:8].ljust(14, '0') + '2026010112000000001',
            status='accepted', base=self.base)

    def cfg(self, farm, **extra):
        data = dict(
            cert=str(self.pfx), password=PASSWORD, competencia=COMP,
            transport=farm, reinf_env='restrita', out=str(self.out),
            folders=registry.folder_map(registry.load(self.registry_path)),
            reinf_pdf_bridge=False, poll_delays=(0,), poll_budget=1, sleep=lambda _s: None,
        )
        data.update(extra)
        return data

    def test_lote_morto_entre_claim_e_post_consulta_sem_post_duplicado(self):
        farm = FarmSimulator()
        store.save_batch_item(
            COMP, 'restrita', CNPJ_NUM[:8], selected=True, status='processing', base=self.base)
        with store.connect(self.base) as db:
            db.execute(
                "UPDATE batch_items SET claim_token='lote-morto' WHERE company=?",
                (CNPJ_NUM[:8],),
            )
            db.commit()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        self.assertGreaterEqual(farm.consultas_fechamento, 1)
        self.assertEqual(farm.posts, 1)
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(item['status'], 'accepted')
        self.assertNotEqual(item['status'], 'failed')

    def test_lote_morto_depois_do_post_consulta_recibo_sem_novo_post(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        self.assertEqual(farm.posts, 1)
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        store.save_batch_item(
            COMP, 'restrita', CNPJ_NUM[:8], selected=True, status='processing',
            receipt=None, protocol=item.get('protocol'), attempt_id=item.get('attempt_id'),
            base=self.base)
        with store.connect(self.base) as db:
            db.execute(
                "UPDATE batch_items SET claim_token='lote-morto', receipt=NULL WHERE company=?",
                (CNPJ_NUM[:8],),
            )
            db.execute(
                "UPDATE attempts SET status='processing', receipt=NULL WHERE company=?",
                (CNPJ_NUM[:8],),
            )
            db.commit()
        before = farm.posts
        consultas_before = farm.consultas_fechamento
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        self.assertEqual(farm.posts, before)
        self.assertGreater(farm.consultas_fechamento, consultas_before)
        done = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(done['status'], 'accepted')
        self.assertTrue(done.get('receipt'))

    def test_lote_morto_consulta_inconclusiva_fica_uncertain_nao_failed(self):
        farm = FarmSimulator()

        def boom(*_a, **_k):
            from requests import RequestException
            raise RequestException('consulta indisponivel')

        farm.consult_fechamento = boom
        store.save_batch_item(
            COMP, 'restrita', CNPJ_NUM[:8], selected=True, status='processing', base=self.base)
        with store.connect(self.base) as db:
            db.execute(
                "UPDATE batch_items SET claim_token='lote-morto' WHERE company=?",
                (CNPJ_NUM[:8],),
            )
            db.commit()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(item['status'], 'uncertain')
        self.assertNotEqual(item['status'], 'failed')
        self.assertEqual(farm.posts, 0)
        store.save_batch_item(
            COMP, 'restrita', CNPJ_NUM[:8], selected=True, status='processing', base=self.base)
        store.mark_dead_claim_uncertain(COMP, 'restrita', CNPJ_NUM[:8], base=self.base)
        marked = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(marked['status'], 'uncertain')
        self.assertIsNone(marked.get('claim_token'))


class StagingPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, LOCALAPPDATA=self.tmp.name)
        self.env.start()
        self.addCleanup(self.env.stop)
        Path(self.tmp.name, 'CCP-NFSe').mkdir()

    def test_reinf_pdf_result_recusa_traversal_absoluto_e_symlink(self):
        staging = Path(self.tmp.name) / 'CCP-NFSe' / 'bridge-control'
        staging.mkdir(parents=True)
        outside = Path(self.tmp.name) / 'fora.pdf'
        outside.write_bytes(MINI_PDF)
        token = 'a' * 32
        with self.assertRaises(ValueError):
            native.handle({
                'action': 'reinf-pdf-result',
                'result': {'id': token, 'ok': True, 'pdf_path': str(staging / '..' / 'fora.pdf')},
            })
        with self.assertRaises(ValueError):
            native.handle({
                'action': 'reinf-pdf-result',
                'result': {'id': token, 'ok': True, 'pdf_path': '/etc/hostname'},
            })
        link = staging / 'atalho.pdf'
        link.symlink_to(outside)
        with self.assertRaises(ValueError):
            native.handle({
                'action': 'reinf-pdf-result',
                'result': {'id': token, 'ok': True, 'pdf_path': str(link)},
            })
        inside = staging / 'oficial.pdf'
        inside.write_bytes(MINI_PDF)
        inner_link = staging / 'interno.pdf'
        inner_link.symlink_to(inside)
        with self.assertRaises(ValueError):
            native.handle({
                'action': 'reinf-pdf-result',
                'result': {'id': token, 'ok': True, 'pdf_path': str(inner_link)},
            })
        good = staging / ('reinf-pdf-' + token + '.pdf')
        good.write_bytes(MINI_PDF)
        self.assertTrue(native.handle({
            'action': 'reinf-pdf-result',
            'result': {'id': token, 'ok': True, 'pdf_path': str(good)},
        })['ok'])


class FailedRecoveryTests(DeadClaimTests):
    def test_failed_inconclusivo_consulta_antes_de_post(self):
        farm = FarmSimulator()
        store.save_batch_item(
            COMP, 'restrita', CNPJ_NUM[:8], selected=True, status='failed',
            error='queda de rede; consulte antes de reenviar', base=self.base)
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        self.assertGreaterEqual(farm.consultas_fechamento, 1)
        self.assertEqual(farm.posts, 1)
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(item['status'], 'accepted')

    def test_failed_conclusivo_permanece_failed(self):
        farm = FarmSimulator()
        store.save_batch_item(
            COMP, 'restrita', CNPJ_NUM[:8], selected=True, status='failed',
            error='MS0015 — sem procuração', base=self.base)
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        self.assertEqual(farm.posts, 0)
        self.assertEqual(farm.consultas_fechamento, 0)
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(item['status'], 'failed')


class BackupReinfTablesTests(unittest.TestCase):
    def test_backup_contem_e_verify_confere_tabelas_reinf(self):
        import sqlite3
        from contextlib import closing
        import fiscal_backup as backup
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        base = Path(tmp.name) / 'CCP-NFSe'
        base.mkdir()
        with store.connect(base) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        needed = {
            'attempts', 'event_results', 'leases', 'r1000_periodos', 'r1000_consultas',
            'r1000_marcacoes', 'batch_leases', 'batch_items', 'batch_stages',
        }
        self.assertTrue(needed <= tables)
        copy = backup.snapshot(base)
        backup.verify(copy)
        with closing(sqlite3.connect(copy / backup.REINF)) as db:
            copied = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue(needed <= copied)
        self.assertTrue(needed <= set(backup.TABLES[backup.REINF]))
