"""Resolve public company names independently of fiscal authentication."""
import os, sqlite3, re
from pathlib import Path
from contextlib import closing
import requests

PROVIDERS=(('BrasilAPI','https://brasilapi.com.br/api/cnpj/v1/','razao_social'),('CNPJ.ws','https://publica.cnpj.ws/cnpj/','razao_social'))

def public_name(cnpj, log, checkpoint):
    for attempt in range(2):
        for label,url,field in PROVIDERS:
            checkpoint()
            try:
                r=requests.get(url+cnpj,timeout=(3,5),allow_redirects=False)
                log(f'Cadastro {label}: HTTP {r.status_code}')
                if r.status_code!=200: continue
                data=r.json()
                if label=='CNPJ.ws':
                    est=data.get('estabelecimento') or {}
                    returned=est.get('cnpj') or ''.join(str(est.get(k) or '') for k in ('cnpj_raiz','cnpj_ordem','cnpj_digito_verificador'))
                else: returned=data.get('cnpj')
                name=data.get(field)
                if re.sub(r'\D','',str(returned or ''))==cnpj and isinstance(name,str) and name.strip():
                    return name.strip()
                log(f'Cadastro {label}: resposta sem identificação compatível.')
            except (requests.RequestException,ValueError,AttributeError,TypeError) as exc:
                log(f'Cadastro {label}: {type(exc).__name__}')
        # Do not immediately retry rate-limited providers; next consultation can retry.
        break
    return ''

def resolve(cnpj, env, historical_name, log, checkpoint=lambda:None):
    if not re.fullmatch(r'\d{14}',cnpj): return ''
    name=(historical_name or '').strip()
    base=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'CCP-NFSe'
    def connect():
        base.mkdir(parents=True,exist_ok=True)
        db=sqlite3.connect(base/'empresas.sqlite3',timeout=3)
        db.execute('CREATE TABLE IF NOT EXISTS companies (env TEXT, cnpj TEXT, name TEXT, PRIMARY KEY(env,cnpj))')
        return db
    if not name:
        try:
            with closing(connect()) as db:
                row=db.execute('SELECT name FROM companies WHERE env=? AND cnpj=?',(env,cnpj)).fetchone()
                if row and row[0].strip(): return row[0]
        except (OSError,sqlite3.Error): log('Cadastro: cache local indisponível.')
        if env=='Produção': name=public_name(cnpj,log,checkpoint)
    checkpoint()
    if name:
        try:
            with closing(connect()) as db:
                db.execute('INSERT OR REPLACE INTO companies VALUES (?,?,?)',(env,cnpj,name));db.commit()
        except (OSError,sqlite3.Error): log('Cadastro: não foi possível salvar o nome localmente.')
    else: log('Cadastro: razão social indisponível; nova consulta poderá tentar novamente.')
    return name
