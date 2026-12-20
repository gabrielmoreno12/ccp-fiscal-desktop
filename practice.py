"""Isolated desktop exercise. Fixed fixtures only, no job, portal or database."""
from tempfile import TemporaryDirectory
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPdfWriter, QPainter, QFont
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget,
    QTableWidgetItem, QHeaderView, QPushButton, QAbstractItemView)

SAMPLES=(('Empresa fictícia A','120,00','120,00'),('Empresa fictícia B','85,00','90,00'),
         ('Empresa fictícia C','340,00','340,00'))


def sample_pdf(path,kind,name):
    pdf=QPdfWriter(str(path))
    pdf.setResolution(96)
    painter=QPainter(pdf)
    if not painter.isActive():raise OSError('PDF indisponível')
    try:
        painter.setFont(QFont('Arial',17))
        painter.drawText(40,80,'SIMULAÇÃO • SEM VALOR FISCAL')
        painter.drawText(40,155,kind+' de exemplo')
        painter.drawText(40,215,name)
        painter.drawText(40,275,'Nenhuma transmissão realizada.')
    finally:
        painter.end()


class Practice(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('Treinamento offline')
        self.resize(840,365)
        self.tmp=TemporaryDirectory(prefix='ccp-simulacao-',ignore_cleanup_errors=True)
        self.clock=QTimer(self)
        self.clock.timeout.connect(self.step)
        self.index=0
        self.phase=0
        box=QVBoxLayout(self)
        title=QLabel('Simulação de lote')
        title.setObjectName('heading')
        box.addWidget(title)
        desc=QLabel('Dados fictícios • Sem e-CAC, certificado ou envio real. Os PDFs de exemplo são temporários.')
        desc.setWordWrap(True)
        box.addWidget(desc)
        self.table=QTableWidget(len(SAMPLES),5)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalHeaderLabels(['Empresa','DAS proposto','Portal simulado','Recibo','Guia DAS'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for i,values in enumerate(SAMPLES):
            for j,value in enumerate((*values,'—','—')):self.table.setItem(i,j,QTableWidgetItem(value))
        box.addWidget(self.table)
        self.note=QLabel('A empresa B tem uma diferença de 5,00. A simulação deve bloqueá-la.')
        box.addWidget(self.note)
        bar=QHBoxLayout()
        self.run=QPushButton('Iniciar simulação')
        self.run.setObjectName('primary')
        self.run.clicked.connect(self.toggle)
        bar.addWidget(self.run)
        view=QPushButton('Ver PDFs de exemplo')
        view.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(self.tmp.name)))
        bar.addWidget(view)
        close=QPushButton('Sair do treinamento')
        close.clicked.connect(self.reject)
        bar.addWidget(close)
        box.addLayout(bar)
        self.finished.connect(self.cleanup)

    def cleanup(self,*_):
        self.clock.stop()
        self.tmp.cleanup()

    def toggle(self):
        if self.clock.isActive():
            self.clock.stop()
            self.run.setText('Continuar')
        else:
            self.clock.start(850)
            self.run.setText('Pausar')

    def step(self):
        if self.index>=len(SAMPLES):return
        name,expected,reported=SAMPLES[self.index]
        self.table.selectRow(self.index)
        if expected!=reported:
            self.table.item(self.index,3).setText('Divergência')
            self.table.item(self.index,4).setText('Bloqueada')
            self.note.setText(name+' • Valores divergentes. Nenhum PDF gerado.')
            self.index+=1
        else:
            kind=('Recibo PGDAS','Guia DAS')[self.phase]
            path=Path(self.tmp.name)/f'SIMULACAO-{self.index+1}-{kind}.pdf'
            try:sample_pdf(path,kind,name)
            except OSError:
                self.clock.stop()
                self.note.setText('Não foi possível gerar o PDF temporário.')
                self.run.setText('Tentar novamente')
                return
            self.table.item(self.index,3+self.phase).setText('Simulado')
            self.note.setText(name+' • '+kind+' de exemplo gerado.')
            self.phase=1-self.phase
            if not self.phase:self.index+=1
        if self.index==len(SAMPLES):
            self.clock.stop()
            self.run.setEnabled(False)
            self.run.setText('Finalizado')
            self.note.setText('Duas empresas simuladas e uma divergência bloqueada. Nenhum envio real.')
