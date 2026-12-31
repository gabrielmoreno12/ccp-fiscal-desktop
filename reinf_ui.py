"""EFD-Reinf R-2099 batch screen. Fiscal I/O stays on a worker thread."""
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

import credentials
import registry
from batch import Control
from reinf_api.engine import ProductionBlocked, resolve_environment
from reinf_api.lote import execute_batch, pending_companies, registered_companies
from reinf_api.procuracao import display_error
from reinf_api import store
from reinf_api.identity import competencia_ok, contribuinte_nr_insc, classify_inscricao
import xp_ui

PAGE_INDEX = 16
STATUS_LABEL = {
    'accepted': 'Aceito',
    'already_exists': 'Aceito',
    'rejected': 'Rejeitado',
    'uncertain': 'Incerto — consultar',
    'processing': 'Processando',
    'Pendente R-1000': 'Pendente R-1000',
    'failed': 'Falha',
    'cancelled': 'Cancelada / pendente',
    'desmarcada': 'Desmarcada',
    'pending': 'Pendente',
}


class PdfWorker(QThread):
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, companies, selected, cfg, base, parent=None):
        super().__init__(parent)
        self.companies = companies
        self.selected = selected
        self.cfg = cfg
        self.base = base

    def run(self):
        from reinf_api.lote import resume_pdf_only
        try:
            results = resume_pdf_only(
                self.companies, self.cfg, selected=self.selected, base=self.base)
            self.finished_ok.emit(results)
        except Exception as exc:
            from batch import Cancelled
            from reinf_api.store import LeaseBusy, StoreError
            if isinstance(exc, Cancelled):
                self.finished_ok.emit({'cancelled': True})
            elif isinstance(exc, (LeaseBusy, StoreError)):
                self.failed.emit(str(exc))
            else:
                self.failed.emit(type(exc).__name__)


class BatchWorker(QThread):
    progressed = Signal(object)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, companies, selected, cfg, base, resume, parent=None):
        super().__init__(parent)
        self.companies = companies
        self.selected = selected
        self.cfg = cfg
        self.base = base
        self.resume = resume

    def run(self):
        try:
            results = execute_batch(
                self.companies, self.cfg, selected=self.selected, base=self.base,
                resume=self.resume, emit_fn=self.progressed.emit,
                log=self.cfg.get('log'))
            self.finished_ok.emit(results)
        except ProductionBlocked as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            from batch import Cancelled
            from reinf_api.store import LeaseBusy, StoreError
            if isinstance(exc, Cancelled):
                self.finished_ok.emit({'cancelled': True})
            elif isinstance(exc, (LeaseBusy, StoreError, ProductionBlocked)):
                self.failed.emit(str(exc))
            else:
                self.failed.emit(type(exc).__name__)
        finally:
            self.cfg['password'] = ''


def _previous_competence():
    previous = date.today().replace(day=1) - timedelta(days=1)
    return previous.year, previous.month


