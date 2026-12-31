"""Native messaging receiver: queues local PDF paths; never emits or transmits tax declarations."""
import json, struct, sys, os, uuid, time
from pathlib import Path
import bridge_control
import bridge_job
import bridge_monitor

CLOCK_SKEW_SECONDS = 2
REINF_CAPABILITY_TIMEOUT = 8
REINF_JOB_TIMEOUT = 150
REINF_ORPHAN_FILES = (
    'reinf-pdf-capability.json',
    'reinf-pdf-capability-result.json',
    'reinf-pdf-job.json',
    'reinf-pdf-result.json',
)


def _reinf_request_fresh(request, result, now=None):
    """Keep an in-flight Reinf request across a service-worker reload."""
    if not isinstance(request, dict) or request.get('done') or not request.get('id'):
        return False
    if _reinf_answered(request, result):
        return False
    created = request.get('created')
    if created is None:
        return False
    try:
        created = float(created)
        now = time.time() if now is None else float(now)
    except (TypeError, ValueError):
        return False
    if created - now > CLOCK_SKEW_SECONDS:
        return True
    return now <= created + REINF_JOB_TIMEOUT + CLOCK_SKEW_SECONDS


def cleanup_reinf_on_startup(folder=None, now=None):
    """Drop answered or stale Reinf files. Keep requests younger than 150 s + skew."""
    folder = bridge_control.root() if folder is None else Path(folder)
    now = time.time() if now is None else float(now)
    pairs = (
        ('reinf-pdf-capability.json', 'reinf-pdf-capability-result.json', REINF_CAPABILITY_TIMEOUT),
        ('reinf-pdf-job.json', 'reinf-pdf-result.json', REINF_JOB_TIMEOUT),
    )
    removed = 0
    for request_name, result_name, _timeout in pairs:
        request_path = folder / request_name
        result_path = folder / result_name
        request = _read_json(request_path)
        result = _read_json(result_path)
        if _reinf_request_fresh(request, result, now):
            continue
        for path in (request_path, result_path):
            try:
                if path.is_file() and not path.is_symlink():
                    path.unlink()
                    removed += 1
            except OSError:
                continue
    return removed


