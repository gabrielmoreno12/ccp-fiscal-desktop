"""Monthly worklist and a wholly separate, offline practice dialog."""
from datetime import datetime
from xp_style import is_dark
import xp_ui
from queue import SimpleQueue, Empty
from threading import Thread

from PySide6.QtCore import Qt, QTimer

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QLineEdit, QSpinBox,
    QPushButton, QFileDialog, QMessageBox)

import closing_month as closing
from exercises import EXERCISES
from stats_ui import label, panel, options
from fiscal_stats import normalized


def category(r):
    if r[-1]=='PDFs localizados':return 'docs'
    if r[4]=='Divergência':return 'diff'
    if r[-1]=='Avaliar envio':return 'ready'
    return 'review'


class PeriodPanel(QWidget):
    review=False
    title='Fechamento mensal'
    def __init__(self,host):
        super().__init__()
        self.host=host
        self.rows=[]
        self.loaded=None
        self.inbox=SimpleQueue()
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.receive)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(22,18,22,16)
        layout.setSpacing(12)
        head=QHBoxLayout()
        head.addWidget(label(self.title,'heading'))
        head.addStretch()
        head.addWidget(label('Competência','statsMuted'))
        self.month=options([(f'{i:02d}',f'{i:02d}') for i in range(1,13)])
        self.month.setCurrentText(host.das_month.currentText())
        self.year=QSpinBox()
        self.year.setRange(min(EXERCISES),max(EXERCISES))
        self.year.setValue(host.das_year.value())
        head.addWidget(self.month)
        head.addWidget(self.year)
        self.refresh=QPushButton('Atualizar')
        self.refresh.setObjectName('primary')
        self.refresh.clicked.connect(self.reload)
        head.addWidget(self.refresh)
        layout.addLayout(head)
        self.notice=label('','statsMuted')
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        self.layout_box=layout

    def period(self):
        return f'{self.month.currentText()}/{self.year.value()}'

    def reload(self):
        self.loaded=None
        self.table.setRowCount(0)
        self.rows=[]
        self.reset_summary()
        self.notice.setText('Conferindo o histórico e os arquivos locais…')
        if self.timer.isActive():
            self.reload_again=True
            return
        self.reload_again=False
        period=self.period()
        path=self.host.registry_path
        output=self.inbox
        review=self.review
        def read():
            try:output.put((period,closing.load_month(path,period,review=review),None))
            except Exception as exc:output.put((period,[],type(exc).__name__))
        self.refresh.setEnabled(False)
        self.timer.start(65)
        Thread(target=read,daemon=True).start()

    def receive(self):
        try:period,rows,error=self.inbox.get_nowait()
        except Empty:return
        self.timer.stop()
        self.refresh.setEnabled(True)
        if period!=self.period() or self.reload_again:
            self.reload()
            return
        if error:
            self.notice.setText(f'Falha ao verificar os dados locais ({error}). Confira o cadastro e clique em Atualizar.')
            return
        self.loaded=period
        self.rows=rows
        self.populate(rows)

    def open_page(self,index,cnpj=''):
        w=self.host
        if index in (6,7):
            w.das_year.setValue(self.year.value())
            w.das_month.setCurrentText(self.month.currentText())
            if w.current_period!=(self.year.value(),self.month.currentText()):
                QMessageBox.warning(self,'Competência','Conclua a operação em andamento antes de mudar o período.')
                return
            if index==6:
                w.das_search.setText(cnpj)
                w.das_filter.setCurrentIndex(0)
        if index==10:w.documents.focus_company(cnpj,self.period())
        w.navigate(index)



