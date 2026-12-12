import os, sys, json, re, queue, threading, time, traceback, platform, subprocess
from pathlib import Path
from datetime import date, datetime, timedelta
from PySide6.QtCore import Qt, QTimer, QUrl, QSize, QPointF, QRectF, QLockFile
from PySide6.QtGui import QFont, QColor, QShortcut, QKeySequence, QDesktopServices, QIcon, QPixmap, QPainter, QPen, QPolygonF, QCursor, QPalette
from PySide6.QtWidgets import *
import credentials
from core import run, HOSTS, valid_cnpj
from report import money
from batch import Control, Cancelled, parse_companies, execute
from updater import check_latest, download_installer, APP_VERSION, APP_TAG
from safety import fiscal_status, backup_settings
from sat import probe, sync

class MoneyLabel(QLabel):
    def setText(self,value):
        super().setText(value)
        self.setCursor(Qt.CursorShape.PointingHandCursor if value.startswith('R$') else Qt.CursorShape.ArrowCursor)
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.text().startswith('R$'):
            self.window().copy_money(self.text())
        super().mouseReleaseEvent(event)

class BlockProgress(QProgressBar):
    def __init__(self):
        super().__init__()
        self.phase=0
        self.animation=QTimer(self)
        self.animation.timeout.connect(self.advance)
        self.animation.start(100)
    def advance(self):
        if self.maximum()==0:
            self.phase=(self.phase+1)%24
            self.update()
    def paintEvent(self,event):
        p=QPainter(self)
        dark=self.window().theme.currentText()=='Escuro' if hasattr(self.window(),'theme') else False
        count=24
        gap=3
        width=max(1,(self.width()-(count-1)*gap)/count)
        ratio=(self.value()-self.minimum())/max(1,self.maximum()-self.minimum())
        for i in range(count):
            active=((i-self.phase)%count<5) if self.maximum()==0 else i<count*max(0,ratio)
            p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(('#60a5fa' if dark else '#315B91') if active else ('#334155' if dark else '#DDE2E9'))); p.drawRoundedRect(QRectF(i*(width+gap),0,width,self.height()),2,2)
        p.end()

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('CCP Fiscal | 0.29'); self.resize(1240,820); self.setMinimumSize(850,600)
        self.base=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'; self.base.mkdir(parents=True,exist_ok=True)
        self.settings=self.base/'configuracoes.json'; self.appearance=self.base/'aparencia.json'; self.logfile=self.base/'diagnostico.txt'
        try: saved=credentials.load(self.settings)
        except Exception: saved={}
        try: ap=json.loads(self.appearance.read_text(encoding='utf-8'))
        except Exception: ap={}
        self.q=queue.Queue(); self.update_busy=False; self.busy=False; self.control=None; self.batch_results={}; self.failed=[]; self.batch_cfg=None; self.result=None; self.saved_cert=saved.get('cert',''); self.fields={}
        central=QWidget(); self.setCentralWidget(central); outer=QHBoxLayout(central); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        side=QFrame(); side.setObjectName('sidebar'); side.setFixedWidth(205); sl=QVBoxLayout(side); sl.setContentsMargins(16,24,16,16)
        brand=QLabel('CCP | Fiscal'); brand.setObjectName('brand'); sl.addWidget(brand); sl.addWidget(QLabel('Central Fiscal')); sl.addSpacing(24)
        self.stack=QStackedWidget(); self.nav={}
        for i,name in [(0,'NF-S Nacional'),(4,'NF-C SAT SEF'),(3,'Consulta em Lote'),(1,'Configurações'),(2,'Diagnóstico')]:
            b=QPushButton(name); b.setCheckable(True); b.clicked.connect(lambda _,j=i:self.navigate(j)); sl.addWidget(b); self.nav[i]=b
        self.update_progress=BlockProgress(); self.update_progress.setFixedHeight(10); self.update_progress.hide(); sl.addWidget(self.update_progress); sl.addStretch(); self.certstatus=QLabel(); self.certstatus.setWordWrap(True); sl.addWidget(self.certstatus); sl.addWidget(QLabel('Desktop • '+APP_TAG)); outer.addWidget(side); outer.addWidget(self.stack,1)
        page=QWidget(); v=QVBoxLayout(page); v.setContentsMargins(24,20,24,16); v.setSpacing(12); self.stack.addWidget(page)
        title=QLabel('Consulta de NFS-e'); title.setObjectName('heading'); v.addWidget(title)
        form=QGridLayout(); prev=date.today().replace(day=1)-timedelta(days=1)
        self.fields['cnpj']=QLineEdit(saved.get('cnpj','')); self.fields['cnpj'].setPlaceholderText('CNPJ do cliente'); self.fields['cnpj'].setMaxLength(18)
        self.fields['month']=QComboBox(); self.fields['month'].addItems([f'{i:02d}' for i in range(1,13)]); self.fields['month'].setCurrentIndex(prev.month-1)
        self.fields['year']=QSpinBox(); self.fields['year'].setRange(2000,2100); self.fields['year'].setValue(prev.year)
        self.operation=QComboBox(); self.operation.addItems(['Somente consultar NFS-e','Consultar e baixar XML'])
        for i,(label,w) in enumerate([('CNPJ do cliente',self.fields['cnpj']),('Mês',self.fields['month']),('Ano',self.fields['year']),('Operação',self.operation)]): form.addWidget(QLabel(label),0,i); form.addWidget(w,1,i)
        form.setColumnStretch(0,2); form.setColumnStretch(3,2); v.addLayout(form)
        actions=QHBoxLayout(); self.go=QPushButton('Executar consulta'); self.go.setObjectName('primary'); self.go.clicked.connect(self.start); actions.addWidget(self.go); b=QPushButton('Abrir pasta'); b.clicked.connect(self.folder); actions.addWidget(b); actions.addStretch(); self.envlabel=QLabel(); actions.addWidget(self.envlabel); v.addLayout(actions)
        self.progress=BlockProgress(); self.progress.setTextVisible(False); self.progress.setFixedHeight(10); self.progress.setRange(0,1); self.progress.setValue(0); v.addWidget(self.progress)
        cards=QHBoxLayout(); self.metrics=[]
        for label in ['Faturamento normal','Notas emitidas','Canceladas','Com retenções']:
            f=QFrame(); f.setObjectName('metric'); l=QVBoxLayout(f); l.addWidget(QLabel(label)); val=MoneyLabel('—'); val.setObjectName('metricValue'); l.addWidget(val); self.metrics.append(val); cards.addWidget(f,1)
        v.addLayout(cards); self.fiscal_indicator=QLabel('Aguardando consulta'); v.addWidget(self.fiscal_indicator); self.summary=QLabel('Aguardando consulta'); self.summary.setWordWrap(True); v.addWidget(self.summary)
        bar=QHBoxLayout(); bar.addWidget(QLabel('Notas fiscais emitidas')); bar.addStretch(); self.filter=QComboBox(); self.filter.addItems(['Todas','Normais','Canceladas','Com retenções','Substituídas','Devoluções','Estornos','A conferir']); self.filter.currentIndexChanged.connect(self.render); bar.addWidget(self.filter); v.addLayout(bar)
        self.table=QTableWidget(0,7); self.table.setHorizontalHeaderLabels(['Número','Emissão','Tomador','Situação','Valor','Retenções','PDF']); self.table.verticalHeader().hide(); self.table.setAlternatingRowColors(True); self.table.setShowGrid(False); self.table.setMouseTracking(True); self.table.cellEntered.connect(lambda row,col:self.table.viewport().setCursor(Qt.CursorShape.PointingHandCursor if col==4 else Qt.CursorShape.ArrowCursor)); self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive); self.table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch)
        for i,w in enumerate([80,110,240,135,145,170,64]):self.table.setColumnWidth(i,w)
        v.addWidget(self.table,1); self.breakdown=QLabel(''); self.breakdown.setWordWrap(True); self.breakdown.setTextFormat(Qt.TextFormat.RichText); self.breakdown.linkActivated.connect(self.copy_money); v.addWidget(self.breakdown); v.addWidget(QLabel('Total gerencial; não equivale necessariamente à base tributável.'))
        settings=QWidget(); sv=QVBoxLayout(settings); sv.setContentsMargins(24,20,24,20); self.stack.addWidget(settings); h=QLabel('Configurações'); h.setObjectName('heading'); sv.addWidget(h)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame); sv.addWidget(scroll); content=QWidget(); scroll.setWidget(content); sections=QVBoxLayout(content); sections.setContentsMargins(0,0,8,0); sections.setSpacing(12)
        def section(title):
            frame=QFrame(); frame.setObjectName('metric'); outer=QVBoxLayout(frame); outer.setContentsMargins(16,12,16,12); label=QLabel(title); label.setStyleSheet('font-weight:600;'); outer.addWidget(label)
            form=QFormLayout(); form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow); form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft); form.setHorizontalSpacing(16); form.setVerticalSpacing(8); outer.addLayout(form); sections.addWidget(frame); return form
        def field(form,key,label,default):
            w=QLineEdit(default); self.fields[key]=w
            if key=='password':w.setEchoMode(QLineEdit.EchoMode.Password)
            if key in ('cert','out'):
                row=QHBoxLayout(); row.addWidget(w,1); b=QPushButton('Procurar…'); b.setMinimumWidth(110); b.clicked.connect(lambda _,k=key:self.choose(k)); row.addWidget(b); form.addRow(label,row)
            else:form.addRow(label,w)
        fl=section('Certificado digital')
        field(fl,'cert','Certificado A1',self.saved_cert); field(fl,'password','Senha','')
        self.remcert=QCheckBox('Lembrar certificado'); self.remcert.setChecked(bool(self.saved_cert)); self.rempw=QCheckBox('Lembrar senha'); self.rempw.setChecked(bool(saved.get('remember_password'))); checks=QHBoxLayout(); checks.addWidget(self.remcert); checks.addWidget(self.rempw); checks.addStretch(); fl.addRow('',checks)
        b=QPushButton('Remover credenciais'); b.clicked.connect(self.remove); fl.addRow('',b)
        fl=section('Configurações fiscais')
        field(fl,'out','Pasta de destino',saved.get('out',str(Path.home()/'Documents'/'CCP-NFSe'))); field(fl,'nsu','NSU inicial — NFS-e','0')
        self.env=QComboBox(); self.env.addItems(list(HOSTS)); self.env.setCurrentText(saved.get('env','Produção')); self.env.currentTextChanged.connect(self.update_status); fl.addRow('Ambiente',self.env)
        fl=section('Aparência')
        self.theme=QComboBox(); self.theme.addItems(['Claro','Escuro']); self.theme.setCurrentText(ap.get('theme','Claro')); fl.addRow('Tema',self.theme)
        self.size=QComboBox(); self.size.addItems(['9','10','12','14','16']); self.size.setCurrentText(str(ap.get('size',12))); fl.addRow('Fonte (pt)',self.size); self.theme.currentTextChanged.connect(self.apply); self.size.currentTextChanged.connect(self.apply)
        fl=section('Atualizações — '+APP_TAG)
        self.update_channel=QComboBox(); self.update_channel.addItems(['Estável','Beta']); self.update_channel.setCurrentText(ap.get('channel','Estável')); fl.addRow('Canal de atualização',self.update_channel); self.update_channel.currentTextChanged.connect(self.apply)
        self.update_button=QPushButton('Verificar atualizações'); self.update_button.clicked.connect(lambda:self.check_updates()); history=QPushButton('Versões anteriores'); history.clicked.connect(lambda:QDesktopServices.openUrl(QUrl('https://github.com/gabrielmoreno12/ccp-fiscal-releases/releases'))); actions=QHBoxLayout(); actions.addWidget(self.update_button,1); actions.addWidget(history,1); fl.addRow('',actions)
        for frame in content.findChildren(QFrame,options=Qt.FindChildOption.FindDirectChildrenOnly):
            for label in frame.findChildren(QLabel):
                if label.text() in ('Certificado A1','Senha','Pasta de destino','NSU inicial — NFS-e','Ambiente','Tema','Fonte (pt)','Canal de atualização'):label.setMinimumWidth(190)
        savebar=QHBoxLayout(); savebar.addStretch(); b=QPushButton('Salvar configurações'); b.setObjectName('primary'); b.clicked.connect(self.save); savebar.addWidget(b); sections.addLayout(savebar); sections.addStretch()
        diag=QWidget(); dl=QVBoxLayout(diag); dl.setContentsMargins(24,20,24,20); self.stack.addWidget(diag); h=QLabel('Funcionamento / erros'); h.setObjectName('heading'); dl.addWidget(h); self.log=QPlainTextEdit(); self.log.setReadOnly(True); dl.addWidget(self.log,1); b=QPushButton('Exportar diagnóstico'); b.clicked.connect(self.export); dl.addWidget(b)
        batch=QWidget(); bl=QVBoxLayout(batch); bl.setContentsMargins(24,20,24,20); self.stack.addWidget(batch)
        h=QLabel('Consulta em lote'); h.setObjectName('heading'); bl.addWidget(h)
        bl.addWidget(QLabel('Informe um CNPJ por linha. Certificado e destino vêm das Configurações.'))
        batch_form=QGridLayout()
        self.batch_month=QComboBox(); self.batch_month.addItems([f'{i:02d}' for i in range(1,13)]); self.batch_month.setCurrentIndex(prev.month-1)
        self.batch_year=QSpinBox(); self.batch_year.setRange(2000,2100); self.batch_year.setValue(prev.year)
        self.batch_operation=QComboBox(); self.batch_operation.addItems(['Somente consultar NFS-e','Consultar e baixar XML'])
        for i,(label,w) in enumerate([('Mês',self.batch_month),('Ano',self.batch_year),('Operação',self.batch_operation)]):batch_form.addWidget(QLabel(label),0,i); batch_form.addWidget(w,1,i)
        batch_form.setColumnStretch(2,1); bl.addLayout(batch_form)
        self.batch_input=QPlainTextEdit(); self.batch_input.setPlaceholderText('Cole os CNPJs aqui'); self.batch_input.setMaximumHeight(130); bl.addWidget(self.batch_input)
        buttons=QHBoxLayout(); self.batch_go=QPushButton('Iniciar lote'); self.batch_go.clicked.connect(lambda:self.start_batch(False)); buttons.addWidget(self.batch_go)
        self.retry=QPushButton('Repetir pendências'); self.retry.setEnabled(False); self.retry.clicked.connect(lambda:self.start_batch(True)); buttons.addWidget(self.retry)
        self.pause=QPushButton('Pausar'); self.pause.setEnabled(False); self.pause.clicked.connect(self.toggle_pause); buttons.addWidget(self.pause)
        self.stop=QPushButton('Cancelar'); self.stop.setEnabled(False); self.stop.clicked.connect(self.cancel_batch); buttons.addWidget(self.stop); bl.addLayout(buttons)
        self.batch_progress=BlockProgress(); self.batch_progress.setFixedHeight(12); bl.addWidget(self.batch_progress); self.batch_status=QLabel('Aguardando'); bl.addWidget(self.batch_status)
        self.batch_table=QTableWidget(0,6); self.batch_table.setHorizontalHeaderLabels(['CNPJ','Empresa','Situação','Notas','XMLs gravados','Faturamento normal']); self.batch_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);
        for i,w in [(0,165),(2,190),(3,65),(4,125),(5,175)]:self.batch_table.setColumnWidth(i,w)
        self.batch_table.setShowGrid(False); self.batch_table.setAlternatingRowColors(True); self.batch_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.batch_table.setMouseTracking(True); self.batch_table.cellEntered.connect(lambda row,col:self.batch_table.viewport().setCursor(Qt.CursorShape.PointingHandCursor if col==5 else Qt.CursorShape.ArrowCursor)); self.batch_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.batch_table.cellDoubleClicked.connect(self.show_batch_result); self.batch_table.cellClicked.connect(lambda row,col:self.copy_cell(self.batch_table,row,col,5)); self.table.cellClicked.connect(lambda row,col:self.copy_cell(self.table,row,col,4)); bl.addWidget(self.batch_table,1)
        bl.addWidget(QLabel('Duplo clique em uma empresa para abrir suas notas. Resultados mantidos nesta sessão.'))
        if self.logfile.exists():self.log.setPlainText(self.logfile.read_text(encoding='utf-8',errors='replace')[-100000:])
        if self.rempw.isChecked() and Path(self.saved_cert).is_file():
            try:self.fields['password'].setText(credentials.password())
            except Exception:self.record('Falha técnica: leitura de credenciais')
        self.fields['cert'].textEdited.connect(lambda _:self.fields['password'].clear()); self.fields['cert'].textChanged.connect(self.update_status)
        for key,delta in [('Ctrl++',1),('Ctrl+=',1),('Ctrl+-',-1)]:QShortcut(QKeySequence(key),self,activated=lambda d=delta:self.size.setCurrentIndex(max(0,min(4,self.size.currentIndex()+d))))
        QShortcut(QKeySequence('Ctrl+0'),self,activated=lambda:self.size.setCurrentText('12'))
        self.build_sat(); self.navigate(0); self.update_status(); self.apply(); self.timer=QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(100); self.record('Aplicativo 0.28 | '+platform.system()); QTimer.singleShot(4000,lambda:self.check_updates(silent=True))
    def check_updates(self, silent=False):
        if self.update_busy or self.busy:
            if not silent:QMessageBox.information(self,'Atualizações','Finalize a consulta atual antes de verificar atualizações.')
            return
        self.update_busy=True; self.update_button.setEnabled(False)
        include_beta=self.update_channel.currentText()=='Beta'
        def worker():
            try:self.q.put(('update_check',check_latest(include_beta),silent))
            except Exception as exc:self.q.put(('update_error',silent,type(exc).__name__+': '+str(exc)[:220]))
        threading.Thread(target=worker,daemon=True).start()
    def on_update_check(self,info,silent):
        self.update_busy=False; self.update_button.setEnabled(True); self.update_progress.hide()
        if not info:
            if not silent:QMessageBox.information(self,'Atualizações','Nenhuma atualização mais recente no canal selecionado.')
            return
        self.record('Aplicativo: atualização '+info['tag']+' disponível')
        if self.busy:
            self.statusBar().showMessage('Atualização disponível: '+info['tag']+'. Verifique após a consulta.',15000)
            return
        notes=(info.get('notes') or 'Correções e melhorias.').strip()[:700]
        reply=QMessageBox.question(self,'Atualização disponível',
            'Nova versão: '+info['tag']+'\nVersão atual: '+APP_TAG+'\n\n'+notes+
            '\n\nDeseja baixar o instalador oficial e verificar sua integridade?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply!=QMessageBox.StandardButton.Yes:return
        self.update_busy=True; self.update_button.setEnabled(False)
        self.statusBar().showMessage('Baixando atualização oficial…'); self.update_progress.setRange(0,0); self.update_progress.show()
        def worker():
            try:
                folder=self.base/'Atualizacoes'
                path=download_installer(info,folder,lambda done,total:self.q.put(('update_progress',done,total)))
                self.q.put(('update_ready',path))
            except Exception as exc:self.q.put(('update_error',False,type(exc).__name__+': '+str(exc)[:220]))
        threading.Thread(target=worker,daemon=True).start()
    def on_update_ready(self,path):
        self.update_busy=False; self.update_button.setEnabled(True); self.update_progress.hide()
        self.statusBar().clearMessage(); self.record('Aplicativo: instalador validado por SHA-256')
        if self.busy:
            QMessageBox.information(self,'Atualização','Instalador salvo em '+path+'; finalize a consulta antes de executar.')
            return
        answer=QMessageBox.question(self,'Atualização pronta',
            'Instalador baixado e verificado por SHA-256.\n\nDeseja iniciar a instalação agora? O aplicativo será encerrado.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer==QMessageBox.StandardButton.Yes:
            try:
                backup_settings(self.base)
                subprocess.Popen([path,'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/CCPRESTART=1'],cwd=str(Path(path).parent),close_fds=True)
            except OSError:
                self.record('Falha técnica: não foi possível executar o instalador')
                QMessageBox.warning(self,'Atualização','Não foi possível iniciar o instalador.')
            else:self.close()
    def copy_money(self,value):
        if not value.startswith('R$'):return
        QApplication.clipboard().setText(value.removeprefix('R
        if not hasattr(self,'copy_notice'):
            self.copy_notice=QLabel('Copiado!',self)
            self.copy_notice.setStyleSheet('background:#23588d;color:white;padding:6px 12px;border-radius:5px;')
            self.copy_timer=QTimer(self); self.copy_timer.setSingleShot(True); self.copy_timer.timeout.connect(self.copy_notice.hide)
        self.copy_notice.adjustSize()
        pos=self.mapFromGlobal(QCursor.pos())
        self.copy_notice.move(max(0,min(pos.x()+12,self.width()-self.copy_notice.width())),max(0,min(pos.y()+12,self.height()-self.copy_notice.height())))
        self.copy_notice.raise_(); self.copy_notice.show(); self.copy_timer.start(700)
    def copy_cell(self,table,row,col,money_col):
        if col==money_col:
            item=table.item(row,col)
            if item:self.copy_money(item.text())
    def build_sat(self):
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(24,20,24,20); self.stack.addWidget(page)
        heading=QLabel('NF-C SAT SEF — Comércio'); heading.setObjectName('heading'); layout.addWidget(heading)
        form=QHBoxLayout(); self.sat_cnpj=QLineEdit(); self.sat_cnpj.setPlaceholderText('CNPJ'); form.addWidget(self.sat_cnpj)
        self.sat_month=QSpinBox(); self.sat_month.setRange(1,12); self.sat_month.setValue(date.today().month); form.addWidget(self.sat_month)
        self.sat_year=QSpinBox(); self.sat_year.setRange(2006,2100); self.sat_year.setValue(date.today().year); form.addWidget(self.sat_year); layout.addLayout(form)
        self.sat_status=QLabel('Distribuição com atraso mínimo de 24 horas.'); self.sat_status.setWordWrap(True); layout.addWidget(self.sat_status)
        buttons=QHBoxLayout(); self.sat_go=QPushButton('Sincronizar SAT'); self.sat_go.setObjectName('primary'); self.sat_go.clicked.connect(lambda:self.start_sat(True)); buttons.addWidget(self.sat_go)
        self.sat_local=QPushButton('Consultar cache'); self.sat_local.clicked.connect(lambda:self.start_sat(False)); buttons.addWidget(self.sat_local); layout.addLayout(buttons)
        self.sat_progress=BlockProgress(); self.sat_progress.setFixedHeight(10); self.sat_progress.hide(); layout.addWidget(self.sat_progress)
        tabs=QTabWidget(); self.sat_tables={}; self.sat_totals={}; self.sat_metrics={}
        for name in ('Entradas','Saídas'):
            pane=QWidget(); pl=QVBoxLayout(pane); cards=QHBoxLayout(); metrics=[]
            for label in (('Vendas identificadas','Demais notas de saída','Notas de venda','Canceladas') if name=='Saídas' else ('Total de entradas','Notas recebidas','Notas válidas','Canceladas')):
                frame=QFrame(); frame.setObjectName('metric'); card=QVBoxLayout(frame); card.addWidget(QLabel(label)); val=MoneyLabel('—'); val.setObjectName('metricValue'); card.addWidget(val); cards.addWidget(frame,1); metrics.append(val)
            pl.addLayout(cards); self.sat_metrics[name]=metrics; self.sat_totals[name]=metrics[0]
            table=QTableWidget(0,7); table.setHorizontalHeaderLabels(['Número','Emissão','Empresa','CFOP','Situação','Valor','Chave']); table.setShowGrid(False); table.setAlternatingRowColors(True); table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); table.verticalHeader().hide(); table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents); table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch); table.horizontalHeader().setSectionResizeMode(6,QHeaderView.ResizeMode.Interactive); table.setColumnWidth(6,160); table.setMouseTracking(True); table.cellClicked.connect(lambda row,col,t=table:self.copy_cell(t,row,col,5)); table.cellEntered.connect(lambda row,col,t=table:t.viewport().setCursor(Qt.CursorShape.PointingHandCursor if col==5 else Qt.CursorShape.ArrowCursor)); pl.addWidget(table,1); tabs.addTab(pane,name); self.sat_tables[name]=table
        layout.addWidget(tabs,1)
        layout.addWidget(QLabel('Saídas: itens de venda por CFOP, menos descontos; exclui canceladas e demais operações. Indicador gerencial.'))
    def start_sat(self,online):
        if self.busy or self.update_busy:return
        cfg=self.get_config(); cnpj=re.sub(r'[./\s-]','',self.sat_cnpj.text()).upper()
        if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',cnpj) or (online and (not cfg.get('cert') or not cfg.get('password'))):
            QMessageBox.warning(self,'SAT','Informe CNPJ e configure certificado e senha.'); return
        period=f'{self.sat_year.value():04d}-{self.sat_month.value():02d}'
        self.busy=True; self.sat_go.setEnabled(False); self.sat_local.setEnabled(False); self.sat_progress.setRange(0,0); self.sat_progress.show(); self.sat_status.setText('Processando…')
        for table in self.sat_tables.values():table.setRowCount(0)
        for metrics in self.sat_metrics.values():
            for val in metrics:val.setText('—')
        def worker():
            try:self.q.put(('sat_done',True,sync(self.base,cfg['cert'],cfg['password'],cnpj,period,online)))
            except Exception as exc:self.q.put(('sat_done',False,type(exc).__name__))
        threading.Thread(target=worker,daemon=True).start()
    def navigate(self,i):
        self.stack.setCurrentIndex(i)
        for j,b in self.nav.items():b.setChecked(i==j)
    def update_status(self,*_):
        self.certstatus.setText('Certificado A1: '+('selecionado' if Path(self.fields['cert'].text()).is_file() else 'não configurado')); self.envlabel.setText('Ambiente: '+self.env.currentText())
    def choose(self,k):
        p=QFileDialog.getOpenFileName(self,'Certificado','','Certificado (*.pfx *.p12)')[0] if k=='cert' else QFileDialog.getExistingDirectory(self,'Pasta de destino')
        if p:
            if k=='cert' and os.path.normcase(os.path.abspath(p))!=os.path.normcase(os.path.abspath(self.fields[k].text())):self.fields['password'].clear()
            self.fields[k].setText(p)
    def save(self):
        try:
            cert=self.fields['cert'].text(); pw=self.fields['password'].text()
            if self.rempw.isChecked() and (not self.remcert.isChecked() or not pw):raise ValueError()
            if self.remcert.isChecked() and not Path(cert).is_file():raise ValueError()
            credentials.save(self.settings,dict(cert=cert if self.remcert.isChecked() else '',cnpj=self.fields['cnpj'].text(),out=self.fields['out'].text(),env=self.env.currentText(),remember_password=self.rempw.isChecked()),pw if self.rempw.isChecked() else None); self.record('Aplicativo: configurações salvas'); return True
        except Exception: self.record('Falha técnica: armazenamento de credenciais'); QMessageBox.warning(self,'Configurações','Confira certificado, senha e credenciais do Windows.'); return False
    def remove(self):
        try:
            s=credentials.load(self.settings); s.update(cert='',remember_password=False); credentials.save(self.settings,s,None); self.fields['cert'].clear(); self.fields['password'].clear(); self.remcert.setChecked(False); self.rempw.setChecked(False); self.record('Aplicativo: credenciais removidas')
        except Exception:self.record('Falha técnica: remoção de credenciais'); QMessageBox.warning(self,'Credenciais','Não foi possível remover as credenciais.')
    def folder(self):
        try:p=Path(self.fields['out'].text()); p.mkdir(parents=True,exist_ok=True); os.startfile(str(p))
        except Exception: QMessageBox.warning(self,'Pasta','Não foi possível abrir a pasta.')
    def export(self):
        p=QFileDialog.getSaveFileName(self,'Exportar diagnóstico','CCP_Diagnostico.txt','Texto (*.txt)')[0]
        if p:
            try:Path(p).write_text(self.logfile.read_text(encoding='utf-8'),encoding='utf-8-sig')
            except OSError:QMessageBox.warning(self,'Diagnóstico','Não foi possível exportar.')
    def record(self,msg):
        msg=str(msg); allowed=('Consultando NSU ','HTTP ','Nota processada: NSU ','Consulta interrompida','Sem avanço','Fim da distribuição','Consulta incompleta','Início','Duração','Falha técnica','Aplicativo','Contagens')
        if msg.startswith(('Falha NSU','Falha de classificação')):msg=msg.split(':',1)[0]+' — detalhes omitidos'
        elif not msg.startswith(allowed):msg='Resposta da API: '+(', '.join(sorted(set(re.findall(r'\bE\d{4,6}\b',msg)))) or 'detalhes omitidos')
        line=datetime.now().isoformat(timespec='seconds')+' | '+msg; self.log.appendPlainText(line)
        try:
            with self.logfile.open('a',encoding='utf-8') as f:f.write(line+'\n')
        except OSError:pass
    def get_config(self):
        # Recover only credentials belonging to the currently selected certificate.
        if self.rempw.isChecked() and not self.fields['password'].text():
            try:
                saved=credentials.load(self.settings)
                if saved.get('remember_password') and saved.get('cert') and os.path.normcase(os.path.abspath(saved['cert']))==os.path.normcase(os.path.abspath(self.fields['cert'].text())):
                    self.fields['password'].setText(credentials.password())
            except Exception:self.record('Falha técnica: recuperação de credenciais do Windows')
        cfg={k:(w.currentText() if isinstance(w,QComboBox) else str(w.value()) if isinstance(w,QSpinBox) else w.text()) for k,w in self.fields.items()}; cfg.update(env=self.env.currentText(),format='XML' if self.operation.currentIndex()==1 else 'CONSULTA')
        return cfg
    def start(self):
        if self.busy or self.update_busy:return
        cfg=self.get_config()
        if not valid_cnpj(re.sub(r'\D','',cfg['cnpj'])) or not Path(cfg['cert']).is_file() or not cfg['password']:
            QMessageBox.warning(self,'Consulta','Confira o CNPJ e configure o certificado e a senha.');return
        # Do not rewrite the Windows vault on every query. Explicit Save remains available.
        self.busy=True; self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.go.setEnabled(False); self.result=None; self.render(); self.set_fiscal_status('Consultando API…'); self.summary.setText('Consultando API…'); self.breakdown.clear(); self.progress.setRange(0,0); self.record('Início da consulta')
        def worker():
            t=time.monotonic()
            try:run(cfg,self.q.put,None)
            except Exception as e:
                loc=' > '.join(f'{Path(f.filename).name}:{f.lineno}' for f in traceback.extract_tb(e.__traceback__)[-5:]); self.q.put(f'Falha técnica: {type(e).__name__} | {loc}'+(' | '+str(e) if isinstance(e,RuntimeError) and str(e).startswith(('Certificado A1:', 'Falha TLS:')) else '')); self.q.put(('done',False))
            else:self.q.put(('done',True))
            finally:cfg['password']=''; self.q.put(f'Duração: {time.monotonic()-t:.1f} s')
        threading.Thread(target=worker,daemon=True).start()
    def start_batch(self,retry):
        if self.busy or self.update_busy:return
        cfg=self.get_config()
        try:
            companies=list(self.failed) if retry else parse_companies(self.batch_input.toPlainText())
            if not companies or not Path(cfg['cert']).is_file() or not cfg['password']:raise ValueError('Confira CNPJs e certificado.')
        except ValueError as e:QMessageBox.warning(self,'Lote',str(e));return
        if retry and self.batch_cfg:
            cfg.update(self.batch_cfg)
        else:
            cfg.update(month=self.batch_month.currentText(),year=str(self.batch_year.value()),format='XML' if self.batch_operation.currentIndex()==1 else 'CONSULTA')
            self.batch_results.clear(); self.batch_table.setRowCount(0); self.batch_cfg={k:cfg[k] for k in ('month','year','env','format','out')}
        self.batch_month.setCurrentText(cfg['month']); self.batch_year.setValue(int(cfg['year'])); self.batch_operation.setCurrentIndex(int(cfg['format']=='XML'))
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(False)
        self.batch_run_label=f"{cfg['month']}/{cfg['year']} — {self.batch_operation.currentText()}"
        cfg['nsu']='0'; self.failed=[]; self.control=Control(); self.busy=True
        self.go.setEnabled(False); self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.pause.setEnabled(True); self.stop.setEnabled(True); self.pause.setText('Pausar')
        self.batch_progress.setRange(0,len(companies)); self.batch_progress.setValue(0); self.batch_status.setText('Processando… '+self.batch_run_label)
        for c in companies:self.batch_update(c,'Aguardando',None,0)
        def worker():
            try: pending=execute(cfg,companies,self.control,self.q.put,run)
            finally:cfg['password']=''
            self.q.put(('batch_done',pending))
        threading.Thread(target=worker,daemon=True).start()
    def batch_update(self,cnpj,status,result,done):
        row=next((i for i in range(self.batch_table.rowCount()) if self.batch_table.item(i,0).text()==cnpj),-1)
        if row<0:row=self.batch_table.rowCount(); self.batch_table.insertRow(row)
        if result:self.batch_results[cnpj]=result
        else:self.batch_results.pop(cnpj,None)
        vals=[cnpj,(result['company'] or 'Razão social indisponível') if result else 'Aguardando identificação',status,str(len(result['rows'])) if result else '—',str(result['imported']) if result else '—',money(result['totals']['NORMAL']) if result else '—']
        for i,val in enumerate(vals):self.batch_table.setItem(row,i,QTableWidgetItem(val))
        self.batch_progress.setValue(done)
        for i in range(6):
            item=self.batch_table.item(row,i); item.setToolTip(item.text())
    def batch_done(self,pending):
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(True)
        self.failed=pending; self.busy=False; self.control=None; self.go.setEnabled(True); self.batch_go.setEnabled(True); self.retry.setEnabled(bool(pending)); self.pause.setEnabled(False); self.stop.setEnabled(False); self.batch_status.setText(f'Lote encerrado — {self.batch_run_label} — {len(pending)} pendência(s)')
    def toggle_pause(self):
        if self.control:
            paused=self.control.toggle(); self.pause.setText('Continuar' if paused else 'Pausar'); self.batch_status.setText('Pausa solicitada' if paused else 'Processando…')
    def cancel_batch(self):
        if self.control:self.control.cancel(); self.batch_status.setText('Cancelando após a requisição atual…')
    def show_batch_result(self,row,col):
        if self.busy:return
        r=self.batch_results.get(self.batch_table.item(row,0).text())
        if r:self.operation.setCurrentIndex(int(r.get('download',False))); self.result=r; self.fields['cnpj'].setText(r['cnpj']); self.fields['month'].setCurrentText(f"{r['month']:02d}"); self.fields['year'].setValue(r['year']); self.render(); self.navigate(0)
    def poll(self):
        while not self.q.empty():
            m=self.q.get()
            if isinstance(m,tuple):
                if m[0]=='sat_done':
                    self.busy=False; self.sat_go.setEnabled(True); self.sat_local.setEnabled(True); self.sat_progress.hide()
                    if m[1]:
                        status,until,rows=m[2]; msg=status+(' | Próxima consulta: '+datetime.fromtimestamp(until).strftime('%d/%m %H:%M') if until>time.time() else '')
                        for name,table in self.sat_tables.items():
                            subset=[(r,st) for r,st in rows if r[0]==name]; table.setRowCount(len(subset))
                            self.sat_totals[name].setText(money(sum(r[8] if name=='Saídas' else r[6] for r,st in subset if st!='CANCELADA')))
                            valid=[r for r,st in subset if st!='CANCELADA']; metrics=self.sat_metrics[name]; metrics[1].setText(money(sum(r[6] for r in valid if r[8]==0)) if name=='Saídas' else str(len(subset))); metrics[2].setText(str(sum(r[8]>0 for r in valid) if name=='Saídas' else len(valid))); metrics[3].setText(str(len(subset)-len(valid)))
                            for i,(r,st) in enumerate(subset):
                                for j,value in enumerate([r[2],r[3],r[4],r[5],(st if st=='CANCELADA' or name=='Entradas' else ('Venda' if r[8]>0 else 'Fora das vendas')),money(r[6]),r[1]]):
                                    item=QTableWidgetItem(str(value))
                                    if st=='CANCELADA':item.setBackground(QColor('#492b35' if self.theme.currentText()=='Escuro' else '#fde8e8'))
                                    if j==5:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                                    table.setItem(i,j,item)
                    else:msg='Falha SAT: '+m[2]+' | Consulte o cache; não repita imediatamente.'
                    self.sat_status.setText(msg); self.record('SAT: '+msg)
                elif m[0]=='update_check':self.on_update_check(m[1],m[2])
                elif m[0]=='update_error':
                    self.update_busy=False; self.update_button.setEnabled(True); self.update_progress.hide(); self.statusBar().clearMessage(); self.record('Falha técnica: atualização | '+m[2].split(':',1)[0])
                    if not m[1]:QMessageBox.warning(self,'Atualizações','Não foi possível consultar ou baixar a atualização. Tipo: '+m[2].split(':',1)[0]+'. Use Versões anteriores para instalação manual.')
                elif m[0]=='update_progress':
                    done,total=m[1:]; self.update_progress.setRange(0,100 if total else 0); self.update_progress.setValue(min(100,int(done*100/total)) if total else 0)
                elif m[0]=='update_ready':self.on_update_ready(m[1])
                elif m[0]=='batch':self.batch_update(*m[1:])
                elif m[0]=='batch_done':self.batch_done(m[1])
                elif m[0]=='report':self.result=m[1]; self.render()
                elif m[0]=='done':
                    self.busy=False; self.batch_go.setEnabled(True); self.retry.setEnabled(bool(self.failed)); self.go.setEnabled(True); self.progress.setRange(0,1); self.progress.setValue(int(bool(m[1] and self.result and self.result['complete'])))
                    if not m[1]:self.set_fiscal_status('Falha na consulta'); self.summary.setText('Falha na consulta — consulte Diagnóstico.')
            else:self.record(m)
    def set_fiscal_status(self,status):
        dark=self.theme.currentText()=='Escuro'
        color=('#fbbf24' if dark else '#92400e') if ('Parcial' in status or 'conferir' in status) else ('#fca5a5' if dark else '#991b1b') if 'Falha' in status else ('#86efac' if dark else '#166534') if status=='Consulta concluída' else ('#93b9ed' if dark else '#315B91')
        self.fiscal_indicator.setText('● '+status)
        self.fiscal_indicator.setStyleSheet('font-weight:600;color:'+color+';')
    def render(self,*_):
        self.table.setRowCount(0); r=self.result
        if not r:
            for w in self.metrics:w.setText('—')
            return
        self.set_fiscal_status(fiscal_status(r)); rows=r['rows']; dark=self.theme.currentText()=='Escuro'; idx=self.filter.currentIndex(); statuses={1:'NORMAL',2:'CANCELADA',4:'SUBSTITUIDA',5:'DEVOLUCAO',6:'ESTORNO',7:'A CONFERIR'}
        selected=[n for n in rows if idx==0 or (idx==3 and n.get('retentions')) or n['classification']==statuses.get(idx)]
        self.table.setRowCount(len(selected))
        for i,n in enumerate(selected):
            ret=n.get('retentions',[]); st=n['classification']; vals=[n['number'],n['date'],n['taker'],st,money(n['amount']),', '.join(ret) or 'Não identificadas']
            shade=('#492b35' if dark else '#fde8e8') if st=='CANCELADA' else (('#51401e' if dark else '#fff0c2') if ret else None)
            for j,val in enumerate(vals):
                item=QTableWidgetItem(str(val)); item.setToolTip(str(val));
                if shade:item.setBackground(QColor(shade))
                if j==3:item.setForeground(QColor(('#86efac' if dark else '#166534') if st=='NORMAL' else ('#fca5a5' if dark else '#991b1b')))
                if j==4:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i,j,item)
            key=str(n.get('key',''))
            button=QPushButton(); button.setIcon(self.pdf_icon(dark)); button.setIconSize(QSize(24,24)); button.setFixedSize(36,32); button.setAccessibleName('Ver PDF da nota '+str(n['number'])); button.setEnabled(bool(re.fullmatch(r'[0-9]{50}',key)))
            pdf_item=QTableWidgetItem(); pdf_item.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsSelectable); 
            if shade:pdf_item.setBackground(QColor(shade))
            self.table.setItem(i,6,pdf_item)
            cell=QWidget(); cell.setStyleSheet('background:'+shade+';' if shade else 'background:transparent;'); layout=QHBoxLayout(cell); layout.setContentsMargins(0,0,0,0); layout.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(button); button.setStyleSheet('QPushButton {background:transparent;border:0;padding:0;} QPushButton:hover {background:rgba(128,128,128,40);border-radius:4px;}')
            button.setToolTip('Copia a chave e abre a consulta pública oficial' if button.isEnabled() else 'Chave de acesso indisponível')
            button.clicked.connect(lambda checked=False,k=key:self.open_pdf(k)); self.table.setCellWidget(i,6,cell)
        for w,val in zip(self.metrics,[money(r['totals']['NORMAL']),str(len(rows)),str(r['counts']['CANCELADA']),str(sum(bool(n.get('retentions')) for n in rows))]):w.setText(val)
        self.summary.setText(f"{r['company'] or r['cnpj']} • {r['month']:02d}/{r['year']} • XMLs gravados: {r['imported']} • {len(selected)}/{len(rows)} exibidas\n"+('Histórico disponível consultado; eventos podem estar ausentes.' if r['complete'] else 'ATENÇÃO: consulta incompleta — faturamento parcial.'))
        link_color='#93b9ed' if dark else '#244674'; self.breakdown.setText(' | '.join(f"{k}: {r['counts'][k]} (<a style='color:{link_color};text-decoration:none;font-weight:600' href='{money(v)}'>{money(v)}</a>)" for k,v in r['totals'].items()))
    @staticmethod
    def pdf_icon(dark):
        pix=QPixmap(48,48); pix.fill(Qt.GlobalColor.transparent)
        p=QPainter(pix); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        red=QColor('#fca5a5' if dark else '#b91c1c')
        p.setPen(QPen(red,2.5)); p.setBrush(QColor('#34232a' if dark else '#ffffff'))
        p.drawPolygon(QPolygonF([QPointF(10,3),QPointF(29,3),QPointF(39,13),QPointF(39,45),QPointF(10,45)]))
        p.drawLine(29,3,29,13); p.drawLine(29,13,39,13)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(red); p.drawRoundedRect(QRectF(3,21,42,17),3,3)
        p.setPen(QColor('#35191e' if dark else '#ffffff')); f=QFont('Segoe UI'); f.setPixelSize(13); f.setBold(True); p.setFont(f); p.drawText(QRectF(3,21,42,17),Qt.AlignmentFlag.AlignCenter,'PDF'); p.end()
        return QIcon(pix)
    def open_pdf(self,key):
        if not re.fullmatch(r'[0-9]{50}',key):return
        QApplication.clipboard().setText(key)
        if QDesktopServices.openUrl(QUrl('https://www.nfse.gov.br/consultapublica')):
            self.record('Aplicativo: consulta pública aberta; chave copiada')
            self.statusBar().showMessage('Chave copiada. Cole no portal (Ctrl+V) para consultar o PDF.',15000)
        else:
            self.record('Falha técnica: abertura da consulta pública')
            QMessageBox.warning(self,'Ver PDF','Não foi possível abrir o navegador. A chave foi copiada.')
    def apply(self,*_):
        dark=self.theme.currentText()=='Escuro'; size=int(self.size.currentText()); bg,side,field,fg,border,accent,hover=('#111827','#192231','#1e293b','#e5e7eb','#334155','#60a5fa','#30445d') if dark else ('#F8F9FC','#F1F3F6','#FFFFFF','#182230','#DDE2E9','#315B91','#E0E8F4')
        selection='#30445d' if dark else '#E0E8F4'; value_color='#93b9ed' if dark else '#244674'; palette=QApplication.instance().palette(); palette.setColor(QPalette.ColorRole.Highlight,QColor(selection)); palette.setColor(QPalette.ColorRole.HighlightedText,QColor(fg)); palette.setColor(QPalette.ColorRole.Link,QColor(value_color)); QApplication.instance().setPalette(palette); QApplication.instance().setFont(QFont('Segoe UI',size)); self.setStyleSheet(f'''QWidget {{background:{bg};color:{fg};}} QFrame#sidebar,QFrame#sidebar QLabel {{background:{side};}} QLabel#heading {{font-size:{size+8}pt;font-weight:600;}} QLabel#brand {{font-size:{size+5}pt;font-weight:700;}} QFrame#metric {{background:{field};border:1px solid {border};border-radius:8px;}} QFrame#metric QLabel {{background:{field};}} QLabel#metricValue {{font-size:{size+5}pt;font-weight:600;color:{value_color};}} QPushButton,QLineEdit,QComboBox,QSpinBox {{background:{field};border:1px solid {border};border-radius:5px;padding:7px;}} QPushButton:hover,QPushButton:checked {{background:{hover};}} QPushButton#primary {{background:{accent};color:white;font-weight:600;}} QPushButton:disabled {{color:#888;}} QTableWidget,QPlainTextEdit {{background:{field};alternate-background-color:{side};border:1px solid {border};gridline-color:{border};}} QTableWidget::item:selected {{color:{fg};}} QTableWidget {{selection-background-color:{selection};selection-color:{fg};outline:0;}} QLineEdit:focus,QComboBox:focus,QSpinBox:focus {{border:1px solid {accent};}} QComboBox::drop-down {{border:0;width:24px;}} QHeaderView::section {{background:{side};color:{fg};padding:8px;border:0;border-bottom:1px solid {border};}} QProgressBar {{background:{border};border:0;}} QProgressBar::chunk {{background:{accent};}} QComboBox QAbstractItemView {{background:{field};selection-background-color:{hover};}}'''); self.table.verticalHeader().setDefaultSectionSize(max(42,size*3+8)); self.batch_table.verticalHeader().setDefaultSectionSize(max(38,size*3+6)); self.progress.update(); self.batch_progress.update(); self.render()
        for table in getattr(self,'sat_tables',{}).values():table.verticalHeader().setDefaultSectionSize(max(42,size*3+8))
        try:self.appearance.write_text(json.dumps(dict(theme=self.theme.currentText(),size=size,channel=self.update_channel.currentText())),encoding='utf-8')
        except OSError:pass
    def closeEvent(self,e):
        if self.busy:QMessageBox.information(self,'Consulta','Aguarde o término da consulta.'); e.ignore()
        else:e.accept()
