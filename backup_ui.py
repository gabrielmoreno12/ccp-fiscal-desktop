"""Backup dialog. Heavy disk access runs outside the GUI thread."""
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
import time

from PySide6.QtCore import QTimer,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog,QComboBox,QVBoxLayout,QHBoxLayout,QLabel,
    QPushButton,QFileDialog,QMessageBox,QApplication)
import bridge_job
import fiscal_backup as backup

CLOSE_WAIT=15.0
CANCEL_WAIT=8.0


def idle(w):
    return (not w.busy and not w.update_busy and w.das_button.isEnabled()
            and not w.archiving() and not w.lot_pending() and not bridge_job.active())


def alive(w):
    thread=getattr(w,'backup_thread',None)
    return thread is not None and thread.is_alive()


def join_backup(w, timeout):
    thread=getattr(w,'backup_thread',None)
    if thread is None:
        return True
    deadline=time.monotonic()+float(timeout)
    while thread.is_alive() and time.monotonic()<deadline:
        QApplication.processEvents()
        thread.join(0.05)
    return not thread.is_alive()


def request_cancel(w):
    cancel=getattr(w,'backup_cancel',None)
    if cancel is not None:
        cancel.set()


def release(w, timeout=8.0):
    """Join backup and history threads so the profile files can be removed."""
    if alive(w):
        request_cancel(w)
        join_backup(w, timeout)
    reader=getattr(w,'history_reader',None)
    if reader is not None and reader.is_alive():
        reader.join(3.5)
    if not alive(w):
        w.backup_running=False


def confirm_close(parent):
    box=QMessageBox(parent)
    box.setWindowTitle('Backup em andamento')
    box.setText('Há um backup em andamento. Aguardar a conclusão ou cancelar o backup?')
    wait=box.addButton('Aguardar',QMessageBox.ButtonRole.AcceptRole)
    cancel=box.addButton('Cancelar backup',QMessageBox.ButtonRole.DestructiveRole)
    stay=box.addButton('Continuar no Desktop',QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(wait)
    box.exec()
    clicked=box.clickedButton()
    if clicked is cancel:
        return 'cancel'
    if clicked is stay or clicked is None:
        return 'stay'
    return 'wait'


def unfinished_message(w, joined):
    leftover=backup.temps_remain(w.base)
    if joined and not leftover:
        return 'O backup não foi concluído. Nenhum arquivo parcial ficou na pasta de backups.'
    return ('O backup não foi concluído e ainda está sendo interrompido. '
            'Um arquivo temporário pode permanecer e será limpo na próxima inicialização.')


def install(w):
    w.backup_running=False
    w.backup_thread=None
    w.backup_cancel=Event()
    removed=backup.cleanup_orphans(w.base, backup_running=False)
    if removed:
        w.record('Aplicativo: temporários de backup órfãos removidos: '+str(len(removed)))
    timer=QTimer(w)
    w.daily_timer=timer
    verified={}
    def start():
        if w.backup_running or alive(w) or QApplication.activeModalWidget() or not idle(w):return
        w.backup_running=True
        w.backup_cancel.clear()
        timer.setInterval(3600000)
        base=w.base
        output=w.q
        def task():
            try:
                backup.daily(base,verified,cancel=w.backup_cancel)
                output.put(('backup_end',True))
            except Exception:output.put(('backup_end',False))
        thread=Thread(target=task,daemon=False)
        w.backup_thread=thread
        thread.start()
    timer.timeout.connect(start)
    timer.start(15000)


def show(w):
    if w.backup_running or alive(w) or not idle(w):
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
        paths=[p.parent for p in backup.folder(self.base).glob('*/manifesto.json')
               if not p.parent.is_symlink() and not p.parent.name.startswith('.')]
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
        if chosen:
            cancel=getattr(self.parent(),'backup_cancel',None)
            self.work('create',lambda:backup.snapshot(self.base,destination=Path(chosen),cancel=cancel))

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
        parent=self.parent()
        if parent is not None:
            parent.backup_running=True
            cancel=getattr(parent,'backup_cancel',None)
            if cancel is not None:
                cancel.clear()
        def run():
            try:self.results.put((action,fn()))
            except Exception as exc:
                self.results.put(('error',str(exc) if type(exc) in (ValueError,backup.BackupCancelled) else type(exc).__name__))
        self.timer.start(100)
        thread=Thread(target=run,daemon=False)
        if parent is not None:
            parent.backup_thread=thread
        thread.start()

    def receive(self):
        if self.results.empty():return
        self.timer.stop()
        self.waiting=False
        self.setEnabled(True)
        parent=self.parent()
        if parent is not None:
            parent.backup_running=False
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
