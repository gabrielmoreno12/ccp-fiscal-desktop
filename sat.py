from certificate import checked_pfx, certificate_user_message, CertificateError
from requests_pkcs12 import Pkcs12Adapter
import requests

WSDL='https://satnfe.sef.sc.gov.br/ws/distribuicao/nfedownloadv2.asmx?WSDL'

def _pkcs12_session_data(cert, password):
    try:
        return checked_pfx(cert, password)
    except (CertificateError, ValueError, OSError) as exc:
        raise RuntimeError(certificate_user_message(exc)) from None

def probe(cert,password):
    with requests.Session() as session:
        session.mount('https://satnfe.sef.sc.gov.br/',Pkcs12Adapter(pkcs12_data=_pkcs12_session_data(cert,password),pkcs12_password=password))
        response=session.get(WSDL,timeout=(10,30),allow_redirects=False)
        response.raise_for_status()
        from defusedxml.ElementTree import fromstring
        root=fromstring(response.content)
        if root.tag!='{http://schemas.xmlsoap.org/wsdl/}definitions':
            raise ValueError('Resposta não é WSDL')
        operations=sorted({x.attrib['name'] for x in root.findall('.//{http://schemas.xmlsoap.org/wsdl/}portType/{http://schemas.xmlsoap.org/wsdl/}operation') if 'name' in x.attrib})
        return operations

import time, re, base64, gzip, io
from sat_storage import sat_database, period_documents, backup_database
from decimal import Decimal
from pathlib import Path
from datetime import datetime, timedelta, timezone
from lxml import etree
from zeep import Client, Settings
from zeep.transports import Transport
from defusedxml.ElementTree import fromstring

NS='http://www.satnfe.sef.sc.gov.br/ws/distribuicao-v2'
def request_xml(cnpj,nsu):
    if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',cnpj): raise ValueError('CNPJ inválido')
    return f'<distNFeSC xmlns="{NS}" versao="2.02"><tpAmb>1</tpAmb><verAplic>CCP Fiscal 0.31</verAplic><cUF>42</cUF><CNPJ>{cnpj}</CNPJ><solRel><indXML>1</indXML><indAtor>3</indAtor><ultNuNSU>{int(nsu)}</ultNuNSU></solRel></distNFeSC>'

def parse_reply(raw):
    root=fromstring(raw)
    def val(n): return root.findtext('{*}'+n)
    code=int(val('cStat')); docs=[]
    if code==118:
        with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(''.join(val('loteDistComp').split()),validate=True))) as gz:
            data=gz.read(100_000_001)
        if len(data)>100_000_000: raise ValueError('Lote excede limite local')
        fromstring(data)  # Reject DTD/entity attacks before preserving XML namespaces.
        lot=etree.fromstring(data,parser=etree.XMLParser(resolve_entities=False,no_network=True))
        for item in lot:
            children=list(item)
            if len(children)!=1 or etree.QName(children[0]).localname not in ('nfeProc','procEventoNFe'): raise ValueError('Documento inesperado')
            docs.append((int(item.get('NSU')),etree.tostring(children[0],encoding='UTF-8')))
        if len(docs)!=int(val('qtDfeRet')) or not 1<=len(docs)<=50: raise ValueError('Quantidade divergente')
        if [x[0] for x in docs]!=sorted(set(x[0] for x in docs)): raise ValueError('NSU fora de ordem')
    return code,val('xMotivo') or '',int(val('ultNuNSURet') or 0),docs

from sat_fiscal import sales_amount, SALE_CFOPS

def sat_status(code,msg):
    if code==118:return '118 — DF-e localizados'
    if code==9999:
        ref=re.search(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',msg)
        return '9999 — Falha SEF/SC; cache possivelmente incompleto'+(' | Referência: '+ref.group(0) if ref else '')
    return f'{code} — Retorno SAT; conferir código'

def confirmed_status(status):
    text=str(status or '')
    return text.startswith('118') and not text.startswith('CACHE')

PREDATES_CLOSE='Cache SAT-SC anterior ao fechamento da competência (+ 24h); sincronize novamente.'
PAGE_LIMIT_STATUS='Limite de páginas atingido. Sincronização incompleta'

def sao_paulo_tz():
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        return ZoneInfo('America/Sao_Paulo')
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=-3))

