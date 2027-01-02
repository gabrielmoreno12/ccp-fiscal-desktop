import os, sys, json, re, queue, threading, time, traceback, platform, subprocess, sqlite3
if __name__=='__main__' and sys.argv[1:]==['--homologacao-offline']:
    from homologacao import main
    sys.exit(main())

from pathlib import Path
from decimal import Decimal
from datetime import date, datetime, timedelta
from PySide6.QtCore import QObject, Qt, QTimer, QUrl, QSize, QPointF, QRectF, QLockFile, QEvent, QItemSelectionModel, QThread, Signal
from PySide6.QtGui import QFont, QFontMetrics, QColor, QShortcut, QKeySequence, QDesktopServices, QIcon, QPixmap, QPainter, QPen, QPolygonF, QCursor, QPalette
from PySide6.QtWidgets import *
import backup_ui
import invoice_queue as invoices
import commerce
import commerce_ui
import bridge_monitor as journal
import pgdas_ui
import credentials
import registry
import certificate
from core import run, HOSTS, valid_cnpj
from report import money
from batch import Control, Cancelled, parse_companies, execute
from updater import check_latest, download_installer, APP_VERSION, APP_TAG, APP_LABEL
from safety import fiscal_status, backup_settings
from sat import probe, sync

import slate_ui as slate
import xp_ui
import xp_style
from exercises import EXERCISES

CERT_STATUS_DEBOUNCE_MS = 300

# Separate roles keep display text, fiscal values and row identity independent.
DAS_NUMBER = int(Qt.ItemDataRole.UserRole) + 1
DAS_RECORD = DAS_NUMBER + 1
DAS_STATUS = DAS_NUMBER + 2

class DasAmount(QTableWidgetItem):
    def __lt__(self,other):
        a,b=self.data(DAS_NUMBER),other.data(DAS_NUMBER)
        if a is None or b is None:
            return a is not None and b is None
        return Decimal(a)<Decimal(b)

class DasDivider(slate.TintedRows):
    def paint(self,painter,option,index):
        if index.column()!=7:
            super().paint(painter,option,index)
            return
        opt=QStyleOptionViewItem(option)
        self.initStyleOption(opt,index)
        kind=index.data(Qt.ItemDataRole.UserRole)
        selected=bool(opt.state & QStyle.StateFlag.State_Selected)
        pal=opt.palette
        bg=pal.alternateBase() if index.row()%2 else pal.base()
        if kind in ('divergence','retained'):
            bg=index.data(Qt.ItemDataRole.BackgroundRole)
        elif selected:bg=pal.highlight()
        painter.save()
        painter.setClipRect(opt.rect)
        painter.fillRect(opt.rect,bg)
        status=index.data(DAS_STATUS) or opt.text.split(' · ',1)[0]
        dark=pal.base().color().lightness()<128
        fg,fill={
            'Disponível para envio de DAS':('#a9d6ff','#193751') if dark else ('#184a78','#e3effb'),
            'Concluída':('#b6f5cd','#204934') if dark else ('#184e30','#d8f3e1'),
            'Divergência':('#ffc9c5','#70343b') if dark else ('#ffffff','#7e0905'),
            'Bloqueado':('#c9d1d9','#30363d') if dark else ('#414b57','#e5e9ee'),
        }.get(status,('#c9d1d9','#252d36') if dark else ('#475569','#ecf0f4'))
        label='Disponível' if status=='Disponível para envio de DAS' else status
        font=QFont(opt.font);font.setBold(True)
        painter.setFont(font)
        maxwidth=max(0,opt.rect.width()-12)
        width=min(maxwidth,painter.fontMetrics().horizontalAdvance(label)+16)
        height=min(opt.rect.height()-6,painter.fontMetrics().height()+6)
        rect=QRectF(opt.rect.left()+6,opt.rect.center().y()-height/2,width,height)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen);painter.setBrush(QColor(fill));painter.drawRoundedRect(rect,5,5)
        painter.setPen(QColor(fg))
        painter.drawText(rect,int(Qt.AlignmentFlag.AlignCenter),painter.fontMetrics().elidedText(label,Qt.TextElideMode.ElideRight,max(0,int(width)-10)))
        extra=opt.text.partition(' · ')[2]
        if extra:
            painter.setFont(opt.font);painter.setPen(QColor('white') if not dark and kind=='divergence' else pal.text().color())
            rest=opt.rect.adjusted(int(width)+12,0,-4,0)
            painter.drawText(rest,int(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter),painter.fontMetrics().elidedText(extra,Qt.TextElideMode.ElideRight,max(0,rest.width())))
        if selected and kind in ('divergence','retained'):
            painter.setPen(pal.link().color());painter.drawLine(opt.rect.topLeft(),opt.rect.topRight());painter.drawLine(opt.rect.bottomLeft(),opt.rect.bottomRight())
        painter.restore()

class DasTable(QTableWidget):
    """One model and one selection, with a synchronized overlay for frozen columns."""
    def __init__(self):
        super().__init__(0,8)
        self.setHorizontalHeaderLabels(['Empresa / relatório','Receita SN','Receita conferida','Dif. receita','DAS SN','DAS Proposto','Dif. DAS','Situação'])
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        xp_ui.company_rows(self)
        self.setItemDelegate(DasDivider(self))
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.horizontalHeader().setSectionsMovable(False)
        self.horizontalHeader().moveSection(7,1)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.horizontalHeader().setStretchLastSection(False)
        self.setAlternatingRowColors(True)
        self.frozen=QTableView(self)
        view=self.frozen
        view.setObjectName('dasFrozen')
        view.setModel(self.model());view.setSelectionModel(self.selectionModel())
        view.setItemDelegate(DasDivider(view))
        view.setSelectionMode(self.selectionMode());view.setSelectionBehavior(self.selectionBehavior())
        view.setEditTriggers(self.editTriggers())
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.setShowGrid(False);view.setAlternatingRowColors(True)
        view.horizontalHeader().setSectionsMovable(False)
        view.horizontalHeader().moveSection(7,1)
        view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for col in range(1,7):view.hideColumn(col)
        view.setFrameShape(QFrame.Shape.NoFrame)
        view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.verticalScrollBar().valueChanged.connect(view.verticalScrollBar().setValue)
        view.verticalScrollBar().valueChanged.connect(self.verticalScrollBar().setValue)
        self.horizontalHeader().sectionResized.connect(self.sync_columns)
        view.horizontalHeader().sectionResized.connect(self.resize_fixed)
        self.verticalHeader().sectionResized.connect(lambda row,old,new:view.setRowHeight(row,new))
        self.geometry_timer=QTimer(self)
        self.geometry_timer.setSingleShot(True)
        self.geometry_timer.timeout.connect(self.sync_geometry)
        self.model().rowsInserted.connect(lambda *_:self.geometry_timer.start(0))
        self.model().rowsRemoved.connect(lambda *_:self.geometry_timer.start(0))
        self.horizontalScrollBar().rangeChanged.connect(lambda *_:self.geometry_timer.start(0))
        self._sizing=False
        self.sync_geometry()

    def resize_fixed(self,col,old,new):
        if col in (0,7) and not self._sizing:
            limit=max(100,self.viewport().width()-self.columnWidth(7 if col==0 else 0)-80)
            self.setColumnWidth(col,min(new,limit))
            self.sync_columns()

    def sync_columns(self,*args):
        if not hasattr(self,'frozen') or getattr(self,'_sizing',False):return
        self._sizing=True
        try:
            for col in (0,7):self.frozen.setColumnWidth(col,self.columnWidth(col))
        finally:self._sizing=False
        self.sync_geometry()

    def sync_geometry(self):
        if not hasattr(self,'frozen'):return
        view=self.frozen
        view.verticalHeader().setFixedWidth(self.verticalHeader().width())
        view.horizontalHeader().setFixedHeight(self.horizontalHeader().height())
        view.verticalHeader().setDefaultSectionSize(self.verticalHeader().defaultSectionSize())
        width=self.verticalHeader().width()+self.columnWidth(0)+self.columnWidth(7)
        view.setGeometry(self.frameWidth(),self.frameWidth(),min(width,self.viewport().width()+self.verticalHeader().width()),
                         self.horizontalHeader().height()+self.viewport().height())
        view.verticalScrollBar().setValue(self.verticalScrollBar().value())
        view.raise_()
        view.show()

    def paintEvent(self,event):
        super().paintEvent(event)
        # Follow the boundary between DAS SN and DAS Proposto, including empty rows.
        x=self.columnViewportPosition(5)
        if hasattr(self,'frozen') and self.columnWidth(0)+self.columnWidth(7)<x<self.viewport().width():
            painter=QPainter(self.viewport())
            painter.setPen(QPen(QColor('#8099b5'),2))
            painter.drawLine(x,0,x,self.viewport().height())
            painter.end()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'frozen'):
            if getattr(self,'_fit_width',None)!=self.width():self.fit_columns()
            else:self.sync_geometry()

    def fit_columns(self):
        if not hasattr(self,'frozen') or self._sizing:return
        self._fit_width=self.width()
        available=max(300,self.viewport().width())
        fm=self.fontMetrics()
        # Enough width for amounts and headers; wider windows distribute remaining space.
        name=max(fm.horizontalAdvance('Empresa / relatório')+24, min(340, max([0]+[fm.horizontalAdvance(self.item(r,0).text())+18 for r in range(self.rowCount()) if self.item(r,0)])))
        name=min(max(150,name),max(150,int(available*.36)))
        state=max(118,fm.horizontalAdvance('Disponível')+32)
        widths=[name]+[max(fm.horizontalAdvance(self.horizontalHeaderItem(c).text())+22,
                   max([fm.horizontalAdvance('999.999,99')+14]+[QFontMetrics(self.item(r,c).font()).horizontalAdvance(self.item(r,c).text())+18 for r in range(self.rowCount()) if self.item(r,c)])) for c in range(1,7)]+[state]
        extra=max(0,available-sum(widths))
        widths[0]+=extra//3; widths[7]+=extra//9
        rem=available-sum(widths)
        if rem>0:
            for c in range(1,7):widths[c]+=rem//6+(1 if c<=rem%6 else 0)
        self._sizing=True
        try:
            for col,width in enumerate(widths):self.setColumnWidth(col,width)
        finally:self._sizing=False
        self.sync_columns()

    def setRowHidden(self,row,hidden):
        super().setRowHidden(row,hidden)
        if hasattr(self,'frozen'):self.frozen.setRowHidden(row,hidden)

    def scrollTo(self,index,hint=QAbstractItemView.ScrollHint.EnsureVisible):
        if not hasattr(self,'frozen'):
            super().scrollTo(index,hint)
            return
        # Fixed columns are always visible; do not reset horizontal position on selection.
        previous=self.horizontalScrollBar().value()
        super().scrollTo(index,hint)
        if index.column() in (0,7):
            self.horizontalScrollBar().setValue(previous)
        else:
            left=self.visualRect(index).left()
            fixed=self.columnWidth(0)+self.columnWidth(7)
            if left<fixed:
                self.horizontalScrollBar().setValue(self.horizontalScrollBar().value()+left-fixed)

    def sort_indicator(self,col,order):
        for header in (self.horizontalHeader(),self.frozen.horizontalHeader()):
            header.setSortIndicator(col,order);header.setSortIndicatorShown(True)

class MoneyLabel(QLabel):
    def setText(self,value):
        super().setText(value)
        self.setCursor(Qt.CursorShape.PointingHandCursor if value.startswith('R$') else Qt.CursorShape.ArrowCursor)
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.text().startswith('R$'):
            self.window().copy_money(self.text())
        super().mouseReleaseEvent(event)

class DasNumberLabel(QLabel):
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.window().copy_number(self.text().partition(':')[2].strip())
        super().mouseReleaseEvent(event)