def build(window):
    page = QWidget()
    window.stack.addWidget(page)
    layout = QVBoxLayout(page)
    heading = QLabel('EFD-Reinf')
    heading.setObjectName('heading')
    layout.addWidget(heading)

    window.reinf_env_banner = QLabel()
    window.reinf_env_banner.setObjectName('reinfEnvBanner')
    window.reinf_env_banner.setWordWrap(True)
    layout.addWidget(window.reinf_env_banner)

    hint = QLabel(
        'Fecha a competência sem movimento (R-2099) de todas as empresas cadastradas, '
        'com o certificado do procurador do perfil selecionado. O ideContri de cada evento '
        'é o da empresa cliente. Produção permanece bloqueada até liberação explícita nesta sessão.')
    hint.setWordWrap(True)
    layout.addWidget(hint)

    form = QHBoxLayout()
    year, month = _previous_competence()
    window.reinf_month = QComboBox()
    window.reinf_month.addItems([f'{i:02d}' for i in range(1, 13)])
    window.reinf_month.setCurrentIndex(month - 1)
    window.reinf_year = QSpinBox()
    window.reinf_year.setRange(2018, 2100)
    window.reinf_year.setValue(year)
    window.reinf_profile = QComboBox()
    window.reinf_profile.addItems(list(window.profiles))
    window.reinf_profile.setCurrentText(window.active_profile)
    form.addWidget(QLabel('Mês'))
    form.addWidget(window.reinf_month)
    form.addWidget(QLabel('Ano'))
    form.addWidget(window.reinf_year)
    form.addWidget(QLabel('Procurador'))
    form.addWidget(window.reinf_profile, 1)
    layout.addLayout(form)

    window.reinf_search = QLineEdit()
    window.reinf_search.setPlaceholderText('Filtrar por código ou apelido')
    layout.addWidget(window.reinf_search)

    window.reinf_table = QTableWidget(0, 11)
    window.reinf_table.setHorizontalHeaderLabels(
        ['Enviar', 'Código', 'Apelido', 'CNPJ', 'R-1000', 'Envio', 'Recibo', 'Protocolo',
         'PDF', 'Caminho do PDF', 'Motivo'])
    window.reinf_table.verticalHeader().hide()
    window.reinf_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    window.reinf_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    window.reinf_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
    window.reinf_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
    xp_ui.company_rows(window.reinf_table)
    layout.addWidget(window.reinf_table, 1)

    buttons = QHBoxLayout()
    window.reinf_go = QPushButton('Enviar R-2099 sem movimento')
    window.reinf_go.setObjectName('primary')
    window.reinf_resume = QPushButton('Retomar pendentes')
    window.reinf_resume_pdf = QPushButton('Retomar PDFs pendentes')
    window.reinf_cancel = QPushButton('Cancelar')
    window.reinf_cancel.setEnabled(False)
    window.reinf_mark = QPushButton('Marcar R-1000 já vigente na Receita')
    window.reinf_refresh = QPushButton('Atualizar lista')
    window.reinf_unlock_prod = QPushButton('Habilitar Produção')
    window.reinf_open_pdf = QPushButton('Abrir pasta dos PDFs')
    window.reinf_open_pdf.setEnabled(False)
    for widget in (window.reinf_go, window.reinf_resume, window.reinf_resume_pdf, window.reinf_cancel,
                   window.reinf_mark, window.reinf_refresh, window.reinf_unlock_prod, window.reinf_open_pdf):
        buttons.addWidget(widget)
    buttons.addStretch()
    layout.addLayout(buttons)

    window.reinf_progress = xp_ui.Progress()
    window.reinf_progress.setRange(0, 1)
    window.reinf_progress.setValue(0)
    layout.addWidget(window.reinf_progress)
    window.reinf_status = QLabel('Aguardando')
    window.reinf_status.setWordWrap(True)
    layout.addWidget(window.reinf_status)

    window.reinf_worker = None
    window.reinf_control = None
    window.reinf_busy = False
    window.reinf_rows = []
    window.reinf_allow_production = False

    window.reinf_go.clicked.connect(lambda: start_batch(window, False))
    window.reinf_resume.clicked.connect(lambda: start_batch(window, True))
    window.reinf_resume_pdf.clicked.connect(lambda: resume_pdfs(window))
    window.reinf_cancel.clicked.connect(lambda: cancel_batch(window))
    window.reinf_mark.clicked.connect(lambda: mark_r1000(window))
    window.reinf_refresh.clicked.connect(lambda: refresh_table(window))
    window.reinf_unlock_prod.clicked.connect(lambda: unlock_production(window))
    window.reinf_open_pdf.clicked.connect(lambda: open_pdf_folder(window))
    window.reinf_table.itemSelectionChanged.connect(lambda: refresh_open_pdf(window))
    window.reinf_month.currentIndexChanged.connect(lambda *_: refresh_table(window))
    window.reinf_year.valueChanged.connect(lambda *_: refresh_table(window))
    window.reinf_search.textChanged.connect(lambda *_: apply_filter(window))
    refresh_banner(window)
    refresh_table(window)


def competencia_atual(window):
    return competencia_ok(f'{window.reinf_year.value():04d}-{window.reinf_month.currentText()}')


def mask_cnpj(cnpj):
    digits = ''.join(ch for ch in str(cnpj or '') if ch.isdigit())
    if len(digits) != 14:
        return '**.***.***/****-**'
    return digits[:2] + '.***.***/****-' + digits[-2:]


def current_env(window):
    if getattr(window, 'reinf_allow_production', False):
        return 'producao'
    return 'restrita'


def refresh_banner(window):
    env_name = current_env(window)
    env, tp_amb = resolve_environment({
        'reinf_env': env_name,
        'allow_production': True if env_name == 'producao' else False,
    })
    if env == 'producao':
        text = (
            f'Ambiente: PRODUÇÃO (tpAmb={tp_amb}). '
            'Liberação válida só nesta sessão e neste lote. '
            'Somente as empresas marcadas serão enviadas.'
        )
        window.reinf_env_banner.setStyleSheet(
            'background:#7a1f1f;color:#fff;padding:8px;font-weight:700;')
    else:
        text = (
            f'Ambiente: Produção Restrita (tpAmb={tp_amb}). '
            'Produção bloqueada por padrão; só allow_production is True libera. '
            'A Produção Restrita não aceita certificado de procurador (manual v2.8, item 8.1).'
        )
        window.reinf_env_banner.setStyleSheet(
            'background:#1f3a5f;color:#fff;padding:8px;font-weight:600;')
    if window.reinf_env_banner.text() != text:
        window.reinf_env_banner.setText(text)


