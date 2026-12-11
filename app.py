import os, sys, json, re, queue, threading, time, traceback, platform, subprocess
from pathlib import Path
from datetime import date, datetime, timedelta
from PySide6.QtCore import Qt, QTimer, QUrl, QSize, QPointF, QRectF
from PySide6.QtGui import QFont, QColor, QShortcut, QKeySequence, QDesktopServices, QIcon, QPixmap, QPainter, QPen, QPolygonF, QCursor
from PySide6.QtWidgets import *
import credentials
from core import run, HOSTS, valid_cnpj
from report import money
from batch import Control, Cancelled, parse_companies, execute
from updater import check_latest, download_installer, APP_VERSION

class MoneyLabel(QLabel):
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.text().startswith('R
    def __init__(self):
        super().__init__(); self.setWindowTitle('CCP Fiscal | 0.23'); self.resize(1240,820); self.setMinimumSize(850,600)
        self.base=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'; self.base.mkdir(parents=True,exist_ok=True)
        self.settings=self.base/'configuracoes.json'; self.appearance=self.base/'aparencia.json'; self.logfile=self.base/'diagnostico.txt'
        try: saved=credentials.load(self.settings)
        except Exception: saved={}
        try: ap=json.loads(self.appearance.read_text(encoding='utf-8'))
        except Exception: ap={}
        self.q=queue.Queue(); self.update_busy=False; self.busy=False; self.control=None; self.batch_results={}; self.failed=[]; self.batch_cfg=None; self.result=None; self.saved_cert=saved.get('cert',''); self.fields={}
        central=QWidget(); self.setCentralWidget(central); outer=QHBoxLayout(central); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        side=QFrame(); side.setObjectName('sidebar'); side.setFixedWidth(205); sl=QVBoxLayout(side); sl.setContentsMargins(16,24,16,16)
        brand=QLabel('CCP | Fiscal'); brand.setObjectName('brand'); sl.addWidget(brand); sl.addWidget(QLabel('NFS-e Downloader')); sl.addSpacing(24)
        self.stack=QStackedWidget(); self.nav=[]
        for i,name in enumerate(['Consulta fiscal','Configurações','Diagnóstico','Consulta em lote']):
            b=QPushButton(name); b.setCheckable(True); b.clicked.connect(lambda _,j=i:self.navigate(j)); sl.addWidget(b); self.nav.append(b)
        sl.addStretch(); self.certstatus=QLabel(); self.certstatus.setWordWrap(True); sl.addWidget(self.certstatus); sl.addWidget(QLabel('Desktop • v0.23')); outer.addWidget(side); outer.addWidget(self.stack,1)
        page=QWidget(); v=QVBoxLayout(page); v.setContentsMargins(24,20,24,16); v.setSpacing(12); self.stack.addWidget(page)
        title=QLabel('Consulta de NFS-e'); title.setObjectName('heading'); v.addWidget(title)
        form=QGridLayout(); prev=date.today().replace(day=1)-timedelta(days=1)
        self.fields['cnpj']=QLineEdit(saved.get('cnpj','')); self.fields['cnpj'].setPlaceholderText('CNPJ do cliente'); self.fields['cnpj'].setMaxLength(18)
        self.fields['month']=QComboBox(); self.fields['month'].addItems([f'{i:02d}' for i in range(1,13)]); self.fields['month'].setCurrentIndex(prev.month-1)
        self.fields['year']=QSpinBox(); self.fields['year'].setRange(2000,2100); self.fields['year'].setValue(prev.year)
        self.operation=QComboBox(); self.operation.addItems(['Somente consultar NFS-e','Consultar e baixar XML'])
        for i,(label,w) in enumerate([('CNPJ do cliente',self.fields['cnpj']),('Mês',self.fields['month']),('Ano',self.fields['year']),('Operação',self.operation)]): form.addWidget(QLabel(label),0,i); form.addWidget(w,1,i)
        form.setColumnStretch(0,2); form.setColumnStretch(3,2); v.addLayout(form)
        actions=QHBoxLayout(); self.go=QPushButton('Executar consulta'); self.go.setObjectName('primary'); self.go.clicked.connect(self.start); actions.addWidget(self.go); b=QPushButton('Abrir pasta'); b.clicked.connect(self.folder); actions.addWidget(b); actions.addStretch(); self.envlabel=QLabel(); actions.addWidget(self.envlabel); v.addLayout(actions)
        self.progress=BlockProgress(); self.progress.setTextVisible(False); self.progress.setFixedHeight(10); self.progress.setRange(0,1); self.progress.setValue(0); v.addWidget(self.progress)
        cards=QHBoxLayout(); self.metrics=[]
        for label in ['Faturamento normal','Notas emitidas','Canceladas','Com retenções']:
            f=QFrame(); f.setObjectName('metric'); l=QVBoxLayout(f); l.addWidget(QLabel(label)); val=MoneyLabel('—'); val.setObjectName('metricValue'); l.addWidget(val); self.metrics.append(val); cards.addWidget(f,1)
        v.addLayout(cards); self.summary=QLabel('Aguardando consulta'); self.summary.setWordWrap(True); v.addWidget(self.summary)
        bar=QHBoxLayout(); bar.addWidget(QLabel('Notas fiscais emitidas')); bar.addStretch(); self.filter=QComboBox(); self.filter.addItems(['Todas','Normais','Canceladas','Com retenções','Substituídas','Devoluções','Estornos','A conferir']); self.filter.currentIndexChanged.connect(self.render); bar.addWidget(self.filter); v.addLayout(bar)
        self.table=QTableWidget(0,7); self.table.setHorizontalHeaderLabels(['Número','Emissão','Tomador','Situação','Valor','Retenções','PDF']); self.table.verticalHeader().hide(); self.table.setAlternatingRowColors(True); self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive); self.table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch)
        for i,w in enumerate([80,110,240,135,145,170,64]):self.table.setColumnWidth(i,w)
        v.addWidget(self.table,1); self.breakdown=QLabel(''); self.breakdown.setWordWrap(True); self.breakdown.setTextFormat(Qt.TextFormat.RichText); self.breakdown.linkActivated.connect(self.copy_money); v.addWidget(self.breakdown); v.addWidget(QLabel('Total gerencial; não equivale necessariamente à base tributável.'))
        settings=QWidget(); sv=QVBoxLayout(settings); sv.setContentsMargins(24,20,24,20); self.stack.addWidget(settings); h=QLabel('Configurações'); h.setObjectName('heading'); sv.addWidget(h)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); sv.addWidget(scroll); content=QWidget(); scroll.setWidget(content); fl=QFormLayout(content); fl.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for key,label,default in [('cert','Certificado A1',self.saved_cert),('password','Senha',''),('out','Pasta de destino',saved.get('out',str(Path.home()/'Documents'/'CCP-NFSe'))),('nsu','NSU inicial','0')]:
            w=QLineEdit(default); self.fields[key]=w
            if key=='password':w.setEchoMode(QLineEdit.EchoMode.Password)
            if key in ('cert','out'):
                row=QHBoxLayout(); row.addWidget(w); b=QPushButton('Procurar…'); b.clicked.connect(lambda _,k=key:self.choose(k)); row.addWidget(b); fl.addRow(label,row)
            else:fl.addRow(label,w)
        self.env=QComboBox(); self.env.addItems(list(HOSTS)); self.env.setCurrentText(saved.get('env','Produção')); self.env.currentTextChanged.connect(self.update_status); fl.addRow('Ambiente',self.env)
        self.remcert=QCheckBox('Lembrar certificado'); self.remcert.setChecked(bool(self.saved_cert)); self.rempw=QCheckBox('Lembrar senha'); self.rempw.setChecked(bool(saved.get('remember_password'))); fl.addRow(self.remcert); fl.addRow(self.rempw)
        b=QPushButton('Salvar configurações'); b.clicked.connect(self.save); fl.addRow(b); b=QPushButton('Remover credenciais'); b.clicked.connect(self.remove); fl.addRow(b)
        self.theme=QComboBox(); self.theme.addItems(['Claro','Escuro']); self.theme.setCurrentText(ap.get('theme','Claro')); fl.addRow('Tema',self.theme)
        self.size=QComboBox(); self.size.addItems(['9','10','12','14','16']); self.size.setCurrentText(str(ap.get('size',12))); fl.addRow('Fonte (pt)',self.size); self.theme.currentTextChanged.connect(self.apply); self.size.currentTextChanged.connect(self.apply)
        self.update_button=QPushButton('Verificar atualizações'); self.update_button.clicked.connect(self.check_updates); fl.addRow('Atualizações',self.update_button)
        history=QPushButton('Versões anteriores'); history.clicked.connect(lambda:QDesktopServices.openUrl(QUrl('https://github.com/gabrielmoreno12/ccp-fiscal-releases/releases'))); fl.addRow(history)
        diag=QWidget(); dl=QVBoxLayout(diag); dl.setContentsMargins(24,20,24,20); self.stack.addWidget(diag); h=QLabel('Funcionamento / erros'); h.setObjectName('heading'); dl.addWidget(h); self.log=QPlainTextEdit(); self.log.setReadOnly(True); dl.addWidget(self.log,1); b=QPushButton('Exportar diagnóstico'); b.clicked.connect(self.export); dl.addWidget(b)
        batch=QWidget(); bl=QVBoxLayout(batch); bl.setContentsMargins(24,20,24,20); self.stack.addWidget(batch)
        h=QLabel('Consulta em lote'); h.setObjectName('heading'); bl.addWidget(h)
        bl.addWidget(QLabel('Informe um CNPJ por linha. Certificado e destino vêm das Configurações.'))
        batch_form=QGridLayout()
        self.batch_month=QComboBox(); self.batch_month.addItems([f'{i:02d}' for i in range(1,13)]); self.batch_month.setCurrentIndex(prev.month-1)
        self.batch_year=QSpinBox(); self.batch_year.setRange(2000,2100); self.batch_year.setValue(prev.year)
        self.batch_operation=QComboBox(); self.batch_operation.addItems(['Somente consultar NFS-e','Consultar e baixar XML'])
        for i,(label,w) in enumerate([('Mês',self.batch_month),('Ano',self.batch_year),('Operação',self.batch_operation)]):batch_form.addWidget(QLabel(label),0,i); batch_form.addWidget(w,1,i)
        batch_form.setColumnStretch(2,1); bl.addLayout(batch_form)
        self.batch_input=QPlainTextEdit(); self.batch_input.setPlaceholderText('Cole os CNPJs aqui'); self.batch_input.setMaximumHeight(130); bl.addWidget(self.batch_input)
        buttons=QHBoxLayout(); self.batch_go=QPushButton('Iniciar lote'); self.batch_go.clicked.connect(lambda:self.start_batch(False)); buttons.addWidget(self.batch_go)
        self.retry=QPushButton('Repetir pendências'); self.retry.setEnabled(False); self.retry.clicked.connect(lambda:self.start_batch(True)); buttons.addWidget(self.retry)
        self.pause=QPushButton('Pausar'); self.pause.setEnabled(False); self.pause.clicked.connect(self.toggle_pause); buttons.addWidget(self.pause)
        self.stop=QPushButton('Cancelar'); self.stop.setEnabled(False); self.stop.clicked.connect(self.cancel_batch); buttons.addWidget(self.stop); bl.addLayout(buttons)
        self.batch_progress=BlockProgress(); self.batch_progress.setFixedHeight(12); bl.addWidget(self.batch_progress); self.batch_status=QLabel('Aguardando'); bl.addWidget(self.batch_status)
        self.batch_table=QTableWidget(0,6); self.batch_table.setHorizontalHeaderLabels(['CNPJ','Empresa','Situação','Notas','XMLs gravados','Faturamento normal']); self.batch_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);
        for i,w in [(0,165),(2,190),(3,65),(4,125),(5,175)]:self.batch_table.setColumnWidth(i,w)
        self.batch_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.batch_table.cellDoubleClicked.connect(self.show_batch_result); self.batch_table.cellClicked.connect(lambda row,col:self.copy_cell(self.batch_table,row,col,5)); self.table.cellClicked.connect(lambda row,col:self.copy_cell(self.table,row,col,4)); bl.addWidget(self.batch_table,1)
        bl.addWidget(QLabel('Duplo clique em uma empresa para abrir suas notas. Resultados mantidos nesta sessão.'))
        if self.logfile.exists():self.log.setPlainText(self.logfile.read_text(encoding='utf-8',errors='replace')[-100000:])
        if self.rempw.isChecked() and Path(self.saved_cert).is_file():
            try:self.fields['password'].setText(credentials.password())
            except Exception:self.record('Falha técnica: leitura de credenciais')
        self.fields['cert'].textEdited.connect(lambda _:self.fields['password'].clear()); self.fields['cert'].textChanged.connect(self.update_status)
        for key,delta in [('Ctrl++',1),('Ctrl+=',1),('Ctrl+-',-1)]:QShortcut(QKeySequence(key),self,activated=lambda d=delta:self.size.setCurrentIndex(max(0,min(4,self.size.currentIndex()+d))))
        QShortcut(QKeySequence('Ctrl+0'),self,activated=lambda:self.size.setCurrentText('12'))
        self.navigate(0); self.update_status(); self.apply(); self.timer=QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(100); self.record('Aplicativo 0.23 | '+platform.system()); QTimer.singleShot(4000,lambda:self.check_updates(silent=True))
    def check_updates(self, silent=False):
        if self.update_busy or self.busy:
            if not silent:QMessageBox.information(self,'Atualizações','Finalize a consulta atual antes de verificar atualizações.')
            return
        self.update_busy=True; self.update_button.setEnabled(False)
        def worker():
            try:self.q.put(('update_check',check_latest(),silent))
            except Exception as exc:self.q.put(('update_error',silent,type(exc).__name__+': '+str(exc)[:220]))
        threading.Thread(target=worker,daemon=True).start()
    def on_update_check(self,info,silent):
        self.update_busy=False; self.update_button.setEnabled(True)
        if not info:
            if not silent:QMessageBox.information(self,'Atualizações','Você já está na versão estável mais recente disponível.')
            return
        self.record('Aplicativo: atualização '+info['tag']+' disponível')
        if self.busy:
            self.statusBar().showMessage('Atualização disponível: '+info['tag']+'. Verifique após a consulta.',15000)
            return
        notes=(info.get('notes') or 'Correções e melhorias.').strip()[:700]
        reply=QMessageBox.question(self,'Atualização disponível',
            'Nova versão: '+info['tag']+'\nVersão atual: '+APP_VERSION+'\n\n'+notes+
            '\n\nDeseja baixar o instalador oficial e verificar sua integridade?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply!=QMessageBox.StandardButton.Yes:return
        self.update_busy=True; self.update_button.setEnabled(False)
        self.statusBar().showMessage('Baixando atualização oficial…')
        def worker():
            try:
                folder=self.base/'Atualizacoes'
                path=download_installer(info,folder)
                self.q.put(('update_ready',path))
            except Exception as exc:self.q.put(('update_error',False,type(exc).__name__+': '+str(exc)[:220]))
        threading.Thread(target=worker,daemon=True).start()
    def on_update_ready(self,path):
        self.update_busy=False; self.update_button.setEnabled(True)
        self.record('Aplicativo: instalador validado por SHA-256')
        if self.busy:
            QMessageBox.information(self,'Atualização','Instalador salvo em '+path+'; finalize a consulta antes de executar.')
            return
        answer=QMessageBox.question(self,'Atualização pronta',
            'Instalador baixado e verificado por SHA-256.\n\nDeseja iniciar a instalação agora? O aplicativo será encerrado.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer==QMessageBox.StandardButton.Yes:
            try:subprocess.Popen([path],cwd=str(Path(path).parent),close_fds=True)
            except OSError:
                self.record('Falha técnica: não foi possível executar o instalador')
                QMessageBox.warning(self,'Atualização','Não foi possível iniciar o instalador.')
            else:self.close()
    def copy_money(self,value):
        if not value.startswith('R
        self.stack.setCurrentIndex(i)
        for j,b in enumerate(self.nav):b.setChecked(i==j)
    def update_status(self,*_):
        self.certstatus.setText('Certificado A1: '+('selecionado' if Path(self.fields['cert'].text()).is_file() else 'não configurado')); self.envlabel.setText('Ambiente: '+self.env.currentText())
    def choose(self,k):
        p=QFileDialog.getOpenFileName(self,'Certificado','','Certificado (*.pfx *.p12)')[0] if k=='cert' else QFileDialog.getExistingDirectory(self,'Pasta de destino')
        if p:
            if k=='cert' and os.path.normcase(os.path.abspath(p))!=os.path.normcase(os.path.abspath(self.fields[k].text())):self.fields['password'].clear()
            self.fields[k].setText(p)
    def save(self):
        try:
            cert=self.fields['cert'].text(); pw=self.fields['password'].text()
            if self.rempw.isChecked() and (not self.remcert.isChecked() or not pw):raise ValueError()
            if self.remcert.isChecked() and not Path(cert).is_file():raise ValueError()
            credentials.save(self.settings,dict(cert=cert if self.remcert.isChecked() else '',cnpj=self.fields['cnpj'].text(),out=self.fields['out'].text(),env=self.env.currentText(),remember_password=self.rempw.isChecked()),pw if self.rempw.isChecked() else None); self.record('Aplicativo: configurações salvas'); return True
        except Exception: self.record('Falha técnica: armazenamento de credenciais'); QMessageBox.warning(self,'Configurações','Confira certificado, senha e credenciais do Windows.'); return False
    def remove(self):
        try:
            s=credentials.load(self.settings); s.update(cert='',remember_password=False); credentials.save(self.settings,s,None); self.fields['cert'].clear(); self.fields['password'].clear(); self.remcert.setChecked(False); self.rempw.setChecked(False); self.record('Aplicativo: credenciais removidas')
        except Exception:self.record('Falha técnica: remoção de credenciais'); QMessageBox.warning(self,'Credenciais','Não foi possível remover as credenciais.')
    def folder(self):
        try:p=Path(self.fields['out'].text()); p.mkdir(parents=True,exist_ok=True); os.startfile(str(p))
        except Exception: QMessageBox.warning(self,'Pasta','Não foi possível abrir a pasta.')
    def export(self):
        p=QFileDialog.getSaveFileName(self,'Exportar diagnóstico','CCP_Diagnostico.txt','Texto (*.txt)')[0]
        if p:
            try:Path(p).write_text(self.logfile.read_text(encoding='utf-8'),encoding='utf-8-sig')
            except OSError:QMessageBox.warning(self,'Diagnóstico','Não foi possível exportar.')
    def record(self,msg):
        msg=str(msg); allowed=('Consultando NSU ','HTTP ','Nota processada: NSU ','Consulta interrompida','Sem avanço','Fim da distribuição','Consulta incompleta','Início','Duração','Falha técnica','Aplicativo','Contagens')
        if msg.startswith(('Falha NSU','Falha de classificação')):msg=msg.split(':',1)[0]+' — detalhes omitidos'
        elif not msg.startswith(allowed):msg='Resposta da API: '+(', '.join(sorted(set(re.findall(r'\bE\d{4,6}\b',msg)))) or 'detalhes omitidos')
        line=datetime.now().isoformat(timespec='seconds')+' | '+msg; self.log.appendPlainText(line)
        try:
            with self.logfile.open('a',encoding='utf-8') as f:f.write(line+'\n')
        except OSError:pass
    def get_config(self):
        # Recover only credentials belonging to the currently selected certificate.
        if self.rempw.isChecked() and not self.fields['password'].text():
            try:
                saved=credentials.load(self.settings)
                if saved.get('remember_password') and saved.get('cert') and os.path.normcase(os.path.abspath(saved['cert']))==os.path.normcase(os.path.abspath(self.fields['cert'].text())):
                    self.fields['password'].setText(credentials.password())
            except Exception:self.record('Falha técnica: recuperação de credenciais do Windows')
        cfg={k:(w.currentText() if isinstance(w,QComboBox) else str(w.value()) if isinstance(w,QSpinBox) else w.text()) for k,w in self.fields.items()}; cfg.update(env=self.env.currentText(),format='XML' if self.operation.currentIndex()==1 else 'CONSULTA')
        return cfg
    def start(self):
        if self.busy:return
        cfg=self.get_config()
        if not valid_cnpj(re.sub(r'\D','',cfg['cnpj'])) or not Path(cfg['cert']).is_file() or not cfg['password']:
            QMessageBox.warning(self,'Consulta','Confira o CNPJ e configure o certificado e a senha.');return
        # Do not rewrite the Windows vault on every query. Explicit Save remains available.
        self.busy=True; self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.go.setEnabled(False); self.result=None; self.render(); self.summary.setText('Consultando API…'); self.breakdown.clear(); self.progress.setRange(0,0); self.record('Início da consulta')
        def worker():
            t=time.monotonic()
            try:run(cfg,self.q.put,None)
            except Exception as e:
                loc=' > '.join(f'{Path(f.filename).name}:{f.lineno}' for f in traceback.extract_tb(e.__traceback__)[-5:]); self.q.put(f'Falha técnica: {type(e).__name__} | {loc}'+(' | '+str(e) if isinstance(e,RuntimeError) and str(e).startswith(('Certificado A1:', 'Falha TLS:')) else '')); self.q.put(('done',False))
            else:self.q.put(('done',True))
            finally:cfg['password']=''; self.q.put(f'Duração: {time.monotonic()-t:.1f} s')
        threading.Thread(target=worker,daemon=True).start()
    def start_batch(self,retry):
        if self.busy:return
        cfg=self.get_config()
        try:
            companies=list(self.failed) if retry else parse_companies(self.batch_input.toPlainText())
            if not companies or not Path(cfg['cert']).is_file() or not cfg['password']:raise ValueError('Confira CNPJs e certificado.')
        except ValueError as e:QMessageBox.warning(self,'Lote',str(e));return
        if retry and self.batch_cfg:
            cfg.update(self.batch_cfg)
        else:
            cfg.update(month=self.batch_month.currentText(),year=str(self.batch_year.value()),format='XML' if self.batch_operation.currentIndex()==1 else 'CONSULTA')
            self.batch_results.clear(); self.batch_table.setRowCount(0); self.batch_cfg={k:cfg[k] for k in ('month','year','env','format','out')}
        self.batch_month.setCurrentText(cfg['month']); self.batch_year.setValue(int(cfg['year'])); self.batch_operation.setCurrentIndex(int(cfg['format']=='XML'))
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(False)
        self.batch_run_label=f"{cfg['month']}/{cfg['year']} — {self.batch_operation.currentText()}"
        cfg['nsu']='0'; self.failed=[]; self.control=Control(); self.busy=True
        self.go.setEnabled(False); self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.pause.setEnabled(True); self.stop.setEnabled(True); self.pause.setText('Pausar')
        self.batch_progress.setRange(0,len(companies)); self.batch_progress.setValue(0); self.batch_status.setText('Processando… '+self.batch_run_label)
        for c in companies:self.batch_update(c,'Aguardando',None,0)
        def worker():
            try: pending=execute(cfg,companies,self.control,self.q.put,run)
            finally:cfg['password']=''
            self.q.put(('batch_done',pending))
        threading.Thread(target=worker,daemon=True).start()
    def batch_update(self,cnpj,status,result,done):
        row=next((i for i in range(self.batch_table.rowCount()) if self.batch_table.item(i,0).text()==cnpj),-1)
        if row<0:row=self.batch_table.rowCount(); self.batch_table.insertRow(row)
        if result:self.batch_results[cnpj]=result
        else:self.batch_results.pop(cnpj,None)
        vals=[cnpj,(result['company'] or 'Razão social indisponível') if result else 'Aguardando identificação',status,str(len(result['rows'])) if result else '—',str(result['imported']) if result else '—',money(result['totals']['NORMAL']) if result else '—']
        for i,val in enumerate(vals):self.batch_table.setItem(row,i,QTableWidgetItem(val))
        self.batch_progress.setValue(done)
        for i in range(6):
            item=self.batch_table.item(row,i); item.setToolTip(item.text())
    def batch_done(self,pending):
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(True)
        self.failed=pending; self.busy=False; self.control=None; self.go.setEnabled(True); self.batch_go.setEnabled(True); self.retry.setEnabled(bool(pending)); self.pause.setEnabled(False); self.stop.setEnabled(False); self.batch_status.setText(f'Lote encerrado — {self.batch_run_label} — {len(pending)} pendência(s)')
    def toggle_pause(self):
        if self.control:
            paused=self.control.toggle(); self.pause.setText('Continuar' if paused else 'Pausar'); self.batch_status.setText('Pausa solicitada' if paused else 'Processando…')
    def cancel_batch(self):
        if self.control:self.control.cancel(); self.batch_status.setText('Cancelando após a requisição atual…')
    def show_batch_result(self,row,col):
        if self.busy:return
        r=self.batch_results.get(self.batch_table.item(row,0).text())
        if r:self.operation.setCurrentIndex(int(r.get('download',False))); self.result=r; self.fields['cnpj'].setText(r['cnpj']); self.fields['month'].setCurrentText(f"{r['month']:02d}"); self.fields['year'].setValue(r['year']); self.render(); self.navigate(0)
    def poll(self):
        while not self.q.empty():
            m=self.q.get()
            if isinstance(m,tuple):
                if m[0]=='update_check':self.on_update_check(m[1],m[2])
                elif m[0]=='update_error':
                    self.update_busy=False; self.update_button.setEnabled(True); self.record('Falha técnica: atualização | '+m[2])
                    if not m[1]:QMessageBox.warning(self,'Atualizações','Não foi possível consultar ou baixar a atualização. Tente novamente.')
                elif m[0]=='update_ready':self.on_update_ready(m[1])
                elif m[0]=='batch':self.batch_update(*m[1:])
                elif m[0]=='batch_done':self.batch_done(m[1])
                elif m[0]=='report':self.result=m[1]; self.render()
                elif m[0]=='done':
                    self.busy=False; self.batch_go.setEnabled(True); self.retry.setEnabled(bool(self.failed)); self.go.setEnabled(True); self.progress.setRange(0,1); self.progress.setValue(int(bool(m[1] and self.result and self.result['complete'])))
                    if not m[1]:self.summary.setText('Falha na consulta — consulte Diagnóstico.')
            else:self.record(m)
    def render(self,*_):
        self.table.setRowCount(0); r=self.result
        if not r:
            for w in self.metrics:w.setText('—')
            return
        rows=r['rows']; dark=self.theme.currentText()=='Escuro'; idx=self.filter.currentIndex(); statuses={1:'NORMAL',2:'CANCELADA',4:'SUBSTITUIDA',5:'DEVOLUCAO',6:'ESTORNO',7:'A CONFERIR'}
        selected=[n for n in rows if idx==0 or (idx==3 and n.get('retentions')) or n['classification']==statuses.get(idx)]
        self.table.setRowCount(len(selected))
        for i,n in enumerate(selected):
            ret=n.get('retentions',[]); st=n['classification']; vals=[n['number'],n['date'],n['taker'],st,money(n['amount']),', '.join(ret) or 'Não identificadas']
            shade=('#492b35' if dark else '#fde8e8') if st=='CANCELADA' else (('#51401e' if dark else '#fff0c2') if ret else None)
            for j,val in enumerate(vals):
                item=QTableWidgetItem(str(val)); item.setToolTip(str(val));
                if shade:item.setBackground(QColor(shade))
                if j==3:item.setForeground(QColor(('#86efac' if dark else '#166534') if st=='NORMAL' else ('#fca5a5' if dark else '#991b1b')))
                if j==4:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i,j,item)
            key=str(n.get('key',''))
            button=QPushButton(); button.setIcon(self.pdf_icon(dark)); button.setIconSize(QSize(24,24)); button.setFixedSize(36,32); button.setAccessibleName('Ver PDF da nota '+str(n['number'])); button.setEnabled(bool(re.fullmatch(r'[0-9]{50}',key)))
            cell=QWidget(); cell.setStyleSheet('background:'+shade+';' if shade else 'background:transparent;'); layout=QHBoxLayout(cell); layout.setContentsMargins(0,0,0,0); layout.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(button); button.setStyleSheet('QPushButton {background:transparent;border:0;padding:0;} QPushButton:hover {background:rgba(128,128,128,40);border-radius:4px;}')
            button.setToolTip('Copia a chave e abre a consulta pública oficial' if button.isEnabled() else 'Chave de acesso indisponível')
            button.clicked.connect(lambda checked=False,k=key:self.open_pdf(k)); self.table.setCellWidget(i,6,cell)
        for w,val in zip(self.metrics,[money(r['totals']['NORMAL']),str(len(rows)),str(r['counts']['CANCELADA']),str(sum(bool(n.get('retentions')) for n in rows))]):w.setText(val)
        self.summary.setText(f"{r['company'] or r['cnpj']} • {r['month']:02d}/{r['year']} • XMLs gravados: {r['imported']} • {len(selected)}/{len(rows)} exibidas\n"+('Histórico disponível consultado; eventos podem estar ausentes.' if r['complete'] else 'ATENÇÃO: consulta incompleta — faturamento parcial.'))
        self.breakdown.setText(' | '.join(f"{k}: {r['counts'][k]} (<a href='{money(v)}'>{money(v)}</a>)" for k,v in r['totals'].items()))
    @staticmethod
    def pdf_icon(dark):
        pix=QPixmap(48,48); pix.fill(Qt.GlobalColor.transparent)
        p=QPainter(pix); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        red=QColor('#fca5a5' if dark else '#b91c1c')
        p.setPen(QPen(red,2.5)); p.setBrush(QColor('#34232a' if dark else '#ffffff'))
        p.drawPolygon(QPolygonF([QPointF(10,3),QPointF(29,3),QPointF(39,13),QPointF(39,45),QPointF(10,45)]))
        p.drawLine(29,3,29,13); p.drawLine(29,13,39,13)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(red); p.drawRoundedRect(QRectF(3,21,42,17),3,3)
        p.setPen(QColor('#35191e' if dark else '#ffffff')); f=QFont('Segoe UI'); f.setPixelSize(13); f.setBold(True); p.setFont(f); p.drawText(QRectF(3,21,42,17),Qt.AlignmentFlag.AlignCenter,'PDF'); p.end()
        return QIcon(pix)
    def open_pdf(self,key):
        if not re.fullmatch(r'[0-9]{50}',key):return
        QApplication.clipboard().setText(key)
        if QDesktopServices.openUrl(QUrl('https://www.nfse.gov.br/consultapublica')):
            self.record('Aplicativo: consulta pública aberta; chave copiada')
            self.statusBar().showMessage('Chave copiada. Cole no portal (Ctrl+V) para consultar o PDF.',15000)
        else:
            self.record('Falha técnica: abertura da consulta pública')
            QMessageBox.warning(self,'Ver PDF','Não foi possível abrir o navegador. A chave foi copiada.')
    def apply(self,*_):
        dark=self.theme.currentText()=='Escuro'; size=int(self.size.currentText()); bg,side,field,fg,border,accent,hover=('#111827','#192231','#1e293b','#e5e7eb','#334155','#60a5fa','#30445d') if dark else ('#f5f7fa','#edf1f6','#ffffff','#172536','#dbe2ea','#23588d','#dce8f8')
        QApplication.instance().setFont(QFont('Segoe UI',size)); self.setStyleSheet(f'''QWidget {{background:{bg};color:{fg};}} QFrame#sidebar,QFrame#sidebar QLabel {{background:{side};}} QLabel#heading {{font-size:{size+8}pt;font-weight:600;}} QLabel#brand {{font-size:{size+5}pt;font-weight:700;}} QFrame#metric {{background:{field};border:1px solid {border};border-radius:8px;}} QFrame#metric QLabel {{background:{field};}} QLabel#metricValue {{font-size:{size+5}pt;font-weight:600;color:{accent};}} QPushButton,QLineEdit,QComboBox,QSpinBox {{background:{field};border:1px solid {border};border-radius:5px;padding:7px;}} QPushButton:hover,QPushButton:checked {{background:{hover};}} QPushButton#primary {{background:#23588d;color:white;font-weight:600;}} QPushButton:disabled {{color:#888;}} QTableWidget,QPlainTextEdit {{background:{field};alternate-background-color:{side};border:1px solid {border};gridline-color:{border};}} QHeaderView::section {{background:{side};color:{fg};padding:8px;border:0;border-bottom:1px solid {border};}} QProgressBar {{background:{border};border:0;}} QProgressBar::chunk {{background:{accent};}} QComboBox QAbstractItemView {{background:{field};selection-background-color:{hover};}}'''); self.table.verticalHeader().setDefaultSectionSize(max(42,size*3+8)); self.render()
        try:self.appearance.write_text(json.dumps(dict(theme=self.theme.currentText(),size=size)),encoding='utf-8')
        except OSError:pass
    def closeEvent(self,e):
        if self.busy:QMessageBox.information(self,'Consulta','Aguarde o término da consulta.'); e.ignore()
        else:e.accept()
if __name__=='__main__':
    app=QApplication(sys.argv); w=Window(); w.show(); sys.exit(app.exec())
):
            self.window().copy_money(self.text())
        super().mouseReleaseEvent(event)

class BlockProgress(QProgressBar):
    def __init__(self):
        super().__init__()
        self.phase=0
        self.animation=QTimer(self)
        self.animation.timeout.connect(self.advance)
        self.animation.start(100)
    def advance(self):
        if self.maximum()==0:
            self.phase=(self.phase+1)%24
            self.update()
    def paintEvent(self,event):
        p=QPainter(self)
        dark=self.window().theme.currentText()=='Escuro' if hasattr(self.window(),'theme') else False
        count=24
        gap=3
        width=max(1,(self.width()-(count-1)*gap)/count)
        ratio=(self.value()-self.minimum())/max(1,self.maximum()-self.minimum())
        for i in range(count):
            active=((i-self.phase)%count<5) if self.maximum()==0 else i<count*max(0,ratio)
            p.fillRect(QRectF(i*(width+gap),0,width,self.height()),QColor(('#60a5fa' if dark else '#23588d') if active else ('#334155' if dark else '#dbe2ea')))
        p.end()

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('CCP Fiscal | 0.23'); self.resize(1240,820); self.setMinimumSize(850,600)
        self.base=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'; self.base.mkdir(parents=True,exist_ok=True)
        self.settings=self.base/'configuracoes.json'; self.appearance=self.base/'aparencia.json'; self.logfile=self.base/'diagnostico.txt'
        try: saved=credentials.load(self.settings)
        except Exception: saved={}
        try: ap=json.loads(self.appearance.read_text(encoding='utf-8'))
        except Exception: ap={}
        self.q=queue.Queue(); self.update_busy=False; self.busy=False; self.control=None; self.batch_results={}; self.failed=[]; self.batch_cfg=None; self.result=None; self.saved_cert=saved.get('cert',''); self.fields={}
        central=QWidget(); self.setCentralWidget(central); outer=QHBoxLayout(central); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        side=QFrame(); side.setObjectName('sidebar'); side.setFixedWidth(205); sl=QVBoxLayout(side); sl.setContentsMargins(16,24,16,16)
        brand=QLabel('CCP | Fiscal'); brand.setObjectName('brand'); sl.addWidget(brand); sl.addWidget(QLabel('NFS-e Downloader')); sl.addSpacing(24)
        self.stack=QStackedWidget(); self.nav=[]
        for i,name in enumerate(['Consulta fiscal','Configurações','Diagnóstico','Consulta em lote']):
            b=QPushButton(name); b.setCheckable(True); b.clicked.connect(lambda _,j=i:self.navigate(j)); sl.addWidget(b); self.nav.append(b)
        sl.addStretch(); self.certstatus=QLabel(); self.certstatus.setWordWrap(True); sl.addWidget(self.certstatus); sl.addWidget(QLabel('Desktop • v0.23')); outer.addWidget(side); outer.addWidget(self.stack,1)
        page=QWidget(); v=QVBoxLayout(page); v.setContentsMargins(24,20,24,16); v.setSpacing(12); self.stack.addWidget(page)
        title=QLabel('Consulta de NFS-e'); title.setObjectName('heading'); v.addWidget(title)
        form=QGridLayout(); prev=date.today().replace(day=1)-timedelta(days=1)
        self.fields['cnpj']=QLineEdit(saved.get('cnpj','')); self.fields['cnpj'].setPlaceholderText('CNPJ do cliente'); self.fields['cnpj'].setMaxLength(18)
        self.fields['month']=QComboBox(); self.fields['month'].addItems([f'{i:02d}' for i in range(1,13)]); self.fields['month'].setCurrentIndex(prev.month-1)
        self.fields['year']=QSpinBox(); self.fields['year'].setRange(2000,2100); self.fields['year'].setValue(prev.year)
        self.operation=QComboBox(); self.operation.addItems(['Somente consultar NFS-e','Consultar e baixar XML'])
        for i,(label,w) in enumerate([('CNPJ do cliente',self.fields['cnpj']),('Mês',self.fields['month']),('Ano',self.fields['year']),('Operação',self.operation)]): form.addWidget(QLabel(label),0,i); form.addWidget(w,1,i)
        form.setColumnStretch(0,2); form.setColumnStretch(3,2); v.addLayout(form)
        actions=QHBoxLayout(); self.go=QPushButton('Executar consulta'); self.go.setObjectName('primary'); self.go.clicked.connect(self.start); actions.addWidget(self.go); b=QPushButton('Abrir pasta'); b.clicked.connect(self.folder); actions.addWidget(b); actions.addStretch(); self.envlabel=QLabel(); actions.addWidget(self.envlabel); v.addLayout(actions)
        self.progress=QProgressBar(); self.progress.setTextVisible(False); self.progress.setFixedHeight(5); self.progress.setRange(0,1); self.progress.setValue(0); v.addWidget(self.progress)
        cards=QHBoxLayout(); self.metrics=[]
        for label in ['Faturamento normal','Notas emitidas','Canceladas','Com retenções']:
            f=QFrame(); f.setObjectName('metric'); l=QVBoxLayout(f); l.addWidget(QLabel(label)); val=QLabel('—'); val.setObjectName('metricValue'); l.addWidget(val); self.metrics.append(val); cards.addWidget(f,1)
        v.addLayout(cards); self.summary=QLabel('Aguardando consulta'); self.summary.setWordWrap(True); v.addWidget(self.summary)
        bar=QHBoxLayout(); bar.addWidget(QLabel('Notas fiscais emitidas')); bar.addStretch(); self.filter=QComboBox(); self.filter.addItems(['Todas','Normais','Canceladas','Com retenções','Substituídas','Devoluções','Estornos','A conferir']); self.filter.currentIndexChanged.connect(self.render); bar.addWidget(self.filter); v.addLayout(bar)
        self.table=QTableWidget(0,7); self.table.setHorizontalHeaderLabels(['Número','Emissão','Tomador','Situação','Valor','Retenções','PDF']); self.table.verticalHeader().hide(); self.table.setAlternatingRowColors(True); self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive); self.table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch)
        for i,w in enumerate([80,110,240,135,145,170,64]):self.table.setColumnWidth(i,w)
        v.addWidget(self.table,1); self.breakdown=QLabel(''); self.breakdown.setWordWrap(True); v.addWidget(self.breakdown); v.addWidget(QLabel('Total gerencial; não equivale necessariamente à base tributável.'))
        settings=QWidget(); sv=QVBoxLayout(settings); sv.setContentsMargins(24,20,24,20); self.stack.addWidget(settings); h=QLabel('Configurações'); h.setObjectName('heading'); sv.addWidget(h)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); sv.addWidget(scroll); content=QWidget(); scroll.setWidget(content); fl=QFormLayout(content); fl.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for key,label,default in [('cert','Certificado A1',self.saved_cert),('password','Senha',''),('out','Pasta de destino',saved.get('out',str(Path.home()/'Documents'/'CCP-NFSe'))),('nsu','NSU inicial','0')]:
            w=QLineEdit(default); self.fields[key]=w
            if key=='password':w.setEchoMode(QLineEdit.EchoMode.Password)
            if key in ('cert','out'):
                row=QHBoxLayout(); row.addWidget(w); b=QPushButton('Procurar…'); b.clicked.connect(lambda _,k=key:self.choose(k)); row.addWidget(b); fl.addRow(label,row)
            else:fl.addRow(label,w)
        self.env=QComboBox(); self.env.addItems(list(HOSTS)); self.env.setCurrentText(saved.get('env','Produção')); self.env.currentTextChanged.connect(self.update_status); fl.addRow('Ambiente',self.env)
        self.remcert=QCheckBox('Lembrar certificado'); self.remcert.setChecked(bool(self.saved_cert)); self.rempw=QCheckBox('Lembrar senha'); self.rempw.setChecked(bool(saved.get('remember_password'))); fl.addRow(self.remcert); fl.addRow(self.rempw)
        b=QPushButton('Salvar configurações'); b.clicked.connect(self.save); fl.addRow(b); b=QPushButton('Remover credenciais'); b.clicked.connect(self.remove); fl.addRow(b)
        self.theme=QComboBox(); self.theme.addItems(['Claro','Escuro']); self.theme.setCurrentText(ap.get('theme','Claro')); fl.addRow('Tema',self.theme)
        self.size=QComboBox(); self.size.addItems(['9','10','12','14','16']); self.size.setCurrentText(str(ap.get('size',12))); fl.addRow('Fonte (pt)',self.size); self.theme.currentTextChanged.connect(self.apply); self.size.currentTextChanged.connect(self.apply)
        self.update_button=QPushButton('Verificar atualizações'); self.update_button.clicked.connect(self.check_updates); fl.addRow('Atualizações',self.update_button)
        history=QPushButton('Versões anteriores'); history.clicked.connect(lambda:QDesktopServices.openUrl(QUrl('https://github.com/gabrielmoreno12/ccp-fiscal-releases/releases'))); fl.addRow(history)
        diag=QWidget(); dl=QVBoxLayout(diag); dl.setContentsMargins(24,20,24,20); self.stack.addWidget(diag); h=QLabel('Funcionamento / erros'); h.setObjectName('heading'); dl.addWidget(h); self.log=QPlainTextEdit(); self.log.setReadOnly(True); dl.addWidget(self.log,1); b=QPushButton('Exportar diagnóstico'); b.clicked.connect(self.export); dl.addWidget(b)
        batch=QWidget(); bl=QVBoxLayout(batch); bl.setContentsMargins(24,20,24,20); self.stack.addWidget(batch)
        h=QLabel('Consulta em lote'); h.setObjectName('heading'); bl.addWidget(h)
        bl.addWidget(QLabel('Informe um CNPJ por linha. Certificado e destino vêm das Configurações.'))
        batch_form=QGridLayout()
        self.batch_month=QComboBox(); self.batch_month.addItems([f'{i:02d}' for i in range(1,13)]); self.batch_month.setCurrentIndex(prev.month-1)
        self.batch_year=QSpinBox(); self.batch_year.setRange(2000,2100); self.batch_year.setValue(prev.year)
        self.batch_operation=QComboBox(); self.batch_operation.addItems(['Somente consultar NFS-e','Consultar e baixar XML'])
        for i,(label,w) in enumerate([('Mês',self.batch_month),('Ano',self.batch_year),('Operação',self.batch_operation)]):batch_form.addWidget(QLabel(label),0,i); batch_form.addWidget(w,1,i)
        batch_form.setColumnStretch(2,1); bl.addLayout(batch_form)
        self.batch_input=QPlainTextEdit(); self.batch_input.setPlaceholderText('Cole os CNPJs aqui'); self.batch_input.setMaximumHeight(130); bl.addWidget(self.batch_input)
        buttons=QHBoxLayout(); self.batch_go=QPushButton('Iniciar lote'); self.batch_go.clicked.connect(lambda:self.start_batch(False)); buttons.addWidget(self.batch_go)
        self.retry=QPushButton('Repetir pendências'); self.retry.setEnabled(False); self.retry.clicked.connect(lambda:self.start_batch(True)); buttons.addWidget(self.retry)
        self.pause=QPushButton('Pausar'); self.pause.setEnabled(False); self.pause.clicked.connect(self.toggle_pause); buttons.addWidget(self.pause)
        self.stop=QPushButton('Cancelar'); self.stop.setEnabled(False); self.stop.clicked.connect(self.cancel_batch); buttons.addWidget(self.stop); bl.addLayout(buttons)
        self.batch_progress=QProgressBar(); bl.addWidget(self.batch_progress); self.batch_status=QLabel('Aguardando'); bl.addWidget(self.batch_status)
        self.batch_table=QTableWidget(0,6); self.batch_table.setHorizontalHeaderLabels(['CNPJ','Empresa','Situação','Notas','XMLs gravados','Faturamento normal']); self.batch_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);
        for i,w in [(0,165),(2,190),(3,65),(4,125),(5,175)]:self.batch_table.setColumnWidth(i,w)
        self.batch_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.batch_table.cellDoubleClicked.connect(self.show_batch_result); bl.addWidget(self.batch_table,1)
        bl.addWidget(QLabel('Duplo clique em uma empresa para abrir suas notas. Resultados mantidos nesta sessão.'))
        if self.logfile.exists():self.log.setPlainText(self.logfile.read_text(encoding='utf-8',errors='replace')[-100000:])
        if self.rempw.isChecked() and Path(self.saved_cert).is_file():
            try:self.fields['password'].setText(credentials.password())
            except Exception:self.record('Falha técnica: leitura de credenciais')
        self.fields['cert'].textEdited.connect(lambda _:self.fields['password'].clear()); self.fields['cert'].textChanged.connect(self.update_status)
        for key,delta in [('Ctrl++',1),('Ctrl+=',1),('Ctrl+-',-1)]:QShortcut(QKeySequence(key),self,activated=lambda d=delta:self.size.setCurrentIndex(max(0,min(4,self.size.currentIndex()+d))))
        QShortcut(QKeySequence('Ctrl+0'),self,activated=lambda:self.size.setCurrentText('12'))
        self.navigate(0); self.update_status(); self.apply(); self.timer=QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(100); self.record('Aplicativo 0.23 | '+platform.system()); QTimer.singleShot(4000,lambda:self.check_updates(silent=True))
    def check_updates(self, silent=False):
        if self.update_busy or self.busy:
            if not silent:QMessageBox.information(self,'Atualizações','Finalize a consulta atual antes de verificar atualizações.')
            return
        self.update_busy=True; self.update_button.setEnabled(False)
        def worker():
            try:self.q.put(('update_check',check_latest(),silent))
            except Exception as exc:self.q.put(('update_error',silent,type(exc).__name__+': '+str(exc)[:220]))
        threading.Thread(target=worker,daemon=True).start()
    def on_update_check(self,info,silent):
        self.update_busy=False; self.update_button.setEnabled(True)
        if not info:
            if not silent:QMessageBox.information(self,'Atualizações','Você já está na versão estável mais recente disponível.')
            return
        self.record('Aplicativo: atualização '+info['tag']+' disponível')
        if self.busy:
            self.statusBar().showMessage('Atualização disponível: '+info['tag']+'. Verifique após a consulta.',15000)
            return
        notes=(info.get('notes') or 'Correções e melhorias.').strip()[:700]
        reply=QMessageBox.question(self,'Atualização disponível',
            'Nova versão: '+info['tag']+'\nVersão atual: '+APP_VERSION+'\n\n'+notes+
            '\n\nDeseja baixar o instalador oficial e verificar sua integridade?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply!=QMessageBox.StandardButton.Yes:return
        self.update_busy=True; self.update_button.setEnabled(False)
        self.statusBar().showMessage('Baixando atualização oficial…')
        def worker():
            try:
                folder=self.base/'Atualizacoes'
                path=download_installer(info,folder)
                self.q.put(('update_ready',path))
            except Exception as exc:self.q.put(('update_error',False,type(exc).__name__+': '+str(exc)[:220]))
        threading.Thread(target=worker,daemon=True).start()
    def on_update_ready(self,path):
        self.update_busy=False; self.update_button.setEnabled(True)
        self.record('Aplicativo: instalador validado por SHA-256')
        if self.busy:
            QMessageBox.information(self,'Atualização','Instalador salvo em '+path+'; finalize a consulta antes de executar.')
            return
        answer=QMessageBox.question(self,'Atualização pronta',
            'Instalador baixado e verificado por SHA-256.\n\nDeseja iniciar a instalação agora? O aplicativo será encerrado.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer==QMessageBox.StandardButton.Yes:
            try:subprocess.Popen([path],cwd=str(Path(path).parent),close_fds=True)
            except OSError:
                self.record('Falha técnica: não foi possível executar o instalador')
                QMessageBox.warning(self,'Atualização','Não foi possível iniciar o instalador.')
            else:self.close()
    def navigate(self,i):
        self.stack.setCurrentIndex(i)
        for j,b in enumerate(self.nav):b.setChecked(i==j)
    def update_status(self,*_):
        self.certstatus.setText('Certificado A1: '+('selecionado' if Path(self.fields['cert'].text()).is_file() else 'não configurado')); self.envlabel.setText('Ambiente: '+self.env.currentText())
    def choose(self,k):
        p=QFileDialog.getOpenFileName(self,'Certificado','','Certificado (*.pfx *.p12)')[0] if k=='cert' else QFileDialog.getExistingDirectory(self,'Pasta de destino')
        if p:
            if k=='cert' and os.path.normcase(os.path.abspath(p))!=os.path.normcase(os.path.abspath(self.fields[k].text())):self.fields['password'].clear()
            self.fields[k].setText(p)
    def save(self):
        try:
            cert=self.fields['cert'].text(); pw=self.fields['password'].text()
            if self.rempw.isChecked() and (not self.remcert.isChecked() or not pw):raise ValueError()
            if self.remcert.isChecked() and not Path(cert).is_file():raise ValueError()
            credentials.save(self.settings,dict(cert=cert if self.remcert.isChecked() else '',cnpj=self.fields['cnpj'].text(),out=self.fields['out'].text(),env=self.env.currentText(),remember_password=self.rempw.isChecked()),pw if self.rempw.isChecked() else None); self.record('Aplicativo: configurações salvas'); return True
        except Exception: self.record('Falha técnica: armazenamento de credenciais'); QMessageBox.warning(self,'Configurações','Confira certificado, senha e credenciais do Windows.'); return False
    def remove(self):
        try:
            s=credentials.load(self.settings); s.update(cert='',remember_password=False); credentials.save(self.settings,s,None); self.fields['cert'].clear(); self.fields['password'].clear(); self.remcert.setChecked(False); self.rempw.setChecked(False); self.record('Aplicativo: credenciais removidas')
        except Exception:self.record('Falha técnica: remoção de credenciais'); QMessageBox.warning(self,'Credenciais','Não foi possível remover as credenciais.')
    def folder(self):
        try:p=Path(self.fields['out'].text()); p.mkdir(parents=True,exist_ok=True); os.startfile(str(p))
        except Exception: QMessageBox.warning(self,'Pasta','Não foi possível abrir a pasta.')
    def export(self):
        p=QFileDialog.getSaveFileName(self,'Exportar diagnóstico','CCP_Diagnostico.txt','Texto (*.txt)')[0]
        if p:
            try:Path(p).write_text(self.logfile.read_text(encoding='utf-8'),encoding='utf-8-sig')
            except OSError:QMessageBox.warning(self,'Diagnóstico','Não foi possível exportar.')
    def record(self,msg):
        msg=str(msg); allowed=('Consultando NSU ','HTTP ','Nota processada: NSU ','Consulta interrompida','Sem avanço','Fim da distribuição','Consulta incompleta','Início','Duração','Falha técnica','Aplicativo','Contagens')
        if msg.startswith(('Falha NSU','Falha de classificação')):msg=msg.split(':',1)[0]+' — detalhes omitidos'
        elif not msg.startswith(allowed):msg='Resposta da API: '+(', '.join(sorted(set(re.findall(r'\bE\d{4,6}\b',msg)))) or 'detalhes omitidos')
        line=datetime.now().isoformat(timespec='seconds')+' | '+msg; self.log.appendPlainText(line)
        try:
            with self.logfile.open('a',encoding='utf-8') as f:f.write(line+'\n')
        except OSError:pass
    def get_config(self):
        # Recover only credentials belonging to the currently selected certificate.
        if self.rempw.isChecked() and not self.fields['password'].text():
            try:
                saved=credentials.load(self.settings)
                if saved.get('remember_password') and saved.get('cert') and os.path.normcase(os.path.abspath(saved['cert']))==os.path.normcase(os.path.abspath(self.fields['cert'].text())):
                    self.fields['password'].setText(credentials.password())
            except Exception:self.record('Falha técnica: recuperação de credenciais do Windows')
        cfg={k:(w.currentText() if isinstance(w,QComboBox) else str(w.value()) if isinstance(w,QSpinBox) else w.text()) for k,w in self.fields.items()}; cfg.update(env=self.env.currentText(),format='XML' if self.operation.currentIndex()==1 else 'CONSULTA')
        return cfg
    def start(self):
        if self.busy:return
        cfg=self.get_config()
        if not valid_cnpj(re.sub(r'\D','',cfg['cnpj'])) or not Path(cfg['cert']).is_file() or not cfg['password']:
            QMessageBox.warning(self,'Consulta','Confira o CNPJ e configure o certificado e a senha.');return
        # Do not rewrite the Windows vault on every query. Explicit Save remains available.
        self.busy=True; self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.go.setEnabled(False); self.result=None; self.render(); self.summary.setText('Consultando API…'); self.breakdown.clear(); self.progress.setRange(0,0); self.record('Início da consulta')
        def worker():
            t=time.monotonic()
            try:run(cfg,self.q.put,None)
            except Exception as e:
                loc=' > '.join(f'{Path(f.filename).name}:{f.lineno}' for f in traceback.extract_tb(e.__traceback__)[-5:]); self.q.put(f'Falha técnica: {type(e).__name__} | {loc}'+(' | '+str(e) if isinstance(e,RuntimeError) and str(e).startswith(('Certificado A1:', 'Falha TLS:')) else '')); self.q.put(('done',False))
            else:self.q.put(('done',True))
            finally:cfg['password']=''; self.q.put(f'Duração: {time.monotonic()-t:.1f} s')
        threading.Thread(target=worker,daemon=True).start()
    def start_batch(self,retry):
        if self.busy:return
        cfg=self.get_config()
        try:
            companies=list(self.failed) if retry else parse_companies(self.batch_input.toPlainText())
            if not companies or not Path(cfg['cert']).is_file() or not cfg['password']:raise ValueError('Confira CNPJs e certificado.')
        except ValueError as e:QMessageBox.warning(self,'Lote',str(e));return
        if retry and self.batch_cfg:
            cfg.update(self.batch_cfg)
        else:
            cfg.update(month=self.batch_month.currentText(),year=str(self.batch_year.value()),format='XML' if self.batch_operation.currentIndex()==1 else 'CONSULTA')
            self.batch_results.clear(); self.batch_table.setRowCount(0); self.batch_cfg={k:cfg[k] for k in ('month','year','env','format','out')}
        self.batch_month.setCurrentText(cfg['month']); self.batch_year.setValue(int(cfg['year'])); self.batch_operation.setCurrentIndex(int(cfg['format']=='XML'))
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(False)
        self.batch_run_label=f"{cfg['month']}/{cfg['year']} — {self.batch_operation.currentText()}"
        cfg['nsu']='0'; self.failed=[]; self.control=Control(); self.busy=True
        self.go.setEnabled(False); self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.pause.setEnabled(True); self.stop.setEnabled(True); self.pause.setText('Pausar')
        self.batch_progress.setRange(0,len(companies)); self.batch_progress.setValue(0); self.batch_status.setText('Processando… '+self.batch_run_label)
        for c in companies:self.batch_update(c,'Aguardando',None,0)
        def worker():
            try: pending=execute(cfg,companies,self.control,self.q.put,run)
            finally:cfg['password']=''
            self.q.put(('batch_done',pending))
        threading.Thread(target=worker,daemon=True).start()
    def batch_update(self,cnpj,status,result,done):
        row=next((i for i in range(self.batch_table.rowCount()) if self.batch_table.item(i,0).text()==cnpj),-1)
        if row<0:row=self.batch_table.rowCount(); self.batch_table.insertRow(row)
        if result:self.batch_results[cnpj]=result
        else:self.batch_results.pop(cnpj,None)
        vals=[cnpj,(result['company'] or 'Razão social indisponível') if result else 'Aguardando identificação',status,str(len(result['rows'])) if result else '—',str(result['imported']) if result else '—',money(result['totals']['NORMAL']) if result else '—']
        for i,val in enumerate(vals):self.batch_table.setItem(row,i,QTableWidgetItem(val))
        self.batch_progress.setValue(done)
        for i in range(6):
            item=self.batch_table.item(row,i); item.setToolTip(item.text())
    def batch_done(self,pending):
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(True)
        self.failed=pending; self.busy=False; self.control=None; self.go.setEnabled(True); self.batch_go.setEnabled(True); self.retry.setEnabled(bool(pending)); self.pause.setEnabled(False); self.stop.setEnabled(False); self.batch_status.setText(f'Lote encerrado — {self.batch_run_label} — {len(pending)} pendência(s)')
    def toggle_pause(self):
        if self.control:
            paused=self.control.toggle(); self.pause.setText('Continuar' if paused else 'Pausar'); self.batch_status.setText('Pausa solicitada' if paused else 'Processando…')
    def cancel_batch(self):
        if self.control:self.control.cancel(); self.batch_status.setText('Cancelando após a requisição atual…')
    def show_batch_result(self,row,col):
        if self.busy:return
        r=self.batch_results.get(self.batch_table.item(row,0).text())
        if r:self.operation.setCurrentIndex(int(r.get('download',False))); self.result=r; self.fields['cnpj'].setText(r['cnpj']); self.fields['month'].setCurrentText(f"{r['month']:02d}"); self.fields['year'].setValue(r['year']); self.render(); self.navigate(0)
    def poll(self):
        while not self.q.empty():
            m=self.q.get()
            if isinstance(m,tuple):
                if m[0]=='update_check':self.on_update_check(m[1],m[2])
                elif m[0]=='update_error':
                    self.update_busy=False; self.update_button.setEnabled(True); self.record('Falha técnica: atualização | '+m[2])
                    if not m[1]:QMessageBox.warning(self,'Atualizações','Não foi possível consultar ou baixar a atualização. Tente novamente.')
                elif m[0]=='update_ready':self.on_update_ready(m[1])
                elif m[0]=='batch':self.batch_update(*m[1:])
                elif m[0]=='batch_done':self.batch_done(m[1])
                elif m[0]=='report':self.result=m[1]; self.render()
                elif m[0]=='done':
                    self.busy=False; self.batch_go.setEnabled(True); self.retry.setEnabled(bool(self.failed)); self.go.setEnabled(True); self.progress.setRange(0,1); self.progress.setValue(int(bool(m[1] and self.result and self.result['complete'])))
                    if not m[1]:self.summary.setText('Falha na consulta — consulte Diagnóstico.')
            else:self.record(m)
    def render(self,*_):
        self.table.setRowCount(0); r=self.result
        if not r:
            for w in self.metrics:w.setText('—')
            return
        rows=r['rows']; dark=self.theme.currentText()=='Escuro'; idx=self.filter.currentIndex(); statuses={1:'NORMAL',2:'CANCELADA',4:'SUBSTITUIDA',5:'DEVOLUCAO',6:'ESTORNO',7:'A CONFERIR'}
        selected=[n for n in rows if idx==0 or (idx==3 and n.get('retentions')) or n['classification']==statuses.get(idx)]
        self.table.setRowCount(len(selected))
        for i,n in enumerate(selected):
            ret=n.get('retentions',[]); st=n['classification']; vals=[n['number'],n['date'],n['taker'],st,money(n['amount']),', '.join(ret) or 'Não identificadas']
            shade=('#492b35' if dark else '#fde8e8') if st=='CANCELADA' else (('#51401e' if dark else '#fff0c2') if ret else None)
            for j,val in enumerate(vals):
                item=QTableWidgetItem(str(val)); item.setToolTip(str(val));
                if shade:item.setBackground(QColor(shade))
                if j==3:item.setForeground(QColor(('#86efac' if dark else '#166534') if st=='NORMAL' else ('#fca5a5' if dark else '#991b1b')))
                if j==4:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i,j,item)
            key=str(n.get('key',''))
            button=QPushButton(); button.setIcon(self.pdf_icon(dark)); button.setIconSize(QSize(24,24)); button.setFixedSize(36,32); button.setAccessibleName('Ver PDF da nota '+str(n['number'])); button.setEnabled(bool(re.fullmatch(r'[0-9]{50}',key)))
            cell=QWidget(); cell.setStyleSheet('background:'+shade+';' if shade else 'background:transparent;'); layout=QHBoxLayout(cell); layout.setContentsMargins(0,0,0,0); layout.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(button); button.setStyleSheet('QPushButton {background:transparent;border:0;padding:0;} QPushButton:hover {background:rgba(128,128,128,40);border-radius:4px;}')
            button.setToolTip('Copia a chave e abre a consulta pública oficial' if button.isEnabled() else 'Chave de acesso indisponível')
            button.clicked.connect(lambda checked=False,k=key:self.open_pdf(k)); self.table.setCellWidget(i,6,cell)
        for w,val in zip(self.metrics,[money(r['totals']['NORMAL']),str(len(rows)),str(r['counts']['CANCELADA']),str(sum(bool(n.get('retentions')) for n in rows))]):w.setText(val)
        self.summary.setText(f"{r['company'] or r['cnpj']} • {r['month']:02d}/{r['year']} • XMLs gravados: {r['imported']} • {len(selected)}/{len(rows)} exibidas\n"+('Histórico disponível consultado; eventos podem estar ausentes.' if r['complete'] else 'ATENÇÃO: consulta incompleta — faturamento parcial.'))
        self.breakdown.setText(' | '.join(f"{k}: {r['counts'][k]} ({money(v)})" for k,v in r['totals'].items()))
    @staticmethod
    def pdf_icon(dark):
        pix=QPixmap(48,48); pix.fill(Qt.GlobalColor.transparent)
        p=QPainter(pix); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        red=QColor('#fca5a5' if dark else '#b91c1c')
        p.setPen(QPen(red,2.5)); p.setBrush(QColor('#34232a' if dark else '#ffffff'))
        p.drawPolygon(QPolygonF([QPointF(10,3),QPointF(29,3),QPointF(39,13),QPointF(39,45),QPointF(10,45)]))
        p.drawLine(29,3,29,13); p.drawLine(29,13,39,13)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(red); p.drawRoundedRect(QRectF(3,21,42,17),3,3)
        p.setPen(QColor('#35191e' if dark else '#ffffff')); f=QFont('Segoe UI'); f.setPixelSize(13); f.setBold(True); p.setFont(f); p.drawText(QRectF(3,21,42,17),Qt.AlignmentFlag.AlignCenter,'PDF'); p.end()
        return QIcon(pix)
    def open_pdf(self,key):
        if not re.fullmatch(r'[0-9]{50}',key):return
        QApplication.clipboard().setText(key)
        if QDesktopServices.openUrl(QUrl('https://www.nfse.gov.br/consultapublica')):
            self.record('Aplicativo: consulta pública aberta; chave copiada')
            self.statusBar().showMessage('Chave copiada. Cole no portal (Ctrl+V) para consultar o PDF.',15000)
        else:
            self.record('Falha técnica: abertura da consulta pública')
            QMessageBox.warning(self,'Ver PDF','Não foi possível abrir o navegador. A chave foi copiada.')
    def apply(self,*_):
        dark=self.theme.currentText()=='Escuro'; size=int(self.size.currentText()); bg,side,field,fg,border,accent,hover=('#111827','#192231','#1e293b','#e5e7eb','#334155','#60a5fa','#30445d') if dark else ('#f5f7fa','#edf1f6','#ffffff','#172536','#dbe2ea','#23588d','#dce8f8')
        QApplication.instance().setFont(QFont('Segoe UI',size)); self.setStyleSheet(f'''QWidget {{background:{bg};color:{fg};}} QFrame#sidebar,QFrame#sidebar QLabel {{background:{side};}} QLabel#heading {{font-size:{size+8}pt;font-weight:600;}} QLabel#brand {{font-size:{size+5}pt;font-weight:700;}} QFrame#metric {{background:{field};border:1px solid {border};border-radius:8px;}} QFrame#metric QLabel {{background:{field};}} QLabel#metricValue {{font-size:{size+5}pt;font-weight:600;color:{accent};}} QPushButton,QLineEdit,QComboBox,QSpinBox {{background:{field};border:1px solid {border};border-radius:5px;padding:7px;}} QPushButton:hover,QPushButton:checked {{background:{hover};}} QPushButton#primary {{background:#23588d;color:white;font-weight:600;}} QPushButton:disabled {{color:#888;}} QTableWidget,QPlainTextEdit {{background:{field};alternate-background-color:{side};border:1px solid {border};gridline-color:{border};}} QHeaderView::section {{background:{side};color:{fg};padding:8px;border:0;border-bottom:1px solid {border};}} QProgressBar {{background:{border};border:0;}} QProgressBar::chunk {{background:{accent};}} QComboBox QAbstractItemView {{background:{field};selection-background-color:{hover};}}'''); self.table.verticalHeader().setDefaultSectionSize(max(42,size*3+8)); self.render()
        try:self.appearance.write_text(json.dumps(dict(theme=self.theme.currentText(),size=size)),encoding='utf-8')
        except OSError:pass
    def closeEvent(self,e):
        if self.busy:QMessageBox.information(self,'Consulta','Aguarde o término da consulta.'); e.ignore()
        else:e.accept()
if __name__=='__main__':
    app=QApplication(sys.argv); w=Window(); w.show(); sys.exit(app.exec())
):return
        QApplication.clipboard().setText(value)
        if not hasattr(self,'copy_notice'):
            self.copy_notice=QLabel('Copiado!',self)
            self.copy_notice.setStyleSheet('background:#23588d;color:white;padding:6px 12px;border-radius:5px;')
            self.copy_timer=QTimer(self); self.copy_timer.setSingleShot(True); self.copy_timer.timeout.connect(self.copy_notice.hide)
        self.copy_notice.adjustSize()
        pos=self.mapFromGlobal(QCursor.pos())
        self.copy_notice.move(max(0,min(pos.x()+12,self.width()-self.copy_notice.width())),max(0,min(pos.y()+12,self.height()-self.copy_notice.height())))
        self.copy_notice.raise_(); self.copy_notice.show(); self.copy_timer.start(700)
    def copy_cell(self,table,row,col,money_col):
        if col==money_col:
            item=table.item(row,col)
            if item:self.copy_money(item.text())
    def navigate(self,i):
        self.stack.setCurrentIndex(i)
        for j,b in enumerate(self.nav):b.setChecked(i==j)
    def update_status(self,*_):
        self.certstatus.setText('Certificado A1: '+('selecionado' if Path(self.fields['cert'].text()).is_file() else 'não configurado')); self.envlabel.setText('Ambiente: '+self.env.currentText())
    def choose(self,k):
        p=QFileDialog.getOpenFileName(self,'Certificado','','Certificado (*.pfx *.p12)')[0] if k=='cert' else QFileDialog.getExistingDirectory(self,'Pasta de destino')
        if p:
            if k=='cert' and os.path.normcase(os.path.abspath(p))!=os.path.normcase(os.path.abspath(self.fields[k].text())):self.fields['password'].clear()
            self.fields[k].setText(p)
    def save(self):
        try:
            cert=self.fields['cert'].text(); pw=self.fields['password'].text()
            if self.rempw.isChecked() and (not self.remcert.isChecked() or not pw):raise ValueError()
            if self.remcert.isChecked() and not Path(cert).is_file():raise ValueError()
            credentials.save(self.settings,dict(cert=cert if self.remcert.isChecked() else '',cnpj=self.fields['cnpj'].text(),out=self.fields['out'].text(),env=self.env.currentText(),remember_password=self.rempw.isChecked()),pw if self.rempw.isChecked() else None); self.record('Aplicativo: configurações salvas'); return True
        except Exception: self.record('Falha técnica: armazenamento de credenciais'); QMessageBox.warning(self,'Configurações','Confira certificado, senha e credenciais do Windows.'); return False
    def remove(self):
        try:
            s=credentials.load(self.settings); s.update(cert='',remember_password=False); credentials.save(self.settings,s,None); self.fields['cert'].clear(); self.fields['password'].clear(); self.remcert.setChecked(False); self.rempw.setChecked(False); self.record('Aplicativo: credenciais removidas')
        except Exception:self.record('Falha técnica: remoção de credenciais'); QMessageBox.warning(self,'Credenciais','Não foi possível remover as credenciais.')
    def folder(self):
        try:p=Path(self.fields['out'].text()); p.mkdir(parents=True,exist_ok=True); os.startfile(str(p))
        except Exception: QMessageBox.warning(self,'Pasta','Não foi possível abrir a pasta.')
    def export(self):
        p=QFileDialog.getSaveFileName(self,'Exportar diagnóstico','CCP_Diagnostico.txt','Texto (*.txt)')[0]
        if p:
            try:Path(p).write_text(self.logfile.read_text(encoding='utf-8'),encoding='utf-8-sig')
            except OSError:QMessageBox.warning(self,'Diagnóstico','Não foi possível exportar.')
    def record(self,msg):
        msg=str(msg); allowed=('Consultando NSU ','HTTP ','Nota processada: NSU ','Consulta interrompida','Sem avanço','Fim da distribuição','Consulta incompleta','Início','Duração','Falha técnica','Aplicativo','Contagens')
        if msg.startswith(('Falha NSU','Falha de classificação')):msg=msg.split(':',1)[0]+' — detalhes omitidos'
        elif not msg.startswith(allowed):msg='Resposta da API: '+(', '.join(sorted(set(re.findall(r'\bE\d{4,6}\b',msg)))) or 'detalhes omitidos')
        line=datetime.now().isoformat(timespec='seconds')+' | '+msg; self.log.appendPlainText(line)
        try:
            with self.logfile.open('a',encoding='utf-8') as f:f.write(line+'\n')
        except OSError:pass
    def get_config(self):
        # Recover only credentials belonging to the currently selected certificate.
        if self.rempw.isChecked() and not self.fields['password'].text():
            try:
                saved=credentials.load(self.settings)
                if saved.get('remember_password') and saved.get('cert') and os.path.normcase(os.path.abspath(saved['cert']))==os.path.normcase(os.path.abspath(self.fields['cert'].text())):
                    self.fields['password'].setText(credentials.password())
            except Exception:self.record('Falha técnica: recuperação de credenciais do Windows')
        cfg={k:(w.currentText() if isinstance(w,QComboBox) else str(w.value()) if isinstance(w,QSpinBox) else w.text()) for k,w in self.fields.items()}; cfg.update(env=self.env.currentText(),format='XML' if self.operation.currentIndex()==1 else 'CONSULTA')
        return cfg
    def start(self):
        if self.busy:return
        cfg=self.get_config()
        if not valid_cnpj(re.sub(r'\D','',cfg['cnpj'])) or not Path(cfg['cert']).is_file() or not cfg['password']:
            QMessageBox.warning(self,'Consulta','Confira o CNPJ e configure o certificado e a senha.');return
        # Do not rewrite the Windows vault on every query. Explicit Save remains available.
        self.busy=True; self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.go.setEnabled(False); self.result=None; self.render(); self.summary.setText('Consultando API…'); self.breakdown.clear(); self.progress.setRange(0,0); self.record('Início da consulta')
        def worker():
            t=time.monotonic()
            try:run(cfg,self.q.put,None)
            except Exception as e:
                loc=' > '.join(f'{Path(f.filename).name}:{f.lineno}' for f in traceback.extract_tb(e.__traceback__)[-5:]); self.q.put(f'Falha técnica: {type(e).__name__} | {loc}'+(' | '+str(e) if isinstance(e,RuntimeError) and str(e).startswith(('Certificado A1:', 'Falha TLS:')) else '')); self.q.put(('done',False))
            else:self.q.put(('done',True))
            finally:cfg['password']=''; self.q.put(f'Duração: {time.monotonic()-t:.1f} s')
        threading.Thread(target=worker,daemon=True).start()
    def start_batch(self,retry):
        if self.busy:return
        cfg=self.get_config()
        try:
            companies=list(self.failed) if retry else parse_companies(self.batch_input.toPlainText())
            if not companies or not Path(cfg['cert']).is_file() or not cfg['password']:raise ValueError('Confira CNPJs e certificado.')
        except ValueError as e:QMessageBox.warning(self,'Lote',str(e));return
        if retry and self.batch_cfg:
            cfg.update(self.batch_cfg)
        else:
            cfg.update(month=self.batch_month.currentText(),year=str(self.batch_year.value()),format='XML' if self.batch_operation.currentIndex()==1 else 'CONSULTA')
            self.batch_results.clear(); self.batch_table.setRowCount(0); self.batch_cfg={k:cfg[k] for k in ('month','year','env','format','out')}
        self.batch_month.setCurrentText(cfg['month']); self.batch_year.setValue(int(cfg['year'])); self.batch_operation.setCurrentIndex(int(cfg['format']=='XML'))
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(False)
        self.batch_run_label=f"{cfg['month']}/{cfg['year']} — {self.batch_operation.currentText()}"
        cfg['nsu']='0'; self.failed=[]; self.control=Control(); self.busy=True
        self.go.setEnabled(False); self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.pause.setEnabled(True); self.stop.setEnabled(True); self.pause.setText('Pausar')
        self.batch_progress.setRange(0,len(companies)); self.batch_progress.setValue(0); self.batch_status.setText('Processando… '+self.batch_run_label)
        for c in companies:self.batch_update(c,'Aguardando',None,0)
        def worker():
            try: pending=execute(cfg,companies,self.control,self.q.put,run)
            finally:cfg['password']=''
            self.q.put(('batch_done',pending))
        threading.Thread(target=worker,daemon=True).start()
    def batch_update(self,cnpj,status,result,done):
        row=next((i for i in range(self.batch_table.rowCount()) if self.batch_table.item(i,0).text()==cnpj),-1)
        if row<0:row=self.batch_table.rowCount(); self.batch_table.insertRow(row)
        if result:self.batch_results[cnpj]=result
        else:self.batch_results.pop(cnpj,None)
        vals=[cnpj,(result['company'] or 'Razão social indisponível') if result else 'Aguardando identificação',status,str(len(result['rows'])) if result else '—',str(result['imported']) if result else '—',money(result['totals']['NORMAL']) if result else '—']
        for i,val in enumerate(vals):self.batch_table.setItem(row,i,QTableWidgetItem(val))
        self.batch_progress.setValue(done)
        for i in range(6):
            item=self.batch_table.item(row,i); item.setToolTip(item.text())
    def batch_done(self,pending):
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(True)
        self.failed=pending; self.busy=False; self.control=None; self.go.setEnabled(True); self.batch_go.setEnabled(True); self.retry.setEnabled(bool(pending)); self.pause.setEnabled(False); self.stop.setEnabled(False); self.batch_status.setText(f'Lote encerrado — {self.batch_run_label} — {len(pending)} pendência(s)')
    def toggle_pause(self):
        if self.control:
            paused=self.control.toggle(); self.pause.setText('Continuar' if paused else 'Pausar'); self.batch_status.setText('Pausa solicitada' if paused else 'Processando…')
    def cancel_batch(self):
        if self.control:self.control.cancel(); self.batch_status.setText('Cancelando após a requisição atual…')
    def show_batch_result(self,row,col):
        if self.busy:return
        r=self.batch_results.get(self.batch_table.item(row,0).text())
        if r:self.operation.setCurrentIndex(int(r.get('download',False))); self.result=r; self.fields['cnpj'].setText(r['cnpj']); self.fields['month'].setCurrentText(f"{r['month']:02d}"); self.fields['year'].setValue(r['year']); self.render(); self.navigate(0)
    def poll(self):
        while not self.q.empty():
            m=self.q.get()
            if isinstance(m,tuple):
                if m[0]=='update_check':self.on_update_check(m[1],m[2])
                elif m[0]=='update_error':
                    self.update_busy=False; self.update_button.setEnabled(True); self.record('Falha técnica: atualização | '+m[2])
                    if not m[1]:QMessageBox.warning(self,'Atualizações','Não foi possível consultar ou baixar a atualização. Tente novamente.')
                elif m[0]=='update_ready':self.on_update_ready(m[1])
                elif m[0]=='batch':self.batch_update(*m[1:])
                elif m[0]=='batch_done':self.batch_done(m[1])
                elif m[0]=='report':self.result=m[1]; self.render()
                elif m[0]=='done':
                    self.busy=False; self.batch_go.setEnabled(True); self.retry.setEnabled(bool(self.failed)); self.go.setEnabled(True); self.progress.setRange(0,1); self.progress.setValue(int(bool(m[1] and self.result and self.result['complete'])))
                    if not m[1]:self.summary.setText('Falha na consulta — consulte Diagnóstico.')
            else:self.record(m)
    def render(self,*_):
        self.table.setRowCount(0); r=self.result
        if not r:
            for w in self.metrics:w.setText('—')
            return
        rows=r['rows']; dark=self.theme.currentText()=='Escuro'; idx=self.filter.currentIndex(); statuses={1:'NORMAL',2:'CANCELADA',4:'SUBSTITUIDA',5:'DEVOLUCAO',6:'ESTORNO',7:'A CONFERIR'}
        selected=[n for n in rows if idx==0 or (idx==3 and n.get('retentions')) or n['classification']==statuses.get(idx)]
        self.table.setRowCount(len(selected))
        for i,n in enumerate(selected):
            ret=n.get('retentions',[]); st=n['classification']; vals=[n['number'],n['date'],n['taker'],st,money(n['amount']),', '.join(ret) or 'Não identificadas']
            shade=('#492b35' if dark else '#fde8e8') if st=='CANCELADA' else (('#51401e' if dark else '#fff0c2') if ret else None)
            for j,val in enumerate(vals):
                item=QTableWidgetItem(str(val)); item.setToolTip(str(val));
                if shade:item.setBackground(QColor(shade))
                if j==3:item.setForeground(QColor(('#86efac' if dark else '#166534') if st=='NORMAL' else ('#fca5a5' if dark else '#991b1b')))
                if j==4:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i,j,item)
            key=str(n.get('key',''))
            button=QPushButton(); button.setIcon(self.pdf_icon(dark)); button.setIconSize(QSize(24,24)); button.setFixedSize(36,32); button.setAccessibleName('Ver PDF da nota '+str(n['number'])); button.setEnabled(bool(re.fullmatch(r'[0-9]{50}',key)))
            cell=QWidget(); cell.setStyleSheet('background:'+shade+';' if shade else 'background:transparent;'); layout=QHBoxLayout(cell); layout.setContentsMargins(0,0,0,0); layout.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(button); button.setStyleSheet('QPushButton {background:transparent;border:0;padding:0;} QPushButton:hover {background:rgba(128,128,128,40);border-radius:4px;}')
            button.setToolTip('Copia a chave e abre a consulta pública oficial' if button.isEnabled() else 'Chave de acesso indisponível')
            button.clicked.connect(lambda checked=False,k=key:self.open_pdf(k)); self.table.setCellWidget(i,6,cell)
        for w,val in zip(self.metrics,[money(r['totals']['NORMAL']),str(len(rows)),str(r['counts']['CANCELADA']),str(sum(bool(n.get('retentions')) for n in rows))]):w.setText(val)
        self.summary.setText(f"{r['company'] or r['cnpj']} • {r['month']:02d}/{r['year']} • XMLs gravados: {r['imported']} • {len(selected)}/{len(rows)} exibidas\n"+('Histórico disponível consultado; eventos podem estar ausentes.' if r['complete'] else 'ATENÇÃO: consulta incompleta — faturamento parcial.'))
        self.breakdown.setText(' | '.join(f"{k}: {r['counts'][k]} ({money(v)})" for k,v in r['totals'].items()))
    @staticmethod
    def pdf_icon(dark):
        pix=QPixmap(48,48); pix.fill(Qt.GlobalColor.transparent)
        p=QPainter(pix); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        red=QColor('#fca5a5' if dark else '#b91c1c')
        p.setPen(QPen(red,2.5)); p.setBrush(QColor('#34232a' if dark else '#ffffff'))
        p.drawPolygon(QPolygonF([QPointF(10,3),QPointF(29,3),QPointF(39,13),QPointF(39,45),QPointF(10,45)]))
        p.drawLine(29,3,29,13); p.drawLine(29,13,39,13)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(red); p.drawRoundedRect(QRectF(3,21,42,17),3,3)
        p.setPen(QColor('#35191e' if dark else '#ffffff')); f=QFont('Segoe UI'); f.setPixelSize(13); f.setBold(True); p.setFont(f); p.drawText(QRectF(3,21,42,17),Qt.AlignmentFlag.AlignCenter,'PDF'); p.end()
        return QIcon(pix)
    def open_pdf(self,key):
        if not re.fullmatch(r'[0-9]{50}',key):return
        QApplication.clipboard().setText(key)
        if QDesktopServices.openUrl(QUrl('https://www.nfse.gov.br/consultapublica')):
            self.record('Aplicativo: consulta pública aberta; chave copiada')
            self.statusBar().showMessage('Chave copiada. Cole no portal (Ctrl+V) para consultar o PDF.',15000)
        else:
            self.record('Falha técnica: abertura da consulta pública')
            QMessageBox.warning(self,'Ver PDF','Não foi possível abrir o navegador. A chave foi copiada.')
    def apply(self,*_):
        dark=self.theme.currentText()=='Escuro'; size=int(self.size.currentText()); bg,side,field,fg,border,accent,hover=('#111827','#192231','#1e293b','#e5e7eb','#334155','#60a5fa','#30445d') if dark else ('#f5f7fa','#edf1f6','#ffffff','#172536','#dbe2ea','#23588d','#dce8f8')
        QApplication.instance().setFont(QFont('Segoe UI',size)); self.setStyleSheet(f'''QWidget {{background:{bg};color:{fg};}} QFrame#sidebar,QFrame#sidebar QLabel {{background:{side};}} QLabel#heading {{font-size:{size+8}pt;font-weight:600;}} QLabel#brand {{font-size:{size+5}pt;font-weight:700;}} QFrame#metric {{background:{field};border:1px solid {border};border-radius:8px;}} QFrame#metric QLabel {{background:{field};}} QLabel#metricValue {{font-size:{size+5}pt;font-weight:600;color:{accent};}} QPushButton,QLineEdit,QComboBox,QSpinBox {{background:{field};border:1px solid {border};border-radius:5px;padding:7px;}} QPushButton:hover,QPushButton:checked {{background:{hover};}} QPushButton#primary {{background:#23588d;color:white;font-weight:600;}} QPushButton:disabled {{color:#888;}} QTableWidget,QPlainTextEdit {{background:{field};alternate-background-color:{side};border:1px solid {border};gridline-color:{border};}} QHeaderView::section {{background:{side};color:{fg};padding:8px;border:0;border-bottom:1px solid {border};}} QProgressBar {{background:{border};border:0;}} QProgressBar::chunk {{background:{accent};}} QComboBox QAbstractItemView {{background:{field};selection-background-color:{hover};}}'''); self.table.verticalHeader().setDefaultSectionSize(max(42,size*3+8)); self.render()
        try:self.appearance.write_text(json.dumps(dict(theme=self.theme.currentText(),size=size)),encoding='utf-8')
        except OSError:pass
    def closeEvent(self,e):
        if self.busy:QMessageBox.information(self,'Consulta','Aguarde o término da consulta.'); e.ignore()
        else:e.accept()
