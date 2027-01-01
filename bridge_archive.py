"""Archive validated PGDAS documents without overwriting originals."""
import json, hashlib, os, re, tempfile
from pathlib import Path
from pgdas_documents import read_text, guide, receipt

from das_scan import company_code

def parse_snapshot(source):
    source=Path(source)
    if not source.is_file() or source.stat().st_size>30*1024*1024:
        raise ValueError('PDF indisponível ou muito grande')
    payload=source.read_bytes()
    if not payload.startswith(b'%PDF-'):raise ValueError('PDF inválido')
    with tempfile.TemporaryDirectory() as tmp:
        snapshot=Path(tmp)/'document.pdf'; snapshot.write_bytes(payload)
        text=read_text(snapshot)
    return payload,text

def archive(source,c,root,folders,*,parsed=None):
    if (c['annex']!='III' and not c.get('noMovement') and not (c['annex']=='I' and (c.get('manualSN') or c.get('adjustedRevenue')))) or c['retained']!=0:raise ValueError('Fora do escopo')
    payload,text=parsed if parsed is not None else parse_snapshot(source)
    if 'RECIBO DE ENTREGA DA APURAÇÃO NO PGDAS-D' in re.sub(r'[ \t]+',' ',text):
        kind='receipt'; data=receipt(text,c)
        if data['revenue']!=c['revenue'] or data['debt']!=c['das']:raise ValueError('Recibo divergente')
    else:
        if c.get('noMovement'):raise ValueError('Sem movimento não requer guia')
        kind='guide'; data=guide(text,c)
        if data['principal']!=c['das']:raise ValueError('Guia divergente')
        from pgdas_assisted import shares_match
        data['review_shares']=not shares_match(c,data['shares'])
        if (c.get('manualSN') or c.get('adjustedRevenue')) and data['review_shares']:raise ValueError('Partilha do comércio divergente')
    data['digest']=hashlib.sha256(payload).hexdigest()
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
    found={};digests={}
    for kind in ('receipt','guide'):
        if kind=='guide' and c.get('noMovement'):continue
        match=archive_match(c,dest,name,kind)
        if not match:return False
        found[kind],digests[kind]=match
    from bridge_monitor import record_documents
    import bridge_job
    lock=bridge_job.lock_path(c)
    try:
        state=json.loads(lock.read_text(encoding='utf-8'))
    except FileNotFoundError:
        token=uuid.uuid5(uuid.NAMESPACE_OID,c['cnpj']+c['period']).hex
    else:
        if (not isinstance(state,dict) or not isinstance(state.get('id'),str)
                or not re.fullmatch('[0-9a-f]{32}',state['id'])
                or state.get('das')!=format(c['das'],'.2f')):
            raise ValueError('Registro de envio incompatível com os documentos')
        token=state['id']
    job=dict(id=token,cnpj=c['cnpj'],period=c['period'],das=format(c['das'],'.2f'),companyName=name)
    record_documents(job,found,expected=digests)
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


def archive_match(c,dest,name,kind):
    month,year=c['period'].split('/')
    stem=name+' '+month+'-'+year[-2:]
    prefix={'receipt':'RECIBO PGDAS ','guide':'GUIA DAS '}[kind]
    match=None
    # The counters belong to each type separately. Never infer a pair
    # from matching suffixes, file dates or directory enumeration order.
    pattern=re.compile(re.escape(prefix+stem)+r'(?: - REV [0-9]{2,3})?\.pdf',re.I)
    matches=[p for p in dest.iterdir() if pattern.fullmatch(p.name)]
    if not matches:return None
    for path in matches:
        if path.is_symlink() or not path.is_file() or path.stat().st_size>30*1024*1024:
            raise ValueError('Arquivo de revisão inválido')
        with path.open('rb') as f:
            if f.read(5)!=b'%PDF-':raise ValueError('PDF inválido')
        try:
            before=hashlib.sha256(path.read_bytes()).hexdigest()
            text=read_text(path)
        except Exception as exc:
            raise ValueError('PDF arquivado ilegível') from exc
        try:
            data=receipt(text,c) if kind=='receipt' else guide(text,c)
        except ValueError:
            continue
        if kind=='receipt' and (data['revenue']!=c['revenue'] or data['debt']!=c['das']):continue
        if kind=='guide' and data['principal']!=c['das']:continue
        if kind=='guide' and (c.get('manualSN') or c.get('adjustedRevenue')):
            from pgdas_assisted import shares_match
            if not shares_match(c,data['shares']):continue
        if match:raise ValueError('Múltiplas revisões compatíveis. Confira os documentos.')
        match=(path,before)
    if not match:raise ValueError('Documento arquivado divergente')
    return match


def scan_period(companies,root,folders):
    """Read-only. A file on disk is never proof that this run transmitted."""
    for c in companies:
        label=folders.get(c['cnpj'],c['cnpj'])
        try:
            dest,name=destination(c,root,folders)
            def check(kind):
                try:
                    match=archive_match(c,dest,name,kind)
                    if not match:return 'Ausente'
                    from bridge_monitor import digest
                    return 'Válido' if digest(match[0])==match[1] else 'Alterado durante a leitura'
                except ValueError as exc:return str(exc)
                except OSError:return 'Erro de leitura'
            receipt_status=check('receipt')
            guide_status='Dispensada' if c['noMovement'] else check('guide')
        except (ValueError,OSError) as exc:
            receipt_status=str(exc) if isinstance(exc,ValueError) else 'Pasta inacessível'
            guide_status='Dispensada' if c['noMovement'] else receipt_status
        valid=receipt_status=='Válido' and guide_status in ('Dispensada','Válido')
        yield [label,c['cnpj'],c['period'],'Não' if c['noMovement'] else 'Sim',
               receipt_status,guide_status,'Documentação completa' if valid else 'Revisar']
