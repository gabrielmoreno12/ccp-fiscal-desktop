"""Statistics page for Slate. Read-only presentation, no portal or dispatch calls."""
from datetime import datetime
from decimal import Decimal
from math import ceil, floor, log10
from queue import Empty, SimpleQueue
from threading import Thread

from PySide6.QtCore import Qt, Signal, QPointF, QRectF, QTimer, QSignalBlocker
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QLinearGradient
from PySide6.QtWidgets import (QWidget, QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QComboBox, QLineEdit, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QSizePolicy, QToolTip)

import fiscal_stats as stats

A = Qt.AlignmentFlag
LEFT = A.AlignLeft | A.AlignVCenter
RIGHT = A.AlignRight | A.AlignVCenter
CENTER = A.AlignCenter
MONTHS = 'Jan Fev Mar Abr Mai Jun Jul Ago Set Out Nov Dez'.split()
DASH = '—'


def fmt(n, decimals=2):
    if n is None:
        return DASH
    return format(n, f',.{decimals}f').translate(str.maketrans(',.','.,'))


def unit(n, key):
    return fmt(n,0 if key=='issued' else 2)


def axis(n):
    for size,suffix in ((1e9,' bi'),(1e6,' mi'),(1e3,' mil')):
        if n>=size:
            return fmt(n/size,1).removesuffix(',0')+suffix
    return fmt(n,2).rstrip('0').rstrip(',')


def label(text, style=''):
    w=QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if style:
        w.setObjectName(style)
    return w


