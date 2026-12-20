from certificate import checked_pfx
import requests, base64, gzip, re, threading, queue, json, io
from safety import atomic_document
from pathlib import Path
from requests_pkcs12 import Pkcs12Adapter
from defusedxml import ElementTree as ET

HOSTS={'Produção':'https://adn.nfse.gov.br','Testes':'https://adn.producaorestrita.nfse.gov.br'}

def getfield(d,name,default=None):
    return next((v for k,v in d.items() if k.lower()==name.lower()),default)

def distribution_end(status,docs,errors,alerts):
    # Manual ADN, 1.1.2. Do not match the code inside another message.
    if status not in (200,404) or docs or not isinstance(errors,list) or not isinstance(alerts,list):
        return False
    messages=errors+alerts
    return bool(messages) and all(isinstance(m,dict) and getfield(m,'Codigo')=='E2220' for m in messages)

def decode(s):
    b=base64.b64decode(s,validate=True)
    if b[:2]==b'\x1f\x8b':
        with gzip.GzipFile(fileobj=io.BytesIO(b)) as stream: b=stream.read(32*1024*1024+1)
    if len(b)>32*1024*1024: raise ValueError('XML excede limite local')
    return b

def valid_cnpj(s):
    if not re.fullmatch(r'[0-9]{14}',s) or len(set(s))==1:return False
    for n,w in [(12,[5,4,3,2,9,8,7,6,5,4,3,2]),(13,[6,5,4,3,2,9,8,7,6,5,4,3,2])]:
        r=sum(int(a)*b for a,b in zip(s,w))%11
        if int(s[n])!=(0 if r<2 else 11-r):return False
    return True

def company_folder(name, cnpj):
    # Windows-safe component; CNPJ prevents collisions between companies.
    clean=re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', name or '')
    clean=' '.join(clean.split()).strip(' .')[:100].rstrip(' .')
    return f'{clean} - {cnpj}' if clean else cnpj

def run(cfg,log,ask,control=None):
    from tempfile import TemporaryDirectory
    if cfg['format']=='XML':
        with TemporaryDirectory(prefix='ccp-nfse-') as tmp:
            return run_query(cfg,log,ask,Path(tmp),control)
    return run_query(cfg,log,ask,None,control)

