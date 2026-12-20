"""CCP Slate — presentation only. Never starts a fiscal job."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from queue import SimpleQueue, Empty
from threading import Thread
from PySide6.QtCore import Qt, QTimer, QSize, QByteArray, QVariantAnimation, QEasingCurve, QUrl
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPalette, QColor, QFont, QDesktopServices
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import *
import bridge_monitor as journal
from slate_icons import SVG

GROUPS = [
    ('', [(8,'Visão geral'),(12,'Estatísticas')]),
    ('Consultas', [(0,'NFS-e Nacional'),(4,'NF-C SAT SEF'),(3,'Consulta em lote')]),
    ('Apuração', [(13,'Fechamento mensal'),(14,'Inconsistências'),(6,'Conferência de DAS'),(7,'PGDAS-D Beta'),(9,'Histórico de envios')]),
    ('Gerenciamento', [(5,'Cadastro de empresas'),(10,'Documentos'),(2,'Diagnóstico')]),
    ('Sistema', [(1,'Configurações'),(11,'Atualizações')])]

def icon(index, color):
    raw=SVG[str(index)].replace('<svg ',f'<svg fill="{color}" ')
    canvas=QPixmap(48,48)
    canvas.fill(Qt.GlobalColor.transparent)
    painter=QPainter(canvas)
    QSvgRenderer(QByteArray(raw.encode())).render(painter)
    painter.end()
    return QIcon(canvas)

def navigation(w, layout):
    area=QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setFrameShape(QFrame.Shape.NoFrame)
    container=QWidget()
    area.setWidget(container)
    col=QVBoxLayout(container)
    col.setContentsMargins(0,0,0,0)
    col.setSpacing(3)
    layout.addWidget(area,1)
    w.groups=[]
    for title,entries in GROUPS:
        if title:
            label=QLabel(title.upper())
            label.setObjectName('category')
            col.addWidget(label)
            w.groups.append(label)
        for index,name in entries:
            b=QPushButton(name)
            b.setCheckable(True)
            b.setToolTip(name)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _,i=index:w.navigate(i))
            w.nav[index]=b
            w.nav_names[index]=name
            col.addWidget(b)
    col.addStretch()
    w.slide=QVariantAnimation(w)
    w.slide.setDuration(180)
    w.slide.setEasingCurve(QEasingCurve.Type.OutCubic)
    w.slide.valueChanged.connect(lambda x:w.sidebar.setFixedWidth(int(x)))

def tool(w, text, callback):
    b=QPushButton(text)
    b.clicked.connect(callback)
    return b

def mount(w, outer):
    column=QVBoxLayout()
    column.setSpacing(0)
    outer.addLayout(column,1)
    bar=QFrame()
    bar.setObjectName('top')
    line=QHBoxLayout(bar)
    line.setContentsMargins(20,8,20,8)
    w.breadcrumb=QLabel()
    line.addWidget(w.breadcrumb,1)
    w.quick=tool(w,'  Buscar   Ctrl+K',w.command_palette)
    w.compact=tool(w,'',lambda:w.density.setCurrentIndex(1-w.density.currentIndex()))
    w.night=tool(w,'',lambda:w.theme.setCurrentIndex(1-w.theme.currentIndex()))
    for b in (w.quick,w.compact,w.night):
        line.addWidget(b)
    column.addWidget(bar)
    viewport=QScrollArea()
    viewport.setWidgetResizable(True)
    viewport.setFrameShape(QFrame.Shape.NoFrame)
    viewport.setWidget(w.stack)

    w.view_scroll=viewport
    column.addWidget(viewport,1)
    # Keep the backing store opaque, including scroll areas and table headers.
    viewport.viewport().setAutoFillBackground(True)
    w.stack.setAutoFillBackground(True)
    w.stack.layout().setStackingMode(QStackedLayout.StackingMode.StackOne)

def page(w,title):
    widget=QWidget()
    w.stack.addWidget(widget)
    layout=QVBoxLayout(widget)
    layout.setContentsMargins(22,18,22,16)
    layout.setSpacing(12)
    label=QLabel(title)
    label.setObjectName('heading')
    layout.addWidget(label)
    return layout

def table(layout,headers,stretch):
    grid=QTableWidget(0,len(headers))
    grid.setHorizontalHeaderLabels(headers)
    grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    grid.verticalHeader().hide()
    grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    grid.horizontalHeader().setSectionResizeMode(stretch,QHeaderView.ResizeMode.Stretch)
    grid.horizontalHeader().setMinimumSectionSize(96)
    layout.addWidget(grid,1)
    return grid

def fill(grid,rows):
    grid.setRowCount(len(rows))
    for r,row in enumerate(rows):
        for c,text in enumerate(row):
            item=QTableWidgetItem(str(text))
            item.setToolTip(str(text))
            grid.setItem(r,c,item)

def build(w):
    layout=page(w,'Visão geral')
    w.overview_hint=QLabel()
    w.overview_hint.setWordWrap(True)
    layout.addWidget(w.overview_hint)
    cards=QHBoxLayout()
    w.stats=[]
    for name,i in [('Cadastradas',5),('Disponíveis',6),('Divergências',6),('Pendentes',6)]:
        card=Metric(name)
        card.clicked.connect(lambda _,n=i,k=name:jump(w,n,k))
        card.setObjectName('dasMetric')
        cards.addWidget(card,1)
        w.stats.append((card,name))
    layout.addLayout(cards)
    shortcuts=QHBoxLayout()
    for i in (0,3,6,7):
        b=tool(w,w.nav_names[i],lambda _,n=i:w.navigate(n))
        if i==6:b.setObjectName('primary')
        shortcuts.addWidget(b)
    shortcuts.addStretch()
    layout.addLayout(shortcuts)
    layout.addSpacing(6)
    layout.addWidget(QLabel('Atividade recente do Bridge'))
    w.recent=table(layout,['Data e hora','Etapa','Detalhes'],2)
    w.local_note=QLabel()
    w.local_note.setWordWrap(True)
    layout.addWidget(w.local_note)
    history=page(w,'Histórico de envios')
    history.addWidget(QLabel('Eventos do Bridge · até 500 registros locais'))
    w.history=table(history,['Data e hora','Etapa','Detalhes','Pacote'],2)
    docs=page(w,'Documentos')
    w.doc_hint=QLabel('Recibos PGDAS-D e guias DAS registrados no Desktop')
    w.doc_hint.setWordWrap(True)
    docs.addWidget(w.doc_hint)
    w.docs=table(docs,['Empresa','CNPJ','Competência','Recibo PGDAS','Guia DAS'],0)
    w.doc_data=[]
    w.docs.cellDoubleClicked.connect(lambda row,col:open_pdf(w,row,col))
    for section,grid in [(history,w.history),(docs,w.docs)]:
        actions=QHBoxLayout()
        search=QLineEdit()
        search.setPlaceholderText('Filtrar registros…')
        search.setClearButtonEnabled(True)
        search.textChanged.connect(lambda text,g=grid:filter_grid(g,text))
        grid.search_box=search
        actions.addWidget(search,1)
        actions.addWidget(tool(w,'Atualizar',lambda:refresh(w)))
        section.insertLayout(2,actions)
    updates=page(w,'Atualizações')
    updates.addWidget(QLabel(w.sidebar_version.text()+'   ·   CCP Slate'))
    w.channel_hint=QLabel()
    updates.addWidget(w.channel_hint)
    row=QHBoxLayout()
    w.check_now=tool(w,'Verificar atualizações',w.update_button.click)
    w.check_now.setObjectName('primary')
    row.addWidget(w.check_now)
    row.addWidget(tool(w,'Configurar canal',lambda:w.navigate(1)))
    row.addWidget(tool(w,'Versões anteriores',w.release_history.click))
    row.addStretch()
    updates.addLayout(row)
    updates.addStretch()
    from stats_ui import Dashboard
    w.analytics=Dashboard(w)
    w.stack.addWidget(w.analytics)
    from closing_ui import Monthly
    w.monthly=Monthly(w)
    w.stack.addWidget(w.monthly)
    from issues_ui import Issues
    w.issues=Issues(w)
    w.stack.addWidget(w.issues)
    for index in range(w.stack.count()):
        content=w.stack.widget(index)
        content.setBackgroundRole(QPalette.ColorRole.Window)
        content.setAutoFillBackground(True)
    w.incoming=SimpleQueue()
    w.reading=False
    w.results_timer=QTimer(w)
    w.results_timer.timeout.connect(lambda:consume(w))
    w.refresh_timer=QTimer(w)
    w.refresh_timer.timeout.connect(lambda:refresh(w) if w.stack.currentIndex()==8 else None)
    w.refresh_timer.start(10000)

def jump(w,i,name):
    if i==6:
        w.das_search.clear()
        w.das_filter.setCurrentText({'Disponíveis':'Disponível para envio de DAS','Divergências':'Divergência','Pendentes':'Pendente'}[name])
    w.navigate(i)

def filter_grid(grid,text):
    for r in range(grid.rowCount()):
        grid.setRowHidden(r,not any(text.casefold() in grid.item(r,c).text().casefold() for c in range(grid.columnCount())))

def open_pdf(w,row,col):
    if col not in (3,4) or row>=len(w.doc_data):return
    file=w.doc_data[row]['files'].get('receipt' if col==3 else 'guide')
    if not file or not file['available']:return
    p=Path(file['path'])
    if p.suffix.lower()!='.pdf' or not p.is_file() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(p))):
        QMessageBox.warning(w,'Documentos','Não foi possível abrir o PDF. Atualize a lista.')

def refresh(w):
    import bridge_job, registry
    index=w.stack.currentIndex()
    if index==14:
        w.issues.reload()
        return
    if index==13:
        w.monthly.reload()
        return
    if index==12:
        w.analytics.refresh()
        return
    if index==11:
        w.channel_hint.setText('Canal atual · '+w.update_channel.currentText())
        w.check_now.setEnabled(w.update_button.isEnabled())
        return
    if index not in (8,9,10):return
    if index==8:
        try:count=len(registry.load(w.registry_path))
        except Exception:count='—'
        states=[s for _,s in w.das_rows]
        for (btn,name),n in zip(w.stats,[count,states.count('Disponível para envio de DAS'),states.count('Divergência'),states.count('Pendente')]):
            btn.setText(f'{name}\n{n}')
        w.overview_hint.setText('Cadastro geral e conferência atual   ·   '+w.das_month.currentText()+'/'+str(w.das_year.value())+'   ·   '+w.certstatus.text().replace('\n','   ·   '))
        w.local_note.setText('Bridge · '+('Pacote ativo' if bridge_job.active() else 'Sem pacote ativo')+'   ·   '+w.envlabel.text())
    if w.reading:return
    w.reading=True
    queue=w.incoming
    def read():
        try:queue.put((index,journal.documents() if index==10 else journal.events(),None))
        except Exception as e:queue.put((index,[],type(e).__name__))
    Thread(target=read,daemon=True).start()
    w.results_timer.start(100)

def consume(w):
    try:index,rows,error=w.incoming.get_nowait()
    except Empty:return
    w.results_timer.stop()
    w.reading=False
    if index!=w.stack.currentIndex():
        refresh(w)
        return
    if error:
        w.record('Falha ao ler histórico local do Bridge · '+error)
        if index==8:w.local_note.setText('Histórico indisponível · consulte Diagnóstico')
        else:QMessageBox.warning(w,'Bridge','Histórico indisponível. Consulte Diagnóstico.')
        return
    if index==10:
        w.doc_data=rows
        def state(d,key):
            entry=d['files'].get(key)
            return 'Pendente' if not entry else 'Abrir PDF' if entry['available'] else 'Indisponível'
        fill(w.docs,[(d['companyName'] or '—',d['cnpj'],d['period'],state(d,'receipt'),state(d,'guide')) for d in rows])
        w.doc_hint.setText(f'{len(rows)} pacotes recentes · Duplo clique em Abrir PDF para consultar cada documento.')
        filter_grid(w.docs,w.docs.search_box.text())
    else:
        records=[(datetime.fromtimestamp(t).strftime('%d/%m/%Y %H:%M'),s,d,k) for t,k,s,d in rows]
        if index==8:fill(w.recent,[r[:3] for r in records[:10]] or [('—','Sem eventos','Nenhum registro local do Bridge.')])
        else:
            fill(w.history,records)
            filter_grid(w.history,w.history.search_box.text())

def navigate(w,i):
    changed=w.stack.currentIndex()!=i
    w.stack.setCurrentIndex(i)
    if changed:
        w.view_scroll.horizontalScrollBar().setValue(0)
        w.view_scroll.verticalScrollBar().setValue(0)
    for j,b in w.nav.items():b.setChecked(i==j)
    w.breadcrumb.setText('CCP Fiscal   /   '+w.nav_names[i])
    refresh(w)
    if changed:
        w.stack.currentWidget().update()
        w.view_scroll.viewport().update()


def apply(w,dark,size):
    bg,side,fg,muted,line,accent,hover,sel=(
        ('#0d1117','#161b22','#e6edf3','#a5b1bf','#30363d','#79b8ff','#212830','#183451')
        if dark else ('#ffffff','#f6f8fa','#1f2328','#59636e','#d1d9e0','#0969da','#eff2f5','#ddedff'))
    q=QApplication.instance()
    palette=q.palette()
    for role,color in dict(Window=bg,WindowText=fg,Base=bg,Text=fg,Button=side,ButtonText=fg,Highlight=sel,HighlightedText=fg,Link=accent,PlaceholderText=muted,AlternateBase=side).items():
        palette.setColor(getattr(QPalette.ColorRole,role),QColor(color))
    q.setPalette(palette)
    font=QFont('Segoe UI',size)
    font.setFamilies(['Inter','Segoe UI','Arial'])
    q.setFont(font)
    compact=w.density.currentIndex()==0
    pad=4 if compact else 7
    q.setStyleSheet(f"""
    QMainWindow,QDialog,QMessageBox,QMenu,QToolTip {{background:{bg};color:{fg}}}
    QFrame#sidebar,QFrame#sidebar QWidget {{background:{side};color:{fg}}}
    QFrame#sidebar {{border-right:1px solid {line}}}
    QFrame#top {{background:{bg};border-bottom:1px solid {line}}}
    QFrame#sidebar QLabel#category {{font-size:{max(8,size-2)}pt;color:{muted};font-weight:600;padding:10px 6px 3px}}
    QFrame#sidebar QLabel#quiet,QFrame#top QLabel {{color:{muted};font-size:{max(9,size-1)}pt}}
    QLabel#heading,QLabel#brand {{font-size:{size+6}pt;font-weight:600}}
    QFrame#metric,QGroupBox {{border:1px solid {line};border-radius:7px;background:{bg}}}
    QLabel#metricValue {{font-family:"JetBrains Mono","Consolas",monospace;font-size:{size+5}pt;font-weight:600;color:{accent}}}
    QLabel#statsMuted {{font-size:{max(9,size-1)}pt;color:{muted}}}
    QLabel#statsTitle {{font-weight:600;font-size:{size+1}pt}}
    QLabel#stat {{font-size:{size+6}pt;font-weight:600;color:{fg}}}
    QLabel#highlight {{background:{side};border:1px solid {line};color:{fg};padding:7px;font-weight:600;border-radius:5px}}
    QPushButton,QLineEdit,QComboBox,QSpinBox,QToolButton {{background:{bg};border:1px solid {line};border-radius:5px;padding:{pad}px 8px;color:{fg}}}
    QPushButton {{background:{side};font-weight:400}}
    QPushButton:hover,QToolButton:hover,QPushButton:checked {{background:{hover};border-color:{muted}}}
    QPushButton:pressed {{background:{sel}}}
    QPushButton#primary {{background:#1f4b78;color:white;border-color:#1f4b78;font-weight:600}}
    QPushButton#primary:hover {{background:#285f99}}
    QPushButton:disabled,QPushButton#primary:disabled {{color:{muted};background:{side};border-color:{line}}}
    QPushButton#dasMetric {{padding:9px 5px;background:{bg};font-weight:600;border-radius:7px}}
    QPushButton#dasMetric:hover,QPushButton#dasMetric:checked {{border-color:{accent};background:{sel}}}
    QTableView,QTableWidget,QPlainTextEdit,QListWidget,QTextEdit {{background:{bg};color:{fg};border:1px solid {line};border-radius:6px;selection-background-color:{sel};selection-color:{fg};outline:0}}
    QTableView::item,QTableWidget::item {{border-bottom:1px solid {line};padding:0 3px}}
    QTableView::item:selected,QTableWidget::item:selected {{color:{fg}}}
    QHeaderView::section,QTableCornerButton::section {{background:{side};color:{muted};font-weight:600;padding:6px 3px;border:0;border-bottom:1px solid {line}}}
    QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QPushButton:focus {{border:1px solid {accent}}}
    QProgressBar {{background:{line};border:0;border-radius:3px}}
    QProgressBar::chunk {{background:{accent};border-radius:3px}}
    QToolButton#sidebarToggle {{border:0;padding:0}}
    QFrame#sidebar QToolButton#sidebarToggle:hover {{background:{hover}}}
    QFrame#sidebar QPushButton#terminalNav {{text-align:left;border:0;border-left:3px solid transparent;background:transparent;padding:7px 6px}}
    QFrame#sidebar QPushButton#terminalNav:hover {{background:{hover}}}
    QFrame#sidebar QPushButton#terminalNav:checked {{background:{sel};border-left:3px solid {accent};font-weight:600}}
    QToolTip {{padding:5px;border:1px solid {line}}}
    """)
    w.slide.stop()
    w.sidebar_expanded_width=max(212,218+(size-11)*14)
    w.sidebar.setFixedWidth(64 if w.sidebar_collapsed else w.sidebar_expanded_width)
    w.night.setText(' Claro' if dark else ' Escuro')
    w.compact.setText(' Confortável' if compact else ' Compactar')
    w.icon_color=fg
    for i,b in [*w.nav.items(),(13 if dark else 12,w.night),(14,w.compact),(19,w.quick),(16 if w.sidebar_collapsed else 15,w.sidebar_toggle)]:
        b.setIcon(icon(20 if b is w.nav[12] else 2 if b is w.nav[14] else 21 if b is w.nav[13] else i,fg))
        b.setIconSize(QSize(16,16))
    for row in range(w.das_table.rowCount()):
        for col in range(w.das_table.columnCount()):
            item=w.das_table.item(row,col)
            if item and item.data(Qt.ItemDataRole.UserRole) in ('diff','match','divergence','retained'):
                tint(item,dark)
    for table in w.findChildren(QTableWidget):
        table.setShowGrid(False)
        table.setAlternatingRowColors(table is w.das_table)
        table.verticalHeader().setDefaultSectionSize(max(32,size*2+9) if compact else max(43,size*3+9))
    w.das_table.fit_columns()
    w.das_table.sync_geometry()
    for b in w.findChildren(QPushButton):
        b.setCursor(Qt.CursorShape.PointingHandCursor)


def das_row_kind(fields,status):
    # Divergence always takes priority over a retention indicator.
    if status=='Divergência':
        return 'divergence'
    if fields.get('ISS nos XMLs')=='Retenção identificada':
        return 'retained'
    for key in ('Receita com ISS retido (SN)','Receita com ISS retido (NFS-e)'):
        try:
            if Decimal(fields.get(key,'0'))>0:
                return 'retained'
        except (InvalidOperation, TypeError):
            pass
    return None


def tint_colors(kind,dark):
    if kind in ('diff','divergence','cancelled'):
        return ('#ffc9c5','#51252a') if dark else ('#8e1520','#fbd6d8')
    if kind=='retained':
        return ('#ffe4a0','#51401e') if dark else ('#684600','#fff0b3')
    return ('#a9f0bc','#0d1117') if dark else ('#075521','#ffffff')


def tint(item,dark):
    color,background=tint_colors(item.data(Qt.ItemDataRole.UserRole),dark)
    item.setBackground(QColor(background))
    item.setForeground(QColor(color))


class TintedRows(QStyledItemDelegate):
    """Paint semantic fills independently of QSS item backgrounds."""
    def paint(self,painter,option,index):
        kind=index.data(Qt.ItemDataRole.UserRole)
        if kind not in ('diff','match','divergence','retained','cancelled'):
            super().paint(painter,option,index)
            return
        opt=QStyleOptionViewItem(option)
        self.initStyleOption(opt,index)
        fg=index.data(Qt.ItemDataRole.ForegroundRole)
        bg=index.data(Qt.ItemDataRole.BackgroundRole)
        if fg is None or bg is None:
            super().paint(painter,option,index)
            return
        painter.save()
        painter.setClipRect(opt.rect)
        painter.fillRect(opt.rect,(opt.palette.highlight() if opt.state & QStyle.StateFlag.State_Selected else opt.palette.alternateBase() if index.row()%2 else opt.palette.base()) if kind=='match' else bg)
        painter.setFont(opt.font)
        painter.setPen(fg.color())
        rect=opt.rect.adjusted(4,0,-4,0)
        text=opt.fontMetrics.elidedText(opt.text,opt.textElideMode,max(0,rect.width()))
        painter.drawText(rect,int(opt.displayAlignment),text)
        if kind!='match' and opt.state & QStyle.StateFlag.State_Selected:
            painter.setPen(opt.palette.color(QPalette.ColorRole.Link))
            painter.drawLine(opt.rect.topLeft(),opt.rect.topRight())
            painter.drawLine(opt.rect.bottomLeft(),opt.rect.bottomRight())
        painter.restore()


class Metric(QPushButton):
    def __init__(self,title):
        super().__init__()
        box=QVBoxLayout(self)
        box.setContentsMargins(13,9,13,9)
        box.setSpacing(3)
        self.title=QLabel()
        self.number=QLabel()
        self.number.setObjectName('stat')
        for label in (self.title,self.number):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            box.addWidget(label)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
        self.setText(title)
    def setText(self,value):
        title,_,n=value.partition('\n')
        self.setAccessibleName(value)
        self.setToolTip(value)
        self.title.setText('Disponíveis' if title=='Disponível para envio de DAS' else title)
        self.number.setText(n or '0')
    def sizeHint(self):
        return self.layout().sizeHint()
