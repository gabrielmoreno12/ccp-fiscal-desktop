"""RISK-011 and audit follow-ups. Must fail on c119d0af before the fix."""
from datetime import datetime, timedelta
from pathlib import Path
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import registry
from reinf_api.lote import execute_batch, resume_pdf_only
from reinf_api.pdf import download_company_pdf, receipts_match
from reinf_api import store
from reinf_api.timeutil import synced_at
from tests.test_reinf_api import COMP, CNPJ_NUM, INI_VALID, PASSWORD, synthetic_pfx
from tests.test_reinf_lote import CNPJ_B, FarmSimulator, FakeBridge, MINI_PDF


class Clock:
    def __init__(self, start=1_000_000.0):
        self.now = float(start)

    def time(self):
        return self.now

    def advance(self, seconds):
        self.now += float(seconds)


class Risk011Tests(unittest.TestCase):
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

    def test_heartbeat_renova_trava_a_cada_empresa(self):
        clock = Clock()
        farm = FarmSimulator()
        seen = []

        original = farm.post_lote

        def wrapped(payload):
            clock.advance(store.LEASE_SECONDS - 10)
            with store.connect(self.base) as db:
                row = db.execute(
                    'SELECT expires_at FROM batch_leases WHERE competencia=? AND env=?',
                    (COMP, 'restrita'),
                ).fetchone()
            seen.append(row['expires_at'] if row else None)
            return original(payload)

        farm.post_lote = wrapped
        execute_batch(
            self.companies, self.cfg(farm, clock=clock.time),
            selected=[CNPJ_NUM, CNPJ_B], base=self.base)
        self.assertEqual(len(seen), 2)
        self.assertIsNotNone(seen[0])
        self.assertGreater(seen[1], seen[0])

    def test_dois_lotes_apos_expiracao_forcada_um_post_por_empresa(self):
        farm = FarmSimulator()
        original = farm.post_lote
        posts_by_root = {}
        a_done = threading.Event()
        b_waiting = threading.Event()
        lock = threading.Lock()

        def racing(payload):
            from lxml import etree
            root = etree.fromstring(payload).find('.//{*}ideContribuinte/{*}nrInsc').text[:8]
            with lock:
                posts_by_root[root] = posts_by_root.get(root, 0) + 1
            if root == CNPJ_NUM[:8]:
                result = original(payload)
                a_done.set()
                return result
            b_waiting.set()
            time.sleep(0.35)
            return original(payload)

        farm.post_lote = racing

        def first():
            execute_batch(
                self.companies, self.cfg(farm),
                selected=[CNPJ_NUM, CNPJ_B], base=self.base)

        thread = threading.Thread(target=first)
        thread.start()
        self.assertTrue(a_done.wait(3))
        self.assertTrue(b_waiting.wait(3))
        with store.connect(self.base) as db:
            db.execute(
                'UPDATE batch_leases SET expires_at=? WHERE competencia=? AND env=?',
                (time.time() - 1, COMP, 'restrita'),
            )
            db.execute('UPDATE leases SET expires_at=?', (time.time() - 1,))
            db.commit()
        second = threading.Thread(target=lambda: execute_batch(
            self.companies, self.cfg(farm), selected=[CNPJ_NUM, CNPJ_B], base=self.base))
        second.start()
        thread.join(4)
        second.join(4)
        self.assertLessEqual(posts_by_root.get(CNPJ_B[:8], 0), 1)

    def test_pre_post_nao_reenvia_accepted_uncertain_processing(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        self.assertEqual(farm.posts, 1)
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], resume=False, base=self.base)
        self.assertEqual(farm.posts, 1)

        store.update_attempt(
            store.latest_attempt(CNPJ_B[:8], COMP, self.base)['id']
            if store.latest_attempt(CNPJ_B[:8], COMP, self.base) else
            store.insert_attempt(CNPJ_B[:8], COMP, 'ID-U', 'R-2099', b'x', 'restrita',
                                 status='prepared', base=self.base)[0],
            status='uncertain', error='queda', base=self.base)
        if not store.latest_attempt(CNPJ_B[:8], COMP, self.base):
            attempt, *_ = store.insert_attempt(
                CNPJ_B[:8], COMP, 'ID-U', 'R-2099', b'x', 'restrita', status='prepared', base=self.base)
            store.update_attempt(attempt, status='uncertain', error='queda', base=self.base)
        before = farm.posts
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_B], resume=False, base=self.base)
        self.assertEqual(farm.posts, before)

    def test_perda_da_trava_aborta_limpo_sem_erro_falso(self):
        clock = Clock()
        farm = FarmSimulator()
        original = farm.post_lote

        def steal(payload):
            result = original(payload)
            with store.connect(self.base) as db:
                db.execute(
                    "UPDATE batch_leases SET owner='intruso' WHERE competencia=? AND env=?",
                    (COMP, 'restrita'),
                )
                db.commit()
            return result

        farm.post_lote = steal
        execute_batch(
            self.companies, self.cfg(farm, clock=clock.time),
            selected=[CNPJ_NUM, CNPJ_B], base=self.base)
        second = store.batch_item(COMP, 'restrita', CNPJ_B[:8], self.base)
        self.assertNotEqual((second or {}).get('status'), 'failed')
        self.assertNotEqual((second or {}).get('status'), 'accepted')
        self.assertEqual(farm.posts, 1)

    def test_cache_r1000_expira_e_reconsulta(self):
        farm = FarmSimulator()
        store.save_r1000_consulta(CNPJ_NUM[:8], INI_VALID, None, 200, 1, base=self.base)
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos WHERE company=?', (CNPJ_NUM[:8],))
            from reinf_api.timeutil import sao_paulo_now
            old = (sao_paulo_now() - timedelta(hours=2)).isoformat(timespec='seconds')
            db.execute(
                'UPDATE r1000_consultas SET synced_at=? WHERE company=?',
                (old, CNPJ_NUM[:8]),
            )
            db.commit()
        farm.r1000[CNPJ_NUM[:8]] = [{'iniValid': INI_VALID}]
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        self.assertGreaterEqual(farm.consultas, 1)

    def test_marcacao_manual_r1000_continua_valida_sem_reconsulta(self):
        farm = FarmSimulator()
        with store.connect(self.base) as db:
            db.execute('DELETE FROM r1000_periodos WHERE company=?', (CNPJ_NUM[:8],))
            db.commit()
        store.save_r1000_marcacao(CNPJ_NUM[:8], INI_VALID, 'CCP', base=self.base)
        farm.missing_r1000.add(CNPJ_NUM[:8])
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        self.assertEqual(farm.posts, 1)
        self.assertEqual(farm.consultas, 0)

    def test_recibo_pdf_exige_igualdade_exata_nao_substring(self):
        stored = '10000-03-2099-2612-10000'
        portal = 'xx' + stored + 'yy'
        self.assertFalse(receipts_match(portal, stored))
        self.assertTrue(receipts_match(stored, stored))

    def test_resume_pdf_only_adquire_trava(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        owner = store.acquire_batch_lease(COMP, 'restrita', owner='holder', base=self.base)
        with self.assertRaises(store.LeaseBusy):
            resume_pdf_only(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        store.release_batch_lease(COMP, 'restrita', owner, self.base)

    def test_filebridge_timeout_padrao_cobre_portal_lento(self):
        from reinf_api.bridge_pdf import FileBridge, DEFAULT_PDF_TIMEOUT
        self.assertGreaterEqual(DEFAULT_PDF_TIMEOUT, 120)
        self.assertLessEqual(DEFAULT_PDF_TIMEOUT, 180)
        self.assertGreaterEqual(FileBridge().timeout, 120)

    def test_fase2_ponta_a_ponta_pdf_ok(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)
        bridge = FakeBridge(recibo=item['receipt'], pdf=MINI_PDF)
        updated = download_company_pdf(
            self.companies[0], self.cfg(farm, reinf_pdf_bridge=True, bridge=bridge),
            COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(updated['status'], 'accepted')
        self.assertEqual(updated['pdf_status'], 'pdf_ok')
        self.assertTrue(Path(updated['pdf_path']).is_file())

    def test_relatorio_ausente_vira_pdf_erro(self):
        farm = FarmSimulator()
        execute_batch(self.companies, self.cfg(farm), selected=[CNPJ_NUM], base=self.base)
        item = store.batch_item(COMP, 'restrita', CNPJ_NUM[:8], self.base)

        class MissingReport(FakeBridge):
            def fetch_reinf_pdf(self, request):
                self.calls += 1
                return {'recibo': request['recibo'], 'pdf': None, 'error': 'relatório indisponível'}

        updated = download_company_pdf(
            self.companies[0],
            self.cfg(farm, reinf_pdf_bridge=True, bridge=MissingReport(recibo=item['receipt'])),
            COMP, 'restrita', CNPJ_NUM[:8], self.base)
        self.assertEqual(updated['status'], 'accepted')
        self.assertEqual(updated['pdf_status'], 'pdf_erro')
        self.assertIn('relatório indisponível', updated['pdf_error'])

    def test_r2099_send_mode_web_nao_implementado(self):
        from reinf_api.send_mode import resolve_send_mode, send_r2099
        self.assertEqual(resolve_send_mode({}), 'api')
        with self.assertRaises(Exception) as raised:
            send_r2099({'r2099_send_mode': 'web', 'competencia': COMP, 'cnpj': CNPJ_NUM})
        self.assertIn('não implementado', str(raised.exception).lower() + str(raised.exception))