def confirm_production(window, competencia, selected_rows):
    dialog = QDialog(window)
    dialog.setWindowTitle('Confirmar PRODUÇÃO')
    layout = QVBoxLayout(dialog)
    title = QLabel('PRODUÇÃO')
    title.setStyleSheet('background:#7a1f1f;color:#fff;padding:10px;font-size:20px;font-weight:800;')
    layout.addWidget(title)
    layout.addWidget(QLabel('Competência: ' + competencia))
    layout.addWidget(QLabel('Empresas selecionadas: ' + str(len(selected_rows))))
    listing = QLabel('\n'.join(
        (row.get('code') or '') + '  ' + mask_cnpj(row.get('cnpj'))
        for row in selected_rows
    ) or '(nenhuma)')
    listing.setWordWrap(True)
    layout.addWidget(listing)
    layout.addWidget(QLabel('Digite PRODUCAO para confirmar o envio em PRODUÇÃO.'))
    typed = QLineEdit()
    typed.setObjectName('reinfProdConfirm')
    layout.addWidget(typed)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
    typed.textChanged.connect(
        lambda text: buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(text.strip() == 'PRODUCAO'))
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    return dialog.exec() == QDialog.DialogCode.Accepted and typed.text().strip() == 'PRODUCAO'


def unlock_production(window):
    if window.reinf_busy or window.busy or window.update_busy:
        return
    competencia = competencia_atual(window)
    selected = set(selected_cnpjs(window))
    rows = [item for item in window.reinf_rows if item['cnpj'] in selected]
    if not rows:
        QMessageBox.warning(window, 'EFD-Reinf', 'Selecione ao menos uma empresa antes de habilitar Produção.')
        return
    if not confirm_production(window, competencia, rows):
        window.reinf_allow_production = False
        refresh_banner(window)
        return
    window.reinf_allow_production = True
    refresh_banner(window)
    window.reinf_status.setText('Produção liberada só nesta sessão. O próximo lote usa PRODUÇÃO.')


def lock_production(window):
    window.reinf_allow_production = False
    refresh_banner(window)


def _header(cnpj):
    tp, nr = classify_inscricao(cnpj, 1)
    return contribuinte_nr_insc(nr, tp)


def refresh_table(window):
    if window.reinf_busy:
        return
    env, _tp = resolve_environment({
        'reinf_env': current_env(window),
        'allow_production': bool(getattr(window, 'reinf_allow_production', False)),
    })
    competencia = competencia_atual(window)
    companies = registered_companies(window.registry_path)
    window.reinf_rows = companies
    table = window.reinf_table
    table.setRowCount(len(companies))
    for row, item in enumerate(companies):
        header = _header(item['cnpj'])
        saved = store.batch_item(competencia, env, header, window.base)
        vigente = (store.r1000_vigente(header, competencia, window.base)
                   or store.r1000_consulta_vigente(header, competencia, window.base)
                   or store.r1000_marcado(header, competencia, window.base))
        check = QCheckBox()
        selected = True if not saved else bool(saved.get('selected', 1))
        if saved and saved.get('status') == 'desmarcada':
            selected = False
        check.setChecked(selected)
        table.setCellWidget(row, 0, check)
        table.setItem(row, 1, QTableWidgetItem(item['code']))
        table.setItem(row, 2, QTableWidgetItem(item['alias']))
        table.setItem(row, 3, QTableWidgetItem(item['cnpj']))
        table.setItem(row, 4, QTableWidgetItem('Vigente' if vigente else 'Não confirmado'))
        status = (saved or {}).get('status') or 'pending'
        table.setItem(row, 5, QTableWidgetItem(STATUS_LABEL.get(status, status)))
        table.setItem(row, 6, QTableWidgetItem((saved or {}).get('receipt') or ''))
        table.setItem(row, 7, QTableWidgetItem((saved or {}).get('protocol') or ''))
        pdf_status = (saved or {}).get('pdf_status') or ''
        table.setItem(row, 8, QTableWidgetItem(pdf_status))
        table.setItem(row, 9, QTableWidgetItem((saved or {}).get('pdf_path') or ''))
        reason = display_error((saved or {}).get('error') or (saved or {}).get('pdf_error')) or ''
        table.setItem(row, 10, QTableWidgetItem(reason))
    apply_filter(window)
    refresh_banner(window)
    refresh_open_pdf(window)


