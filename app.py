import os, sys, json, re, queue, threading, time, traceback, platform, subprocess
from pathlib import Path
from datetime import date, datetime, timedelta
from PySide6.QtCore import Qt, QTimer, QUrl, QSize, QPointF, QRectF, QLockFile, QEvent
from PySide6.QtGui import QFont, QColor, QShortcut, QKeySequence, QDesktopServices, QIcon, QPixmap, QPainter, QPen, QPolygonF, QCursor, QPalette
from PySide6.QtWidgets import *
import credentials
import registry
from core import run, HOSTS, valid_cnpj
from report import money
from batch import Control, Cancelled, parse_companies, execute
from updater import check_latest, download_installer, APP_VERSION, APP_TAG
from safety import fiscal_status, backup_settings
from sat import probe, sync

def retro_nav_icon(index):
    """Original blue-and-white beveled icons, rendered at 3x resolution."""
    pix=QPixmap(144,144); pix.fill(Qt.GlobalColor.transparent)
    p=QPainter(pix); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.scale(3,3)
    navy='#102c54'; blue='#315b91'; pale='#c5d5e9'; white='#ffffff'
    def poly(points,fill,stroke=navy,width=1.3):
        p.setPen(QPen(QColor(stroke),width)); p.setBrush(QColor(fill))
        p.drawPolygon(QPolygonF([QPointF(x,y) for x,y in points]))
    def rect(x,y,w,h,fill,stroke=navy,width=1.2):
        p.setPen(QPen(QColor(stroke),width)); p.setBrush(QColor(fill)); p.drawRect(QRectF(x,y,w,h))
    def line(x,y,x2,y2,color=navy,width=1.6):
        p.setPen(QPen(QColor(color),width)); p.drawLine(QPointF(x,y),QPointF(x2,y2))
    def paper(x,y,w,h):
        poly([(x+4,y+4),(x+w-7,y+4),(x+w+4,y+15),(x+w+4,y+h+4),(x+4,y+h+4)],navy)
        poly([(x,y),(x+w-11,y),(x+w,y+11),(x+w,y+h),(x,y+h)],white)
        poly([(x+w-11,y),(x+w-11,y+11),(x+w,y+11)],pale)
        line(x+2,y+h-2,x+w-2,y+h-2,blue,2)
        for dy in (16,22,28):
            if dy<h-3:line(x+5,y+dy,x+w-5,y+dy,blue,2)
    if index==0:
        paper(8,4,29,37)
    elif index==4:
        paper(14,2,22,27)
        poly([(4,17),(37,17),(43,23),(43,37),(8,37),(4,32)],navy)
        rect(4,19,35,15,pale); rect(7,21,29,8,blue)
        rect(12,27,23,15,white); line(15,32,31,32,blue); line(15,37,31,37,blue)
        rect(8,22,3,3,white)
    elif index==3:
        paper(15,3,25,31); paper(10,7,25,31); paper(5,12,26,30)
    elif index==5:
        for x,y,w,h in [(4,21,12,20),(16,5,17,36),(33,17,11,24)]:
            poly([(x,y),(x+4,y-3),(x+w+3,y-3),(x+w,y)],pale)
            poly([(x+w,y),(x+w+3,y-3),(x+w+3,y+h-3),(x+w,y+h)],blue)
            rect(x,y,w,h,white)
            for yy in range(y+4,y+h-3,7):
                for xx in range(x+3,x+w-3,6):rect(xx,yy,3,4,blue,blue,.5)
        rect(3,41,42,3,navy)
    elif index==1:
        import math
        points=[]
        for i in range(40):
            a=2*math.pi*i/40; radius=20 if i%5 in (1,2,3) else 15
            points.append((23+radius*math.cos(a),23+radius*math.sin(a)))
        poly([(x+2,y+3) for x,y in points],navy)
        poly(points,white)
        p.setPen(QPen(QColor(blue),3)); p.setBrush(QColor(navy)); p.drawEllipse(QRectF(15,15,16,16))
        p.setPen(QPen(QColor(pale),1.5)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(QRectF(12,12,22,22))
    else:
        poly([(5,7),(39,7),(44,12),(44,35),(9,35),(5,30)],navy)
        rect(3,5,38,29,white); rect(7,9,30,20,navy)
        for a,b,c,d in [(9,20,15,20),(15,20,19,13),(19,13,24,25),(24,25,28,17),(28,17,35,17)]:line(a,b,c,d,white,1.8)
        rect(18,34,9,7,pale); rect(11,41,24,3,blue)
    p.end()
    return QIcon(pix)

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
        super().__init__(); self.setWindowTitle('CCP Fiscal | '+APP_TAG); self.resize(1240,820); self.setMinimumSize(850,600)
        self.base=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'; self.base.mkdir(parents=True,exist_ok=True)
        self.settings=self.base/'configuracoes.json'; self.appearance=self.base/'aparencia.json'; self.logfile=self.base/'diagnostico.txt'
        try: saved=credentials.load(self.settings)
        except Exception: saved={}
        try: ap=json.loads(self.appearance.read_text(encoding='utf-8'))
        except Exception: ap={}
        self.q=queue.Queue(); self.update_busy=False; self.busy=False; self.control=None; self.batch_results={}; self.failed=[]; self.batch_cfg=None; self.result=None; self.profiles=credentials.profiles(saved); self.active_profile=saved.get('active_profile','CCP'); self.active_profile=self.active_profile if self.active_profile in self.profiles else 'CCP'; self.saved_cert=self.profiles[self.active_profile].get('cert',''); self.fields={}
        central=QWidget(); self.setCentralWidget(central); outer=QHBoxLayout(central); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        side=QFrame(); self.sidebar=side; self.sidebar_collapsed=False; self.sidebar_expanded_width=205; side.setObjectName('sidebar'); side.setFixedWidth(205); sl=QVBoxLayout(side); sl.setContentsMargins(16,24,16,16)
        brand=QLabel('CCP | Fiscal'); brand.setObjectName('brand'); self.sidebar_brand=brand
        header=QHBoxLayout(); header.setContentsMargins(0,0,0,0); header.setSpacing(2); header.addWidget(brand,1)
        self.sidebar_toggle=QToolButton(); self.sidebar_toggle.setObjectName('sidebarToggle'); self.sidebar_toggle.setText('‹'); self.sidebar_toggle.setFixedSize(23,24); self.sidebar_toggle.setToolTip('Recolher menu'); self.sidebar_toggle.setAccessibleName('Recolher menu lateral'); self.sidebar_toggle.clicked.connect(self.toggle_sidebar)
        header.addWidget(self.sidebar_toggle,0,Qt.AlignmentFlag.AlignRight); sl.addLayout(header)
        self.sidebar_subtitle=QLabel('Central Fiscal'); sl.addWidget(self.sidebar_subtitle); sl.addSpacing(24)
        self.stack=QStackedWidget(); self.nav={}; self.nav_names={}; self.nav_icons={0:QStyle.StandardPixmap.SP_FileIcon,4:QStyle.StandardPixmap.SP_DirIcon,3:QStyle.StandardPixmap.SP_FileDialogDetailedView,5:QStyle.StandardPixmap.SP_DirHomeIcon,1:QStyle.StandardPixmap.SP_FileDialogContentsView,2:QStyle.StandardPixmap.SP_MessageBoxInformation}
        for i,name in [(0,'NF-S Nacional'),(4,'NF-C SAT SEF'),(3,'Consulta em Lote'),(5,'Cadastro de Empresas'),(6,'Conferência de DAS'),(1,'Configurações'),(2,'Diagnóstico')]:
            b=QPushButton(name); b.setCheckable(True); b.clicked.connect(lambda _,j=i:self.navigate(j)); sl.addWidget(b); self.nav[i]=b; self.nav_names[i]=name; b.setToolTip(name)
        self.update_progress=BlockProgress(); self.update_progress.setFixedHeight(10); self.update_progress.hide(); sl.addWidget(self.update_progress); sl.addStretch(); self.certstatus=QLabel(); self.certstatus.setWordWrap(True); sl.addWidget(self.certstatus); self.sidebar_version=QLabel('Desktop • '+APP_TAG); sl.addWidget(self.sidebar_version); outer.addWidget(side); outer.addWidget(self.stack,1)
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
        self.profile_combo=QComboBox(); self.profile_combo.addItems(list(self.profiles)); self.profile_combo.setCurrentText(self.active_profile)
        add_profile=QPushButton('Adicionar procurador'); add_profile.clicked.connect(self.add_profile)
        profile_row=QHBoxLayout(); profile_row.addWidget(self.profile_combo,1); profile_row.addWidget(add_profile); fl.addRow('Procurador',profile_row)
        self.profile_combo.currentTextChanged.connect(self.switch_profile)
        field(fl,'cert','Certificado A1',self.saved_cert); field(fl,'password','Senha','')
        self.fields['cert'].textEdited.connect(lambda _:self.fields['password'].clear())
        self.remcert=QCheckBox('Lembrar certificado'); self.remcert.setChecked(bool(self.saved_cert)); self.rempw=QCheckBox('Lembrar senha'); self.rempw.setChecked(bool(self.profiles[self.active_profile].get('remember_password'))); checks=QHBoxLayout(); checks.addWidget(self.remcert); checks.addWidget(self.rempw); checks.addStretch(); fl.addRow('',checks)
        b=QPushButton('Remover credenciais'); b.clicked.connect(self.remove); fl.addRow('',b)
        fl=section('Configurações fiscais')
        field(fl,'out','Pasta de destino',saved.get('out',str(Path.home()/'Documents'/'CCP-NFSe'))); field(fl,'nsu','NSU inicial — NFS-e','0')
        self.env=QComboBox(); self.env.addItems(list(HOSTS)); self.env.setCurrentText(saved.get('env','Produção')); self.env.currentTextChanged.connect(self.update_status); fl.addRow('Ambiente',self.env)
        fl=section('Aparência')
        self.density=QComboBox(); self.density.addItems(['Compacta','Confortável']); self.density.setCurrentText(ap.get('density','Compacta')); fl.addRow('Densidade',self.density); self.density.currentTextChanged.connect(self.apply)
        self.theme=QComboBox(); self.theme.addItems(['Claro','Escuro']); self.theme.setCurrentText(ap.get('theme','Escuro')); fl.addRow('Tema',self.theme)
        self.size=QComboBox(); self.size.addItems([str(n) for n in range(9,21)]); self.size.setCurrentText(str(ap.get('size',12))); fl.addRow('Fonte (pt)',self.size); self.theme.currentTextChanged.connect(self.apply); self.size.currentTextChanged.connect(self.apply)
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
            try:self.fields['password'].setText(credentials.profile_password(self.active_profile,self.profiles[self.active_profile]))
            except Exception:self.record('Falha técnica: leitura de credenciais')
        self.fields['cert'].textEdited.connect(lambda _:self.fields['password'].clear()); self.fields['cert'].textChanged.connect(self.update_status)
        for key,delta in [('Ctrl++',1),('Ctrl+=',1),('Ctrl+-',-1)]:QShortcut(QKeySequence(key),self,activated=lambda d=delta:self.size.setCurrentIndex(max(0,min(self.size.count()-1,self.size.currentIndex()+d))))
        QShortcut(QKeySequence('Ctrl+0'),self,activated=lambda:self.size.setCurrentText('12'))
        self.build_sat(); self.build_registry(); self.build_das(); self.setup_terminal(); self.navigate(0); self.update_status(); self.apply(); self.timer=QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(100); self.record('Aplicativo 0.28 | '+platform.system()); self._zoom_wheel_remainder=0; QApplication.instance().installEventFilter(self); QTimer.singleShot(4000,lambda:self.check_updates(silent=True))
    def build_das(self):
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(24,20,24,16); layout.setSpacing(10); self.stack.addWidget(page)
        top=QHBoxLayout(); layout.addLayout(top)
        heading=QLabel('Conferência de DAS'); heading.setObjectName('heading'); top.addWidget(heading,1)
        top.addWidget(QLabel('Competência'))
        self.das_month=QComboBox(); self.das_month.addItems([f'{i:02d}' for i in range(1,13)]); self.das_month.setCurrentIndex(self.fields['month'].currentIndex()); top.addWidget(self.das_month)
        self.das_year=QSpinBox(); self.das_year.setRange(2026,2026); self.das_year.setValue(2026); top.addWidget(self.das_year)
        layout.addWidget(QLabel('Simples Nacional / Anexo III — Beta Serviços'))
        metrics=QHBoxLayout(); layout.addLayout(metrics); self.das_metrics={}
        for label in ['Total','Valores conciliados','Divergência','Pendente','Bloqueado']:
            tile=QPushButton(label+'\n0'); tile.setObjectName('dasMetric'); tile.setMinimumHeight(58); metrics.addWidget(tile,1); self.das_metrics[label]=tile
            tile.clicked.connect(lambda _,key=label:self.das_filter.setCurrentText('Todos' if key=='Total' else key))
        tools=QHBoxLayout(); layout.addLayout(tools)
        button=QPushButton('Importar SN (PDF)'); button.setObjectName('primary'); tools.addWidget(button)
        folder=QPushButton('Localizar na superpasta'); tools.addWidget(folder); folder.clicked.connect(self.audit_das_folder)
        export=QPushButton('Exportar TXT'); tools.addWidget(export); export.clicked.connect(self.export_das)
        tools.addStretch()
        self.das_output=QPlainTextEdit(); self.das_output.setReadOnly(True); self.das_output.hide()
        self.das_rows=[]; self.das_summary=QLabel('Nenhuma conferência realizada')
        filters=QHBoxLayout(); layout.addLayout(filters)
        self.das_search=QLineEdit(); self.das_search.setPlaceholderText('Buscar empresa ou CNPJ'); filters.addWidget(self.das_search,1)
        self.das_filter=QComboBox(); self.das_filter.addItems(['Todos','Valores conciliados','Divergência','Pendente','Bloqueado']); filters.addWidget(self.das_filter)
        self.das_table=QTableWidget(0,8); self.das_table.setHorizontalHeaderLabels(['Empresa / relatório','Receita SN','Receita NFS-e','Dif. receita','DAS SN','DAS Proposto','Dif. DAS','Situação'])
        self.das_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.das_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.das_table.setAlternatingRowColors(True)
        self.das_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive); self.das_table.horizontalHeader().setStretchLastSection(True); self.das_table.setColumnWidth(0,190)
        split=QSplitter(Qt.Orientation.Horizontal); layout.addWidget(split,1); split.addWidget(self.das_table)
        detail=QWidget(); dv=QVBoxLayout(detail); dv.setContentsMargins(8,0,0,0); dv.addWidget(QLabel('Detalhes da empresa'))
        self.das_detail=QPlainTextEdit(); self.das_detail.setReadOnly(True); self.das_detail.setPlaceholderText('Selecione uma empresa.'); dv.addWidget(self.das_detail,1)
        dv.addWidget(QLabel('Partilha tributária'))
        self.das_shares=QTableWidget(0,4); self.das_shares.setHorizontalHeaderLabels(['Tributo','Domínio','Proposto','Diferença']); self.das_shares.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch); self.das_shares.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); dv.addWidget(self.das_shares,1)
        split.addWidget(detail); split.setStretchFactor(0,3); split.setStretchFactor(1,2); split.setSizes([750,350])
        self.das_table.currentCellChanged.connect(self.show_das_detail)
        self.das_search.textChanged.connect(self.filter_das); self.das_filter.currentTextChanged.connect(self.filter_das)
        button.clicked.connect(self.audit_das)
        bottom=QHBoxLayout(); layout.addLayout(bottom)
        self.das_online=QCheckBox('Consultar NFS-e automaticamente (produção)'); bottom.addWidget(self.das_online); bottom.addStretch()
        self.das_cancel=QPushButton('Cancelar'); self.das_cancel.setEnabled(False); bottom.addWidget(self.das_cancel); self.das_cancel.clicked.connect(lambda:self.das_control.cancel())
        status=QHBoxLayout(); layout.addLayout(status); status.addWidget(self.das_summary,1)
        self.das_progress=QProgressBar(); self.das_progress.setMaximumWidth(240); status.addWidget(self.das_progress)
        self.das_button=button; self.das_queue=queue.Queue(); self.das_timer=QTimer(self); self.das_timer.timeout.connect(self.poll_das); self.das_timer.start(150)
    def add_das_row(self,report,name):
        from decimal import Decimal
        fields=dict(line.split(': ',1) for line in report.splitlines() if ': ' in line)
        keys=['Receita Domínio','Receita NFS-e','Diferença receita','DAS Domínio','DAS calculado','Diferença DAS']
        values=[fields.get(k) for k in keys]
        status='Bloqueado' if values[0] is None else 'Divergência' if any(v is not None and Decimal(v)!=0 for v in (values[2],values[5])) else 'Pendente' if values[1] is None or 'REVISÃO MANUAL OBRIGATÓRIA' in report else 'Valores conciliados'
        row=self.das_table.rowCount(); self.das_table.insertRow(row); self.das_rows.append((report,status))
        cells=[re.sub(r'^RELATORIO[ _-]+SN[ _-]+','',name,flags=re.I)]+[money(Decimal(v)) if v is not None else '—' for v in values]+[status]
        for col,value in enumerate(cells):
            item=QTableWidgetItem(value); item.setToolTip(value)
            if col in range(1,7):item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            if col in (4,5) and values[3] is not None and values[4] is not None and Decimal(values[3])==Decimal(values[4]):
                item.setBackground(QColor('#166534')); item.setForeground(QColor('#ffffff'))
                item.setToolTip(value+' — DAS conciliado; não dispensa revisão fiscal')
            self.das_table.setItem(row,col,item)
        self.das_summary.setText(' | '.join([f'Total: {len(self.das_rows)}']+[f'{label}: {sum(st==label for _,st in self.das_rows)}' for label in ['Valores conciliados','Divergência','Pendente','Bloqueado']]))
        for label,tile in self.das_metrics.items():tile.setText(label+'\n'+str(len(self.das_rows) if label=='Total' else sum(st==label for _,st in self.das_rows)))
        self.filter_das()
    def filter_das(self,*args):
        query=self.das_search.text().casefold(); status=self.das_filter.currentText()
        for row,(report,st) in enumerate(self.das_rows):
            self.das_table.setRowHidden(row,(status!='Todos' and status!=st) or query not in (self.das_table.item(row,0).text()+' '+report).casefold())
    def show_das_detail(self,row,*args):
        report=self.das_rows[row][0] if 0<=row<len(self.das_rows) else ''
        self.das_shares.setRowCount(0)
        details=[]
        for line in report.splitlines():
            m=re.match(r'^(IRPJ|CSLL|COFINS|PIS|CPP|ISS): CCP (\S+) \| Domínio (\S+) \| Diferença (\S+)
    def export_das(self):
        if not self.das_output.toPlainText():return
        path,_=QFileDialog.getSaveFileName(self,'Exportar conferência','conferencia-das.txt','Texto (*.txt)')
        if not path:return
        try:Path(path).write_text(self.das_output.toPlainText(),encoding='utf-8')
        except OSError:QMessageBox.warning(self,'Exportação','Não foi possível gravar o relatório.')
    def audit_das_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Superpasta das empresas',self.get_config().get('out',''))
        if folder:self.audit_das(folder=folder)
    def audit_das(self,paths=None,folder=None):
        from das_report import read_pdf
        from decimal import Decimal
        if folder is None and not isinstance(paths,list):paths,_=QFileDialog.getOpenFileNames(self,'Relatórios SN','','PDF (*.pdf)')
        if folder is None and not paths:return
        settings=self.get_config(); period=(self.das_year.value(),int(self.das_month.currentText()))
        folders=settings['folders']
        if self.busy or self.update_busy or not self.das_button.isEnabled():return
        from batch import Control
        cfg=self.get_config() if self.das_online.isChecked() else None
        if cfg:cfg.update(year=str(period[0]),month=str(period[1]))
        if cfg and (not Path(cfg['cert']).is_file() or not cfg['password']):
            QMessageBox.warning(self,'Conferência','Configure certificado e senha.');return
        self.das_control=Control(); self.das_button.setEnabled(False); self.das_cancel.setEnabled(True)
        self.das_progress.setRange(0,0 if folder else len(paths)); self.das_progress.setValue(0); self.das_output.clear(); self.das_rows.clear(); self.das_table.setRowCount(0); self.das_detail.clear(); self.das_summary.setText('Processando competência %02d/%d'%(period[1],period[0]))
        self.das_shares.setRowCount(0)
        for label,tile in self.das_metrics.items():tile.setText(label+'\n0')
        cached=list(self.batch_results.values())+[self.result]
        def worker():
            seen=set()
            try:
                if folder:
                    from das_scan import discover
                    selected,issues=discover(folder,folders,period,self.das_control)
                    for issue in issues:self.das_queue.put(('report',issue,0))
                    self.das_queue.put(('range',len(selected)))
                else:selected=[(path,None) for path in paths]
                for i,(path,expected) in enumerate(selected,1):
                    if self.das_control.stop.is_set():break
                    report=self.audit_das_file(path,cfg,cached,seen,period,expected)
                    self.das_queue.put(('report',report,i,Path(path).stem))
            except Cancelled:
                self.das_queue.put(('diagnostic','Conferência DAS cancelada'))
            except Exception as exc:
                self.das_queue.put(('report','Falha na busca: '+type(exc).__name__,0))
            finally:
                if cfg:cfg['password']=''
                self.das_queue.put(('done',))
        threading.Thread(target=worker,daemon=True).start()
    def poll_das(self):
        while not self.das_queue.empty():
            item=self.das_queue.get_nowait()
            if item[0]=='report':
                self.das_output.appendPlainText(item[1]+'\n'); self.add_das_row(item[1],item[3] if len(item)>3 else item[1].split(':')[0]); self.das_progress.setValue(item[2]); self.record('Conferência DAS: relatório processado')
            elif item[0]=='range':
                self.das_progress.setRange(0,max(1,item[1]))
            elif item[0]=='diagnostic':
                self.record(item[1])
            else:
                self.das_button.setEnabled(True); self.das_cancel.setEnabled(False)
                self.record('Conferência DAS: processamento encerrado')
    def audit_das_file(self,path,cfg,cached,seen,period,expected):
        from das_report import read_pdf
        from decimal import Decimal
        try:
            data=read_pdf(path); calc=data['calculation']
            if (data['year'],data['month'])!=period:return 'Ignorado: competência diferente da selecionada.'
            if expected and data['cnpj']!=expected:return 'CNPJ do relatório divergente do cadastro.'
            lines=['CNPJ: '+data['cnpj'],'Competência: %02d/%d'%(data['month'],data['year']), 'Receita Domínio: '+str(data['revenue']), 'RBT12: '+str(data['rbt12']), 'Faixa: '+str(calc['band']), 'DAS Domínio: '+str(data['due']), 'DAS calculado: '+str(calc['total']), 'Diferença DAS: '+str(calc['total']-data['due'])]
            if calc.get('factor_r'):lines.append('Fator R: Anexo III informado pelo Domínio; validar folha e receita dos 12 meses (mínimo 28%).')
            lines.extend(name+': CCP '+str(value)+' | Domínio '+str(calc['reported'][name])+' | Diferença '+str(calc['differences'][name]) for name,value in calc['amounts'].items())
            key=(data['cnpj'],data['year'],data['month'])
            if key in seen:return 'Relatório duplicado: '+data['cnpj']+' — revisão manual'
            seen.add(key)
            result=next((x for x in cached if isinstance(x,dict) and x.get('complete') and (x.get('cnpj'),x.get('year'),x.get('month'))==key),None)
            if cfg and result is None:
                try:
                    result=run(dict(cfg,cnpj=data['cnpj'],year=str(data['year']),month=str(data['month']),nsu='0',env='Produção',format='CONSULTA'),lambda _:None,None,self.das_control)
                except Exception as exc:
                    result=None
                    lines.append('Consulta NFS-e pendente: '+type(exc).__name__+'. Verifique conexão, certificado e disponibilidade da API; tente novamente.')
                    self.das_queue.put(('diagnostic', 'Conferência DAS: consulta NFS-e interrompida | '+type(exc).__name__))
            if result and result.get('complete') and result.get('cnpj')==data['cnpj'] and result.get('month')==data['month'] and result.get('year')==data['year']:
                actual=Decimal(str(result['totals']['NORMAL']))
                normal=[n for n in result.get('rows',[]) if n.get('classification')=='NORMAL']
                flags=[n.get('iss_retention','DESCONHECIDO') for n in normal]
                lines.append('ISS nos XMLs: '+('Retenção identificada' if 'SIM' in flags else 'Sem retenção explícita' if flags and all(x=='NAO' for x in flags) else 'Não confirmado'))
                lines.extend(['Receita NFS-e: '+str(actual),'Diferença receita: '+str(actual-data['revenue'])])
                target='%04d-%02d'%(data['year'],data['month'])
                if any(not str(n.get('competence','')).startswith(target) for n in normal):
                    lines.append('Atenção: competência das notas diferente ou ausente; receita por emissão não equivale à competência fiscal.')
                elif actual and flags and all(x=='NAO' for x in flags) and data['revenue']>0:
                    from das_tax import calculate
                    independent=calculate(actual,data['rbt12'],data['year'])
                    lines=[line for line in lines if not line.startswith(('DAS calculado:','Diferença DAS:'))]
                    lines.extend(['DAS calculado: '+str(independent['total']),'Diferença DAS: '+str(independent['total']-data['due']),'Base do DAS Proposto: receita NFS-e; RBT12 informado pelo Domínio.'])
                    lines.extend('NFS-e '+name+': '+str(value) for name,value in independent['amounts'].items())
                elif actual==0 and not normal:
                    lines=[line for line in lines if not line.startswith(('DAS calculado:','Diferença DAS:'))]
                    lines.extend(['DAS calculado: 0.00','Diferença DAS: '+str(-data['due']),'Base do DAS Proposto: nenhuma NFS-e normal localizada; revisão obrigatória.'])
            else:lines.append('Consulta NFS-e correspondente e completa não disponível.')
            lines.append('REVISÃO MANUAL OBRIGATÓRIA — retenções, segregação e sublimites não confirmados independentemente.')
            return '\n'.join(lines)
        except Exception as exc:
            return 'Conferência bloqueada ('+Path(path).name+'): '+(str(exc) if isinstance(exc,ValueError) else type(exc).__name__)
    def setup_terminal(self):
        self.terminal_search=QLineEdit(); self.terminal_search.setPlaceholderText('Buscar notas…'); self.terminal_search.setClearButtonEnabled(True)
        layout=self.table.parentWidget().layout()
        layout.insertWidget(layout.indexOf(self.table),self.terminal_search)
        self.terminal_search.textChanged.connect(self.search_notes)
        self.terminal_search_timer=QTimer(self); self.terminal_search_timer.setSingleShot(True); self.terminal_search_timer.setInterval(0); self.terminal_search_timer.timeout.connect(self.search_notes)
        self.table.model().modelReset.connect(lambda:self.terminal_search_timer.start())
        self.table.model().rowsInserted.connect(lambda *_:self.terminal_search_timer.start())
        QShortcut(QKeySequence('Ctrl+K'),self,activated=self.command_palette)
        for index,button in self.nav.items():
            button.setObjectName('terminalNav'); button.setAccessibleName(self.nav_names[index])
        self.log.setFont(QFont('Consolas',11))
        self.batch_console=QPlainTextEdit(); self.batch_console.setReadOnly(True); self.batch_console.setMaximumHeight(100)
        self.batch_console.setFont(QFont('Consolas',10))
        self.batch_table.parentWidget().layout().addWidget(self.batch_console)
        self.log.textChanged.connect(self.refresh_batch_console)
        self.refresh_batch_console()
    def refresh_batch_console(self):
        self.batch_console.setPlainText('\n'.join(self.log.toPlainText().splitlines()[-8:]))
        self.batch_console.verticalScrollBar().setValue(self.batch_console.verticalScrollBar().maximum())
    def search_notes(self,*_):
        query=self.terminal_search.text().casefold().strip()
        for row in range(self.table.rowCount()):
            values=' '.join(self.table.item(row,col).text() for col in range(self.table.columnCount()) if self.table.item(row,col))
            self.table.setRowHidden(row,query not in values.casefold())
    def command_palette(self):
        dialog=QDialog(self); dialog.setWindowTitle('Comandos rápidos'); dialog.resize(420,320)
        layout=QVBoxLayout(dialog); search=QLineEdit(); search.setPlaceholderText('Localizar módulo…'); layout.addWidget(search)
        results=QListWidget(); layout.addWidget(results)
        def populate():
            results.clear()
            for index,name in self.nav_names.items():
                if search.text().casefold() in name.casefold():
                    item=QListWidgetItem(name); item.setData(Qt.ItemDataRole.UserRole,index); results.addItem(item)
            if results.count():results.setCurrentRow(0)
        def activate(item=None):
            item=item or results.currentItem()
            if item is not None:
                self.navigate(item.data(Qt.ItemDataRole.UserRole)); dialog.accept()
        search.textChanged.connect(populate); search.returnPressed.connect(activate); results.itemActivated.connect(activate)
        populate(); search.setFocus(); dialog.exec()
    def toggle_sidebar(self):
        self.sidebar_collapsed=not self.sidebar_collapsed
        collapsed=self.sidebar_collapsed
        self.sidebar.setFixedWidth(68 if collapsed else self.sidebar_expanded_width)
        self.sidebar.layout().setContentsMargins(9,18,9,12) if collapsed else self.sidebar.layout().setContentsMargins(16,24,16,16)
        for label in (self.sidebar_brand,self.sidebar_subtitle,self.sidebar_version,self.certstatus):
            label.setVisible(not collapsed)
        self.sidebar_toggle.setText('›' if collapsed else '‹')
        self.sidebar_toggle.setToolTip('Expandir menu' if collapsed else 'Recolher menu')
        self.sidebar_toggle.setAccessibleName(self.sidebar_toggle.toolTip()+' lateral')
        for index,button in self.nav.items():
            button.setText('' if collapsed else self.nav_names[index])
            button.setIcon(retro_nav_icon(index if index<6 else 0) if collapsed else QIcon())
            button.setIconSize(QSize(32,32) if collapsed else QSize(20,20))
            button.setToolTip(self.nav_names[index])
    def eventFilter(self,obj,event):
        if event.type()==QEvent.Type.Wheel and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if isinstance(obj,QWidget) and (obj is self or self.isAncestorOf(obj) or obj.window() is self):
                delta=event.angleDelta().y()
                if delta:
                    self._zoom_wheel_remainder+=delta
                    steps=int(self._zoom_wheel_remainder/120)
                    if steps:
                        self._zoom_wheel_remainder-=steps*120
                        size=max(9,min(20,int(self.size.currentText())+steps))
                        self.size.setCurrentText(str(size))
                        self.statusBar().showMessage(f'Zoom: {round(size/12*100)}%',1800)
                    event.accept()
                    return True
        return super().eventFilter(obj,event)
    def build_registry(self):
        self.registry_path=self.base/'empresas.json'
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(24,20,24,20); self.stack.addWidget(page)
        title=QLabel('Cadastro de Empresas'); title.setObjectName('heading'); layout.addWidget(title)
        layout.addWidget(QLabel('Pasta de destino: código-apelido. Vincule o CNPJ antes de baixar XMLs.'))
        self.registry_search=QLineEdit(); self.registry_search.setPlaceholderText('Pesquisar código, apelido ou CNPJ'); layout.addWidget(self.registry_search)
        self.registry_table=QTableWidget(0,3); self.registry_table.setHorizontalHeaderLabels(['Código','Apelido','CNPJ']); self.registry_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.registry_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection); self.registry_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.registry_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch); layout.addWidget(self.registry_table,1)
        buttons=QHBoxLayout(); layout.addLayout(buttons)
        for label,action in [('Nova empresa',lambda:self.edit_registry(False)),('Editar / vincular CNPJ',lambda:self.edit_registry(True)),('Selecionar todas',self.registry_table.selectAll),('Limpar seleção',self.registry_table.clearSelection),('Excluir selecionadas',self.delete_registry),('Importar em lote',self.bulk_registry)]:
            b=QPushButton(label); b.clicked.connect(action); buttons.addWidget(b)
        self.registry_count=QLabel('0 selecionadas'); layout.addWidget(self.registry_count)
        self.registry_table.itemSelectionChanged.connect(lambda:self.registry_count.setText(f'{len(self.selected_registry_codes())} selecionadas'))
        self.registry_search.textChanged.connect(self.refresh_registry)
        self.refresh_registry()
    def refresh_registry(self):
        try: rows=registry.load(self.registry_path)
        except Exception as e:
            QMessageBox.warning(self,'Cadastro',str(e)); return
        term=self.registry_search.text().casefold()
        rows=[r for r in rows if term in ' '.join(r.values()).casefold()]
        self.registry_table.clearSelection()
        self.registry_table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            for j,k in enumerate(('code','alias','cnpj')):
                self.registry_table.setItem(i,j,QTableWidgetItem(r[k]))
    def selected_registry_codes(self):
        return {self.registry_table.item(i.row(),0).text() for i in self.registry_table.selectionModel().selectedRows() if self.registry_table.item(i.row(),0)}
    def selected_registry(self):
        codes=self.selected_registry_codes()
        if len(codes)!=1:
            QMessageBox.information(self,'Cadastro','Selecione uma única empresa para editar.'); return None
        return next(iter(codes))
    def edit_registry(self,editing):
        if self.busy:return
        try:
            rows=registry.load(self.registry_path)
            code=self.selected_registry() if editing else None
            if editing and not code:return
            old=next((r for r in rows if r['code']==code),{})
            dialog=QDialog(self); dialog.setWindowTitle('Cadastro de empresa'); form=QFormLayout(dialog)
            fields={}
            for k,label in [('code','Código'),('alias','Apelido'),('cnpj','CNPJ (opcional)')]:
                fields[k]=QLineEdit(old.get(k,'')); form.addRow(label,fields[k])
            buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel); buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); form.addRow(buttons)
            if not dialog.exec():return
            new=registry.entry(**{k:w.text() for k,w in fields.items()})
            registry.save(self.registry_path,[r for r in rows if r['code']!=code]+[new]); self.refresh_registry()
        except Exception as e:QMessageBox.warning(self,'Cadastro',str(e))
    def delete_registry(self):
        if self.busy:return
        codes=self.selected_registry_codes()
        if not codes:return
        if QMessageBox.question(self,'Excluir',f'Excluir {len(codes)} cadastro(s) selecionado(s)? Os XMLs existentes serão preservados.')!=QMessageBox.StandardButton.Yes:return
        try:
            registry.save(self.registry_path,[r for r in registry.load(self.registry_path) if r['code'] not in codes]); self.refresh_registry()
        except Exception as e:QMessageBox.warning(self,'Cadastro',str(e))
    def bulk_registry(self):
        if self.busy:return
        dialog=QDialog(self); dialog.setWindowTitle('Importar empresas em lote'); dialog.resize(600,450); layout=QVBoxLayout(dialog)
        layout.addWidget(QLabel('Cole uma empresa por linha, no formato código-apelido;CNPJ (CNPJ opcional).'))
        field=QPlainTextEdit(); field.setPlaceholderText('1-EMPRESA A;12345678000195'); layout.addWidget(field)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel); buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); layout.addWidget(buttons)
        if not dialog.exec():return
        try:
            rows=registry.load(self.registry_path); incoming=registry.parse_bulk(field.toPlainText())
            merged,added,updated=registry.merge_bulk(rows,incoming)
            registry.save(self.registry_path,merged); self.refresh_registry()
            QMessageBox.information(self,'Cadastro',f'{added} cadastradas; {updated} CNPJs vinculados; {len(incoming)-added-updated} existentes preservadas.')
        except Exception as e:QMessageBox.warning(self,'Cadastro',str(e))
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
        QApplication.clipboard().setText(value[2:].strip())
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
        self.sat_result=None
        self.sat_context=None
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(24,20,24,20); self.stack.addWidget(page)
        heading=QLabel('NF-C SAT SEF — Comércio'); heading.setObjectName('heading'); layout.addWidget(heading)
        form=QHBoxLayout(); self.sat_cnpj=QLineEdit(); self.sat_cnpj.setPlaceholderText('CNPJ'); form.addWidget(self.sat_cnpj)
        self.sat_month=QSpinBox(); self.sat_month.setRange(1,12); self.sat_month.setValue(date.today().month); form.addWidget(self.sat_month)
        self.sat_year=QSpinBox(); self.sat_year.setRange(2006,2100); self.sat_year.setValue(date.today().year); form.addWidget(self.sat_year); layout.addLayout(form)
        self.sat_status=QLabel('Distribuição com atraso mínimo de 24 horas.'); self.sat_status.setWordWrap(True); layout.addWidget(self.sat_status)
        buttons=QHBoxLayout(); self.sat_go=QPushButton('Consultar notas'); self.sat_go.setObjectName('primary'); self.sat_go.clicked.connect(lambda:self.start_sat(True)); buttons.addWidget(self.sat_go)
        self.sat_local=QPushButton('Consultar cache'); self.sat_local.clicked.connect(lambda:self.start_sat(False)); buttons.addWidget(self.sat_local); self.sat_download=QPushButton('Baixar XMLs'); self.sat_download.setEnabled(False); self.sat_download.clicked.connect(self.download_sat); buttons.addWidget(self.sat_download); layout.addLayout(buttons)
        self.sat_progress=BlockProgress(); self.sat_progress.setFixedHeight(10); self.sat_progress.hide(); layout.addWidget(self.sat_progress)
        tabs=QTabWidget(); self.sat_tables={}; self.sat_totals={}; self.sat_metrics={}
        for name in ('Entradas','Saídas'):
            pane=QWidget(); pl=QVBoxLayout(pane); cards=QHBoxLayout(); metrics=[]
            for label in (('Vendas identificadas','Demais notas de saída','Notas de venda','Canceladas') if name=='Saídas' else ('Total de entradas','Notas recebidas','Notas válidas','Canceladas')):
                frame=QFrame(); frame.setObjectName('metric'); card=QVBoxLayout(frame); card.addWidget(QLabel(label)); val=MoneyLabel('—'); val.setObjectName('metricValue'); card.addWidget(val); cards.addWidget(frame,1); metrics.append(val)
            pl.addLayout(cards); self.sat_metrics[name]=metrics; self.sat_totals[name]=metrics[0]
            table=QTableWidget(0,8); table.setHorizontalHeaderLabels(['Número','Emissão','Empresa','CFOP','Situação','Valor','Chave','PDF']); table.setShowGrid(False); table.setAlternatingRowColors(True); table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); table.verticalHeader().hide(); table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents); table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch); table.horizontalHeader().setSectionResizeMode(6,QHeaderView.ResizeMode.Interactive); table.setColumnWidth(6,160); table.setMouseTracking(True); table.cellClicked.connect(lambda row,col,t=table:self.copy_cell(t,row,col,5)); table.cellEntered.connect(lambda row,col,t=table:t.viewport().setCursor(Qt.CursorShape.PointingHandCursor if col==5 else Qt.CursorShape.ArrowCursor)); pl.addWidget(table,1); tabs.addTab(pane,name); self.sat_tables[name]=table
        layout.addWidget(tabs,1)
        layout.addWidget(QLabel('Saídas: itens de venda por CFOP, menos descontos; exclui canceladas e demais operações. Indicador gerencial.'))
    def start_sat(self,online):
        if self.busy or self.update_busy:return
        cfg=self.get_config(); cnpj=re.sub(r'[./\s-]','',self.sat_cnpj.text()).upper()
        if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',cnpj) or (online and (not cfg.get('cert') or not cfg.get('password'))):
            QMessageBox.warning(self,'SAT','Informe CNPJ e configure certificado e senha.'); return
        period=f'{self.sat_year.value():04d}-{self.sat_month.value():02d}'
        self.sat_result=None; self.sat_export_confirmed=False; self.sat_context=(cnpj,period); self.sat_download.setEnabled(False)
        self.busy=True; self.sat_go.setEnabled(False); self.sat_local.setEnabled(False); self.sat_progress.setRange(0,0); self.sat_progress.show(); self.sat_status.setText('Processando…')
        for table in self.sat_tables.values():table.setRowCount(0)
        for metrics in self.sat_metrics.values():
            for val in metrics:val.setText('—')
        def worker():
            try:self.q.put(('sat_done',True,sync(self.base,cfg['cert'],cfg['password'],cnpj,period,online)))
            except Exception as exc:self.q.put(('sat_done',False,type(exc).__name__))
        threading.Thread(target=worker,daemon=True).start()
    def download_sat(self):
        if self.busy or self.update_busy or not self.sat_result:return
        if not getattr(self,'sat_export_confirmed',False):
            QMessageBox.warning(self,'SAT','Atualização não confirmada. Sincronize antes de exportar XMLs.');return
        from sat_export import export_xml
        cnpj,period=self.sat_context
        destination=self.fields['out'].text()
        if not destination:
            QMessageBox.warning(self,'SAT','Configure a pasta de destino.');return
        if QMessageBox.question(self,'Baixar XMLs',f'Exportar entradas e saídas de {cnpj}, competência {period}?')!=QMessageBox.StandardButton.Yes:return
        try:
            folders=registry.folder_map(registry.load(self.registry_path))
            registry.target(destination,cnpj,folders)
        except Exception as e:QMessageBox.warning(self,'Cadastro',str(e));return
        rows=self.sat_result
        self.busy=True; self.sat_download.setEnabled(False); self.sat_progress.setRange(0,0); self.sat_progress.show()
        def worker():
            try:self.q.put(('sat_export',True,export_xml(rows,destination,cnpj,period,folders=folders)))
            except Exception as exc:self.q.put(('sat_export',False,type(exc).__name__))
        threading.Thread(target=worker,daemon=True).start()
    def open_sat_pdf(self,key):
        if not re.fullmatch(r'[0-9]{44}',key):return
        QApplication.clipboard().setText(key)
        if QDesktopServices.openUrl(QUrl('https://tributario.sef.sc.gov.br/tax.NET/Sat.NFe.Web/Consultas/ConsultaPublicaNFe.aspx?amb=PROD')):
            self.statusBar().showMessage('Chave copiada. Cole na consulta pública SEF/SC.',15000)
        else:QMessageBox.warning(self,'DANFE','Não foi possível abrir o navegador. A chave foi copiada.')
    def navigate(self,i):
        self.stack.setCurrentIndex(i)
        for j,b in self.nav.items():b.setChecked(i==j)
    def update_status(self,*_):
        self.certstatus.setText('Procurador: '+self.active_profile+'\nCertificado A1: '+('selecionado' if Path(self.fields['cert'].text()).is_file() else 'não configurado')); self.envlabel.setText('Ambiente: '+self.env.currentText())
    def choose(self,k):
        p=QFileDialog.getOpenFileName(self,'Certificado','','Certificado (*.pfx *.p12)')[0] if k=='cert' else QFileDialog.getExistingDirectory(self,'Pasta de destino')
        if p:
            if k=='cert' and os.path.normcase(os.path.abspath(p))!=os.path.normcase(os.path.abspath(self.fields[k].text())):self.fields['password'].clear()
            self.fields[k].setText(p)
    def switch_profile(self,name):
        if not name or name==self.active_profile:return
        if self.busy or self.update_busy:
            self.profile_combo.blockSignals(True); self.profile_combo.setCurrentText(self.active_profile); self.profile_combo.blockSignals(False); return
        profile=self.profiles[name]
        try:
            pw=credentials.profile_password(name,profile) if profile.get('remember_password') else ''
            settings=credentials.load(self.settings); settings.update(profiles=self.profiles,active_profile=name,cert=profile.get('cert',''),remember_password=bool(profile.get('remember_password')))
            credentials.write_settings(self.settings,settings)
        except Exception:
            self.profile_combo.blockSignals(True); self.profile_combo.setCurrentText(self.active_profile); self.profile_combo.blockSignals(False)
            QMessageBox.warning(self,'Procurador','Não foi possível carregar o perfil.');return
        self.active_profile=name; self.fields['password'].clear(); self.fields['cert'].setText(profile.get('cert','')); self.fields['password'].setText(pw)
        self.remcert.setChecked(bool(profile.get('cert'))); self.rempw.setChecked(bool(profile.get('remember_password'))); self.update_status()
    def add_profile(self):
        if self.busy or self.update_busy:return
        name,ok=QInputDialog.getText(self,'Adicionar procurador','Nome do procurador:')
        name=name.strip().upper()
        if not ok:return
        if not name or len(name)>80 or name in self.profiles:
            QMessageBox.warning(self,'Procurador','Informe um nome novo e válido.');return
        self.profiles[name]={}; self.profile_combo.addItem(name); self.profile_combo.setCurrentText(name)
    def save(self):
        if self.busy or self.update_busy:return False
        try:
            cert=self.fields['cert'].text(); pw=self.fields['password'].text()
            if self.rempw.isChecked() and (not self.remcert.isChecked() or not pw):raise ValueError()
            if self.remcert.isChecked() and not Path(cert).is_file():raise ValueError()
            settings=credentials.load(self.settings); settings.update(profiles=self.profiles,cnpj=self.fields['cnpj'].text(),out=self.fields['out'].text(),env=self.env.currentText()); credentials.save_profile(self.settings,settings,self.active_profile,cert if self.remcert.isChecked() else '',pw,self.rempw.isChecked()); self.profiles=credentials.profiles(settings); self.record('Aplicativo: configurações salvas'); return True
        except Exception: self.record('Falha técnica: armazenamento de credenciais'); QMessageBox.warning(self,'Configurações','Confira certificado, senha e credenciais do Windows.'); return False
    def remove(self):
        if self.busy or self.update_busy:return
        if QMessageBox.question(self,'Credenciais','Remover somente as credenciais de '+self.active_profile+'?')!=QMessageBox.StandardButton.Yes:return
        try:
            s=credentials.load(self.settings); s['profiles']=self.profiles; credentials.save_profile(self.settings,s,self.active_profile,'','',False); self.profiles=credentials.profiles(s); self.fields['cert'].clear(); self.fields['password'].clear(); self.remcert.setChecked(False); self.rempw.setChecked(False); self.record('Aplicativo: credenciais removidas')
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
        cfg={k:(w.currentText() if isinstance(w,QComboBox) else str(w.value()) if isinstance(w,QSpinBox) else w.text()) for k,w in self.fields.items()}; cfg.update(env=self.env.currentText(),format='XML' if self.operation.currentIndex()==1 else 'CONSULTA')
        cfg['folders']=registry.folder_map(registry.load(self.registry_path))
        return cfg
    def start(self):
        if self.busy or self.update_busy:return
        cfg=self.get_config()
        if not valid_cnpj(re.sub(r'\D','',cfg['cnpj'])) or not Path(cfg['cert']).is_file() or not cfg['password']:
            QMessageBox.warning(self,'Consulta','Confira o CNPJ e configure o certificado e a senha.');return
        if cfg['format']=='XML':
            try:
                if cfg['env']!='Produção':raise ValueError('Exportação de testes desabilitada para evitar mistura com produção.')
                registry.target(cfg['out'],re.sub(r'\D','',cfg['cnpj']),cfg['folders'])
            except ValueError as e:QMessageBox.warning(self,'Cadastro',str(e));return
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
        if cfg['format']=='XML':
            try:
                if cfg['env']!='Produção':raise ValueError('Exportação de testes desabilitada.')
                for c in companies:registry.target(cfg['out'],c,cfg['folders'])
            except ValueError as e:QMessageBox.warning(self,'Cadastro',str(e));return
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
                        status,until,rows=m[2]; self.sat_result=rows; self.sat_export_confirmed=status.startswith('118'); self.sat_download.setEnabled(self.sat_export_confirmed and any(st=='Recebida' for _,st in rows)); msg=status+(' | Próxima consulta: '+datetime.fromtimestamp(until).strftime('%d/%m %H:%M') if until>time.time() else '')
                        if status.startswith('9999'):
                            msg='SAT indisponível (9999) — dados do cache; faturamento pode estar incompleto. '+msg
                        elif not status.startswith('118'):
                            msg='Dados locais — confira o retorno da SEF/SC. '+msg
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
                                button=QPushButton(); button.setIcon(self.pdf_icon(self.theme.currentText()=='Escuro')); button.setIconSize(QSize(24,24)); button.setToolTip('Copiar chave e abrir consulta NF-e SEF/SC'); button.setEnabled(bool(re.fullmatch(r'[0-9]{44}',r[1]))); button.clicked.connect(lambda checked=False,k=r[1]:self.open_sat_pdf(k)); table.setCellWidget(i,7,button)
                    else:msg='Falha SAT: '+m[2]+' | Consulte o cache; não repita imediatamente.'
                    self.sat_status.setText(msg); self.sat_status.setStyleSheet('font-weight:600;color:'+('#fbbf24' if self.theme.currentText()=='Escuro' else '#92400e')+';' if 'CACHE' in msg or 'Falha' in msg else ''); self.record('Aplicativo: SAT '+msg if '9999' in msg else 'SAT: '+msg)
                elif m[0]=='sat_export':
                    self.busy=False; self.sat_download.setEnabled(getattr(self,'sat_export_confirmed',False) and any(st=='Recebida' for _,st in (self.sat_result or []))); self.sat_progress.hide()
                    if m[1]:QMessageBox.information(self,'SAT',f'{m[2]} XMLs disponíveis na pasta de destino.')
                    else:QMessageBox.warning(self,'SAT','Exportação interrompida: '+m[2]+'. Arquivos existentes preservados; confira a pasta.')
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
        dark=self.theme.currentText()=='Escuro'; size=int(self.size.currentText()); bg,side,field,fg,border,accent,hover=('#111518','#181d22','#151a1f','#dce3e9','#303941','#315a87','#26394c') if dark else ('#f7f8fa','#e9edf1','#ffffff','#263544','#d5dce4','#244f83','#dce6f3')
        selection='#26394c' if dark else '#dce6f3'; value_color='#91b9e4' if dark else '#244f83'; palette=QApplication.instance().palette(); palette.setColor(QPalette.ColorRole.Highlight,QColor(selection)); palette.setColor(QPalette.ColorRole.HighlightedText,QColor(fg)); palette.setColor(QPalette.ColorRole.Link,QColor(value_color)); QApplication.instance().setPalette(palette); QApplication.instance().setFont(QFont('Segoe UI',size)); self.setStyleSheet(f'''QWidget {{background:{bg};color:{fg};}} QFrame#sidebar,QFrame#sidebar QLabel {{background:{side};}} QLabel#heading {{font-size:{size+5}pt;font-weight:600;}} QLabel#brand {{font-size:{size+5}pt;font-weight:700;}} QFrame#metric {{background:{field};border:1px solid {border};border-radius:7px;}} QFrame#metric QLabel {{background:{field};}} QLabel#metricValue {{font-family:Consolas;font-size:{size+5}pt;font-weight:600;color:{value_color};}} QPushButton,QLineEdit,QComboBox,QSpinBox {{background:{field};border:1px solid {border};border-radius:6px;padding:6px;}} QPushButton:hover,QPushButton:checked {{background:{hover};}} QPushButton#primary {{background:{accent};color:white;font-weight:600;}} QPushButton:disabled {{color:#888;}} QTableWidget,QPlainTextEdit {{background:{field};alternate-background-color:{side};border:1px solid {border};gridline-color:{border};}} QTableWidget::item:selected {{color:{fg};}} QTableWidget {{selection-background-color:{selection};selection-color:{fg};outline:0;}} QLineEdit:focus,QComboBox:focus,QSpinBox:focus {{border:1px solid {accent};}} QComboBox::drop-down {{border:0;width:24px;}} QHeaderView::section {{background:{side};color:{fg};padding:5px;border:0;border-bottom:1px solid {border};}} QProgressBar {{background:{border};border:0;}} QProgressBar::chunk {{background:{accent};}} QToolButton#sidebarToggle {{background:transparent;border:0;padding:0;color:{fg};font-size:{size+3}pt;}} QToolButton#sidebarToggle:hover {{background:{hover};border-radius:4px;}} QComboBox QAbstractItemView {{background:{field};selection-background-color:{hover};}} QPushButton#dasMetric {{text-align:left;padding:10px;font-weight:600;border-radius:7px;}} QPushButton#terminalNav {{text-align:left;border:0;background:transparent;padding:7px;}} QPushButton#terminalNav:checked {{background:{selection};border-left:2px solid {value_color};}} QPushButton#terminalNav:hover {{background:{hover};}}'''); self.sidebar_expanded_width=max(205,205+(size-12)*12)
        if not self.sidebar_collapsed:self.sidebar.setFixedWidth(self.sidebar_expanded_width)
        row_height=max(30,size*2+8) if self.density.currentText()=='Compacta' else max(42,size*3+8)
        for table in [self.table,self.batch_table,self.registry_table,*self.sat_tables.values()]:table.verticalHeader().setDefaultSectionSize(row_height)
        self.progress.update(); self.batch_progress.update(); self.render()
        self.search_notes()
        try:self.appearance.write_text(json.dumps(dict(theme=self.theme.currentText(),size=size,channel=self.update_channel.currentText(),density=self.density.currentText())),encoding='utf-8')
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
,line)
            if m:
                i=self.das_shares.rowCount(); self.das_shares.insertRow(i)
                for j,v in enumerate((m[1],m[3],m[2],m[4])):self.das_shares.setItem(i,j,QTableWidgetItem(v))
            else:details.append(line)
        self.das_detail.setPlainText('\n'.join(details))
    def export_das(self):
        if not self.das_output.toPlainText():return
        path,_=QFileDialog.getSaveFileName(self,'Exportar conferência','conferencia-das.txt','Texto (*.txt)')
        if not path:return
        try:Path(path).write_text(self.das_output.toPlainText(),encoding='utf-8')
        except OSError:QMessageBox.warning(self,'Exportação','Não foi possível gravar o relatório.')
    def audit_das_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Superpasta das empresas',self.get_config().get('out',''))
        if folder:self.audit_das(folder=folder)
    def audit_das(self,paths=None,folder=None):
        from das_report import read_pdf
        from decimal import Decimal
        if folder is None and not isinstance(paths,list):paths,_=QFileDialog.getOpenFileNames(self,'Relatórios SN','','PDF (*.pdf)')
        if folder is None and not paths:return
        settings=self.get_config(); period=(int(settings['year']),int(settings['month']))
        folders=settings['folders']
        if self.busy or self.update_busy or not self.das_button.isEnabled():return
        from batch import Control
        cfg=self.get_config() if self.das_online.isChecked() else None
        if cfg and (not Path(cfg['cert']).is_file() or not cfg['password']):
            QMessageBox.warning(self,'Conferência','Configure certificado e senha.');return
        self.das_control=Control(); self.das_button.setEnabled(False); self.das_cancel.setEnabled(True)
        self.das_progress.setRange(0,0 if folder else len(paths)); self.das_progress.setValue(0); self.das_output.clear(); self.das_rows.clear(); self.das_table.setRowCount(0); self.das_detail.clear(); self.das_summary.setText('Processando competência %02d/%d'%(period[1],period[0]))
        cached=list(self.batch_results.values())+[self.result]
        def worker():
            seen=set()
            try:
                if folder:
                    from das_scan import discover
                    selected,issues=discover(folder,folders,period,self.das_control)
                    for issue in issues:self.das_queue.put(('report',issue,0))
                    self.das_queue.put(('range',len(selected)))
                else:selected=[(path,None) for path in paths]
                for i,(path,expected) in enumerate(selected,1):
                    if self.das_control.stop.is_set():break
                    report=self.audit_das_file(path,cfg,cached,seen,period,expected)
                    self.das_queue.put(('report',report,i,Path(path).stem))
            except Cancelled:
                self.das_queue.put(('diagnostic','Conferência DAS cancelada'))
            except Exception as exc:
                self.das_queue.put(('report','Falha na busca: '+type(exc).__name__,0))
            finally:
                if cfg:cfg['password']=''
                self.das_queue.put(('done',))
        threading.Thread(target=worker,daemon=True).start()
    def poll_das(self):
        while not self.das_queue.empty():
            item=self.das_queue.get_nowait()
            if item[0]=='report':
                self.das_output.appendPlainText(item[1]+'\n'); self.add_das_row(item[1],item[3] if len(item)>3 else item[1].split(':')[0]); self.das_progress.setValue(item[2]); self.record('Conferência DAS: relatório processado')
            elif item[0]=='range':
                self.das_progress.setRange(0,max(1,item[1]))
            elif item[0]=='diagnostic':
                self.record(item[1])
            else:
                self.das_button.setEnabled(True); self.das_cancel.setEnabled(False)
                self.record('Conferência DAS: processamento encerrado')
    def audit_das_file(self,path,cfg,cached,seen,period,expected):
        from das_report import read_pdf
        from decimal import Decimal
        try:
            data=read_pdf(path); calc=data['calculation']
            if (data['year'],data['month'])!=period:return 'Ignorado: competência diferente da selecionada.'
            if expected and data['cnpj']!=expected:return 'CNPJ do relatório divergente do cadastro.'
            lines=['CNPJ: '+data['cnpj'],'Competência: %02d/%d'%(data['month'],data['year']), 'Receita Domínio: '+str(data['revenue']), 'RBT12: '+str(data['rbt12']), 'Faixa: '+str(calc['band']), 'DAS Domínio: '+str(data['due']), 'DAS calculado: '+str(calc['total']), 'Diferença DAS: '+str(calc['total']-data['due'])]
            if calc.get('factor_r'):lines.append('Fator R: Anexo III informado pelo Domínio; validar folha e receita dos 12 meses (mínimo 28%).')
            lines.extend(name+': CCP '+str(value)+' | Domínio '+str(calc['reported'][name])+' | Diferença '+str(calc['differences'][name]) for name,value in calc['amounts'].items())
            key=(data['cnpj'],data['year'],data['month'])
            if key in seen:return 'Relatório duplicado: '+data['cnpj']+' — revisão manual'
            seen.add(key)
            result=next((x for x in cached if isinstance(x,dict) and x.get('complete') and (x.get('cnpj'),x.get('year'),x.get('month'))==key),None)
            if cfg and result is None:
                try:
                    result=run(dict(cfg,cnpj=data['cnpj'],year=str(data['year']),month=str(data['month']),nsu='0',env='Produção',format='CONSULTA'),lambda _:None,None,self.das_control)
                except Exception as exc:
                    result=None
                    lines.append('Consulta NFS-e pendente: '+type(exc).__name__+'. Verifique conexão, certificado e disponibilidade da API; tente novamente.')
                    self.das_queue.put(('diagnostic', 'Conferência DAS: consulta NFS-e interrompida | '+type(exc).__name__))
            if result and result.get('complete') and result.get('cnpj')==data['cnpj'] and result.get('month')==data['month'] and result.get('year')==data['year']:
                actual=Decimal(str(result['totals']['NORMAL']))
                normal=[n for n in result.get('rows',[]) if n.get('classification')=='NORMAL']
                flags=[n.get('iss_retention','DESCONHECIDO') for n in normal]
                lines.append('ISS nos XMLs: '+('Retenção identificada' if 'SIM' in flags else 'Sem retenção explícita' if flags and all(x=='NAO' for x in flags) else 'Não confirmado'))
                lines.extend(['Receita NFS-e: '+str(actual),'Diferença receita: '+str(actual-data['revenue'])])
                target='%04d-%02d'%(data['year'],data['month'])
                if any(not str(n.get('competence','')).startswith(target) for n in normal):
                    lines.append('Atenção: competência das notas diferente ou ausente; receita por emissão não equivale à competência fiscal.')
                elif actual and flags and all(x=='NAO' for x in flags) and data['revenue']>0:
                    from das_tax import calculate
                    independent=calculate(actual,data['rbt12'],data['year'])
                    lines=[line for line in lines if not line.startswith(('DAS calculado:','Diferença DAS:'))]
                    lines.extend(['DAS calculado: '+str(independent['total']),'Diferença DAS: '+str(independent['total']-data['due']),'Base do DAS Proposto: receita NFS-e; RBT12 informado pelo Domínio.'])
                    lines.extend('NFS-e '+name+': '+str(value) for name,value in independent['amounts'].items())
                elif actual==0 and not normal:
                    lines=[line for line in lines if not line.startswith(('DAS calculado:','Diferença DAS:'))]
                    lines.extend(['DAS calculado: 0.00','Diferença DAS: '+str(-data['due']),'Base do DAS Proposto: nenhuma NFS-e normal localizada; revisão obrigatória.'])
            else:lines.append('Consulta NFS-e correspondente e completa não disponível.')
            lines.append('REVISÃO MANUAL OBRIGATÓRIA — retenções, segregação e sublimites não confirmados independentemente.')
            return '\n'.join(lines)
        except Exception as exc:
            return 'Conferência bloqueada ('+Path(path).name+'): '+(str(exc) if isinstance(exc,ValueError) else type(exc).__name__)
    def setup_terminal(self):
        self.terminal_search=QLineEdit(); self.terminal_search.setPlaceholderText('Buscar notas…'); self.terminal_search.setClearButtonEnabled(True)
        layout=self.table.parentWidget().layout()
        layout.insertWidget(layout.indexOf(self.table),self.terminal_search)
        self.terminal_search.textChanged.connect(self.search_notes)
        self.terminal_search_timer=QTimer(self); self.terminal_search_timer.setSingleShot(True); self.terminal_search_timer.setInterval(0); self.terminal_search_timer.timeout.connect(self.search_notes)
        self.table.model().modelReset.connect(lambda:self.terminal_search_timer.start())
        self.table.model().rowsInserted.connect(lambda *_:self.terminal_search_timer.start())
        QShortcut(QKeySequence('Ctrl+K'),self,activated=self.command_palette)
        for index,button in self.nav.items():
            button.setObjectName('terminalNav'); button.setAccessibleName(self.nav_names[index])
        self.log.setFont(QFont('Consolas',11))
        self.batch_console=QPlainTextEdit(); self.batch_console.setReadOnly(True); self.batch_console.setMaximumHeight(100)
        self.batch_console.setFont(QFont('Consolas',10))
        self.batch_table.parentWidget().layout().addWidget(self.batch_console)
        self.log.textChanged.connect(self.refresh_batch_console)
        self.refresh_batch_console()
    def refresh_batch_console(self):
        self.batch_console.setPlainText('\n'.join(self.log.toPlainText().splitlines()[-8:]))
        self.batch_console.verticalScrollBar().setValue(self.batch_console.verticalScrollBar().maximum())
    def search_notes(self,*_):
        query=self.terminal_search.text().casefold().strip()
        for row in range(self.table.rowCount()):
            values=' '.join(self.table.item(row,col).text() for col in range(self.table.columnCount()) if self.table.item(row,col))
            self.table.setRowHidden(row,query not in values.casefold())
    def command_palette(self):
        dialog=QDialog(self); dialog.setWindowTitle('Comandos rápidos'); dialog.resize(420,320)
        layout=QVBoxLayout(dialog); search=QLineEdit(); search.setPlaceholderText('Localizar módulo…'); layout.addWidget(search)
        results=QListWidget(); layout.addWidget(results)
        def populate():
            results.clear()
            for index,name in self.nav_names.items():
                if search.text().casefold() in name.casefold():
                    item=QListWidgetItem(name); item.setData(Qt.ItemDataRole.UserRole,index); results.addItem(item)
            if results.count():results.setCurrentRow(0)
        def activate(item=None):
            item=item or results.currentItem()
            if item is not None:
                self.navigate(item.data(Qt.ItemDataRole.UserRole)); dialog.accept()
        search.textChanged.connect(populate); search.returnPressed.connect(activate); results.itemActivated.connect(activate)
        populate(); search.setFocus(); dialog.exec()
    def toggle_sidebar(self):
        self.sidebar_collapsed=not self.sidebar_collapsed
        collapsed=self.sidebar_collapsed
        self.sidebar.setFixedWidth(68 if collapsed else self.sidebar_expanded_width)
        self.sidebar.layout().setContentsMargins(9,18,9,12) if collapsed else self.sidebar.layout().setContentsMargins(16,24,16,16)
        for label in (self.sidebar_brand,self.sidebar_subtitle,self.sidebar_version,self.certstatus):
            label.setVisible(not collapsed)
        self.sidebar_toggle.setText('›' if collapsed else '‹')
        self.sidebar_toggle.setToolTip('Expandir menu' if collapsed else 'Recolher menu')
        self.sidebar_toggle.setAccessibleName(self.sidebar_toggle.toolTip()+' lateral')
        for index,button in self.nav.items():
            button.setText('' if collapsed else self.nav_names[index])
            button.setIcon(retro_nav_icon(index if index<6 else 0) if collapsed else QIcon())
            button.setIconSize(QSize(32,32) if collapsed else QSize(20,20))
            button.setToolTip(self.nav_names[index])
    def eventFilter(self,obj,event):
        if event.type()==QEvent.Type.Wheel and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if isinstance(obj,QWidget) and (obj is self or self.isAncestorOf(obj) or obj.window() is self):
                delta=event.angleDelta().y()
                if delta:
                    self._zoom_wheel_remainder+=delta
                    steps=int(self._zoom_wheel_remainder/120)
                    if steps:
                        self._zoom_wheel_remainder-=steps*120
                        size=max(9,min(20,int(self.size.currentText())+steps))
                        self.size.setCurrentText(str(size))
                        self.statusBar().showMessage(f'Zoom: {round(size/12*100)}%',1800)
                    event.accept()
                    return True
        return super().eventFilter(obj,event)
    def build_registry(self):
        self.registry_path=self.base/'empresas.json'
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(24,20,24,20); self.stack.addWidget(page)
        title=QLabel('Cadastro de Empresas'); title.setObjectName('heading'); layout.addWidget(title)
        layout.addWidget(QLabel('Pasta de destino: código-apelido. Vincule o CNPJ antes de baixar XMLs.'))
        self.registry_search=QLineEdit(); self.registry_search.setPlaceholderText('Pesquisar código, apelido ou CNPJ'); layout.addWidget(self.registry_search)
        self.registry_table=QTableWidget(0,3); self.registry_table.setHorizontalHeaderLabels(['Código','Apelido','CNPJ']); self.registry_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.registry_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection); self.registry_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.registry_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch); layout.addWidget(self.registry_table,1)
        buttons=QHBoxLayout(); layout.addLayout(buttons)
        for label,action in [('Nova empresa',lambda:self.edit_registry(False)),('Editar / vincular CNPJ',lambda:self.edit_registry(True)),('Selecionar todas',self.registry_table.selectAll),('Limpar seleção',self.registry_table.clearSelection),('Excluir selecionadas',self.delete_registry),('Importar em lote',self.bulk_registry)]:
            b=QPushButton(label); b.clicked.connect(action); buttons.addWidget(b)
        self.registry_count=QLabel('0 selecionadas'); layout.addWidget(self.registry_count)
        self.registry_table.itemSelectionChanged.connect(lambda:self.registry_count.setText(f'{len(self.selected_registry_codes())} selecionadas'))
        self.registry_search.textChanged.connect(self.refresh_registry)
        self.refresh_registry()
    def refresh_registry(self):
        try: rows=registry.load(self.registry_path)
        except Exception as e:
            QMessageBox.warning(self,'Cadastro',str(e)); return
        term=self.registry_search.text().casefold()
        rows=[r for r in rows if term in ' '.join(r.values()).casefold()]
        self.registry_table.clearSelection()
        self.registry_table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            for j,k in enumerate(('code','alias','cnpj')):
                self.registry_table.setItem(i,j,QTableWidgetItem(r[k]))
    def selected_registry_codes(self):
        return {self.registry_table.item(i.row(),0).text() for i in self.registry_table.selectionModel().selectedRows() if self.registry_table.item(i.row(),0)}
    def selected_registry(self):
        codes=self.selected_registry_codes()
        if len(codes)!=1:
            QMessageBox.information(self,'Cadastro','Selecione uma única empresa para editar.'); return None
        return next(iter(codes))
    def edit_registry(self,editing):
        if self.busy:return
        try:
            rows=registry.load(self.registry_path)
            code=self.selected_registry() if editing else None
            if editing and not code:return
            old=next((r for r in rows if r['code']==code),{})
            dialog=QDialog(self); dialog.setWindowTitle('Cadastro de empresa'); form=QFormLayout(dialog)
            fields={}
            for k,label in [('code','Código'),('alias','Apelido'),('cnpj','CNPJ (opcional)')]:
                fields[k]=QLineEdit(old.get(k,'')); form.addRow(label,fields[k])
            buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel); buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); form.addRow(buttons)
            if not dialog.exec():return
            new=registry.entry(**{k:w.text() for k,w in fields.items()})
            registry.save(self.registry_path,[r for r in rows if r['code']!=code]+[new]); self.refresh_registry()
        except Exception as e:QMessageBox.warning(self,'Cadastro',str(e))
    def delete_registry(self):
        if self.busy:return
        codes=self.selected_registry_codes()
        if not codes:return
        if QMessageBox.question(self,'Excluir',f'Excluir {len(codes)} cadastro(s) selecionado(s)? Os XMLs existentes serão preservados.')!=QMessageBox.StandardButton.Yes:return
        try:
            registry.save(self.registry_path,[r for r in registry.load(self.registry_path) if r['code'] not in codes]); self.refresh_registry()
        except Exception as e:QMessageBox.warning(self,'Cadastro',str(e))
    def bulk_registry(self):
        if self.busy:return
        dialog=QDialog(self); dialog.setWindowTitle('Importar empresas em lote'); dialog.resize(600,450); layout=QVBoxLayout(dialog)
        layout.addWidget(QLabel('Cole uma empresa por linha, no formato código-apelido;CNPJ (CNPJ opcional).'))
        field=QPlainTextEdit(); field.setPlaceholderText('1-EMPRESA A;12345678000195'); layout.addWidget(field)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel); buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); layout.addWidget(buttons)
        if not dialog.exec():return
        try:
            rows=registry.load(self.registry_path); incoming=registry.parse_bulk(field.toPlainText())
            merged,added,updated=registry.merge_bulk(rows,incoming)
            registry.save(self.registry_path,merged); self.refresh_registry()
            QMessageBox.information(self,'Cadastro',f'{added} cadastradas; {updated} CNPJs vinculados; {len(incoming)-added-updated} existentes preservadas.')
        except Exception as e:QMessageBox.warning(self,'Cadastro',str(e))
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
        QApplication.clipboard().setText(value[2:].strip())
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
        self.sat_result=None
        self.sat_context=None
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(24,20,24,20); self.stack.addWidget(page)
        heading=QLabel('NF-C SAT SEF — Comércio'); heading.setObjectName('heading'); layout.addWidget(heading)
        form=QHBoxLayout(); self.sat_cnpj=QLineEdit(); self.sat_cnpj.setPlaceholderText('CNPJ'); form.addWidget(self.sat_cnpj)
        self.sat_month=QSpinBox(); self.sat_month.setRange(1,12); self.sat_month.setValue(date.today().month); form.addWidget(self.sat_month)
        self.sat_year=QSpinBox(); self.sat_year.setRange(2006,2100); self.sat_year.setValue(date.today().year); form.addWidget(self.sat_year); layout.addLayout(form)
        self.sat_status=QLabel('Distribuição com atraso mínimo de 24 horas.'); self.sat_status.setWordWrap(True); layout.addWidget(self.sat_status)
        buttons=QHBoxLayout(); self.sat_go=QPushButton('Consultar notas'); self.sat_go.setObjectName('primary'); self.sat_go.clicked.connect(lambda:self.start_sat(True)); buttons.addWidget(self.sat_go)
        self.sat_local=QPushButton('Consultar cache'); self.sat_local.clicked.connect(lambda:self.start_sat(False)); buttons.addWidget(self.sat_local); self.sat_download=QPushButton('Baixar XMLs'); self.sat_download.setEnabled(False); self.sat_download.clicked.connect(self.download_sat); buttons.addWidget(self.sat_download); layout.addLayout(buttons)
        self.sat_progress=BlockProgress(); self.sat_progress.setFixedHeight(10); self.sat_progress.hide(); layout.addWidget(self.sat_progress)
        tabs=QTabWidget(); self.sat_tables={}; self.sat_totals={}; self.sat_metrics={}
        for name in ('Entradas','Saídas'):
            pane=QWidget(); pl=QVBoxLayout(pane); cards=QHBoxLayout(); metrics=[]
            for label in (('Vendas identificadas','Demais notas de saída','Notas de venda','Canceladas') if name=='Saídas' else ('Total de entradas','Notas recebidas','Notas válidas','Canceladas')):
                frame=QFrame(); frame.setObjectName('metric'); card=QVBoxLayout(frame); card.addWidget(QLabel(label)); val=MoneyLabel('—'); val.setObjectName('metricValue'); card.addWidget(val); cards.addWidget(frame,1); metrics.append(val)
            pl.addLayout(cards); self.sat_metrics[name]=metrics; self.sat_totals[name]=metrics[0]
            table=QTableWidget(0,8); table.setHorizontalHeaderLabels(['Número','Emissão','Empresa','CFOP','Situação','Valor','Chave','PDF']); table.setShowGrid(False); table.setAlternatingRowColors(True); table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); table.verticalHeader().hide(); table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents); table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch); table.horizontalHeader().setSectionResizeMode(6,QHeaderView.ResizeMode.Interactive); table.setColumnWidth(6,160); table.setMouseTracking(True); table.cellClicked.connect(lambda row,col,t=table:self.copy_cell(t,row,col,5)); table.cellEntered.connect(lambda row,col,t=table:t.viewport().setCursor(Qt.CursorShape.PointingHandCursor if col==5 else Qt.CursorShape.ArrowCursor)); pl.addWidget(table,1); tabs.addTab(pane,name); self.sat_tables[name]=table
        layout.addWidget(tabs,1)
        layout.addWidget(QLabel('Saídas: itens de venda por CFOP, menos descontos; exclui canceladas e demais operações. Indicador gerencial.'))
    def start_sat(self,online):
        if self.busy or self.update_busy:return
        cfg=self.get_config(); cnpj=re.sub(r'[./\s-]','',self.sat_cnpj.text()).upper()
        if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',cnpj) or (online and (not cfg.get('cert') or not cfg.get('password'))):
            QMessageBox.warning(self,'SAT','Informe CNPJ e configure certificado e senha.'); return
        period=f'{self.sat_year.value():04d}-{self.sat_month.value():02d}'
        self.sat_result=None; self.sat_export_confirmed=False; self.sat_context=(cnpj,period); self.sat_download.setEnabled(False)
        self.busy=True; self.sat_go.setEnabled(False); self.sat_local.setEnabled(False); self.sat_progress.setRange(0,0); self.sat_progress.show(); self.sat_status.setText('Processando…')
        for table in self.sat_tables.values():table.setRowCount(0)
        for metrics in self.sat_metrics.values():
            for val in metrics:val.setText('—')
        def worker():
            try:self.q.put(('sat_done',True,sync(self.base,cfg['cert'],cfg['password'],cnpj,period,online)))
            except Exception as exc:self.q.put(('sat_done',False,type(exc).__name__))
        threading.Thread(target=worker,daemon=True).start()
    def download_sat(self):
        if self.busy or self.update_busy or not self.sat_result:return
        if not getattr(self,'sat_export_confirmed',False):
            QMessageBox.warning(self,'SAT','Atualização não confirmada. Sincronize antes de exportar XMLs.');return
        from sat_export import export_xml
        cnpj,period=self.sat_context
        destination=self.fields['out'].text()
        if not destination:
            QMessageBox.warning(self,'SAT','Configure a pasta de destino.');return
        if QMessageBox.question(self,'Baixar XMLs',f'Exportar entradas e saídas de {cnpj}, competência {period}?')!=QMessageBox.StandardButton.Yes:return
        try:
            folders=registry.folder_map(registry.load(self.registry_path))
            registry.target(destination,cnpj,folders)
        except Exception as e:QMessageBox.warning(self,'Cadastro',str(e));return
        rows=self.sat_result
        self.busy=True; self.sat_download.setEnabled(False); self.sat_progress.setRange(0,0); self.sat_progress.show()
        def worker():
            try:self.q.put(('sat_export',True,export_xml(rows,destination,cnpj,period,folders=folders)))
            except Exception as exc:self.q.put(('sat_export',False,type(exc).__name__))
        threading.Thread(target=worker,daemon=True).start()
    def open_sat_pdf(self,key):
        if not re.fullmatch(r'[0-9]{44}',key):return
        QApplication.clipboard().setText(key)
        if QDesktopServices.openUrl(QUrl('https://tributario.sef.sc.gov.br/tax.NET/Sat.NFe.Web/Consultas/ConsultaPublicaNFe.aspx?amb=PROD')):
            self.statusBar().showMessage('Chave copiada. Cole na consulta pública SEF/SC.',15000)
        else:QMessageBox.warning(self,'DANFE','Não foi possível abrir o navegador. A chave foi copiada.')
    def navigate(self,i):
        self.stack.setCurrentIndex(i)
        for j,b in self.nav.items():b.setChecked(i==j)
    def update_status(self,*_):
        self.certstatus.setText('Procurador: '+self.active_profile+'\nCertificado A1: '+('selecionado' if Path(self.fields['cert'].text()).is_file() else 'não configurado')); self.envlabel.setText('Ambiente: '+self.env.currentText())
    def choose(self,k):
        p=QFileDialog.getOpenFileName(self,'Certificado','','Certificado (*.pfx *.p12)')[0] if k=='cert' else QFileDialog.getExistingDirectory(self,'Pasta de destino')
        if p:
            if k=='cert' and os.path.normcase(os.path.abspath(p))!=os.path.normcase(os.path.abspath(self.fields[k].text())):self.fields['password'].clear()
            self.fields[k].setText(p)
    def switch_profile(self,name):
        if not name or name==self.active_profile:return
        if self.busy or self.update_busy:
            self.profile_combo.blockSignals(True); self.profile_combo.setCurrentText(self.active_profile); self.profile_combo.blockSignals(False); return
        profile=self.profiles[name]
        try:
            pw=credentials.profile_password(name,profile) if profile.get('remember_password') else ''
            settings=credentials.load(self.settings); settings.update(profiles=self.profiles,active_profile=name,cert=profile.get('cert',''),remember_password=bool(profile.get('remember_password')))
            credentials.write_settings(self.settings,settings)
        except Exception:
            self.profile_combo.blockSignals(True); self.profile_combo.setCurrentText(self.active_profile); self.profile_combo.blockSignals(False)
            QMessageBox.warning(self,'Procurador','Não foi possível carregar o perfil.');return
        self.active_profile=name; self.fields['password'].clear(); self.fields['cert'].setText(profile.get('cert','')); self.fields['password'].setText(pw)
        self.remcert.setChecked(bool(profile.get('cert'))); self.rempw.setChecked(bool(profile.get('remember_password'))); self.update_status()
    def add_profile(self):
        if self.busy or self.update_busy:return
        name,ok=QInputDialog.getText(self,'Adicionar procurador','Nome do procurador:')
        name=name.strip().upper()
        if not ok:return
        if not name or len(name)>80 or name in self.profiles:
            QMessageBox.warning(self,'Procurador','Informe um nome novo e válido.');return
        self.profiles[name]={}; self.profile_combo.addItem(name); self.profile_combo.setCurrentText(name)
    def save(self):
        if self.busy or self.update_busy:return False
        try:
            cert=self.fields['cert'].text(); pw=self.fields['password'].text()
            if self.rempw.isChecked() and (not self.remcert.isChecked() or not pw):raise ValueError()
            if self.remcert.isChecked() and not Path(cert).is_file():raise ValueError()
            settings=credentials.load(self.settings); settings.update(profiles=self.profiles,cnpj=self.fields['cnpj'].text(),out=self.fields['out'].text(),env=self.env.currentText()); credentials.save_profile(self.settings,settings,self.active_profile,cert if self.remcert.isChecked() else '',pw,self.rempw.isChecked()); self.profiles=credentials.profiles(settings); self.record('Aplicativo: configurações salvas'); return True
        except Exception: self.record('Falha técnica: armazenamento de credenciais'); QMessageBox.warning(self,'Configurações','Confira certificado, senha e credenciais do Windows.'); return False
    def remove(self):
        if self.busy or self.update_busy:return
        if QMessageBox.question(self,'Credenciais','Remover somente as credenciais de '+self.active_profile+'?')!=QMessageBox.StandardButton.Yes:return
        try:
            s=credentials.load(self.settings); s['profiles']=self.profiles; credentials.save_profile(self.settings,s,self.active_profile,'','',False); self.profiles=credentials.profiles(s); self.fields['cert'].clear(); self.fields['password'].clear(); self.remcert.setChecked(False); self.rempw.setChecked(False); self.record('Aplicativo: credenciais removidas')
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
        cfg={k:(w.currentText() if isinstance(w,QComboBox) else str(w.value()) if isinstance(w,QSpinBox) else w.text()) for k,w in self.fields.items()}; cfg.update(env=self.env.currentText(),format='XML' if self.operation.currentIndex()==1 else 'CONSULTA')
        cfg['folders']=registry.folder_map(registry.load(self.registry_path))
        return cfg
    def start(self):
        if self.busy or self.update_busy:return
        cfg=self.get_config()
        if not valid_cnpj(re.sub(r'\D','',cfg['cnpj'])) or not Path(cfg['cert']).is_file() or not cfg['password']:
            QMessageBox.warning(self,'Consulta','Confira o CNPJ e configure o certificado e a senha.');return
        if cfg['format']=='XML':
            try:
                if cfg['env']!='Produção':raise ValueError('Exportação de testes desabilitada para evitar mistura com produção.')
                registry.target(cfg['out'],re.sub(r'\D','',cfg['cnpj']),cfg['folders'])
            except ValueError as e:QMessageBox.warning(self,'Cadastro',str(e));return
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
        if cfg['format']=='XML':
            try:
                if cfg['env']!='Produção':raise ValueError('Exportação de testes desabilitada.')
                for c in companies:registry.target(cfg['out'],c,cfg['folders'])
            except ValueError as e:QMessageBox.warning(self,'Cadastro',str(e));return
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
                        status,until,rows=m[2]; self.sat_result=rows; self.sat_export_confirmed=status.startswith('118'); self.sat_download.setEnabled(self.sat_export_confirmed and any(st=='Recebida' for _,st in rows)); msg=status+(' | Próxima consulta: '+datetime.fromtimestamp(until).strftime('%d/%m %H:%M') if until>time.time() else '')
                        if status.startswith('9999'):
                            msg='SAT indisponível (9999) — dados do cache; faturamento pode estar incompleto. '+msg
                        elif not status.startswith('118'):
                            msg='Dados locais — confira o retorno da SEF/SC. '+msg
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
                                button=QPushButton(); button.setIcon(self.pdf_icon(self.theme.currentText()=='Escuro')); button.setIconSize(QSize(24,24)); button.setToolTip('Copiar chave e abrir consulta NF-e SEF/SC'); button.setEnabled(bool(re.fullmatch(r'[0-9]{44}',r[1]))); button.clicked.connect(lambda checked=False,k=r[1]:self.open_sat_pdf(k)); table.setCellWidget(i,7,button)
                    else:msg='Falha SAT: '+m[2]+' | Consulte o cache; não repita imediatamente.'
                    self.sat_status.setText(msg); self.sat_status.setStyleSheet('font-weight:600;color:'+('#fbbf24' if self.theme.currentText()=='Escuro' else '#92400e')+';' if 'CACHE' in msg or 'Falha' in msg else ''); self.record('Aplicativo: SAT '+msg if '9999' in msg else 'SAT: '+msg)
                elif m[0]=='sat_export':
                    self.busy=False; self.sat_download.setEnabled(getattr(self,'sat_export_confirmed',False) and any(st=='Recebida' for _,st in (self.sat_result or []))); self.sat_progress.hide()
                    if m[1]:QMessageBox.information(self,'SAT',f'{m[2]} XMLs disponíveis na pasta de destino.')
                    else:QMessageBox.warning(self,'SAT','Exportação interrompida: '+m[2]+'. Arquivos existentes preservados; confira a pasta.')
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
        dark=self.theme.currentText()=='Escuro'; size=int(self.size.currentText()); bg,side,field,fg,border,accent,hover=('#111518','#181d22','#151a1f','#dce3e9','#303941','#315a87','#26394c') if dark else ('#f7f8fa','#e9edf1','#ffffff','#263544','#d5dce4','#244f83','#dce6f3')
        selection='#26394c' if dark else '#dce6f3'; value_color='#91b9e4' if dark else '#244f83'; palette=QApplication.instance().palette(); palette.setColor(QPalette.ColorRole.Highlight,QColor(selection)); palette.setColor(QPalette.ColorRole.HighlightedText,QColor(fg)); palette.setColor(QPalette.ColorRole.Link,QColor(value_color)); QApplication.instance().setPalette(palette); QApplication.instance().setFont(QFont('Segoe UI',size)); self.setStyleSheet(f'''QWidget {{background:{bg};color:{fg};}} QFrame#sidebar,QFrame#sidebar QLabel {{background:{side};}} QLabel#heading {{font-size:{size+5}pt;font-weight:600;}} QLabel#brand {{font-size:{size+5}pt;font-weight:700;}} QFrame#metric {{background:{field};border:1px solid {border};border-radius:4px;}} QFrame#metric QLabel {{background:{field};}} QLabel#metricValue {{font-family:Consolas;font-size:{size+5}pt;font-weight:600;color:{value_color};}} QPushButton,QLineEdit,QComboBox,QSpinBox {{background:{field};border:1px solid {border};border-radius:4px;padding:5px;}} QPushButton:hover,QPushButton:checked {{background:{hover};}} QPushButton#primary {{background:{accent};color:white;font-weight:600;}} QPushButton:disabled {{color:#888;}} QTableWidget,QPlainTextEdit {{background:{field};alternate-background-color:{side};border:1px solid {border};gridline-color:{border};}} QTableWidget::item:selected {{color:{fg};}} QTableWidget {{selection-background-color:{selection};selection-color:{fg};outline:0;}} QLineEdit:focus,QComboBox:focus,QSpinBox:focus {{border:1px solid {accent};}} QComboBox::drop-down {{border:0;width:24px;}} QHeaderView::section {{background:{side};color:{fg};padding:5px;border:0;border-bottom:1px solid {border};}} QProgressBar {{background:{border};border:0;}} QProgressBar::chunk {{background:{accent};}} QToolButton#sidebarToggle {{background:transparent;border:0;padding:0;color:{fg};font-size:{size+3}pt;}} QToolButton#sidebarToggle:hover {{background:{hover};border-radius:4px;}} QComboBox QAbstractItemView {{background:{field};selection-background-color:{hover};}} QPushButton#terminalNav {{text-align:left;border:0;background:transparent;padding:7px;}} QPushButton#terminalNav:checked {{background:{selection};border-left:2px solid {value_color};}} QPushButton#terminalNav:hover {{background:{hover};}}'''); self.sidebar_expanded_width=max(205,205+(size-12)*12)
        if not self.sidebar_collapsed:self.sidebar.setFixedWidth(self.sidebar_expanded_width)
        row_height=max(30,size*2+8) if self.density.currentText()=='Compacta' else max(42,size*3+8)
        for table in [self.table,self.batch_table,self.registry_table,*self.sat_tables.values()]:table.verticalHeader().setDefaultSectionSize(row_height)
        self.progress.update(); self.batch_progress.update(); self.render()
        self.search_notes()
        try:self.appearance.write_text(json.dumps(dict(theme=self.theme.currentText(),size=size,channel=self.update_channel.currentText(),density=self.density.currentText())),encoding='utf-8')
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
