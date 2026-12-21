"""Offline RC test runner. The Desktop never switches its own profile."""
from datetime import datetime
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from document_library import new_file
from homologacao import CHECKS, MANUAL, OUTPUT
from updater import APP_LABEL, APP_TAG


def read_results(path):
    results=[]
    if not path.exists():
        return results
    if path.is_symlink() or path.stat().st_size>65536:
        raise ValueError()
    data=path.read_bytes()
    # The worker flushes a newline per case. A final unfinished record is never accepted.
    for line in data.split(b'\n')[:-1]:
        row=json.loads(line.decode('utf-8'))
        if (len(results)>=len(CHECKS) or type(row) is not dict
                or set(row)!={'module','version','ok','ms','evidence'}
                or row['version']!=APP_TAG or row['module']!=CHECKS[len(results)][0]
                or type(row['ok']) is not bool or type(row['ms']) not in (float,int)
                or not 0<=row['ms']<=1e7 or not math.isfinite(row['ms'])
                or type(row['evidence']) is not str or not 1<=len(row['evidence'])<=500
                or not row['evidence'].isprintable()):
            raise ValueError()
        results.append(row)
    return results


class Center(QWidget):
    def __init__(self):
        super().__init__()
        self.temp=None
        self.report=''
        self.process=QProcess(self)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.on_error)
        self.poll=QTimer(self)
        self.poll.setInterval(150)
        self.poll.timeout.connect(self.refresh)
        box=QVBoxLayout(self)
        box.setContentsMargins(22,18,22,16)
        box.setSpacing(10)
        title=QLabel('Central de homologação')
        title.setObjectName('heading')
        box.addWidget(title)
        hint=QLabel(APP_LABEL+'   ·   Testes locais com dados fictícios, sem acesso ao portal ou aos dados do escritório.')
        hint.setWordWrap(True)
        box.addWidget(hint)
        row=QHBoxLayout()
        self.start_button=QPushButton('Executar testes')
        self.start_button.setObjectName('primary')
        self.start_button.clicked.connect(self.start)
        self.export_button=QPushButton('Exportar relatório')
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export)
        row.addWidget(self.start_button)
        row.addWidget(self.export_button)
        row.addStretch()
        box.addLayout(row)
        self.status=QLabel('Pronto para executar os testes locais.')
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        self.progress=QProgressBar()
        self.progress.setRange(0,len(CHECKS))
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        self.progress.setValue(0)
        box.addWidget(self.progress)
        self.table=QTableWidget(len(CHECKS),4)
        self.table.setHorizontalHeaderLabels(['Módulo','Resultado','Tempo','Evidência'])
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header=self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        box.addWidget(self.table,1)
        self.draw([])
        manual=QLabel('Validação no escritório pendente')
        manual.setObjectName('category')
        box.addWidget(manual)
        note=QLabel('Confira referências fiscais, perfil e certificado, pastas, restauração, temas e reinício. O roteiro completo consta no relatório.')
        note.setWordWrap(True)
        note.setToolTip('\n'.join(MANUAL))
        box.addWidget(note)

    def draw(self,results,ended=False):
        self.progress.setValue(len(results))
        for i,(name,_) in enumerate(CHECKS):
            cells=(name,'Sem resultado' if ended else 'Aguardando','—','—')
            if i<len(results):
                item=results[i]
                duration=f"{item['ms']:.2f} ms".replace('.',',')
                cells=(name,'Passou' if item['ok'] else 'Falhou',duration,item['evidence'])
            for j,value in enumerate(cells):
                cell=QTableWidgetItem(value)
                cell.setToolTip(value)
                self.table.setItem(i,j,cell)

    def start(self):
        if self.temp or self.process.state()!=QProcess.ProcessState.NotRunning:
            return
        self.report=''
        self.export_button.setEnabled(False)
        self.draw([])
        try:
            self.temp=TemporaryDirectory(prefix='ccp-rc-',ignore_cleanup_errors=True)
        except OSError:
            self.status.setText('Sem acesso à pasta temporária. Confira as permissões.')
            return
        self.started=datetime.now().astimezone().isoformat(timespec='seconds')
        self.clock=monotonic()
        self.start_button.setEnabled(False)
        self.status.setText('Iniciando testes em processo isolado…')
        self.process.setWorkingDirectory(self.temp.name)
        args=[] if getattr(sys,'frozen',False) else [str(Path(__file__).with_name('app.py').resolve())]
        self.poll.start()
        self.process.start(sys.executable,args+['--homologacao-offline'])

    def refresh(self):
        if not self.temp:
            return
        if monotonic()-self.clock>90:
            self.poll.stop()
            self.process.kill()
            return
        try:
            results=read_results(Path(self.temp.name)/OUTPUT)
        except (OSError,ValueError):
            return
        if len(results)>self.progress.value():
            self.draw(results)
            self.status.setText(f'Executando testes locais   ·   {len(results)} de {len(CHECKS)} realizados')

    def on_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.finished(-1,QProcess.ExitStatus.CrashExit)

    def finished(self,code,state):
        if not self.temp:
            return
        self.poll.stop()
        try:
            path=Path(self.temp.name)/OUTPUT
            results=read_results(path)
            if results and not path.read_bytes().endswith(b'\n'):
                raise ValueError()
        except (OSError,ValueError):
            results=[]
        self.temp.cleanup()
        self.temp=None
        self.draw(results,ended=True)
        passed=sum(r['ok'] for r in results)
        errors=len(results)-passed
        seconds=monotonic()-self.clock
        if (state!=QProcess.ExitStatus.NormalExit or len(results)!=len(CHECKS)
                or code!=int(bool(errors)) or seconds>90):
            outcome='Execução incompleta ou inválida. Repita os testes.'
        elif errors:
            outcome=f'Revisão necessária. Falhas em {errors} módulo(s).'
        else:
            outcome='Testes locais aprovados. Validação no escritório pendente.'
        self.status.setText(f'{outcome}   ·   {passed}/{len(CHECKS)} passaram   ·   {seconds:.1f} s')
        lines=['CCP Fiscal | Homologação',f'{APP_LABEL} ({APP_TAG})',self.started,
               'Simulação local com dados fictícios. Nenhuma declaração transmitida.',
               self.status.text(),'']
        for i in range(len(CHECKS)):
            lines.append(' | '.join(self.table.item(i,j).text() for j in range(4)))
        lines.extend(['','Verificações manuais pendentes',*['[ ] '+s for s in MANUAL],
                      'A liberação da versão estável depende de revisão e aprovação expressas.'])
        self.report='\n'.join(lines)+'\n'
        self.start_button.setEnabled(True)
        self.export_button.setEnabled(True)

    def export(self):
        if not self.report:
            return
        suggested=datetime.now().strftime('CCP-Homologacao-%Y%m%d-%H%M%S.txt')
        name=QFileDialog.getSaveFileName(self,'Exportar relatório',suggested,'Texto (*.txt)',
                                         options=QFileDialog.Option.DontConfirmOverwrite)[0]
        if not name:
            return
        try:
            with new_file(name) as temp:
                temp.write_text(self.report,encoding='utf-8-sig')
        except OSError:
            QMessageBox.warning(self,'Homologação','Use um nome novo em uma pasta com permissão de gravação.')

    def shutdown(self):
        self.poll.stop()
        if self.process.state()!=QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(3000)
        if self.temp and self.process.state()==QProcess.ProcessState.NotRunning:
            self.temp.cleanup()
            self.temp=None