def pdf_folder_for_row(window):
    row = window.reinf_table.currentRow()
    if row < 0 or row >= len(window.reinf_rows):
        return None
    item = window.reinf_rows[row]
    dest = window.fields['out'].text() if window.fields.get('out') else ''
    if not dest:
        return None
    folder = registry.target(dest, item['cnpj'], registry.folder_map(registry.load(window.registry_path)))
    month = folder / competencia_atual(window)
    return month if month.is_dir() else None


def refresh_open_pdf(window):
    folder = pdf_folder_for_row(window)
    window.reinf_open_pdf.setEnabled(bool(folder))


def open_pdf_folder(window):
    folder = pdf_folder_for_row(window)
    if not folder:
        return
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def apply_filter(window):
    query = window.reinf_search.text().casefold().strip()
    table = window.reinf_table
    for row in range(table.rowCount()):
        blob = ' '.join(
            table.item(row, col).text() for col in (1, 2, 3) if table.item(row, col)
        ).casefold()
        table.setRowHidden(row, bool(query) and query not in blob)


def selected_cnpjs(window):
    chosen = []
    for row, item in enumerate(window.reinf_rows):
        widget = window.reinf_table.cellWidget(row, 0)
        if widget is not None and widget.isChecked():
            chosen.append(item['cnpj'])
    return chosen


def _password_for(window, profile):
    if profile == window.active_profile and window.fields.get('password'):
        typed = window.fields['password'].text()
        if typed:
            return typed
    session = window.session_passwords.get(profile)
    if session:
        return session
    try:
        return credentials.profile_password_or_empty(profile, window.profiles.get(profile) or {})
    except Exception:
        return ''


