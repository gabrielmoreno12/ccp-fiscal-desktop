import re, unicodedata
from pathlib import Path

def candidate(path,year,month):
    name=unicodedata.normalize('NFKD',path.stem)
    name=''.join(c for c in name if not unicodedata.combining(c)).upper()
    if path.suffix.lower()!='.pdf' or not re.match(r'^RELATORIO[\s_-]+SN(?:\b|_)',name):return False
    return bool(re.search(r'(?<!\d)'+(f'0?{month}' if month<10 else str(month))+r'[-_. ](?:'+str(year)+'|'+str(year%100).zfill(2)+r')(?!\d)',name))

def company_code(name):
    m=re.match(r'^\s*(\d+)\s*[-–—]',name)
    return int(m[1]) if m else None

def is_sn(path):
    name=unicodedata.normalize('NFKD',path.stem)
    name=''.join(c for c in name if not unicodedata.combining(c)).upper()
    return path.suffix.lower()=='.pdf' and bool(re.match(r'^RELATORIO[\s_-]+SN(?:\b|_)',name))

def discover(root,folders,period,control):
    selected=[]; issues=[]
    year,month=period
    index={}
    for p in Path(root).iterdir():
        control.checkpoint()
        code=company_code(p.name)
        if code is not None and p.is_dir() and not p.is_symlink():
            index.setdefault(code,[]).append(p)
    for cnpj,name in folders.items():
        control.checkpoint()
        companies=index.get(company_code(name),[])
        if len(companies)!=1:
            issues.append(name+(': pasta não encontrada pelo código' if not companies else ': código com múltiplas pastas — revisão manual'));continue
        annual=companies[0]/str(year)
        monthly=annual/f'{month:02d}-{year%100:02d}'
        if not annual.is_dir() or annual.is_symlink() or not monthly.is_dir() or monthly.is_symlink():
            issues.append(name+': pasta da competência não encontrada ('+str(year)+'/'+monthly.name+')');continue
        matches=[]
        for p in monthly.iterdir():
            control.checkpoint()
            if p.is_file() and not p.is_symlink() and is_sn(p):matches.append(p)
        if len(matches)==1:selected.append((matches[0],cnpj))
        elif not matches:issues.append(name+': Relatório SN da competência não encontrado')
        else:issues.append(name+': múltiplos Relatórios SN da competência — revisão manual')
    if not folders:issues.append('Nenhuma empresa com CNPJ vinculado no cadastro.')
    return selected,issues
