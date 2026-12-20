from decimal import Decimal
import re, unicodedata, calendar

def txt(node,path):
    return (node.findtext('/'.join('{*}'+p for p in path.split('/'))) or '').strip() if node is not None else ''
def digits(s): return re.sub(r'\D','',s)
def norm(s): return ''.join(c for c in unicodedata.normalize('NFD',s.lower()) if not unicodedata.combining(c))
def retentions(info,dps):
    # National DPS: federal withholding amounts and explicit PIS/COFINS flag.
    base='valores/trib/'; result=[]
    def positive(path):
        try:return Decimal(txt(dps,base+path) or '0')>0
        except Exception:return False
    if txt(dps,base+'tribMun/tpRetISSQN') in ('2','3'):result.append('ISS')
    for label,field in [('IRRF','vRetIRRF'),('INSS/CP','vRetCP'),('CSLL','vRetCSLL')]:
        if positive('tribFed/'+field):result.append(label)
    flag=txt(dps,base+'tribFed/piscofins/tpRetPisCofins')
    if flag=='1':
        for label,field in [('PIS','vPis'),('COFINS','vCofins')]:
            if positive('tribFed/piscofins/'+field):result.append(label)
        if not any(x in result for x in ('PIS','COFINS')):result.append('PIS/COFINS')
    if not result:
        try:
            if Decimal(txt(info,'valores/vTotalRet') or '0')>0:result.append('A conferir')
        except Exception:pass
    return result
def provider_cnpj(info,dps):
    # DPS prest is authoritative; emit is a cross-check, not a fallback
    # when DPS identifies a CPF or another provider.
    prest=dps.find('{*}prest') if dps is not None else None
    a=digits(txt(prest,'CNPJ')); b=digits(txt(info,'emit/CNPJ'))
    if prest is None or len(a)!=14 or (b and a!=b):return ''
    return a

def note(info,dps,key):
    desc=txt(dps,'serv/cServ/xDescServ'); issuer=info.find('{*}emit'); taker=dps.find('{*}toma') if dps is not None else None
    amount=Decimal(txt(dps,'valores/vServPrest/vServ'))
    if not amount.is_finite() or amount<0:raise ValueError('Valor de serviço inválido')
    return dict(iss_retention={'1':'NAO','2':'SIM','3':'SIM'}.get(txt(dps,'valores/trib/tribMun/tpRetISSQN'),'DESCONHECIDO'),retentions=retentions(info,dps),key=key,issuer=provider_cnpj(info,dps),company=txt(issuer,'xNome') or txt(dps,'prest/xNome'),number=txt(info,'nNFSe'),date=txt(dps,'dhEmi')[:10],competence=txt(dps,'dCompet'),taker=txt(taker,'xNome'),taxid=txt(taker,'CNPJ') or txt(taker,'CPF') or txt(taker,'NIF'),desc=desc,amount=amount,status=txt(info,'cStat'),replaces=txt(dps,'subst/chSubstda'))
def event(root,doc_key):
    # Only registered event payloads, not requests or rejected events.
    inf=root.find('.//{*}infEvento')
    if inf is None:return None
    key=txt(inf,'chNFSe') or doc_key
    tags={x.tag.split('}')[-1] for x in inf.iter()}
    if 'e105102' in tags:return key,'SUBSTITUIDA'
    if tags & {'e101101','e105104','e305101'}:return key,'CANCELADA'
    return key,'EVENTO A CONFERIR'
def money(v):return 'R$ '+format(v,',.2f').translate(str.maketrans(',.','.,'))
def build_report(notes,events,cnpj,year,month,complete,failures,nsu_start):
    rows=[]
    issued=[n for n in notes.values() if n['issuer']==cnpj and n['date'].startswith(f'{year:04d}-{month:02d}')]
    totals={k:Decimal(0) for k in ['NORMAL','CANCELADA','SUBSTITUIDA','DEVOLUCAO','ESTORNO','A CONFERIR']}; counts=dict.fromkeys(totals,0)
    lines=['='*90,'CCP SOLUÇÕES CONTÁBEIS | CONSULTA DE NFS-e EMITIDAS','Origem: API Nacional da NFS-e (relatório gerencial, não oficial)',f'Empresa: {next((n["company"] for n in issued if n["company"]),"Não disponível")}',f'CNPJ: {cnpj}',f'Período de emissão DPS: 01/{month:02d}/{year} a {calendar.monthrange(year,month)[1]}/{month:02d}/{year}',f'Consulta: {"finalizada no histórico disponível" if complete and not failures and nsu_start==0 else "INCOMPLETA / CONFERIR"}', 'A API pode não disponibilizar todo o histórico ou todos os eventos.','='*90]
    replaced={n['replaces'] for n in notes.values() if n['replaces']}
    for n in sorted(issued,key=lambda n:(n['date'],n['number'])):
        ev=events.get(n['key'],set()); d=norm(n['desc'])
        if 'SUBSTITUIDA' in ev or n['key'] in replaced: status='SUBSTITUIDA'
        elif 'CANCELADA' in ev:status='CANCELADA'
        elif re.search(r'\bdevolu(?:cao|coes)\b',d):status='DEVOLUCAO'
        elif re.search(r'\bestornos?\b',d):status='ESTORNO'
        elif n['status']!='100' or not n['desc'] or 'EVENTO A CONFERIR' in ev:status='A CONFERIR'
        else:status='NORMAL'
        totals[status]+=n['amount'];counts[status]+=1
        rows.append(dict(n, classification=status))
        lines += [f"Nota {n['number']} | Emissão {n['date']} | {money(n['amount'])} | {status}",f"Competência: {n['competence']} | Tomador: {n['taker']} | CPF/CNPJ/NIF: {n['taxid']}",f"Chave: {n['key']}",f"Descrição: {n['desc']}",'-'*90]
    if not issued:lines.append('Nenhuma nota emitida localizada no histórico consultado.')
    lines += ['RESUMO MENSAL',f'Total de notas: {len(issued)}',f'Valor bruto: {money(sum(totals.values()))}']+[f'{k}: {counts[k]} nota(s) | {money(v)}' for k,v in totals.items()]+['='*90,f'FATURAMENTO NORMAL IDENTIFICADO: {money(totals["NORMAL"])}','Total gerencial; não equivale necessariamente à base tributável.','Notas normais: autorizadas sem evento impeditivo identificado.']
    return dict(rows=rows, totals=totals, counts=counts, cnpj=cnpj, year=year, month=month, complete=bool(complete and not failures and nsu_start==0), company=next((n['company'] for n in issued if n['company']),''))
