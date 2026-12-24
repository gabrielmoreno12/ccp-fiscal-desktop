import re, threading, time
from core import valid_cnpj
class Cancelled(Exception):pass
class Control:
    def __init__(self):self.stop=threading.Event(); self.ready=threading.Event(); self.ready.set()
    def checkpoint(self):
        while not self.ready.wait(.2):
            if self.stop.is_set():raise Cancelled()
        if self.stop.is_set():raise Cancelled()
    def wait(self,seconds):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            self.checkpoint(); self.stop.wait(min(.2,max(0,end-time.monotonic())))
    def toggle(self):
        if self.ready.is_set():self.ready.clear(); return True
        self.ready.set(); return False
    def cancel(self):self.stop.set(); self.ready.set()
def parse_companies(text):
    out=[]
    for line in text.splitlines():
        if not line.strip():continue
        c=re.sub(r'\D','',line)
        if not valid_cnpj(c):raise ValueError('CNPJ inválido na lista. Use um CNPJ por linha.')
        if c not in out:out.append(c)
    return out

def execute(cfg,companies,control,emit,run):
    pending=[]
    for i,c in enumerate(companies):
        result=None
        try:
            control.checkpoint(); emit(('batch',c,'Consultando',None,i)); emit(f'Aplicativo: lote empresa {i+1}/{len(companies)}')
            result=run(dict(cfg,cnpj=c),lambda m:emit(m) if not isinstance(m,tuple) else None,None,control)
            closed=bool(result['complete'] and not result.get('failures'))
            status=('Concluída' if result['rows'] else 'Sem notas localizadas') if closed else 'Parcial — conferir'
            if not closed:pending.append(c)
        except Cancelled:status='Cancelada / pendente'; pending.append(c)
        except Exception as e:
            status='Falha — diagnóstico'; pending.append(c); emit('Falha técnica: lote '+type(e).__name__+(' | '+str(e) if isinstance(e,RuntimeError) and str(e).startswith(('Certificado A1:', 'Falha TLS:')) else ''))
        emit(('batch',c,status,result,i+1))
    return pending
