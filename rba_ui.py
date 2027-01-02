"""Monthly RBA import, comparison and local history."""
import json
from pathlib import Path
from queue import SimpleQueue, Empty
from threading import Thread

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QTableWidget, QTableWidgetItem, QFileDialog, QPlainTextEdit,
    QDialog, QDialogButtonBox, QFormLayout, QMessageBox, QAbstractItemView, QApplication)

import rba
import registry
import rba_audit


class Panel(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.rows, self.evidence = [], []
        self.stamp = ''
        self.queue = SimpleQueue()
        self.dirty = False
        self.busy = False
        layout = QVBoxLayout(self)
        title = QLabel('Conferência de RBA · Histórico, RBT12 e Fator R')
        title.setObjectName('heading')
        layout.addWidget(title)
        layout.addWidget(QLabel('Referência PGDAS-D · Diferença = PGDAS-D − Domínio · Valores em reais'))
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.period = QLineEdit(host.das_month.currentText()+'/'+str(host.das_year.value()))
        self.period.setInputMask('00/0000')
        self.period.setMaximumWidth(100)
        bar.addWidget(QLabel('Competência'))
        bar.addWidget(self.period)
        self.imports = []
        for label, source in [('Importar SN Domínio', 'dominio'), ('Importar declarações PGDAS-D', 'pgdas')]:
            button = QPushButton(label)
            button.clicked.connect(lambda _, s=source: self.import_source(s))
            bar.addWidget(button)
            self.imports.append(button)
        self.process = QPushButton('Conferir / reprocessar')
        self.process.clicked.connect(self.run)
        bar.addWidget(self.process)
        self.history = QComboBox()
        self.history.currentIndexChanged.connect(self.load_run)
        history_bar = QHBoxLayout()
        layout.addLayout(history_bar)
        history_bar.addWidget(self.history, 1)
        self.edit_button = QPushButton('Editar RBA')
        self.edit_button.clicked.connect(self.edit_rba)
        history_bar.addWidget(self.edit_button)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.filter = QComboBox()
        self.filter.addItems(['Todas', 'Divergente', 'Sem diferença', 'Pendente'])
        self.filter.currentTextChanged.connect(self.render)
        actions.addWidget(self.filter)
        self.audit_filter = QComboBox()
        self.audit_filter.addItems(['Toda auditoria', 'Divergente', 'Incompleta', 'Conferida', 'Reprocessar'])
        self.audit_filter.currentTextChanged.connect(self.render)
        actions.addWidget(self.audit_filter)
        export = QPushButton('Exportar TXT')
        export.clicked.connect(self.export)
        actions.addWidget(export)
        metadata = QPushButton('Importar andamento da coleta')
        metadata.clicked.connect(self.import_metadata)
        actions.addWidget(metadata)
        self.imports.append(metadata)
        reset = QPushButton('Novo lote')
        reset.clicked.connect(self.reset)
        actions.addWidget(reset)
        self.imports.append(reset)
        collect = QPushButton('Preparar coleta no Chrome')
        collect.clicked.connect(self.collect)
        actions.addWidget(collect)
        layout.addWidget(QLabel('Após a coleta, importe os PDFs e o andamento. Para retificações, selecione novamente os PDFs PGDAS-D e reprocesse.'))
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, 15)
        import slate_ui
        self.table.setItemDelegate(slate_ui.TintedRows(self.table))
        self.table.setHorizontalHeaderLabels(['Empresa','CNPJ matriz','RBA Domínio','RBA PGDAS-D','Diferença','Situação RBA','Alteração','Auditoria','1ª diferença','RBT12 PGDAS-D calculada','Fator R PGDAS-D','Motivo','DAS sim. Domínio','DAS sim. PGDAS-D','Impacto no DAS'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.currentCellChanged.connect(self.detail)
        self.table.cellDoubleClicked.connect(lambda _, col: self.edit_rba() if col == 2 else None)
        layout.addWidget(self.table, 1)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(285)
        from PySide6.QtGui import QFontDatabase
        self.details.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        layout.addWidget(self.details)
        self.period.textChanged.connect(self.refresh_history)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.consume)
        self.timer.start(100)
        self.refresh_history()

    def refresh_history(self, *_):
        if self.busy:
            return
        self.evidence, self.rows, self.stamp = [], [], ''
        try:
            runs = rba.history(self.period.text())
            self.history.blockSignals(True)
            self.history.clear()
            for run in runs:
                self.history.addItem(run['stamp'], run)
            self.history.blockSignals(False)
            self.load_run()
        except Exception as exc:
            self.summary.setText(str(exc))

    def load_run(self, *_):
        run = self.history.currentData() or {}
        self.rows, self.stamp = run.get('rows', []), run.get('stamp', '')
        self.dirty = False
        self.evidence = [s for row in self.rows for s in row['sources']]
        self.render()

    def set_busy(self, busy):
        self.busy = busy
        self.period.setEnabled(not busy)
        self.history.setEnabled(not busy)
        self.process.setEnabled(not busy)
        self.edit_button.setEnabled(not busy)
        for button in self.imports:
            button.setEnabled(not busy)

    def reset(self):
        self.history.setCurrentIndex(-1)
        self.load_run()

    def import_source(self, source):
        paths, _ = QFileDialog.getOpenFileNames(self, 'Selecionar PDFs da competência', '', 'PDF (*.pdf)')
        if not paths:
            return
        self.set_busy(True)
        self.summary.setText('Lendo PDFs…')
        def worker():
            records = [rba.import_pdf(path, source) for path in paths]
            self.queue.put((source, records))
        Thread(target=worker, daemon=True).start()

    def consume(self):
        try:
            source, records = self.queue.get_nowait()
        except Empty:
            return
        # Replacing one company's evidence must retain the rest of the batch.
        incoming = {r.get('cnpj') for r in records if r.get('period') == self.period.text()}
        self.evidence = [r for r in self.evidence if r['source'] != source or
                         (r.get('period') == self.period.text() and r.get('cnpj') not in incoming)] + records
        self.dirty = True
        self.set_busy(False)
        self.summary.setText(f'{len(records)} PDF(s) importado(s). Clique em Conferir / reprocessar.')

    def run(self):
        try:
            period = self.period.text()
            roster = registry.load(self.host.registry_path)
            selected = {r.get('cnpj') for r in self.evidence if r.get('period') == period}
            if self.evidence:
                roster = [r for r in roster if r['cnpj'] in selected]
            previous = rba_audit.latest(period)
            prior = [months[period] for months in previous.values() if period in months]
            self.rows = rba.compare(period, self.evidence, roster, prior)
            for row in self.rows:
                if 'dominio' in row:
                    row['audit'] = rba_audit.audit(period, row, previous.get(row['cnpj'], {}))
            self.stamp = rba.save(period, self.rows)
            self.refresh_history()
        except Exception as exc:
            QMessageBox.warning(self, 'Conferência RBA', str(exc))

    def edit_rba(self):
        if self.busy:
            return
        item = self.table.item(self.table.currentRow(), 0)
        row = item.data(Qt.ItemDataRole.UserRole + 1) if item else {}
        if self.dirty or self.history.currentIndex() != 0:
            QMessageBox.information(self, 'Editar RBA', 'Processe as importações e selecione a conferência mais recente.')
            return
        if not rba.can_edit(row):
            QMessageBox.information(self, 'Editar RBA', 'Selecione uma empresa identificada e sem conflito nos PDFs do Domínio.')
            return
        period = self.period.text()
        run_id = self.history.currentData()['id']
        dialog = QDialog(self)
        dialog.setWindowTitle('Editar RBA · ' + period)
        form = QFormLayout(dialog)
        form.addRow('Empresa', QLabel(row['name'] + ' · ' + row['cnpj']))
        form.addRow('Domínio original', QLabel(rba.money((row.get('dominio') or {}).get('RBA'))))
        form.addRow('PGDAS-D', QLabel(rba.money((row.get('pgdas') or {}).get('RBA'))))
        value = QLineEdit(rba.money(rba.effective(row)) if rba.effective(row) is not None else '')
        value.setPlaceholderText('12.345,67')
        value.selectAll()
        form.addRow('RBA para conferência (R$)', value)
        note = QLineEdit(row.get('manual', {}).get('note', ''))
        note.setMaxLength(200)
        form.addRow('Motivo (opcional)', note)
        form.addRow(QLabel('Ajuste local. Preserva os PDFs, as receitas mensais e a declaração transmitida.'))
        buttons = QDialogButtonBox()
        buttons.addButton('Salvar ajuste', QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton('Cancelar', QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        if row.get('manual'):
            restore = buttons.addButton('Remover ajuste', QDialogButtonBox.ButtonRole.ActionRole)
            restore.clicked.connect(lambda: dialog.done(2))
        form.addRow(buttons)
        while True:
            result = dialog.exec()
            if result not in (1, 2):
                return
            try:
                rba.adjust(period, run_id, row['cnpj'], None if result == 2 else value.text(), note.text())
                break
            except rba.InvalidAmount as exc:
                QMessageBox.warning(self, 'Editar RBA', str(exc))
            except (ValueError, OSError, rba.sqlite3.Error) as exc:
                QMessageBox.warning(self, 'Editar RBA', str(exc))
                return
        self.refresh_history()
        self.filter.setCurrentIndex(0)
        self.audit_filter.setCurrentIndex(0)
        for i in range(self.table.rowCount()):
            if self.table.item(i, 1).text() == row['cnpj']:
                self.table.setCurrentCell(i, 2)
                break

    def render(self, *_):
        self.table.setRowCount(0)
        for row in self.rows:
            if self.filter.currentText() not in ('Todas', row['status']):
                continue
            audit = row.get('audit', {})
            state = audit.get('state', 'Reprocessar')
            if self.audit_filter.currentText() not in ('Toda auditoria', state):
                continue
            i = self.table.rowCount()
            self.table.insertRow(i)
            p = row.get('pgdas') or {}
            values = [row['name'],row['cnpj'],rba.money(rba.effective(row)) + (' · manual' if row.get('manual') else ''),rba.money(p.get('RBA')),
                      rba.money(row['diff'], True),row['status'],row.get('change',''),state,
                      audit.get('first',''),rba.money(audit.get('totals',{}).get('pgdas')),
                      audit.get('factor',''),row['reason'],rba.money(audit.get('estimates',{}).get('dominio')),
                      rba.money(audit.get('estimates',{}).get('pgdas')),rba.money(audit.get('impact'), True)]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole + 1, row)
                import slate_ui
                import xp_style
                kind = {'Divergente':'diff','Sem diferença':'completed','Pendente':'retained'}[row['status']]
                if 7 <= col <= 10:
                    kind = {'Divergente':'diff','Conferida':'completed'}.get(state,'retained')
                item.setData(Qt.ItemDataRole.UserRole, kind)
                slate_ui.tint(item, xp_style.is_dark(self.host.theme.currentText()))
                item.setToolTip(rba.manual_text(row) if col == 2 and row.get('manual') else value)
                self.table.setItem(i, col, item)
        self.table.resizeColumnsToContents()
        counts = [f"{state}: {sum(r['status']==state for r in self.rows)}" for state in ('Divergente','Sem diferença','Pendente')]
        counts.append('Alertas de auditoria: ' + str(sum(bool(r.get('audit',{}).get('issues')) for r in self.rows)))
        self.summary.setText(' · '.join(counts))
        self.details.clear()

    def detail(self, row, *_):
        item = self.table.item(row, 0)
        if item:
            record = item.data(Qt.ItemDataRole.UserRole + 1)
            self.details.setPlainText('\n'.join(line for line in record.get('audit', {}).get('lines', []) if line != rba.manual_text(record)) + '\n' +
                                      rba.export(self.period.text(), [dict(record, audit={})], self.stamp))

    def export(self):
        if not self.stamp:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Exportar conferência', 'Conferencia-RBA-'+self.period.text().replace('/','-')+'.txt', 'Texto (*.txt)')
        if path:
            try:
                Path(path).write_text(rba.export(self.period.text(), self.rows, self.stamp), encoding='utf-8')
            except OSError as exc:
                QMessageBox.warning(self, 'Exportar TXT', str(exc))

    def import_metadata(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Andamento exportado pela Bridge', '', 'JSON (*.json)')
        if not path:
            return
        try:
            import re
            data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
            if data['period'] != self.period.text():
                raise ValueError('Andamento de outra competência')
            records = []
            for entry in data['empresas']:
                cnpj, number = entry['cnpj'], entry.get('number')
                if not re.fullmatch(r'\d{14}', cnpj):
                    raise ValueError('CNPJ incompatível no andamento')
                if not number:
                    if entry.get('missing') is True:
                        records.append(dict(cnpj=cnpj, period=data['period'], path=path,
                                            source='portal-index', missing=True))
                    continue
                prefix = cnpj[:8] + data['period'][3:] + data['period'][:2]
                if not re.fullmatch(prefix + r'\d{3}', number):
                    raise ValueError('Número da declaração incompatível')
                from datetime import datetime
                date = entry.get('transmission')
                records.append(dict(cnpj=cnpj, number=number, period=data['period'], path=path,
                                    source='portal-index',
                                    transmission=datetime.strptime(date,'%d/%m/%Y %H:%M:%S').isoformat() if date else None))
            self.evidence = [r for r in self.evidence if r['source'] != 'portal-index'] + records
            self.dirty = True
            self.summary.setText('Andamento importado. Reprocesse para conferir a última declaração da consulta.')
        except (OSError, ValueError, KeyError, TypeError) as exc:
            QMessageBox.warning(self, 'Andamento', str(exc))

    def collect(self):
        period = self.period.text()
        try:
            import re
            if not re.fullmatch(rba.PERIOD, period):
                raise ValueError('Confira a competência')
            companies = {r['cnpj']:r['alias'] for r in registry.load(self.host.registry_path) if r.get('cnpj')}
            selected = {r['cnpj']: companies.get(r['cnpj'], r.get('name', r['cnpj']))
                        for r in self.evidence if r.get('cnpj') and r.get('period') == period}
            companies = selected or companies
            if not companies:
                raise ValueError('Importe o SN ou cadastre empresas para preparar a coleta')
            path, _ = QFileDialog.getSaveFileName(self, 'Salvar fila de consulta', 'fila-rba-'+period.replace('/','-')+'.json', 'JSON (*.json)')
            if path:
                from bridge_control import write
                write(Path(path), dict(period=period, empresas=[dict(cnpj=c,name=n) for c,n in sorted(companies.items())]))
                QMessageBox.information(self, 'Coleta RBA', 'Na Bridge, abra Conferência RBA, importe esta fila e selecione a aba autenticada. Após baixar as declarações, importe os PDFs nesta tela. CAPTCHA ou sessão expirada permitem retomar a fila no painel.')
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Coleta RBA', str(exc))


def company_menu(host, grid, pos, toggle):
    from PySide6.QtWidgets import QMenu
    index = grid.indexAt(pos)
    if not index.isValid():
        return
    item = host.das_table.item(index.row(), 0)
    from app import DAS_RECORD
    record = item.data(DAS_RECORD) if item else None
    if not record:
        return
    import re
    text = record[0]
    match = re.search(r'^CNPJ: (\d{14})$', text, re.M)
    if not match:
        return
    cnpj = match[1]
    menu = QMenu()
    copy = menu.addAction('Copiar CNPJ')
    metrics = menu.addAction('Indicadores e-CAC · RBA, RBAA e RBT12')
    selected = menu.exec(grid.viewport().mapToGlobal(pos))
    if selected == copy:
        QApplication.clipboard().setText(cnpj)
    elif selected == metrics:
        host.das_table.setCurrentCell(index.row(),0)
        toggle.setChecked(True)
        period = host.das_month.currentText()+'/'+str(host.das_year.value())
        try:
            runs = rba.history(period)
            rows = [r for run in runs for r in run['rows'] if r['cnpj']==cnpj and 'dominio' in r][:1]
            row = next((r for r in rows if r['cnpj']==cnpj and r.get('pgdas')), None)
            lines = ['Indicadores e-CAC · '+cnpj+' · '+period]
            if row:
                data = row['pgdas']
                lines += [code+' · R$ '+rba.money(data.get(code)) for code in ('RBA','RBAA','RBT12')]
                lines += ['Declaração · '+str(data.get('number') or 'Não informado'),
                          'Transmissão · '+str(data.get('transmission') or 'Não informada'),
                          'Fonte · '+data['path'], 'Conferência · '+next(run['stamp'] for run in runs if row in run['rows'])]
                lines.extend(row.get('audit', {}).get('lines', []))
            else:
                lines += ['Importe a declaração transmitida e processe a Conferência RBA para esta competência.']
            host.das_detail.setPlainText('\n'.join(lines))
        except (OSError, ValueError, rba.sqlite3.Error) as exc:
            host.das_detail.setPlainText(str(exc))
