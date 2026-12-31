"""Shared local labels for fiscal records. Does not alter submission guards."""
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QListWidget,QListWidgetItem,QLineEdit,QComboBox,QPushButton,QLabel,QMessageBox
import bridge_monitor
from pgdas_assisted import candidate

def edit_annotations(parent,reports):
    entries={}
    for d in bridge_monitor.documents(max_wait=bridge_monitor.UI_MAX_WAIT):
        entries[d['cnpj']+'|'+d['period']]=d.get('companyName') or d['cnpj']
    for report,_ in reports:
        c=candidate(report)
        if c:entries.setdefault(c['cnpj']+'|'+c['period'],c['cnpj'])
    notes=bridge_monitor.annotations(max_wait=bridge_monitor.UI_MAX_WAIT)
    dialog=QDialog(parent);dialog.setWindowTitle('Etiquetas e situações');dialog.resize(620,440)
    layout=QVBoxLayout(dialog)
    layout.addWidget(QLabel('Organização local compartilhada com o Bridge. A situação fiscal e os bloqueios de envio são preservados.'))
    items=QListWidget();layout.addWidget(items)
    for key,name in entries.items():
        item=QListWidgetItem(name+' · '+key);item.setData(256,key);items.addItem(item)
    tag=QLineEdit();tag.setPlaceholderText('Etiqueta ou observação');tag.setMaxLength(120);layout.addWidget(tag)
    state=QComboBox();state.addItems(['Automática','Em revisão','Refazer','Arquivado','Pendente','Bloqueado','Disponível para envio de DAS']);layout.addWidget(state)
    def select():
        item=items.currentItem()
        note=notes.get(item.data(256),{}) if item else {}
        tag.setText(note.get('label',''));state.setCurrentText(note.get('state','Automática'))
    items.currentItemChanged.connect(lambda *_:select())
    def save():
        item=items.currentItem()
        if not item:return
        key=item.data(256)
        try:
            bridge_monitor.annotate(key,tag.text(),state.currentText(), max_wait=bridge_monitor.UI_MAX_WAIT)
            notes[key]={'label':tag.text(),'state':state.currentText()}
            message.setText('Alterações salvas.')
        except Exception as exc:QMessageBox.warning(dialog,'Falha ao salvar',str(exc))
    bar=QHBoxLayout();layout.addLayout(bar)
    button=QPushButton('Salvar');button.clicked.connect(save);bar.addWidget(button)
    message=QLabel('');bar.addWidget(message)
    if items.count():items.setCurrentRow(0)
    dialog.exec()