def start_batch(window, resume):
    if window.reinf_busy or window.busy or window.update_busy:
        lock_production(window)
        return
    try:
        env_name = current_env(window)
        allow = bool(getattr(window, 'reinf_allow_production', False))
        resolve_environment({'reinf_env': env_name, 'allow_production': allow})
        competencia = competencia_atual(window)
        companies = registered_companies(window.registry_path)
        if not companies:
            raise ValueError('Cadastre empresas com CNPJ antes do lote.')
        selected = selected_cnpjs(window)
        if resume:
            env, _tp = resolve_environment({'reinf_env': env_name, 'allow_production': allow})
            pending = pending_companies(companies, competencia, env, window.base)
            pending_cnpjs = {item['cnpj'] for item in pending}
            selected = [cnpj for cnpj in selected if cnpj in pending_cnpjs]
        if not selected:
            raise ValueError('Nenhuma empresa selecionada para envio.')
        if env_name == 'producao':
            rows = [item for item in companies if item['cnpj'] in set(selected)]
            if not confirm_production(window, competencia, rows):
                lock_production(window)
                return
        profile = window.reinf_profile.currentText()
        cert = (window.profiles.get(profile) or {}).get('cert') or ''
        password = _password_for(window, profile)
        if not cert or not Path(cert).is_file() or not password:
            raise ValueError('Configure o certificado A1 e a senha do perfil de procurador.')
    except Exception as exc:
        lock_production(window)
        QMessageBox.warning(window, 'EFD-Reinf', str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
        return
    window.reinf_busy = True
    window.reinf_control = Control()
    window.reinf_go.setEnabled(False)
    window.reinf_resume.setEnabled(False)
    window.reinf_cancel.setEnabled(True)
    window.reinf_progress.setRange(0, max(len(selected), 1))
    window.reinf_progress.setValue(0)
    env_label = 'PRODUÇÃO' if current_env(window) == 'producao' else 'Produção Restrita'
    window.reinf_status.setText('Processando lote na ' + env_label + '…')
    cfg = {
        'cert': cert,
        'password': password,
        'profile': profile,
        'competencia': competencia,
        'reinf_env': current_env(window),
        'allow_production': bool(getattr(window, 'reinf_allow_production', False)),
        'control': window.reinf_control,
        'settings': {},
        'log': window.record,
        'out': window.fields['out'].text() if window.fields.get('out') else '',
        'folders': registry.folder_map(registry.load(window.registry_path)),
        'reinf_pdf_bridge': True,
        'reinf_pdf_name': 'RELATORIO REINF {nome} {mm-aa}.pdf',
        'bridge': __import__('reinf_api.bridge_pdf', fromlist=['FileBridge']).FileBridge(),
    }
    worker = BatchWorker(companies, selected, cfg, window.base, resume, window)
    window.reinf_worker = worker
    worker.progressed.connect(lambda payload: on_progress(window, payload))
    worker.finished_ok.connect(lambda result: on_done(window, result))
    worker.failed.connect(lambda message: on_fail(window, message))
    worker.start()


def cancel_batch(window):
    if window.reinf_control:
        window.reinf_control.cancel()
        window.reinf_status.setText('Cancelando após a empresa em voo…')


def on_progress(window, payload):
    window.reinf_progress.setValue(int(payload.get('index') or 0))
    code = payload.get('code') or ''
    status = STATUS_LABEL.get(payload.get('status'), payload.get('status') or '')
    window.reinf_status.setText(f'Empresa {code}: {status}')
    header = payload.get('company')
    if not header:
        return
    for row, item in enumerate(window.reinf_rows):
        if _header(item['cnpj']) != header:
            continue
        window.reinf_table.setItem(row, 5, QTableWidgetItem(status))
        detail = payload.get('receipt') or display_error(payload.get('error')) or ''
        if detail:
            window.reinf_table.setItem(row, 6, QTableWidgetItem(detail))
        break


def on_done(window, result):
    window.reinf_busy = False
    window.reinf_go.setEnabled(True)
    window.reinf_resume.setEnabled(True)
    window.reinf_resume_pdf.setEnabled(True)
    window.reinf_cancel.setEnabled(False)
    lock_production(window)
    notice = ''
    cfg = getattr(window.reinf_worker, 'cfg', None) or {}
    if cfg.get('bridge_update_required'):
        notice = 'Atualize a Bridge para 0.13.0 para baixar os PDFs'
        QMessageBox.warning(window, 'EFD-Reinf', notice)
    window.reinf_status.setText(notice or 'Lote encerrado. Confira recibos e pendências por empresa.')
    refresh_table(window)
    window.reinf_worker = None


def on_fail(window, message):
    window.reinf_busy = False
    window.reinf_go.setEnabled(True)
    window.reinf_resume.setEnabled(True)
    window.reinf_resume_pdf.setEnabled(True)
    window.reinf_cancel.setEnabled(False)
    lock_production(window)
    window.reinf_status.setText('Lote interrompido: ' + message)
    refresh_table(window)
    window.reinf_worker = None


def resume_pdfs(window):
    if window.reinf_busy or window.busy or window.update_busy:
        lock_production(window)
        return
    try:
        competencia = competencia_atual(window)
        companies = registered_companies(window.registry_path)
        selected = selected_cnpjs(window)
        cfg = {
            'competencia': competencia,
            'reinf_env': current_env(window),
            'allow_production': bool(getattr(window, 'reinf_allow_production', False)),
            'out': window.fields['out'].text() if window.fields.get('out') else '',
            'folders': registry.folder_map(registry.load(window.registry_path)),
            'reinf_pdf_bridge': True,
            'profile': window.reinf_profile.currentText(),
            'control': __import__('batch', fromlist=['Control']).Control(),
            'bridge': __import__('reinf_api.bridge_pdf', fromlist=['FileBridge']).FileBridge(),
        }
    except Exception as exc:
        lock_production(window)
        QMessageBox.warning(window, 'EFD-Reinf', str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
        return
    window.reinf_busy = True
    window.reinf_control = cfg['control']
    window.reinf_go.setEnabled(False)
    window.reinf_resume.setEnabled(False)
    window.reinf_resume_pdf.setEnabled(False)
    window.reinf_cancel.setEnabled(True)
    window.reinf_status.setText('Retomando PDFs pendentes…')
    worker = PdfWorker(companies, selected, cfg, window.base, window)
    window.reinf_worker = worker
    worker.finished_ok.connect(lambda result: on_done(window, result))
    worker.failed.connect(lambda message: on_fail(window, message))
    worker.start()


def mark_r1000(window):
    row = window.reinf_table.currentRow()
    if row < 0 or row >= len(window.reinf_rows):
        QMessageBox.information(window, 'EFD-Reinf', 'Selecione uma empresa na tabela.')
        return
    item = window.reinf_rows[row]
    header = _header(item['cnpj'])
    from PySide6.QtWidgets import QInputDialog
    ini, ok = QInputDialog.getText(
        window, 'R-1000 já vigente na Receita',
        'Início da vigência (AAAA-MM) já enviado por fora:')
    if not ok:
        return
    try:
        store.save_r1000_marcacao(
            header, ini.strip(), window.reinf_profile.currentText(), base=window.base)
    except Exception as exc:
        QMessageBox.warning(window, 'EFD-Reinf', str(exc) if isinstance(exc, (ValueError, store.StoreError)) else type(exc).__name__)
        return
    refresh_table(window)
