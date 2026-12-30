"""Optional XP widgets. Actions delegate to existing Desktop controls."""
from PySide6.QtCore import Qt, QSize, QSignalBlocker, QTimer, QItemSelection, QItemSelectionModel
from PySide6.QtGui import QLinearGradient, QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QProgressBar, QToolButton, QBoxLayout, QComboBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMenuBar,
    QPushButton, QStackedWidget, QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QToolBar, QVBoxLayout, QWidget,
)

from xp_icons import icon
from xp_style import BLACK, PARTNER, is_xp


class Pages(QStackedWidget):
    """A wide, hidden report must not force the XP batch form to scroll."""
    retro = False

    def minimumSizeHint(self):
        if self.retro and self.currentWidget():
            return self.currentWidget().minimumSizeHint()
        return super().minimumSizeHint()


class Category(QPushButton):
    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(self.width()-15, self.height()//2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor('#e9f0ff'))
            p.drawEllipse(-7,-7,14,14)
            p.setPen(QPen(QColor('#275499'), 1.5))
            dy = 1 if self.isChecked() else -1
            p.drawLine(-3,dy,0,-2*dy)
            p.drawLine(0,-2*dy,3,dy)


class NavGroup(QFrame):
    """Keep expansion state independent of the icon-only sidebar."""
    def __init__(self, title, xp_title):
        super().__init__()
        self.setObjectName('navGroup')
        self.column = QVBoxLayout(self)
        self.label = QLabel(title.upper())
        self.label.setObjectName('category')
        self.column.addWidget(self.label)
        self.toggle = Category(xp_title)
        self.toggle.setObjectName('xpCategory')
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.column.addWidget(self.toggle)
        self.buttons = []
        self.toggle.toggled.connect(self.expand)

    def add(self, button):
        self.buttons.append(button)
        self.column.addWidget(button)

    def expand(self, expanded):
        for button in self.buttons:
            button.setVisible(expanded)

    def configure(self, xp, collapsed):
        self.label.setVisible(bool(self.label.text()) and not xp and not collapsed)
        self.toggle.setVisible(xp and not collapsed)
        self.column.setContentsMargins(0,0,0,4 if xp else 0)
        self.column.setSpacing(2 if xp else 3)
        self.expand(collapsed or not xp or self.toggle.isChecked())


def sidebar(w, xp):
    visible = not w.sidebar_collapsed and not xp
    for label in (w.sidebar_brand, w.sidebar_subtitle, w.sidebar_version, w.certstatus):
        label.setVisible(visible)
    w.sidebar_toggle.setVisible(not xp)
    w.sidebar.layout().setContentsMargins(*((9,8,9,6) if xp else (10,18,10,12)))
    w.sidebar_spacer.changeSize(0, 0 if xp else 8)
    w.nav_layout.setSpacing(9 if xp else 3)
    for group in w.groups:
        group.configure(xp, w.sidebar_collapsed)


def reveal(w, index):
    if not is_xp(w.theme.currentText()) or w.sidebar_collapsed:
        return
    for group in w.groups:
        if w.nav[index] in group.buttons:
            group.toggle.setChecked(True)
            break
    w.nav_area.ensureWidgetVisible(w.nav[index], 0, 5)


class Chrome(QWidget):
    def __init__(self, w):
        super().__init__(w)
        w.setMenuWidget(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        title = QFrame()
        title.setObjectName('xpTitle')
        strip = QHBoxLayout(title)
        strip.setContentsMargins(9,5,12,5)
        logo = QLabel()
        logo.setPixmap(w.windowIcon().pixmap(20,20))
        strip.addWidget(logo)
        strip.addWidget(QLabel(w.windowTitle()),1)
        self.location = QLabel()
        strip.addWidget(self.location)
        layout.addWidget(title)
        menus = QMenuBar()
        menus.setNativeMenuBar(False)
        layout.addWidget(menus)
        for caption, pages in [('&Arquivo',(8,5,10)), ('&Consultas',(0,4,3)),
                               ('A&puração',(13,14,6,7,9)), ('&Ferramentas',(12,1)),
                               ('A&juda',(2,15,11))]:
            menu = menus.addMenu(caption)
            for index in pages:
                action = menu.addAction(icon(index), w.nav_names[index])
                action.triggered.connect(lambda checked=False, i=index: w.navigate(i))
            if 1 in pages:
                menu.addAction('Backups e recuperação', w.backup_button.click)
        tools = QToolBar()
        tools.setObjectName('xpTools')
        tools.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tools.setIconSize(QSize(17,17))
        tools.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(tools)
        tools.addAction(icon('panel'), 'Painel', w.toggle_sidebar)
        tools.addSeparator()
        for key, name in ((8,'Início'),(6,'Conf. DAS'),(3,'Lote')):
            tools.addAction(icon(key), name, w.nav[key].click)
        tools.addAction(icon('backup'),'Backups',w.backup_button.click)
        space = QWidget()
        space.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
        tools.addWidget(space)
        tools.addAction(icon('search'),'Buscar  Ctrl+K',w.command_palette)
        tools.addSeparator()
        self.density = QComboBox()
        self.density.addItems([w.density.itemText(i) for i in range(w.density.count())])
        self.density.setAccessibleName('Densidade')
        self.density.activated.connect(w.density.setCurrentIndex)
        tools.addWidget(self.density)
        self.toggle_theme = QToolButton()
        self.toggle_theme.setIconSize(QSize(22,22))
        self.toggle_theme.clicked.connect(w.night.click)
        tools.addWidget(self.toggle_theme)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.environment = QLabel()
        w.statusBar().addWidget(self.status,1)
        w.statusBar().addPermanentWidget(self.environment)
        w.statusBar().messageChanged.connect(
            lambda msg:w.statusBar().setVisible(bool(msg) or is_xp(w.theme.currentText())))
        self.hide()

    def sync(self, w, xp):
        self.setVisible(xp)
        self.status.setVisible(xp and not w.statusBar().currentMessage())
        self.environment.setVisible(xp)
        w.statusBar().setVisible(xp or bool(w.statusBar().currentMessage()))
        if xp:
            current = w.theme.currentText()
            self.toggle_theme.setIcon(icon('sun' if current == BLACK else 'moon'))
            hint = 'Alternar para ' + PARTNER[current]
            self.toggle_theme.setToolTip(hint)
            self.toggle_theme.setAccessibleName(hint)
            with QSignalBlocker(self.density):
                self.density.setCurrentIndex(w.density.currentIndex())
            self.location.setText(w.nav_names[w.stack.currentIndex()])
            self.update_status(w)

    def update_status(self, w):
        self.status.setText(w.certstatus.text().replace('\n','    |    '))
        self.environment.setText(w.envlabel.text())


class BatchStatus(QStyledItemDelegate):
    """Preserve full fiscal text and the original selection on every row."""
    def paint(self, painter, option, index):
        name = self.parent().window().theme.currentText()
        if not is_xp(name):
            return super().paint(painter, option, index)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text, opt.text = opt.text, ''
        opt.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        if text in ('Consulta concluída','Sem notas localizadas'):
            category = 0
        elif text.startswith(('Falha','Erro')):
            category = 1
        elif text == 'Consultando':
            category = 2
        else:
            category = 3
        colors = ([('#60e999','#163324'),('#ff9696','#3d1b1e'),('#97c2ff','#1b2d4f'),('#ffcd54','#3a2e14')]
                  if name == BLACK else
                  [('#176427','#e6f7e9'),('#a51b1b','#fde8e8'),('#0046be','#e6f0ff'),('#84400a','#fef3c7')])
        fg, bg = map(QColor, colors[category])
        painter.save()
        painter.setClipRect(opt.rect)
        painter.setFont(opt.font)
        fm = opt.fontMetrics
        rect = opt.rect.adjusted(6,3,-6,-4)
        rect.setWidth(min(rect.width(),fm.horizontalAdvance(text)+13))
        rect.setHeight(min(rect.height(),fm.height()+4))
        rect.moveTop(opt.rect.center().y()-rect.height()//2)
        painter.setPen(fg)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect,2,2)
        painter.drawText(rect,Qt.AlignmentFlag.AlignCenter,
                         fm.elidedText(text,Qt.TextElideMode.ElideRight,max(0,rect.width()-8)))
        painter.restore()


class BatchHeader(QWidget):
    """Wrap actions onto a second row as the available width changes."""
    def __init__(self, page):
        super().__init__(page)
        line = QHBoxLayout(self)
        line.setContentsMargins(0,0,0,0)
        line.setSpacing(6)

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        if self.layout().count():
            hint.setWidth(max(self.layout().itemAt(i).minimumSize().width()
                              for i in range(self.layout().count())))
        return hint

    def adapt(self):
        line = self.layout()
        needed = sum(line.itemAt(i).minimumSize().width() for i in range(line.count()))
        line.setDirection(QBoxLayout.Direction.TopToBottom if self.width() < needed+10
                          else QBoxLayout.Direction.LeftToRight)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adapt()


class BatchPanel:
    """Arrange the same input, buttons, console and result table in either layout."""
    def __init__(self, w, page, form, actions, saved):
        self.layout = QGridLayout(page)
        self.header = BatchHeader(page)
        self.heading = QLabel('Consulta em lote')
        self.heading.setObjectName('heading')
        self.hint = QLabel('Informe um CNPJ por linha. Certificado e destino vêm das Configurações.')
        self.hint.setObjectName('xpHint')
        self.hint.setWordWrap(True)
        self.inputs = QGroupBox()
        self.console = QGroupBox()
        for box in (self.inputs,self.console):
            box.setObjectName('batchPanel')
            QVBoxLayout(box)
        self.inputs.layout().addLayout(form)
        self.inputs.layout().addWidget(w.batch_input,1)
        self.console.layout().addWidget(w.batch_console)
        self.actions = QWidget()
        self.actions.setLayout(actions)
        actions.setContentsMargins(0,0,0,0)
        actions.setSpacing(6)
        actions.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.saved = QWidget()
        self.saved.setLayout(saved)
        saved.setContentsMargins(0,0,0,0)
        self.line = QWidget()
        info = QHBoxLayout(self.line)
        info.setContentsMargins(0,0,0,0)
        w.batch_status.setWordWrap(True)
        info.addWidget(w.batch_status,1)
        if hasattr(w,'batch_total'):
            w.batch_total.setWordWrap(True)
            info.addWidget(w.batch_total,1)
        self.progress = QLabel()
        info.addWidget(self.progress)
        w.batch_progress.valueChanged.connect(lambda _:self.update_progress(w.batch_progress))
        self.selection = QWidget()
        selection_layout = QVBoxLayout(self.selection)
        selection_layout.setContentsMargins(0,0,0,0)
        selection_bar(w.batch_table,selection_layout)
        self.tip = QLabel('Duplo clique em uma empresa para abrir suas notas. Resultados mantidos nesta sessão.')
        self.tip.setObjectName('xpHint')
        self.tip.setWordWrap(True)
        w.batch_table.setItemDelegateForColumn(2, BatchStatus(w.batch_table))
        self.saved.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.retro = None
        self.scale = None

    def update_progress(self, bar):
        n, count = bar.value(), bar.maximum()
        self.progress.setText(f'{n}/{count}    {n*100//count}%' if n>=0 and count else '')

    def arrange(self, w, xp, size, compact):
        grid = self.layout
        if self.retro != xp:
            self.retro = xp
            self.scale = None
            while grid.count():
                grid.takeAt(0)
            for row in range(grid.rowCount()):
                grid.setRowStretch(row,0)
            self.header.setVisible(xp)
            grid.setColumnStretch(0,1)
            grid.setColumnStretch(1,1 if xp else 0)
            for box, title in ((self.inputs,'CNPJs e operação'),(self.console,'Registros (console)')):
                box.setTitle(title if xp else '')
                box.layout().setContentsMargins(*((10,20,10,10) if xp else (0,0,0,0)))
            self.progress.setVisible(xp)
            w.batch_table.horizontalHeader().setMinimumSectionSize(60 if xp else -1)
            for col in range(w.batch_table.columnCount()):
                align = Qt.AlignmentFlag.AlignRight if col>=3 else Qt.AlignmentFlag.AlignLeft
                w.batch_table.horizontalHeaderItem(col).setTextAlignment(align|Qt.AlignmentFlag.AlignVCenter)
            w.batch_console.setMaximumHeight(16777215 if xp else 100)
            w.batch_table.verticalHeader().show()
            w.batch_go.setObjectName('primary' if xp else '')
            w.stop.setObjectName('cancelBatch' if xp else '')
            for key,btn in [('play',w.batch_go),('pause',w.pause),('stop',w.stop),('retry',w.retry)]:
                btn.setIcon(icon(key) if xp else QIcon())
            if xp:
                grid.setContentsMargins(16,12,16,12)
                grid.addWidget(self.header,0,0,1,2)
                self.header.layout().addWidget(self.heading,1)
                self.header.layout().addWidget(self.actions)
                self.header.adapt()
                grid.addWidget(self.hint,1,0,1,2)
                grid.addWidget(self.inputs,2,0)
                grid.addWidget(self.console,2,1)
                rows = [self.line,w.batch_progress,self.saved,w.batch_table,self.selection,self.tip]
            else:
                self.header.layout().removeWidget(self.heading)
                self.header.layout().removeWidget(self.actions)
                grid.setContentsMargins(24,20,24,20)
                rows = [self.heading,self.hint,self.inputs,self.actions,w.batch_progress,
                        self.line,self.saved,w.batch_table,self.selection,self.tip,self.console]
            for row, widget in enumerate(rows, 3 if xp else 0):
                grid.addWidget(widget,row,0,1,2 if xp else 1)
                if widget is w.batch_table:
                    grid.setRowStretch(row,1)
        grid.setSpacing(7 if compact and xp else 10 if xp else -1)
        if xp:
            for box in (self.inputs,self.console):
                box.layout().setContentsMargins(10,box.fontMetrics().height()+7,10,10)
            self.update_progress(w.batch_progress)
        if self.scale != (size if xp else 10):
            self.scale = size if xp else 10
            for col, width in [(0,165),(2,190),(3,65),(4,125),(5,175)]:
                w.batch_table.setColumnWidth(col,round(width*self.scale/10))


class Progress(QProgressBar):
    """One XP track for known totals and for an operation awaiting its first result."""
    def __init__(self):
        super().__init__()
        self.setFixedHeight(18)
        self.setTextVisible(False)
        self.offset = 0
        self.timer = QTimer(self)
        self.timer.setInterval(90)
        self.timer.timeout.connect(self.advance)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def advance(self):
        self.offset = (self.offset + 1) % max(1, (self.width()+5)//10)
        self.update()

    def paintEvent(self, event):
        if self.maximum() != 0 or self.minimum() != 0:
            self.timer.stop()
            return super().paintEvent(event)
        if self.isVisible() and not self.timer.isActive():
            self.timer.start()
        # Some platform styles replace indeterminate chunks with a blue marquee.
        with QPainter(self) as painter:
            frame = self.rect().adjusted(0,0,-1,-1)
            painter.setPen(QColor('#55627a' if self.palette().base().color().lightness()<128 else '#7f9db9'))
            painter.setBrush(self.palette().base())
            painter.drawRect(frame)
            gradient = QLinearGradient(0,2,0,16)
            for stop, color in [(0,'#7ee067'),(.5,'#24bc32'),(1,'#189e28')]:
                gradient.setColorAt(stop,QColor(color))
            painter.setClipRect(self.rect().adjusted(2,2,-2,-2))
            count = max(1,(self.width()+5)//10)
            for step in range(max(1,count//4)):
                painter.fillRect(2+10*((self.offset+step)%count),2,8,14,gradient)


def company_rows(table):
    """Match DAS selection, including Ctrl+click, Shift ranges and Ctrl+A."""
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    table.setAlternatingRowColors(True)
    table.verticalHeader().show()
    # Qt selectAll() can include filtered-out rows, including from the corner
    # button and Ctrl+A. Exclude those rows before an action can use them.
    def visible_only(added, removed):
        if not added or not table.verticalHeader().sectionsHidden():
            return
        hidden=QItemSelection()
        model=table.model()
        for area in added:
            for row in range(area.top(),area.bottom()+1):
                if table.isRowHidden(row):
                    hidden.select(model.index(row,0),model.index(row,model.columnCount()-1))
        if hidden:
            table.selectionModel().select(hidden,QItemSelectionModel.SelectionFlag.Deselect)
    table.selectionModel().selectionChanged.connect(visible_only)
    table.setAccessibleDescription('Ctrl + clique alterna uma empresa. Shift + clique seleciona um intervalo.')


def deselect_row(table, row):
    selection = table.selectionModel()
    if selection.isSelected(table.model().index(row,0)):
        selection.select(table.model().index(row,0),
                         QItemSelectionModel.SelectionFlag.Deselect | QItemSelectionModel.SelectionFlag.Rows)


def selection_bar(table, layout, summary=None):
    """Use the same selection strip under the table, retaining any fiscal totals."""
    line = QHBoxLayout()
    if summary is None:
        summary = QLabel()
        def update(*_):
            summary.setText(f'Selecionadas: {len(table.selectionModel().selectedRows())}')
        table.itemSelectionChanged.connect(update)
        update()
    summary.setObjectName('highlight')
    summary.setWordWrap(True)
    line.addWidget(summary,1)
    for text, action in [('Selecionar todas',table.selectAll),('Limpar seleção',table.clearSelection)]:
        button=QPushButton(text)
        button.clicked.connect(action)
        line.addWidget(button)
    layout.addLayout(line)
    return summary


def page_header(layout, title, *widgets):
    """Keep the title left and actions right, wrapping below it where necessary."""
    header = BatchHeader(layout.parentWidget())
    layout.insertWidget(0, header)
    title.setWordWrap(True)
    header.layout().addWidget(title,1)
    actions = QWidget()
    row = QHBoxLayout(actions)
    row.setSpacing(6)
    row.setContentsMargins(0,0,0,0)
    row.addStretch()
    for widget in widgets:
        row.addWidget(widget)
    header.layout().addWidget(actions)
    return header
