"""Native messaging receiver: queues local PDF paths; never emits or transmits tax declarations."""
import json, struct, sys, os, uuid
from pathlib import Path
import bridge_control
import bridge_job
import bridge_monitor

def handle(msg):
    if isinstance(msg,dict) and msg.get("action")=="installed-version":
        folder=Path(sys.executable).parent/"extension-update"
        version=json.loads((folder/"manifest.json").read_text(encoding="utf-8"))["version"]
        return dict(version=version,folder=str(folder),active=bool(bridge_job.active()))
    if isinstance(msg,dict) and msg.get('action') in ('pdf-chunk','pdf-finish','pdf-abort'):
        import base64, re
        job=bridge_job.active()
        kind=msg.get('kind')
        if not job or msg.get('id')!=job['id'] or not re.fullmatch(r'[a-f0-9]{32}',job['id']) or kind not in ('receipt','guide') or not bridge_job.lock_path(job).exists():
            raise ValueError('Pacote inválido')
        folder=bridge_control.root().parent/'bridge-staging'
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/(job['id']+'-'+kind+'.pdf')
        if msg['action']=='pdf-abort':
            path.unlink(missing_ok=True);return {'ok':True}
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
        if not p.is_absolute() or not re.fullmatch(r'(?:PGDASD-(?:DAS|RECIBO)-[0-9]+(?: \(\d+\))?|CCP_PGDAS_[a-f0-9]+_(?:DAS|RECIBO))\.pdf',p.name,re.I) or not p.is_file() or p.stat().st_size>30*1024*1024:return {'ok':False}
        kind='receipt' if 'RECIBO' in p.name.upper() else 'guide'
        if p.is_symlink() or msg.get('kind')!=kind:return {'ok':False}
        for d in bridge_monitor.documents():
            if d['id']!=msg.get('id'):continue
            f=d['files'].get(kind)
            if not f or not f['available']:break
            archived=Path(f['path'])
            if archived.is_symlink() or archived.samefile(p) or archived.stat().st_size!=p.stat().st_size:break
            with p.open('rb') as a,archived.open('rb') as b:
                return {'ok':hashlib.file_digest(a,'sha256').digest()==hashlib.file_digest(b,'sha256').digest()}
        return {'ok':False}
    if isinstance(msg,dict) and msg.get('action')=='open-document':
        if msg.get('kind') not in ('receipt','guide'):raise ValueError('Tipo inválido')
        entry=next((d for d in bridge_monitor.documents() if d['id']==msg.get('id')),None)
        file=entry and entry['files'].get(msg['kind'])
        if not file or not file['available']:return {'ok':False}
        os.startfile(file['path'])
        return {'ok':True}
    if isinstance(msg,dict) and msg.get('action')=='reserve':
        return {'ok':bridge_job.reserve(msg.get('id'),msg.get('total'))}
    if isinstance(msg,dict) and msg.get('action')=='monitor':
        j=bridge_job.active()
        return {'job':j,'status':bridge_job.status(j['id']) if j else None,'events':bridge_monitor.events()[:200],'pending':bridge_monitor.pending()[:200],'documents':bridge_monitor.documents(),'annotations':bridge_monitor.annotations(),'audits':bridge_monitor.audits()}
    if isinstance(msg,dict) and msg.get('action')=='job-poll':
        j=bridge_job.active()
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
    if job and msg.get('id')==job['id'] and bridge_job.lock_path(job).exists():
        record['job']=job['id']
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
        try:
            msg=json.loads(data)
            if isinstance(msg,dict) and msg.get('action')=='watch':return watch()
            response=handle(msg)
        except Exception:response={"message":"Documento não recebido: entrada inválida ou falha local"}
        out=json.dumps(response).encode("utf-8")
        sys.stdout.buffer.write(struct.pack("<I",len(out))+out)
        sys.stdout.buffer.flush()

if __name__=="__main__":main()

