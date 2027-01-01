"""CCP Slate — presentation only. Never starts a fiscal job."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
from queue import SimpleQueue, Empty
from threading import Thread
from PySide6.QtCore import Qt, QTimer, QSize, QByteArray, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPalette, QColor, QFont
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import *
import bridge_monitor as journal
from slate_icons import SVG
import xp_ui
import xp_style

GROUPS = [
    ('', [(8,'Visão geral'),(12,'Estatísticas')]),
    ('Consultas', [(0,'NFS-e Nacional'),(4,'NF-C SAT SEF'),(3,'Consulta em lote')]),
    ('Apuração', [(13,'Fechamento mensal'),(14,'Inconsistências'),(6,'Conferência de DAS'),(7,'PGDAS-D Beta'),(18,'Conferência RBA'),(16,'EFD-Reinf'),(9,'Histórico de envios')]),
    ('Gerenciamento', [(5,'Cadastro de empresas'),(10,'Documentos'),(2,'Diagnóstico')]),
    ('Sistema', [(17,'Guia de uso'),(15,'Homologação'),(1,'Configurações'),(11,'Atualizações')])]

def icon(index, color):
    raw=SVG[str(index)].replace('<svg ',f'<svg fill="{color}" ')
    canvas=QPixmap(48,48)
    canvas.fill(Qt.GlobalColor.transparent)
    painter=QPainter(canvas)
    QSvgRenderer(QByteArray(raw.encode())).render(painter)
    painter.end()
    return QIcon(canvas)

def navigation(w, layout):
    area=w.nav_area=QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setFrameShape(QFrame.Shape.NoFrame)
    container=QWidget()
    container.setObjectName('navCanvas')
    area.setWidget(container)
    col=w.nav_layout=QVBoxLayout(container)
    col.setContentsMargins(0,0,0,0)
    col.setSpacing(3)
    layout.addWidget(area,1)
    w.groups=[]
    headings = ('Principal','Consultas fiscais','Apuração e declarações','Gestão e arquivos','Sistema')
    for xp_title,(title,entries) in zip(headings,GROUPS):
        group=xp_ui.NavGroup(title,xp_title)
        col.addWidget(group)
        w.groups.append(group)
        for index,name in entries:
            b=QPushButton(name)
            b.setCheckable(True)
            b.setToolTip(name)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _,i=index:w.navigate(i))
            w.nav[index]=b
            w.nav_names[index]=name
            group.add(b)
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
    bar=w.slate_bar=QFrame()
    bar.setObjectName('top')
    line=QHBoxLayout(bar)
    line.setContentsMargins(20,8,20,8)
    w.breadcrumb=QLabel()
    line.addWidget(w.breadcrumb,1)
    w.quick=tool(w,'  Buscar   Ctrl+K',w.command_palette)
    w.compact=tool(w,'',lambda:w.density.setCurrentIndex(1-w.density.currentIndex()))
    w.night=tool(w,'',lambda:w.theme.setCurrentText(xp_style.PARTNER[w.theme.currentText()]))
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
    shortcuts=[]
    for i in (0,3,6,7):
        b=tool(w,w.nav_names[i],lambda _,n=i:w.navigate(n))
        if i==6:b.setObjectName('primary')
        shortcuts.append(b)
    xp_ui.page_header(layout,layout.itemAt(0).widget(),*shortcuts)
    layout.addSpacing(6)
    layout.addWidget(QLabel('Atividade recente do Bridge'))
    w.recent=table(layout,['Data e hora','Etapa','Detalhes'],2)
    w.local_note=QLabel()
    w.local_note.setWordWrap(True)
    layout.addWidget(w.local_note)
    history=page(w,'Histórico de envios')
    history.addWidget(QLabel('Eventos do Bridge · até 500 registros locais'))
    w.history=table(history,['Data e hora','Etapa','Detalhes','Pacote'],2)
    from documents_ui import Documents
    w.documents=Documents()
    w.stack.addWidget(w.documents)
    actions=QHBoxLayout()
    search=QLineEdit()
    search.setPlaceholderText('Filtrar registros…')
    search.setClearButtonEnabled(True)
    search.textChanged.connect(lambda text,g=w.history:filter_grid(g,text))
    w.history.search_box=search
    actions.addWidget(search,1)
    import pgdas_ui
    actions.addWidget(tool(w,'Histórico PGDAS-D',lambda:pgdas_ui.history(w)))
    xp_ui.page_header(history,history.itemAt(0).widget(),tool(w,'Atualizar',lambda:refresh(w)))
    history.insertLayout(2,actions)
    updates=page(w,'Atualizações')
    updates.addWidget(QLabel(w.sidebar_version.text()))
    w.channel_hint=QLabel()
    updates.addWidget(w.channel_hint)
    w.check_now=tool(w,'Verificar atualizações',w.update_button.click)
    w.check_now.setObjectName('primary')
    xp_ui.page_header(updates,updates.itemAt(0).widget(),w.check_now,
                       tool(w,'Configurar canal',lambda:w.navigate(1)),
                       tool(w,'Versões anteriores',w.release_history.click))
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
    from homologacao_ui import Center
    w.homologacao=Center()
    w.stack.addWidget(w.homologacao)
    import reinf_ui
    reinf_ui.build(w)
    guide = page(w, 'Guia de uso')
    text = QTextBrowser()
    text.setOpenLinks(False)
    text.anchorClicked.connect(lambda url: w.navigate(int(url.path())))
    text.setHtml('<h2>Como fechar uma competência</h2><p>Use Ctrl+K para buscar uma tela. Clique nos nomes abaixo para abrir cada etapa.</p>\n<h3>1. Prepare o escritório</h3><p>Em <a href="1">Configurações</a>, confira procurador, certificado A1, ambiente e pasta de destino. Em <a href="5">Cadastro de empresas</a>, vincule o código da pasta ao CNPJ. Faça um backup antes de alterações em lote.</p>\n<h3>2. Confira o movimento</h3><p>Escolha mês e ano. Consulte serviços em <a href="0">NFS-e Nacional</a> ou várias empresas em <a href="3">Consulta em lote</a>. Para comércio, confira as vendas em <a href="4">NF-C SAT SEF</a>. Repita consultas incompletas antes de apurar.</p>\n<h3>3. Compare os valores</h3><p>Na <a href="6">Conferência de DAS</a>, importe o relatório SN ou localize os PDFs na superpasta. Filtre as pendências e abra Detalhes. Confira receita, retenções e partilha mesmo com DAS igual. Use Editar receita apenas após conferir a origem do valor.</p>\n<h3>4. Transmita e acompanhe</h3><p>Abra o e-CAC no Chrome com a Bridge ativa. Em <a href="7">PGDAS-D Beta</a>, selecione a superpasta, importe as disponíveis e simule o lote. Confira CNPJ e competência antes de transmitir. Para Fator R, confira a folha no portal. O OK verde indica conclusão com documentos validados nesta sessão.</p>\n<p>Se houver interrupção, confira o <a href="9">Histórico de envios</a> e o e-CAC antes de repetir. Se faltar apenas o PDF, use Somente baixar PDFs na conferência. O reenvio pode retificar uma declaração.</p>\n<h3>Conferir RBA</h3><p>Em <a href="18">Conferência RBA</a>, selecione a competência, importe SN e declarações transmitidas e processe. Preparar coleta no Chrome exporta a fila para o painel da Bridge. Importe PDFs e andamento após a coleta. Reprocesse após retificações, compare o histórico e exporte o TXT. Na Conferência de DAS, o botão direito copia CNPJ ou mostra RBA, RBAA e RBT12 da declaração importada.</p><h3>5. Revise e arquive</h3><p>Consulte recibos e guias em <a href="10">Documentos</a>. Sem movimento confirmado exige somente recibo. Revise <a href="14">Inconsistências</a> e o <a href="13">Fechamento mensal</a>. Acompanhe totais em <a href="12">Estatísticas</a>.</p>\n<h3>Outras tarefas</h3><p>A <a href="16">EFD-Reinf</a> tem fluxo próprio de eventos e recibos. Use <a href="15">Homologação</a> para testes locais, <a href="2">Diagnóstico</a> para investigar falhas e <a href="11">Atualizações</a> para conferir a versão.</p>')
    guide.addWidget(text,1)
    from rba_ui import Panel
    w.rba_panel = Panel(w)
    w.stack.addWidget(w.rba_panel)
    for index in range(w.stack.count()):
        content=w.stack.widget(index)
        if content.layout() and index!=12:
            content.layout().setContentsMargins(16,12,16,12)
        content.setBackgroundRole(QPalette.ColorRole.Window)
        content.setAutoFillBackground(True)
    w.xp_bar=xp_ui.Chrome(w)
    w.incoming=SimpleQueue()
    w.reading=False
    w.history_reader=None
    w.results_timer=QTimer(w)
    w.results_timer.timeout.connect(lambda:consume(w))
    w.refresh_timer=QTimer(w)
    w.refresh_timer.timeout.connect(lambda:refresh(w) if w.stack.currentIndex() in (8,9) else None)
    w.refresh_timer.start(10000)

def jump(w,i,name):
    if i==6:
        w.das_search.clear()
        w.das_filter.setCurrentText({'Disponíveis':'Disponível para envio de DAS','Divergências':'Divergência','Pendentes':'Pendente'}[name])
    w.navigate(i)

def filter_grid(grid,text):
    for r in range(grid.rowCount()):
        grid.setRowHidden(r,not any(text.casefold() in grid.item(r,c).text().casefold() for c in range(grid.columnCount())))

def refresh(w):
    import bridge_job, registry
    index=w.stack.currentIndex()
    if index==10:
        w.documents.reload()
        return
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
    if index not in (8,9):return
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
        try:queue.put((index,journal.events(),None))
        except Exception as e:queue.put((index,[],type(e).__name__))
    w.history_reader=Thread(target=read,daemon=True)
    w.history_reader.start()
    w.results_timer.start(100)

def consume(w):
    try:index,rows,error=w.incoming.get_nowait()
    except Empty:return
    w.results_timer.stop()
    w.reading=False
    if index!=w.stack.currentIndex():
        # Only these two pages share the history reader. A late result must
        # never reset a different page that already loaded its own data.
        if w.stack.currentIndex() in (8,9):
            refresh(w)
        return
    if error:
        w.record('Falha ao ler histórico local do Bridge · '+error)
        if index==8:w.local_note.setText('Histórico indisponível · consulte Diagnóstico')
        else:QMessageBox.warning(w,'Bridge','Histórico indisponível. Consulte Diagnóstico.')
        return
    records=[(datetime.fromtimestamp(t).strftime('%d/%m/%Y %H:%M'),s,d,k) for t,k,s,d in rows]
    if index==8:fill(w.recent,[r[:3] for r in records[:10]] or [('—','Sem eventos','Nenhum registro local do Bridge.')])
    else:
        fill(w.history,records)
        filter_grid(w.history,w.history.search_box.text())

def navigate(w,i):
    changed=w.stack.currentIndex()!=i
    w.stack.setCurrentIndex(i)
    if changed and w.stack.retro:w.stack.updateGeometry()
    if changed:
        w.view_scroll.horizontalScrollBar().setValue(0)
        w.view_scroll.verticalScrollBar().setValue(0)
    for j,b in w.nav.items():b.setChecked(i==j)
    w.breadcrumb.setText('CCP Fiscal   /   '+w.nav_names[i])
    w.xp_bar.location.setText(w.nav_names[i])
    xp_ui.reveal(w,i)
    refresh(w)
    if changed:
        w.stack.currentWidget().update()
        w.view_scroll.viewport().update()


def apply_slate(w,dark,size):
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
    QGroupBox#batchPanel {{border:none;margin:0;padding:0}}
    QFrame#sidebar,QFrame#sidebar QWidget {{background:{side};color:{fg}}}
    QFrame#sidebar {{border-right:1px solid {line}}}
    QFrame#top {{background:{bg};border-bottom:1px solid {line}}}
    QFrame#sidebar QLabel#category {{font-size:{max(8,size-2)}pt;color:{muted};font-weight:600;padding:10px 6px 3px}}
    QFrame#sidebar QLabel#quiet,QFrame#top QLabel {{color:{muted};font-size:{max(9,size-1)}pt}}
    QLabel#heading,QLabel#brand {{font-size:{size+6}pt;font-weight:600}}
    QLabel#pgdasClockCaption {{color:{muted};font-weight:600}}
    QLabel#pgdasClock {{font-family:"JetBrains Mono","Consolas",monospace;font-size:{size+8}pt;font-weight:600;color:{accent};padding:2px 8px}}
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


def apply(w,size):
    name=w.theme.currentText()
    xp=xp_style.is_xp(name)
    dark=xp_style.is_dark(name)
    compact=w.density.currentIndex()==0
    q=QApplication.instance()
    w.slide.stop()
    w.stack.retro=xp
    w.stack.updateGeometry()
    w.batch_panel.arrange(w,xp,size,compact)
    w.slate_bar.setVisible(not xp)
    w.xp_bar.sync(w,xp)
    xp_ui.sidebar(w,xp)
    if xp:
        xp_style.apply(q,dark,size,compact)
        w.icon_color='#e6eaf2' if dark else '#164ea9'
        widest=max(w.nav[i].fontMetrics().horizontalAdvance(label) for i,label in w.nav_names.items())
        headers=max(group.toggle.sizeHint().width() for group in w.groups)
        w.sidebar_expanded_width=max(232,widest+90,headers+40)
        w.batch_panel.header.adapt()
    else:
        apply_slate(w,dark,size)
        w.icon_color='#e6edf3' if dark else '#1f2328'
        w.sidebar_expanded_width=max(212,218+(size-11)*14)
    w.sidebar.setFixedWidth(64 if w.sidebar_collapsed else w.sidebar_expanded_width)
    w.night.setText(' Claro' if dark else ' Escuro')
    w.compact.setText(' Confortável' if compact else ' Compactar')
    for i,b in w.nav.items():
        b.setIcon(xp_ui.icon(15 if i in (17,18) else i) if xp else icon({18:6,17:6,15:6,12:20,14:2,13:21}.get(i,i),w.icon_color))
        extent=max(16,size+6) if xp else 16
        b.setIconSize(QSize(extent,extent))
    for i,b in [(13 if dark else 12,w.night),(14,w.compact),(19,w.quick),(16 if w.sidebar_collapsed else 15,w.sidebar_toggle)]:
        b.setIcon(icon(i,w.icon_color))
        b.setIconSize(QSize(16,16))
    for grid in (w.das_table,w.monthly.table,w.pgdas_table):
        for row in range(grid.rowCount()):
            for col in range(grid.columnCount()):
                item=grid.item(row,col)
                if item and item.data(Qt.ItemDataRole.UserRole) in ('diff','match','divergence','retained','completed'):
                    tint(item,dark)
    for table in [*w.findChildren(QTableWidget), w.documents.table]:
        table.setShowGrid(False)
        table.setAlternatingRowColors(xp or table is w.das_table or table is w.documents.table)
        if xp:
            minimum=32 if table is w.table or table in w.sat_tables.values() else 27
            height=max(minimum,size*2+8) if compact else max(40,size*3+9)
        else:
            height=max(32,size*2+9) if compact else max(43,size*3+9)
        table.verticalHeader().setDefaultSectionSize(height)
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
    if kind=='completed':return ('#c5f5d8','#214535') if dark else ('#175337','#ddf5e6')
    if kind in ('diff','divergence') and not dark:
        return ('#ffffff','#b31910')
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
        if kind not in ('diff','match','divergence','retained','cancelled','completed'):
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
        painter.setPen(opt.palette.highlightedText().color() if kind=='match' and opt.state & QStyle.StateFlag.State_Selected else fg.color())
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
        if title.startswith('Divergência'):self.number.setObjectName('divergenceStat')
    def sizeHint(self):
        return self.layout().sizeHint()