def run_query(cfg,log,ask,staging,control=None):
    from report import note, event, build_report, provider_cnpj
    from datetime import date
    import time
    def checkpoint():
        if control: control.checkpoint()
    def wait(seconds):
        if control: control.wait(seconds)
        else: time.sleep(seconds)
    host=HOSTS[cfg['env']]; cnpj=re.sub(r'\D','',cfg['cnpj']); nsu=int(cfg['nsu'])
    year=int(cfg['year']); month=int(cfg['month']); date(year,month,1)
    if not valid_cnpj(cnpj) or nsu<0:raise ValueError('CNPJ ou NSU inválido')
    download=cfg['format']=='XML'
    counts={'XML':0,'PDF oficial':0,'Falhas':0,'Fora do mês':0,'Eventos ignorados':0,'Outros prestadores':0}
    seen=set(); complete=False; keys=[]; notes={}; events={}; nsu_start=nsu; staged={}
    with requests.Session() as s:
        try:
            cert_bytes=checked_pfx(cfg['cert'],cfg['password'])
            s.mount(host+'/',Pkcs12Adapter(pkcs12_data=cert_bytes,pkcs12_password=cfg['password']))
        except ValueError:
            raise RuntimeError('Certificado A1: senha incorreta, PFX inválido, incompatível ou fora da validade') from None
        except OSError:
            raise RuntimeError('Certificado A1: arquivo indisponível; verifique sincronização local') from None
        log('Aplicativo: certificado carregado em nova sessão TLS')
        for batch in range(10000):
            checkpoint()
            log(f'Consultando NSU {nsu} — {cfg["env"]}')
            for attempt in range(3):
                r=None
                checkpoint()
                try:
                    r=s.get(f'{host}/contribuintes/DFe/{nsu}',params={'cnpjConsulta':cnpj,'lote':'true'},timeout=(10,35),allow_redirects=False)
                    if r.status_code not in (429,500,502,503,504) or attempt==2:break
                except requests.exceptions.SSLError:
                    raise RuntimeError('Falha TLS: certificado ou validação do servidor') from None
                except (requests.exceptions.ConnectionError,requests.exceptions.Timeout):
                    if attempt==2:raise
                log(f'Aplicativo: reconexão automática {attempt+1}/2')
                delay=2**(attempt+1)
                if r is not None and r.status_code==429:
                    try: delay=max(delay,int(r.headers.get("Retry-After",delay)))
                    except ValueError: delay=max(delay,60)
                wait(delay)
            log(f'HTTP {r.status_code}')
            checkpoint()
            data=r.json()
            if not isinstance(data,dict):raise RuntimeError('Formato de resposta inesperado')
            errors=getfield(data,'Erros') or []; alerts=getfield(data,'Alertas') or []
            if errors or alerts:log('API retornou erros ou alertas; conferir situação fiscal.')
            docs=getfield(data,'LoteDFe')
            if docs is not None and not isinstance(docs,list):
                raise ValueError('LoteDFe inválido')
            if distribution_end(r.status_code,docs,errors,alerts):complete=True;break
            if r.status_code!=200 or errors:
                log('Consulta interrompida por erro da API.')
                break
            if not docs:
                if errors or alerts or getfield(data,'LoteDFe') is None:log('Consulta interrompida por erro da API.')
                else:complete=True
                break
            next_nsu=nsu
            for doc in docs:
                checkpoint()
                num=str(getfield(doc,'NSU',''))
                if not num.isdigit():raise ValueError('NSU inválido')
                next_nsu=max(next_nsu,int(num))
                if num in seen:continue
                seen.add(num)
                try:
                    raw=getfield(doc,'ArquivoXml') or getfield(doc,'XmlGZipB64') or getfield(doc,'Xml')
                    xml=raw.encode('utf-8') if raw.lstrip().startswith('<') else decode(raw)
                    if len(xml)>32*1024*1024:raise ValueError('XML excede limite local')
                    root=ET.fromstring(xml)
                    if root.tag.split('}')[-1].lower()!='nfse':
                        ev=event(root,str(getfield(doc,'ChaveAcesso','')))
                        if ev:events.setdefault(ev[0],set()).add(ev[1])
                        else:counts['Eventos ignorados']+=1
                        continue
                    info=root.find('.//{*}infNFSe')
                    if info is None:raise ValueError('infNFSe ausente')
                    dps=info.find('.//{*}infDPS')
                    provider=provider_cnpj(info,dps)
                    if not provider:
                        counts['Falhas']+=1;log(f'Aplicativo: prestador ausente ou divergente; NSU {num} excluído');continue
                    if provider!=cnpj:
                        counts['Outros prestadores']+=1;continue
                    # Data de emissão da DPS, não data de distribuição nem competência.
                    stamp=dps.findtext('{*}dhEmi') if dps is not None else None
                    if not stamp:raise ValueError('Data de emissão ausente')
                    dt=date.fromisoformat(stamp[:10])
                    key=str(getfield(doc,'ChaveAcesso','') or info.attrib.get('Id','')).removeprefix('NFS')
                    try:notes[key or num]=note(info,dps,key or num)
                    except Exception as e:counts['Falhas']+=1;log(f'Falha de classificação NSU {num}: {type(e).__name__}');continue
                    if (dt.year,dt.month)!=(year,month):counts['Fora do mês']+=1;continue
                    name=key if re.fullmatch(r'\d{50}',key) else num
                    if download:
                        atomic_document(staging/f'{name}.xml',xml)
                        staged[key or num]=staging/f'{name}.xml'
                    log(f'Nota processada: NSU {num}')
                except Exception as e:counts['Falhas']+=1;log(f'Falha NSU {num}: {type(e).__name__}')
            if next_nsu<=nsu:log('Sem avanço de NSU; consulta interrompida.');break
            nsu=next_nsu
            wait(1)
    result=build_report(notes,events,cnpj,year,month,complete,counts['Falhas']+counts['Eventos ignorados'],nsu_start)
    result['env']=cfg['env']
    result['queried_at']=time.monotonic()
    from company import resolve
    historical=result['company'] or next((n['company'] for n in notes.values() if n['issuer']==cnpj and n['company']), '')
    company=resolve(cnpj,cfg['env'],historical,log,checkpoint)
    result['company']=company
    if download:
        from registry import target
        out=target(cfg['out'],cnpj,cfg.get('folders',{}))
        eligible=[staged[n['key']] for n in result['rows'] if n['classification']=='NORMAL' and n['key'] in staged] if result['complete'] else []
        if not result['complete']:log('Exportação bloqueada: consulta incompleta; não é possível confirmar eventos.')
        counts['Ignoradas na exportação']=len(staged)-len(eligible)
        out.mkdir(parents=True,exist_ok=True)
        import shutil
        required=sum(p.stat().st_size for p in eligible)
        if shutil.disk_usage(out).free < required:raise OSError('Espaço insuficiente para XMLs')
        for file in eligible:
            try:
                atomic_document(out/file.name,file.read_bytes());counts['XML']+=1
            except OSError:
                counts['Falhas']+=1;result['complete']=False;log('Falha ao gravar XML na pasta de destino.')
        log('XMLs gravados na pasta cadastrada código-apelido.')
    result['imported']=counts['XML']; result['download']=download
    try:
        from fiscal_stats import save_invoices
        save_invoices(result)
    except Exception as exc:
        log('Falha ao guardar estatísticas locais de NFS-e · '+type(exc).__name__)
    log(('report',result))
    log(('Fim da distribuição.' if result['complete'] else 'Consulta incompleta.')+' Último NSU: '+str(nsu))
    log(str(counts))
    return result

