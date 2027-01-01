"""Operator-confirmed revenue adjustment, without altering either audit source."""
import tempfile
import unittest
import os
from decimal import Decimal
from unittest.mock import patch
import bridge_job as jobs
import pgdas_adjustment as adjust
import pgdas_manual as manual
from pgdas_assisted import candidate, tax_shares
import test_bridge_job

class AdjustmentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env=patch.dict(os.environ,{'LOCALAPPDATA':self.temp.name})
        env.start()
        self.addCleanup(env.stop)
        self.base=test_bridge_job.JobTests().report().replace('Receita NFS-e: 100','Receita NFS-e: 450').replace('Diferença receita: 0','Diferença receita: 350')

    def test_edit_services_and_approve_exact_value(self):
        report=adjust.proposal(self.base,Decimal('1000'),'III')
        self.assertEqual(adjust.original(report),self.base)
        c=candidate(report)
        self.assertEqual((c['revenue'],c['das']),(Decimal(1000),Decimal(60)))
        self.assertEqual(sum(v[1] for v in tax_shares(c).values()),c['das'])
        with self.assertRaises(ValueError):jobs.eligible(report)
        with self.assertRaises(ValueError):adjust.approve(report)
        adjust.approve(report,confirmed=True)
        self.assertTrue(jobs.eligible(report)['adjustedRevenue'])
        edit=adjust.proposal(report,Decimal('2000'),'III')
        with self.assertRaises(ValueError):jobs.eligible(edit)
        adjust.approve(edit,confirmed=True)
        with self.assertRaises(ValueError):jobs.eligible(report)
        j=jobs.dispatch(edit)
        self.assertEqual(j['revenue'],'2000.00')
        self.assertEqual(j['das'],'120.00')
        self.assertTrue(jobs.progress(j['id'],'summary','120.00'))
        self.assertFalse(jobs.reserve(j['id'],'60.00'))
        manual.revoke_period(j['cnpj'],j['period'])
        self.assertFalse(jobs.reserve(j['id'],'120.00'))

    def test_commerce_with_notes_and_zero_revenue(self):
        base=self.base.replace('Anexo: III','Anexo: I').replace('Receita NFS-e: 450','Receita SAT-SC: 450')
        report=adjust.proposal(base,Decimal(1000),'I')
        c=adjust.approve(report,confirmed=True)
        self.assertEqual(c['das'],Decimal(40))
        j=jobs.dispatch(report)
        self.assertEqual(j['icms'],'13.60')
        self.assertTrue(j['adjustedRevenue'])
        jobs.cancel()
        zero=adjust.proposal(report,Decimal(0),'I')
        c=adjust.approve(zero,confirmed=True)
        self.assertTrue(c['noMovement'])
        j=jobs.dispatch(zero)
        self.assertEqual(j['das'],'0.00')
        self.assertEqual(j['revenue'],'0.00')
        self.assertTrue(j['noMovement'])

    def test_unsupported_is_editable_not_transmittable(self):
        for base in (self.base+'\nFator R: sujeito',self.base.replace('Anexo: III','Anexo: V'),self.base.replace('Receita com ISS retido (SN): 0','Receita com ISS retido (SN): 5'),self.base.replace('11/2026','11/2027')):
            report=adjust.proposal(base,Decimal(600),adjust.fields(base)['Anexo'])
            self.assertEqual(adjust.read(report)[0],Decimal(600))
            self.assertIsNone(adjust.approve(report,confirmed=True))
            with self.assertRaises(ValueError):jobs.eligible(report)

    def test_invalid_amounts(self):
        for amount in ('-1','1.001','NaN','Infinity'):
            with self.assertRaises(ValueError):adjust.proposal(self.base,Decimal(amount),'III')

    def test_unsupported_annex_preview(self):
        from test_manual_sn import SN
        from das_report import parse
        text=SN.replace('Anexo I - Comércio','Anexo IV - Serviços')
        with self.assertRaises(ValueError):parse(text)
        data=parse(text,preview=True)
        self.assertIsNone(data['calculation'])
        self.assertEqual(data['annex_hint'],'IV')
        self.assertEqual(data['revenue'],Decimal(1000))
