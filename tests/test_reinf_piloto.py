"""Pilot unlock, old Bridge detection and production guards."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import registry
from reinf_api.engine import ProductionBlocked, resolve_environment
from reinf_api.lote import execute_batch, resume_pdf_only
from reinf_api.pdf import OLD_BRIDGE_MSG, download_company_pdf
from reinf_api import store
from tests.test_reinf_api import COMP, CNPJ_NUM, INI_VALID, PASSWORD, synthetic_pfx
from tests.test_reinf_lote import CNPJ_B, FarmSimulator, FakeBridge


class OldBridge(FakeBridge):
    version = '0.12.0'

    def supports_reinf_pdf(self):
        return True

    def probe_reinf_pdf(self):
        return {'ok': True, 'reinfPdf': True, 'version': '0.12.0'}


class SilentBridge(FakeBridge):
    def probe_reinf_pdf(self):
        return {'ok': False, 'reinfPdf': False, 'error': 'sem resposta'}


class PilotTests(unittest.TestCase):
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
        ])
        self.companies = [
            {'code': '1', 'alias': 'Alpha', 'cnpj': CNPJ_NUM},
            {'code': '2', 'alias': 'Beta', 'cnpj': CNPJ_B},
        ]
        for cnpj in (CNPJ_NUM, CNPJ_B):
            store.save_r1000_periodo(
                cnpj[:8], INI_VALID, None, '10000-03-1000-2612-10000',
                'ID1' + cnpj[:8].ljust(14, '0') + '2026010112000000001',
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

    def test_producao_travada_por_padrao(self):
        with self.assertRaises(ProductionBlocked):
            resolve_environment({'reinf_env': 'producao'})
        farm = FarmSimulator()
        with self.assertRaises(ProductionBlocked):
            execute_batch(self.companies, self.cfg(farm, reinf_env='producao'),
                          selected=[CNPJ_NUM], base=self.base)
        self.assertEqual(farm.posts, 0)

    def test_motor_recusa_producao_sem_liberacao(self):
        farm = FarmSimulator()
        with self.assertRaises(ProductionBlocked):
            execute_batch(
                self.companies,
                self.cfg(farm, reinf_env='producao', allow_production=False),
                selected=[CNPJ_NUM], base=self.base)
        self.assertEqual(farm.posts, 0)

    def test_producao_envia_somente_selecionadas(self):
        farm = FarmSimulator()
        execute_batch(
            self.companies,
            self.cfg(farm, reinf_env='producao', allow_production=True),
            selected=[CNPJ_NUM], base=self.base)
        self.assertEqual(farm.posts, 1)
        skipped = store.batch_item(COMP, 'producao', CNPJ_B[:8], self.base)
        self.assertEqual(skipped['status'], 'desmarcada')
        accepted = store.batch_item(COMP, 'producao', CNPJ_NUM[:8], self.base)
        self.assertEqual(accepted['status'], 'accepted')

    def test_bridge_antiga_fica_pdf_pendente_sem_pdf_erro(self):
        farm = FarmSimulator()
        cfg = self.cfg(farm, reinf_pdf_bridge=True, bridge=OldBridge())
        execute_batch(self.companies, cfg, selected=[CNPJ_NUM], base=self.base)
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(item['status'], 'accepted')
        self.assertEqual(item['pdf_status'], 'pdf_pendente')
        self.assertEqual(item['pdf_error'], OLD_BRIDGE_MSG)
        self.assertNotEqual(item['pdf_status'], 'pdf_erro')
        self.assertTrue(cfg.get('bridge_update_required'))

    def test_bridge_sem_resposta_nao_vira_pdf_erro(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        cfg = self.cfg(farm, reinf_pdf_bridge=True, bridge=SilentBridge())
        updated = download_company_pdf(
            self.companies[0], cfg, COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(updated['pdf_status'], 'pdf_pendente')
        self.assertEqual(updated['pdf_error'], OLD_BRIDGE_MSG)

    def test_retomar_pdf_bridge_antiga_nao_marca_erro(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        cfg = self.cfg(farm, reinf_pdf_bridge=True, bridge=OldBridge())
        resume_pdf_only(self.companies, cfg, selected=[CNPJ_NUM], base=self.base)
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(item['pdf_status'], 'pdf_pendente')
        self.assertEqual(item['pdf_error'], OLD_BRIDGE_MSG)
        self.assertTrue(cfg.get('bridge_update_required'))
