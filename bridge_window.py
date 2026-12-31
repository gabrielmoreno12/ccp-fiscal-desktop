"""Modeless local Bridge monitoring window."""
from datetime import datetime
from decimal import Decimal
import time
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QTabWidget,QLineEdit,QMessageBox
from bridge_job import active,status,cancel
from bridge_monitor import events,pending

LABELS={'received':'Recebido','profile-required':'Aguardando perfil','profile-confirmed':'Perfil confirmado','pgdas-opened':'Abertura solicitada','manual-check':'Conferência manual','blocked':'Bloqueado','paused':'Pausado','cancelled':'Encerrado'}

class BridgeWindow(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle('CCP Fiscal | Monitor Bridge')
        self.resize(1000,650)
        self.setMinimumSize(650,420)
        layout=QVBoxLayout(self)
        title=QLabel('Monitor Bridge | PGDAS-D');title.setObjectName('heading');layout.addWidget(title)
        self.current=QLabel();self.current.setWordWrap(True);layout.addWidget(self.current)
        bar=QHBoxLayout();layout.addLayout(bar)
        self.search=QLineEdit();self.search.setPlaceholderText('Filtrar histórico e documentos');bar.addWidget(self.search,1)
        refresh=QPushButton('Atualizar');bar.addWidget(refresh);refresh.clicked.connect(self.refresh)
        self.stop=QPushButton('Encerrar pacote');bar.addWidget(self.stop);self.stop.clicked.connect(self.stop_job)
        self.tabs=QTabWidget();layout.addWidget(self.tabs,1)
        self.history=self.table(['Horário','Pacote','Etapa','Detalhes'])
        self.files=self.table(['Recebido','Documento','Origem','Situação'])
        self.tabs.addTab(self.history,'Histórico')
        self.tabs.addTab(self.files,'Fila de PDFs')
        self.footer=QLabel();self.footer.setWordWrap(True);layout.addWidget(self.footer)
        self.search.textChanged.connect(self.refresh)
        self.timer=QTimer(self);self.timer.timeout.connect(self.refresh)
        self.timer.start(2000)
    def table(self,headers):
        t=QTableWidget(0,len(headers));t.setHorizontalHeaderLabels(headers)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setAlternatingRowColors(True)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        t.horizontalHeader().setStretchLastSection(True)
        t.setColumnWidth(0,155);t.setColumnWidth(1,200);t.setColumnWidth(2,210)
        return t
    def fill(self,t,rows):
        q=self.search.text().casefold()
        rows=[r for r in rows if q in ' '.join(map(str,r)).casefold()]
        old=t.verticalScrollBar().value()
        t.setUpdatesEnabled(False)
        try:
            t.setRowCount(len(rows))
            for i,row in enumerate(rows):
                for k,value in enumerate(row):
                    item=QTableWidgetItem(str(value));item.setToolTip(str(value));t.setItem(i,k,item)
        finally:t.setUpdatesEnabled(True);t.verticalScrollBar().setValue(old)
    def refresh(self,*_):
        if not self.isVisible() and self.sender() is self.timer:return
        try:
            j=active()
            self.stop.setEnabled(bool(j))
            if j:
                s=status(j['id']) or {}
                age=max(0,int(time.time()-s['time'])) if s.get('time') else None
                amount=format(Decimal(j['das']),',.2f').replace(',','X').replace('.',',').replace('X','.')
                self.current.setText(f"{j['cnpj']} | {j['period']} | DAS R$ {amount} | {LABELS.get(s.get('stage'),'Aguardando Chrome')} | "+(f'Último retorno há {age}s' if age is not None else 'Sem retorno')+f" | Expira em {max(0,int(j['expires']-time.time()))}s")
            else:self.current.setText('Nenhum pacote ativo. Histórico disponível abaixo.')
            from bridge_monitor import UI_MAX_WAIT
            history=events(max_wait=UI_MAX_WAIT);files=pending()
            stamp=lambda x:datetime.fromtimestamp(x).strftime('%d/%m/%Y %H:%M:%S') if x else '—'
            self.fill(self.history,[(stamp(t),job,LABELS.get(stage,stage),detail) for t,job,stage,detail in history])
            self.fill(self.files,[(stamp(t),name,path,state) for t,name,path,state in files])
            self.footer.setText(f'{len(files)} PDFs na fila | {len(history)} eventos recentes | Atualização a cada 2 segundos. Último retorno não equivale a conexão ativa.')
        except Exception as exc:self.footer.setText('Falha na consulta local: '+type(exc).__name__)
    def stop_job(self):
        if QMessageBox.question(self,'Encerrar','Encerrar o pacote piloto ativo?')==QMessageBox.StandardButton.Yes:
            try:cancel();self.refresh()
            except OSError as exc:self.footer.setText(str(exc))
