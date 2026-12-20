"""Review monthly alerts and confirm registry suggestions in the Desktop."""
from PySide6.QtWidgets import (QHBoxLayout, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QLineEdit, QPushButton)
from closing_ui import PeriodPanel
from stats_ui import options, label
from inconsistencies import matches


class Issues(PeriodPanel):
    title = 'Central de inconsistências'
    review = True

    def __init__(self, host):
        super().__init__(host)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Buscar empresa, CNPJ ou motivo')
        self.search.setClearButtonEnabled(True)
        self.category = options([('', 'Todas as categorias')] + [(k,k) for k in
            ('Cadastro','Apuração','Lotes','Documentos')])
        self.priority = options([('', 'Todas as prioridades'), ('Alta','Alta'), ('Média','Média')])
        self.action = QPushButton('Revisar seleção')
        self.action.setEnabled(False)
        bar.addWidget(self.search, 1)
        for widget in (self.category, self.priority, self.action):
            bar.addWidget(widget)
        self.layout_box.addLayout(bar)
        self.table = QTableWidget(0,5)
        self.table.setHorizontalHeaderLabels(['Prioridade','Área','Empresa','CNPJ','Motivo'])
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        for col in (2,4):
            header.setSectionResizeMode(col,QHeaderView.ResizeMode.Stretch)
        self.layout_box.addWidget(self.table,1)
        self.layout_box.addWidget(label('Duplo clique para revisar. O cadastro é global. Os alertas usam o histórico local e não autorizam reenvio.','statsMuted'))
        self.search.textChanged.connect(self.filter_rows)
        self.category.currentIndexChanged.connect(self.filter_rows)
        self.priority.currentIndexChanged.connect(self.filter_rows)
        self.table.itemSelectionChanged.connect(self.selection)
        self.table.cellDoubleClicked.connect(self.go)
        self.action.clicked.connect(self.go)
        self.month.currentIndexChanged.connect(self.reload)
        self.year.valueChanged.connect(self.reload)

    def reset_summary(self):
        self.action.setEnabled(False)

    def show_registry(self):
        self.search.clear()
        self.priority.setCurrentIndex(0)
        self.category.setCurrentIndex(self.category.findData('Cadastro'))
        self.month.setCurrentText(self.host.das_month.currentText())
        self.year.setValue(self.host.das_year.value())
        self.host.navigate(14)

    def populate(self, rows):
        self.table.setRowCount(len(rows))
        for i, f in enumerate(rows):
            for j, text in enumerate((f.priority,f.category,f.name,f.cnpj or '—',f.reason)):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                self.table.setItem(i,j,cell)
        self.filter_rows()

    def filter_rows(self):
        if self.loaded != self.period():
            return
        self.table.clearSelection()
        shown = high = 0
        for i, f in enumerate(self.rows):
            visible = (self.category.currentData() in ('',f.category)
                       and self.priority.currentData() in ('',f.priority)
                       and matches(self.search.text(), f.name+' '+f.reason, f.cnpj))
            self.table.setRowHidden(i,not visible)
            shown += visible
            high += visible and f.priority == 'Alta'
        self.notice.setText(f'{shown} de {len(self.rows)} alertas • {high} de prioridade alta na seleção'
                            if self.rows else 'Nenhum alerta identificado nos dados locais disponíveis.')

    def selection(self):
        i = self.table.currentRow()
        valid = bool(self.table.selectedItems()) and 0 <= i < len(self.rows)
        self.action.setEnabled(valid)
        self.action.setText('Revisar cadastro' if valid and self.rows[i].page == 5 else 'Abrir etapa')

    def go(self, *_):
        i = self.table.currentRow()
        if self.loaded != self.period() or not self.table.selectedItems() or i < 0:
            return
        f = self.rows[i]
        if f.page == 5:
            self.host.edit_registry(False,suggestion=f)
            self.reload()
        else:
            if f.page == 9:
                self.host.history.search_box.setText(f.cnpj)
            if f.page == 13:
                panel = self.host.monthly
                panel.month.setCurrentText(self.month.currentText())
                panel.year.setValue(self.year.value())
                panel.choice.setCurrentIndex(0)
                panel.search.setText(f.cnpj)
            self.open_page(f.page,f.cnpj)
