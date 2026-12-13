import re
from pathlib import Path
from safety import atomic_document
from registry import target

def export_xml(rows, destination, cnpj, period, company='', *, folders=None):
    if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',cnpj) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',period):
        raise ValueError('Empresa ou competência inválida')
    if not destination: raise ValueError('Pasta de destino não configurada')
    year,month=period.split('-')
    root=target(destination,cnpj,folders or {})
    count=0
    for row,status in rows:
        if status!='Recebida':continue
        direction,key=row[:2]
        if direction not in ('Entradas','Saídas') or not re.fullmatch(r'[0-9]{44}',key):
            raise ValueError('Documento sem chave válida')
        folder=root
        folder.mkdir(parents=True,exist_ok=True)
        atomic_document(folder/(key+'.xml'),row[7])
        count+=1
    return count