class Plot(QWidget):
    """Each plot also has a textual equivalent for assistive technology."""
    picked=Signal(str)

    def __init__(self,kind):
        super().__init__()
        self.kind=kind
        self.values=[]
        self.targets=[]
        self.key='sn'
        self.hover=-1
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)

    def bind(self,values,key='sn'):
        self.key=key
        self.values=values
        self.targets=[]
        self.hover=-1
        self.setAccessibleDescription(' · '.join(x[2] for x in values))
        self.update()

    def mouseMoveEvent(self,e):
        hit=next((i for rect,i in self.targets if rect.contains(e.position())), -1)
        if hit!=self.hover:
            self.hover=hit
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit>=0 else Qt.CursorShape.ArrowCursor)
            self.update()
        if hit>=0:
            QToolTip.showText(e.globalPosition().toPoint(),self.values[hit][2],self)
        else:
            QToolTip.hideText()

    def leaveEvent(self,e):
        self.hover=-1
        self.update()
        QToolTip.hideText()

    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton:
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseReleaseEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton:
            for rect,i in self.targets:
                if rect.contains(e.position()):
                    self.picked.emit(self.values[i][3])
                    return

    def paintEvent(self,e):
        self.targets=[]
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            dark=self.palette().window().color().lightness()<128
            self.ink=self.palette().windowText().color()
            self.muted=QColor('#a5b1bf' if dark else '#59636e')
            self.line=QColor('#283442' if dark else '#e8edf3')
            self.colors=[QColor(c) for c in (['#79b8ff','#8497ae','#ff9996','#c2ccd9','#505f73'] if dark
                          else ['#1768b6','#839bb5','#a10e08','#354963','#cbd5e1'])]
            if not self.values or all(v[1] is None for v in self.values):
                p.setPen(self.muted)
                p.drawText(self.rect(),CENTER,getattr(self,'empty_text','Sem dados para este filtro'))
                return
            getattr(self,'draw_'+self.kind)(p,self.width(),self.height())
        finally:
            p.end()

    def draw_trend(self,p,w,h):
        maximum=float(max(v[1] or 0 for v in self.values))
        step=10**floor(log10(maximum/4)) if maximum else 1
        step=next((n*step for n in (1,1.5,2,2.5,3,4,5,6,8,10) if n*step>=maximum/4),step*10)
        step=max(step,1 if self.key=='issued' else .01)
        if self.key=='issued':
            step=ceil(step)
        fm=p.fontMetrics()
        start=max(fm.horizontalAdvance(axis(i*step)) for i in range(5))+18
        top=fm.height()*.65
        bottom=h-fm.height()*1.6
        dx=(w-start-fm.horizontalAdvance('Dez/26')*.6)/5
        p.setPen(self.muted)
        for i in range(5):
            y=bottom-(bottom-top)*i/4
            p.setPen(self.line)
            p.drawLine(QPointF(start,y),QPointF(w,y))
            p.setPen(self.muted)
            p.drawText(QRectF(0,y-top,start-11,2*top),RIGHT,axis(i*step))
        color=self.colors[0]
        gradient=QLinearGradient(0,top,0,bottom)
        shade=QColor(color)
        shade.setAlpha(51)
        gradient.setColorAt(0,shade)
        shade.setAlpha(4)
        gradient.setColorAt(1,shade)
        points=[]
        prev=None
        for i,(name,value,_,_) in enumerate(self.values):
            x=start+i*dx
            p.setPen(self.ink if self.hover==i else self.muted)
            p.drawText(QRectF(x-dx/2,bottom,dx,h-bottom),CENTER,name)
            if value is None:
                prev=None
                p.drawText(QRectF(x-10,bottom-fm.height()-1,20,fm.height()),CENTER,DASH)
                continue
            point=QPointF(x,bottom-(bottom-top)*float(value)/(4*step))
            self.targets.append((QRectF(x-dx/2,0,dx,h),i))
            if prev is not None:
                area=QPainterPath(prev)
                area.lineTo(point)
                area.lineTo(x,bottom)
                area.lineTo(prev.x(),bottom)
                p.fillPath(area,gradient)
                p.setPen(QPen(color,2.5))
                p.drawLine(prev,point)
            points.append((i,point))
            prev=point
        for i,point in points:
            radius=5 if i==self.hover or i==5 else 3.5
            p.setBrush(color if i==5 else self.palette().window())
            p.setPen(QPen(color,2))
            p.drawEllipse(point,radius,radius)
            if len(points)==1:
                text=unit(self.values[i][1],self.key)
                tw=fm.horizontalAdvance(text)+4
                x=max(start,min(point.x()-tw/2,w-tw))
                y=point.y()+(10 if point.y()<h/2 else -10-fm.height())
                p.drawText(QRectF(x,y,tw,fm.height()),CENTER,text)

    def draw_donut(self,p,w,h):
        count=sum(v[1] for v in self.values)
        d=min(h*.84,w*.39)
        box=QRectF((w*.42-d)/2,(h-d)/2,d,d)
        offset=0
        for i,(name,n,_,_) in enumerate(self.values):
            if n:
                p.setPen(QPen(self.colors[i],d*(.143 if self.hover==i else .117),Qt.PenStyle.SolidLine,Qt.PenCapStyle.FlatCap))
                end=round((offset+n)*5760/count)
                start=round(offset*5760/count)
                gap=min(28,(end-start)//5) if n<count else 0
                p.drawArc(box,1440-start,-(end-start-gap))
                offset+=n
            rect=QRectF(w*.46,i*h/5,w*.54,h/5)
            if n:
                self.targets.append((rect,i))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.colors[i])
            p.drawRoundedRect(QRectF(rect.left(),rect.center().y()-4.5,9,9),2,2)
            p.setPen(self.ink if i==self.hover else self.muted)
            avail=rect.width()-22-p.fontMetrics().horizontalAdvance(str(n))
            p.drawText(rect.adjusted(17,0,0,0),LEFT,p.fontMetrics().elidedText(name,Qt.TextElideMode.ElideRight,int(avail)))
            p.setPen(self.ink)
            p.drawText(rect,RIGHT,str(n))
        p.setPen(self.ink)
        p.save()
        font=p.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF()*1.65)
        p.setFont(font)
        p.drawText(box.translated(0,-p.fontMetrics().height()*.23),CENTER,fmt(count,0))
        p.restore()
        p.setPen(self.muted)
        p.drawText(box.translated(0,p.fontMetrics().height()*.87),CENTER,'empresas' if count!=1 else 'empresa')

    def draw_rank(self,p,w,h):
        fm=p.fontMetrics()
        maxval=max(v[1] for v in self.values) or 1
        end=max(fm.horizontalAdvance(unit(v[1],self.key)) for v in self.values)+15
        start=min(w*.41,(w-end)*.52)
        for i,(name,n,_,_) in enumerate(self.values):
            rect=QRectF(0,i*h/5,w,h/5)
            self.targets.append((rect,i))
            p.setPen(self.colors[0] if self.hover==i else self.ink)
            p.drawText(rect,LEFT,fm.elidedText(name,Qt.TextElideMode.ElideRight,int(start-10)))
            p.drawText(rect,RIGHT,unit(n,self.key))
            track=QRectF(start,rect.center().y()-5,w-start-end,10)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.line)
            p.drawRoundedRect(track,4,4)
            if n:
                track.setWidth(max(2,track.width()*float(n/maxval)))
                p.setBrush(self.colors[2] if self.key=='gap' else self.colors[0])
                p.drawRoundedRect(track,4,4)

    def draw_notes(self,p,w,h):
        n=sum(v[1] for v in self.values[:3])
        x=0
        p.fillRect(QRectF(0,5,w,12),self.line)
        colors=[self.colors[0],self.colors[2],self.colors[1]]
        for i,(name,value,_,_) in enumerate(self.values):
            if n and i<3:
                width=w*value/n
                p.fillRect(QRectF(x,5,width,12),colors[i])
                x+=width
            rect=QRectF(0,26+i*(h-26)/4,w,(h-26)/4)
            if i<3:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(colors[i])
                p.drawRoundedRect(QRectF(0,rect.center().y()-4.5,9,9),2,2)
            else:
                p.setPen(self.line)
                p.drawLine(rect.topLeft(),rect.topRight())
            p.setPen(self.muted)
            p.drawText(rect.adjusted(17 if i<3 else 0,0,0,0),LEFT,name)
            p.setPen(self.ink)
            p.drawText(rect,RIGHT,fmt(value,0))


