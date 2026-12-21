"""Acceptance harness. The only real subprocess runs local fixtures."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import homologacao as h
import update_runner


class Acceptance(unittest.TestCase):
    def test_worker_fault_is_sanitized(self):
        def fault(_):
            raise RuntimeError('SENTINELA')
        result=h.run_case(fault,None)
        self.assertFalse(result['ok'])
        self.assertNotIn('SENTINELA',result['evidence'])

    def test_offline_guard(self):
        for event in ('socket.getaddrinfo','socket.connect','socket.sendto'):
            with self.assertRaises(PermissionError):
                h.block_network(event,())

    def test_changed_binary_is_not_launched(self):
        with TemporaryDirectory() as folder, patch('update_runner.subprocess.Popen') as start:
            binary=Path(folder)/'synthetic.exe'
            binary.write_bytes(b'changed')
            with self.assertRaises(OSError):
                update_runner.launch(binary,h.APP_TAG,Path(folder),'0'*64)
            start.assert_not_called()

    def test_results_fail_closed(self):
        from homologacao_ui import read_results
        with TemporaryDirectory() as folder:
            out=Path(folder)/h.OUTPUT
            row=dict(module=h.CHECKS[0][0],version=h.APP_TAG,ms=1,ok=True,evidence='OK')
            out.write_text(json.dumps(row),encoding='utf-8')
            self.assertEqual(read_results(out),[])
            for changes in (dict(version='bad'),dict(module='bad'),dict(ms=-1),dict(ms=float('nan')),
                            dict(ok='false'),dict(evidence='OK\nNova linha')):
                out.write_text(json.dumps(dict(row,**changes))+'\n',encoding='utf-8')
                with self.assertRaises(ValueError):
                    read_results(out)
            out.write_text((json.dumps(row)+'\n')*2,encoding='utf-8')
            with self.assertRaises(ValueError):
                read_results(out)

    def test_center_runs_offline_exports_and_detects_crash(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtTest import QTest
        from PySide6.QtCore import QProcess
        from homologacao_ui import Center
        with TemporaryDirectory() as folder, patch.dict(os.environ,LOCALAPPDATA=folder,QT_QPA_PLATFORM='offscreen'):
            qt=QApplication.instance() or QApplication([])
            base=Path(folder)/'CCP-NFSe'
            base.mkdir()
            sentinel=base/'empresas.json'
            sentinel.write_bytes(b'SENTINELA')
            center=Center()
            try:
                center.resize(940,600)
                center.show()
                self.assertFalse(center.export_button.isEnabled())
                center.start_button.click()
                self.assertFalse(center.start_button.isEnabled())
                work=Path(center.temp.name)
                center.start()
                self.assertEqual(Path(center.temp.name),work)
                for _ in range(600):
                    QTest.qWait(50)
                    if center.temp is None:
                        break
                self.assertIn('Testes locais aprovados',center.report,center.report)
                self.assertEqual(center.progress.value(),len(h.CHECKS))
                self.assertFalse(work.exists())
                self.assertEqual(list(base.iterdir()),[sentinel])
                self.assertEqual(sentinel.read_bytes(),b'SENTINELA')
                out=Path(folder)/'evidence.txt'
                with patch('homologacao_ui.QFileDialog.getSaveFileName',return_value=(str(out),'txt')):
                    center.export_button.click()
                    with patch('homologacao_ui.QMessageBox.warning') as warning:
                        center.export_button.click()
                        warning.assert_called_once()
                report=out.read_text(encoding='utf-8-sig')
                self.assertEqual(center.report,report)
                for s in (folder,'SENTINELA',h.A,h.B):
                    self.assertNotIn(s,report)
                for item in h.MANUAL:
                    self.assertIn(item,report)
                center.temp=TemporaryDirectory()
                center.finished(1,QProcess.ExitStatus.CrashExit)
                self.assertIn('incompleta',center.report)
                self.assertNotIn('Testes locais aprovados',center.report)
                self.assertEqual(center.progress.value(),0)
            finally:
                center.shutdown()
                center.close()
                center.deleteLater()
                qt.processEvents()
