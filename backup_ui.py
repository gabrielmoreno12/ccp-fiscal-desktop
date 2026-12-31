"""Backup dialog. Heavy disk access runs outside the GUI thread."""
from pathlib import Path
from queue import SimpleQueue
from threading import Thread

from PySide6.QtCore import QTimer,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog,QComboBox,QVBoxLayout,QHBoxLayout,QLabel,
    QPushButton,QFileDialog,QMessageBox,QApplication)
import bridge_job
import fiscal_backup as backup


def idle(w):
    return (not w.busy and not w.update_busy and w.das_button.isEnabled()
            and not w.archiving() and not w.lot_pending() and not bridge_job.active())


def install(w):
    w.backup_running=False
    w.backup_thread=None
    timer=QTimer(w)
    w.daily_timer=timer
    verified={}
    def start():
        if w.backup_running or QApplication.activeModalWidget() or not idle(w):return
        w.backup_running=True
        timer.setInterval(3600000)
        base=w.base
        output=w.q
        def task():
            try:
                backup.daily(base,verified)
                output.put(('backup_end',True))
            except Exception:output.put(('backup_end',False))
        worker=Thread(target=task,daemon=True)
        w.backup_thread=worker
        worker.start()
    timer.timeout.connect(start)
    timer.start(15000)


def show(w):
    if w.backup_running or not idle(w):
        QMessageBox.information(w,'Backups','Aguarde o fim das consultas, envios, gravações e atualizações.')
        return
    dialog=Backups(w)
    dialog.exec()
    dialog.deleteLater()


class Backups(QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.base=w.base
        self.setWindowTitle('Backups e recuperação')
        self.resize(720,410)
        self.waiting=False
        self.results=SimpleQueue()
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.receive)
        box=QVBoxLayout(self)
        title=QLabel('Backups do Desktop')
        title.setObjectName('heading')
        box.addWidget(title)
        for message in (
          'O Desktop mantém até sete cópias diárias locais. As cópias manuais e anteriores à restauração ficam guardadas até você removê-las.',
          'Os dados fiscais ficam sem criptografia na pasta escolhida. Guarde uma cópia em local restrito. Certificados, senhas e PDFs ou XMLs das pastas externas ficam de fora.'):
            label=QLabel(message)
            label.setWordWrap(True)
            box.addWidget(label)
        self.copies=QComboBox()
        self.copies.currentIndexChanged.connect(self.choose)
        box.addWidget(self.copies)
        def buttons(items):
            bar=QHBoxLayout()
            for title,action in items:
                b=QPushButton(title)
                b.clicked.connect(action)
                bar.addWidget(b)
            box.addLayout(bar)
        buttons([('Criar backup',self.create),('Localizar cópia',self.browse),('Abrir pasta',self.open_folder)])
        box.addWidget(QLabel('Restaurar um item da cópia selecionada'))
        self.component=QComboBox()
        box.addWidget(self.component)
        self.message=QLabel()
        self.message.setWordWrap(True)
        box.addWidget(self.message,1)
        buttons([('Verificar integridade',self.verify),('Restaurar item',self.restore),('Fechar',self.reject)])
        self.reload()

    def reload(self,extra=None):
        self.copies.clear()
        paths=[p.parent for p in backup.folder(self.base).glob('*/manifesto.json') if not p.parent.is_symlink()]
        for p in sorted(paths,key=lambda f:f.stat().st_mtime,reverse=True):
            self.copies.addItem(p.name,str(p))
        if extra:
            if self.copies.findData(str(extra))<0:self.copies.addItem(extra.name,str(extra))
            self.copies.setCurrentIndex(self.copies.findData(str(extra)))
        if not self.copies.count():self.message.setText('Ainda não há cópias locais.')

    def choose(self):
        self.component.clear()
        if not self.copies.currentData():return
        p=Path(self.copies.currentData())
        try:
            files=backup.read(p/backup.MANIFEST)['files']
            for name,label in backup.LABELS.items():
                if name in files:self.component.addItem(label,name)
            self.message.setText('Pasta — '+str(p))
        except Exception:self.message.setText('Não foi possível ler o manifesto da cópia.')

    def browse(self):
        chosen=QFileDialog.getExistingDirectory(self,'Escolha a pasta que contém manifesto.json')
        if chosen:self.reload(Path(chosen))

    def open_folder(self):
        path=self.copies.currentData() or backup.folder(self.base)
        Path(path).mkdir(parents=True,exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def create(self):
        root=backup.folder(self.base)
        root.mkdir(parents=True,exist_ok=True)
        chosen=QFileDialog.getExistingDirectory(self,'Destino da nova cópia',str(root))
        if chosen:self.work('create',lambda:backup.snapshot(self.base,destination=Path(chosen)))

    def verify(self):
        if self.copies.currentData():
            path=Path(self.copies.currentData())
            self.work('verify',lambda:backup.verify(path))

    def restore(self):
        if not self.component.currentData():return
        name=self.component.currentData()
        path=Path(self.copies.currentData())
        action=('Acrescenta registros ausentes e preserva os atuais. Filas fiscais antigas exigem revisão.' if
                name in (*backup.TABLES,backup.LEDGER) else 'Substitui os dados atuais deste item.')
        if QMessageBox.question(self,'Restaurar backup',
            f'{self.component.currentText()} · {path.name}\n{action}\nUma cópia de segurança será criada. O Desktop fechará após a restauração. Continuar?',
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        if not idle(self.parent()):
            self.message.setText('Aguarde a conclusão das operações em andamento.')
            return
        self.work('restore',lambda:backup.restore(self.base,path,name))

    def work(self,action,fn):
        self.waiting=True
        self.setEnabled(False)
        self.message.setText('Verificando arquivos…')
        def run():
            try:self.results.put((action,fn()))
            except Exception as exc:
                self.results.put(('error',str(exc) if type(exc) is ValueError else type(exc).__name__))
        self.timer.start(100)
        Thread(target=run,daemon=True).start()

    def receive(self):
        if self.results.empty():return
        self.timer.stop()
        self.waiting=False
        self.setEnabled(True)
        action,result=self.results.get()
        if action=='error':self.message.setText('Operação interrompida — '+result)
        elif action=='create':
            self.reload(result)
            self.message.setText('Cópia verificada em '+str(result))
        elif action=='verify':self.message.setText(f'Integridade verificada em {len(result)} arquivos.')
        elif action=='restore':
            QMessageBox.information(self,'Restauração concluída','Reabra o Desktop. Cópia anterior em '+str(result))
            self.accept()
            QApplication.quit()

    def reject(self):
        if not self.waiting:super().reject()
