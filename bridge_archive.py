"""Archive validated PGDAS documents without overwriting originals."""
import json, hashlib, os, re, tempfile
from pathlib import Path
from pgdas_documents import read_text, guide, receipt

from das_scan import company_code

def archive(source,c,root,folders):
    if c['annex']!='III' or c['retained']!=0:
        raise ValueError('Fora do escopo')
    source=Path(source)
    if not source.is_file() or source.stat().st_size>30*1024*1024:
        raise ValueError('PDF indisponível ou muito grande')
    payload=source.read_bytes()
    if not payload.startswith(b'%PDF-'):raise ValueError('PDF inválido')
    with tempfile.TemporaryDirectory() as tmp:
        snapshot=Path(tmp)/'document.pdf'; snapshot.write_bytes(payload)
        text=read_text(snapshot)
    if 'RECIBO DE ENTREGA DA APURAÇÃO NO PGDAS-D' in text:
        kind='receipt'; data=receipt(text,c)
        if data['revenue']!=c['revenue'] or data['debt']!=c['das']:raise ValueError('Recibo divergente')
    else:
        kind='guide'; data=guide(text,c)
        if data['principal']!=c['das']:raise ValueError('Guia divergente')
    dest,name=destination(c,root,folders)
    month,year=c['period'].split('/')
    target=dest/(('GUIA DAS ' if kind=='guide' else 'RECIBO PGDAS ')+name+' '+month+'-'+year[-2:]+'.pdf')
    base=target
    for revision in range(1000):
        target=base if revision==0 else base.with_name(base.stem+f' - REV {revision:02d}'+base.suffix)
        if target.is_symlink():raise ValueError('Destino inválido')
        if target.exists():
            if target.is_file() and target.read_bytes()==payload:return kind,data,target
            continue
        try:
            f=target.open('xb')
        except FileExistsError:
            continue
        try:
            with f:
                if f.write(payload)!=len(payload):raise OSError('Gravação incompleta')
        except OSError:
            target.unlink(missing_ok=True)
            raise
        return kind,data,target
    raise ValueError('Limite de revisões atingido')


def destination(c,root,folders):
    code=company_code(folders.get(c['cnpj'],''))
    if code is None:raise ValueError('Empresa sem código')
    root=Path(root).resolve(strict=True)
    matches=[p for p in root.iterdir() if p.is_dir() and not p.is_symlink() and company_code(p.name)==code]
    if len(matches)!=1:raise ValueError('Pasta da empresa ausente ou duplicada')
    month,year=c['period'].split('/')
    annual=matches[0]/year; dest=annual/(month+'-'+year)
    if not dest.is_dir() or annual.is_symlink() or dest.is_symlink() or not dest.resolve().is_relative_to(root):raise ValueError('Pasta da competência inválida')
    name=re.sub(r'^\s*\d+\s*[-–—]\s*','',matches[0].name)
    return dest,name

def recover_documents(c,root,folders):
    """Index existing validated archives without submitting or moving files."""
    import uuid
    dest,name=destination(c,root,folders)
    month,year=c['period'].split('/')
    stem=name+' '+month+'-'+year[-2:]
    found={}
    for kind,prefix in [('receipt','RECIBO PGDAS '),('guide','GUIA DAS ')]:
        base=dest/(prefix+stem+'.pdf')
        matches=[base] if base.is_file() else []
        if not matches:return False
        path=matches[0]
        text=read_text(path)
        data=receipt(text,c) if kind=='receipt' else guide(text,c)
        if (kind=='receipt' and (data['revenue']!=c['revenue'] or data['debt']!=c['das'])) or (kind=='guide' and data['principal']!=c['das']):
            raise ValueError('Documento arquivado divergente')
        found[kind]=path
    from bridge_monitor import record_document
    import bridge_job
    lock=bridge_job.lock_path(c)
    try: token=json.loads(lock.read_text(encoding='utf-8'))['id']
    except (OSError,ValueError,KeyError):token=uuid.uuid5(uuid.NAMESPACE_OID,c['cnpj']+c['period']).hex
    job=dict(id=token,cnpj=c['cnpj'],period=c['period'],das=str(c['das']),companyName=name)
    for kind,path in found.items():record_document(job,kind,path)
    return True

def cleanup_snapshot(source,target,token,kind,entry):
    """Delete only this inbox item's private, already archived snapshot."""
    from bridge_control import root
    source,target=Path(source),Path(target)
    folder=root().parent/'bridge-staging'
    if kind not in ('receipt','guide') or not all(re.fullmatch('[a-f0-9]{32}',v) for v in (token,entry)):
        return False
    if source!=folder/f'{token}-{kind}-{entry}.pdf' or folder.is_symlink() or source.is_symlink() or target.is_symlink():
        return False
    try:
        if source.samefile(target) or source.stat().st_size!=target.stat().st_size:return False
        with source.open('rb') as a,target.open('rb') as b:
            if hashlib.file_digest(a,'sha256').digest()!=hashlib.file_digest(b,'sha256').digest():return False
        source.unlink()
        return True
    except OSError:
        return False
