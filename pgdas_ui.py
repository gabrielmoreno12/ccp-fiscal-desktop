"""Desktop controls for the shared local PGDAS journal."""
import json
from PySide6.QtCore import QTimer, QSettings
from PySide6.QtWidgets import (QDialog, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QHBoxLayout, QComboBox, QLabel, QPushButton, QFileDialog, QMessageBox, QAbstractItemView,
    QApplication, QCheckBox)
import pgdas_history as ledger
import bridge_monitor as journal


def sound_setting():
    settings=QSettings('CCP','Fiscal')
    option=QCheckBox('Tocar sino ao concluir empresa no PGDAS-D')
    option.setChecked(settings.value('pgdas/bell',True,type=bool))
    option.toggled.connect(lambda on:settings.setValue('pgdas/bell',on))
    return option


def ring():
    import sys
    if sys.platform!='win32':
        QApplication.beep()
        return
    from threading import Thread
    def play():
        try:
            import winsound, math, io, wave
            from array import array
            data=io.BytesIO()
            with wave.open(data,'wb') as audio:
                audio.setparams((1,2,22050,0,'NONE',''))
                samples=array('h')
                for i in range(17640):
                    t=i/22050
                    envelope=min(1,t*250)*math.exp(-7*t)
                    samples.append(int(envelope*(15000*math.sin(2*math.pi*1046*t)+
                                                 4500*math.sin(2*math.pi*2134*t))))
                audio.writeframes(samples.tobytes())
            winsound.PlaySound(data.getvalue(),winsound.SND_MEMORY|winsound.SND_NODEFAULT)
        except Exception:
            # The audio worker can outlive the window and its local profile.
            import logging
            logging.getLogger(__name__).warning('Sino de conclusão indisponível')
    Thread(target=play,daemon=True).start()


def history(parent):
    dialog=QDialog(parent)
    dialog.setWindowTitle('Histórico PGDAS-D')
    dialog.resize(1150,580)
    layout=QVBoxLayout(dialog)
    counts=QLabel()
    layout.addWidget(counts)
    grid=QTableWidget(0,len(ledger.HEADERS))
    grid.setHorizontalHeaderLabels(ledger.HEADERS)
    grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    layout.addWidget(grid)
    layout.addWidget(QLabel('Envio local registra o clique em Transmitir. A confirmação e o arquivamento são etapas separadas.'))
    actions=QHBoxLayout()
    layout.addLayout(actions)
    export=QPushButton('Exportar histórico JSON')
    actions.addWidget(export)
    actions.addStretch()
    scope=QComboBox()
    for label,key in [('Eventos de execução','events'),('Resultados e referências de PDFs','results'),('Eventos e resultados','all')]:
        scope.addItem(label,key)
    actions.addWidget(scope)
    clear=QPushButton('Limpar histórico')
    actions.addWidget(clear)
    last=None
    def refresh():
        nonlocal last
        try:rows=ledger.snapshot(400)
        except Exception:
            counts.setText('Histórico indisponível. Dados podem estar desatualizados.')
            return
        counts.setText('Últimas 400 operações   ·   '+'   ·   '.join(f'{key} {sum(r[7]==key for r in rows)}' for key in ledger.INDICATORS))
        if rows==last:return
        last=rows
        grid.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for k,value in enumerate(row):grid.setItem(i,k,QTableWidgetItem(str(value)))
        grid.resizeColumnsToContents()
    def save():
        path,_=QFileDialog.getSaveFileName(dialog,'Exportar dados fiscais','historico-pgdas.json','JSON (*.json)')
        if not path:return
        try:
            payload=ledger.export()
            with open(path,'w',encoding='utf-8') as f:json.dump(payload,f,ensure_ascii=False,indent=2)
        except Exception:QMessageBox.warning(dialog,'Histórico','Falha ao exportar o histórico.')
    def erase():
        if QMessageBox.question(dialog,'Limpar no Desktop e Bridge',
                f'Apagar {scope.currentText()} de todas as competências? Limpar resultados também remove aprovações manuais. A ação é irreversível. PDFs, bloqueios de envio, conferências e cadastros serão preservados.',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        try:ledger.clear(scope.currentData())
        except Exception as exc:QMessageBox.warning(dialog,'Histórico',str(exc))
        refresh()
    export.clicked.connect(save)
    clear.clicked.connect(erase)
    timer=QTimer(dialog)
    timer.timeout.connect(refresh)
    timer.start(5000)
    refresh()
    dialog.exec()
    timer.stop()
    dialog.deleteLater()


def scan(parent,companies,folder,folders):
    from threading import Thread, Event
    from queue import SimpleQueue
    from bridge_archive import scan_period
    old=getattr(parent,'pgdas_scan',None)
    if old:old.close()
    dialog=QDialog(parent)
    parent.pgdas_scan=dialog
    dialog.setWindowTitle('Conferência dos PDFs na superpasta')
    dialog.resize(980,480)
    layout=QVBoxLayout(dialog)
    layout.addWidget(QLabel('Conferência dos arquivos da competência. Documentos anteriores podem estar presentes mesmo em empresas puladas.'))
    counts=QLabel('Verificando…')
    layout.addWidget(counts)
    grid=QTableWidget(0,7)
    grid.setHorizontalHeaderLabels(['Empresa','CNPJ','PA','Movimento','Recibo PGDAS','Guia DAS','Resultado'])
    grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    layout.addWidget(grid)
    inbox=SimpleQueue()
    stopped=Event()
    def worker():
        try:
            for row in scan_period(companies,folder,folders):
                if stopped.is_set():return
                inbox.put(row)
        finally:inbox.put(None)
    timer=QTimer(dialog)
    valid=0
    def update():
        nonlocal valid
        while not inbox.empty():
            row=inbox.get()
            i=grid.rowCount()
            if row is None:
                timer.stop()
                grid.resizeColumnsToContents()
                if i!=len(companies):counts.setText('Leitura interrompida. Repita a conferência.')
                return
            grid.insertRow(i)
            for col,value in enumerate(row):grid.setItem(i,col,QTableWidgetItem(value))
            valid+=row[-1]=='Documentação completa'
            counts.setText(f'{i+1} de {len(companies)} verificadas   ·   {valid} completas   ·   {i+1-valid} para revisar')
    def close():
        stopped.set()
        timer.stop()
        parent.pgdas_scan=None
        dialog.deleteLater()
    dialog.finished.connect(close)
    timer.timeout.connect(update)
    timer.start(100)
    dialog.show()
    Thread(target=worker,daemon=True).start()
