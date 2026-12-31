"""Strict readers for the supported SENDA and PGDAS receipt layouts."""
import re
from decimal import Decimal
from pgdas_assisted import parse_money, tax_shares

M=r'\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}'
CNPJ=r'\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}'
MONTHS='janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro'.split()
CODES={'1001':'IRPJ','1002':'CSLL','1004':'COFINS','1005':'PIS','1006':'CPP','1007':'ICMS','1010':'ISS'}

def read_text(path):
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        pages=[page.extract_text(layout=True) or '' for page in pdf.pages]
        if not pages or any(not page.strip() for page in pages):raise ValueError('PDF contém página sem texto legível')
        return '\n'.join(pages)

def identity(text,c):
    ids={re.sub(r'\D','',x) for x in re.findall(CNPJ,text)}
    if ids!={c['cnpj']}:raise ValueError('CNPJ divergente ou múltiplos estabelecimentos')

def guide(text,c):
    identity(text,c)
    if 'Composição do Documento de Arrecadação' not in text or 'Simples Nacional' not in text:
        raise ValueError('Guia DAS não reconhecida')
    periods=re.findall(r'\b('+'|'.join(MONTHS)+r')/(\d{4})\b',text,re.I)
    if {f'{MONTHS.index(month.lower())+1:02d}/{year}' for month,year in periods}!={c['period']}:
        raise ValueError('Competência da guia divergente')
    block=text.split('Composição do Documento de Arrecadação',1)[1]
    expected=tax_shares(c)
    if not expected:raise ValueError('Partilha CCP indisponível')
    values={}; total=Decimal(0)
    lines=block.splitlines()
    for i,line in enumerate(lines):
        m=re.match(r'\s*(\d{4})\s+([A-Z/]+)\s*-\s*SIMPLES NACIONAL\s+(.*)',line)
        if not m:continue
        code,label,tail=m.groups()
        name=CODES.get(code)
        if name not in expected or name in values or label not in (name,'INSS' if name=='CPP' else name):raise ValueError('Tributo não suportado ou repetido')
        amounts=re.findall(M,tail)
        if not 2<=len(amounts)<=4:raise ValueError('Composição da guia não reconhecida')
        nums=list(map(parse_money,amounts))
        if sum(nums[:-1])!=nums[-1]:raise ValueError('Composição inconsistente')
        if not next((x.strip() for x in lines[i+1:] if x.strip()),'').endswith(c['period']):raise ValueError('Competência do tributo divergente')
        values[name]=nums[0]; total+=nums[-1]
    totals=re.findall(r'^\s*Totais\s+(.+)$',block,re.M)
    if len(totals)!=1:raise ValueError('Total da guia não localizado')
    nums=list(map(parse_money,re.findall(M,totals[0])))
    if len(nums)<2 or sum(values.values())!=nums[0] or total!=nums[-1] or sum(nums[:-1])!=nums[-1]:raise ValueError('Totais da guia inconsistentes')
    for name,pair in expected.items():
        if name not in values:
            if pair[1]!=0:raise ValueError('Tributo ausente na guia')
            values[name]=Decimal('0.00')
    return {'principal':nums[0],'total':total,'acrescimos':total-nums[0],'shares':values}

def receipt(text,c):
    identity(text,c)
    # PDF layout extraction may insert extra spaces inside the headings.
    headings=re.sub(r'[ \t]+',' ',text)
    if 'RECIBO DE ENTREGA DA APURAÇÃO NO PGDAS-D' not in headings or 'Informações da Recepção da Apuração' not in headings:
        raise ValueError('Recibo PGDAS não reconhecido')
    if not re.search(r'CNPJ das filiais presentes nesta declaração\s+Nenhuma\.',text):raise ValueError('Filiais ou layout não suportado')
    rows=re.findall(r'^\s*(\d{2}/\d{4})\s+(\d{17})\s+R\$\s*('+M+r')\s+R\$\s*('+M+r')\s+R\$\s*('+M+r')\s+R\$\s*('+M+r')\s*$',text,re.M)
    if len(rows)!=1:raise ValueError('Resumo do recibo não reconhecido')
    period,number,*amounts=rows[0]
    if period!=c['period'] or not number.startswith(c['cnpj'][:8]+period[3:]+period[:2]):raise ValueError('Competência ou número de apuração divergente')
    revenue,debt,suspended,due=map(parse_money,amounts)
    if suspended or debt!=due:raise ValueError('Débito suspenso ou exigibilidade divergente')
    return {'revenue':revenue,'debt':debt,'number':number}