class DasNumberDetails(QPlainTextEdit):
    def mouseReleaseEvent(self,event):
        super().mouseReleaseEvent(event)
        if event.button()!=Qt.MouseButton.LeftButton or self.textCursor().hasSelection():
            return
        pos=event.position().toPoint() if hasattr(event,'position') else event.pos()
        cursor=self.cursorForPosition(pos)
        text=cursor.block().text()
        for match in re.finditer(r'(?<![\w.,])[+-]?\d+(?:[.,]\d+)*%?(?![\w.,])',text):
            if match.start()<=cursor.positionInBlock()<match.end():
                self.window().copy_number(match.group())
                break

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('CCP Fiscal | '+APP_LABEL); self.resize(1240,820); self.setMinimumSize(850,600)
        self.base=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'; self.base.mkdir(parents=True,exist_ok=True)
        self.settings=self.base/'configuracoes.json'; self.appearance=self.base/'aparencia.json'; self.logfile=self.base/'diagnostico.txt'
        try: saved=credentials.load(self.settings)
        except Exception: saved={}
        try: ap=json.loads(self.appearance.read_text(encoding='utf-8'))
        except Exception: ap={}
        self.q=queue.Queue(); self.update_busy=False; self.busy=False; self.control=None; self.batch_results={}; self.failed=[]; self.result=None; self.profiles=credentials.profiles(saved); self.active_profile=saved.get('active_profile','CCP'); self.active_profile=self.active_profile if self.active_profile in self.profiles else 'CCP'; self.saved_cert=self.profiles[self.active_profile].get('cert',''); self.fields={}; self.session_passwords={}; self._cert_alerts=set()
        central=QWidget(); self.setCentralWidget(central); outer=QHBoxLayout(central); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        side=QFrame(); self.sidebar=side; self.sidebar_collapsed=False; self.sidebar_expanded_width=205; side.setObjectName('sidebar'); side.setFixedWidth(205); sl=QVBoxLayout(side); sl.setContentsMargins(10,18,10,12)
        brand=QLabel('CCP | Fiscal'); brand.setObjectName('brand'); self.sidebar_brand=brand
        header=QHBoxLayout(); header.setContentsMargins(0,0,0,0); header.setSpacing(2); header.addWidget(brand,1)
        self.sidebar_toggle=QToolButton(); self.sidebar_toggle.setObjectName('sidebarToggle'); self.sidebar_toggle.setFixedSize(23,24); self.sidebar_toggle.setToolTip('Recolher menu'); self.sidebar_toggle.setAccessibleName('Recolher menu lateral'); self.sidebar_toggle.clicked.connect(self.toggle_sidebar)
        header.addWidget(self.sidebar_toggle,0,Qt.AlignmentFlag.AlignRight); sl.addLayout(header)
        self.sidebar_subtitle=QLabel('CCP Soluções Contábeis'); sl.addWidget(self.sidebar_subtitle); self.sidebar_spacer=QSpacerItem(0,8); sl.addSpacerItem(self.sidebar_spacer)
        self.stack=xp_ui.Pages(); self.nav={}; self.nav_names={}
        slate.navigation(self,sl)
        self.update_progress=xp_ui.Progress(); self.update_progress.hide(); sl.addWidget(self.update_progress); self.certstatus=QLabel(); self.certstatus.setWordWrap(True); sl.addWidget(self.certstatus); self.sidebar_version=QLabel('Desktop • '+APP_LABEL); sl.addWidget(self.sidebar_version); outer.addWidget(side); slate.mount(self,outer)
        for label in (self.certstatus,self.sidebar_version,self.sidebar_subtitle):label.setObjectName('quiet')
        page=QWidget(); v=QVBoxLayout(page); v.setContentsMargins(24,20,24,16); v.setSpacing(12); self.stack.addWidget(page)
        title=QLabel('Consulta de NFS-e'); title.setObjectName('heading'); v.addWidget(title)
        form=QGridLayout(); prev=date.today().replace(day=1)-timedelta(days=1)
        self.fields['cnpj']=QLineEdit(saved.get('cnpj','')); self.fields['cnpj'].setPlaceholderText('CNPJ do cliente'); self.fields['cnpj'].setMaxLength(18)
        self.fields['month']=QComboBox(); self.fields['month'].addItems([f'{i:02d}' for i in range(1,13)]); self.fields['month'].setCurrentIndex(prev.month-1)
        self.fields['year']=QSpinBox(); self.fields['year'].setRange(2000,2100); self.fields['year'].setValue(prev.year)
        self.operation=QComboBox(); self.operation.addItems(['Somente consultar NFS-e','Consultar e baixar XML'])
        for i,(label,w) in enumerate([('CNPJ do cliente',self.fields['cnpj']),('Mês',self.fields['month']),('Ano',self.fields['year']),('Operação',self.operation)]): form.addWidget(QLabel(label),0,i); form.addWidget(w,1,i)
        form.setColumnStretch(0,2); form.setColumnStretch(3,2); v.addLayout(form)
        self.go=QPushButton('Executar consulta')
        self.go.setObjectName('primary')
        self.go.clicked.connect(self.start)
        folder_button=QPushButton('Abrir pasta')
        folder_button.clicked.connect(self.folder)
        xp_ui.page_header(v,title,self.go,folder_button)
        self.envlabel=QLabel()
        v.addWidget(self.envlabel,0,Qt.AlignmentFlag.AlignRight)
        self.progress=xp_ui.Progress(); self.progress.setRange(0,1); self.progress.setValue(0); v.addWidget(self.progress)
        cards=QHBoxLayout(); self.metrics=[]
        for label in ['Faturamento normal','Notas emitidas','Canceladas','Com retenções']:
            f=QFrame(); f.setObjectName('metric'); l=QVBoxLayout(f); l.addWidget(QLabel(label)); val=MoneyLabel('—'); val.setObjectName('metricValue'); l.addWidget(val); self.metrics.append(val); cards.addWidget(f,1)
        v.addLayout(cards); self.fiscal_indicator=QLabel('Aguardando consulta'); v.addWidget(self.fiscal_indicator); self.summary=QLabel('Aguardando consulta'); self.summary.setWordWrap(True); v.addWidget(self.summary)
        bar=QHBoxLayout(); bar.addWidget(QLabel('Notas fiscais emitidas')); bar.addStretch(); self.filter=QComboBox(); self.filter.addItems(['Todas','Normais','Canceladas','Com retenções','Substituídas','Devoluções','Estornos','A conferir']); self.filter.currentIndexChanged.connect(self.render); bar.addWidget(self.filter); v.addLayout(bar)
        self.table=QTableWidget(0,7); self.table.setItemDelegate(slate.TintedRows(self.table)); self.table.setHorizontalHeaderLabels(['Número','Emissão','Tomador','Situação','Valor','Retenções','PDF']); self.table.verticalHeader().hide(); self.table.setAlternatingRowColors(True); self.table.setShowGrid(False); self.table.setMouseTracking(True); self.table.cellEntered.connect(lambda row,col:self.table.viewport().setCursor(Qt.CursorShape.PointingHandCursor if col==4 else Qt.CursorShape.ArrowCursor)); self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive); self.table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch)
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
        self.cert_validity=QLabel(); self.cert_validity.setWordWrap(True); self.cert_validity.setObjectName('quiet'); fl.addRow('Validade A1',self.cert_validity)
        self.remcert=QCheckBox('Lembrar certificado'); self.remcert.setChecked(bool(self.saved_cert)); self.rempw=QCheckBox('Lembrar senha'); self.rempw.setChecked(bool(self.profiles[self.active_profile].get('remember_password'))); checks=QHBoxLayout(); checks.addWidget(self.remcert); checks.addWidget(self.rempw); checks.addStretch(); fl.addRow('',checks)
        b=QPushButton('Remover credenciais'); b.clicked.connect(self.remove); fl.addRow('',b)
        fl=section('Configurações fiscais')
        self.pgdas_bell=pgdas_ui.sound_setting()
        fl.addRow('',self.pgdas_bell)
        field(fl,'out','Pasta de destino',saved.get('out',str(Path.home()/'Documents'/'CCP-NFSe'))); field(fl,'nsu','NSU inicial — NFS-e','0')
        self.env=QComboBox(); self.env.addItems(list(HOSTS)); self.env.setCurrentText(saved.get('env','Produção')); self.env.currentTextChanged.connect(self.update_status); fl.addRow('Ambiente',self.env)
        fl=section('Aparência')
        self.density=QComboBox(); self.density.addItems(['Compacta','Confortável']); self.density.setCurrentText(ap.get('density','Compacta')); fl.addRow('Densidade',self.density); self.density.currentTextChanged.connect(self.apply)
        self.theme=QComboBox(); self.theme.addItems(xp_style.THEMES); self.theme.setCurrentText(xp_style.migrate_theme(ap.get('theme'))); fl.addRow('Tema',self.theme)
        self.size=QComboBox(); self.size.addItems([str(n) for n in range(9,21)]); self.size.setCurrentText(str(ap.get('size',10))); fl.addRow('Fonte (pt)',self.size); self.theme.currentTextChanged.connect(self.apply); self.size.currentTextChanged.connect(self.apply)
        fl=section('Atualizações — '+APP_LABEL)
        self.update_channel=QComboBox(); self.update_channel.addItems(['Estável','Beta']); self.update_channel.setCurrentText(ap.get('channel','Estável')); fl.addRow('Canal de atualização',self.update_channel); self.update_channel.currentTextChanged.connect(self.apply)
        self.update_button=QPushButton('Verificar atualizações'); self.update_button.clicked.connect(lambda:self.check_updates()); history=QPushButton('Versões anteriores'); self.release_history=history; history.clicked.connect(lambda:QDesktopServices.openUrl(QUrl('https://github.com/gabrielmoreno12/ccp-fiscal-releases/releases'))); actions=QHBoxLayout(); actions.addWidget(self.update_button,1); actions.addWidget(history,1); fl.addRow('',actions)
        for frame in content.findChildren(QFrame,options=Qt.FindChildOption.FindDirectChildrenOnly):
            for label in frame.findChildren(QLabel):
                if label.text() in ('Certificado A1','Senha','Pasta de destino','NSU inicial — NFS-e','Ambiente','Tema','Fonte (pt)','Canal de atualização'):label.setMinimumWidth(190)
        backup_button=self.backup_button=QPushButton('Backups e recuperação')
        backup_button.clicked.connect(lambda:backup_ui.show(self))

        b=QPushButton('Salvar configurações'); b.setObjectName('primary'); b.clicked.connect(self.save); xp_ui.page_header(sv,h,b,backup_button); sections.addStretch()
        diag=QWidget(); dl=QVBoxLayout(diag); dl.setContentsMargins(24,20,24,20); self.stack.addWidget(diag); h=QLabel('Funcionamento / erros'); h.setObjectName('heading'); dl.addWidget(h); self.log=QPlainTextEdit(); self.log.setReadOnly(True); dl.addWidget(self.log,1); b=QPushButton('Exportar diagnóstico'); b.clicked.connect(self.export); xp_ui.page_header(dl,h,b)
        batch=QWidget(); self.stack.addWidget(batch)
        batch_form=QGridLayout()
        self.batch_month=QComboBox(); self.batch_month.addItems([f'{i:02d}' for i in range(1,13)]); self.batch_month.setCurrentIndex(prev.month-1)
        self.batch_year=QSpinBox(); self.batch_year.setRange(2000,2100); self.batch_year.setValue(prev.year)
        self.batch_operation=QComboBox(); self.batch_operation.addItems(['Somente consultar (NFS-e Nacional e SAT-SEF)','Consultar e baixar XML (NFS-e Nacional e SAT-SEF)'])
        for i,(label,w) in enumerate([('Mês',self.batch_month),('Ano',self.batch_year),('Operação',self.batch_operation)]):batch_form.addWidget(QLabel(label),0,i); batch_form.addWidget(w,1,i)
        batch_form.setColumnStretch(2,1)
        fill = QPushButton('Carregar cadastro')
        fill.clicked.connect(self.fill_portfolio)
        batch_form.addWidget(fill,1,3)
        self.batch_input=QPlainTextEdit(); self.batch_input.setPlaceholderText('Cole os CNPJs aqui'); self.batch_input.setMaximumHeight(130)
        buttons=QHBoxLayout(); self.batch_go=QPushButton('Iniciar lote'); self.batch_go.clicked.connect(lambda:self.start_batch(False)); buttons.addWidget(self.batch_go)
        self.retry=QPushButton('Repetir pendências'); self.retry.setEnabled(False); self.retry.clicked.connect(lambda:self.start_batch(True)); buttons.addWidget(self.retry)
        self.pause=QPushButton('Pausar'); self.pause.setEnabled(False); self.pause.clicked.connect(self.toggle_pause); buttons.addWidget(self.pause)
        self.stop=QPushButton('Cancelar'); self.stop.setEnabled(False); self.stop.clicked.connect(self.cancel_batch); buttons.addWidget(self.stop)
        self.batch_progress=xp_ui.Progress(); self.batch_status=QLabel('Aguardando')
        self.batch_total=QLabel('Total conclusivo: —')
        self.batch_total.setWordWrap(True)
        self.batch_total.setToolTip('Soma apenas empresas com consulta conclusiva. Parcial, erro, pendente e resumo incompleto não entram como zero.')
        self.batch_indices={}
        saved_bar=QHBoxLayout()
        self.saved_batch=QLabel()
        self.saved_batch.setWordWrap(True)
        saved_bar.addWidget(self.saved_batch,1)
        self.resume_batch_button=QPushButton('Retomar consultas')
        self.resume_batch_button.clicked.connect(lambda:self.start_batch(True))
        self.discard_batch_button=QPushButton('Descartar fila')
        self.discard_batch_button.clicked.connect(self.discard_queries)
        saved_bar.addWidget(self.resume_batch_button)
        saved_bar.addWidget(self.discard_batch_button)
        self.refresh_queries()
        self.batch_table=QTableWidget(0,6); self.batch_table.setHorizontalHeaderLabels(['CNPJ','Empresa','Situação','Notas','XMLs gravados','NFS-e + vendas SAT']); self.batch_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);
        self.batch_table.setShowGrid(False); self.batch_table.setAlternatingRowColors(True); self.batch_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.batch_table.setMouseTracking(True); self.batch_table.cellEntered.connect(lambda row,col:self.batch_table.viewport().setCursor(Qt.CursorShape.PointingHandCursor if col==5 else Qt.CursorShape.ArrowCursor)); self.batch_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.batch_table.cellDoubleClicked.connect(self.show_batch_result); self.batch_table.cellClicked.connect(lambda row,col:self.copy_cell(self.batch_table,row,col,5)); self.table.cellClicked.connect(lambda row,col:self.copy_cell(self.table,row,col,4))
        self.log.setFont(QFont('Consolas',11))
        self.batch_console=QPlainTextEdit()
        self.batch_console.setReadOnly(True)
        self.batch_console.setFont(QFont('Consolas',10))
        for console in (self.log,self.batch_console):
            console.setObjectName('xpConsole')
        xp_ui.company_rows(self.batch_table)
        self.batch_panel=xp_ui.BatchPanel(self,batch,batch_form,buttons,saved_bar)
        self.batch_panel.arrange(self,xp_style.is_xp(self.theme.currentText()),int(self.size.currentText()),self.density.currentIndex()==0)
        self.log.textChanged.connect(self.refresh_batch_console)
        if self.logfile.exists():self.log.setPlainText(self.logfile.read_text(encoding='utf-8',errors='replace')[-100000:])
        if self.rempw.isChecked() and Path(self.saved_cert).is_file():
            try:self.fields['password'].setText(credentials.profile_password(self.active_profile,self.profiles[self.active_profile]))
            except Exception:self.record('Falha técnica: leitura de credenciais')
        self._cert_status_timer=QTimer(self); self._cert_status_timer.setSingleShot(True); self._cert_status_timer.setInterval(CERT_STATUS_DEBOUNCE_MS); self._cert_status_timer.timeout.connect(self.update_status)
        self.fields['cert'].textEdited.connect(lambda _:self.fields['password'].clear()); self.fields['cert'].textChanged.connect(self._schedule_cert_status_refresh); self.fields['cert'].editingFinished.connect(self._flush_cert_status_refresh); self.fields['password'].textChanged.connect(self._remember_session_password); self.fields['password'].editingFinished.connect(self._flush_cert_status_refresh)
        if self.fields['password'].text():self.session_passwords[self.active_profile]=self.fields['password'].text()
        for key,delta in [('Ctrl++',1),('Ctrl+=',1),('Ctrl+-',-1)]:QShortcut(QKeySequence(key),self,activated=lambda d=delta:self.size.setCurrentIndex(max(0,min(self.size.count()-1,self.size.currentIndex()+d))))
        QShortcut(QKeySequence('Ctrl+0'),self,activated=lambda:self.size.setCurrentText('10'))
        self.profiles_ccp = {}
        self.shared_data = {}
        self.shared_path = ''
        self.shared_error = ''
        self.archive_checks = {}
        self.build_sat()
        self.build_registry()
        self.restore_batch_grid()
        self.build_das(); self.build_pgdas(); self.setup_terminal(); slate.build(self); self.update_status(); self.apply(); self.navigate(8); self.timer=QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(100); self.record('Aplicativo '+APP_TAG+' | '+platform.system()); self._zoom_wheel_remainder=0; QApplication.instance().installEventFilter(self)
        self.startup_update_timer=QTimer(self)
        self.startup_update_timer.setSingleShot(True)
        self.startup_update_timer.timeout.connect(lambda:self.check_updates(silent=True))
        self.startup_update_timer.start(4000)
        backup_ui.install(self)
    def build_pgdas(self):
        import bridge_job as jobs
        from pgdas_assisted import candidate
        page=QWidget()
        self.stack.addWidget(page)
        layout=QVBoxLayout(page)
        heading=QLabel('PGDAS-D | Declaração original ou retificadora')
        heading.setObjectName('heading')
        layout.addWidget(heading)
        from pgdas_timer import TransmissionSession
        clock_row=QHBoxLayout()
        clock_caption=QLabel('Tempo de transmissão')
        clock_caption.setObjectName('pgdasClockCaption')
        self.pgdas_clock_label=QLabel('00:00')
        self.pgdas_clock_label.setObjectName('pgdasClock')
        self.pgdas_clock_label.setAccessibleName('Cronômetro da transmissão PGDAS-D')
        clock_row.addWidget(clock_caption)
        clock_row.addWidget(self.pgdas_clock_label)
        clock_row.addStretch()
        layout.addLayout(clock_row)
        self.pgdas_clock=TransmissionSession()
        self.pgdas_clock_timer=QTimer(self)
        self.pgdas_clock_timer.setInterval(250)
        def refresh_pgdas_clock():
            text=self.pgdas_clock.timer.display()
            if self.pgdas_clock_label.text()!=text:
                self.pgdas_clock_label.setText(text)
        self.pgdas_clock_timer.timeout.connect(refresh_pgdas_clock)
        class ClockBus(QObject):
            start_requested=Signal()
            stop_requested=Signal()
        clock_bus=ClockBus(self)
        self._pgdas_clock_bus=clock_bus
        self.pgdas_clock_label.setText(self.pgdas_clock.timer.display())
        def start_pgdas_clock():
            if QThread.currentThread() is not self.thread():
                clock_bus.start_requested.emit()
                return
            if not self.pgdas_clock.started():
                return
            refresh_pgdas_clock()
            if not self.pgdas_clock_timer.isActive():
                self.pgdas_clock_timer.start()
        def stop_pgdas_clock():
            if QThread.currentThread() is not self.thread():
                clock_bus.stop_requested.emit()
                return
            self.pgdas_clock_timer.stop()
            text=self.pgdas_clock.terminated()
            if self.pgdas_clock_label.text()!=text:
                self.pgdas_clock_label.setText(text)
        clock_bus.start_requested.connect(start_pgdas_clock)
        clock_bus.stop_requested.connect(stop_pgdas_clock)
        self.start_pgdas_clock=start_pgdas_clock
        self.stop_pgdas_clock=stop_pgdas_clock
        self.refresh_pgdas_clock=refresh_pgdas_clock
        warning_text=QLabel('Se já houver declaração, a Bridge fará uma retificação. A Bridge compara o DAS proposto com o total do e-CAC antes da transmissão automática.'); warning_text.setWordWrap(True); layout.addWidget(warning_text)
        test_notice=QLabel('Atenção — reenvio real habilitado. Cada repetição exige confirmação.')
        test_notice.setStyleSheet('color:#d97706;font-weight:bold')
        test_notice.setVisible(self.das_test.isChecked())
        layout.addWidget(test_notice)
        self.das_test.toggled.connect(test_notice.setVisible)
        refresh=QPushButton('Importar empresas disponíveis')
        send=QPushButton('Transmitir no e-CAC')
        batch=QPushButton('Transmitir lote')
        send.setObjectName('primary')
        stop=QPushButton('Encerrar processo')
        recover=QPushButton('Recuperar documentos arquivados')
        labels_button=QPushButton('Etiquetas e situações')
        second=QHBoxLayout()
        layout.addLayout(second)
        xp_ui.page_header(layout,heading,refresh,send,batch,stop)
        simulate=QPushButton('Simular lote')
        def practice():
            if jobs.active() or self.lot_pending():
                QMessageBox.information(self,'Simular lote','Finalize o processo real antes de simular.')
                return
            from practice import Practice
            panel=Practice(self, [c['das'] for c in rows])
            panel.exec()
            panel.deleteLater()
        simulate.clicked.connect(practice)
        history=QPushButton('Histórico PGDAS-D')
        history.clicked.connect(lambda:pgdas_ui.history(self))
        custom = QPushButton('Transmitir selecionadas')
        custom.setToolTip('Use Ctrl ou Shift para selecionar empresas na tabela.')
        for button in (custom,history,recover,labels_button,simulate):second.addWidget(button)
        second.insertStretch(0)
        table=QTableWidget(0,6)
        table.setItemDelegate(slate.TintedRows(table))
        completed = {}
        self.pgdas_table = table
        table.setHorizontalHeaderLabels(['Empresa','CNPJ','Competência','Faturamento','DAS proposto','Situação'])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(table,1)
        summary=QLabel('Importe os resultados da Conferência de DAS.')
        summary.setWordWrap(True)
        layout.addWidget(summary)
        bridge_bar=QHBoxLayout()
        layout.addLayout(bridge_bar)
        bridge_root=QLineEdit()
        bridge_root.setReadOnly(True)
        bridge_root.setPlaceholderText('Superpasta usada na conferência')
        bridge_bar.addWidget(bridge_root,1)
        bridge_choose=QPushButton('Selecionar superpasta')
        bridge_bar.addWidget(bridge_choose)
        check_folder=QPushButton('Conferir PDFs na superpasta')
        bridge_bar.addWidget(check_folder)
        lot_scan=[None]
        def remember_lot(keys):
            if getattr(self,'pgdas_scan',None):self.pgdas_scan.close()
            selected_keys={key for key,_ in keys}
            lot_scan[0]=([c.copy() for c in rows if (c['cnpj'],c['period']) in selected_keys],
                         bridge_root.text(),dict(self.get_config()['folders']))
        def scan_after_lot():
            if lot_scan[0]:
                pgdas_ui.scan(self,*lot_scan[0])
                lot_scan[0]=None
        def scan_now():
            period=self.das_month.currentText()+'/'+str(self.das_year.value())
            companies=[c for report,_ in self.das_rows if (c:=candidate(report)) and c['period']==period]
            folder=bridge_root.text() or getattr(self,'audit_root','')
            if not companies or not folder:
                summary.setText('Carregue a conferência da competência e selecione a superpasta.')
                return
            pgdas_ui.scan(self,companies,folder,dict(self.get_config()['folders']))
        check_folder.clicked.connect(scan_now)
        bridge_status=QLabel('')
        bridge_status.setWordWrap(True)
        layout.addWidget(bridge_status)
        rows=[]
        queue_ids=[]
        import lot_store
        owned=set()
        batch_current=[None]
        self.lot_pending=lambda:bool(queue_ids or batch_current[0])
        lot_panel=QWidget()
        bar=QHBoxLayout(lot_panel)
        bar.setContentsMargins(0,0,0,0)
        lot_hint=QLabel()
        lot_hint.setWordWrap(True)
        resume=QPushButton('Retomar lote')
        discard=QPushButton('Descartar fila')
        bar.addWidget(lot_hint,1)
        inspect=QPushButton('Ver fila')
        def inspect_queue():
            dialog=QDialog(self)
            dialog.setWindowTitle('Situação do lote salvo')
            dialog.resize(650,390)
            box=QVBoxLayout(dialog)
            box.addWidget(QLabel('Somente empresas a iniciar podem ser retomadas. Confira as tentativas no e-CAC.'))
            grid=QTableWidget(len(saved[0]),3)
            grid.setHorizontalHeaderLabels(['CNPJ','Competência','Situação'])
            grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            xp_ui.company_rows(grid)
            for i,r in enumerate(saved[0]):
                stage={'done':'PDFs registrados','review':'Conferir no e-CAC','waiting':'A iniciar'}[r['phase']]
                for j,t in enumerate((r['cnpj'],r['period'],stage)):grid.setItem(i,j,QTableWidgetItem(t))
            box.addWidget(grid)
            box.addWidget(QLabel('Superpasta original'))
            box.addWidget(QLineEdit(saved[0][0]['folder'],readOnly=True))
            dialog.exec()
            dialog.deleteLater()
        inspect.clicked.connect(inspect_queue)
        bar.addWidget(inspect)
        bar.addWidget(resume)
        bar.addWidget(discard)
        layout.insertWidget(3,lot_panel)
        saved=[None]
        def load_checkpoint():
            try:
                records=lot_store.reconcile(max_wait=journal.UI_MAX_WAIT)
                saved[0]=records
                lot_panel.setVisible(bool(records))
                if not records:return
                review=[r['cnpj'] for r in records if r['phase']=='review']
                done=sum(r['phase']=='done' for r in records)
                pending=len(records)-len(review)-done
                message=f"Lote de {records[0]['period']} · {done} concluídas · {pending} a iniciar"
                if review:message+=' · Conferir no e-CAC — '+', '.join(review[:2])+('…' if len(review)>2 else '')
                if pending:message+='\nReimporte a conferência e selecione a mesma superpasta para retomar.'
                else:message+='\nApós conferir as tentativas, descarte a fila para liberar novos lotes.'
                lot_hint.setText(message)
            except Exception as exc:
                saved[0]=None
                lot_panel.show()
                lot_hint.setText('Não foi possível verificar a fila salva. Reinicie o Desktop. '+type(exc).__name__)
        load_checkpoint()
        def selected():
            i=table.currentRow()
            return rows[i] if 0<=i<len(rows) else None
        def update(*_):
            job=jobs.active()
            if job and job.get('desktopRequired') and job['id'] in owned:
                try:jobs.heartbeat(job)
                except OSError:
                    summary.setText('Falha na comunicação local. Confira o pacote antes de continuar.')
                    return
            ready=self.das_button.isEnabled() and not job and not getattr(self,'update_busy',False)
            check_folder.setEnabled(not job and not self.lot_pending())
            send.setEnabled(bool(len(table.selectionModel().selectedRows())==1 and selected() and ready and not queue_ids and batch_current[0] is None))
            idle=ready and not self.lot_pending()
            batch.setEnabled(bool(rows and idle and saved[0]==[]))
            custom.setEnabled(batch.isEnabled() and bool(table.selectionModel().selectedRows()))
            lot_panel.setVisible(saved[0]!=[] and not self.lot_pending())
            resume.setEnabled(bool(idle and saved[0] and any(r['phase']=='waiting' for r in saved[0])))
            inspect.setEnabled(bool(saved[0]))
            discard.setEnabled(bool(idle and saved[0]))
            refresh.setEnabled(idle)
            bridge_choose.setEnabled(idle)
            stop.setEnabled(bool(job or self.lot_pending()))
            if job:
                stage=(jobs.status(job['id']) or {}).get('stage')
                if stage=='cancelled':
                    stop_job()
                    return
                if job.get('desktopRequired') and job['id'] not in owned and stage!='complete':
                    summary.setText('Pacote interrompido. Encerre e confira a situação no e-CAC antes de prosseguir.')
                    return
                if not stage:summary.setText('Aguardando o Bridge no Chrome. Mantenha a extensão ativada e o e-CAC aberto.')
                elif stage=='captcha':summary.setText('Verificação no e-CAC. Marque “Sou humano” no Chrome. Se necessário, clique em Prosseguir.')
                elif stage=='skipped':
                    advance=batch_current[0]==job['id']
                    if advance:
                        try:lot_store.skip(job,max_wait=journal.UI_MAX_WAIT)
                        except Exception as exc:
                            summary.setText('Fila pausada. '+str(exc))
                            return
                        batch_current[0]=None
                    jobs.cancel()
                    summary.setText(job['cnpj']+' — Pulado')
                    if advance and queue_ids:
                        self.next_company_timer.start(500)
                    else:
                        self.stop_pgdas_clock()
                        load_checkpoint()
                        if advance:scan_after_lot()
                    refresh_rows()
                elif stage=='complete':
                    try:
                        archived=journal.archived_kinds(job, max_wait=journal.UI_MAX_WAIT)
                    except sqlite3.OperationalError as exc:
                        if journal.is_busy(exc):
                            self.record('Monitor ocupado')
                            return
                        raise
                    if archived != journal.required_documents(job):
                        summary.setText('Confira os documentos obrigatórios antes de continuar.')
                        return
                    advance=batch_current[0]==job['id']
                    if advance:
                        try:lot_store.finish(job, max_wait=journal.UI_MAX_WAIT)
                        except Exception as exc:
                            summary.setText('Lote pausado. Falha ao confirmar o arquivamento. '+str(exc))
                            return
                        batch_current[0]=None
                    if job['mode']=='pgdas-v2':
                        completed[(job['cnpj'], job['period'])] = job['fingerprint']
                    if self.shared_path and job['cnpj'] in self.profiles_ccp:
                        profile = self.profiles_ccp[job['cnpj']]
                        requires = any(d['nome'].upper()=='SINTEGRA' for d in profile['documentos'])
                        key = (job['cnpj'],job['period'])
                        prior = self.archive_checks.get(key,{})
                        pending = requires and not prior.get('sintegra')
                        self.archive_checks[key] = dict(receipt=True,star=False,
                            status='Pendente' if pending else 'Concluída',
                            detail='Recibo e documentos obrigatórios arquivados.' +
                                (' Confira o SINTEGRA na superpasta.' if pending else ''))
                    jobs.cancel()
                    if job['mode']=='pgdas-v2' and self.pgdas_bell.isChecked():
                        try:pgdas_ui.ring()
                        except Exception:self.record('Áudio indisponível')
                    if not self.lot_pending():load_checkpoint()
                    self.reclassify_das_tests(False)
                    refresh_rows()
                    summary.setText(job['cnpj']+' | '+job['period']+(' — Sem movimento. Recibo arquivado.' if job.get('noMovement') else ' — Guia e recibo arquivados.'))
                    remaining=len(queue_ids) if advance else 0
                    if self.pgdas_clock.company_archived(archived, remaining, required=journal.required_documents(job)):
                        self.stop_pgdas_clock()
                    if advance:
                        if queue_ids:
                            self.next_company_timer.start(500)
                        else:
                            scan_after_lot()
                            summary.setText('Há tentativas para conferir no e-CAC.' if saved[0] else 'Lote concluído. Documentos arquivados.')
                elif batch_current[0]==job['id'] and stage in ('blocked','existing','identity','payroll','divergent','unknown','cancelled'):
                    queue_ids.clear();batch_current[0]=None
                    load_checkpoint()
                    summary.setText('Lote interrompido. Revise a empresa atual no Bridge.')
                    self.stop_pgdas_clock()
                else:summary.setText('Acompanhe o processo no Monitor Bridge do Chrome.')
            elif batch_current[0] is not None:
                queue_ids.clear();batch_current[0]=None
                load_checkpoint()
                summary.setText('Lote interrompido. Confira o resultado no e-CAC.')
                self.stop_pgdas_clock()
            elif self.pgdas_clock.active and not self.lot_pending() and not self.next_company_timer.isActive():
                self.stop_pgdas_clock()
        def refresh_rows():
            if jobs.active():return
            rows.clear()
            table.setRowCount(0)
            folders=self.get_config()['folders']
            if getattr(self,'audit_root',None) and not self.lot_pending():bridge_root.setText(self.audit_root)
            if not bridge_root.text():bridge_root.setText(self.fields['out'].text())
            bridge_seen.clear()
            for report,status in self.das_rows:
                c=candidate(report.split('\nPendência: ',1)[0])
                if not c:continue
                done = completed.get((c['cnpj'], c['period'])) == c['fingerprint']
                if not done and status!=jobs.AVAILABLE:continue
                if not done and not self.das_test.isChecked() and self.das_override.get(report)!=jobs.AVAILABLE and jobs.lock_path(c).exists():continue
                if c['period']!=self.das_month.currentText()+'/'+str(self.das_year.value()):continue
                i=len(rows)
                rows.append(c)
                table.insertRow(i)
                for col,value in enumerate([folders.get(c['cnpj'],'—'),c['cnpj'],c['period'],money(c['revenue']),money(c['das']),'Receita editada' if c.get('adjustedRevenue') else 'SN manual aprovado' if c.get('manualSN') else status]):
                    item = QTableWidgetItem('OK · Concluído' if done and col == 5 else value)
                    if done:
                        item.setData(Qt.ItemDataRole.UserRole, 'completed')
                        slate.tint(item, xp_style.is_dark(self.theme.currentText()))
                    table.setItem(i,col,item)
            table.resizeColumnsToContents()
            count = sum(completed.get((c['cnpj'], c['period'])) == c['fingerprint'] for c in rows)
            summary.setText(f'{len(rows)} empresa(s) · {count} concluída(s).')
            update()
        def resume_documents():
            indices={i.row() for i in self.das_table.selectedIndexes() if not self.das_table.isRowHidden(i.row())}
            if len(indices)!=1 or jobs.active() or not self.das_button.isEnabled():
                QMessageBox.warning(self,'Documentos','Selecione uma empresa e encerre o pacote anterior.');return
            try:
                from bridge_archive import destination
                report=self.das_rows[indices.pop()][0].split('\nPendência: ',1)[0]
                c=jobs.eligible(report,test_mode=True)
                if c['period']!=self.das_month.currentText()+'/'+str(self.das_year.value()):raise ValueError('Confira a competência selecionada.')
                if not bridge_root.text():bridge_root.setText(getattr(self,'audit_root',None) or self.fields['out'].text())
                folders=self.get_config()['folders']
                folder,_=destination(c,bridge_root.text(),folders)
                recovery=jobs.documents_only(c,folders.get(c['cnpj'],''),desktop_required=True,receipt_folder=folder)
                owned.add(recovery['id'])
                rows[:]=[c];table.setRowCount(1)
                for col,value in enumerate([folders.get(c['cnpj'],'—'),c['cnpj'],c['period'],money(c['revenue']),money(c['das']),'Somente PDFs']):
                    table.setItem(0,col,QTableWidgetItem(value))
                update()
                message=('Recibo já conferido. Deixe a tela de Geração de DAS ou a de transmissão concluída aberta no e-CAC.'
                         if recovery.get('reuseReceipt') else 'Deixe a tela de transmissão concluída aberta no e-CAC para recuperar o recibo.')
                QMessageBox.information(self,'Documentos',message+' Somente PDFs não retransmite a declaração.')
            except Exception as exc:QMessageBox.warning(self,'Documentos',str(exc))
        self.resume_documents=resume_documents
        def verify_manual_notes(c):
            if c.get('manualSN'):
                from pgdas_manual import service_conflict
                if service_conflict([self.result,*self.batch_results.values()],c['cnpj'],c['period']):
                    raise ValueError('Há movimento ou pendência em NFS-e. Refaça a conferência.')
        def confirm_history(keys):
            from rba_audit import warnings
            try:
                alerts = warnings(keys)
            except Exception as exc:
                alerts = ['Histórico indisponível · ' + str(exc)]
            if not alerts:
                return True
            dialog = QMessageBox(self)
            dialog.setWindowTitle('PGDAS-D · Conferência pré-transmissão')
            dialog.setIcon(QMessageBox.Icon.Warning)
            dialog.setText(f'{len(alerts)} competência(s) com alerta. Confira o histórico antes de transmitir.')
            dialog.setInformativeText(alerts[0][:240] + '\n\nConsulte os detalhes. Deseja continuar mesmo assim?')
            dialog.setDetailedText('\n'.join(alerts))
            dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            dialog.setDefaultButton(QMessageBox.StandardButton.No)
            return dialog.exec() == QMessageBox.StandardButton.Yes

        def send_job():
            c=selected()
            if not c:return
            if saved[0] is None or any((r['cnpj'],r['period'])==(c['cnpj'],c['period']) for r in saved[0]):
                summary.setText('Esta empresa pode pertencer ao lote salvo. Confira o e-CAC e retome ou descarte a fila antes de um novo envio.')
                return
            try:
                self.sync_states(False)
                if (c['report'],jobs.AVAILABLE) not in self.das_rows or c['period']!=self.das_month.currentText()+'/'+str(self.das_year.value()):
                    raise ValueError('Conferência alterada. Importe novamente.')
                from bridge_archive import destination
                if not bridge_root.text():raise ValueError('Superpasta não localizada')
                destination(c,bridge_root.text(),self.get_config()['folders'])
                testing=self.das_test.isChecked() or self.das_override.get(c['report'])==jobs.AVAILABLE
                repeat=False
                if testing:
                    try:jobs.eligible(c['report'])
                    except ValueError as exc:
                        if str(exc)!='Envio já registrado ou aguardando confirmação':raise
                        repeat=QMessageBox.question(self,'Confirmar reenvio',
                            'Esta empresa já tem uma tentativa registrada. Confira o e-CAC. O novo envio pode transmitir uma retificadora real. Deseja liberar esta tentativa?',
                            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes
                        if not repeat:return
                verify_manual_notes(c)
                if not confirm_history([(c['cnpj'], c['period'])]):return
                sent=jobs.dispatch(c['report'],desktop_required=True,test_mode=testing,confirm_repeat=repeat,company_name=self.get_config()['folders'].get(c['cnpj'],''))
                if completed.pop((c['cnpj'], c['period']), None):
                    for column in range(table.columnCount()):
                        cell = table.item(table.currentRow(), column)
                        cell.setData(Qt.ItemDataRole.UserRole, None)
                        cell.setData(Qt.ItemDataRole.BackgroundRole, None)
                        cell.setData(Qt.ItemDataRole.ForegroundRole, None)
                owned.add(sent['id'])
                journal.set_state(c['report'],'Automática', max_wait=journal.UI_MAX_WAIT)
                self.das_override.pop(c['report'],None)
                self.reclassify_das_tests(False)
                table.item(table.currentRow(),5).setText('Em processamento no Bridge')
                self.start_pgdas_clock()
                update()
            except Exception as exc:summary.setText('Envio bloqueado — '+str(exc))
        def run_next():
            if jobs.active():return
            if queue_ids:
                key,approved=queue_ids[0]
                index=next((i for i,c in enumerate(rows) if (c['cnpj'],c['period'])==key),None)
                if index is None:
                    queue_ids.clear();load_checkpoint();summary.setText('Lote interrompido. Empresa removida da conferência.');self.stop_pgdas_clock();return
                try:
                    self.sync_states(False)
                    if (rows[index]['report'],jobs.AVAILABLE) not in self.das_rows or key[1]!=self.das_month.currentText()+'/'+str(self.das_year.value()):raise ValueError('Conferência alterada')
                    c=jobs.eligible(rows[index]['report'])
                    if c['fingerprint']!=approved:raise ValueError('Relatório alterado após aprovação do lote')
                    from bridge_archive import destination
                    destination(c,bridge_root.text(),self.get_config()['folders'])
                    table.selectRow(index)
                    verify_manual_notes(c)
                    job=jobs.dispatch(c['report'],company_name=self.get_config()['folders'].get(c['cnpj'],''),before_publish=lot_store.claim,desktop_required=True)
                    owned.add(job["id"])
                    queue_ids.pop(0)
                    batch_current[0]=job['id']
                    journal.set_state(c['report'],'Automática', max_wait=journal.UI_MAX_WAIT)
                    self.das_override.pop(c['report'],None)
                    table.item(index,5).setText('Em processamento no Bridge')
                    summary.setText(f'Lote em andamento · {len(queue_ids)} restante(s).')
                    self.start_pgdas_clock()
                    update();return
                except Exception as exc:
                    queue_ids.clear();batch_current[0]=None
                    load_checkpoint()
                    summary.setText('Lote interrompido — '+str(exc));self.stop_pgdas_clock();return
        self.next_company_timer=QTimer(self)
        self.next_company_timer.setSingleShot(True)
        self.next_company_timer.timeout.connect(run_next)
        def start_batch(selected_only=False):
            if jobs.active() or queue_ids or batch_current[0]:return
            # Production eligibility is enforced for every item, including in test mode.
            keys=[]
            indices = sorted(index.row() for index in table.selectionModel().selectedRows()) if selected_only else range(len(rows))
            for index in indices:
                c = rows[index]
                try:jobs.eligible(c['report'])
                except ValueError as exc:
                    if selected_only:
                        summary.setText(f"Lote não iniciado. {c['cnpj']} · {exc}")
                        return
                    continue
                keys.append(((c['cnpj'],c['period']),c['fingerprint']))
            if not keys:
                summary.setText('Nenhuma empresa liberada para um novo envio.');return
            if not bridge_root.text():
                summary.setText('Selecione a superpasta antes de iniciar o lote.');return
            if not confirm_history([key for key,_ in keys]):return
            if QMessageBox.question(self,'Transmitir lote',f'Transmitir {len(keys)} empresa(s) em sequência no e-CAC? As transmissões são reais.',
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
            try:lot_store.create(keys,bridge_root.text())
            except Exception as exc:
                load_checkpoint()
                summary.setText('Fila não iniciada — '+str(exc));return
            remember_lot(keys);queue_ids.extend(keys);run_next()

        def resume_lot():
            if jobs.active() or self.lot_pending() or not self.das_button.isEnabled():return
            try:
                load_checkpoint()
                self.sync_states(False)
                chosen_folder=bridge_root.text()
                refresh_rows()
                if chosen_folder:bridge_root.setText(chosen_folder)
                keys=lot_store.remaining(saved[0],rows,bridge_root.text())
                selected_keys={key for key,_ in keys}
                for c in rows:
                    if (c['cnpj'],c['period']) in selected_keys:jobs.eligible(c['report'])
                if not confirm_history([key for key,_ in keys]):return
                if QMessageBox.question(self,'Retomar lote',
                    f'Transmitir {len(keys)} empresa(s) ainda não iniciadas em {keys[0][0][1]}? É um envio real. Tentativas anteriores ficam fora da fila.',
                    QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
                remember_lot(keys);queue_ids.extend(keys);run_next()
            except Exception as exc:summary.setText('Retomada bloqueada — '+str(exc))

        def drop_lot():
            if jobs.active() or self.lot_pending():return
            if QMessageBox.question(self,'Descartar fila','Remover a lista de retomada? Os documentos, registros de envio e bloqueios serão preservados.',
                    QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
            try:lot_store.discard()
            except Exception as exc:summary.setText('Falha ao descartar fila — '+str(exc));return
            load_checkpoint()
            update()

        resume.clicked.connect(resume_lot)
        discard.clicked.connect(drop_lot)
        def stop_job():
            self.next_company_timer.stop()
            queue_ids.clear();batch_current[0]=None
            jobs.cancel()
            load_checkpoint()
            summary.setText('Processo encerrado. Uma transmissão já iniciada não pode ser desfeita.')
            self.stop_pgdas_clock()
            update()
        def recover_archives():
            if jobs.active():
                summary.setText('Encerre o processo ativo antes de recuperar documentos.');return
            if not bridge_root.text():
                summary.setText('Selecione a superpasta.');return
            from bridge_archive import recover_documents
            count=0;errors=0
            for report,_ in self.das_rows:
                c=candidate(report)
                if not c or c['period']!=self.das_month.currentText()+'/'+str(self.das_year.value()):continue
                try:
                    if recover_documents(c,bridge_root.text(),self.get_config()['folders']):count+=1
                except (ValueError,OSError):errors+=1
            summary.setText(f'{count} pacote(s) recuperado(s); {errors} divergência(s). Nenhum envio realizado.')
        def edit_labels():
            from annotations_ui import edit_annotations
            edit_annotations(self,self.das_rows)
        labels_button.clicked.connect(edit_labels)
        recover.clicked.connect(recover_archives)
        send.clicked.connect(send_job)
        batch.clicked.connect(lambda: start_batch())
        custom.clicked.connect(lambda: start_batch(True))
        table.itemSelectionChanged.connect(update)
        stop.clicked.connect(stop_job)
        self.refresh_loaded=lambda:refresh_rows() if rows and not queue_ids else None
        refresh.clicked.connect(refresh_rows)
        table.currentCellChanged.connect(update)
        self.pilot_timer=QTimer(self)
        self.pilot_timer.timeout.connect(update)
        self.pilot_timer.start(1000)
        bridge_results=queue.Queue()
        bridge_active=[False]
        self.archiving=lambda:bridge_active[0] or not bridge_results.empty() or self.documents.task in ('csv','pdf','zip')
        bridge_seen=set()
        def choose_bridge():
            folder=QFileDialog.getExistingDirectory(self,'Superpasta das empresas',bridge_root.text())
            if folder:
                bridge_root.setText(folder); bridge_seen.clear()
        bridge_choose.clicked.connect(choose_bridge)
        def poll_bridge():
            if isinstance(QApplication.activeModalWidget(),backup_ui.Backups):return
            while not bridge_results.empty():
                message, evidence=bridge_results.get_nowait()
                bridge_status.setText(message); self.record(message)
                from bridge_monitor import safe_event
                safe_event('PDF arquivado' if evidence else 'PDF pendente',message)
            if not bridge_root.text() or bridge_active[0]:return
            from bridge_archive import archive
            inbox=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'/'bridge-inbox'
            if not inbox.is_dir():return
            candidates=[dict(c) for c in rows if (c['annex']=='III' or c.get('noMovement') or c.get('manualSN') or c.get('adjustedRevenue')) and c['retained']==0]
            if not candidates:return
            root=bridge_root.text(); folders=dict(self.get_config()['folders'])
            pending=[p for p in sorted(inbox.glob('*.json')) if p not in bridge_seen][:10]
            if not pending:return
            bridge_active[0]=True
            def worker():
                try:
                    for p in pending:
                        try:
                            record=json.loads(p.read_text(encoding='utf-8'))
                            source=record['path']
                            successes=[]; errors=[]
                            job=jobs.active() if record.get('job') else None
                            if record.get('job') and (not job or job['id']!=record['job'] or not jobs.lock_path(job).exists()):
                                raise ValueError('Pacote inativo. Confira os documentos arquivados.')
                            from bridge_archive import parse_snapshot
                            parsed=parse_snapshot(source)
                            if not job:
                                identifiers={re.sub(r'\D','',x) for x in re.findall(r'\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}',parsed[1])}
                                if len(identifiers)!=1:raise ValueError('CNPJ do documento ausente ou ambíguo')
                            for c in candidates:
                                if not job and c['cnpj'] not in identifiers:continue
                                if job and c['fingerprint']!=job.get('fingerprint'):continue
                                try:
                                    kind,data,target=archive(source,c,root,folders,parsed=parsed)
                                    successes.append((target,c['fingerprint'],kind,data))
                                    break
                                except ValueError as exc:errors.append(str(exc)); continue
                            if successes:
                                target,fingerprint,kind,data=successes[0]
                                if job:
                                    journal.record_document(job,kind,target,expected=data['digest'])
                                if data.get('review_shares'):
                                    bridge_results.put(('Bridge: confira a partilha da guia. Total confere, composição diferente.',None))
                                p.unlink()
                                bridge_results.put(('Bridge: arquivado '+str(target),True))
                                if job:
                                    from bridge_archive import cleanup_snapshot
                                    cleanup_snapshot(source,target,job['id'],kind,p.stem)
                            else:
                                if not errors:errors.append('Empresa ou relatório indisponível para esta captura')
                                bridge_seen.add(p); bridge_results.put(('Bridge: pendente — '+' | '.join(dict.fromkeys(errors)),None))
                        except Exception as exc:
                            bridge_seen.add(p); bridge_results.put(('Bridge: falha local '+type(exc).__name__+': '+str(exc),None))
                finally:bridge_active[0]=False
            threading.Thread(target=worker,daemon=True).start()

        self.bridge_timer=QTimer(self); self.bridge_timer.timeout.connect(poll_bridge); self.bridge_timer.start(2000)
        update()
    def build_das(self):
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(24,20,24,16); layout.setSpacing(10); self.stack.addWidget(page)
        top=QHBoxLayout(); layout.addLayout(top)
        heading=QLabel('Conferência de DAS'); heading.setObjectName('heading'); top.addWidget(heading,1)
        top.addStretch()
        top.addWidget(QLabel('Competência'))
        self.das_month=QComboBox(); self.das_month.addItems([f'{i:02d}' for i in range(1,13)]); self.das_month.setCurrentIndex(self.fields['month'].currentIndex()); top.addWidget(self.das_month)
        self.das_year=QSpinBox(); self.das_year.setRange(min(EXERCISES),max(EXERCISES)); self.das_year.setValue(self.fields['year'].value()); top.addWidget(self.das_year)
        self.year_hint=QLabel()
        self.year_hint.setWordWrap(True)
        layout.addWidget(self.year_hint)
        metrics=QHBoxLayout(); layout.addLayout(metrics); self.das_metrics={}
        for label in ['Total','Disponível para envio de DAS','Divergência','Pendente','Bloqueado','Concluída']:
            tile=slate.Metric(label+'\n0'); tile.setObjectName('dasMetric'); tile.setMinimumHeight(58); metrics.addWidget(tile,1); self.das_metrics[label]=tile
            tile.clicked.connect(lambda _,key=label:self.das_filter.setCurrentText('Todos' if key=='Total' else key))
        button=QPushButton('Importar SN (PDF)')
        folder=QPushButton('Importação em lote na superpasta'); folder.setObjectName('primary'); folder.clicked.connect(self.audit_das_folder)
        export=QPushButton('Exportar TXT'); export.clicked.connect(self.export_das)
        self.das_override={}
        self.last_notes={}
        self.sync_timer=QTimer(self)
        self.sync_timer.timeout.connect(self.sync_states)
        self.sync_timer.start(2000)
        tools=QHBoxLayout();layout.addLayout(tools)
        edit_revenue=QPushButton('Editar receita')
        tools.addWidget(edit_revenue)
        edit_revenue.clicked.connect(self.edit_das_revenue)
        manual=QPushButton('Revisar faturamento manual')
        tools.addWidget(manual)
        manual.clicked.connect(self.review_manual_sn)
        change=QPushButton('Alterar situação'); tools.addWidget(change); change.clicked.connect(self.change_das)
        pdf=QPushButton('Somente baixar PDFs'); tools.addWidget(pdf); pdf.clicked.connect(lambda:self.resume_documents())
        remove=QPushButton('Excluir selecionadas'); tools.addWidget(remove); remove.clicked.connect(self.remove_das_rows)
        check = QPushButton('Conferir documentos na superpasta')
        check.clicked.connect(self.check_archive)
        tools.insertStretch(0)
        self.das_output=QPlainTextEdit(); self.das_output.setReadOnly(True); self.das_output.hide()
        self.das_rows=[]; self.das_summary=QLabel('Nenhuma conferência realizada'); self.das_summary.setWordWrap(True)
        filters=QHBoxLayout(); layout.addLayout(filters)
        self.das_search=QLineEdit(); self.das_search.setPlaceholderText('Buscar empresa ou CNPJ'); filters.addWidget(self.das_search,1)
        self.das_filter=QComboBox(); self.das_filter.addItems(['Todos','Disponível para envio de DAS','Divergência','Pendente','Bloqueado','Concluída']); filters.addWidget(self.das_filter)
        self.das_table=DasTable()
        self.das_sort=None
        for header in (self.das_table.horizontalHeader(),self.das_table.frozen.horizontalHeader()):
            header.setSectionsClickable(True)
            header.sectionClicked.connect(self.sort_das)
        self.das_reason = QLabel()
        self.das_reason.setTextFormat(Qt.TextFormat.PlainText)
        self.das_reason.setWordWrap(True)
        self.das_reason.hide()
        layout.addWidget(self.das_reason)
        split=QSplitter(Qt.Orientation.Horizontal); layout.addWidget(split,1); split.addWidget(self.das_table)
        detail=QWidget(); dv=QVBoxLayout(detail); dv.setContentsMargins(8,0,0,0); dv.addWidget(QLabel('Detalhes da empresa'))
        highlights=QHBoxLayout(); dv.addLayout(highlights)
        self.das_band=DasNumberLabel('Faixa: —'); self.das_rate=DasNumberLabel('Alíquota efetiva: —')
        for label in (self.das_band,self.das_rate):
            label.setObjectName('highlight'); label.setToolTip('Clique para copiar o número'); label.setCursor(Qt.CursorShape.PointingHandCursor); highlights.addWidget(label,1)
        self.das_detail=DasNumberDetails(); self.das_detail.setReadOnly(True); self.das_detail.setPlaceholderText('Selecione uma empresa.'); dv.addWidget(self.das_detail,1)
        dv.addWidget(QLabel('Partilha tributária'))
        self.das_shares=QTableWidget(0,4); self.das_shares.setHorizontalHeaderLabels(['Tributo','Domínio','Proposto','Diferença']); self.das_shares.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch); self.das_shares.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); dv.addWidget(self.das_shares,1)
        split.addWidget(detail); split.setStretchFactor(0,3); split.setStretchFactor(1,2); split.setSizes([750,350])
        toggle=QPushButton('Detalhes')
        toggle.setCheckable(True); toggle.setChecked(True)
        toggle.toggled.connect(detail.setVisible); filters.addWidget(toggle)
        if self.width()<1400:toggle.setChecked(False)
        self.das_table.currentCellChanged.connect(self.show_das_detail)
        from rba_ui import company_menu
        for context_grid in (self.das_table, self.das_table.frozen):
            context_grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            context_grid.customContextMenuRequested.connect(
                lambda pos, grid=context_grid: company_menu(self, grid, pos, toggle))
        for grid,columns in ((self.das_table,range(1,7)),(self.das_shares,range(1,4))):
            grid.setMouseTracking(True)
            grid.cellClicked.connect(lambda row,col,t=grid,c=columns:self.copy_das_cell(t,row,col,c))
            grid.cellEntered.connect(lambda row,col,t=grid,c=columns:t.viewport().setCursor(Qt.CursorShape.PointingHandCursor if col in c else Qt.CursorShape.ArrowCursor))
        self.das_search.textChanged.connect(self.filter_das); self.das_filter.currentTextChanged.connect(self.filter_das)
        for key,tile in self.das_metrics.items():
            tile.setCheckable(True)
            tile.setChecked(key=='Total')
            tile.clicked.connect(lambda _,b=tile:b.setChecked(True))
            self.das_filter.currentTextChanged.connect(lambda text,k=key,b=tile:b.setChecked(text==('Todos' if k=='Total' else k)))
        button.clicked.connect(self.audit_das)
        self.das_totals=QLabel('Selecionadas: 0');self.das_totals.setObjectName('highlight')
        self.das_totals.setWordWrap(True);self.das_totals.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        xp_ui.selection_bar(self.das_table,layout,self.das_totals)
        self.das_table.itemSelectionChanged.connect(self.update_das_totals)
        bottom=QHBoxLayout(); layout.addLayout(bottom)
        self.das_online=QCheckBox('Consultar NFS-e automaticamente (produção)'); self.das_online.setChecked(True); bottom.addWidget(self.das_online); bottom.addStretch()
        self.das_test=QCheckBox('Permitir reenvio real com confirmação')
        self.das_test.setToolTip('Somente nesta sessão. Reenvios reais exigem confirmação individual.')
        bottom.insertWidget(1,self.das_test)
        bottom.addWidget(check)
        self.das_test.toggled.connect(self.reclassify_das_tests)
        self.das_cancel=QPushButton('Cancelar'); self.das_cancel.setEnabled(False); self.das_cancel.clicked.connect(lambda:self.das_control.cancel())
        xp_ui.page_header(layout,heading,folder,button,export,self.das_cancel)
        layout.addWidget(self.das_summary)
        self.das_progress=xp_ui.Progress(); layout.addWidget(self.das_progress)
        self.das_button=button; self.das_queue=queue.Queue(); self.das_timer=QTimer(self); self.das_timer.timeout.connect(self.poll_das); self.das_timer.start(150)
        self.period_cache={}
        self.current_period=None
        self.das_year.valueChanged.connect(self.switch_period)
        self.das_month.currentIndexChanged.connect(self.switch_period)
        self.switch_period()

    def switch_period(self):
        period=(self.das_year.value(),self.das_month.currentText())
        if period==self.current_period:return
        import bridge_job
        if self.current_period and (not self.das_button.isEnabled() or bridge_job.active() or getattr(self,'lot_pending',lambda:False)()):
            year,month=self.current_period
            for field,value in ((self.das_year,year),(self.das_month,month)):
                field.blockSignals(True)
                if field is self.das_year:field.setValue(value)
                else:field.setCurrentText(value)
                field.blockSignals(False)
            self.das_summary.setText('Finalize a operação em andamento antes de trocar de competência.')
            return
        if self.current_period:
            entries=[(r.split('\nPendência: ',1)[0],self.das_table.item(i,0).text())
                     for i,(r,_) in enumerate(self.das_rows)]
            self.period_cache[self.current_period]=(entries,getattr(self,'audit_root',None))
        self.current_period=period
        rule=EXERCISES[period[0]]
        self.year_hint.setText('Simples Nacional / Anexos I e III — Comércio e Serviços · Valores em reais · Tabela '+rule.rules
                               if rule.rules else 'Prévia de receita · '+str(period[0])+' sem tabela homologada. Cálculo do DAS e envio bloqueados.')
        self.das_test.setChecked(False)
        self.das_test.setEnabled(rule.dispatch)
        entries,self.audit_root=self.period_cache.pop(period,([],None))
        self.das_table.clearSelection()
        self.das_table.setRowCount(0)
        self.das_rows.clear()
        self.das_output.clear()
        self.das_search.clear()
        self.das_filter.setCurrentIndex(0)
        self.das_progress.setValue(0)
        self.das_detail.clear()
        self.das_reason.hide()
        self.das_shares.setRowCount(0)
        self.das_band.setText('Faixa: —')
        self.das_rate.setText('Alíquota efetiva: —')
        notes=journal.annotations(max_wait=journal.UI_MAX_WAIT) if entries else {}
        for report,name in entries:
            self.add_das_row(report,name,rebuilding=True,notes=notes)
            self.das_output.appendPlainText(report)
        self.add_manual_companies()
        self.refresh_das_table()
        self.update_das_totals()
        if getattr(self,'refresh_loaded',None):self.refresh_loaded()

    def sync_states(self,refresh=True):
        if not self.das_button.isEnabled():return
        try:
            notes=journal.annotations(max_wait=journal.UI_MAX_WAIT)
        except sqlite3.OperationalError as exc:
            if journal.is_busy(exc):
                self.record('Monitor ocupado')
                return
            raise
        if self.last_notes!=notes:
            if not self.reclassify_das_tests(False):
                return
            self.last_notes=notes
            if refresh and getattr(self,'refresh_loaded',None):self.refresh_loaded()

    def reclassify_das_tests(self,enabled):
        if not hasattr(self,'das_rows'):return True
        selected={journal.key_for(self.das_rows[i.row()][0]) for i in self.das_table.selectionModel().selectedRows()}
        selected.discard(None)
        entries=[(report.split('\nPendência: ',1)[0],self.das_table.item(i,0).text())
                 for i,(report,_) in enumerate(self.das_rows)]
        try:
            notes=journal.annotations(max_wait=journal.UI_MAX_WAIT)
        except sqlite3.OperationalError as exc:
            if journal.is_busy(exc):
                self.record('Monitor ocupado')
                return False
            raise
        self.das_rows.clear()
        self.das_table.setRowCount(0)
        for report,name in entries:self.add_das_row(report,name,rebuilding=True,notes=notes)
        self.refresh_das_table()
        for row,(report,_) in enumerate(self.das_rows):
            if journal.key_for(report) in selected and not self.das_table.isRowHidden(row):
                model=self.das_table.selectionModel()
                model.select(self.das_table.model().index(row,0),QItemSelectionModel.SelectionFlag.Select|QItemSelectionModel.SelectionFlag.Rows)
        self.update_das_totals()
        return True

    def edit_das_revenue(self):
        import bridge_job as jobs, pgdas_adjustment as adjust
        from pgdas_assisted import parse_money
        from decimal import Decimal
        if jobs.active() or self.lot_pending() or not self.das_button.isEnabled():
            QMessageBox.warning(self,'Editar receita','Finalize a operação atual primeiro.')
            return
        indices={i.row() for i in self.das_table.selectedIndexes() if not self.das_table.isRowHidden(i.row())}
        if len(indices)!=1:
            QMessageBox.information(self,'Editar receita','Selecione uma empresa.')
            return
        index=indices.pop()
        report=self.das_rows[index][0].split('\nPendência: ',1)[0]
        base=adjust.original(report)
        data=adjust.fields(base)
        name=self.das_table.item(index,0).text().removesuffix(' · Receita editada').removesuffix(' · SN manual')
        try:
            if data.get('Competência')!=self.das_month.currentText()+'/'+str(self.das_year.value()):
                raise ValueError('Competência diferente da selecionada.')
            profile = self.profiles_ccp.get(data['CNPJ'])
            if profile and profile['manual']:
                amounts = commerce_ui.input_revenue(self,profile,data)
                if amounts is None:
                    return
                if jobs.active() or self.lot_pending() or not self.das_button.isEnabled():
                    raise ValueError('Finalize a operação atual primeiro.')
                final = commerce.save_revenue(self.base,report,profile,amounts)
                journal.set_state(final,'Automática',max_wait=journal.UI_MAX_WAIT)
                self.add_das_row(final,name)
                self.refresh_loaded()
                return
            previous=adjust.read(report)
            annex=data.get('Anexo','Não aplicável')
            value=previous[0] if previous else Decimal(data['Receita Domínio'])
            dialog=QDialog(self)
            dialog.setWindowTitle('Editar receita · '+data['Competência'])
            form=QFormLayout(dialog)
            form.addRow('Empresa',QLabel(name+' · '+data['CNPJ']))
            form.addRow('Receita original do SN',QLabel(money(Decimal(data['Receita Domínio']))))
            evidence=data.get('Receita NFS-e',data.get('Receita SAT-SC'))
            form.addRow('Receita das notas',QLabel(money(Decimal(evidence)) if evidence is not None else 'Não disponível'))
            entry=QLineEdit(format(value,'.2f').replace('.',','))
            form.addRow('Receita a declarar (R$)',entry)
            activity=QComboBox()
            activity.addItems([annex] if annex not in ('Não aplicável','') else ['Não aplicável','I','III'])
            if previous:activity.setCurrentText(previous[1])
            form.addRow('Anexo',activity)
            preview=QLabel()
            preview.setWordWrap(True)
            form.addRow('DAS proposto',preview)
            confirm=QCheckBox('Confirmo que o valor digitado corresponde à receita a declarar nesta competência.')
            form.addRow(confirm)
            buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
            ok=buttons.addButton('Salvar e aprovar receita',QDialogButtonBox.ButtonRole.AcceptRole)
            reset=buttons.addButton('Restaurar original',QDialogButtonBox.ButtonRole.ResetRole) if previous else None
            restore=[False]
            if reset:
                def reset_value():
                    restore[0]=True
                    dialog.accept()
                reset.clicked.connect(reset_value)
            def preview_value():
                try:
                    adjusted=adjust.proposal(base,parse_money(entry.text()),activity.currentText())
                    try:
                        amount=adjust.calculated(adjusted)['total']
                        preview.setText(money(amount)+' · SN original '+money(Decimal(data['DAS Domínio'])))
                    except (ValueError,ArithmeticError,KeyError) as exc:
                        preview.setText('Revisão manual necessária. '+str(exc))
                    ok.setEnabled(confirm.isChecked())
                except (ValueError,ArithmeticError,KeyError) as exc:
                    preview.setText(str(exc))
                    ok.setEnabled(False)
            entry.textChanged.connect(lambda _: (confirm.setChecked(False),preview_value()))
            activity.currentTextChanged.connect(lambda _: (confirm.setChecked(False),preview_value()))
            confirm.toggled.connect(lambda _:preview_value())
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            form.addRow(buttons)
            preview_value()
            if not dialog.exec():return
            if jobs.active() or self.lot_pending() or not self.das_button.isEnabled() or not any(
                    text.split('\nPendência: ',1)[0]==report for text,_ in self.das_rows):
                raise ValueError('Conferência alterada. Revise novamente.')
            if restore[0]:
                from pgdas_manual import revoke_period
                revoke_period(data['CNPJ'],data['Competência'])
                final=base
            else:
                final=adjust.proposal(base,parse_money(entry.text()),activity.currentText())
                adjust.approve(final,confirmed=confirm.isChecked())
            journal.set_state(final,'Automática',max_wait=journal.UI_MAX_WAIT)
            self.add_das_row(final,name)
            self.refresh_das_table()
            self.update_das_totals()
            self.refresh_loaded()
        except (ValueError,ArithmeticError,KeyError,sqlite3.Error,OSError) as exc:
            QMessageBox.warning(self,'Editar receita',str(exc))

    def review_manual_sn(self):
        import bridge_job as jobs, pgdas_manual
        from pgdas_assisted import candidate
        if jobs.active() or self.lot_pending() or not self.das_button.isEnabled():
            QMessageBox.warning(self,'Faturamento manual','Finalize a operação atual primeiro.')
            return
        indices={i.row() for i in self.das_table.selectedIndexes() if not self.das_table.isRowHidden(i.row())}
        if len(indices)!=1:
            QMessageBox.information(self,'Faturamento manual','Selecione uma empresa de comércio para revisar.')
            return
        index=indices.pop()
        report=self.das_rows[index][0].split('\nPendência: ',1)[0]
        try:
            c=candidate(report)
            if not c or not c.get('manualSN'):
                self.edit_das_revenue()
                return
            pgdas_manual.verify(c)
            if c['period']!=self.das_month.currentText()+'/'+str(self.das_year.value()):
                raise ValueError('Competência diferente da selecionada.')
            accept=not pgdas_manual.approved(c)
            dialog=QDialog(self)
            dialog.setWindowTitle('Faturamento manual · Anexo I')
            form=QFormLayout(dialog)
            form.addRow('Empresa',QLabel(self.das_table.item(index,0).text()))
            form.addRow('CNPJ',QLabel(c['cnpj']))
            form.addRow('Competência',QLabel(c['period']))
            form.addRow('Receita no relatório SN',QLabel(money(c['revenue'])))
            form.addRow('DAS conferido',QLabel(money(c['das'])))
            confirm=QCheckBox('Confirmo que não houve notas de venda nem de serviço nesta competência.')
            if c['missingSAT']:
                form.addRow(QLabel('Atenção! Consulta SAT-SC ausente. A receita será a do relatório SN.'))
                if accept:form.addRow(confirm)
            else:form.addRow(QLabel('Consulta SAT-SC completa, sem notas de venda.'))
            form.addRow(QLabel('Revenda interna comum. A aprovação permite incluir no lote, sem transmitir agora.'))
            actions=QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
            ok=actions.addButton('Aprovar competência' if accept else 'Revogar aprovação',QDialogButtonBox.ButtonRole.AcceptRole)
            if accept and c['missingSAT']:
                ok.setEnabled(False)
                confirm.toggled.connect(ok.setEnabled)
            actions.accepted.connect(dialog.accept)
            actions.rejected.connect(dialog.reject)
            form.addRow(actions)
            if not dialog.exec():return
            if jobs.active() or self.lot_pending() or not self.das_button.isEnabled() or not any(
                    text.split('\nPendência: ',1)[0]==report for text,_ in self.das_rows):
                raise ValueError('Conferência alterada. Revise novamente.')
            pgdas_manual.review(report,accept,confirm_no_notes=confirm.isChecked())
            self.reclassify_das_tests(False)
            self.refresh_loaded()
        except Exception as exc:QMessageBox.warning(self,'Faturamento manual',str(exc))

    def change_das(self):
        import bridge_job as jobs
        if jobs.active() or not self.das_button.isEnabled():
            QMessageBox.warning(self,'Situação','Finalize o processo atual primeiro.');return
        selected={i.row() for i in self.das_table.selectedIndexes() if not self.das_table.isRowHidden(i.row())}
        if not selected:return
        choice,ok=QInputDialog.getItem(self,'Alterar situação','Aplicar às empresas selecionadas',['Disponível para envio de DAS','Pendente','Bloqueado','Automática'],0,False)
        if not ok:return
        errors=[]
        for i in selected:
            report=self.das_rows[i][0].split('\nPendência: ',1)[0]
            if choice==jobs.AVAILABLE:
                try:jobs.eligible(report,test_mode=True)
                except ValueError as exc:
                    errors.append(self.das_table.item(i,0).text()+' — '+str(exc));continue
            journal.set_state(report,choice, max_wait=journal.UI_MAX_WAIT)
            if choice=='Automática':self.das_override.pop(report,None)
            else:self.das_override[report]=choice
        self.reclassify_das_tests(False)
        if errors:QMessageBox.warning(self,'Conferências não liberadas','\n'.join(errors))

    def remove_das_rows(self):
        if not self.das_button.isEnabled() or self.busy:return
        indices=sorted({i.row() for i in self.das_table.selectedIndexes() if not self.das_table.isRowHidden(i.row())},reverse=True)
        if not indices:return
        if QMessageBox.question(self,'Excluir da conferência',f'Remover {len(indices)} linha(s) da lista? Os PDFs originais serão preservados.',
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        for i in indices:
            self.das_override.pop(self.das_rows[i][0].split('\nPendência: ',1)[0],None)
            journal.audit_row(journal.key_for(self.das_rows[i][0]), max_wait=journal.UI_MAX_WAIT)
            del self.das_rows[i]
            self.das_table.removeRow(i)
        self.update_das_totals()
        self.das_table.fit_columns()
        self.das_output.setPlainText('\n\n'.join(r for r,_ in self.das_rows))
        self.das_summary.setText(f'{len(self.das_rows)} relatório(s) na conferência.')
        for label,tile in self.das_metrics.items():
            tile.setText(label+'\n'+str(len(self.das_rows) if label=='Total' else sum(st==label for _,st in self.das_rows)))

    def add_das_row(self,report,name,*,rebuilding=False,notes=None):
        from decimal import Decimal
        match=re.search(r'^CNPJ: (\d{14})$',report,re.M)
        period=re.search(r'^Competência: (\d{2}/\d{4})$',report,re.M)
        profile = self.profiles_ccp.get(match[1]) if match else None
        archive = self.archive_checks.get((match[1],period[1])) if match and period else None
        name = name.removeprefix(commerce.TAG)
        if profile and profile['manual']:
            name = commerce.TAG + name
        if not rebuilding and match and period:
            for i,(old,_) in enumerate(self.das_rows):
                if re.search(r'^CNPJ: '+match[1]+r'$',old,re.M) and re.search(r'^Competência: '+re.escape(period[1])+r'$',old,re.M):
                    self.das_override.pop(old.split('\nPendência: ',1)[0],None)
                    self.das_rows.pop(i);self.das_table.removeRow(i);break
        fields=dict(line.split(': ',1) for line in report.splitlines() if ': ' in line)
        conferred=fields.get('Receita combinada',fields.get('Receita NFS-e'))
        if conferred is None: conferred=fields.get('Receita SAT-SC')
        values=[fields.get('Receita Domínio'),conferred,fields.get('Diferença receita'),fields.get('DAS Domínio'),fields.get('DAS calculado'),fields.get('Diferença DAS')]
        import pgdas_adjustment as adjust
        adjusted=adjust.MARKER in report
        manual='SAT-SC manual' in fields and not adjusted
        preview='Apuração bloqueada' in fields or (manual and 'REVISÃO MANUAL OBRIGATÓRIA' in report)
        if adjusted:
            try:
                amount,_=adjust.read(report)
                values[1]=format(amount,'.2f')
                values[2]=format(amount-Decimal(values[0]),'.2f')
                computed=adjust.calculated(report)['total']
                values[4]=format(computed,'.2f')
                values[5]=format(computed-Decimal(values[3]),'.2f')
            except (ValueError,ArithmeticError,KeyError,TypeError):
                values[4]=values[5]=None
                preview=True
        status='Bloqueado' if preview or values[0] is None else 'Pendente' if adjusted else 'Divergência' if any(v is not None and Decimal(v)!=0 for v in (values[2],values[5])) else 'Pendente'
        key=journal.key_for(report)
        note=(journal.annotations(max_wait=journal.UI_MAX_WAIT) if notes is None else notes).get(key,{})
        if key:
            state=note.get('state','Automática')
            override={'Refazer':'Disponível para envio de DAS','Em revisão':'Pendente','Arquivado':'Bloqueado'}.get(state,state)
            self.das_override[report]=override
        else:override=self.das_override.get(report)
        if not preview and override in ('Pendente','Bloqueado'):status=override
        if status=='Pendente' and not override=='Pendente':
            from bridge_job import eligible, AVAILABLE
            try:
                c=eligible(report,test_mode=self.das_test.isChecked() or override==AVAILABLE)
                if not valid_cnpj(c['cnpj']):raise ValueError('CNPJ inválido')
                status=AVAILABLE
            except Exception as exc:
                report+='\nPendência: '+str(exc)
        if profile and profile['manual']:
            if fields.get('Origem informada') != profile['atividade']:
                status = 'Bloqueado'
            elif not adjusted:
                total = sum(Decimal(fields['Informado ' + k]) for k in profile['atividade'].split('/'))
                values[1] = str(total)
                if values[0] is not None:
                    difference = total - Decimal(values[0])
                    values[2] = str(difference)
                    status = 'Divergência' if difference else 'Pendente'
                else:
                    status = 'Pendente'
        elif 'Origem informada' in fields:
            status = 'Bloqueado'
        if 'Atividade mista' in fields and 'Receita combinada' in fields:
            status = 'Divergência' if Decimal(values[2]) else 'Pendente'
        if archive and archive.get('waived') and fields.get('Origem informada') and values[1] and Decimal(values[1]) > 0:
            archive = dict(archive,status='Pendente',star=False,detail='Confira a guia · receita informada positiva.')
            self.archive_checks[(match[1],period[1])] = archive
        if archive and (archive['receipt'] or 'Arquivo mensal' in fields and not (profile and profile['manual'])):
            status = archive['status']
        journal.audit_row(key,name,values[4] or '',status,
                          revenue=values[1] if adjusted else fields.get('Receita Domínio'),declared=fields.get('DAS Domínio'),
                          max_wait=journal.UI_MAX_WAIT)
        row=self.das_table.rowCount(); self.das_table.insertRow(row); self.das_rows.append((report,status))
        cells=[re.sub(r'^RELATORIO[ _-]+SN[ _-]+','',name,flags=re.I)]+[money(Decimal(v)).removeprefix('R$').strip() if v is not None else '—' for v in values]+[status]
        if adjusted:
            cells[0]+=' · Receita editada' if not cells[0].endswith(' · Receita editada') else ''
        if manual:
            cells[0]+=' · SN manual' if not cells[0].endswith(' · SN manual') else ''
        star = bool(archive and archive['star'])
        if star:
            cells[7] = 'Pendente*'
        row_kind='completed' if status=='Concluída' else slate.das_row_kind(fields,status)
        for col,value in enumerate(cells):
            item=DasAmount(value) if col in range(1,7) else QTableWidgetItem(value)
            item.setToolTip(value)
            if adjusted and col in (2,3,5,6):
                item.setToolTip(value+' · Receita informada pelo operador; consulte os dados originais nos detalhes.')
            if col==0:
                item.setData(DAS_RECORD,[report,status])
                if status == 'Pendente':
                    reason = report.partition('\nPendência: ')[2] or 'Situação definida manualmente'
                    item.setToolTip(value+'\n'+reason)
            if col==7:item.setData(DAS_STATUS,'Pendente*' if star else status)
            if col in range(1,7):
                item.setData(DAS_NUMBER,values[col-1])
                mono=QFont(); mono.setFamilies(['JetBrains Mono','Consolas','Courier New']); item.setFont(mono)
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            if col in (4,5) and values[3] is not None and values[4] is not None and Decimal(values[3])==Decimal(values[4]):
                item.setData(Qt.ItemDataRole.UserRole,'match'); slate.tint(item,xp_style.is_dark(self.theme.currentText()))
                item.setToolTip(value+' — '+status)
            if col in (3,6) and values[col-1] is not None and Decimal(values[col-1])!=0:
                item.setData(Qt.ItemDataRole.UserRole,'diff')
                slate.tint(item,xp_style.is_dark(self.theme.currentText()))
            if row_kind:
                item.setData(Qt.ItemDataRole.UserRole,row_kind); slate.tint(item,xp_style.is_dark(self.theme.currentText()))
            if col==7 and note and not star:
                item.setText(' · '.join([status]+[v for v in (note['state'],note['label']) if v and v not in (status,'Automática')]))
                item.setToolTip(item.text())
            self.das_table.setItem(row,col,item)
        if not rebuilding:self.refresh_das_table()

    def refresh_das_table(self):
        self.das_summary.setText(' | '.join([f'Total: {len(self.das_rows)}']+[f'{label}: {sum(st==label for _,st in self.das_rows)}' for label in ['Disponível para envio de DAS','Divergência','Pendente','Bloqueado','Concluída']]))
        for label,tile in self.das_metrics.items():tile.setText(label+'\n'+str(len(self.das_rows) if label=='Total' else sum(st==label for _,st in self.das_rows)))
        if any(a['star'] and pa == self.das_month.currentText()+'/'+str(self.das_year.value()) for (_,pa),a in self.archive_checks.items()):
            self.das_summary.setText(self.das_summary.text()+'  ·  * Falta somente o SINTEGRA')
        if self.das_sort is not None:self.apply_das_sort()
        self.filter_das()
        self.das_table.fit_columns()

    def sort_das(self,col):
        order=Qt.SortOrder.AscendingOrder
        if self.das_sort and self.das_sort[0]==col and self.das_sort[1]==order:
            order=Qt.SortOrder.DescendingOrder
        self.das_sort=(col,order)
        self.apply_das_sort()
        self.filter_das()
        self.show_das_detail(self.das_table.currentRow())
        self.update_das_totals()

    def apply_das_sort(self):
        col,order=self.das_sort
        self.das_table.sortItems(col,order)
        # QTableWidget moves its items; keep the fiscal row list in identical order.
        self.das_rows[:]=[tuple(self.das_table.item(i,0).data(DAS_RECORD)) for i in range(self.das_table.rowCount())]
        self.das_table.sort_indicator(col,order)

    def update_das_totals(self):
        table=self.das_table
        selected=sorted({i.row() for i in table.selectedIndexes() if not table.isRowHidden(i.row())})
        if not selected:
            self.das_totals.setText('Selecionadas: 0')
            return
        totals=[]
        for col in range(1,7):
            values=[table.item(row,col).data(DAS_NUMBER) for row in selected if table.item(row,col) is not None and table.item(row,col).data(DAS_NUMBER) is not None]
            display=money(sum(map(Decimal,values),Decimal(0))).removeprefix('R$').strip() if values else '—'
            if len(values)<len(selected):display+=' (parcial)' if values else ''
            totals.append(table.horizontalHeaderItem(col).text()+': '+display)
        self.das_totals.setText('Selecionadas: '+str(len(selected))+'  |  '+'  ·  '.join(totals))

    def filter_das(self,*args):
        query=self.das_search.text().casefold(); status=self.das_filter.currentText()
        for row,(report,st) in enumerate(self.das_rows):
            hidden=(status!='Todos' and status!=st) or query not in (self.das_table.item(row,0).text()+' '+report).casefold()
            self.das_table.setRowHidden(row,hidden)
            if hidden:xp_ui.deselect_row(self.das_table,row)
        self.das_table.sync_geometry()
        self.update_das_totals()
    def show_das_detail(self,row,*args):
        item=self.das_table.item(row,0) if row>=0 else None
        record=item.data(DAS_RECORD) if item else None
        report=record[0] if record else ''
        pending = bool(record and record[1] == 'Pendente')
        self.das_reason.setVisible(pending)
        if pending:
            reason = report.partition('\nPendência: ')[2] or 'Situação definida manualmente'
            self.das_reason.setText(item.text() + ' · Pendência: ' + reason)
        self.das_shares.setRowCount(0)
        fields=dict(line.split(': ',1) for line in report.splitlines() if ': ' in line)
        self.das_band.setText('Faixa: '+fields.get('Faixa','—'))
        self.das_rate.setText('Alíquota efetiva: '+fields.get('Alíquota efetiva','—'))
        details=[]
        for line in report.splitlines():
            m=re.fullmatch(r'(IRPJ|CSLL|COFINS|PIS|CPP|ISS|ICMS): CCP (\S+) \| Domínio (\S+) \| Diferença (\S+)',line)
            if m:
                i=self.das_shares.rowCount(); self.das_shares.insertRow(i)
                for j,v in enumerate((m[1],m[3],m[2],m[4])):self.das_shares.setItem(i,j,QTableWidgetItem(v))
            else:details.append(line)
        import pgdas_adjustment as adjust
        if adjust.MARKER in report:
            try:
                computed=adjust.calculated(report.split('\nPendência: ',1)[0])
                details.extend(['DAS pela receita informada: '+money(computed['total']),
                                'Partilha pela receita informada: '+', '.join(k+' '+money(v) for k,v in computed['amounts'].items())])
            except (ValueError,ArithmeticError,KeyError) as exc:details.append('Cálculo ajustado pendente: '+str(exc))
        archive = self.archive_checks.get((fields.get('CNPJ'),fields.get('Competência')))
        if archive:
            details.insert(0, archive['detail'])
            if pending:
                self.das_reason.setText(item.text()+' · '+archive['detail'].splitlines()[0])
        self.das_detail.setPlainText('\n'.join(details))
    def export_das(self):
        if not self.das_rows:return
        path,_=QFileDialog.getSaveFileName(self,'Exportar conferência','conferencia-das.txt','Texto (*.txt)')
        if not path:return
        try:
            records=[]
            for i,(report,status) in enumerate(self.das_rows):
                key=journal.key_for(report)
                archive=self.archive_checks.get(tuple(key.split('|'))) if key else None
                records.append(self.das_table.item(i,0).text()+' · '+self.das_table.item(i,7).text()+
                               '\n'+report+('\n'+archive['detail'] if archive else ''))
            Path(path).write_text('\n\n'.join(records),encoding='utf-8')
        except OSError:QMessageBox.warning(self,'Exportação','Não foi possível gravar o relatório.')
    def add_manual_companies(self):
        pa = self.das_month.currentText()+'/'+str(self.das_year.value())
        present = {journal.key_for(report) for report,_ in self.das_rows}
        for cnpj,profile in self.profiles_ccp.items():
            if not profile['manual'] or cnpj+'|'+pa in present or profile['regime']!='SIMPLES NACIONAL':
                continue
            report=f'CNPJ: {cnpj}\nCompetência: {pa}\nArquivo mensal: importe o relatório SN para conferir'
            report=commerce.restore_revenue(self.base,report,profile)
            self.add_das_row(report,profile['nome'],rebuilding=True)

    def check_archive(self):
        import bridge_job
        if self.busy or not self.das_button.isEnabled() or self.lot_pending() or bridge_job.active():
            return
        if not self.reload_portfolio():
            QMessageBox.warning(self,'Cadastro',self.shared_error)
            return
        if not self.shared_path:
            commerce_ui.link(self)
            if not self.shared_path:
                return
        folder=QFileDialog.getExistingDirectory(self,'Conferir documentos na superpasta',
                                                self.audit_root or self.fields['out'].text())
        if not folder:
            return
        pa=self.das_month.currentText()+'/'+str(self.das_year.value())
        self.das_control=Control()
        self.das_button.setEnabled(False)
        self.das_cancel.setEnabled(True)
        self.das_progress.setRange(0,0)
        self.das_summary.setText('Verificando documentos de '+pa)
        def worker():
            try:
                results, warnings = commerce.scan(folder,pa,self.shared_data,self.das_control)
                self.das_control.checkpoint()
                self.das_queue.put(('archive',pa,folder,results,warnings))
            except Cancelled:
                self.das_queue.put(('archive_error','Consulta cancelada.'))
            except Exception as exc:
                self.das_queue.put(('archive_error',str(exc)))
            finally:
                self.das_queue.put(('done',))
        threading.Thread(target=worker,daemon=True).start()

    def apply_archive(self,pa,folder,results,warnings):
        self.audit_root = folder
        self.archive_checks = {k:v for k,v in self.archive_checks.items() if k[1]!=pa}
        self.archive_checks.update({(c,pa):v for c,v in results.items()})
        current = {journal.key_for(r) for r,_ in self.das_rows}
        for cnpj in results:
            if cnpj+'|'+pa in current:
                continue
            profile = self.profiles_ccp[cnpj]
            report=f'CNPJ: {cnpj}\nCompetência: {pa}\nArquivo mensal: somente documentos'
            if profile['manual']:
                report=commerce.restore_revenue(self.base,report,profile)
            self.add_das_row(report,profile['nome'],rebuilding=True)
        self.reclassify_das_tests(False)
        self.refresh_loaded()
        if warnings:
            self.das_summary.setText(self.das_summary.text()+f' · {len(warnings)} aviso(s) de acesso')

    def audit_das_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Superpasta das empresas',self.get_config().get('out',''))
        if folder:self.audit_das(folder=folder)
    def audit_das(self,paths=None,folder=None):
        from das_report import read_pdf
        from decimal import Decimal
        if folder is None and not isinstance(paths,list):paths,_=QFileDialog.getOpenFileNames(self,'Relatórios SN','','PDF (*.pdf)')
        if folder is None and not paths:return
        period=(self.das_year.value(),int(self.das_month.currentText()))
        if not self.reload_portfolio():
            QMessageBox.warning(self,'Cadastro',self.shared_error)
            return
        settings=self.get_config()
        folders=settings['folders']
        if self.busy or self.update_busy or not self.das_button.isEnabled():return
        if self.lot_pending():
            QMessageBox.warning(self,'Conferência','Finalize o lote em andamento antes de importar relatórios.')
            return
        from batch import Control
        cfg=self.get_config() if self.das_online.isChecked() else None
        if cfg and not self.shared_path and (not Path(cfg['cert']).is_file() or not cfg['password']):
            QMessageBox.warning(self,'Conferência','Configure certificado e senha.');return
        self.audit_root=folder
        if not folder and len({Path(path).parent for path in paths})==1:
            directory=Path(paths[0]).parent
            if directory.name==f'{period[1]:02d}-{period[0]}' and directory.parent.name==str(period[0]):
                self.audit_root=str(directory.parent.parent.parent)
        self.das_control=Control(); self.das_button.setEnabled(False); self.das_cancel.setEnabled(True)
        self.das_progress.setRange(0,0 if folder else len(paths)); self.das_progress.setValue(0); self.das_detail.clear(); self.das_band.setText('Faixa: —'); self.das_rate.setText('Alíquota efetiva: —'); self.das_summary.setText('Processando competência %02d/%d'%(period[1],period[0]))
        cached=sorted((x for x in [self.result,*self.batch_results.values()] if isinstance(x,dict)),
                      key=lambda x:x.get('queried_at',0),reverse=True)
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
        for _ in range(25):
            if self.das_queue.empty():break
            item=self.das_queue.get_nowait()
            if item[0]=='report':
                self.das_output.appendPlainText(item[1]+'\n'); self.add_das_row(item[1],item[3] if len(item)>3 else item[1].split(':')[0]); self.das_progress.setValue(item[2]); self.record('Conferência DAS: relatório processado')
            elif item[0]=='archive':
                self.apply_archive(*item[1:])
            elif item[0]=='archive_error':
                self.das_summary.setText(item[1])
            elif item[0]=='range':
                self.das_progress.setRange(0,max(1,item[1]))
            elif item[0]=='diagnostic':
                self.record(item[1])
            else:
                self.das_button.setEnabled(True); self.das_cancel.setEnabled(False)
                if self.das_progress.maximum()==0:self.das_progress.setRange(0,1)
                self.record('Conferência DAS: processamento encerrado')
    def audit_das_file(self,path,cfg,cached,seen,period,expected):
        from das_report import read_pdf
        from decimal import Decimal
        try:
            data=read_pdf(path,preview=True); calc=data['calculation']
            if (data['year'],data['month'])!=period:return 'Ignorado: competência diferente da selecionada.'
            if expected and data['cnpj']!=expected:return 'CNPJ do relatório divergente do cadastro.'
            if calc is None:
                lines=['CNPJ: '+data['cnpj'],'Competência: %02d/%d'%(data['month'],data['year']),
                       'Receita Domínio: '+str(data['revenue']),'RBT12: '+str(data['rbt12']),
                       'DAS Domínio: '+str(data['due']),
                       'Anexo: '+data.get('annex_hint','Não aplicável'),
                       'Apuração bloqueada: '+data.get('block_reason','exercício sem tabela homologada. Apenas comparação de receitas.')]
            else:
                lines=['CNPJ: '+data['cnpj'],'Competência: %02d/%d'%(data['month'],data['year']), 'Receita Domínio: '+str(data['revenue']), 'RBT12: '+str(data['rbt12']), 'Faixa: '+(str(calc['band']) if calc['band'] is not None else 'Não aplicável'), 'Alíquota efetiva: '+(format(calc['effective']*100,'.4f').replace('.',',')+'%' if calc['effective'] is not None else 'Não aplicável'), 'DAS Domínio: '+str(data['due']), 'DAS calculado: '+str(calc['total']), 'Diferença DAS: '+str(calc['total']-data['due'])]
                lines.append('Anexo: '+calc.get('annex','Não aplicável'))
                if calc.get('annex')!='I':lines.append('Receita com ISS retido (SN): '+str(calc.get('retained_revenue',Decimal('0.00'))))
                if calc.get('mixed'):lines.append('Atividade mista: segregações distintas')
                if calc.get('factor_r'):lines.append('Fator R: sujeito conforme relatório SN')
                lines.extend(name+': CCP '+str(value)+' | Domínio '+str(calc['reported'][name])+' | Diferença '+str(calc['differences'][name]) for name,value in calc['amounts'].items())
            key=(data['cnpj'],data['year'],data['month'])
            if key in seen:return 'Relatório duplicado: '+data['cnpj']+' — revisão manual'
            seen.add(key)
            profile = getattr(self,'profiles_ccp',{}).get(key[0])
            if profile and profile['manual']:
                return commerce.restore_revenue(self.base,'\n'.join(lines),profile)
            if profile and profile['atividade']=='COMÉRCIO' and calc and not calc.get('annex') and not data['revenue']:
                from das_sat import cross_check
                lines = ['Anexo: I' if line.startswith('Anexo:') else line for line in lines]
                return '\n'.join(cross_check(self.base,data,calc,lines))
            if profile and profile['atividade']=='COMÉRCIO/SERVIÇO':
                from sat import read_cache
                from safety import das_evidence
                sat = read_cache(self.base,key[0],f'{key[1]}-{key[2]:02d}')
                service = next((r for r in cached if das_evidence(r,key)),None)
                if not sat['complete'] or service is None:
                    return '\n'.join(lines+['Apuração bloqueada: consulte NFS-e e SAT-SEF em lote para esta competência.'])
                sales = Decimal(str(sat['sales']))
                services = Decimal(str(service['totals']['NORMAL']))
                if (sales and services) or calc is None or (sales and calc.get('annex')!='I') or (services and calc.get('annex')!='III'):
                    lines.extend(['Receita NFS-e: '+str(services),'Receita SAT-SC: '+str(sales),
                                  'Receita combinada: '+str(sales+services),
                                  'Diferença receita: '+str(sales+services-data['revenue']),
                                  'Atividade mista: revisar segregação do comércio e serviço'])
                    return '\n'.join(lines)
            if calc and calc.get('annex')=='I':
                from das_sat import cross_check
                result_lines=cross_check(self.base,data,calc,lines)
                if any(line.startswith('SAT-SC manual:') for line in result_lines):
                    from pgdas_manual import service_conflict
                    if service_conflict(cached,key[0],'%02d/%d'%(key[2],key[1])):
                        result_lines.append('REVISÃO MANUAL OBRIGATÓRIA — NFS-e com movimento ou pendência.')
                return '\n'.join(result_lines)
            from safety import das_evidence
            result=next((x for x in cached if x.get('env')=='Produção' and
                         (x.get('cnpj'),x.get('year'),x.get('month'))==key),None)
            if not das_evidence(result,key):result=None
            if profile and profile['atividade']=='COMÉRCIO':
                return '\n'.join(lines+['Apuração bloqueada: confira a atividade de comércio e o relatório SN.'])
            if profile and cfg and result is None and (not cfg.get('password') or not Path(cfg.get('cert','')).is_file()):
                return '\n'.join(lines+['Consulta NFS-e pendente: configure certificado e senha.'])
            if cfg and result is None:
                try:
                    result=run(dict(cfg,cnpj=data['cnpj'],year=str(data['year']),month=str(data['month']),nsu='0',env='Produção',format='CONSULTA'),lambda _:None,None,self.das_control)
                except Cancelled:raise
                except Exception as exc:
                    result=None
                    lines.append('Consulta NFS-e pendente: '+type(exc).__name__+'. Verifique conexão, certificado e disponibilidade da API; tente novamente.')
                    self.das_queue.put(('diagnostic', 'Conferência DAS: consulta NFS-e interrompida | '+type(exc).__name__))
            if das_evidence(result,key):
                actual=Decimal(str(result['totals']['NORMAL']))
                normal=[n for n in result.get('rows',[]) if n.get('classification')=='NORMAL']
                flags=[n.get('iss_retention','DESCONHECIDO') for n in normal]
                lines.append('ISS nos XMLs: '+('Retenção identificada' if 'SIM' in flags else 'Sem retenção explícita' if flags and all(x=='NAO' for x in flags) else 'Não confirmado'))
                lines.extend(['Receita NFS-e: '+str(actual),'Diferença receita: '+str(actual-data['revenue'])])
                target='%04d-%02d'%(data['year'],data['month'])
                if any(not str(n.get('competence','')).startswith(target) for n in normal):
                    lines.append('Atenção: competência das notas diferente ou ausente; receita por emissão não equivale à competência fiscal.')
                elif calc is None:
                    return '\n'.join(lines)
                elif actual and flags and all(x in ('NAO','SIM') for x in flags) and data['revenue']>0:
                    from das_tax import calculate
                    retained=sum((Decimal(str(n['amount'])) for n in normal if n.get('iss_retention')=='SIM'),Decimal('0'))
                    lines.append('Receita com ISS retido (NFS-e): '+str(retained))
                    lines.append('Diferença receita retida: '+str(retained-calc.get('retained_revenue',Decimal('0'))))
                    parts=[calculate(base,data['rbt12'],data['year'],iss_retained=flag) for base,flag in ((actual-retained,False),(retained,True)) if base>0]
                    independent={'amounts':{k:sum(p['amounts'][k] for p in parts) for k in calc['amounts']}}
                    independent['total']=sum(independent['amounts'].values())
                    lines=[line for line in lines if not line.startswith(('DAS calculado:','Diferença DAS:'))]
                    lines.extend(['DAS calculado: '+str(independent['total']),'Diferença DAS: '+str(independent['total']-data['due']),'Base do DAS Proposto: receita NFS-e; RBT12 informado pelo Domínio.'])
                    lines.extend('NFS-e '+name+': '+str(value) for name,value in independent['amounts'].items())
                elif (actual == data['revenue'] == data['due'] == calc['total'] == 0
                      and not normal and isinstance(result.get('rows'), list)
                      and result['counts'].get('NORMAL') == 0 and not result.get('failures')):
                    from das_sat import confirm_empty_period
                    confirm_empty_period(self.base, data, lines)
                elif actual==0 and not normal:
                    lines=[line for line in lines if not line.startswith(('DAS calculado:','Diferença DAS:'))]
                    lines.extend(['DAS calculado: 0.00','Diferença DAS: '+str(-data['due']),'Base do DAS Proposto: nenhuma NFS-e normal localizada; revisão obrigatória.'])
            else:lines.append('Consulta de produção incompleta, indisponível ou com notas a conferir.')

            return '\n'.join(lines)
        except Cancelled:raise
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
        self.slide.stop()
        self.slide.setStartValue(self.sidebar.width())
        self.slide.setEndValue(64 if collapsed else self.sidebar_expanded_width)
        self.slide.start()
        xp_ui.sidebar(self,xp_style.is_xp(self.theme.currentText()))
        self.sidebar_toggle.setIcon(slate.icon(16 if collapsed else 15,self.icon_color))
        self.sidebar_toggle.setToolTip('Expandir menu' if collapsed else 'Recolher menu')
        self.sidebar_toggle.setAccessibleName(self.sidebar_toggle.toolTip()+' lateral')
        for index,button in self.nav.items():
            button.setText('' if collapsed else self.nav_names[index])
            button.setToolTip(self.nav_names[index])
    def cycle_page(self,delta):
        pages=list(self.nav)
        index=pages.index(self.stack.currentIndex())
        self.navigate(pages[(index+delta)%len(pages)])

    def eventFilter(self,obj,event):
        # Handle before nested QTabWidgets and text editors consume Ctrl+Tab.
        if (event.type() in (QEvent.Type.ShortcutOverride,QEvent.Type.KeyPress)
                and isinstance(obj,QWidget) and obj.window() is self
                and event.key() in (Qt.Key.Key_Tab,Qt.Key.Key_Backtab)
                and event.modifiers() in (Qt.KeyboardModifier.ControlModifier,
                    Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.ShiftModifier)):
            event.accept()
            if event.type()==QEvent.Type.KeyPress:
                reverse=event.key()==Qt.Key.Key_Backtab or event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                self.cycle_page(-1 if reverse else 1)
            return True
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
                        self.statusBar().showMessage(f'Zoom: {round(size/10*100)}%',1800)
                    event.accept()
                    return True
        return super().eventFilter(obj,event) if isinstance(obj,QObject) else False
    def build_registry(self):
        self.registry_path=self.base/'empresas.json'
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(24,20,24,20); self.stack.addWidget(page)
        title=QLabel('Cadastro de Empresas'); title.setObjectName('heading')
        suggestions=QPushButton('Sugestões de cadastro')
        suggestions.clicked.connect(lambda:self.issues.show_registry())

        self.shared_hint=QLabel('Vincule o cadastro_ccp.json do Organizador para consultar por atividade.')
        self.shared_hint.setWordWrap(True)
        layout.addWidget(self.shared_hint)
        self.registry_search=QLineEdit(); self.registry_search.setPlaceholderText('Pesquisar código, apelido ou CNPJ'); layout.addWidget(self.registry_search)
        self.registry_table=QTableWidget(0,4)
        self.registry_table.setHorizontalHeaderLabels(['Código','Apelido','CNPJ','Atividade e receita'])
        self.registry_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.registry_table.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.registry_table,1)
        new=QPushButton('Nova empresa')
        new.setObjectName('primary')
        new.clicked.connect(lambda:self.edit_registry(False))
        batch=QPushButton('Importar em lote')
        batch.clicked.connect(self.bulk_registry)
        xp_ui.page_header(layout,title,new,batch,suggestions)
        controls=QHBoxLayout()
        link = QPushButton('Vincular cadastro CCP')
        link.clicked.connect(lambda: commerce_ui.link(self))
        controls.addWidget(link)
        edit = QPushButton('Atividade e faturamento')
        edit.clicked.connect(lambda: commerce_ui.edit(self))
        controls.addWidget(edit)
        controls.addStretch()
        for name,callback in [('Editar / vincular CNPJ',lambda:self.edit_registry(True)),('Excluir selecionadas',self.delete_registry)]:
            btn=QPushButton(name)
            btn.clicked.connect(callback)
            controls.addWidget(btn)
        layout.insertLayout(layout.indexOf(self.registry_table),controls)
        xp_ui.company_rows(self.registry_table)
        self.registry_count=xp_ui.selection_bar(self.registry_table,layout)
        self.registry_search.textChanged.connect(self.refresh_registry)
        self.reload_portfolio()
        self.refresh_registry()
    def reload_portfolio(self):
        try:
            commerce_ui.load(self)
            if self.shared_path:
                self.shared_hint.setText('Cadastro compartilhado · ' + self.shared_path)
            return True
        except Exception as exc:
            self.shared_error = 'Verifique o cadastro CCP vinculado · ' + str(exc)
            self.shared_hint.setText(self.shared_error)
            return False

    def fill_portfolio(self):
        if self.busy or not self.reload_portfolio():
            return
        ids = list(self.profiles_ccp) or [r['cnpj'] for r in registry.load(self.registry_path) if r['cnpj']]
        self.batch_input.setPlainText('\n'.join(ids))

    def refresh_registry(self):
        try: rows=registry.load(self.registry_path)
        except Exception as e:
            QMessageBox.warning(self,'Cadastro',str(e)); return
        from inconsistencies import matches
        rows = [r for r in rows if r['cnpj'] not in self.profiles_ccp]
        rows += [dict(code=str(p['codigo']),alias=p['nome'],cnpj=c,activity=commerce.label(p))
                 for c,p in self.profiles_ccp.items()]
        rows=[r for r in rows if matches(self.registry_search.text(),' '.join(r.values()),r['cnpj'])]
        self.registry_table.clearSelection()
        self.registry_table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            for j,k in enumerate(('code','alias','cnpj')):
                self.registry_table.setItem(i,j,QTableWidgetItem(r[k]))
            if r.get('activity'):
                self.registry_table.setItem(i,3,QTableWidgetItem((commerce.TAG if self.profiles_ccp[r['cnpj']]['manual'] else '') + self.profiles_ccp[r['cnpj']]['atividade']))
                continue
            self.registry_table.setItem(i,3,QTableWidgetItem('Manual · relatório SN' if r.get('manual_sn') else 'Padrão'))
    def selected_registry_codes(self):
        return {self.registry_table.item(i.row(),0).text() for i in self.registry_table.selectionModel().selectedRows() if self.registry_table.item(i.row(),0)}
    def selected_registry(self):
        codes=self.selected_registry_codes()
        if len(codes)!=1:
            QMessageBox.information(self,'Cadastro','Selecione uma única empresa para editar.'); return None
        return next(iter(codes))
    def edit_registry(self,editing,suggestion=None):
        if self.busy:return
        try:
            rows=registry.load(self.registry_path)
            if editing and self.registry_table.currentRow() >= 0 and self.registry_table.item(self.registry_table.currentRow(),2).text() in self.profiles_ccp:
                commerce_ui.edit(self)
                return
            code=self.selected_registry() if editing else None
            if editing and not code:return
            old=next((r for r in rows if r['code']==code),{})
            if suggestion is not None:
                previous=suggestion.original
                if previous is not None:
                    if previous not in rows:raise ValueError('Cadastro alterado. Atualize a lista.')
                    code=previous['code']
                    old=dict(previous)
                else:
                    used={int(r['code']) for r in rows}
                    number=max(used,default=0)+1
                    if number>999999999999:
                        number=next(i for i in range(1,len(used)+2) if i not in used)
                    old=dict(code=str(number),alias=suggestion.name if suggestion.name!=suggestion.cnpj else '')
                if suggestion.cnpj:
                    if any(r['cnpj']==suggestion.cnpj and r['code']!=code for r in rows):
                        raise ValueError('CNPJ já cadastrado. Atualize a lista.')
                    old['cnpj']=suggestion.cnpj
            dialog=QDialog(self); dialog.setWindowTitle('Cadastro de empresa'); form=QFormLayout(dialog)
            if suggestion is not None:
                form.addRow(QLabel('Confira código, apelido e CNPJ antes de salvar. O cadastro vale para todas as competências.'))
            fields={}
            for k,label in [('code','Código'),('alias','Apelido'),('cnpj','CNPJ (opcional)')]:
                fields[k]=QLineEdit(old.get(k,'')); form.addRow(label,fields[k])
            manual=QCheckBox('Comércio · faturamento manual pelo relatório SN do Domínio')
            manual.setChecked(old.get('manual_sn')=='sim')
            form.addRow(manual)
            form.addRow(QLabel('Anexo I sem notas de venda. Exige aprovação por competência na Conferência de DAS.'))
            buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel); buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); form.addRow(buttons)
            if not dialog.exec():return
            new=registry.entry(**{k:w.text() for k,w in fields.items()},manual_sn='sim' if manual.isChecked() else '')
            if self.busy or registry.load(self.registry_path)!=rows:raise ValueError('Cadastro ocupado ou alterado. Tente novamente.')
            import pgdas_manual
            if old.get('manual_sn') and (not new.get('manual_sn') or new['cnpj']!=old['cnpj']):
                pgdas_manual.forget(old['cnpj'])
            registry.save(self.registry_path,[r for r in rows if r['code']!=code]+[new]); self.refresh_registry()
            self.reclassify_das_tests(False)
        except Exception as e:QMessageBox.warning(self,'Cadastro',str(e))
    def delete_registry(self):
        if self.busy:return
        codes=self.selected_registry_codes()
        if not codes:return
        if any(self.registry_table.item(i.row(),2).text() in self.profiles_ccp for i in self.registry_table.selectionModel().selectedRows()):
            QMessageBox.information(self,'Cadastro','Gerencie exclusões compartilhadas no Organizador.')
            return
        if QMessageBox.question(self,'Excluir',f'Excluir {len(codes)} cadastro(s) selecionado(s)? Os XMLs existentes serão preservados.')!=QMessageBox.StandardButton.Yes:return
        try:
            import pgdas_manual
            rows=registry.load(self.registry_path)
            for r in rows:
                if r['code'] in codes and r.get('manual_sn'):pgdas_manual.forget(r['cnpj'])
            registry.save(self.registry_path,[r for r in rows if r['code'] not in codes]); self.refresh_registry()
            self.reclassify_das_tests(False)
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
        if silent and QApplication.activeModalWidget():
            self.startup_update_timer.start(4000)
            return
        if self.update_busy or self.busy:
            if not silent:QMessageBox.information(self,'Atualizações','Finalize a consulta atual antes de verificar atualizações.')
            return
        self.update_busy=True; self.update_button.setEnabled(False); self.check_now.setEnabled(False)
        include_beta=self.update_channel.currentText()=='Beta'
        def worker():
            try:self.q.put(('update_check',check_latest(include_beta),silent))
            except Exception as exc:self.q.put(('update_error',silent,type(exc).__name__+': '+str(exc)[:220]))
        threading.Thread(target=worker,daemon=True).start()
    def on_update_check(self,info,silent):
        self.update_busy=False; self.update_button.setEnabled(True); self.check_now.setEnabled(True); self.update_progress.hide()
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
        self.update_busy=True; self.update_button.setEnabled(False); self.check_now.setEnabled(False)
        self.statusBar().showMessage('Baixando atualização oficial…'); self.update_progress.setRange(0,0); self.update_progress.show()
        def worker():
            try:
                folder=self.base/'Atualizacoes'
                path,digest=download_installer(info,folder,lambda done,total:self.q.put(('update_progress',done,total)),with_digest=True)
                self.q.put(('update_ready',path,info['tag'],digest))
            except Exception as exc:self.q.put(('update_error',False,type(exc).__name__+': '+str(exc)[:220]))
        threading.Thread(target=worker,daemon=True).start()
    def on_update_ready(self,path,tag,digest):
        self.update_busy=False; self.update_button.setEnabled(True); self.check_now.setEnabled(True); self.update_progress.hide()
        self.statusBar().clearMessage(); self.record('Aplicativo: instalador validado por SHA-256')
        if self.busy:
            QMessageBox.information(self,'Atualização','Instalador salvo em '+path+'; finalize a consulta antes de executar.')
            return
        answer=QMessageBox.question(self,'Atualização pronta',
            'Instalador baixado e verificado por SHA-256.\n\nDeseja iniciar a instalação agora? O aplicativo será encerrado.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer==QMessageBox.StandardButton.Yes:
            try:
                import bridge_job,update_runner
                if self.busy or self.archiving() or bridge_job.active() or self.lot_pending() or not self.das_button.isEnabled():
                    QMessageBox.warning(self,'Atualização','Finalize o lote ou a consulta antes de instalar.');return
                backup_settings(self.base)
                update_runner.launch(path,tag,self.base,digest)
            except OSError:
                self.record('Falha técnica: não foi possível executar o instalador')
                QMessageBox.warning(self,'Atualização','Não foi possível iniciar o instalador.')
            else:QApplication.instance().quit()
    def copy_money(self,value):
        if not value.startswith('R$'):return
        self.copy_number(value)
    def copy_das_cell(self,table,row,col,columns):
        if col in columns:
            item=table.item(row,col)
            if item:self.copy_number(item.text())
    def copy_number(self,value):
        value=value.strip()
        if value.startswith('R$'):value=value[2:].strip()
        if not re.fullmatch(r'[+-]?\d+(?:[.,]\d+)*%?',value):return
        QApplication.clipboard().setText(value)
        if not hasattr(self,'copy_notice'):
            self.copy_notice=QLabel('Copiado!',self)
            self.copy_notice.setStyleSheet('background:#23588d;color:white;padding:6px 12px;border-radius:5px;')
            self.copy_timer=QTimer(self); self.copy_timer.setSingleShot(True); self.copy_timer.timeout.connect(self.copy_notice.hide)
        self.copy_notice.adjustSize()
        pos=self.mapFromGlobal(QCursor.pos())
        self.copy_notice.move(self.width()-self.copy_notice.width()-20,self.height()-self.copy_notice.height()-20)
        self.copy_notice.raise_(); self.copy_notice.show(); self.copy_timer.start(700)
    def copy_cell(self,table,row,col,money_col):
        if col==money_col:
            item=table.item(row,col)
            if item:self.copy_money(item.text())
    def build_sat(self):
        self.sat_result=None
        self.sat_context=None
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(24,20,24,20); self.stack.addWidget(page)
        self.sat_page=page
        heading=QLabel('NF-C SAT SEF — Comércio'); heading.setObjectName('heading'); layout.addWidget(heading)
        from sat_batch import previous_competence
        prev_year,prev_month=previous_competence()
        self.sat_companies = QComboBox()
        self.sat_companies.addItem('Selecionar empresa de comércio…', '')
        self.sat_companies.activated.connect(lambda _: self.sat_cnpj.setText(self.sat_companies.currentData()))
        layout.addWidget(self.sat_companies)
        form=QHBoxLayout(); self.sat_cnpj=QLineEdit(); self.sat_cnpj.setPlaceholderText('CNPJ'); form.addWidget(self.sat_cnpj)
        self.sat_month=QSpinBox(); self.sat_month.setRange(1,12); self.sat_month.setValue(prev_month); form.addWidget(self.sat_month)
        self.sat_year=QSpinBox(); self.sat_year.setRange(2006,2100); self.sat_year.setValue(prev_year); form.addWidget(self.sat_year); layout.addLayout(form)
        self.sat_status=QLabel('Distribuição com atraso mínimo de 24 horas. A competência padrão é o mês anterior.'); self.sat_status.setWordWrap(True); layout.addWidget(self.sat_status)
        self.sat_go=QPushButton('Consultar notas'); self.sat_go.setObjectName('primary'); self.sat_go.clicked.connect(lambda:self.start_sat(True))
        self.sat_local=QPushButton('Consultar cache'); self.sat_local.clicked.connect(lambda:self.start_sat(False)); self.sat_download=QPushButton('Baixar XMLs'); self.sat_download.setEnabled(False); self.sat_download.clicked.connect(self.download_sat)
        self.sat_batch_go=QPushButton('Consultar cadastro em lote'); self.sat_batch_go.clicked.connect(self.start_sat_batch)
        self.sat_batch_cancel=QPushButton('Cancelar lote'); self.sat_batch_cancel.setEnabled(False); self.sat_batch_cancel.clicked.connect(self.cancel_sat_batch)
        xp_ui.page_header(layout,heading,self.sat_go,self.sat_local,self.sat_download,self.sat_batch_go,self.sat_batch_cancel)
        self.sat_progress=xp_ui.Progress(); self.sat_progress.hide(); layout.addWidget(self.sat_progress)
        self.sat_batch_table=QTableWidget(0,6); self.sat_batch_table.setHorizontalHeaderLabels(['CNPJ','Empresa','Situação','Notas','Vendas SAT-SC','Cache']); self.sat_batch_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch); self.sat_batch_table.setShowGrid(False); self.sat_batch_table.setAlternatingRowColors(True); self.sat_batch_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.sat_batch_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.sat_batch_table.verticalHeader().hide(); self.sat_batch_table.setMaximumHeight(180); layout.addWidget(self.sat_batch_table)
        self.sat_batch_indices={}; self.sat_control=None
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
        if self.busy or self.update_busy or not self.das_button.isEnabled():return
        cfg=self.get_config(); cnpj=re.sub(r'[./\s-]','',self.sat_cnpj.text()).upper()
        if online and self.profiles_ccp.get(cnpj,{}).get('manual'):
            self.sat_status.setText('FATURAMENTO INFORMADO · use Editar receita na Conferência de DAS.')
            return
        if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',cnpj) or (online and (not cfg.get('cert') or not cfg.get('password'))):
            QMessageBox.warning(self,'SAT','Informe CNPJ e configure certificado e senha.'); return
        period=f'{self.sat_year.value():04d}-{self.sat_month.value():02d}'
        self.sat_result=None; self.sat_export_confirmed=False; self.sat_context=(cnpj,period); self.sat_download.setEnabled(False)
        self.busy=True; self.sat_go.setEnabled(False); self.sat_local.setEnabled(False); self.sat_batch_go.setEnabled(False); self.sat_progress.setRange(0,0); self.sat_progress.show(); self.sat_status.setText('Processando…')
        for table in self.sat_tables.values():table.setRowCount(0)
        for metrics in self.sat_metrics.values():
            for val in metrics:val.setText('—')
        def worker():
            try:self.q.put(('sat_done',True,sync(self.base,cfg['cert'],cfg['password'],cnpj,period,online)))
            except Exception as exc:self.q.put(('sat_done',False,str(exc) if isinstance(exc,RuntimeError) and str(exc).startswith('Certificado A1:') else type(exc).__name__))
            finally:cfg['password']=''
        threading.Thread(target=worker,daemon=True).start()
    def start_sat_batch(self):
        if self.busy or self.update_busy or not self.das_button.isEnabled():return
        from sat_batch import registered_companies, period_key, execute as run_sat_batch
        cfg=self.get_config()
        if not cfg.get('cert') or not cfg.get('password') or not Path(cfg['cert']).is_file():
            QMessageBox.warning(self,'SAT','Configure certificado e senha.'); return
        try:
            if not self.reload_portfolio():
                raise ValueError(self.shared_error)
            companies = ([c for c,p in self.profiles_ccp.items() if 'SAT' in commerce.route(p)]
                         if self.shared_path else registered_companies(self.registry_path))
        except Exception as exc:
            QMessageBox.warning(self,'SAT',str(exc) if isinstance(exc,ValueError) else 'Cadastro de empresas indisponível.'); return
        if not companies:
            QMessageBox.warning(self,'SAT','Nenhuma empresa com CNPJ vinculado no cadastro.'); return
        period=period_key(self.sat_year.value(),self.sat_month.value())
        if QMessageBox.question(self,'SAT em lote',f'Consultar SAT-SC de {len(companies)} empresa(s) na competência {period}?')!=QMessageBox.StandardButton.Yes:return
        self.sat_control=Control(); self.busy=True; self.sat_go.setEnabled(False); self.sat_local.setEnabled(False); self.sat_batch_go.setEnabled(False); self.sat_batch_cancel.setEnabled(True); self.sat_download.setEnabled(False)
        self.sat_progress.setRange(0,len(companies)); self.sat_progress.setValue(0); self.sat_progress.show(); self.sat_status.setText('Consultando SAT-SC em lote… '+period)
        self.sat_batch_table.setRowCount(0); self.sat_batch_indices.clear()
        for cnpj in companies:self.sat_batch_update(cnpj,'Aguardando',None,0)
        def worker():
            try:
                pending,_=run_sat_batch(self.base,cfg['cert'],cfg['password'],companies,period,self.sat_control,self.q.put,online=True)
                self.q.put(('sat_batch_done',pending,period))
            except Exception as exc:
                self.q.put(('sat_batch_done',[True],period))
                self.q.put('Falha técnica: lote SAT '+type(exc).__name__)
            finally:cfg['password']=''
        threading.Thread(target=worker,daemon=True).start()
    def cancel_sat_batch(self):
        if self.sat_control:self.sat_control.cancel(); self.sat_status.setText('Cancelando lote SAT após a empresa atual…')
    def sat_batch_update(self,cnpj,status,result,done):
        row=self.sat_batch_indices.get(cnpj)
        if row is None:
            row=self.sat_batch_table.rowCount(); self.sat_batch_table.insertRow(row); self.sat_batch_indices[cnpj]=row
        notes=str(len(result['rows'])) if result else '—'
        sales=money(result['sales']) if result and result.get('complete') else ('—' if not result or result.get('sales') is None else money(result['sales'])+' (parcial)')
        cache='Confirmado' if result and result.get('complete') else ('Parcial' if result else '—')
        company = self.profiles_ccp.get(cnpj,{}).get('nome','—')
        for i,val in enumerate((cnpj,company,status,notes,sales,cache)):
            item=QTableWidgetItem(val)
            if i>=2:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            self.sat_batch_table.setItem(row,i,item)
        self.sat_progress.setValue(done)
    def sat_batch_done(self,pending,period):
        self.busy=False; self.sat_control=None; self.sat_go.setEnabled(True); self.sat_local.setEnabled(True); self.sat_batch_go.setEnabled(True); self.sat_batch_cancel.setEnabled(False); self.sat_progress.hide()
        self.sat_status.setText(f'Lote SAT encerrado — {period} — {len(pending)} pendência(s). Cache local atualizado por empresa.'); self.style_sat_status(); self.record('Aplicativo: lote SAT encerrado')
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
            folders=self.get_config()["folders"]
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
        slate.navigate(self,i)
    def _schedule_cert_status_refresh(self,*_):
        self._cert_status_timer.start()
    def _flush_cert_status_refresh(self,*_):
        self._cert_status_timer.stop(); self.update_status()
    def _remember_session_password(self,*_):
        password=self.fields['password'].text()
        if password:self.session_passwords[self.active_profile]=password
        else:self.session_passwords.pop(self.active_profile,None)
        self._schedule_cert_status_refresh()
    def _profile_cert_path(self,name):
        if name==self.active_profile:return self.fields['cert'].text()
        return self.profiles.get(name,{}).get('cert','')
    def _profile_password_for_status(self,name):
        profile=self.profiles.get(name,{})
        session=self.fields['password'].text() if name==self.active_profile else self.session_passwords.get(name,'')
        stored=''
        if not session and profile.get('remember_password'):
            stored=credentials.profile_password_or_empty(name,profile)
        return certificate.available_password(session,stored,bool(profile.get('remember_password')))
    def _profile_validity_lines(self):
        names=list(certificate.WATCHED_PROFILES)
        if self.active_profile not in names:names.append(self.active_profile)
        lines=[]; statuses={}
        for name in names:
            status=certificate.status_for_certificate(self._profile_cert_path(name),self._profile_password_for_status(name))
            statuses[name]=status
            lines.append(certificate.format_profile_status(name,status))
            level=status.get('level')
            label=certificate.warning_level_label(level)
            key=(name,level)
            if label and key not in self._cert_alerts:
                self._cert_alerts.add(key)
                self.record('Aplicativo: certificado '+name+' '+label)
        return lines, statuses
    def update_status(self,*_):
        lines, _statuses=self._profile_validity_lines()
        active='selecionado' if Path(self.fields['cert'].text()).is_file() else 'não configurado'
        text='Procurador: '+self.active_profile+'\nCertificado A1: '+active+'\n'+'\n'.join(lines)
        self.certstatus.setText(text)
        if hasattr(self,'cert_validity'):self.cert_validity.setText('\n'.join(lines))
        self.envlabel.setText('Ambiente: '+self.env.currentText())
        if hasattr(self,'xp_bar'):self.xp_bar.update_status(self)
        if hasattr(self,'overview_hint') and self.stack.currentIndex()==8:
            self.overview_hint.setText('Cadastro geral e conferência atual   ·   '+self.das_month.currentText()+'/'+str(self.das_year.value())+'   ·   '+self.certstatus.text().replace('\n','   ·   '))
    def choose(self,k):
        p=QFileDialog.getOpenFileName(self,'Certificado','','Certificado (*.pfx *.p12)')[0] if k=='cert' else QFileDialog.getExistingDirectory(self,'Pasta de destino')
        if p:
            if k=='cert' and os.path.normcase(os.path.abspath(p))!=os.path.normcase(os.path.abspath(self.fields[k].text())):self.fields['password'].clear()
            self.fields[k].setText(p)
            if k=='cert':self._flush_cert_status_refresh()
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
        current=self.fields['password'].text()
        if current:self.session_passwords[self.active_profile]=current
        self.fields['password'].blockSignals(True); self.fields['cert'].blockSignals(True)
        self.active_profile=name; self.fields['password'].clear(); self.fields['cert'].setText(profile.get('cert','')); self.fields['password'].setText(pw or self.session_passwords.get(name,''))
        self.fields['password'].blockSignals(False); self.fields['cert'].blockSignals(False)
        if self.fields['password'].text():self.session_passwords[name]=self.fields['password'].text()
        self.remcert.setChecked(bool(profile.get('cert'))); self.rempw.setChecked(bool(profile.get('remember_password'))); self._flush_cert_status_refresh()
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
            settings=credentials.load(self.settings); settings.update(profiles=self.profiles,cnpj=self.fields['cnpj'].text(),out=self.fields['out'].text(),env=self.env.currentText()); credentials.save_profile(self.settings,settings,self.active_profile,cert if self.remcert.isChecked() else '',pw,self.rempw.isChecked()); self.profiles=credentials.profiles(settings); credentials.clear_password_cache(); certificate.clear_status_cache(); self.record('Aplicativo: configurações salvas'); self._flush_cert_status_refresh(); return True
        except Exception: self.record('Falha técnica: armazenamento de credenciais'); QMessageBox.warning(self,'Configurações','Confira certificado, senha e credenciais do Windows.'); return False
    def remove(self):
        if self.busy or self.update_busy:return
        if QMessageBox.question(self,'Credenciais','Remover somente as credenciais de '+self.active_profile+'?')!=QMessageBox.StandardButton.Yes:return
        try:
            s=credentials.load(self.settings); s['profiles']=self.profiles; credentials.save_profile(self.settings,s,self.active_profile,'','',False); self.profiles=credentials.profiles(s); self.session_passwords.pop(self.active_profile,None); credentials.clear_password_cache(); certificate.clear_status_cache(); self.fields['cert'].clear(); self.fields['password'].clear(); self.remcert.setChecked(False); self.rempw.setChecked(False); self.record('Aplicativo: credenciais removidas'); self._flush_cert_status_refresh()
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
        msg=str(msg); allowed=('Consultando NSU ','HTTP ','Nota processada: NSU ','Consulta interrompida','Sem avanço','Fim da distribuição','Consulta incompleta','Início','Duração','Falha técnica','Aplicativo','Contagens','Monitor ocupado')
        if msg.startswith(('Falha NSU','Falha de classificação')):msg=msg.split(':',1)[0]+' — detalhes omitidos'
        elif not msg.startswith(allowed):msg='Resposta da API: '+(', '.join(sorted(set(re.findall(r'\bE\d{4,6}\b',msg)))) or 'detalhes omitidos')
        line=datetime.now().isoformat(timespec='seconds')+' | '+msg; self.log.appendPlainText(line)
        try:
            with self.logfile.open('a',encoding='utf-8') as f:f.write(line+'\n')
        except OSError:pass
    def get_config(self):
        cfg={k:(w.currentText() if isinstance(w,QComboBox) else str(w.value()) if isinstance(w,QSpinBox) else w.text()) for k,w in self.fields.items()}; cfg.update(env=self.env.currentText(),format='XML' if self.operation.currentIndex()==1 else 'CONSULTA')
        cfg['folders']=commerce.names(self.profiles_ccp)
        cfg['folders'].update(registry.folder_map(registry.load(self.registry_path)))
        return cfg
    def start(self):
        if self.busy or self.update_busy:return
        cfg=self.get_config()
        if self.profiles_ccp.get(re.sub(r'\D','',cfg['cnpj']),{}).get('manual'):
            QMessageBox.information(self,'Faturamento informado','Use Editar receita na Conferência de DAS.')
            return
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
    def refresh_queries(self):
        try:
            data=invoices.read(self.base)
            count=len(invoices.pending(data)) if data else 0
            msg=(f"Consultas salvas · {data['month']}/{data['year']} · {data['profile']} · {data['env']} · "
                 f"{data['format']} · {count} de {len(data['companies'])} pendentes") if count else ''
            self.saved_batch.setToolTip(data['out'] if data else '')
        except Exception:
            msg='Fila ilegível. Verifique o backup antes de descartar.'
            count=0
        self.saved_batch.setText(msg)
        self.saved_batch.setVisible(bool(msg))
        self.resume_batch_button.setVisible(bool(count and not self.failed))
        self.discard_batch_button.setVisible(bool(msg))
        if hasattr(self,'batch_table') and not self.busy:
            self.restore_batch_grid()

    def discard_queries(self):
        if self.busy or self.update_busy:return
        if QMessageBox.question(self,'Descartar consultas','Remover a fila salva de NFS-e? Os XMLs e o histórico serão preservados.',
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        try:(self.base/invoices.FILE).unlink(missing_ok=True)
        except OSError:
            QMessageBox.warning(self,'Consulta','Não foi possível remover a fila.')
            return
        self.failed=[]
        self.retry.setEnabled(False)
        self.refresh_queries()

    def start_batch(self,retry):
        if self.busy or self.update_busy or not self.das_button.isEnabled():return
        try:
            if not self.reload_portfolio():
                raise ValueError(self.shared_error)
            cfg=self.get_config()
            data=invoices.read(self.base)
            if retry:
                if not data:raise ValueError('Sem fila salva.')
                cfg.update({k:data[k] for k in ('month','year','format')})
                companies=invoices.check(data,cfg,self.active_profile)
            else:
                if data and invoices.pending(data):
                    raise ValueError('Retome as consultas pendentes ou descarte a fila antes de iniciar outra.')
                companies=parse_companies(self.batch_input.toPlainText())
                cfg.update(month=self.batch_month.currentText(),year=str(self.batch_year.value()),format='XML' if self.batch_operation.currentIndex()==1 else 'CONSULTA')
            routes = {c: commerce.route(self.profiles_ccp.get(c)) for c in companies}
            if self.shared_path and any(c not in self.profiles_ccp for c in companies):
                raise ValueError('Há CNPJ sem atividade no cadastro CCP. Confira a lista.')
            if retry and any(data.get('routes',{}).get(c,'NFS-e') != routes[c] for c in companies):
                raise ValueError('Atividade alterada. Confira e recrie a fila.')
            if cfg['env'] != 'Produção' and any('SAT' in mode for mode in routes.values()):
                raise ValueError('Selecione Produção para consultar o SAT-SEF.')
            skipped = [c for c in companies if routes[c]=='Manual']
            companies = [c for c in companies if c not in skipped]
            if skipped and not companies:
                self.batch_table.setRowCount(0)
                self.batch_results.clear()
                self.batch_indices.clear()
                for c in skipped:
                    self.batch_update(c,'Faturamento informado',None,0)
                self.batch_status.setText('Faturamento informado · lance a receita na Conferência de DAS.')
                return
            if not companies or not Path(cfg['cert']).is_file() or not cfg['password']:raise ValueError('Confira CNPJs e certificado.')
            if cfg['format']=='XML':
                if cfg['env']!='Produção':raise ValueError('Exportação de testes desabilitada.')
                for c in companies:registry.target(cfg['out'],c,cfg['folders'])
            if retry:
                message=(f"Consultar {len(companies)} pendência(s) de {data['month']}/{data['year']} "
                         f"em {data['env']} com {data['profile']}?\n{data['format']} {data['out']}\n"
                         +', '.join(companies[:4])+('…' if len(companies)>4 else ''))
                if QMessageBox.question(self,'Retomar consultas',message,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                        QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
            else:
                data=invoices.plan(cfg,companies,self.active_profile)
                data["routes"] = routes
                invoices.save(self.base,data)
                self.batch_indices.clear()
                self.batch_results.clear()
                self.batch_table.setRowCount(0)
                self.refresh_batch_total()
        except Exception as exc:
            QMessageBox.warning(self,'Consulta em lote',str(exc) if type(exc) is ValueError else 'Confira a fila, as pastas e o cadastro das empresas.')
            return
        self.saved_batch.hide()
        self.resume_batch_button.hide()
        self.discard_batch_button.hide()
        self.batch_month.setCurrentText(cfg['month']); self.batch_year.setValue(int(cfg['year'])); self.batch_operation.setCurrentIndex(int(cfg['format']=='XML'))
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(False)
        self.batch_run_label=f"{cfg['month']}/{cfg['year']} — {self.batch_operation.currentText()}"
        cfg['nsu']='0'; self.failed=[]; self.control=Control(); self.busy=True
        self.go.setEnabled(False); self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.pause.setEnabled(True); self.stop.setEnabled(True); self.pause.setText('Pausar')
        self.batch_progress.setRange(0,len(companies)); self.batch_progress.setValue(0); self.batch_status.setText('Processando… '+self.batch_run_label)
        for c in skipped:self.batch_update(c,'Faturamento informado',None,0)
        for c in companies:self.batch_update(c,'Aguardando',None,0)
        def worker():
            def query(config,*args):
                cnpj=config['cnpj']
                try:
                    result=commerce.query(self.base,config,self.profiles_ccp.get(cnpj),run,args)
                except Cancelled:
                    try:invoices.record_outcome(self.base,data,cnpj,'Cancelada / pendente')
                    except Exception:
                        self.q.put('Falha técnica: gravação da fila de consultas. Confira o destino e o espaço livre.')
                    raise
                except Exception as exc:
                    try:invoices.record_outcome(self.base,data,cnpj,'Falha — diagnóstico',error=type(exc).__name__)
                    except Exception:
                        self.q.put('Falha técnica: gravação da fila de consultas. Confira o destino e o espaço livre.')
                    raise
                if result['complete']:
                    try:invoices.complete(self.base,data,cnpj,result)
                    except Exception:
                        self.control.cancel()
                        self.q.put('Falha técnica: gravação da fila de consultas. Confira o destino e o espaço livre.')
                        raise
                try:invoices.record_outcome(self.base,data,cnpj,fiscal_status(result),result=result)
                except Exception:
                    self.control.cancel()
                    self.q.put('Falha técnica: gravação da fila de consultas. Confira o destino e o espaço livre.')
                    raise
                return result
            try:pending=execute(cfg,companies,self.control,self.q.put,query)
            except Exception:
                pending=invoices.pending(data)
                self.q.put('Falha técnica: lote interrompido. Confira a fila salva.')
            finally:cfg['password']=''
            self.q.put(('batch_done',pending))
        threading.Thread(target=worker,daemon=True).start()
    def batch_update(self,cnpj,status,result,done):
        row=self.batch_indices.get(cnpj)
        if row is None:
            row=self.batch_table.rowCount()
            self.batch_table.insertRow(row)
            self.batch_indices[cnpj]=row
        evidence = result.get('service',result) if result else None
        if evidence:self.batch_results[cnpj]=evidence
        else:self.batch_results.pop(cnpj,None)
        profile = self.profiles_ccp.get(cnpj)
        if result and 'sat' in result:
            self.sat_batch_update(cnpj, 'SAT confirmado' if result['sat']['complete'] else 'SAT parcial', result['sat'],done)
        conclusive=bool(result and result.get('complete') is True)
        vals=[cnpj,(result['company'] or 'Razão social indisponível') if result else 'Aguardando identificação',status,
              str(len(result['rows'])) if conclusive else '—',
              str(result['imported']) if conclusive else '—',
              money(result['totals']['NORMAL']) if conclusive else '—']
        if profile:
            vals[1] = commerce.label(profile)
        for i,val in enumerate(vals):
            item=QTableWidgetItem(val)
            if i>=3:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            self.batch_table.setItem(row,i,item)
        self.batch_progress.setValue(done)
        for i in range(6):
            item=self.batch_table.item(row,i); item.setToolTip(item.text())
        self.refresh_batch_total()
    def _batch_row_values(self,cnpj,company,status,notes,imported,normal):
        if cnpj in self.profiles_ccp:
            company = commerce.label(self.profiles_ccp[cnpj])
        return [cnpj, company or 'Razão social indisponível', status,
                '—' if notes is None else str(notes),
                '—' if imported is None else str(imported),
                '—' if normal is None else money(normal)]
    def _fill_batch_row(self,cnpj,vals,done=None):
        row=self.batch_indices.get(cnpj)
        if row is None:
            row=self.batch_table.rowCount()
            self.batch_table.insertRow(row)
            self.batch_indices[cnpj]=row
        for i,val in enumerate(vals):
            item=QTableWidgetItem(val)
            if i>=3:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            self.batch_table.setItem(row,i,item)
        if done is not None:self.batch_progress.setValue(done)
        for i in range(6):
            item=self.batch_table.item(row,i); item.setToolTip(item.text())
        self.refresh_batch_total()
    def refresh_batch_total(self):
        """Visible lote total uses only conclusive company rows; incomplete amounts stay out."""
        if not hasattr(self,'batch_total') or not hasattr(self,'batch_table'):return
        total=Decimal(0); conclusive=0; excluded=0
        for row in range(self.batch_table.rowCount()):
            status=self.batch_table.item(row,2).text() if self.batch_table.item(row,2) else ''
            raw=self.batch_table.item(row,5).text() if self.batch_table.item(row,5) else ''
            amount=None
            if raw not in ('','—','-'):
                try:amount=Decimal(raw.replace('R$','').strip().replace('.','').replace(',','.'))
                except Exception:amount=None
            if amount is not None and status in ('Sem notas localizadas','Consulta concluída','Concluída — notas a conferir'):
                total+=amount; conclusive+=1
            else:
                excluded+=1
        if not self.batch_table.rowCount():
            text='Total conclusivo: —'
        else:
            text=f'Total conclusivo: {money(total)} · {conclusive} conclusiva(s)'
            if excluded:text+=f' · {excluded} parcial/erro/pendente fora da soma'
        if self.batch_total.text()!=text:self.batch_total.setText(text)
    def restore_batch_grid(self):
        if self.busy or not hasattr(self,'batch_table'):return
        try:data=invoices.read(self.base)
        except Exception:return
        if not data:return
        period=f"{data['month']}/{data['year']}"
        results=data.get('results') or {}
        stats={}
        db=None
        try:
            db=journal.connect(max_wait=journal.UI_MAX_WAIT)
            for key,name,normal,issued in db.execute('SELECT key,name,normal,issued FROM stats_nfse'):
                stats[key]=dict(name=name,normal=normal,issued=issued)
        except Exception:
            stats={}
        finally:
            if db is not None:db.close()
        if not getattr(self,'batch_run_label',None):
            op=self.batch_operation.itemText(int(data['format']=='XML'))
            self.batch_run_label=f"{data['month']}/{data['year']} — {op}"
        done=set(data['done'])
        for cnpj in data['companies']:
            rec=results.get(cnpj)
            if rec:
                status=rec['status']
                if cnpj not in done and 'Sem notas' in status:
                    status='Falha — diagnóstico'
                notes=rec.get('notes'); imported=rec.get('imported')
                normal=rec.get('normal')
                try:normal=Decimal(str(normal)) if normal is not None else None
                except Exception:normal=None
                if status.startswith(('Falha','Erro','Cancelada','Pendente','Parcial')) or rec.get('complete') is not True:
                    notes=imported=normal=None
                self._fill_batch_row(cnpj,self._batch_row_values(cnpj,rec.get('company') or '',status,notes,imported,normal))
                continue
            snap=stats.get(cnpj+'|'+period) if data.get('routes',{}).get(cnpj,'NFS-e')=='NFS-e' else None
            if cnpj in done and snap is not None:
                issued=int(snap['issued'] or 0)
                status='Sem notas localizadas' if issued==0 else 'Consulta concluída'
                try:normal=Decimal(str(snap['normal']))
                except Exception:normal=Decimal(0)
                self._fill_batch_row(cnpj,self._batch_row_values(cnpj,snap.get('name') or '',status,issued,0,normal))
            elif cnpj in done:
                self._fill_batch_row(cnpj,self._batch_row_values(cnpj,'','Consulta concluída',None,None,None))
            else:
                self._fill_batch_row(cnpj,self._batch_row_values(cnpj,'','Pendente',None,None,None))
        self.batch_progress.setRange(0,max(1,len(data['companies'])))
        self.batch_progress.setValue(len(done))
        self.refresh_batch_total()
    def batch_done(self,pending):
        self.failed=pending
        self.busy=False; self.control=None
        self.refresh_queries()
        self.restore_batch_grid()
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(True)
        self.go.setEnabled(True); self.batch_go.setEnabled(True); self.retry.setEnabled(bool(pending)); self.pause.setEnabled(False); self.stop.setEnabled(False)
        label=getattr(self,'batch_run_label',None) or 'lote'
        self.batch_status.setText(f'Lote encerrado — {label} — {len(pending)} pendência(s)')
    def toggle_pause(self):
        if self.control:
            paused=self.control.toggle(); self.pause.setText('Continuar' if paused else 'Pausar'); self.batch_status.setText('Pausa solicitada' if paused else 'Processando…')
    def cancel_batch(self):
        if self.control:self.control.cancel(); self.batch_status.setText('Cancelando após a requisição atual…')
    def show_batch_result(self,row,col):
        if self.busy:return
        cnpj=self.batch_table.item(row,0).text()
        if commerce.route(self.profiles_ccp.get(cnpj))=='SAT':
            self.sat_cnpj.setText(cnpj)
            self.sat_month.setValue(int(self.batch_month.currentText()))
            self.sat_year.setValue(self.batch_year.value())
            self.navigate(self.stack.indexOf(self.sat_page))
            self.start_sat(False)
            return
        r=self.batch_results.get(cnpj)
        if r:self.operation.setCurrentIndex(int(r.get('download',False))); self.result=r; self.fields['cnpj'].setText(r['cnpj']); self.fields['month'].setCurrentText(f"{r['month']:02d}"); self.fields['year'].setValue(r['year']); self.render(); self.navigate(0)
    def poll(self):
        while not self.q.empty():
            m=self.q.get()
            if isinstance(m,tuple):
                if m[0]=='sat_batch':
                    self.sat_batch_update(*m[1:])
                elif m[0]=='sat_batch_done':
                    self.sat_batch_done(*m[1:])
                elif m[0]=='sat_done':
                    self.busy=False; self.sat_go.setEnabled(True); self.sat_local.setEnabled(True); self.sat_batch_go.setEnabled(True); self.sat_progress.hide()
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
                                    if st=='CANCELADA':item.setBackground(QColor('#492b35' if xp_style.is_dark(self.theme.currentText()) else '#fde8e8'))
                                    if j==5:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                                    table.setItem(i,j,item)
                                button=QPushButton(); button.setIcon(self.pdf_icon(xp_style.is_dark(self.theme.currentText()))); button.setIconSize(QSize(24,24)); button.setToolTip('Copiar chave e abrir consulta NF-e SEF/SC'); button.setEnabled(bool(re.fullmatch(r'[0-9]{44}',r[1]))); button.clicked.connect(lambda checked=False,k=r[1]:self.open_sat_pdf(k)); table.setCellWidget(i,7,button)
                    else:msg='Falha SAT: '+m[2]+' | Consulte o cache; não repita imediatamente.'
                    self.sat_status.setText(msg); self.style_sat_status(); self.record('Aplicativo: SAT '+msg if '9999' in msg else 'SAT: '+msg)
                elif m[0]=='sat_export':
                    self.busy=False; self.sat_download.setEnabled(getattr(self,'sat_export_confirmed',False) and any(st=='Recebida' for _,st in (self.sat_result or []))); self.sat_progress.hide()
                    if m[1]:QMessageBox.information(self,'SAT',f'{m[2]} XMLs disponíveis na pasta de destino.')
                    else:QMessageBox.warning(self,'SAT','Exportação interrompida: '+m[2]+'. Arquivos existentes preservados; confira a pasta.')
                elif m[0]=='backup_end':
                    self.backup_running=False
                    if not m[1]:
                        self.record('Falha técnica: backup diário. Confira o espaço disponível e a integridade dos dados.')
                        self.statusBar().showMessage('Backup diário falhou. Confira Configurações → Backups e recuperação.',30000)
                        self.daily_timer.setInterval(300000)
                elif m[0]=='update_check':self.on_update_check(m[1],m[2])
                elif m[0]=='update_error':
                    self.update_busy=False; self.update_button.setEnabled(True); self.check_now.setEnabled(True); self.update_progress.hide(); self.statusBar().clearMessage(); self.record('Falha técnica: atualização | '+m[2].split(':',1)[0])
                    if not m[1]:QMessageBox.warning(self,'Atualizações','Não foi possível consultar ou baixar a atualização. Tipo: '+m[2].split(':',1)[0]+'. Use Versões anteriores para instalação manual.')
                elif m[0]=='update_progress':
                    done,total=m[1:]; self.update_progress.setRange(0,100 if total else 0); self.update_progress.setValue(min(100,int(done*100/total)) if total else 0)
                elif m[0]=='update_ready':self.on_update_ready(*m[1:])
                elif m[0]=='batch':self.batch_update(*m[1:])
                elif m[0]=='batch_done':self.batch_done(m[1])
                elif m[0]=='report':self.result=m[1]; self.render()
                elif m[0]=='done':
                    self.busy=False; self.batch_go.setEnabled(True); self.retry.setEnabled(bool(self.failed)); self.go.setEnabled(True); self.progress.setRange(0,1); self.progress.setValue(int(bool(m[1] and self.result and self.result['complete'])))
                    if not m[1]:self.set_fiscal_status('Falha na consulta'); self.summary.setText('Falha na consulta — consulte Diagnóstico.')
            else:self.record(m)
    def style_sat_status(self):
        msg=self.sat_status.text()
        color='#fbbf24' if xp_style.is_dark(self.theme.currentText()) else '#92400e'
        self.sat_status.setStyleSheet('font-weight:600;color:'+color+';' if 'CACHE' in msg or 'Falha' in msg else '')
    def set_fiscal_status(self,status):
        dark=xp_style.is_dark(self.theme.currentText())
        color=('#fbbf24' if dark else '#92400e') if ('Parcial' in status or 'conferir' in status) else ('#fca5a5' if dark else '#991b1b') if 'Falha' in status else ('#86efac' if dark else '#075521') if status=='Consulta concluída' else ('#93b9ed' if dark else '#315B91')
        self.fiscal_indicator.setText('● '+status)
        self.fiscal_indicator.setStyleSheet('font-weight:600;color:'+color+';')
    def render(self,*_):
        self.table.setRowCount(0); r=self.result
        if not r:
            for w in self.metrics:w.setText('—')
            return
        self.set_fiscal_status(fiscal_status(r)); rows=r['rows']; dark=xp_style.is_dark(self.theme.currentText()); idx=self.filter.currentIndex(); statuses={1:'NORMAL',2:'CANCELADA',4:'SUBSTITUIDA',5:'DEVOLUCAO',6:'ESTORNO',7:'A CONFERIR'}
        selected=[n for n in rows if idx==0 or (idx==3 and n.get('retentions')) or n['classification']==statuses.get(idx)]
        self.table.setRowCount(len(selected))
        for i,n in enumerate(selected):
            ret=n.get('retentions',[]); st=n['classification']; vals=[n['number'],n['date'],n['taker'],st,money(n['amount']),', '.join(ret) or 'Não identificadas']
            kind='cancelled' if st=='CANCELADA' else 'retained' if ret or n.get('iss_retention')=='SIM' else None
            shade=slate.tint_colors(kind,dark)[1] if kind else None
            for j,val in enumerate(vals):
                item=QTableWidgetItem(str(val)); item.setToolTip(str(val));
                if kind:
                    item.setData(Qt.ItemDataRole.UserRole,kind); slate.tint(item,dark)
                if j==3 and not kind:item.setForeground(QColor(('#86efac' if dark else '#075521') if st=='NORMAL' else ('#fca5a5' if dark else '#991b1b')))
                if j==4:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i,j,item)
            key=str(n.get('key',''))
            button=QPushButton(); button.setIcon(self.pdf_icon(dark)); button.setIconSize(QSize(24,24)); button.setFixedSize(36,32); button.setAccessibleName('Ver PDF da nota '+str(n['number'])); button.setEnabled(bool(re.fullmatch(r'[0-9]{50}',key)))
            pdf_item=QTableWidgetItem(); pdf_item.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsSelectable); 
            if kind:
                pdf_item.setData(Qt.ItemDataRole.UserRole,kind); slate.tint(pdf_item,dark)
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
        size=int(self.size.currentText())
        slate.apply(self,size)
        dark=xp_style.is_dark(self.theme.currentText())
        if getattr(self,'_last_dark',None)!=dark:
            self.update_sat_colors(dark)
            self._last_dark=dark
        if not self.result and self.fiscal_indicator.text().startswith('● '):
            self.set_fiscal_status(self.fiscal_indicator.text()[2:])
        self.progress.update(); self.batch_progress.update(); self.render()
        self.search_notes()
        try:self.appearance.write_text(json.dumps(dict(theme=self.theme.currentText(),size=size,channel=self.update_channel.currentText(),density=self.density.currentText())),encoding='utf-8')
        except OSError:pass
    def update_sat_colors(self,dark):
        pdf=self.pdf_icon(dark)
        for grid in self.sat_tables.values():
            for row in range(grid.rowCount()):
                status=grid.item(row,4)
                if status and status.text()=='CANCELADA':
                    for col in range(7):
                        grid.item(row,col).setBackground(QColor('#492b35' if dark else '#fde8e8'))
                button=grid.cellWidget(row,7)
                if button:button.setIcon(pdf)
        self.style_sat_status()
    def closeEvent(self,e):
        if self.busy or getattr(self,'reinf_busy',False) or self.archiving() or not self.das_button.isEnabled():
            QMessageBox.information(self,'Consulta','Aguarde a conclusão da consulta ou da gravação dos documentos.')
            e.ignore()
        else:
            import bridge_job as jobs
            if jobs.active() or self.lot_pending():
                if QMessageBox.question(self,'Envio em andamento',
                    'Encerrar a automação e fechar? Uma transmissão iniciada pode ter ocorrido. Confira o e-CAC antes de repetir.',
                    QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
                    e.ignore()
                    return
                jobs.cancel()
            if backup_ui.alive(self):
                choice=backup_ui.confirm_close(self)
                if choice=='stay':
                    e.ignore()
                    return
                if choice=='cancel':
                    backup_ui.request_cancel(self)
                    joined=backup_ui.join_backup(self, backup_ui.CANCEL_WAIT)
                else:
                    joined=backup_ui.join_backup(self, backup_ui.CLOSE_WAIT)
                    if not joined:
                        e.ignore()
                        return
                if not joined or backup_ui.alive(self):
                    QMessageBox.warning(self,'Backup em andamento',
                        backup_ui.unfinished_message(self, joined and not backup_ui.alive(self)))
                elif choice=='cancel':
                    QMessageBox.warning(self,'Backup em andamento',
                        backup_ui.unfinished_message(self, True))
            self.backup_running=False
            if hasattr(self,'stop_pgdas_clock'):
                self.stop_pgdas_clock()
            # close() can leave the window alive until Qt processes deferred deletion.
            # Stop polling and pending batch advances before releasing the profile.
            QApplication.instance().removeEventFilter(self)
            self.slide.stop()
            for timer in self.findChildren(QTimer):
                timer.stop()
            # The history reader uses only SQLite and the queue. Let it close
            # monitor.sqlite3 before Windows releases this profile on exit.
            if self.history_reader is not None and self.history_reader.is_alive():
                self.history_reader.join(timeout=3.5)
            self.homologacao.shutdown()
            e.accept()
if __name__=='__main__':
    app=QApplication(sys.argv); app.setStyle('Fusion')
    icon_path=Path(sys.executable).resolve().parent/'icons'/'ccp-fiscal-brand-v3.ico'
    if not icon_path.is_file():icon_path=Path(__file__).resolve().with_name('ccp.ico')
    app.setWindowIcon(QIcon(str(icon_path)))
    base=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'; base.mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(base/'app.lock')); lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        QMessageBox.information(None,'CCP Fiscal','O aplicativo já está aberto.'); sys.exit(0)
    w=Window(); w.setWindowIcon(app.windowIcon()); w.show()
    ready=os.environ.pop('CCP_READY','')
    if ready and Path(ready).parent==base and re.fullmatch(r'ready-[0-9a-f]{32}',Path(ready).name):
        QTimer.singleShot(250,lambda:Path(ready).write_text(APP_TAG,encoding='ascii'))
    sys.exit(app.exec())

