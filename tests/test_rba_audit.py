import os
import tempfile
import unittest
from unittest.mock import patch

import rba
import rba_audit as audit


PA = '01/2027'
ID = '12345678000199'


def sample():
    data = {m: 10000 for m in audit.periods(PA)}
    return dict(cnpj=ID, dominio=dict(months=data.copy(), RBT12=120000),
                pgdas=dict(months=data, RBT12=120000), diff=0)


class AuditTests(unittest.TestCase):
    def test_year_boundary_and_offsetting(self):
        self.assertEqual(audit.periods('12/2026')[:12], audit.periods(PA)[:12])
        row = sample()
        row['pgdas']['months']['12/2025'] += 1
        row['pgdas']['months']['01/2026'] -= 1
        row['pgdas']['months']['12/2026'] = 100000
        result = audit.audit(PA, row, {})
        self.assertEqual(result['first'], '12/2025')
        self.assertEqual(result['totals']['pgdas'], 120000)
        self.assertEqual(len(result['issues']), 3)

    def test_rebuild_missing_and_compare_rbt12(self):
        row = sample()
        del row['dominio']['months']['01/2026']
        self.assertIsNone(audit.audit(PA, row, {})['totals']['dominio'])
        history = {'01/2026': dict(dominio=dict(months={'01/2026': 10000}))}
        self.assertEqual(audit.audit(PA, row, history)['state'], 'Conferida')
        row['pgdas']['RBT12'] += 1
        self.assertIn('+0,01', str(audit.audit(PA, row, history)['issues']))

    def test_factor_threshold_payroll_and_annex(self):
        self.assertEqual([audit.factor_percent(f, r) for f, r in
                          [(2799,10000),(2800,10000),(0,0),(1,0),(0,1)]], [27,28,1,28,1])
        fields = audit.factor_fields('Folha de Salarios Anteriores (R$)\n' +
            ''.join(m+' 28,00' for m in audit.periods(PA)[:12]) +
            '\n2.3.1) Total de Folhas de Salarios Anteriores (R$) R$ 335,99\nFator r = 0,27 - Anexo V')
        row = sample()
        row['pgdas']['factor_data'] = fields
        result = audit.audit(PA, row, {})
        self.assertEqual(result['factor'], '28% · Anexo III')
        for title in ('Folha mensal', 'Anexo PGDAS-D', 'Fator R (%)'):
            self.assertIn(title, str(result['issues']))
        self.assertFalse(audit.factor_fields('Tabela 1 - Nao sujeitos ao fator "r"'))

    def test_history_before_transmission_partial_batch_and_correction(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp):
            row = sample()
            row['diff'] = 1
            rba.save(PA, [row])
            rba.save(PA, [dict(sample(), cnpj='12345678000200')])
            self.assertTrue(audit.warnings([(ID, '02/2027')]))
            self.assertFalse(audit.warnings([(ID, '12/2026')]))
            self.assertFalse(audit.warnings([('12345678000200', PA)]))
            rba.save(PA, [sample()])
            self.assertFalse(audit.warnings([(ID, '02/2027')]))
