from certificate import checked_pfx
from requests_pkcs12 import Pkcs12Adapter
import requests

WSDL='https://satnfe.sef.sc.gov.br/ws/distribuicao/nfedownloadv2.asmx?WSDL'

def probe(cert,password):
    with requests.Session() as session:
        session.mount('https://satnfe.sef.sc.gov.br/',Pkcs12Adapter(pkcs12_data=checked_pfx(cert,password),pkcs12_password=password))
        response=session.get(WSDL,timeout=(10,30),allow_redirects=False)
        response.raise_for_status()
        from defusedxml.ElementTree import fromstring
        root=fromstring(response.content)
        if root.tag!='{http://schemas.xmlsoap.org/wsdl/}definitions':
            raise ValueError('Resposta não é WSDL')
        operations=sorted({x.attrib['name'] for x in root.findall('.//{http://schemas.xmlsoap.org/wsdl/}portType/{http://schemas.xmlsoap.org/wsdl/}operation') if 'name' in x.attrib})
        return operations

import sqlite3, time, re, base64, gzip, io
from decimal import Decimal
from pathlib import Path
from lxml import etree
from zeep import Client, Settings
from zeep.transports import Transport
from defusedxml.ElementTree import fromstring

NS='http://www.satnfe.sef.sc.gov.br/ws/distribuicao-v2'
def request_xml(cnpj,nsu):
    if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',cnpj): raise ValueError('CNPJ inválido')
    return f'<distNFeSC xmlns="{NS}" versao="2.02"><tpAmb>1</tpAmb><verAplic>CCP Fiscal 0.29</verAplic><cUF>42</cUF><CNPJ>{cnpj}</CNPJ><solRel><indXML>1</indXML><indAtor>3</indAtor><ultNuNSU>{int(nsu)}</ultNuNSU></solRel></distNFeSC>'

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

# Conservative explicit sales allowlist; other CFOPs require fiscal review.
SALE_CFOPS=frozenset("""5101 5102 5103 5104 5105 5106 5109 5110 5111 5112 5113 5114 5115 5116 5117 5118 5119 5120 5122 5123 5124 5125 5401 5402 5403 5405 5651 5652 5654 5655 5656 6101 6102 6103 6104 6105 6106 6107 6108 6109 6110 6111 6112 6113 6114 6115 6116 6117 6118 6119 6120 6122 6123 6401 6402 6403 6404 6651 6652 6654 6655 6656 7101 7102 7105 7106 7127 7651 7654""".split()) - {'5124','5125','5116','5117','6116','6117'}

def sales_amount(inf):
    if inf.findtext('./{*}ide/{*}finNFe')!='1' or inf.findtext('./{*}ide/{*}tpNF')!='1':
        return Decimal(0)
    total=Decimal(0)
    for prod in inf.findall('./{*}det/{*}prod'):
        if prod.findtext('{*}CFOP') not in SALE_CFOPS or prod.findtext('{*}indTot')=='0': continue
        total+=Decimal(prod.findtext('{*}vProd') or '0')-Decimal(prod.findtext('{*}vDesc') or '0')
    return total

def sync(base,cert,password,cnpj,period,online=True):
    db=sqlite3.connect(str(Path(base)/'sat.sqlite'),timeout=10)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS state (cnpj TEXT PRIMARY KEY, nsu INTEGER, until REAL, status TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS docs (cnpj TEXT, nsu INTEGER, xml BLOB, PRIMARY KEY(cnpj,nsu))')
        db.commit()
        nsu,until,status=db.execute('SELECT nsu,until,status FROM state WHERE cnpj=?',(cnpj,)).fetchone() or (0,0,'Sem sincronização')
        def save(n,u,s):
            db.execute('INSERT OR REPLACE INTO state VALUES (?,?,?,?)',(cnpj,n,u,s))
        if online and time.time()>=until:
            with requests.Session() as session:
                session.mount('https://satnfe.sef.sc.gov.br/',Pkcs12Adapter(pkcs12_data=checked_pfx(cert,password),pkcs12_password=password))
                client=Client(WSDL,transport=Transport(session=session,timeout=30,operation_timeout=90),settings=Settings(strict=True,forbid_dtd=True,forbid_entities=True,forbid_external=True))
                service=client.service
                if not str(service._binding_options['address']).lower().startswith('https://satnfe.sef.sc.gov.br/ws/distribuicao/'): raise ValueError('Endpoint inesperado')
                op=service._binding._operations['NfeDownloadContab']
                fields=op.input.body.type.elements
                if len(fields)!=1: raise ValueError('Contrato SOAP não reconhecido')
                name,element=fields[0]
                for _ in range(200):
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
                    status=f'{code} — '+('DF-e localizados' if code==118 else 'Retorno SAT; conferir código')
                    if code==118:
                        if last<=nsu or docs[0][0]<=nsu or docs[-1][0]!=last: raise ValueError('Continuação NSU inconsistente')
                        for n,x in docs:
                            existing=db.execute('SELECT xml FROM docs WHERE cnpj=? AND nsu=?',(cnpj,n)).fetchone()
                            if existing and existing[0]!=x: raise ValueError('Documento divergente no NSU')
                            db.execute('INSERT OR IGNORE INTO docs VALUES (?,?,?)',(cnpj,n,x))
                        nsu=last
                        until=time.time()+43200 if len(docs)<50 else 0
                    else: until=time.time()+(3600 if code==110 else 43200)
                    save(nsu,until,status); db.commit()
                    if code!=118 or len(docs)<50: break
        rows=[]; cancelled=set()
        for (xml,) in db.execute('SELECT xml FROM docs WHERE cnpj=? ORDER BY nsu',(cnpj,)):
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
            cfop=', '.join(sorted({e.text for e in inf.findall('./{*}det/{*}prod/{*}CFOP') if e.text}))
            for actor,other,role in [(emit,'dest','Saídas'),(dest,'emit','Entradas')]:
                if actor==cnpj:
                    # NF-e de entrada emitida pelo próprio estabelecimento inverte o papel.
                    direction=role if v('./{*}ide/{*}tpNF')!='0' else ('Entradas' if role=='Saídas' else 'Saídas')
                    rows.append((direction,key,v('./{*}ide/{*}nNF'),dt[:10],v('./{*}'+other+'/{*}xNome'),cfop,Decimal(v('./{*}total/{*}ICMSTot/{*}vNF') or '0'),xml,sales_amount(inf) if emit==cnpj and direction=='Saídas' else Decimal(0)))
        unique={}
        for row in rows: unique[(row[0],row[1])]=row
        return status,until,[(r,'CANCELADA' if r[1] in cancelled else 'Recebida') for r in unique.values()]
    finally: db.close()
