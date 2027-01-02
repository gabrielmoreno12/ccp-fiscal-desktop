"""Desktop controls for the shared Organizer portfolio."""
import json
from pathlib import Path
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QLabel, QLineEdit, QMessageBox)
import commerce
from bridge_control import write


def load(host, path=None):
    link = host.base / commerce.LINK
    linking = path is not None
    if path is None:
        if not link.exists():
            return
        path = json.loads(link.read_text(encoding='utf8'))['file']
    data, profiles = commerce.read(path)
    if linking:
        write(link, dict(file=str(path)), indent=2)
    if host.shared_path and host.shared_path != path:
        host.archive_checks.clear()
    host.shared_path = path
    host.shared_hint.setText('Cadastro compartilhado · ' + path)
    host.shared_data = data
    host.profiles_ccp = profiles
    host.shared_error = ''
    combo = host.sat_companies
    combo.clear()
    combo.addItem('Selecionar empresa de comércio…', '')
    for cnpj, profile in profiles.items():
        if 'COMÉRCIO' in profile['atividade']:
            combo.addItem(commerce.label(profile), cnpj)
    host.refresh_registry()


def link(host):
    if host.busy or not host.das_button.isEnabled() or host.lot_pending():
        return
    path, _ = QFileDialog.getOpenFileName(host, 'Cadastro compartilhado do Organizador',
                                          host.shared_path or 'cadastro_ccp.json', 'JSON (*.json)')
    if path:
        try:
            load(host, path)
            host.add_manual_companies()
            host.reclassify_das_tests(False)
        except Exception as exc:
            QMessageBox.warning(host, 'Cadastro CCP', str(exc))


def edit(host):
    if host.busy or not host.das_button.isEnabled() or host.lot_pending():
        return
    item = host.registry_table.item(host.registry_table.currentRow(), 2)
    cnpj = item.text() if item else ''
    p = host.profiles_ccp.get(cnpj)
    if not p:
        QMessageBox.information(host, 'Cadastro CCP', 'Vincule o cadastro_ccp.json e selecione uma empresa dele.')
        return
    dialog = QDialog(host)
    dialog.setWindowTitle('Perfil no cadastro compartilhado')
    form = QFormLayout(dialog)
    form.addRow('Empresa', QLabel(p['nome'] + ' · ' + cnpj))
    form.addRow('Regime', QLabel(p['regime']))
    activity = QComboBox()
    activity.addItems(commerce.ACTIVITIES)
    activity.setCurrentText(p['atividade'])
    form.addRow('Atividade', activity)
    manual = QCheckBox('FATURAMENTO INFORMADO')
    manual.setChecked(p['manual'])
    form.addRow(manual)
    form.addRow('Documentos', QLabel('\n'.join(d['nome'] for d in p['documentos'])))
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec():
        try:
            commerce.update_profile(host.shared_path, host.shared_data, cnpj, activity.currentText(), manual.isChecked())
            load(host)
            host.add_manual_companies()
            host.reclassify_das_tests(False)
            host.refresh_loaded()
        except Exception as exc:
            QMessageBox.warning(host, 'Cadastro CCP', str(exc))


def input_revenue(host, profile, fields):
    from pgdas_assisted import parse_money
    dialog = QDialog(host)
    dialog.setWindowTitle('Faturamento informado · ' + fields['Competência'])
    form = QFormLayout(dialog)
    form.addRow('Empresa', QLabel(commerce.label(profile)))
    entries = {}
    for activity in profile['atividade'].split('/'):
        field = QLineEdit()
        field.setPlaceholderText('0,00')
        key = 'Informado ' + activity
        if key in fields:
            field.setText(fields[key].replace('.', ','))
        form.addRow(activity + ' (R$)', field)
        entries[activity] = field
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    while dialog.exec():
        try:
            return {k: parse_money(field.text()) for k,field in entries.items()}
        except ValueError as exc:
            QMessageBox.warning(host, 'Faturamento', str(exc))
