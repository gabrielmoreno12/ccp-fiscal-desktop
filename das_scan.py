import re, unicodedata
from pathlib import Path

def candidate(path,year,month):
    name=unicodedata.normalize('NFKD',path.stem)
    name=''.join(c for c in name if not unicodedata.combining(c)).upper()
    if path.suffix.lower()!='.pdf' or not re.match(r'^RELATORIO[\s_-]+SN(?:\b|_)',name):return False
    return bool(re.search(r'(?<!\d)'+(f'0?{month}' if month<10 else str(month))+r'[-_. ](?:'+str(year)+'|'+str(year%100).zfill(2)+r')(?!\d)',name))

def discover(root,folders,period,control):
    selected=[]; issues=[]
    for cnpj,name in folders.items():
        control.checkpoint()
        company=Path(root)/name
        if not company.is_dir() or company.is_symlink():
            issues.append(name+': pasta não encontrada');continue
        matches=[]
        for p in company.rglob('*'):
            control.checkpoint()
            if p.is_file() and not p.is_symlink() and candidate(p,*period):matches.append(p)
        if len(matches)==1:selected.append((matches[0],cnpj))
        elif not matches:issues.append(name+': Relatório SN da competência não encontrado')
        else:issues.append(name+': múltiplos Relatórios SN da competência — revisão manual')
    if not folders:issues.append('Nenhuma empresa com CNPJ vinculado no cadastro.')
    return selected,issues
