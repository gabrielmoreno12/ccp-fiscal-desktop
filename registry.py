import re
import json
from bridge_control import write
from pathlib import Path
from core import valid_cnpj

def entry(code, alias, cnpj='', manual_sn=''):
    code=code.strip()
    alias=alias.strip()
    cnpj=re.sub(r'[./\s-]','',cnpj)
    if not re.fullmatch(r'[0-9]{1,12}',code) or not alias or len(alias)>100 or re.search(r'[<>:"/\\|?*\x00-\x1f]',alias) or alias.endswith('.'):
        raise ValueError('Código ou apelido inválido para pasta Windows')
    if cnpj and not valid_cnpj(cnpj):
        raise ValueError('CNPJ inválido')
    if int(code)==0:raise ValueError('Código deve ser positivo')
    result=dict(code=str(int(code)),alias=alias,cnpj=cnpj)
    if manual_sn:
        if manual_sn!='sim' or not cnpj:raise ValueError('Vincule o CNPJ para usar o faturamento manual.')
        result['manual_sn']='sim'
    return result

def validate(rows):
    codes=set(); ids=set(); normalized=[]
    for row in rows:
        e=entry(**row)
        k=int(e['code'])
        if k in codes or (e['cnpj'] and e['cnpj'] in ids):
            raise ValueError('Código ou CNPJ duplicado')
        normalized.append(e)
        codes.add(k)
        if e['cnpj']:ids.add(e['cnpj'])
    return normalized

def parse_bulk(raw):
    rows=[]
    for line in raw.splitlines():
        if not line.strip():continue
        code,sep,alias=line.partition('-')
        if not sep:raise ValueError('Use código-apelido em cada linha')
        alias,sep,cnpj=alias.partition(';')
        rows.append(entry(code,alias,cnpj))
    return validate(rows)

def load(path):
    return validate(json.loads(path.read_text(encoding='utf-8'))) if path.exists() else []

def save(path,rows):
    rows=validate(rows)
    write(path,rows,indent=2)

def folder_map(rows):
    return {r['cnpj']:r['code']+'-'+r['alias'] for r in validate(rows) if r['cnpj']}

def target(destination,cnpj,folders):
    if not destination:raise ValueError('Configure a pasta de destino')
    if cnpj not in folders:raise ValueError('Vincule o CNPJ no Cadastro de Empresas')
    name=folders[cnpj]
    code,_,alias=name.partition('-')
    e=entry(code,alias,cnpj)
    path=Path(destination)/(e['code']+'-'+e['alias'])
    if path.is_symlink():raise ValueError('Pasta de empresa não pode ser link')
    return path


def merge_bulk(rows,incoming):
    result={int(r['code']):dict(r) for r in rows}
    added=updated=0
    for r in incoming:
        k=int(r['code'])
        if k not in result:
            result[k]=r; added+=1
        elif r['cnpj']:
            old=result[k]
            if old['cnpj'] and old['cnpj']!=r['cnpj']:
                raise ValueError('CNPJ divergente no código '+r['code'])
            if not old['cnpj']:
                old['cnpj']=r['cnpj']; updated+=1
    return validate(list(result.values())),added,updated
