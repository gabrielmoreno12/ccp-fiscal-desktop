import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from decimal import Decimal

import commerce
from batch import Control

ID = '12345678000195'
PA = '12/2026'


def portfolio():
    docs = [dict(nome=name, trimestral=False) for name in
            ['RELATÓRIO SN', 'RECIBO PGDAS', 'GUIA DAS', 'SINTEGRA']]
    return dict(empresas=[dict(cnpj=ID, codigo=1, nome='Exemplo', documentos=docs,
                               regime='SIMPLES NACIONAL', atividade='COMÉRCIO/SERVIÇO')],
                faturamento_informado=[], codigos_compartilhados=[], grupo='Teste')


class CommerceTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=temp, QT_QPA_PLATFORM='offscreen'))
        self.base = Path(temp)
        self.path = self.base/'cadastro_ccp.json'
        self.path.write_text(json.dumps(portfolio()),encoding='utf8')
        self.data, self.profiles = commerce.read(self.path)

    def test_route_xml_and_manual(self):
        cfg = dict(cnpj=ID, month='12',year='2026',format='XML',env='Produção',
                   cert='',password='',out=str(self.base),folders={})
        args = (None,None,Control())
        run = Mock(return_value=dict(rows=[], totals={'NORMAL':Decimal(65)}, complete=True, imported=2))
        profile = self.profiles[ID]
        with patch('sat.sync',return_value=('118',0,[])) as sat, patch('sat_export.export_xml',return_value=3) as export:
            result = commerce.query(self.base,cfg,profile,run,args)
            self.assertEqual(result['imported'],5)
            self.assertIs(result['service'],run.return_value)
            self.assertEqual(result['totals']['NORMAL'],65)
            export.assert_called_once()
            commerce.query(self.base,cfg,dict(profile,atividade='COMÉRCIO'),run,args)
            commerce.query(self.base,cfg,dict(profile,atividade='SERVIÇO'),run,args)
            with self.assertRaises(ValueError):
                commerce.query(self.base,cfg,dict(profile,manual=True),run,args)
            self.assertEqual((sat.call_count,run.call_count),(2,2))

    def test_monthly_scan(self):
        folder = self.base/'01 - Exemplo'/'2026'/'12-26'/'Documentos'
        folder.mkdir(parents=True)
        for name in ('RECIBO PGDAS 12-26.pdf', 'GUIA DAS 11-26.pdf','RELATÓRIO SN 12-26.pdf'):
            (folder/name).write_bytes(b'fake')
        def scan():
            return commerce.scan(self.base,PA,self.data,Control())[0][ID]
        self.assertFalse(scan()['star'])
        with patch('organizer_scan.ler_rpa_pdf',return_value=Decimal(0)):
            self.assertTrue(scan()['star'])
            (folder/'SINTEGRA 12-26.txt').write_text('ok')
            self.assertEqual(scan()['status'],'Concluída')
        self.assertEqual(scan()['status'],'Pendente')
        (folder/'GUIA DAS 12-26.pdf').write_bytes(b'fake')
        self.assertEqual(scan()['status'],'Concluída')

    def test_shared_profile_and_desktop(self):
        from PySide6.QtWidgets import QApplication
        import app, commerce_ui, backup_ui
        commerce.update_profile(self.path,self.data,ID,'COMÉRCIO/SERVIÇO',True)
        data, profiles = commerce.read(self.path)
        self.assertTrue(profiles[ID]['manual'])
        self.assertEqual(data['empresas'],self.data['empresas'])
        with self.assertRaises(ValueError):
            commerce.update_profile(self.path,self.data,ID,'SERVIÇO',False)
        qt = QApplication.instance() or QApplication([])
        with patch.object(app.Window,'check_updates'),patch('backup_ui.confirm_close',return_value='wait'):
            w = app.Window()
            try:
                commerce_ui.load(w,str(self.path))
                w.das_year.setValue(2026)
                w.das_month.setCurrentText('12')
                w.add_manual_companies()
                self.assertEqual(w.sat_companies.itemData(1),ID)
                self.assertEqual(w.das_rows[0][1],'Bloqueado')
                self.assertIn(commerce.TAG,w.das_table.item(0,0).text())
                w.das_table.selectRow(0)
                amounts = {'COMÉRCIO':Decimal(10),'SERVIÇO':Decimal(20)}
                with patch('commerce_ui.input_revenue',return_value=amounts):
                    w.edit_das_revenue()
                self.assertEqual(w.das_table.item(0,2).text(),'30,00')
                self.assertIn('Informado SERVIÇO: 20.00',w.das_rows[0][0])
                w.apply_archive(PA,str(self.base),{ID:dict(status='Pendente',receipt=True,star=True,detail='SINTEGRA')},[])
                self.assertEqual(w.das_table.item(0,7).text(),'Pendente*')
                w.apply_archive(PA,str(self.base),{ID:dict(status='Concluída',receipt=True,star=False,detail='OK')},[])
                self.assertEqual(w.das_rows[0][1],'Concluída')
                w.das_month.setCurrentText('11')
                self.assertEqual(w.das_rows[0][1],'Bloqueado')
            finally:
                w.close()
                backup_ui.release(w)
                from PySide6.QtCore import QEvent
                w.deleteLater()
                qt.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                qt.processEvents()
