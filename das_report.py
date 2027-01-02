import re
from decimal import Decimal
from das_tax import calculate

NUM = r"\d[\d.]*,\d+"
def number(s):
    if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+),[0-9]+',s):
        raise ValueError("Valor com separadores inválidos no relatório SN")
    return Decimal(s.replace(".","").replace(",","."))

def parse(text, *, preview=False, simulation=False):
    def match(pattern):
        matches=re.finditer(pattern,text,re.I)
        m=next(matches,None)
        if not m:
            raise ValueError("Campo obrigatório ausente: "+pattern)
        if any(other.groups()!=m.groups() for other in matches):
            raise ValueError('Campos conflitantes no relatório SN. Confira as páginas e a empresa.')
        return m
    period = match(r"Período:\s*(\d{2})/(\d{4})")
    cnpj = re.sub(r"\D","",match(r"CNPJ:\s*([\d./-]+)")[1])
    revenue = number(match(r"Regime de Competência\s+("+NUM+r")")[1])
    rbt = number(match(r"ao período de apuração \(RBT12\)\s+("+NUM+r")")[1])
    due = number(match(r"Simples Nacional a recolher:\s*("+NUM+r")")[1])
    if not 1 <= int(period[1]) <= 12 or len(cnpj)!=14:
        raise ValueError("Identificação inválida")
    def blocked(reason):
        if not preview:
            raise ValueError(reason)
        annexes = sorted(set(re.findall(r'(?i)\bAnexo:\s*Anexo\s+(I{1,3}|IV|V)\s*-',text)))
        return dict(cnpj=cnpj,month=int(period[1]),year=int(period[2]),revenue=revenue,
                    rbt12=rbt,due=due,calculation=None,block_reason=reason,
                    annex_hint=' / '.join(annexes) or 'Não aplicável')
    start = match(r"Início das atividades:\s*(\d{2})/(\d{2})/(\d{4})")
    if revenue != 0 and (int(period[2])-int(start[3]))*12+int(period[1])-int(start[2]) < 12:
        return blocked("Início de atividade exige cálculo proporcional")
    for label in ("Outros Acréscimos","Outras Deduções","Valor Diferido","Valor Fixo ICMS","Valor Fixo ISS"):
        if number(match(label+r":\s*("+NUM+r")")[1]) != 0:
            return blocked("Ajustes fora do escopo")
    if not 1 <= int(period[1]) <= 12 or len(cnpj)!=14:
        raise ValueError("Identificação inválida")
    for label,expected in ((r"Regime de Competência",revenue),(r"ao período de apuração \(RBT12\)",rbt)):
        values=match(label+r"\s+("+NUM+r")\s+("+NUM+r")\s+("+NUM+r")")
        if number(values[2])!=0 or number(values[3])!=expected:
            return blocked("Mercado externo ou total divergente")
    from exercises import EXERCISES, rules_for
    year = int(period[2])
    if preview and year in EXERCISES and not EXERCISES[year].rules:
        return dict(cnpj=cnpj,month=int(period[1]),year=year,revenue=revenue,
                    rbt12=rbt,due=due,calculation=None)
    rules_for(year)
    if revenue == 0 and due == 0 and not re.search(r"\bAnexo:",text,re.I):
        from das_tax import TAXES
        zero=dict.fromkeys(TAXES,Decimal("0.00"))
        result=dict(band=None,effective=None,amounts=zero.copy(),total=Decimal("0.00"),reported=zero.copy(),differences=zero.copy())
        return dict(cnpj=cnpj,month=int(period[1]),year=int(period[2]),revenue=revenue,rbt12=rbt,due=due,calculation=result)
    from das_tax import TAXES
    sections=re.split(r'(?i)\bAnexo:\s*',text)[1:]
    if not sections:
        raise ValueError("Segregação não localizada")
    from das_tax import COMMERCE_TAXES, calculate_commerce
    commerce=all(re.match(r'Anexo I\s*-',section,re.I) for section in sections)
    annex_v = simulation and all(re.match(r'Anexo V\s*-', section, re.I) for section in sections)
    if commerce:TAXES=COMMERCE_TAXES
    amounts=dict.fromkeys(TAXES,Decimal("0.00"))
    reported=amounts.copy()
    retained=Decimal("0.00")
    segregated=Decimal("0.00")
    segments = []
    factors=set()
    factor_r=False
    for section in sections:
        if not commerce and not annex_v and not re.match(r'Anexo III\s*-',section,re.I):
            return blocked("Anexo fora do escopo")
        tables=re.split(r'(?i)\bTabela:\s*',section)[1:]
        if not tables:
            raise ValueError("Tabela não localizada")
        for block in tables:
            heading=block.split('Receita Tributada Total:',1)[0]
            if commerce:
                # Only explicit normal domestic resale accepted until real ST/monophase layouts are validated.
                if not re.search(r'Sem substituição tributária',heading,re.I) or re.search(r'mercado externo|exportação|isenção|redução|antecipação|imunidade',heading,re.I):
                    return blocked("Comércio: segregação especial exige revisão manual")
                if re.search(r'monofásic',heading,re.I) and not re.search(r'sem[^.;\n]*monofásic',heading,re.I):
                    return blocked("Comércio: monofásico exige revisão manual")
                ret=False
            else:
                if not re.match(r'Tabela\s+\d+\s*-\s*(?:Não sujeitos|Sujeitos) ao fator "r"\s*-\s*',heading,re.I):
                    return blocked("Segregação fora do escopo")
                factors.add(bool(re.search(r'-\s*Sujeitos ao fator',heading,re.I)))
                factor_r=any(factors)
                no_ret=bool(re.search(r'Sem retenção ou substituição tributária,\s*com ISS devido ao próprio Município',heading,re.I))
                ret=bool(re.search(r'\bCom retenção ou substituição tributária (?:de|do) ISS\b|\bCom retenção (?:de|do) ISS\b',heading,re.I))
                if no_ret==ret:
                    return blocked("Modalidade de ISS fora do escopo")
            base=re.search(r'Receita Tributada Total:\s*('+NUM+r')',block,re.I)
            partitions=list(re.finditer(r'(?m)^[ \t]*Valor:[ \t]+'+r'\s+'.join(['('+NUM+')']*6),block))
            vals=partitions[0] if len(partitions)==1 else None
            if not base or not vals or len(re.findall(r'Receita Tributada Total:',block,re.I))!=1:
                raise ValueError("Partilha da segregação ausente ou ambígua")
            amount=number(base[1]); segregated+=amount
            if simulation:
                segments.append(dict(revenue=int(amount*100), retained=ret, factor=not commerce and bool(re.search(r'-\s*Sujeitos ao fator',heading,re.I))))
            if ret:retained+=amount
            if annex_v and not segments[-1]['factor']:
                return blocked('Anexo V sem indicação de Fator R')
            result=calculate_commerce(amount,rbt,int(period[2])) if commerce else calculate(amount,rbt,int(period[2]),iss_retained=ret)
            if annex_v:
                from das_simulation import calculate_v
                result = calculate_v(amount, rbt, ret)
            for name,value in zip(TAXES,vals.groups()):
                reported[name]+=number(value)
                amounts[name]+=result['amounts'][name]
    if segregated!=revenue:
        raise ValueError("Receita segregada divergente")
    result.update(amounts=amounts,total=sum(amounts.values()),reported=reported,differences={k:amounts[k]-reported[k] for k in TAXES},factor_r=factor_r,mixed=len(factors)>1,retained_revenue=retained,annex='I' if commerce else 'V' if annex_v else 'III')
    if simulation:
        result['segments'] = segments
    if sum(reported.values())!=due:
        raise ValueError("Partilha não corresponde ao DAS informado")
    return dict(cnpj=cnpj,month=int(period[1]),year=int(period[2]),revenue=revenue,rbt12=rbt,due=due,calculation=result)

def read_pdf(path, *, preview=False, simulation=False):
    import pdfplumber
    try:
        with pdfplumber.open(path) as reader:
            return parse(main_report_pages([page.extract_text() or '' for page in reader.pages]),preview=preview,simulation=simulation)
    except Exception as first:
        from pypdf import PdfReader
        try:
            reader=PdfReader(path)
            return parse(main_report_pages([page.extract_text(extraction_mode='layout') or '' for page in reader.pages]),preview=preview,simulation=simulation)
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