def period_ready_at(period):
    """UTC timestamp strictly after competence close in America/Sao_Paulo plus 24h."""
    year,month=int(period[:4]),int(period[5:7])
    if month==12:
        year,month=year+1,1
    else:
        month+=1
    close=datetime(year,month,1,tzinfo=sao_paulo_tz())
    return (close+timedelta(hours=24)).timestamp()

def cache_covers_period(synced_at,period):
    if synced_at is None:
        return False
    try:
        stamp=float(synced_at)
    except (TypeError,ValueError):
        return False
    return stamp>period_ready_at(period)

def classify_period(db,cnpj,period):
    rows=[]; cancelled=set(); authorized=set()
    for (xml,) in period_documents(db,cnpj,period):
        root=fromstring(xml)
        if root.tag.split('}')[-1]=='procEventoNFe':
            ev=root.find('./{*}retEvento/{*}infEvento')
            if ev is not None and ev.findtext('{*}tpEvento')=='110111' and ev.findtext('{*}cStat') in ('135','155'):
                cancelled.add(ev.findtext('{*}chNFe'))
            continue
        inf=root.find('./{*}NFe/{*}infNFe')
        if inf is None: continue
        def v(p): return inf.findtext(p) or ''
        dt=v('./{*}ide/{*}dhEmi') or v('./{*}ide/{*}dEmi')
        if not dt.startswith(period): continue
        emit=v('./{*}emit/{*}CNPJ'); dest=v('./{*}dest/{*}CNPJ')
        key=inf.get('Id','')[3:]
        prot=root.find('./{*}protNFe/{*}infProt')
        if prot is not None and prot.findtext('{*}cStat') in ('100','150') and prot.findtext('{*}chNFe')==key:authorized.add(key)
        cfop=', '.join(sorted({e.text for e in inf.findall('./{*}det/{*}prod/{*}CFOP') if e.text}))
        for actor,other,role in [(emit,'dest','Saídas'),(dest,'emit','Entradas')]:
            if actor==cnpj:
                # NF-e de entrada emitida pelo próprio estabelecimento inverte o papel.
                direction=role if v('./{*}ide/{*}tpNF')!='0' else ('Entradas' if role=='Saídas' else 'Saídas')
                rows.append((direction,key,v('./{*}ide/{*}nNF'),dt[:10],v('./{*}'+other+'/{*}xNome'),cfop,Decimal(v('./{*}total/{*}ICMSTot/{*}vNF') or '0'),xml,sales_amount(inf) if emit==cnpj and direction=='Saídas' else Decimal(0)))
    unique={}
    for row in rows: unique[(row[0],row[1])]=row
    return [(r,'CANCELADA' if r[1] in cancelled else 'Recebida' if r[1] in authorized else 'A CONFERIR') for r in unique.values()]

def sales_from_rows(rows):
    total=Decimal(0); review=0; cancelled=0; sales=0
    for row,status in rows:
        if row[0]!='Saídas':
            continue
        if status=='CANCELADA':
            cancelled+=1
            continue
        if status!='Recebida':
            review+=1
            continue
        if row[8]>0:
            sales+=1
            total+=row[8]
    return dict(sales=total,review=review,cancelled=cancelled,sale_notes=sales)

def read_cache(base,cnpj,period):
    """Read local SAT-SC evidence. Missing cache is not zero confirmed revenue."""
    path=Path(base)/'sat.sqlite'
    empty=dict(cnpj=cnpj,period=period,missing=True,complete=False,status='Cache SAT-SC ausente',
               until=0,rows=[],sales=None,review=0,cancelled=0,sale_notes=0)
    if not path.is_file():
        return empty
    with sat_database(base) as db:
        state=db.execute('SELECT nsu,until,status,synced_at FROM state WHERE cnpj=?',(cnpj,)).fetchone()
        docs=db.execute('SELECT count(*) FROM docs WHERE cnpj=?',(cnpj,)).fetchone()[0]
        if state is None and not docs:
            return empty
        status=(state[2] if state else 'Sem sincronização')
        until=state[1] if state else 0
        synced_at=state[3] if state else None
        rows=classify_period(db,cnpj,period)
        totals=sales_from_rows(rows)
        fresh=cache_covers_period(synced_at,period)
        complete=bool(state) and confirmed_status(status) and totals['review']==0 and fresh
        if bool(state) and confirmed_status(status) and not fresh:
            status=status+' | '+PREDATES_CLOSE
        return dict(cnpj=cnpj,period=period,missing=False,complete=complete,status=status,until=until,synced_at=synced_at,rows=rows,**totals)