if __name__=='__main__':
    app=QApplication(sys.argv); w=Window(); w.show(); sys.exit(app.exec())
):
            self.window().copy_money(self.text())
        super().mouseReleaseEvent(event)

class BlockProgress(QProgressBar):
    def __init__(self):
        super().__init__()
        self.phase=0
        self.animation=QTimer(self)
        self.animation.timeout.connect(self.advance)
        self.animation.start(100)
    def advance(self):
        if self.maximum()==0:
            self.phase=(self.phase+1)%24
            self.update()
    def paintEvent(self,event):
        p=QPainter(self)
        dark=self.window().theme.currentText()=='Escuro' if hasattr(self.window(),'theme') else False
        count=24
        gap=3
        width=max(1,(self.width()-(count-1)*gap)/count)
        ratio=(self.value()-self.minimum())/max(1,self.maximum()-self.minimum())
        for i in range(count):
            active=((i-self.phase)%count<5) if self.maximum()==0 else i<count*max(0,ratio)
            p.fillRect(QRectF(i*(width+gap),0,width,self.height()),QColor(('#60a5fa' if dark else '#23588d') if active else ('#334155' if dark else '#dbe2ea')))
        p.end()

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('CCP Fiscal | 0.23'); self.resize(1240,820); self.setMinimumSize(850,600)
        self.base=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'; self.base.mkdir(parents=True,exist_ok=True)
        self.settings=self.base/'configuracoes.json'; self.appearance=self.base/'aparencia.json'; self.logfile=self.base/'diagnostico.txt'
        try: saved=credentials.load(self.settings)
        except Exception: saved={}
        try: ap=json.loads(self.appearance.read_text(encoding='utf-8'))
        except Exception: ap={}
        self.q=queue.Queue(); self.update_busy=False; self.busy=False; self.control=None; self.batch_results={}; self.failed=[]; self.batch_cfg=None; self.result=None; self.saved_cert=saved.get('cert',''); self.fields={}
        central=QWidget(); self.setCentralWidget(central); outer=QHBoxLayout(central); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        side=QFrame(); side.setObjectName('sidebar'); side.setFixedWidth(205); sl=QVBoxLayout(side); sl.setContentsMargins(16,24,16,16)
        brand=QLabel('CCP | Fiscal'); brand.setObjectName('brand'); sl.addWidget(brand); sl.addWidget(QLabel('NFS-e Downloader')); sl.addSpacing(24)
        self.stack=QStackedWidget(); self.nav=[]
        for i,name in enumerate(['Consulta fiscal','Configurações','Diagnóstico','Consulta em lote']):
            b=QPushButton(name); b.setCheckable(True); b.clicked.connect(lambda _,j=i:self.navigate(j)); sl.addWidget(b); self.nav.append(b)
        sl.addStretch(); self.certstatus=QLabel(); self.certstatus.setWordWrap(True); sl.addWidget(self.certstatus); sl.addWidget(QLabel('Desktop • v0.23')); outer.addWidget(side); outer.addWidget(self.stack,1)
        page=QWidget(); v=QVBoxLayout(page); v.setContentsMargins(24,20,24,16); v.setSpacing(12); self.stack.addWidget(page)
        title=QLabel('Consulta de NFS-e'); title.setObjectName('heading'); v.addWidget(title)
        form=QGridLayout(); prev=date.today().replace(day=1)-timedelta(days=1)
        self.fields['cnpj']=QLineEdit(saved.get('cnpj','')); self.fields['cnpj'].setPlaceholderText('CNPJ do cliente'); self.fields['cnpj'].setMaxLength(18)
        self.fields['month']=QComboBox(); self.fields['month'].addItems([f'{i:02d}' for i in range(1,13)]); self.fields['month'].setCurrentIndex(prev.month-1)
        self.fields['year']=QSpinBox(); self.fields['year'].setRange(2000,2100); self.fields['year'].setValue(prev.year)
        self.operation=QComboBox(); self.operation.addItems(['Somente consultar NFS-e','Consultar e baixar XML'])
        for i,(label,w) in enumerate([('CNPJ do cliente',self.fields['cnpj']),('Mês',self.fields['month']),('Ano',self.fields['year']),('Operação',self.operation)]): form.addWidget(QLabel(label),0,i); form.addWidget(w,1,i)
        form.setColumnStretch(0,2); form.setColumnStretch(3,2); v.addLayout(form)
        actions=QHBoxLayout(); self.go=QPushButton('Executar consulta'); self.go.setObjectName('primary'); self.go.clicked.connect(self.start); actions.addWidget(self.go); b=QPushButton('Abrir pasta'); b.clicked.connect(self.folder); actions.addWidget(b); actions.addStretch(); self.envlabel=QLabel(); actions.addWidget(self.envlabel); v.addLayout(actions)
        self.progress=QProgressBar(); self.progress.setTextVisible(False); self.progress.setFixedHeight(5); self.progress.setRange(0,1); self.progress.setValue(0); v.addWidget(self.progress)
        cards=QHBoxLayout(); self.metrics=[]
        for label in ['Faturamento normal','Notas emitidas','Canceladas','Com retenções']:
            f=QFrame(); f.setObjectName('metric'); l=QVBoxLayout(f); l.addWidget(QLabel(label)); val=QLabel('—'); val.setObjectName('metricValue'); l.addWidget(val); self.metrics.append(val); cards.addWidget(f,1)
        v.addLayout(cards); self.summary=QLabel('Aguardando consulta'); self.summary.setWordWrap(True); v.addWidget(self.summary)
        bar=QHBoxLayout(); bar.addWidget(QLabel('Notas fiscais emitidas')); bar.addStretch(); self.filter=QComboBox(); self.filter.addItems(['Todas','Normais','Canceladas','Com retenções','Substituídas','Devoluções','Estornos','A conferir']); self.filter.currentIndexChanged.connect(self.render); bar.addWidget(self.filter); v.addLayout(bar)
        self.table=QTableWidget(0,7); self.table.setHorizontalHeaderLabels(['Número','Emissão','Tomador','Situação','Valor','Retenções','PDF']); self.table.verticalHeader().hide(); self.table.setAlternatingRowColors(True); self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive); self.table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch)
        for i,w in enumerate([80,110,240,135,145,170,64]):self.table.setColumnWidth(i,w)
        v.addWidget(self.table,1); self.breakdown=QLabel(''); self.breakdown.setWordWrap(True); v.addWidget(self.breakdown); v.addWidget(QLabel('Total gerencial; não equivale necessariamente à base tributável.'))
        settings=QWidget(); sv=QVBoxLayout(settings); sv.setContentsMargins(24,20,24,20); self.stack.addWidget(settings); h=QLabel('Configurações'); h.setObjectName('heading'); sv.addWidget(h)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); sv.addWidget(scroll); content=QWidget(); scroll.setWidget(content); fl=QFormLayout(content); fl.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for key,label,default in [('cert','Certificado A1',self.saved_cert),('password','Senha',''),('out','Pasta de destino',saved.get('out',str(Path.home()/'Documents'/'CCP-NFSe'))),('nsu','NSU inicial','0')]:
            w=QLineEdit(default); self.fields[key]=w
            if key=='password':w.setEchoMode(QLineEdit.EchoMode.Password)
            if key in ('cert','out'):
                row=QHBoxLayout(); row.addWidget(w); b=QPushButton('Procurar…'); b.clicked.connect(lambda _,k=key:self.choose(k)); row.addWidget(b); fl.addRow(label,row)
            else:fl.addRow(label,w)
        self.env=QComboBox(); self.env.addItems(list(HOSTS)); self.env.setCurrentText(saved.get('env','Produção')); self.env.currentTextChanged.connect(self.update_status); fl.addRow('Ambiente',self.env)
        self.remcert=QCheckBox('Lembrar certificado'); self.remcert.setChecked(bool(self.saved_cert)); self.rempw=QCheckBox('Lembrar senha'); self.rempw.setChecked(bool(saved.get('remember_password'))); fl.addRow(self.remcert); fl.addRow(self.rempw)
        b=QPushButton('Salvar configurações'); b.clicked.connect(self.save); fl.addRow(b); b=QPushButton('Remover credenciais'); b.clicked.connect(self.remove); fl.addRow(b)
        self.theme=QComboBox(); self.theme.addItems(['Claro','Escuro']); self.theme.setCurrentText(ap.get('theme','Claro')); fl.addRow('Tema',self.theme)
        self.size=QComboBox(); self.size.addItems(['9','10','12','14','16']); self.size.setCurrentText(str(ap.get('size',12))); fl.addRow('Fonte (pt)',self.size); self.theme.currentTextChanged.connect(self.apply); self.size.currentTextChanged.connect(self.apply)
        self.update_button=QPushButton('Verificar atualizações'); self.update_button.clicked.connect(self.check_updates); fl.addRow('Atualizações',self.update_button)
        history=QPushButton('Versões anteriores'); history.clicked.connect(lambda:QDesktopServices.openUrl(QUrl('https://github.com/gabrielmoreno12/ccp-fiscal-releases/releases'))); fl.addRow(history)
        diag=QWidget(); dl=QVBoxLayout(diag); dl.setContentsMargins(24,20,24,20); self.stack.addWidget(diag); h=QLabel('Funcionamento / erros'); h.setObjectName('heading'); dl.addWidget(h); self.log=QPlainTextEdit(); self.log.setReadOnly(True); dl.addWidget(self.log,1); b=QPushButton('Exportar diagnóstico'); b.clicked.connect(self.export); dl.addWidget(b)
        batch=QWidget(); bl=QVBoxLayout(batch); bl.setContentsMargins(24,20,24,20); self.stack.addWidget(batch)
        h=QLabel('Consulta em lote'); h.setObjectName('heading'); bl.addWidget(h)
        bl.addWidget(QLabel('Informe um CNPJ por linha. Certificado e destino vêm das Configurações.'))
        batch_form=QGridLayout()
        self.batch_month=QComboBox(); self.batch_month.addItems([f'{i:02d}' for i in range(1,13)]); self.batch_month.setCurrentIndex(prev.month-1)
        self.batch_year=QSpinBox(); self.batch_year.setRange(2000,2100); self.batch_year.setValue(prev.year)
        self.batch_operation=QComboBox(); self.batch_operation.addItems(['Somente consultar NFS-e','Consultar e baixar XML'])
        for i,(label,w) in enumerate([('Mês',self.batch_month),('Ano',self.batch_year),('Operação',self.batch_operation)]):batch_form.addWidget(QLabel(label),0,i); batch_form.addWidget(w,1,i)
        batch_form.setColumnStretch(2,1); bl.addLayout(batch_form)
        self.batch_input=QPlainTextEdit(); self.batch_input.setPlaceholderText('Cole os CNPJs aqui'); self.batch_input.setMaximumHeight(130); bl.addWidget(self.batch_input)
        buttons=QHBoxLayout(); self.batch_go=QPushButton('Iniciar lote'); self.batch_go.clicked.connect(lambda:self.start_batch(False)); buttons.addWidget(self.batch_go)
        self.retry=QPushButton('Repetir pendências'); self.retry.setEnabled(False); self.retry.clicked.connect(lambda:self.start_batch(True)); buttons.addWidget(self.retry)
        self.pause=QPushButton('Pausar'); self.pause.setEnabled(False); self.pause.clicked.connect(self.toggle_pause); buttons.addWidget(self.pause)
        self.stop=QPushButton('Cancelar'); self.stop.setEnabled(False); self.stop.clicked.connect(self.cancel_batch); buttons.addWidget(self.stop); bl.addLayout(buttons)
        self.batch_progress=QProgressBar(); bl.addWidget(self.batch_progress); self.batch_status=QLabel('Aguardando'); bl.addWidget(self.batch_status)
        self.batch_table=QTableWidget(0,6); self.batch_table.setHorizontalHeaderLabels(['CNPJ','Empresa','Situação','Notas','XMLs gravados','Faturamento normal']); self.batch_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);
        for i,w in [(0,165),(2,190),(3,65),(4,125),(5,175)]:self.batch_table.setColumnWidth(i,w)
        self.batch_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.batch_table.cellDoubleClicked.connect(self.show_batch_result); bl.addWidget(self.batch_table,1)
        bl.addWidget(QLabel('Duplo clique em uma empresa para abrir suas notas. Resultados mantidos nesta sessão.'))
        if self.logfile.exists():self.log.setPlainText(self.logfile.read_text(encoding='utf-8',errors='replace')[-100000:])
        if self.rempw.isChecked() and Path(self.saved_cert).is_file():
            try:self.fields['password'].setText(credentials.password())
            except Exception:self.record('Falha técnica: leitura de credenciais')
        self.fields['cert'].textEdited.connect(lambda _:self.fields['password'].clear()); self.fields['cert'].textChanged.connect(self.update_status)
        for key,delta in [('Ctrl++',1),('Ctrl+=',1),('Ctrl+-',-1)]:QShortcut(QKeySequence(key),self,activated=lambda d=delta:self.size.setCurrentIndex(max(0,min(4,self.size.currentIndex()+d))))
        QShortcut(QKeySequence('Ctrl+0'),self,activated=lambda:self.size.setCurrentText('12'))
        self.navigate(0); self.update_status(); self.apply(); self.timer=QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(100); self.record('Aplicativo 0.23 | '+platform.system()); QTimer.singleShot(4000,lambda:self.check_updates(silent=True))
    def check_updates(self, silent=False):
        if self.update_busy or self.busy:
            if not silent:QMessageBox.information(self,'Atualizações','Finalize a consulta atual antes de verificar atualizações.')
            return
        self.update_busy=True; self.update_button.setEnabled(False)
        def worker():
            try:self.q.put(('update_check',check_latest(),silent))
            except Exception as exc:self.q.put(('update_error',silent,type(exc).__name__+': '+str(exc)[:220]))
        threading.Thread(target=worker,daemon=True).start()
    def on_update_check(self,info,silent):
        self.update_busy=False; self.update_button.setEnabled(True)
        if not info:
            if not silent:QMessageBox.information(self,'Atualizações','Você já está na versão estável mais recente disponível.')
            return
        self.record('Aplicativo: atualização '+info['tag']+' disponível')
        if self.busy:
            self.statusBar().showMessage('Atualização disponível: '+info['tag']+'. Verifique após a consulta.',15000)
            return
        notes=(info.get('notes') or 'Correções e melhorias.').strip()[:700]
        reply=QMessageBox.question(self,'Atualização disponível',
            'Nova versão: '+info['tag']+'\nVersão atual: '+APP_VERSION+'\n\n'+notes+
            '\n\nDeseja baixar o instalador oficial e verificar sua integridade?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply!=QMessageBox.StandardButton.Yes:return
        self.update_busy=True; self.update_button.setEnabled(False)
        self.statusBar().showMessage('Baixando atualização oficial…')
        def worker():
            try:
                folder=self.base/'Atualizacoes'
                path=download_installer(info,folder)
                self.q.put(('update_ready',path))
            except Exception as exc:self.q.put(('update_error',False,type(exc).__name__+': '+str(exc)[:220]))
        threading.Thread(target=worker,daemon=True).start()
    def on_update_ready(self,path):
        self.update_busy=False; self.update_button.setEnabled(True)
        self.record('Aplicativo: instalador validado por SHA-256')
        if self.busy:
            QMessageBox.information(self,'Atualização','Instalador salvo em '+path+'; finalize a consulta antes de executar.')
            return
        answer=QMessageBox.question(self,'Atualização pronta',
            'Instalador baixado e verificado por SHA-256.\n\nDeseja iniciar a instalação agora? O aplicativo será encerrado.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer==QMessageBox.StandardButton.Yes:
            try:subprocess.Popen([path],cwd=str(Path(path).parent),close_fds=True)
            except OSError:
                self.record('Falha técnica: não foi possível executar o instalador')
                QMessageBox.warning(self,'Atualização','Não foi possível iniciar o instalador.')
            else:self.close()
    def navigate(self,i):
        self.stack.setCurrentIndex(i)
        for j,b in enumerate(self.nav):b.setChecked(i==j)
    def update_status(self,*_):
        self.certstatus.setText('Certificado A1: '+('selecionado' if Path(self.fields['cert'].text()).is_file() else 'não configurado')); self.envlabel.setText('Ambiente: '+self.env.currentText())
    def choose(self,k):
        p=QFileDialog.getOpenFileName(self,'Certificado','','Certificado (*.pfx *.p12)')[0] if k=='cert' else QFileDialog.getExistingDirectory(self,'Pasta de destino')
        if p:
            if k=='cert' and os.path.normcase(os.path.abspath(p))!=os.path.normcase(os.path.abspath(self.fields[k].text())):self.fields['password'].clear()
            self.fields[k].setText(p)
    def save(self):
        try:
            cert=self.fields['cert'].text(); pw=self.fields['password'].text()
            if self.rempw.isChecked() and (not self.remcert.isChecked() or not pw):raise ValueError()
            if self.remcert.isChecked() and not Path(cert).is_file():raise ValueError()
            credentials.save(self.settings,dict(cert=cert if self.remcert.isChecked() else '',cnpj=self.fields['cnpj'].text(),out=self.fields['out'].text(),env=self.env.currentText(),remember_password=self.rempw.isChecked()),pw if self.rempw.isChecked() else None); self.record('Aplicativo: configurações salvas'); return True
        except Exception: self.record('Falha técnica: armazenamento de credenciais'); QMessageBox.warning(self,'Configurações','Confira certificado, senha e credenciais do Windows.'); return False
    def remove(self):
        try:
            s=credentials.load(self.settings); s.update(cert='',remember_password=False); credentials.save(self.settings,s,None); self.fields['cert'].clear(); self.fields['password'].clear(); self.remcert.setChecked(False); self.rempw.setChecked(False); self.record('Aplicativo: credenciais removidas')
        except Exception:self.record('Falha técnica: remoção de credenciais'); QMessageBox.warning(self,'Credenciais','Não foi possível remover as credenciais.')
    def folder(self):
        try:p=Path(self.fields['out'].text()); p.mkdir(parents=True,exist_ok=True); os.startfile(str(p))
        except Exception: QMessageBox.warning(self,'Pasta','Não foi possível abrir a pasta.')
    def export(self):
        p=QFileDialog.getSaveFileName(self,'Exportar diagnóstico','CCP_Diagnostico.txt','Texto (*.txt)')[0]
        if p:
            try:Path(p).write_text(self.logfile.read_text(encoding='utf-8'),encoding='utf-8-sig')
            except OSError:QMessageBox.warning(self,'Diagnóstico','Não foi possível exportar.')
    def record(self,msg):
        msg=str(msg); allowed=('Consultando NSU ','HTTP ','Nota processada: NSU ','Consulta interrompida','Sem avanço','Fim da distribuição','Consulta incompleta','Início','Duração','Falha técnica','Aplicativo','Contagens')
        if msg.startswith(('Falha NSU','Falha de classificação')):msg=msg.split(':',1)[0]+' — detalhes omitidos'
        elif not msg.startswith(allowed):msg='Resposta da API: '+(', '.join(sorted(set(re.findall(r'\bE\d{4,6}\b',msg)))) or 'detalhes omitidos')
        line=datetime.now().isoformat(timespec='seconds')+' | '+msg; self.log.appendPlainText(line)
        try:
            with self.logfile.open('a',encoding='utf-8') as f:f.write(line+'\n')
        except OSError:pass
    def get_config(self):
        # Recover only credentials belonging to the currently selected certificate.
        if self.rempw.isChecked() and not self.fields['password'].text():
            try:
                saved=credentials.load(self.settings)
                if saved.get('remember_password') and saved.get('cert') and os.path.normcase(os.path.abspath(saved['cert']))==os.path.normcase(os.path.abspath(self.fields['cert'].text())):
                    self.fields['password'].setText(credentials.password())
            except Exception:self.record('Falha técnica: recuperação de credenciais do Windows')
        cfg={k:(w.currentText() if isinstance(w,QComboBox) else str(w.value()) if isinstance(w,QSpinBox) else w.text()) for k,w in self.fields.items()}; cfg.update(env=self.env.currentText(),format='XML' if self.operation.currentIndex()==1 else 'CONSULTA')
        return cfg
    def start(self):
        if self.busy:return
        cfg=self.get_config()
        if not valid_cnpj(re.sub(r'\D','',cfg['cnpj'])) or not Path(cfg['cert']).is_file() or not cfg['password']:
            QMessageBox.warning(self,'Consulta','Confira o CNPJ e configure o certificado e a senha.');return
        # Do not rewrite the Windows vault on every query. Explicit Save remains available.
        self.busy=True; self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.go.setEnabled(False); self.result=None; self.render(); self.summary.setText('Consultando API…'); self.breakdown.clear(); self.progress.setRange(0,0); self.record('Início da consulta')
        def worker():
            t=time.monotonic()
            try:run(cfg,self.q.put,None)
            except Exception as e:
                loc=' > '.join(f'{Path(f.filename).name}:{f.lineno}' for f in traceback.extract_tb(e.__traceback__)[-5:]); self.q.put(f'Falha técnica: {type(e).__name__} | {loc}'+(' | '+str(e) if isinstance(e,RuntimeError) and str(e).startswith(('Certificado A1:', 'Falha TLS:')) else '')); self.q.put(('done',False))
            else:self.q.put(('done',True))
            finally:cfg['password']=''; self.q.put(f'Duração: {time.monotonic()-t:.1f} s')
        threading.Thread(target=worker,daemon=True).start()
    def start_batch(self,retry):
        if self.busy:return
        cfg=self.get_config()
        try:
            companies=list(self.failed) if retry else parse_companies(self.batch_input.toPlainText())
            if not companies or not Path(cfg['cert']).is_file() or not cfg['password']:raise ValueError('Confira CNPJs e certificado.')
        except ValueError as e:QMessageBox.warning(self,'Lote',str(e));return
        if retry and self.batch_cfg:
            cfg.update(self.batch_cfg)
        else:
            cfg.update(month=self.batch_month.currentText(),year=str(self.batch_year.value()),format='XML' if self.batch_operation.currentIndex()==1 else 'CONSULTA')
            self.batch_results.clear(); self.batch_table.setRowCount(0); self.batch_cfg={k:cfg[k] for k in ('month','year','env','format','out')}
        self.batch_month.setCurrentText(cfg['month']); self.batch_year.setValue(int(cfg['year'])); self.batch_operation.setCurrentIndex(int(cfg['format']=='XML'))
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(False)
        self.batch_run_label=f"{cfg['month']}/{cfg['year']} — {self.batch_operation.currentText()}"
        cfg['nsu']='0'; self.failed=[]; self.control=Control(); self.busy=True
        self.go.setEnabled(False); self.batch_go.setEnabled(False); self.retry.setEnabled(False); self.pause.setEnabled(True); self.stop.setEnabled(True); self.pause.setText('Pausar')
        self.batch_progress.setRange(0,len(companies)); self.batch_progress.setValue(0); self.batch_status.setText('Processando… '+self.batch_run_label)
        for c in companies:self.batch_update(c,'Aguardando',None,0)
        def worker():
            try: pending=execute(cfg,companies,self.control,self.q.put,run)
            finally:cfg['password']=''
            self.q.put(('batch_done',pending))
        threading.Thread(target=worker,daemon=True).start()
    def batch_update(self,cnpj,status,result,done):
        row=next((i for i in range(self.batch_table.rowCount()) if self.batch_table.item(i,0).text()==cnpj),-1)
        if row<0:row=self.batch_table.rowCount(); self.batch_table.insertRow(row)
        if result:self.batch_results[cnpj]=result
        else:self.batch_results.pop(cnpj,None)
        vals=[cnpj,(result['company'] or 'Razão social indisponível') if result else 'Aguardando identificação',status,str(len(result['rows'])) if result else '—',str(result['imported']) if result else '—',money(result['totals']['NORMAL']) if result else '—']
        for i,val in enumerate(vals):self.batch_table.setItem(row,i,QTableWidgetItem(val))
        self.batch_progress.setValue(done)
        for i in range(6):
            item=self.batch_table.item(row,i); item.setToolTip(item.text())
    def batch_done(self,pending):
        for w in (self.batch_month,self.batch_year,self.batch_operation,self.batch_input):w.setEnabled(True)
        self.failed=pending; self.busy=False; self.control=None; self.go.setEnabled(True); self.batch_go.setEnabled(True); self.retry.setEnabled(bool(pending)); self.pause.setEnabled(False); self.stop.setEnabled(False); self.batch_status.setText(f'Lote encerrado — {self.batch_run_label} — {len(pending)} pendência(s)')
    def toggle_pause(self):
        if self.control:
            paused=self.control.toggle(); self.pause.setText('Continuar' if paused else 'Pausar'); self.batch_status.setText('Pausa solicitada' if paused else 'Processando…')
    def cancel_batch(self):
        if self.control:self.control.cancel(); self.batch_status.setText('Cancelando após a requisição atual…')
    def show_batch_result(self,row,col):
        if self.busy:return
        r=self.batch_results.get(self.batch_table.item(row,0).text())
        if r:self.operation.setCurrentIndex(int(r.get('download',False))); self.result=r; self.fields['cnpj'].setText(r['cnpj']); self.fields['month'].setCurrentText(f"{r['month']:02d}"); self.fields['year'].setValue(r['year']); self.render(); self.navigate(0)
    def poll(self):
        while not self.q.empty():
            m=self.q.get()
            if isinstance(m,tuple):
                if m[0]=='update_check':self.on_update_check(m[1],m[2])
                elif m[0]=='update_error':
                    self.update_busy=False; self.update_button.setEnabled(True); self.record('Falha técnica: atualização | '+m[2])
                    if not m[1]:QMessageBox.warning(self,'Atualizações','Não foi possível consultar ou baixar a atualização. Tente novamente.')
                elif m[0]=='update_ready':self.on_update_ready(m[1])
                elif m[0]=='batch':self.batch_update(*m[1:])
                elif m[0]=='batch_done':self.batch_done(m[1])
                elif m[0]=='report':self.result=m[1]; self.render()
                elif m[0]=='done':
                    self.busy=False; self.batch_go.setEnabled(True); self.retry.setEnabled(bool(self.failed)); self.go.setEnabled(True); self.progress.setRange(0,1); self.progress.setValue(int(bool(m[1] and self.result and self.result['complete'])))
                    if not m[1]:self.summary.setText('Falha na consulta — consulte Diagnóstico.')
            else:self.record(m)
    def render(self,*_):
        self.table.setRowCount(0); r=self.result
        if not r:
            for w in self.metrics:w.setText('—')
            return
        rows=r['rows']; dark=self.theme.currentText()=='Escuro'; idx=self.filter.currentIndex(); statuses={1:'NORMAL',2:'CANCELADA',4:'SUBSTITUIDA',5:'DEVOLUCAO',6:'ESTORNO',7:'A CONFERIR'}
        selected=[n for n in rows if idx==0 or (idx==3 and n.get('retentions')) or n['classification']==statuses.get(idx)]
        self.table.setRowCount(len(selected))
        for i,n in enumerate(selected):
            ret=n.get('retentions',[]); st=n['classification']; vals=[n['number'],n['date'],n['taker'],st,money(n['amount']),', '.join(ret) or 'Não identificadas']
            shade=('#492b35' if dark else '#fde8e8') if st=='CANCELADA' else (('#51401e' if dark else '#fff0c2') if ret else None)
            for j,val in enumerate(vals):
                item=QTableWidgetItem(str(val)); item.setToolTip(str(val));
                if shade:item.setBackground(QColor(shade))
                if j==3:item.setForeground(QColor(('#86efac' if dark else '#166534') if st=='NORMAL' else ('#fca5a5' if dark else '#991b1b')))
                if j==4:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i,j,item)
            key=str(n.get('key',''))
            button=QPushButton(); button.setIcon(self.pdf_icon(dark)); button.setIconSize(QSize(24,24)); button.setFixedSize(36,32); button.setAccessibleName('Ver PDF da nota '+str(n['number'])); button.setEnabled(bool(re.fullmatch(r'[0-9]{50}',key)))
            cell=QWidget(); cell.setStyleSheet('background:'+shade+';' if shade else 'background:transparent;'); layout=QHBoxLayout(cell); layout.setContentsMargins(0,0,0,0); layout.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(button); button.setStyleSheet('QPushButton {background:transparent;border:0;padding:0;} QPushButton:hover {background:rgba(128,128,128,40);border-radius:4px;}')
            button.setToolTip('Copia a chave e abre a consulta pública oficial' if button.isEnabled() else 'Chave de acesso indisponível')
            button.clicked.connect(lambda checked=False,k=key:self.open_pdf(k)); self.table.setCellWidget(i,6,cell)
        for w,val in zip(self.metrics,[money(r['totals']['NORMAL']),str(len(rows)),str(r['counts']['CANCELADA']),str(sum(bool(n.get('retentions')) for n in rows))]):w.setText(val)
        self.summary.setText(f"{r['company'] or r['cnpj']} • {r['month']:02d}/{r['year']} • XMLs gravados: {r['imported']} • {len(selected)}/{len(rows)} exibidas\n"+('Histórico disponível consultado; eventos podem estar ausentes.' if r['complete'] else 'ATENÇÃO: consulta incompleta — faturamento parcial.'))
        self.breakdown.setText(' | '.join(f"{k}: {r['counts'][k]} ({money(v)})" for k,v in r['totals'].items()))
    @staticmethod
    def pdf_icon(dark):
        pix=QPixmap(48,48); pix.fill(Qt.GlobalColor.transparent)
        p=QPainter(pix); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        red=QColor('#fca5a5' if dark else '#b91c1c')
        p.setPen(QPen(red,2.5)); p.setBrush(QColor('#34232a' if dark else '#ffffff'))
        p.drawPolygon(QPolygonF([QPointF(10,3),QPointF(29,3),QPointF(39,13),QPointF(39,45),QPointF(10,45)]))
        p.drawLine(29,3,29,13); p.drawLine(29,13,39,13)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(red); p.drawRoundedRect(QRectF(3,21,42,17),3,3)
        p.setPen(QColor('#35191e' if dark else '#ffffff')); f=QFont('Segoe UI'); f.setPixelSize(13); f.setBold(True); p.setFont(f); p.drawText(QRectF(3,21,42,17),Qt.AlignmentFlag.AlignCenter,'PDF'); p.end()
        return QIcon(pix)
    def open_pdf(self,key):
        if not re.fullmatch(r'[0-9]{50}',key):return
        QApplication.clipboard().setText(key)
        if QDesktopServices.openUrl(QUrl('https://www.nfse.gov.br/consultapublica')):
            self.record('Aplicativo: consulta pública aberta; chave copiada')
            self.statusBar().showMessage('Chave copiada. Cole no portal (Ctrl+V) para consultar o PDF.',15000)
        else:
            self.record('Falha técnica: abertura da consulta pública')
            QMessageBox.warning(self,'Ver PDF','Não foi possível abrir o navegador. A chave foi copiada.')
    def apply(self,*_):
        dark=self.theme.currentText()=='Escuro'; size=int(self.size.currentText()); bg,side,field,fg,border,accent,hover=('#111827','#192231','#1e293b','#e5e7eb','#334155','#60a5fa','#30445d') if dark else ('#f5f7fa','#edf1f6','#ffffff','#172536','#dbe2ea','#23588d','#dce8f8')
        QApplication.instance().setFont(QFont('Segoe UI',size)); self.setStyleSheet(f'''QWidget {{background:{bg};color:{fg};}} QFrame#sidebar,QFrame#sidebar QLabel {{background:{side};}} QLabel#heading {{font-size:{size+8}pt;font-weight:600;}} QLabel#brand {{font-size:{size+5}pt;font-weight:700;}} QFrame#metric {{background:{field};border:1px solid {border};border-radius:8px;}} QFrame#metric QLabel {{background:{field};}} QLabel#metricValue {{font-size:{size+5}pt;font-weight:600;color:{accent};}} QPushButton,QLineEdit,QComboBox,QSpinBox {{background:{field};border:1px solid {border};border-radius:5px;padding:7px;}} QPushButton:hover,QPushButton:checked {{background:{hover};}} QPushButton#primary {{background:#23588d;color:white;font-weight:600;}} QPushButton:disabled {{color:#888;}} QTableWidget,QPlainTextEdit {{background:{field};alternate-background-color:{side};border:1px solid {border};gridline-color:{border};}} QHeaderView::section {{background:{side};color:{fg};padding:8px;border:0;border-bottom:1px solid {border};}} QProgressBar {{background:{border};border:0;}} QProgressBar::chunk {{background:{accent};}} QComboBox QAbstractItemView {{background:{field};selection-background-color:{hover};}}'''); self.table.verticalHeader().setDefaultSectionSize(max(42,size*3+8)); self.render()
        try:self.appearance.write_text(json.dumps(dict(theme=self.theme.currentText(),size=size)),encoding='utf-8')
        except OSError:pass
    def closeEvent(self,e):
        if self.busy:QMessageBox.information(self,'Consulta','Aguarde o término da consulta.'); e.ignore()
        else:e.accept()
if __name__=='__main__':
    app=QApplication(sys.argv); w=Window(); w.show(); sys.exit(app.exec())
