import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import rba

CNPJ='12345678000199'
PERIOD='11/2026'

def document(source='dominio', amount='100,00', revision=1, stamp='01/12/2026 12:00:00'):
    identity = 'CNPJ: 12.345.678/0001-99\nPeríodo: 11/2026' if source=='dominio' else (
        'Declaração Retificadora\nCNPJ Matriz: 12.345.678/0001-99\n'
        'Período de Apuração: 01/11/2026 a 30/11/2026\n'
        f'Número da Declaração: 12345678202611{revision:03d}\nData de Transmissão: {stamp}')
    return (identity+'\nEmpresa: Empresa teste\nReceita bruta acumulada no ano-calendário\n'
        f'corrente (RBA) {amount} 0,00 {amount}\n'
        'Receita bruta acumulada no ano-calendário anterior (RBAA) 50,00 0,00 50,00\n'
        'ao período de apuração (RBT12) 200,00 0,00 200,00\n11/2026 10,00 0,00 10,00')

def record(source='dominio', **kwargs):
    result=rba.parse(document(source, **kwargs),source)
    result.update(path=source+'.pdf',sha256=source)
    return result

class RbaTests(unittest.TestCase):
    def test_metrics_and_cent_signed(self):
        a=record()
        b=record('pgdas',amount='100,01')
        self.assertEqual((a['RBA'],a['RBAA'],a['RBT12']),(10000,5000,20000))
        row,=rba.compare(PERIOD,[a,b])
        self.assertEqual((row['status'],row['diff'],row['change']),('Divergente',1,'Nova'))
        self.assertEqual(b['months'][PERIOD],1000)
        row2,=rba.compare(PERIOD,[a,record('pgdas',amount='99,99')],previous=[row])
        self.assertEqual((row2['diff'],row2['change']),(-1,'Alterada'))

    def test_last_revision_not_filename(self):
        original=record('pgdas',amount='120,00')
        correction=record('pgdas',amount='100,00',revision=2,stamp='02/12/2026 12:00:00')
        correction['path']='earlier-name.pdf'
        row,=rba.compare(PERIOD,[record(),correction,original])
        self.assertEqual(row['status'],'Sem diferença')
        self.assertEqual(row['pgdas']['number'],'12345678202611002')
        correction['transmission']='2026-11-01T12:00:00'
        self.assertIn('conflitantes',rba.choose([original,correction],'pgdas')[1])

    def test_pending_invalid_duplicate_and_wrong_identity(self):
        a=record()
        b=record('pgdas')
        conflict=record('pgdas',amount='100,01')
        row,=rba.compare(PERIOD,[a,b,conflict])
        self.assertEqual(row['status'],'Pendente')
        self.assertIn('conflitantes',row['reason'])
        self.assertIn('ausente',rba.compare(PERIOD,[a])[0]['reason'])
        b['period']='10/2026'
        self.assertTrue(any('incompatível' in r['reason'] for r in rba.compare(PERIOD,[a,b])))
        broken=record('pgdas');broken['number']=None
        self.assertIn('conflitantes',rba.choose([b,broken],'pgdas')[1])

    def test_receipt_rbt12_rbaa_do_not_replace_rba(self):
        for text in (document('pgdas').replace('corrente (RBA)','corrente (RBAA)'),
                     'Recibo de entrega\n'+document('pgdas'),
                     document('pgdas').replace('100,00 0,00 100,00','100,00 0,00 99,00')):
            self.assertIn('error',rba.parse(text,'pgdas'))

    def test_history_export_and_reprocess(self):
        with tempfile.TemporaryDirectory() as temp,patch.dict(os.environ,LOCALAPPDATA=temp):
            rows=rba.compare(PERIOD,[record(),record('pgdas',amount='100,01')])
            first=rba.save(PERIOD,rows)
            rows2=rba.compare(PERIOD,[record(),record('pgdas')],previous=rows)
            rba.save(PERIOD,rows2)
            runs=rba.history(PERIOD)
            self.assertEqual(len(runs),2)
            self.assertEqual(runs[0]['rows'][0]['change'],'Resolvida')
            txt=rba.export(PERIOD,rows,first)
            self.assertIn('+0,01',txt)
            self.assertIn('12345678202611001',txt)
            self.assertIn('SHA256',txt)
            self.assertEqual(txt.encode('utf8').decode('utf8'),txt)
            self.assertFalse(rba.history('10/2026'))

    def test_pdf_normal_entry_and_unreadable(self):
        from reportlab.pdfgen.canvas import Canvas
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'arbitrary.pdf'
            pdf=Canvas(str(path))
            t=pdf.beginText(30,780)
            for line in document('pgdas').splitlines():
                t.textLine(line)
            pdf.drawText(t);pdf.save()
            result=rba.import_pdf(path,'pgdas')
            self.assertNotIn('error',result)
            self.assertEqual(result['RBA'],10000)
            path.write_bytes(b'%PDF-broken')
            self.assertIn('error',rba.import_pdf(path,'pgdas'))

    def test_wrapped_pgdas_and_transmission(self):
        text=document('pgdas').split('Receita bruta acumulada')[0].replace(
            'Data de Transmissão','Data e horário da transmissão da Declaração')
        text+=('Receita Bruta do PA (RPA) - Competência 15,00 0,00 15,00\n'
               'Receita bruta acumulada no ano-calendário corrente\n 90,00 10,00 100,00\n(RBA)\n'
               'Receita bruta acumulada no ano-calendário anterior\n 40,00 10,00 50,00\n(RBAA)\n'
               'Receita bruta acumulada nos doze meses anteriores\n110,00 10,00 120,00\nao PA (RBT12)\n'
               '2.2) Receitas Brutas Anteriores (R$)\n2.2.1) Mercado Interno\n09/2026 40,0010/2026 40,00\n'
               '2.2.2) Mercado Externo\n09/2026 0,0010/2026 5,00\n')
        d=rba.parse(text,'pgdas')
        self.assertEqual((d['RBA'],d['RBAA'],d['RBT12']),(10000,5000,12000))
        self.assertEqual(d['transmission'],'2026-12-01T12:00:00')
        self.assertEqual(d['months'],{'09/2026':4000,'10/2026':4500,PERIOD:1500})
        with self.assertRaises(ValueError):
            rba.parse(text+'\nPeríodo de Apuração: 01/10/2026 a 31/10/2026','pgdas')
        self.assertIn('error',rba.parse('Rascunho\n'+text,'pgdas'))

    def test_portal_expects_latest_pdf(self):
        index=dict(source='portal-index',period=PERIOD,cnpj=CNPJ,path='index.json',number='12345678202611002')
        row,=rba.compare(PERIOD,[record(),record('pgdas'),index])
        self.assertIn('última declaração',row['reason'])
        a,b=record('pgdas'),record('pgdas',stamp='03/12/2026 00:00:00')
        a['number']=b['number']=None
        self.assertEqual(rba.choose([b,a],'pgdas')[0],b)

    def test_panel_reprocess_and_das_menu(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,LOCALAPPDATA=tmp,QT_QPA_PLATFORM='offscreen'):
            from PySide6.QtWidgets import QApplication,QMenu,QTableWidgetItem
            from app import Window,DAS_RECORD
            from rba_ui import company_menu
            from unittest.mock import MagicMock
            qt=QApplication.instance() or QApplication([])
            import backup_ui
            with patch.object(Window,'check_updates'), patch('backup_ui.confirm_close',return_value='wait'), \
                    patch('PySide6.QtWidgets.QMessageBox.warning',side_effect=lambda *a:self.fail(str(a[2]))), \
                    patch('PySide6.QtWidgets.QMessageBox.information'):
                host=Window()
                try:
                    host.das_month.setCurrentText('11')
                    host.das_year.setValue(2026)
                    panel=host.rba_panel
                    panel.period.setText(PERIOD)
                    panel.evidence=[record(),record('pgdas',amount='99,99')]
                    panel.run()
                    self.assertEqual(panel.table.item(0,4).text(),'-0,01')
                    panel.queue.put(('pgdas',[record('pgdas',revision=2)]))
                    panel.consume()
                    panel.run()
                    self.assertEqual(panel.history.count(),2)
                    self.assertEqual(panel.table.item(0,6).text(),'Resolvida')
                    from PySide6.QtWidgets import QDialog, QLineEdit
                    panel.table.setCurrentCell(0,2)
                    def edit(dialog):
                        dialog.findChildren(QLineEdit)[0].setText('1.234,56')
                        return 1
                    with patch.object(QDialog, 'exec', edit):
                        panel.edit_button.click()
                    self.assertIn('manual',panel.table.item(0,2).text())
                    self.assertEqual(panel.table.item(0,4).text(),'-1.134,56')
                    with patch.object(QDialog, 'exec', return_value=2):
                        panel.edit_button.click()
                    self.assertEqual(panel.table.item(0,4).text(),'0,00')
                    grid=host.das_table
                    grid.setRowCount(1)
                    cell=QTableWidgetItem('Exemplo')
                    cell.setData(DAS_RECORD,['CNPJ: '+CNPJ,'Pendente'])
                    grid.setItem(0,0,cell)
                    pos=grid.visualItemRect(cell).center()
                    toggle=MagicMock()
                    class TestMenu(QMenu):
                        choice = 0
                        def exec(self, pos):
                            return self.actions()[self.choice]
                    with patch('PySide6.QtWidgets.QMenu', TestMenu):
                        company_menu(host,grid,pos,toggle)
                    self.assertEqual(qt.clipboard().text(),CNPJ)
                    TestMenu.choice = 1
                    with patch('PySide6.QtWidgets.QMenu', TestMenu):
                        company_menu(host,grid,pos,toggle)
                    toggle.setChecked.assert_called_once_with(True)
                    self.assertIn('RBT12 · R$ 200,00',host.das_detail.toPlainText())
                finally:
                    host.close()
                    backup_ui.release(host)
                    host.deleteLater()
                    qt.processEvents()

    def test_manual_snapshot_restore_and_source_change(self):
        import rba_audit
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp):
            d, p = record(), record('pgdas', amount='100,01')
            rba.save(PERIOD, rba.compare(PERIOD, [d, p], [dict(cnpj='00000000000002', alias='Outra')]))
            original = rba.history(PERIOD)[0]
            for invalid in ('', '-1', '1.50', '1,001', 'NaN', '1e2'):
                with self.assertRaises(rba.InvalidAmount):
                    rba.adjust(PERIOD, original['id'], CNPJ, invalid)
            rba.adjust(PERIOD, original['id'], CNPJ, '100,01', 'Revisão')
            run, old = rba.history(PERIOD)
            self.assertEqual(old, original)
            self.assertEqual(run['rows'][0], old['rows'][0])
            row = run['rows'][1]
            self.assertEqual((row['diff'], row['change'], row['dominio']['RBA']), (0, 'Resolvida', 10000))
            self.assertIn('Revisão', rba.export(PERIOD, run['rows'], run['stamp']))
            self.assertIn('antes do ajuste', str(rba_audit.warnings([(CNPJ, PERIOD)])))
            with self.assertRaises(ValueError):
                rba.adjust(PERIOD, old['id'], CNPJ, '1')
            repeated, = rba.compare(PERIOD, [d,p], previous=run['rows'])
            self.assertEqual(repeated['diff'], 0)
            changed, = rba.compare(PERIOD, [dict(d,sha256='new'),p], previous=run['rows'])
            self.assertEqual(changed['diff'], 1)
            rba.adjust(PERIOD, run['id'], CNPJ, None)
            restored = rba.history(PERIOD)[0]['rows'][1]
            self.assertEqual(restored['diff'], 1)
            self.assertNotIn('manual', restored)

    def test_manual_zero_without_dominio(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp):
            rba.save(PERIOD, rba.compare(PERIOD, [record('pgdas')]))
            rba.adjust(PERIOD, rba.history(PERIOD)[0]['id'], CNPJ, '0')
            row, = rba.history(PERIOD)[0]['rows']
            self.assertEqual(row['diff'], 10000)
            self.assertIsNone(row['dominio'])
            self.assertIn('PDF ausente', row['reason'])
            self.assertIn('RBA manual', rba.export(PERIOD,[row],''))
            conflict, = rba.compare(PERIOD, [record(),record(amount='1,00')])
            self.assertFalse(rba.can_edit(conflict))

    def test_49_synthetic_companies(self):
        evidence=[]
        for i in range(49):
            for source in ('dominio','pgdas'):
                r=record(source,amount='100,01' if source=='pgdas' and i<3 else '100,00')
                r['cnpj']=str(10000000000000+i)
                evidence.append(r)
        rows=rba.compare(PERIOD,evidence)
        self.assertEqual([sum(r['status']==s for r in rows) for s in ('Divergente','Sem diferença','Pendente')],[3,46,0])

if __name__=='__main__':
    unittest.main()