def sync(base,cert,password,cnpj,period,online=True,control=None):
    with sat_database(base) as db:
        nsu,until,status=db.execute('SELECT nsu,until,status FROM state WHERE cnpj=?',(cnpj,)).fetchone() or (0,0,'Sem sincronização')
        def save(n,u,s,synced=None):
            # Intermediate and failed saves clear synced_at so a partial cache cannot look complete.
            db.execute('INSERT OR REPLACE INTO state (cnpj,nsu,until,status,synced_at) VALUES (?,?,?,?,?)',(cnpj,n,u,s,synced))
        refreshed=False
        if online and time.time()>=until:
            with requests.Session() as session:
                session.mount('https://satnfe.sef.sc.gov.br/',Pkcs12Adapter(pkcs12_data=_pkcs12_session_data(cert,password),pkcs12_password=password))
                client=Client(WSDL,transport=Transport(session=session,timeout=30,operation_timeout=90),settings=Settings(strict=True,forbid_dtd=True,forbid_entities=True,forbid_external=True))
                service=client.service
                if not str(service._binding_options['address']).lower().startswith('https://satnfe.sef.sc.gov.br/ws/distribuicao/'): raise ValueError('Endpoint inesperado')
                op=service._binding._operations['NfeDownloadContab']
                fields=op.input.body.type.elements
                if len(fields)!=1: raise ValueError('Contrato SOAP não reconhecido')
                name,element=fields[0]
                for _ in range(200):
                    if control is not None: control.checkpoint()
                    payload=request_xml(cnpj,nsu)
                    # Persist conservative delay before network call, including uncertain failures.
                    save(nsu,time.time()+43200,'Consulta interrompida ou pendente'); db.commit()
                    from zeep import xsd
                    if isinstance(element.type,xsd.String): arg=payload
                    elif isinstance(element.type,xsd.AnyType) and not isinstance(element.type,xsd.ComplexType): arg=etree.fromstring(payload.encode())
                    elif isinstance(element.type,xsd.ComplexType) and '_value_1' in [n for n,e in element.type.elements]: arg={'_value_1':etree.fromstring(payload.encode())}
                    else: raise ValueError('Tipo SOAP não reconhecido: '+op.input.signature())
                    with client.settings(raw_response=True):
                        response=service.NfeDownloadContab(**{name:arg})
                    response.raise_for_status()
                    envelope=fromstring(response.content)
                    root=next((e for e in envelope.iter() if e.tag.split('}')[-1].lower()=='retdistnfesc'),None)
                    if root is None:
                        result=next((e.text for e in envelope.iter() if e.tag.split('}')[-1].lower().endswith('result') and e.text),None)
                        if not result: raise ValueError('Retorno SOAP não reconhecido')
                        raw=result.encode()
                    else:
                        from xml.etree.ElementTree import tostring
                        raw=tostring(root)
                    code,msg,last,docs=parse_reply(raw)
                    status=sat_status(code,msg)
                    complete_sync=False
                    if code==118:
                        if last<=nsu or docs[0][0]<=nsu or docs[-1][0]!=last: raise ValueError('Continuação NSU inconsistente')
                        for n,x in docs:
                            existing=db.execute('SELECT xml FROM docs WHERE cnpj=? AND nsu=?',(cnpj,n)).fetchone()
                            if existing and existing[0]!=x: raise ValueError('Documento divergente no NSU')
                            db.execute('INSERT OR IGNORE INTO docs VALUES (?,?,?)',(cnpj,n,x))
                        nsu=last
                        until=time.time()+43200 if len(docs)<50 else 0
                        complete_sync=len(docs)<50
                    else: until=time.time()+(3600 if code==110 else 43200)
                    save(nsu,until,status,time.time() if complete_sync else None); db.commit()
                    if code!=118 or len(docs)<50:
                        refreshed=code==118
                        break
                else:
                    status=PAGE_LIMIT_STATUS
                    save(nsu,until,status); db.commit()
        if not refreshed:
            status='CACHE — '+status+' | Atualização não confirmada'
        backup_database(db,base)
        return status,until,classify_period(db,cnpj,period)

