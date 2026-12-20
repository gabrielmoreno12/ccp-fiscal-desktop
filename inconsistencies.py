"""Local review only. Suggestions never modify the registry or queue."""
from collections import defaultdict
from dataclasses import dataclass
import re

from fiscal_stats import normalized
from closing_month import build_row


@dataclass(frozen=True)
class Finding:
    priority: str
    category: str
    name: str
    cnpj: str
    reason: str
    page: int
    original: dict | None = None


def name_key(name):
    return ' '.join(normalized(name).split())


def matches(query, text, cnpj):
    term = normalized(query.strip())
    digits = re.sub(r'[./\s-]', '', term)
    return term in normalized(text) or (digits.isdigit() and digits in cnpj)


def suggested_alias(row):
    name = row['name'].strip()
    month, year = row['period'].split('/')
    # Only remove the actual report period, never an arbitrary numeric suffix.
    clean = re.sub(rf'[ _]+{month}[-_](?:{year}|{year[-2:]})$', '', name).strip()
    return clean or name


def collect(entries, rows, attempts, active):
    findings = []
    known = {e['cnpj'] for e in entries if e['cnpj']}
    aliases = defaultdict(list)
    candidates = defaultdict(list)
    for e in entries:
        aliases[name_key(e['alias'])].append(e)
    for cnpj, r in rows.items():
        if cnpj not in known:
            candidates[name_key(suggested_alias(r))].append(cnpj)
    suggested = set()
    for e in entries:
        key = name_key(e['alias'])
        title = e['code'] + ' · ' + e['alias']
        if len(aliases[key]) > 1:
            findings.append(Finding('Média','Cadastro',title,e['cnpj'],'Apelido repetido em outros códigos',5,e))
        if not e['cnpj']:
            unique = len(aliases[key]) == len(candidates[key]) == 1
            target = candidates[key][0] if unique else ''
            if target:
                suggested.add(target)
            reason = 'CNPJ sugerido pelo nome • confirme o vínculo' if target else 'Cadastro sem CNPJ'
            findings.append(Finding('Média','Cadastro',title,target,reason,5,e))

    for cnpj, r in rows.items():
        def add(priority, category, reason, page):
            findings.append(Finding(priority,category,r['name'],cnpj,reason,page))
        if cnpj not in known and cnpj not in suggested:
            findings.append(Finding('Média','Cadastro',suggested_alias(r),cnpj,'CNPJ sem cadastro local',5))
        detail = build_row(r, attempts.get(cnpj), active)
        action = detail[-1]
        status = r.get('status')
        if status in ('Divergência','Bloqueado'):
            reason = 'Conferência bloqueada' if status == 'Bloqueado' else 'Divergência na conferência'
            if r.get('diff'):
                reason += ' • Δ DAS ' + format(r['diff'], ',.2f').translate(str.maketrans(',.','.,'))
            add('Alta','Apuração',reason,6)
        if action in ('Verificar tentativa no e-CAC','Na fila de retomada'):
            add('Alta' if action.startswith('Verificar') else 'Média','Lotes',action,9)
        if action == 'Em processamento':
            continue
        if r.get('paths'):
            for title, state in zip(('Recibo PGDAS-D','Guia DAS'), detail[5:7]):
                if state != 'OK':
                    add('Alta','Documentos',title + (' sem registro' if state == '—' else ' ausente ou inválido'),10)
            if r.get('das') is not None and r.get('package_das') != r['das']:
                add('Alta','Documentos','Conferir valor do pacote com o DAS atual',10)
        if action in ('Consultar NFS-e','Importar SN','Revisar pendência','Exercício em prévia'):
            add('Média','Apuração',action,13)
    return sorted(findings, key=lambda f: (f.priority,name_key(f.name),f.category))
