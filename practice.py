"""Isolated desktop exercise. Fictitious identities only, no job, portal or database."""
from decimal import Decimal
from tempfile import TemporaryDirectory
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPdfWriter, QPainter, QFont
from PySide6.QtWidgets import (QDialog, QComboBox, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget,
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
    def __init__(self,parent,amounts=()):
        super().__init__(parent)
        self.setWindowTitle('Treinamento offline')
        self.resize(880,450)
        self.tmp=None
        self.clock=QTimer(self)
        self.clock.timeout.connect(self.step)
        self.index=0
        self.phase=0
        box=QVBoxLayout(self)
        title=QLabel('Simulação de lote')
        title.setObjectName('heading')
        box.addWidget(title)
        desc=QLabel('Sem e-CAC, certificado ou envio real. Identidades fictícias e PDFs de exemplo temporários.')
        desc.setWordWrap(True)
        box.addWidget(desc)
        self.amounts=tuple(amounts)
        self.source=QComboBox()
        self.source.addItem('Três empresas fictícias')
        if self.amounts:self.source.addItem(f'Valores do PGDAS-D · {len(self.amounts)} empresas sem identificação')
        self.case=QComboBox()
        self.case.addItems(['Conferir valores','Divergência de 0,01 na primeira empresa',
                            'Interrupção após o primeiro recibo','Falha ao salvar a primeira guia'])
        options=QHBoxLayout()
        options.addWidget(self.source)
        options.addWidget(self.case)
        box.addLayout(options)
        self.table=QTableWidget(0,5)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalHeaderLabels(['Empresa','DAS proposto','Portal simulado','Recibo','Guia DAS'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        box.addWidget(self.table)
        self.note=QLabel()
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        bar=QHBoxLayout()
        self.run=QPushButton('Iniciar simulação')
        self.run.setObjectName('primary')
        self.run.clicked.connect(self.toggle)
        bar.addWidget(self.run)
        restart=QPushButton('Reiniciar')
        restart.clicked.connect(self.reset)
        bar.addWidget(restart)
        view=QPushButton('Ver PDFs de exemplo')
        view.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(self.tmp.name)))
        bar.addWidget(view)
        close=QPushButton('Sair do treinamento')
        close.clicked.connect(self.reject)
        bar.addWidget(close)
        box.addLayout(bar)
        self.finished.connect(self.cleanup)
        self.source.currentIndexChanged.connect(self.reset)
        self.case.currentIndexChanged.connect(self.reset)
        self.reset()

    def reset(self):
        self.clock.stop()
        if self.tmp:self.tmp.cleanup()
        self.tmp=TemporaryDirectory(prefix='ccp-simulacao-',ignore_cleanup_errors=True)
        self.index=self.phase=self.blocked=0
        self.interrupted=False
        self.run.setEnabled(True)
        self.run.setText('Iniciar simulação')
        self.samples=list(SAMPLES)
        info='A empresa B tem diferença de 5,00 e será bloqueada.'
        if self.source.currentIndex():
            self.samples=[]
            for i,value in enumerate(self.amounts,1):
                amount=f'{value:.2f}'.replace('.',',')
                self.samples.append((f'Empresa {i}',amount,amount))
            info='Usando apenas valores locais. O portal simulado começa com os mesmos totais.'
        if self.case.currentIndex()==1:
            name,value,_=self.samples[0]
            other=Decimal(value.replace(',','.'))+Decimal('0.01')
            self.samples[0]=(name,value,str(other).replace('.',','))
        self.note.setText(info+' Mudar as opções reinicia a simulação.')
        self.table.setRowCount(len(self.samples))
        for i,values in enumerate(self.samples):
            for j,value in enumerate((*values,'—','—')):self.table.setItem(i,j,QTableWidgetItem(value))
        self.table.clearSelection()

    def cleanup(self,*_):
        self.clock.stop()
        if self.tmp:self.tmp.cleanup()

    def toggle(self):
        if self.clock.isActive():
            self.clock.stop()
            self.run.setText('Continuar')
        else:
            self.clock.start(850)
            self.run.setText('Pausar')

    def step(self):
        if self.index>=len(self.samples):return
        name,expected,reported=self.samples[self.index]
        self.table.selectRow(self.index)
        self.table.scrollToItem(self.table.item(self.index,0))
        if self.phase and self.case.currentIndex() in (2,3) and not self.interrupted:
            self.clock.stop()
            self.interrupted=True
            self.table.item(self.index,4).setText('Pendente')
            self.note.setText(('Interrupção simulada.' if self.case.currentIndex()==2 else 'Falha de gravação simulada.')+
                              ' O recibo já foi gerado. Retome para gerar somente a guia desta empresa e seguir o lote.')
            self.run.setText('Retomar simulação')
            return
        if expected!=reported:
            self.blocked+=1
            self.table.item(self.index,3).setText('Divergência')
            self.table.item(self.index,4).setText('Bloqueada')
            self.note.setText(name+' • Valores divergentes. Nenhum PDF gerado.')
            self.index+=1
        else:
            kind=('Recibo PGDAS','Guia DAS')[self.phase]
            path=Path(self.tmp.name)/f'SIMULACAO-{self.index+1}-{kind}.pdf'
            try:
                sample_pdf(path,kind,name)
                if not path.is_file() or not path.stat().st_size:raise OSError('PDF indisponível')
            except OSError:
                self.clock.stop()
                self.note.setText('Não foi possível gerar o PDF temporário.')
                self.run.setText('Tentar novamente')
                return
            self.table.item(self.index,3+self.phase).setText('Simulado')
            self.note.setText(name+' • '+kind+' de exemplo gerado.')
            self.phase=1-self.phase
            if not self.phase:self.index+=1
        if self.index==len(self.samples):
            self.clock.stop()
            self.run.setEnabled(False)
            self.run.setText('Finalizado')
            self.note.setText(f'Concluídas: {self.index-self.blocked} · Bloqueadas: {self.blocked} · Nenhum envio real.')
