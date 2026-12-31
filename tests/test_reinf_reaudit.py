"""RISK-011 reaudit. New races must fail before the atomic claim/zombie/future-cache fix."""
from datetime import timedelta
from pathlib import Path
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

import registry
from reinf_api.lote import execute_batch
from reinf_api import store
from reinf_api.timeutil import sao_paulo_now
from tests.test_reinf_api import COMP, CNPJ_NUM, INI_VALID, PASSWORD, synthetic_pfx
from tests.test_reinf_lote import CNPJ_B, FarmSimulator
from tests.test_reinf_risk011 import Clock


class ReauditTests(unittest.TestCase):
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

    def test_sem_heartbeat_lote_longo_nao_depende_da_reconferencia(self):
        clock = Clock()
        farm = FarmSimulator()
        stolen = []

        original = farm.post_lote

        def wrapped(payload):
            clock.advance(store.LEASE_SECONDS + 5)
            return original(payload)

        farm.post_lote = wrapped

        def progress(payload):
            if payload.get('status') == 'processing' and payload.get('company') == CNPJ_B[:8]:
                try:
                    store.acquire_batch_lease(
                        COMP, 'restrita', owner='intruso', now=clock.time(), base=self.base)
                    stolen.append(True)
                except store.LeaseBusy:
                    stolen.append(False)

        execute_batch(
            self.companies, self.cfg(farm, clock=clock.time),
            selected=[CNPJ_NUM, CNPJ_B], emit_fn=progress, base=self.base)
        self.assertEqual(stolen, [False])
        self.assertEqual(farm.posts, 2)

    def test_reconferencia_em_transacao_impede_dois_ok(self):
        owner = store.acquire_batch_lease(COMP, 'restrita', owner='lote-a', base=self.base)
        store.save_batch_item(COMP, 'restrita', CNPJ_NUM[:8], selected=True, status='pending', base=self.base)
        barrier = threading.Barrier(2)
        results = []

        def claim():
            barrier.wait(2)
            try:
                results.append(store.guard_pre_post(
                    CNPJ_NUM[:8], COMP, 'restrita', owner, base=self.base))
            except Exception as exc:
                results.append(type(exc).__name__)

        threads = [threading.Thread(target=claim) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(3)
        self.assertEqual(results.count('ok'), 1)

    def test_corrida_entre_reconferencia_e_post_um_post(self):
        farm = FarmSimulator()
        original = farm.post_lote
        posts = {'n': 0}
        entered = threading.Event()
        release = threading.Event()

        def wrapped(payload):
            posts['n'] += 1
            return original(payload)

        farm.post_lote = wrapped

        def before_post():
            entered.set()
            release.wait(2)

        def first():
            execute_batch(
                self.companies, self.cfg(farm, before_post=before_post),
                selected=[CNPJ_NUM], base=self.base)

        thread = threading.Thread(target=first)
        thread.start()
        self.assertTrue(entered.wait(3))
        with store.connect(self.base) as db:
            db.execute(
                "UPDATE batch_leases SET owner='lote-b', expires_at=?",
                (10**12,),
            )
            db.execute('UPDATE leases SET expires_at=?', (0,))
            db.commit()
        rival = store.guard_pre_post(CNPJ_NUM[:8], COMP, 'restrita', 'lote-b', base=self.base)
        self.assertNotEqual(rival, 'ok')
        release.set()
        thread.join(4)
        self.assertLessEqual(posts['n'], 1)
        accepted = [row for row in store.attempts_for(CNPJ_NUM[:8], COMP, self.base)
                    if row['status'] == 'accepted']
        self.assertLessEqual(len(accepted), 1)

    def test_zumbi_nao_rebaixa_accepted_de_outro_lote(self):
        farm = FarmSimulator()
        original = farm.post_lote
        first_done = threading.Event()
        hold = threading.Event()

        def wrapped(payload):
            from lxml import etree
            root = etree.fromstring(payload).find('.//{*}ideContribuinte/{*}nrInsc').text[:8]
            result = original(payload)
            if root == CNPJ_NUM[:8]:
                first_done.set()
                hold.wait(3)
            return result

        farm.post_lote = wrapped

        def first():
            execute_batch(
                self.companies, self.cfg(farm),
                selected=[CNPJ_NUM, CNPJ_B], base=self.base)

        thread = threading.Thread(target=first)
        thread.start()
        self.assertTrue(first_done.wait(3))
        with store.connect(self.base) as db:
            db.execute(
                "UPDATE batch_leases SET owner='lote-b', expires_at=?",
                (10**12,),
            )
            db.commit()
        store.save_batch_item(
            COMP, 'restrita', CNPJ_B[:8], selected=True, status='accepted',
            receipt='10000-03-2099-2612-10000', base=self.base)
        hold.set()
        thread.join(4)
        item = store.batch_item(COMP, 'restrita', CNPJ_B[:8], self.base)
        self.assertEqual(item['status'], 'accepted')
        self.assertEqual(item['receipt'], '10000-03-2099-2612-10000')

    def test_cache_r1000_data_futura_e_reconsultado(self):
        farm = FarmSimulator()
        store.save_r1000_consulta(CNPJ_NUM[:8], INI_VALID, None, 200, 1, base=self.base)
        future = (sao_paulo_now() + timedelta(hours=3)).isoformat(timespec='seconds')
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos WHERE company=?', (CNPJ_NUM[:8],))
            db.execute(
                'UPDATE r1000_consultas SET synced_at=? WHERE company=?',
                (future, CNPJ_NUM[:8]),
            )
            db.commit()
        farm.r1000[CNPJ_NUM[:8]] = [{'iniValid': INI_VALID}]
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        self.assertGreaterEqual(farm.consultas, 1)
