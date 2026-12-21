"""CCP Fiscal • archive browser and local management reports."""
from datetime import datetime
from pathlib import Path
from queue import SimpleQueue, Empty
from threading import Thread

from PySide6.QtCore import Qt, QTimer, QUrl, QRect
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QKeySequence, QPageSize,
                           QPageLayout, QPainter, QPdfWriter, QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QFileDialog,
    QHeaderView, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget)

import document_library as lib
from stats_ui import options, label


def report_pdf(path, rows):
    writer = QPdfWriter(str(path))
    writer.setTitle('CCP Fiscal | Documentos por competência')
    writer.setResolution(144)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageOrientation(QPageLayout.Orientation.Landscape)
    painter = QPainter()
    if not painter.begin(writer):
        raise OSError('PDF indisponível')
    try:
        width, height = writer.width(), writer.height()
        per_page = (height-228)//42
        pages = (len(rows)+per_page-1)//per_page
        created = datetime.now().strftime('%d/%m/%Y %H:%M')
        navy, muted = QColor('#193854'), QColor('#475569')
        def text(x, y, w, value, size=9, bold=False, right=False, color=navy):
            font = QFont('Segoe UI')
            font.setPixelSize(size * 2)
            font.setBold(bold)
            painter.setFont(font)
            painter.setPen(color)
            align = Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft
            if painter.fontMetrics().horizontalAdvance(value) > w-16 and value.isdigit():
                font.setPixelSize(max(10, (w-16)*font.pixelSize()//painter.fontMetrics().horizontalAdvance(value)))
                painter.setFont(font)
            line = value if value.isdigit() else painter.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight, w-16)
            if value.isdigit():
                painter.drawText(x+8, y+27, line)
            else:
                painter.drawText(QRect(x+8,y,w-16,42), align | Qt.AlignmentFlag.AlignVCenter, line)

        def line(y, values, heading=False):
            x = 0
            for i, (fraction, value) in enumerate(zip((25,14,10,12,10,10,12,7),values)):
                w = int(width*fraction/100)
                text(x,y,w,value,8 if heading or i==6 else 9,heading,i==3)
                x += w

        for page in range(pages):
            if page and not writer.newPage():
                raise OSError('Falha na paginação')
            text(0,10,width,'CCP Fiscal   /   Documentos por competência',15,True)
            text(0,60,width,lib.summary(rows),10)
            painter.fillRect(0,120,width,42,QColor('#e6edf5'))
            line(120,lib.HEADERS,True)
            for i,row in enumerate(rows[page*per_page:(page+1)*per_page]):
                y = 162+i*42
                if i % 2:
                    painter.fillRect(0,y,width,42,QColor('#f3f6f9'))
                line(y,row.cells)
            text(0,height-50,width-350,'Relatório gerencial em reais. A presença dos arquivos não comprova pagamento.',9,color=muted)
            text(width-350,height-50,350,f'{created}    •    {page+1}/{pages}',9,right=True)
    finally:
        painter.end()


class Cell(QTableWidgetItem):
    def __lt__(self, other):
        return self.key < other.key


class Documents(QWidget):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.requested = None
        self.inbox = SimpleQueue()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.receive)
        self.pending = False
        self.task = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22,18,22,16)
        layout.setSpacing(11)
        title = QHBoxLayout()
        title.addWidget(label('Documentos e relatórios','heading'),1)
        self.reload_button = QPushButton('Atualizar')
        self.reload_button.clicked.connect(self.reload)
        title.addWidget(self.reload_button)
        layout.addLayout(title)
        self.stats = label('','highlight')
        self.stats.setWordWrap(True)
        layout.addWidget(self.stats)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Empresa, CNPJ ou pacote  ·  Ctrl+F')
        self.search.setClearButtonEnabled(True)
        filters.addWidget(self.search,1)
        self.period = options([('', 'Todas as competências')])
        self.status = options([('', 'Todos os documentos'),('ok','Ambos localizados'),
                               ('missing','Incompletos'),('receipt','Falta recibo'),('guide','Falta guia')])
        self.history = QCheckBox('Incluir anteriores')
        for control in (self.period, self.status, self.history):
            filters.addWidget(control)
        layout.addLayout(filters)
        self.table = QTableWidget(0,len(lib.HEADERS))
        self.table.setHorizontalHeaderLabels(lib.HEADERS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(80)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        header.setSortIndicator(6,Qt.SortOrder.DescendingOrder)
        self.table.setShowGrid(False)
        layout.addWidget(self.table,1)
        self.scope = label('','statsMuted')
        self.scope.setWordWrap(True)
        layout.addWidget(self.scope)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.buttons = {}
        for name, fn in [('Abrir pasta',self.folder),('Limpar seleção',self.table.clearSelection),
                         ('Copiar',self.copy),('CSV',lambda:self.export('csv')),
                         ('Relatório PDF',lambda:self.export('pdf')),('Exportar ZIP',lambda:self.export('zip'))]:
            button = QPushButton(name)
            button.clicked.connect(fn)
            self.buttons[name] = button
            bar.addWidget(button)
            if name == 'Limpar seleção':
                bar.addStretch()
        self.buttons['Exportar ZIP'].setObjectName('primary')
        self.note = label('','statsMuted')
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.note)
        self.table.cellDoubleClicked.connect(self.open_cell)
        self.table.itemSelectionChanged.connect(self.update_scope)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(self.render)
        self.search.textChanged.connect(self.schedule)
        self.period.currentIndexChanged.connect(self.render)
        self.status.currentIndexChanged.connect(self.render)
        self.history.toggled.connect(self.render)
        for key, target, fn in [('Ctrl+F',self,self.search.setFocus),('F5',self,self.reload),
                                ('Ctrl+C',self.table,self.copy)]:
            shortcut = QShortcut(QKeySequence(key),target)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(fn)
        self.update_scope()

    def focus_company(self, cnpj, period):
        self.requested = period
        self.search.setText(cnpj)
        self.status.setCurrentIndex(0)
        self.history.setChecked(False)

    def run(self, task, fn):
        self.task = task
        self.reload_button.setEnabled(False)
        self.update_scope()
        queue = self.inbox
        def work():
            try:
                queue.put((fn(),None))
            except FileExistsError:
                queue.put((None,'Já existe um arquivo com esse nome. Escolha outro nome.'))
            except Exception as exc:
                reason = str(exc) if task=='zip' and isinstance(exc,ValueError) else type(exc).__name__
                queue.put((None,'Não foi possível concluir. '+reason))
        self.timer.start(90)
        Thread(target=work,daemon=True).start()

    def reload(self):
        if self.task:
            self.pending = True
            return
        self.rows = []
        self.render()
        self.note.setText('Consultando o histórico e verificando os PDFs…')
        self.run('load',lib.load)

    def receive(self):
        try:
            result,error = self.inbox.get_nowait()
        except Empty:
            return
        self.timer.stop()
        task, self.task = self.task, None
        self.reload_button.setEnabled(True)
        if error:
            self.note.setText(error)
            if task=='load':
                self.stats.setText('Histórico indisponível. Atualize para tentar novamente.')
        elif task=='load':
            self.rows = result
            selected = self.requested or self.period.currentData()
            self.requested = None
            periods = {r.period for r in self.rows}
            if selected:
                periods.add(selected)
            self.period.blockSignals(True)
            self.period.clear()
            self.period.addItem('Todas as competências','')
            for p in sorted(periods,key=lambda p:p[3:]+p[:2],reverse=True):
                self.period.addItem(p,p)
            self.period.setCurrentIndex(max(0,self.period.findData(selected)))
            self.period.blockSignals(False)
            self.render()
            self.note.setText('Duplo clique no recibo ou na guia para abrir. Os totais usam o último pacote registrado por CNPJ e competência.')
        else:
            self.note.setText('Arquivo salvo em '+str(result))
        self.update_scope()
        if self.pending:
            self.pending = False
            self.reload()

    def schedule(self):
        self.debounce.start(160)
        self.update_scope()

    def render(self):
        self.debounce.stop()
        rows = lib.filtered(self.rows,self.search.text(),self.period.currentData(),
                            self.status.currentData(),self.history.isChecked())
        self.table.setUpdatesEnabled(False)
        self.table.setSortingEnabled(False)
        self.table.clearSelection()
        self.table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,value in enumerate(row.cells):
                cell = Cell(value)
                cell.record = row
                cell.key = {2:row.period[3:]+row.period[:2],3:row.das if row.das is not None else -1,
                            6:row.stamp}.get(j,value.casefold())
                cell.setToolTip(value+'  ·  '+row.job)
                if j==3:
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i,j,cell)
        self.table.setSortingEnabled(True)
        self.table.setUpdatesEnabled(True)
        self.stats.setText(lib.summary(rows) if rows else 'Nenhum pacote encontrado para os filtros atuais.')
        self.update_scope()

    def selection(self):
        return [self.table.item(i,0).record for i in sorted(idx.row() for idx in self.table.selectionModel().selectedRows())]

    def scope_rows(self):
        return self.selection() or [self.table.item(i,0).record for i in range(self.table.rowCount())]

    def update_scope(self):
        chosen = self.selection()
        count = len(chosen) or self.table.rowCount()
        ready = not self.task and not self.debounce.isActive()
        self.scope.setText(f'Exportar seleção ({count})  ·  '+lib.summary(chosen) if chosen
                           else f'Exportar todos os {count} pacotes exibidos. Use Ctrl ou Shift para selecionar parte da lista.')
        for name, button in self.buttons.items():
            enabled = count > 0
            if name=='Abrir pasta':
                enabled = len(chosen)==1
            elif name=='Limpar seleção':
                enabled = bool(chosen)
            button.setEnabled(ready and enabled)

    def open_cell(self, i, col):
        if col not in (4,5):
            return
        row = self.table.item(i,0).record
        path = row.paths[col-4]
        if row.states[col-4]=='Conferir' or not lib.accessible(path) or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.note.setText('PDF indisponível. Verifique o arquivo e atualize a lista.')

    def folder(self):
        row, = self.selection()
        path = next((p for p in row.paths if lib.accessible(p)),None)
        if not path or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent))):
            self.note.setText('Pasta indisponível. Verifique os arquivos da empresa.')

    def copy(self):
        if self.buttons['Copiar'].isEnabled():
            rows = self.scope_rows()
            QApplication.clipboard().setText(lib.spreadsheet(rows,'\t'))
            self.note.setText(f'{len(rows)} linha(s) copiadas para a planilha.')

    def export(self, kind):
        rows = self.scope_rows()
        if not rows or self.task:
            return
        if kind=='zip' and any(r.previous or not r.complete for r in rows):
            self.note.setText('Para gerar o ZIP, selecione apenas pacotes atuais com os dois PDFs ou filtre por Ambos localizados e desmarque Incluir anteriores.')
            return
        name = 'CCP-Documentos-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.'+kind
        dest,_ = QFileDialog.getSaveFileName(self, f'Exportar {len(rows)} pacote(s)', name,
                     f'{kind.upper()} (*.{kind})',options=QFileDialog.Option.DontConfirmOverwrite)
        if not dest:
            return
        target = Path(dest)
        if target.suffix.lower()!='.'+kind:
            target = Path(dest+'.'+kind)
        def write():
            if kind=='zip':
                lib.bundle(target,rows)
            else:
                with lib.new_file(target) as temp:
                    if kind=='pdf':
                        report_pdf(temp,rows)
                    else:
                        temp.write_bytes(lib.spreadsheet(rows).encode('utf-8-sig'))
            return target
        self.note.setText(f'Preparando {kind.upper()} de {len(rows)} pacote(s)…')
        self.run(kind,write)
