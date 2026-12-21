"""CCP Fiscal • archive browser and local management reports."""
from datetime import datetime
from pathlib import Path
from queue import SimpleQueue, Empty
from threading import Thread

from PySide6.QtCore import Qt, QTimer, QUrl, QAbstractTableModel, QModelIndex
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QFileDialog,
    QHeaderView, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QTableView, QVBoxLayout, QWidget)

import document_library as lib
from stats_ui import options, label


class PackageModel(QAbstractTableModel):
    """Keep one record per package. Only format cells requested by the view."""
    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []
        self.column = 6
        self.order = Qt.SortOrder.DescendingOrder

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(lib.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return lib.HEADERS[section]

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row, col = self.rows[index.row()], index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return row.cells[col]
        if role == Qt.ItemDataRole.ToolTipRole:
            return row.cells[col]+'  ·  '+row.job
        if col == 3 and role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

    def key(self, row):
        if self.column == 2:
            return row.period[3:]+row.period[:2]
        if self.column == 3:
            return (row.das is not None, row.das)
        if self.column == 6:
            return row.stamp
        return row.cells[self.column].casefold()

    def replace(self, rows):
        ordered = sorted(rows,key=self.key,reverse=self.order==Qt.SortOrder.DescendingOrder)
        self.beginResetModel()
        self.rows = ordered
        self.endResetModel()

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        if not 0 <= column < len(lib.HEADERS):
            return
        self.column, self.order = column, order
        ordered = sorted(self.rows,key=self.key,reverse=order==Qt.SortOrder.DescendingOrder)
        self.layoutAboutToBeChanged.emit()
        indexes = self.persistentIndexList()
        positions = {row.job:i for i,row in enumerate(ordered)} if indexes else {}
        moved = [self.index(positions[self.rows[i.row()].job],i.column()) for i in indexes]
        self.rows = ordered
        self.changePersistentIndexList(indexes,moved)
        self.layoutChanged.emit()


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
        self.table = QTableView()
        self.model = PackageModel(self.table)
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(80)
        header.setResizeContentsPrecision(64)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        header.setSortIndicator(6,Qt.SortOrder.DescendingOrder)
        self.table.setSortingEnabled(True)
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
        self.table.doubleClicked.connect(self.open_cell)
        self.table.selectionModel().selectionChanged.connect(self.update_scope)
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
        self.table.clearSelection()
        self.model.replace(rows)
        self.stats.setText(lib.summary(rows) if rows else 'Nenhum pacote encontrado para os filtros atuais.')
        self.update_scope()

    def selection(self):
        return [self.model.rows[i] for i in sorted(idx.row() for idx in self.table.selectionModel().selectedRows())]

    def scope_rows(self):
        return self.selection() or list(self.model.rows)

    def update_scope(self):
        chosen = self.selection()
        count = len(chosen) or len(self.model.rows)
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

    def open_cell(self, index):
        i, col = index.row(), index.column()
        if col not in (4,5):
            return
        row = self.model.rows[i]
        path = row.paths[col-4]
        if row.states[col-4]=='Conferir' or not lib.accessible(path, header=True) or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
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
                        lib.report_pdf(temp,rows)
                    else:
                        temp.write_bytes(lib.spreadsheet(rows).encode('utf-8-sig'))
            return target
        self.note.setText(f'Preparando {kind.upper()} de {len(rows)} pacote(s)…')
        self.run(kind,write)