def _read_json(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _reinf_answered(request, result):
    return bool(request and result and request.get('id') and result.get('id') == request.get('id'))


def _reinf_expired(request, default_timeout, now=None):
    if not isinstance(request, dict):
        return True
    created = request.get('created')
    if created is None:
        return False
    try:
        created = float(created)
        timeout = float(request.get('timeout') if request.get('timeout') is not None else default_timeout)
        now = time.time() if now is None else float(now)
    except (TypeError, ValueError):
        return True
    if created - now > CLOCK_SKEW_SECONDS:
        return False
    return now > created + timeout + CLOCK_SKEW_SECONDS


def _pending_reinf(request_name, result_name, default_timeout):
    folder = bridge_control.root()
    request = _read_json(folder / request_name)
    if not request or not request.get('id') or request.get('done'):
        return None
    if _reinf_answered(request, _read_json(folder / result_name)):
        return None
    if _reinf_expired(request, default_timeout):
        return None
    return request


def _complete_reinf_request(request_name, token):
    path = bridge_control.root() / request_name
    request = _read_json(path)
    if not request or request.get('id') != token:
        return
    request = dict(request, done=True, answered=token)
    bridge_control.write(path, request)

def send(response):
    data=json.dumps(response).encode('utf-8')
    if len(data)>1000000:data=b'{"error":"response-too-large"}'
    sys.stdout.buffer.write(struct.pack('<I',len(data))+data)
    sys.stdout.buffer.flush()

def _safe_staging_pdf(raw, staging):
    text=str(raw or '')
    if not text or '..' in Path(text).parts:
        raise ValueError('Caminho de PDF inválido')
    staging_real=Path(os.path.realpath(staging))
    candidate=Path(text)
    if not candidate.is_absolute():
        candidate=staging/candidate
    current=Path(candidate.anchor) if candidate.anchor else Path('.')
    for part in candidate.parts[1:] if candidate.anchor else candidate.parts:
        current=current/part
        if current.exists() and current.is_symlink():
            raise ValueError('PDF em link não é aceito')
    resolved=Path(os.path.realpath(candidate))
    try:
        resolved.relative_to(staging_real)
    except ValueError:
        raise ValueError('PDF fora da pasta de staging')
    if resolved.suffix.lower()!='.pdf' or not resolved.is_file():
        raise ValueError('PDF inválido')
    if resolved.is_symlink():
        raise ValueError('PDF em link não é aceito')
    with resolved.open('rb') as stream:
        if stream.read(5)!=b'%PDF-':
            raise ValueError('PDF inválido')
    return resolved


def handle(msg):
    if isinstance(msg,dict) and msg.get("action")=="installed-version":
        import hashlib
        folder=Path(sys.executable).parent/"extension-update"
        version=json.loads((folder/"manifest.json").read_text(encoding="utf-8"))["version"]
        digest=hashlib.sha256()
        for name in ("manifest.json","background.js","reinf_pdf.js","check-update.js"):
            digest.update(name.encode("ascii"))
            path=folder/name
            digest.update(path.read_bytes() if path.is_file() else b"")
        return dict(version=version,folder=str(folder),active=bool(bridge_job.active()),fingerprint=digest.hexdigest())
    if isinstance(msg,dict) and msg.get('action')=='reinf-pdf-capability':
        # Protocol 12 stays. Old Desktop ignores this action.
        version='0.13.1'
        try:
            folder=Path(sys.executable).parent/"extension-update"
            version=json.loads((folder/"manifest.json").read_text(encoding="utf-8")).get("version") or version
        except (OSError,ValueError,TypeError):
            pass
        return {'ok':True,'protocol':12,'reinfPdf':True,'version':version,
                'path':'e-CAC > EFD-Reinf > Fechamento R-2099 > periodo > Totalizador > Relatorio de fechamento (PDF)'}
    if isinstance(msg,dict) and msg.get('action')=='reinf-pdf-cleanup':
        return {'ok':True,'removed':cleanup_reinf_on_startup()}
    if isinstance(msg,dict) and msg.get('action')=='reinf-pdf-capability-poll':
        return {'request':_pending_reinf('reinf-pdf-capability.json','reinf-pdf-capability-result.json', REINF_CAPABILITY_TIMEOUT)}
    if isinstance(msg,dict) and msg.get('action')=='reinf-pdf-capability-result':
        if not isinstance(msg.get('result'),dict):
            raise ValueError('Capability de PDF inválida')
        result=msg['result']
        bridge_control.write(bridge_control.root()/'reinf-pdf-capability-result.json', result)
        _complete_reinf_request('reinf-pdf-capability.json', result.get('id'))
        return {'ok':True}
    if isinstance(msg,dict) and msg.get('action')=='reinf-pdf-poll':
        return {'job':_pending_reinf('reinf-pdf-job.json','reinf-pdf-result.json', REINF_JOB_TIMEOUT)}
    if isinstance(msg,dict) and msg.get('action')=='reinf-pdf-chunk':
        import base64, re
        token=msg.get('id','')
        if not re.fullmatch(r'[a-f0-9]{32}', token):
            raise ValueError('Pacote inválido')
        folder=bridge_control.root()
        path=folder/('reinf-pdf-'+token+'.part')
        chunk=base64.b64decode(msg.get('data') or '', validate=True)
        offset=int(msg.get('offset') or 0)
        size=path.stat().st_size if path.exists() else 0
        if not chunk or len(chunk)>24576 or offset!=size or size+len(chunk)>20*1024*1024:
            raise ValueError('Bloco inválido')
        with path.open('ab') as stream:
            stream.write(chunk)
        return {'ok':True}
    if isinstance(msg,dict) and msg.get('action')=='reinf-pdf-result':
        if not isinstance(msg.get('result'),dict):
            raise ValueError('Resultado de PDF inválido')
        result=dict(msg['result'])
        token=result.get('id','')
        staging=bridge_control.root()
        part=staging/('reinf-pdf-'+str(token)+'.part')
        if result.get('ok') and part.is_file():
            raw=part.read_bytes()
            if not raw.startswith(b'%PDF-'):
                raise ValueError('PDF inválido')
            final=staging/('reinf-pdf-'+str(token)+'.pdf')
            part.replace(final)
            result['pdf_path']=str(final)
        if result.get('pdf_path'):
            result['pdf_path']=str(_safe_staging_pdf(result['pdf_path'], staging))
        bridge_control.write(staging/'reinf-pdf-result.json', result)
        _complete_reinf_request('reinf-pdf-job.json', token)
        return {'ok':True}
    if isinstance(msg,dict) and msg.get('action') in ('pdf-chunk','pdf-finish','pdf-abort'):
        import base64, re
        job=bridge_job.active()
        kind=msg.get('kind')
        if msg['action']=='pdf-abort' and re.fullmatch('[a-f0-9]{32}',msg.get('id','')) and kind in ('receipt','guide'):
            (bridge_control.root().parent/'bridge-staging'/(msg['id']+'-'+kind+'.pdf')).unlink(missing_ok=True)
            return {'ok':True}
        if job and (not bridge_job.desktop_ready(job) or (bridge_job.status(job['id']) or {}).get('stage') in bridge_job.TERMINAL|{'paused'}):
            raise ValueError('Captura suspensa')
        if not job or msg.get('id')!=job['id'] or not re.fullmatch(r'[a-f0-9]{32}',job['id']) or kind not in ('receipt','guide') or not bridge_job.lock_path(job).exists():
            raise ValueError('Pacote inválido')
        folder=bridge_control.root().parent/'bridge-staging'
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/(job['id']+'-'+kind+'.pdf')
        if msg['action']=='pdf-chunk':
            chunk=base64.b64decode(msg['data'],validate=True)
            offset=msg['offset']
            size=path.stat().st_size if path.exists() else 0
            if not chunk or len(chunk)>24576 or offset!=size or size+len(chunk)>30*1024*1024:raise ValueError('Bloco inválido')
            with path.open('ab') as f:f.write(chunk)
            return {'ok':True}
        with path.open('rb') as stream:
            if stream.read(5)!=b'%PDF-':raise ValueError('PDF inválido')
        inbox=bridge_control.root().parent/'bridge-inbox'
        inbox.mkdir(parents=True,exist_ok=True)
        target=inbox/(uuid.uuid4().hex+'.json')
        # An abort/retry must never modify a file already queued.
        frozen=path.with_name(path.stem+'-'+target.stem+'.pdf')
        path.rename(frozen)
        try:
            bridge_control.write(target,{'path':str(frozen),'job':job['id']})
        except Exception:
            frozen.unlink(missing_ok=True)
            raise
        return {'ok':True}
    if isinstance(msg,dict) and msg.get('action')=='annotate':
        bridge_monitor.annotate(msg.get('id'),msg.get('label',''),msg.get('state'))
        return {'ok':True}
    if isinstance(msg,dict) and msg.get('action')=='verify-copy':
        import hashlib
        p=Path(msg.get('path',''))
        import re
        if not p.is_absolute() or not re.fullmatch(r'(?:PGDASD-(?:DAS|RECIBO)-[0-9]+(?: \(\d+\))?|CCP_PGDAS_[a-f0-9]+_(?:DAS|RECIBO)(?: \(\d+\))?)\.pdf',p.name,re.I) or not p.is_file() or p.stat().st_size>30*1024*1024:return {'ok':False}
        kind='receipt' if 'RECIBO' in p.name.upper() else 'guide'
        if p.is_symlink() or msg.get('kind')!=kind:return {'ok':False}
        archived=bridge_monitor.document_path(msg.get('id'),kind)
        if not archived or archived.samefile(p) or archived.stat().st_size!=p.stat().st_size:
            return {'ok':False}
        with p.open('rb') as a,archived.open('rb') as b:
            return {'ok':hashlib.file_digest(a,'sha256').digest()==hashlib.file_digest(b,'sha256').digest()}
    if isinstance(msg,dict) and msg.get('action')=='open-document':
        if msg.get('kind') not in ('receipt','guide'):raise ValueError('Tipo inválido')
        path=bridge_monitor.document_path(msg.get('id'),msg['kind'])
        if not path:return {'ok':False}
        os.startfile(str(path))
        return {'ok':True}
    if isinstance(msg,dict) and msg.get('action')=='reserve':
        if msg.get('protocol')!=12:return {'ok':False}
        return {'ok':bridge_job.reserve(msg.get('id'),msg.get('total'))}
    if isinstance(msg,dict) and msg.get('action')=='monitor':
        j=bridge_job.active()
        docs=bridge_monitor.documents(header=True)
        audits=bridge_monitor.audits()
        keys={k for d in docs+audits+([j] if j else []) for k in (d['id'],d['cnpj']+'|'+d['period'])}
        notes=bridge_monitor.annotations(keys)
        return {'job':j,'status':bridge_job.status(j['id']) if j else None,'events':bridge_monitor.events()[:200],'pending':bridge_monitor.pending()[:200],'documents':docs,'annotations':notes,'audits':audits}
    if isinstance(msg,dict) and msg.get('action')=='job-poll':
        j=bridge_job.active()
        if j and j.get('desktopRequired') and (msg.get('protocol')!=12 or not bridge_job.desktop_ready(j)):
            return {'error':'Abra o Desktop e atualize o Bridge para 0.13.0.'}
        docs=sorted(bridge_monitor.archived_kinds(j)) if j else []
        return {'job':j,'docs':docs,'status':bridge_job.status(j['id']) if j else None}
    if isinstance(msg,dict) and msg.get('action')=='job-progress':return {'ok':bridge_job.progress(msg.get('id'),msg.get('stage'),msg.get('total'))}
    if isinstance(msg,dict) and msg.get("action")=="poll":return bridge_control.poll()
    if isinstance(msg,dict) and msg.get("action")=="ack":return {"ok":bridge_control.acknowledge(msg.get("id"),msg.get("screen"),msg.get("values"))}
    if not isinstance(msg,dict) or msg.get("action")!="download":
        raise ValueError("Ação não suportada")
    p=Path(msg["path"])
    if not p.is_absolute() or p.suffix.lower()!=".pdf" or not p.is_file():
        raise ValueError("PDF local indisponível")
    root=Path(os.environ["LOCALAPPDATA"])/"CCP-NFSe"/"bridge-inbox"
    root.mkdir(parents=True,exist_ok=True)
    target=root/(uuid.uuid4().hex+".json")
    job=bridge_job.active()
    record={"path":str(p)}
    if msg.get('id') is not None:
        if (not job or job['id']!=msg['id'] or not bridge_job.lock_path(job).exists()
                or not bridge_job.desktop_ready(job) or (bridge_job.status(job['id']) or {}).get('stage') not in ('confirmed','documents')):
            return {'ok':False,'message':'Captura interrompida ou pacote inativo'}
        record['job']=job['id']
    elif job or not msg.get('manual'):
        return {'ok':False,'message':'Captura manual não autorizada'}
    bridge_control.write(target,record)
    return {"message":"PDF recebido na fila local — validação fiscal pendente"}

def watch():
    import time
    last=None
    heartbeat=0
    while True:
        job=bridge_job.active()
        token=job and job['id']
        if token!=last or time.monotonic()>=heartbeat:
            out=json.dumps({'ready':bool(token)}).encode()
            sys.stdout.buffer.write(struct.pack('<I',len(out))+out)
            sys.stdout.buffer.flush()
            heartbeat=time.monotonic()+10
            last=token
        time.sleep(0.75)

def main():
    while True:
        header=sys.stdin.buffer.read(4)
        if len(header)!=4:return
        n=struct.unpack("<I",header)[0]
        if not 0<n<=65536:return
        data=sys.stdin.buffer.read(n)
        if len(data)!=n:return
        msg=None
        try:
            msg=json.loads(data)
            if isinstance(msg,dict) and msg.get('action')=='watch':return watch()
            response=handle(msg)
        except Exception:response={"message":"Documento não recebido: entrada inválida ou falha local"}
        if isinstance(msg,dict) and msg.get('action')=='monitor' and msg.get('stream'):
            # ASCII JSON allows safe chunk boundaries even for surrogate pairs.
            payload=json.dumps(response,ensure_ascii=True,separators=(',',':'))
            for index in range(0,len(payload),400000):
                send(dict(part=payload[index:index+400000],done=index+400000>=len(payload)))
        else:send(response)

if __name__=="__main__":main()