if __name__=='__main__':
    app=QApplication(sys.argv); app.setStyle('Fusion')
    base=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'; base.mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(base/'app.lock')); lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        QMessageBox.information(None,'CCP Fiscal','O aplicativo já está aberto.'); sys.exit(0)
    w=Window(); w.show(); sys.exit(app.exec())
).strip())
        if not hasattr(self,'copy_notice'):
            self.copy_notice=QLabel('Copiado!',self)
            self.copy_notice.setStyleSheet('background:#23588d;color:white;padding:6px 12px;border-radius:5px;')
            self.copy_timer=QTimer(self); self.copy_timer.setSingleShot(True); self.copy_timer.timeout.connect(self.copy_notice.hide)
        self.copy_notice.adjustSize()
        pos=self.mapFromGlobal(QCursor.pos())
        self.copy_notice.move(max(0,min(pos.x()+12,self.width()-self.copy_notice.width())),max(0,min(pos.y()+12,self.height()-self.copy_notice.height())))
        self.copy_notice.raise_(); self.copy_notice.show(); self.copy_timer.start(700)
    def copy_cell(self,table,row,col,money_col):
        if col==money_col:
            item=table.item(row,col)
            if item:self.copy_money(item.text())
    def build_sat(self):
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(24,20,24,20); self.stack.addWidget(page)
        heading=QLabel('NF-C SAT SEF — Comércio'); heading.setObjectName('heading'); layout.addWidget(heading)
        form=QHBoxLayout(); self.sat_cnpj=QLineEdit(); self.sat_cnpj.setPlaceholderText('CNPJ'); form.addWidget(self.sat_cnpj)
        self.sat_month=QSpinBox(); self.sat_month.setRange(1,12); self.sat_month.setValue(date.today().month); form.addWidget(self.sat_month)
        self.sat_year=QSpinBox(); self.sat_year.setRange(2006,2100); self.sat_year.setValue(date.today().year); form.addWidget(self.sat_year); layout.addLayout(form)
        self.sat_status=QLabel('Distribuição com atraso mínimo de 24 horas.'); self.sat_status.setWordWrap(True); layout.addWidget(self.sat_status)
        buttons=QHBoxLayout(); self.sat_go=QPushButton('Sincronizar SAT'); self.sat_go.clicked.connect(lambda:self.start_sat(True)); buttons.addWidget(self.sat_go)
        self.sat_local=QPushButton('Consultar cache'); self.sat_local.clicked.connect(lambda:self.start_sat(False)); buttons.addWidget(self.sat_local); layout.addLayout(buttons)
        self.sat_progress=BlockProgress(); self.sat_progress.setFixedHeight(10); self.sat_progress.hide(); layout.addWidget(self.sat_progress)
        tabs=QTabWidget(); self.sat_tables={}; self.sat_totals={}
        for name in ('Entradas','Saídas'):
            pane=QWidget(); pl=QVBoxLayout(pane); total=MoneyLabel('R$ 0,00'); pl.addWidget(QLabel('Vendas identificadas (produtos menos descontos)' if name=='Saídas' else 'Total de entradas não canceladas')); pl.addWidget(total); self.sat_totals[name]=total
            table=QTableWidget(0,7); table.setHorizontalHeaderLabels(['Número','Emissão','Empresa','CFOP','Situação','Valor','Chave']); table.setShowGrid(False); table.setAlternatingRowColors(True); table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); pl.addWidget(table); tabs.addTab(pane,name); self.sat_tables[name]=table
        layout.addWidget(tabs,1)
        layout.addWidget(QLabel('Saídas: itens de venda por CFOP, menos descontos; exclui canceladas e demais operações. Indicador gerencial.'))
    def start_sat(self,online):
        if self.busy or self.update_busy:return
        cfg=self.get_config(); cnpj=re.sub(r'[./\s-]','',self.sat_cnpj.text()).upper()
        if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',cnpj) or (online and (not cfg.get('cert') or not cfg.get('password'))):
            QMessageBox.warning(self,'SAT','Informe CNPJ e configure certificado e senha.'); return
        period=f'{self.sat_year.value():04d}-{self.sat_month.value():02d}'
        self.busy=True; self.sat_go.setEnabled(False); self.sat_local.setEnabled(False); self.sat_progress.setRange(0,0); self.sat_progress.show(); self.sat_status.setText('Processando…')
        for table in self.sat_tables.values():table.setRowCount(0)
        def worker():
            try:self.q.put(('sat_done',True,sync(self.base,cfg['cert'],cfg['password'],cnpj,period,online)))
            except Exception as exc:self.q.put(('sat_done',False,type(exc).__name__))
        threading.Thread(target=worker,daemon=True).start()
    def navigate(self,i):
        self.stack.setCurrentIndex(i)
        for j,b in self.nav.items():b.setChecked(i==j)
    def update_status(self,*_):
        self.certstatus.setText('Certificado A1: '+('selecionado' if Path(self.fields['cert'].text()).is_file() else 'não configurado')); self.envlabel.setText('Ambiente: '+self.env.currentText())
    def choose(self,k):
        p=QFileDialog.getOpenFileName(self,'Certificado','','Certificado (*.pfx *.p12)')[0] if k=='cert' else QFileDialog.getExistingDirectory(self,'Pasta de destino')
        if p:
            if k=='cert' and os.path.normcase(os.path.abspath(p))!=os.path.normcase(os.path.abspath(self.fields[k].text())):self.fields['password'].clear()
            self.fields[k].setText(p)
    def save(self):
        try:
            cert=self.fields['cert'].text(); pw=self.fields['password'].text()
            if self.rempw.isChecked() and (not self.remcert.isChecked() or not pw):raise ValueError()
            if self.remcert.isChecked() and not Path(cert).is_file():raise ValueError()
            credentials.save(self.settings,dict(cert=cert if self.remcert.isChecked() else '',cnpj=self.fields['cnpj'].text(),out=self.fields['out'].text(),env=self.env.currentText(),remember_password=self.rempw.isChecked()),pw if self.rempw.isChecked() else None); self.record('Aplicativo: configurações salvas'); return True
        except Exception: self.record('Falha técnica: armazenamento de credenciais'); QMessageBox.warning(self,'Configurações','Confira certificado, senha e credenciais do Windows.'); return False
    def remove(self):
        try:
            s=credentials.load(self.settings); s.update(cert='',remember_password=False); credentials.save(self.settings,s,None); self.fields['cert'].clear(); self.fields['password'].clear(); self.remcert.setChecked(False); self.rempw.setChecked(False); self.record('Aplicativo: credenciais removidas')
        except Exception:self.record('Falha técnica: remoção de credenciais'); QMessageBox.warning(self,'Credenciais','Não foi possível remover as credenciais.')
    def folder(self):
        try:p=Path(self.fields['out'].text()); p.mkdir(parents=True,exist_ok=True); os.startfile(str(p))
        except Exception: QMessageBox.warning(self,'Pasta','Não foi possível abrir a pasta.')
    def export(self):
        p=QFileDialog.getSaveFileName(self,'Exportar diagnóstico','CCP_Diagnostico.txt','Texto (*.txt)')[0]
        if p:
            try:Path(p).write_text(self.logfile.read_text(encoding='utf-8'),encoding='utf-8-sig')
            except OSError:QMessageBox.warning(self,'Diagnóstico','Não foi possível exportar.')
    def record(self,msg):
        msg=str(msg); allowed=('Consultando NSU ','HTTP ','Nota processada: NSU ','Consulta interrompida','Sem avanço','Fim da distribuição','Consulta incompleta','Início','Duração','Falha técnica','Aplicativo','Contagens')
        if msg.startswith(('Falha NSU','Falha de classificação')):msg=msg.split(':',1)[0]+' — detalhes omitidos'
        elif not msg.startswith(allowed):msg='Resposta da API: '+(', '.join(sorted(set(re.findall(r'\bE\d{4,6}\b',msg)))) or 'detalhes omitidos')
        line=datetime.now().isoformat(timespec='seconds')+' | '+msg; self.log.appendPlainText(line)
        try:
            with self.logfile.open('a',encoding='utf-8') as f:f.write(line+'\n')
        except OSError:pass
    def get_config(self):
        # Recover only credentials belonging to the currently selected certificate.
        if self.rempw.isChecked() and not self.fields['password'].text():
            try:
                saved=credentials.load(self.settings)
                if saved.get('remember_password') and saved.get('cert') and os.path.normcase(os.path.abspath(saved['cert']))==os.path.normcase(os.path.abspath(self.fields['cert'].text())):
                    self.fields['password'].setText(credentials.password())
            except Exception:self.record('Falha técnica: recuperação de credenciais do Windows')
        cfg={k:(w.currentText() if isinstance(w,QComboBox) else str(w.value()) if isinstance(w,QSpinBox) else w.text()) for k,w in self.fields.items()}; cfg.update(env=self.env.currentText(),format='XML' if self.operation.currentIndex()==1 else 'CONSULTA')
        return cfg
    def start(self):
        if self.busy or self.update_busy:return
        cfg=self.get_config()
        if not valid_cnpj(re.sub(r'\D','',cfg['cnpj'])) or not Path(cfg['cert']).is_file() or not cfg['password']:
            QMessageBox.warning(self,'Consulta','Confira o CNPJ e configure o certificado e a senha.');return
        # Do not rewrite the Windows vault on every query. Explicit Save remains available.
        self.busy=True; self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.go.setEnabled(False); self.result=None; self.render(); self.set_fiscal_status('Consultando API…'); self.summary.setText('Consultando API…'); self.breakdown.clear(); self.progress.setRange(0,0); self.record('Início da consulta')
        def worker():
            t=time.monotonic()
            try:run(cfg,self.q.put,None)
            except Exception as e:
                loc=' > '.join(f'{Path(f.filename).name}:{f.lineno}' for f in traceback.extract_tb(e.__traceback__)[-5:]); self.q.put(f'Falha técnica: {type(e).__name__} | {loc}'+(' | '+str(e) if isinstance(e,RuntimeError) and str(e).startswith(('Certificado A1:', 'Falha TLS:')) else '')); self.q.put(('done',False))
            else:self.q.put(('done',True))
            finally:cfg['password']=''; self.q.put(f'Duração: {time.monotonic()-t:.1f} s')
        threading.Thread(target=worker,daemon=True).start()
    def start_batch(self,retry):
        if self.busy or self.update_busy:return
        cfg=self.get_config()
        try:
            companies=list(self.failed) if retry else parse_companies(self.batch_input.toPlainText())
            if not companies or not Path(cfg['cert']).is_file() or not cfg['password']:raise ValueError('Confira CNPJs e certificado.')
        except ValueError as e:QMessageBox.warning(self,'Lote',str(e));return
        if retry and self.batch_cfg:
            cfg.update(self.batch_cfg)
        else:
            cfg.update(month=self.batch_month.currentText(),year=str(self.batch_year.value()),format='XML' if self.batch_operation.currentIndex()==1 else 'CONSULTA')
            self.batch_results.clear(); self.batch_table.setRowCount(0); self.batch_cfg={k:cfg[k] for k in ('month','year','env','format','out')}
        self.batch_month.setCurrentText(cfg['month']); self.batch_year.setValue(int(cfg['year'])); self.batch_operation.setCurrentIndex(int(cfg['format']=='XML'))
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(False)
        self.batch_run_label=f"{cfg['month']}/{cfg['year']} — {self.batch_operation.currentText()}"
        cfg['nsu']='0'; self.failed=[]; self.control=Control(); self.busy=True
        self.go.setEnabled(False); self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.pause.setEnabled(True); self.stop.setEnabled(True); self.pause.setText('Pausar')
        self.batch_progress.setRange(0,len(companies)); self.batch_progress.setValue(0); self.batch_status.setText('Processando… '+self.batch_run_label)
        for c in companies:self.batch_update(c,'Aguardando',None,0)
        def worker():
            try: pending=execute(cfg,companies,self.control,self.q.put,run)
            finally:cfg['password']=''
            self.q.put(('batch_done',pending))
        threading.Thread(target=worker,daemon=True).start()
    def batch_update(self,cnpj,status,result,done):
        row=next((i for i in range(self.batch_table.rowCount()) if self.batch_table.item(i,0).text()==cnpj),-1)
        if row<0:row=self.batch_table.rowCount(); self.batch_table.insertRow(row)
        if result:self.batch_results[cnpj]=result
        else:self.batch_results.pop(cnpj,None)
        vals=[cnpj,(result['company'] or 'Razão social indisponível') if result else 'Aguardando identificação',status,str(len(result['rows'])) if result else '—',str(result['imported']) if result else '—',money(result['totals']['NORMAL']) if result else '—']
        for i,val in enumerate(vals):self.batch_table.setItem(row,i,QTableWidgetItem(val))
        self.batch_progress.setValue(done)
        for i in range(6):
            item=self.batch_table.item(row,i); item.setToolTip(item.text())
    def batch_done(self,pending):
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(True)
        self.failed=pending; self.busy=False; self.control=None; self.go.setEnabled(True); self.batch_go.setEnabled(True); self.retry.setEnabled(bool(pending)); self.pause.setEnabled(False); self.stop.setEnabled(False); self.batch_status.setText(f'Lote encerrado — {self.batch_run_label} — {len(pending)} pendência(s)')
    def toggle_pause(self):
        if self.control:
            paused=self.control.toggle(); self.pause.setText('Continuar' if paused else 'Pausar'); self.batch_status.setText('Pausa solicitada' if paused else 'Processando…')
    def cancel_batch(self):
        if self.control:self.control.cancel(); self.batch_status.setText('Cancelando após a requisição atual…')
    def show_batch_result(self,row,col):
        if self.busy:return
        r=self.batch_results.get(self.batch_table.item(row,0).text())
        if r:self.operation.setCurrentIndex(int(r.get('download',False))); self.result=r; self.fields['cnpj'].setText(r['cnpj']); self.fields['month'].setCurrentText(f"{r['month']:02d}"); self.fields['year'].setValue(r['year']); self.render(); self.navigate(0)
    def poll(self):
        while not self.q.empty():
            m=self.q.get()
            if isinstance(m,tuple):
                if m[0]=='sat_done':
                    self.busy=False; self.sat_go.setEnabled(True); self.sat_local.setEnabled(True); self.sat_progress.hide()
                    if m[1]:
                        status,until,rows=m[2]; msg=status+(' | Próxima consulta: '+datetime.fromtimestamp(until).strftime('%d/%m %H:%M') if until>time.time() else '')
                        for name,table in self.sat_tables.items():
                            subset=[(r,st) for r,st in rows if r[0]==name]; table.setRowCount(len(subset))
                            self.sat_totals[name].setText(money(sum(r[8] if name=='Saídas' else r[6] for r,st in subset if st!='CANCELADA')))
                            for i,(r,st) in enumerate(subset):
                                for j,value in enumerate([r[2],r[3],r[4],r[5],(st if st=='CANCELADA' or name=='Entradas' else ('Venda' if r[8]>0 else 'Fora das vendas')),money(r[6]),r[1]]):
                                    item=QTableWidgetItem(str(value))
                                    if st=='CANCELADA':item.setBackground(QColor('#492b35' if self.theme.currentText()=='Escuro' else '#fde8e8'))
                                    table.setItem(i,j,item)
                    else:msg='Falha SAT: '+m[2]+' | Consulte o cache; não repita imediatamente.'
                    self.sat_status.setText(msg); self.record('SAT: '+msg)
                elif m[0]=='update_check':self.on_update_check(m[1],m[2])
                elif m[0]=='update_error':
                    self.update_busy=False; self.update_button.setEnabled(True); self.update_progress.hide(); self.statusBar().clearMessage(); self.record('Falha técnica: atualização | '+m[2].split(':',1)[0])
                    if not m[1]:QMessageBox.warning(self,'Atualizações','Não foi possível consultar ou baixar a atualização. Tipo: '+m[2].split(':',1)[0]+'. Use Versões anteriores para instalação manual.')
                elif m[0]=='update_progress':
                    done,total=m[1:]; self.update_progress.setRange(0,100 if total else 0); self.update_progress.setValue(min(100,int(done*100/total)) if total else 0)
                elif m[0]=='update_ready':self.on_update_ready(m[1])
                elif m[0]=='batch':self.batch_update(*m[1:])
                elif m[0]=='batch_done':self.batch_done(m[1])
                elif m[0]=='report':self.result=m[1]; self.render()
                elif m[0]=='done':
                    self.busy=False; self.batch_go.setEnabled(True); self.retry.setEnabled(bool(self.failed)); self.go.setEnabled(True); self.progress.setRange(0,1); self.progress.setValue(int(bool(m[1] and self.result and self.result['complete'])))
                    if not m[1]:self.set_fiscal_status('Falha na consulta'); self.summary.setText('Falha na consulta — consulte Diagnóstico.')
            else:self.record(m)
    def set_fiscal_status(self,status):
        dark=self.theme.currentText()=='Escuro'
        color=('#fbbf24' if dark else '#92400e') if ('Parcial' in status or 'conferir' in status) else ('#fca5a5' if dark else '#991b1b') if 'Falha' in status else ('#86efac' if dark else '#166534') if status=='Consulta concluída' else ('#93b9ed' if dark else '#315B91')
        self.fiscal_indicator.setText('● '+status)
        self.fiscal_indicator.setStyleSheet('font-weight:600;color:'+color+';')
    def render(self,*_):
        self.table.setRowCount(0); r=self.result
        if not r:
            for w in self.metrics:w.setText('—')
            return
        self.set_fiscal_status(fiscal_status(r)); rows=r['rows']; dark=self.theme.currentText()=='Escuro'; idx=self.filter.currentIndex(); statuses={1:'NORMAL',2:'CANCELADA',4:'SUBSTITUIDA',5:'DEVOLUCAO',6:'ESTORNO',7:'A CONFERIR'}
        selected=[n for n in rows if idx==0 or (idx==3 and n.get('retentions')) or n['classification']==statuses.get(idx)]
        self.table.setRowCount(len(selected))
        for i,n in enumerate(selected):
            ret=n.get('retentions',[]); st=n['classification']; vals=[n['number'],n['date'],n['taker'],st,money(n['amount']),', '.join(ret) or 'Não identificadas']
            shade=('#492b35' if dark else '#fde8e8') if st=='CANCELADA' else (('#51401e' if dark else '#fff0c2') if ret else None)
            for j,val in enumerate(vals):
                item=QTableWidgetItem(str(val)); item.setToolTip(str(val));
                if shade:item.setBackground(QColor(shade))
                if j==3:item.setForeground(QColor(('#86efac' if dark else '#166534') if st=='NORMAL' else ('#fca5a5' if dark else '#991b1b')))
                if j==4:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i,j,item)
            key=str(n.get('key',''))
            button=QPushButton(); button.setIcon(self.pdf_icon(dark)); button.setIconSize(QSize(24,24)); button.setFixedSize(36,32); button.setAccessibleName('Ver PDF da nota '+str(n['number'])); button.setEnabled(bool(re.fullmatch(r'[0-9]{50}',key)))
            pdf_item=QTableWidgetItem(); pdf_item.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsSelectable); 
            if shade:pdf_item.setBackground(QColor(shade))
            self.table.setItem(i,6,pdf_item)
            cell=QWidget(); cell.setStyleSheet('background:'+shade+';' if shade else 'background:transparent;'); layout=QHBoxLayout(cell); layout.setContentsMargins(0,0,0,0); layout.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(button); button.setStyleSheet('QPushButton {background:transparent;border:0;padding:0;} QPushButton:hover {background:rgba(128,128,128,40);border-radius:4px;}')
            button.setToolTip('Copia a chave e abre a consulta pública oficial' if button.isEnabled() else 'Chave de acesso indisponível')
            button.clicked.connect(lambda checked=False,k=key:self.open_pdf(k)); self.table.setCellWidget(i,6,cell)
        for w,val in zip(self.metrics,[money(r['totals']['NORMAL']),str(len(rows)),str(r['counts']['CANCELADA']),str(sum(bool(n.get('retentions')) for n in rows))]):w.setText(val)
        self.summary.setText(f"{r['company'] or r['cnpj']} • {r['month']:02d}/{r['year']} • XMLs gravados: {r['imported']} • {len(selected)}/{len(rows)} exibidas\n"+('Histórico disponível consultado; eventos podem estar ausentes.' if r['complete'] else 'ATENÇÃO: consulta incompleta — faturamento parcial.'))
        link_color='#93b9ed' if dark else '#244674'; self.breakdown.setText(' | '.join(f"{k}: {r['counts'][k]} (<a style='color:{link_color};text-decoration:none;font-weight:600' href='{money(v)}'>{money(v)}</a>)" for k,v in r['totals'].items()))
    @staticmethod
    def pdf_icon(dark):
        pix=QPixmap(48,48); pix.fill(Qt.GlobalColor.transparent)
        p=QPainter(pix); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        red=QColor('#fca5a5' if dark else '#b91c1c')
        p.setPen(QPen(red,2.5)); p.setBrush(QColor('#34232a' if dark else '#ffffff'))
        p.drawPolygon(QPolygonF([QPointF(10,3),QPointF(29,3),QPointF(39,13),QPointF(39,45),QPointF(10,45)]))
        p.drawLine(29,3,29,13); p.drawLine(29,13,39,13)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(red); p.drawRoundedRect(QRectF(3,21,42,17),3,3)
        p.setPen(QColor('#35191e' if dark else '#ffffff')); f=QFont('Segoe UI'); f.setPixelSize(13); f.setBold(True); p.setFont(f); p.drawText(QRectF(3,21,42,17),Qt.AlignmentFlag.AlignCenter,'PDF'); p.end()
        return QIcon(pix)
    def open_pdf(self,key):
        if not re.fullmatch(r'[0-9]{50}',key):return
        QApplication.clipboard().setText(key)
        if QDesktopServices.openUrl(QUrl('https://www.nfse.gov.br/consultapublica')):
            self.record('Aplicativo: consulta pública aberta; chave copiada')
            self.statusBar().showMessage('Chave copiada. Cole no portal (Ctrl+V) para consultar o PDF.',15000)
        else:
            self.record('Falha técnica: abertura da consulta pública')
            QMessageBox.warning(self,'Ver PDF','Não foi possível abrir o navegador. A chave foi copiada.')
    def apply(self,*_):
        dark=self.theme.currentText()=='Escuro'; size=int(self.size.currentText()); bg,side,field,fg,border,accent,hover=('#111827','#192231','#1e293b','#e5e7eb','#334155','#60a5fa','#30445d') if dark else ('#F8F9FC','#F1F3F6','#FFFFFF','#182230','#DDE2E9','#315B91','#E0E8F4')
        selection='#30445d' if dark else '#E0E8F4'; value_color='#93b9ed' if dark else '#244674'; palette=QApplication.instance().palette(); palette.setColor(QPalette.ColorRole.Highlight,QColor(selection)); palette.setColor(QPalette.ColorRole.HighlightedText,QColor(fg)); palette.setColor(QPalette.ColorRole.Link,QColor(value_color)); QApplication.instance().setPalette(palette); QApplication.instance().setFont(QFont('Segoe UI',size)); self.setStyleSheet(f'''QWidget {{background:{bg};color:{fg};}} QFrame#sidebar,QFrame#sidebar QLabel {{background:{side};}} QLabel#heading {{font-size:{size+8}pt;font-weight:600;}} QLabel#brand {{font-size:{size+5}pt;font-weight:700;}} QFrame#metric {{background:{field};border:1px solid {border};border-radius:8px;}} QFrame#metric QLabel {{background:{field};}} QLabel#metricValue {{font-size:{size+5}pt;font-weight:600;color:{value_color};}} QPushButton,QLineEdit,QComboBox,QSpinBox {{background:{field};border:1px solid {border};border-radius:5px;padding:7px;}} QPushButton:hover,QPushButton:checked {{background:{hover};}} QPushButton#primary {{background:{accent};color:white;font-weight:600;}} QPushButton:disabled {{color:#888;}} QTableWidget,QPlainTextEdit {{background:{field};alternate-background-color:{side};border:1px solid {border};gridline-color:{border};}} QTableWidget::item:selected {{color:{fg};}} QTableWidget {{selection-background-color:{selection};selection-color:{fg};outline:0;}} QLineEdit:focus,QComboBox:focus,QSpinBox:focus {{border:1px solid {accent};}} QComboBox::drop-down {{border:0;width:24px;}} QHeaderView::section {{background:{side};color:{fg};padding:8px;border:0;border-bottom:1px solid {border};}} QProgressBar {{background:{border};border:0;}} QProgressBar::chunk {{background:{accent};}} QComboBox QAbstractItemView {{background:{field};selection-background-color:{hover};}}'''); self.table.verticalHeader().setDefaultSectionSize(max(42,size*3+8)); self.batch_table.verticalHeader().setDefaultSectionSize(max(38,size*3+6)); self.progress.update(); self.batch_progress.update(); self.render()
        try:self.appearance.write_text(json.dumps(dict(theme=self.theme.currentText(),size=size,channel=self.update_channel.currentText())),encoding='utf-8')
        except OSError:pass
    def closeEvent(self,e):
        if self.busy:QMessageBox.information(self,'Consulta','Aguarde o término da consulta.'); e.ignore()
        else:e.accept()
if __name__=='__main__':
    app=QApplication(sys.argv); app.setStyle('Fusion')
    base=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'; base.mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(base/'app.lock')); lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        QMessageBox.information(None,'CCP Fiscal','O aplicativo já está aberto.'); sys.exit(0)
    w=Window(); w.show(); sys.exit(app.exec())