class Monthly(PeriodPanel):
    def __init__(self,host):
        super().__init__(host)
        layout=self.layout_box
        cards=QHBoxLayout()
        self.values=[]
        for title in ['Empresas','PDFs localizados','Avaliar envio','Divergências','Outras pendências']:
            frame,box=panel()
            box.addWidget(label(title,'statsMuted'))
            value=label('—','stat')
            if title=='Divergências':value.setObjectName('divergenceStat')
            self.values.append(value)
            box.addWidget(value)
            cards.addWidget(frame,1)
        layout.addLayout(cards)
        self.progress=xp_ui.Progress()
        self.progress.setRange(0,100)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        bar=QHBoxLayout()
        self.search=QLineEdit()
        self.search.setPlaceholderText('Buscar empresa ou CNPJ')
        self.search.setClearButtonEnabled(True)
        self.choice=options([('','Todas as empresas'),('open','Todas as pendências'),('review','Outras pendências'),
                             ('diff','Divergências'),('ready','Avaliar envio'),('docs','PDFs localizados')])
        self.csv=QPushButton('Exportar CSV')
        self.csv.clicked.connect(self.export)
        demo=QPushButton('Simular lote')
        demo.clicked.connect(self.demo)
        bar.addWidget(self.search,1)
        for w in (self.choice,self.csv,demo):bar.addWidget(w)
        layout.addLayout(bar)
        import slate_ui
        self.table=QTableWidget(0,len(closing.HEADERS))
        self.table.setItemDelegate(slate_ui.TintedRows(self.table))
        self.table.setHorizontalHeaderLabels(closing.HEADERS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        xp_ui.company_rows(self.table)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setMinimumSectionSize(75)
        self.table.horizontalHeader().setSortIndicator(0,Qt.SortOrder.AscendingOrder)
        self.table.cellDoubleClicked.connect(self.go)
        layout.addWidget(self.table,1)
        xp_ui.selection_bar(self.table,layout)
        self.footer=label('','statsMuted')
        self.footer.setWordWrap(True)
        layout.addWidget(self.footer)
        buttons=QHBoxLayout()
        for title,fn in [('Preparar consulta em lote',self.prepare),
                         ('Conferência de DAS',lambda:self.open_page(6)),
                         ('PGDAS-D',lambda:self.open_page(7)),('Documentos',lambda:self.open_page(10))]:
            b=QPushButton(title)
            b.clicked.connect(fn)
            buttons.addWidget(b)
        buttons.insertStretch(0)
        layout.addLayout(buttons)
        self.search.textChanged.connect(self.filter_rows)
        self.choice.currentIndexChanged.connect(self.filter_rows)
        self.month.currentIndexChanged.connect(self.reload)
        self.year.valueChanged.connect(self.reload)
        self.csv.setEnabled(False)

    def reset_summary(self):
        self.footer.clear()
        self.csv.setEnabled(False)
        for value in self.values:value.setText('—')
        self.progress.setValue(0)

    def populate(self,rows):
        counts=[len(rows)]+[sum(category(r)==key for r in rows) for key in ('docs','ready','diff','review')]
        for widget,n in zip(self.values,counts):widget.setText(str(n))
        self.progress.setValue(int(counts[1]*100/max(1,len(rows))))
        self.notice.setText((f'{counts[1]} de {len(rows)} empresas com recibo e guia localizados sem alertas do painel  ·  '+datetime.now().strftime('%H:%M')
                             if rows else 'Cadastre empresas ou importe os relatórios SN para acompanhar o fechamento.'))
        import slate_ui
        dark=is_dark(self.host.theme.currentText())
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,value in enumerate(row):
                cell=QTableWidgetItem(value)
                if j in (2,3) and value.isdigit():cell.setData(Qt.ItemDataRole.DisplayRole,int(value))
                cell.setToolTip(value)
                if j>=2 and j<7:cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if j==7:
                    font=cell.font()
                    font.setBold(True)
                    cell.setFont(font)
                if row[4]=='Divergência' or value=='OK':
                    cell.setData(Qt.ItemDataRole.UserRole,'divergence' if row[4]=='Divergência' else 'match')
                    slate_ui.tint(cell,dark)
                self.table.setItem(i,j,cell)
        self.table.setSortingEnabled(True)
        self.filter_rows()

    def at(self,index):
        return tuple(self.table.item(index,col).text() for col in range(len(closing.HEADERS)))

    def visible(self):
        return [self.at(i) for i in range(self.table.rowCount()) if not self.table.isRowHidden(i)]

    def filter_rows(self):
        term=normalized(self.search.text().strip())
        digits=''.join(c for c in term if c.isdigit())
        key=self.choice.currentData()
        visible=0
        for i in range(self.table.rowCount()):
            r=self.at(i)
            matches=term in normalized(r[0]) or bool(digits and digits in r[1] and not any(c.isalpha() for c in term))
            show=matches and (not key or category(r)==key or (key=='open' and category(r)!='docs'))
            self.table.setRowHidden(i,not show)
            if not show:xp_ui.deselect_row(self.table,i)
            visible+=show
        self.csv.setEnabled(bool(visible and self.loaded==self.period()))
        self.footer.setText(f'{visible} empresa(s) exibida(s) · XMLs da última exportação. O painel verifica a presença dos PDFs do mesmo pacote. Não comprova transmissão ou pagamento. Dê dois cliques para abrir a etapa.')

    def export(self):
        if self.loaded!=self.period():return
        path,_=QFileDialog.getSaveFileName(self,'Salvar lista filtrada','Fechamento-'+self.period().replace('/','-')+'.csv','CSV (*.csv)')
        if not path:return
        try:closing.export(path,self.loaded,self.visible())
        except OSError:QMessageBox.warning(self,'Fechamento','Não foi possível gravar o arquivo.')

    def go(self,row,col):
        r=self.at(row)
        if r[1]=='—':return self.open_page(5)
        if col in (5,6) or r[7] in ('Conferir PDFs','PDFs localizados'):return self.open_page(10,r[1])
        if r[7] in ('Avaliar envio','Na fila de retomada','Verificar tentativa no e-CAC','Em processamento'):
            return self.open_page(7)
        if r[7]=='Consultar NFS-e':return self.prepare()
        self.open_page(6,r[1])

    def prepare(self):
        w=self.host
        if self.loaded!=self.period() or w.busy or not w.batch_input.isEnabled():return
        indices=sorted(i.row() for i in self.table.selectionModel().selectedRows() if not self.table.isRowHidden(i.row()))
        ids=[self.at(i)[1] for i in indices if self.at(i)[1].isdigit()]
        if not ids:
            QMessageBox.information(self,'Consulta','Selecione empresas com CNPJ na tabela.')
            return
        if w.batch_input.toPlainText().strip() and QMessageBox.question(self,'Consulta','Substituir a lista da Consulta em lote pelas empresas selecionadas?',
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        w.batch_input.setPlainText('\n'.join(ids))
        w.batch_year.setValue(self.year.value())
        w.batch_month.setCurrentText(self.month.currentText())
        w.batch_operation.setCurrentIndex(0)
        w.navigate(3)

    def demo(self):
        import bridge_job
        if self.host.lot_pending() or bridge_job.active():
            QMessageBox.information(self,'Treinamento','Encerre o processo real antes de simular.')
            return
        from practice import Practice
        dialog=Practice(self)
        dialog.exec()
        dialog.deleteLater()
