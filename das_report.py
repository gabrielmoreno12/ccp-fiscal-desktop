import re
from decimal import Decimal
from das_tax import calculate

NUM = r"\d[\d.]*,\d+"
def number(s):
    return Decimal(s.replace(".","").replace(",","."))

def parse(text):
    def match(pattern):
        m = re.search(pattern,text,re.I)
        if not m:
            raise ValueError("Campo obrigatório ausente: "+pattern)
        return m
    period = match(r"Período:\s*(\d{2})/(\d{4})")
    cnpj = re.sub(r"\D","",match(r"CNPJ:\s*([\d./-]+)")[1])
    revenue = number(match(r"Regime de Competência\s+("+NUM+r")")[1])
    rbt = number(match(r"ao período de apuração \(RBT12\)\s+("+NUM+r")")[1])
    due = number(match(r"Simples Nacional a recolher:\s*("+NUM+r")")[1])
    start = match(r"Início das atividades:\s*(\d{2})/(\d{2})/(\d{4})")
    if revenue != 0 and (int(period[2])-int(start[3]))*12+int(period[1])-int(start[2]) < 12:
        raise ValueError("Início de atividade exige cálculo proporcional")
    for label in ("Outros Acréscimos","Outras Deduções","Valor Diferido","Valor Fixo ICMS","Valor Fixo ISS"):
        if number(match(label+r":\s*("+NUM+r")")[1]) != 0:
            raise ValueError("Ajustes fora do escopo")
    if not 1 <= int(period[1]) <= 12 or len(cnpj)!=14:
        raise ValueError("Identificação inválida")
    for label,expected in ((r"Regime de Competência",revenue),(r"ao período de apuração \(RBT12\)",rbt)):
        values=match(label+r"\s+("+NUM+r")\s+("+NUM+r")\s+("+NUM+r")")
        if number(values[2])!=0 or number(values[3])!=expected:
            raise ValueError("Mercado externo ou total divergente")
    if revenue == 0 and due == 0 and not re.search(r"\bAnexo:",text,re.I):
        from das_tax import TAXES
        zero=dict.fromkeys(TAXES,Decimal("0.00"))
        result=dict(band=None,effective=None,amounts=zero.copy(),total=Decimal("0.00"),reported=zero.copy(),differences=zero.copy())
        return dict(cnpj=cnpj,month=int(period[1]),year=int(period[2]),revenue=revenue,rbt12=rbt,due=due,calculation=result)
    if len(re.findall(r"\bAnexo:",text)) != 1 or len(re.findall(r"\bTabela:",text)) != 1:
        raise ValueError("Relatório com múltiplas segregações ou formato desconhecido")
    if not re.search(r"Anexo:\s*Anexo III\s*-",text) or not re.search(r'Tabela:\s*Tabela\s+(?:1\s*-\s*Sujeitos|2\s*-\s*Não sujeitos) ao fator "r"\s*-\s*Sem retenção ou substituição tributária, com ISS devido ao próprio Município',text):
        raise ValueError("Segregação fora do escopo")
    if number(match(r"Receita Tributada Total:\s*("+NUM+r")")[1])!=revenue:
        raise ValueError("Receita segregada divergente")
    result = calculate(revenue,rbt,int(period[2]))
    result['factor_r']=bool(re.search(r'Tabela:\s*Tabela\s+1\s*-',text,re.I))
    values=match(r"(?m)^[ \t]*Valor:[ \t]+"+r"\s+".join(["("+NUM+")"]*6))
    reported=dict(zip(result["amounts"],map(number,values.groups())))
    result["reported"]=reported
    result["differences"]={k:v-reported[k] for k,v in result["amounts"].items()}
    if sum(reported.values())!=due:
        raise ValueError("Partilha não corresponde ao DAS informado")
    return dict(cnpj=cnpj,month=int(period[1]),year=int(period[2]),revenue=revenue,rbt12=rbt,due=due,calculation=result)

def read_pdf(path):
    import pdfplumber
    try:
        with pdfplumber.open(path) as reader:
            return parse(main_report_pages([page.extract_text() or '' for page in reader.pages]))
    except Exception as first:
        from pypdf import PdfReader
        try:
            reader=PdfReader(path)
            return parse(main_report_pages([page.extract_text(extraction_mode='layout') or '' for page in reader.pages]))
        except Exception:
            raise first

def main_report_pages(pages):
    selected=[]
    for page in pages:
        headings=[line.strip().upper() for line in page.splitlines()]
        if any(h.startswith(('MEMÓRIA DE CÁLCULO SIMPLES NACIONAL','SIMPLES NACIONAL - ANEXO','SIMPLES NACIONAL - ALÍQUOTA EFETIVA DO PERÍODO SEGUINTE')) for h in headings):
            continue
        selected.append(page)
    return '\n'.join(selected)