class Number(QTableWidgetItem):
    def __lt__(self,other):
        return self.data(Qt.ItemDataRole.UserRole)<other.data(Qt.ItemDataRole.UserRole)


def options(items):
    combo=QComboBox()
    for key,name in items:
        combo.addItem(name,key)
    return combo


def panel():
    frame=QFrame()
    frame.setObjectName('metric')
    layout=QVBoxLayout(frame)
    layout.setContentsMargins(15,11,15,11)
    layout.setSpacing(5)
    return frame,layout


class Dashboard(QScrollArea):
    def __init__(self,window):
        super().__init__()
        self.host=window
        self.data={}
        self.pending=SimpleQueue()
        self.poll=QTimer(self)
        self.poll.timeout.connect(self.receive)
        self.search_delay=QTimer(self)
        self.search_delay.setSingleShot(True)
        self.search_delay.timeout.connect(self.redraw)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body=QWidget()
        self.setWidget(body)
        layout=QVBoxLayout(body)
        layout.setContentsMargins(16,12,16,12)
        layout.setSpacing(12)
        head=QHBoxLayout()
        head.addWidget(label('Estatísticas fiscais','heading'))
        head.addStretch()
        head.addWidget(label('Competência','statsMuted'))
        self.month=options([])
        self.month.setMinimumWidth(112)
        self.month.setAccessibleName('Competência')
        head.addWidget(self.month)
        self.reload=QPushButton('Atualizar')
        self.reload.clicked.connect(self.refresh)
        head.addWidget(self.reload)
        layout.addLayout(head)
        self.hint=label('','statsMuted')
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        filters=QHBoxLayout()
        self.search=QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('Buscar empresa ou CNPJ')
        self.status=options([('','Todas as situações'),*stats.STATES.items()])
        self.status.setAccessibleName('Situação da conferência')
        self.indicator=options(stats.METRICS.items())
        self.indicator.setAccessibleName('Indicador da evolução e do ranking')
        reset=QPushButton('Limpar filtros')
        reset.clicked.connect(self.reset)
        for widget in (self.search,self.status,self.indicator,reset):
            filters.addWidget(widget)
        layout.addLayout(filters)
        self.kpis=[]
        self.cards=QGridLayout()
        self.cards.setSpacing(11)
        for title in ('Empresas','Receita SN','DAS proposto','NFS-e emitidas'):
            frame,box=panel()
            value=label(DASH,'stat')
            note=label('','statsMuted')
            box.addWidget(label(title,'statsMuted'))
            box.addWidget(value)
            box.addWidget(note)
            self.kpis.append((frame,value,note))
        layout.addLayout(self.cards)
        self.grid=QGridLayout()
        self.grid.setSpacing(12)
        self.panels=[]
        self.plots={}
        for kind,title in [('trend','Evolução mensal'),('donut','Situação das empresas'),
                           ('rank','5 maiores'),('notes','Notas fiscais de serviço')]:
            frame,box=panel()
            caption=label(title,'statsTitle')
            header=QHBoxLayout()
            header.addWidget(caption)
            if kind=='trend':
                self.change=label('','statsMuted')
                header.addStretch()
                header.addWidget(self.change)
            box.addLayout(header)
            plot=Plot(kind)
            plot.setAccessibleName(title)
            plot.setMinimumHeight(170)
            box.addWidget(plot,1)
            self.panels.append((frame,caption))
            self.plots[kind]=plot
        layout.addLayout(self.grid)
        self.narrow=None
        self.reflow()
        self.plots['trend'].picked.connect(self.select_month)
        self.plots['rank'].picked.connect(self.search.setText)
        self.plots['donut'].picked.connect(self.select_status)
        self.caption=label('Detalhamento por empresa','statsTitle')
        layout.addWidget(self.caption)
        self.table=QTableWidget()
        self.table.setColumnCount(9)
        self.table.setHorizontalHeaderLabels(['Empresa','Situação','Receita SN','DAS SN',
            'DAS proposto','Dif. DAS','Fat. NFS-e','Notas','PDFs'])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        from xp_ui import company_rows
        company_rows(self.table)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        header=self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(78)
        header.setSortIndicator(0,Qt.SortOrder.AscendingOrder)
        self.table.setMinimumHeight(235)
        self.table.horizontalHeaderItem(8).setToolTip('PDFs registrados no último pacote da competência. Não confere os arquivos em disco.')
        self.table.horizontalHeaderItem(5).setToolTip('DAS proposto menos DAS SN')
        self.table.cellDoubleClicked.connect(self.select_company)
        layout.addWidget(self.table)
        from xp_ui import selection_bar
        selection_bar(self.table,layout)
        helptext=label('A receita SN vem do relatório importado. O faturamento NFS-e inclui apenas notas normais da última consulta completa em produção, por mês de emissão. Os PDFs são os registros do último pacote no histórico. Um traço indica dado indisponível.','statsMuted')
        helptext.setWordWrap(True)
        layout.addWidget(helptext)
        layout.addStretch()
        self.month.currentIndexChanged.connect(self.redraw)
        self.search.textChanged.connect(lambda:self.search_delay.start(160))
        self.status.currentIndexChanged.connect(self.redraw)
        self.indicator.currentIndexChanged.connect(self.redraw)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'narrow'):
            self.reflow()

    def reflow(self):
        narrow=self.viewport().width()<max(880,self.fontMetrics().horizontalAdvance('0')*94)
        if narrow==self.narrow:
            return
        self.narrow=narrow
        for grid,items,cols in [(self.grid,self.panels,1 if narrow else 2),
                                (self.cards,self.kpis,2 if narrow else 4)]:
            for i,item in enumerate(items):
                grid.removeWidget(item[0])
                grid.addWidget(item[0],i//cols,i%cols)
            for j in range(grid.columnCount()):
                grid.setColumnStretch(j,(6 if j==0 and grid is self.grid else 5) if j<cols else 0)

    def refresh(self):
        if self.poll.isActive():
            return
        path=self.host.registry_path
        queue=self.pending
        self.reload.setEnabled(False)
        self.hint.setText('Lendo histórico local…')
        def read():
            try:
                queue.put(stats.read_data(path))
            except Exception as exc:
                queue.put(type(exc).__name__)
        self.poll.start(50)
        Thread(target=read,daemon=True).start()

    def receive(self):
        try:
            data=self.pending.get_nowait()
        except Empty:
            return
        self.poll.stop()
        self.reload.setEnabled(True)
        if isinstance(data,dict):
            self.set_data(data)
        else:
            self.hint.setText('Histórico indisponível. Tente atualizar novamente. ('+data+')')

    def set_data(self,data):
        self.data=data
        preferred=self.month.currentData() or self.host.das_month.currentText()+'/'+str(self.host.das_year.value())
        with QSignalBlocker(self.month):
            self.month.clear()
            for period in sorted(data,key=stats.period_index,reverse=True):
                self.month.addItem(period,period)
            if preferred in data:
                self.month.setCurrentText(preferred)
        self.hint.setText('Valores em reais   ·   Clique no mês, na legenda de situação ou na barra de uma empresa para filtrar.'
                          if data else 'Importe um relatório na Conferência de DAS ou conclua uma consulta de NFS-e para iniciar seu histórico.')
        self.redraw()

    def select_month(self,period):
        self.month.setCurrentText(period)

    def select_status(self,status):
        self.status.setCurrentIndex(0 if self.status.currentData()==status else self.status.findData(status))

    def select_company(self,row,col):
        self.search.setText(self.table.item(row,0).data(Qt.ItemDataRole.UserRole))

    def reset(self):
        self.search.clear()
        self.status.setCurrentIndex(0)
        self.redraw()

    def redraw(self):
        self.search_delay.stop()
        period=self.month.currentData()
        query=self.search.text()
        status=self.status.currentData()
        key=self.indicator.currentData()
        rows=stats.filtered(self.data.get(period,[]),query,status)
        counts={s:sum(r['status']==s for r in rows) for s in stats.STATES}
        n=len(rows)
        def coverage(k):
            return f"{sum(r.get(k) is not None for r in rows)} de {n} com dados"
        values=[(fmt(n,0),str(n-counts['Sem conferência'])+' com conferência'),
                (fmt(stats.total(rows,'sn')),coverage('sn')),
                (fmt(stats.total(rows,'das')),coverage('das')),
                (fmt(stats.total(rows,'issued'),0),coverage('issued'))]
        for (_,value,note),(text,detail) in zip(self.kpis,values):
            value.setText(text)
            note.setText(detail)
        trend=[]
        groups=[]
        for m in stats.previous_six(period) if period else []:
            group=stats.filtered(self.data.get(m,[]),query,status)
            groups.append({r['cnpj'] for r in group if r.get(key) is not None})
            value=stats.total(group,key)
            name=MONTHS[int(m[:2])-1]+'/'+m[-2:]
            count=sum(r.get(key) is not None for r in group)
            trend.append((name,value,f'{m} · {unit(value,key)} · {count} com dados',m))
        self.change.clear()
        self.change.setToolTip('')
        if trend and groups[-1] and groups[-1]==groups[-2] and trend[-2][1]:
            delta=Decimal(trend[-1][1]-trend[-2][1])*100/Decimal(trend[-2][1])
            text=('+' if delta>0 else '')+fmt(delta,1)+'% vs. '+trend[-2][0]
            self.change.setText(text)
            self.change.setToolTip('Variação sobre o mês anterior para o mesmo conjunto de empresas.')
        self.panels[0][1].setText('Evolução mensal  ·  '+stats.METRICS[key])
        self.panels[2][1].setText('5 maiores  ·  '+stats.METRICS[key])
        self.plots['trend'].bind(trend,key)
        self.plots['donut'].bind([(title,counts[s],f'{title} · {counts[s]} de {n}',s)
                                  for s,title in stats.STATES.items()] if n else [])
        ranked=stats.top(rows,key)
        if key=='gap':
            ranked=[r for r in ranked if r[key]>0]
        self.plots['rank'].empty_text=('Nenhuma diferença nos valores comparáveis' if key=='gap'
            and stats.total(rows,key)==0 else 'Sem dados para este filtro')
        self.plots['rank'].bind([(r['name'],r[key],r['name']+' · '+unit(r[key],key),r['cnpj'])
                                for r in ranked],key)
        notes=[]
        issued=stats.total(rows,'issued')
        if issued is not None:
            valid=stats.total(rows,'valid')
            cancelled=stats.total(rows,'cancelled')
            other=issued-valid-cancelled
            notes=[(name,count,name+' · '+fmt(count,0),'') for name,count in [
                ('Normais',valid),('Canceladas',cancelled),('Outras situações',other),
                ('Normais com ISS retido',stats.total(rows,'retained'))]]
        self.plots['notes'].bind(notes)
        self.caption.setText(f'Detalhamento por empresa  ·  {n}')
        self.fill(rows)

    def fill(self,rows):
        table=self.table
        # Do not measure all rows again for each cell replacement on a filter change.
        table.setSortingEnabled(False)
        table.setUpdatesEnabled(False)
        header=table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        try:
            self.populate(rows)
        finally:
            table.setSortingEnabled(True)
            header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
            table.setUpdatesEnabled(True)

    def populate(self,rows):
        table=self.table
        table.setRowCount(0)
        table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            company=QTableWidgetItem(r['name'])
            company.setData(Qt.ItemDataRole.UserRole,r['cnpj'])
            tip=r['name']+' · '+r['cnpj']
            if 'stamp' in r:
                tip+='\nConsulta NFS-e em '+datetime.fromtimestamp(r['stamp']).strftime('%d/%m/%Y %H:%M')
            company.setToolTip(tip)
            table.setItem(i,0,company)
            table.setItem(i,1,QTableWidgetItem(stats.STATES.get(r['status'],r['status'])))
            for j,k in enumerate(('sn','declared','das','diff','normal','issued','pdf'),2):
                value=len(r['paths']) if k=='pdf' and 'paths' in r else r.get(k)
                item=Number((str(value)+'/2' if k=='pdf' and value is not None else unit(value,k)))
                item.setData(Qt.ItemDataRole.UserRole,Decimal(value) if value is not None else Decimal('-1e30'))
                item.setTextAlignment(RIGHT)
                table.setItem(i,j,item)
