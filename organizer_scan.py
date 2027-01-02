"""Conferência mensal de documentos do cadastro CCP, sem alterar arquivos."""
import os
import re
import stat
import unicodedata
from collections import defaultdict
from pathlib import Path
from decimal import Decimal


def normalizar(texto):
    texto = unicodedata.normalize('NFKD', texto.upper())
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r'[^A-Z0-9]+', ' ', texto).strip()


def redirecionado(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def verificar_pasta(pasta):
    info = pasta.lstat()
    if redirecionado(info) or not stat.S_ISDIR(info.st_mode):
        raise ValueError(f'Pasta inválida ou redirecionada: {pasta}')


def nomes_equivalentes(a, b):
    def variantes(s):
        return {normalizar(s), normalizar(re.sub(r'\([^)]*\)', '', s))}
    return bool((variantes(a) & variantes(b)) - {''})


def localizar_empresas(raiz):
    verificar_pasta(raiz)
    pastas = defaultdict(list)
    avisos = []
    for p in raiz.iterdir():
        m = re.fullmatch(r'(\d+)\s*[-–—]\s*(.+)', p.name)
        if not m:
            continue
        try:
            verificar_pasta(p)
        except (OSError, ValueError) as e:
            avisos.append(str(e))
            continue
        pastas[int(m[1])].append((p, m[2]))
    return pastas, avisos


def pasta_empresa(empresa, pastas, compartilhados):
    codigo = empresa['codigo']
    candidatas = pastas.get(codigo, [])
    exatas = [p for p, nome in candidatas if nomes_equivalentes(empresa['nome'], nome)]
    if len(exatas) == 1:
        return exatas[0], ''
    if len(exatas) > 1 or len(candidatas) > 1:
        return None, 'Mais de uma pasta corresponde ao código; confira os nomes.'
    if len(candidatas) == 1:
        if codigo in compartilhados:
            return None, 'Código compartilhado com outra carteira e nome divergente.'
        return candidatas[0][0], f'Pasta localizada pelo código: {candidatas[0][0].name}'
    return None, 'Pasta da empresa não localizada.'


def pastas_competencia(empresa, competencia):
    mes, ano = competencia.split('-')
    nomes = {competencia, f'{mes}-{ano[-2:]}'}
    encontradas, avisos = [], []
    # Padrão oficial: Empresa / AAAA / MM-AAAA. Aceita também MM-AA
    # e a pasta de competência diretamente abaixo da empresa.
    try:
        verificar_pasta(empresa)
        bases = [empresa]
        try:
            verificar_pasta(empresa / ano)
            bases.append(empresa / ano)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            avisos.append(str(e))
        for base in bases:
            for nome in sorted(nomes):
                pasta = base / nome
                try:
                    verificar_pasta(pasta)
                    encontradas.append(pasta)
                except FileNotFoundError:
                    pass
                except (OSError, ValueError) as e:
                    avisos.append(str(e))
    except (OSError, ValueError) as e:
        avisos.append(str(e))
    return encontradas, avisos


def listar_arquivos(pastas):
    arquivos, avisos = [], []
    for raiz in pastas:
        for atual, dirs, files in os.walk(raiz, topdown=True,
                                         onerror=lambda e: avisos.append(str(e)),
                                         followlinks=False):
            pasta = Path(atual)
            for nome in dirs[:]:
                try:
                    verificar_pasta(pasta / nome)
                except (OSError, ValueError) as e:
                    dirs.remove(nome)
                    avisos.append(str(e))
            for nome in files:
                p = pasta / nome
                try:
                    info = p.lstat()
                    if stat.S_ISREG(info.st_mode) and not redirecionado(info):
                        if info.st_size:
                            arquivos.append(p)
                        else:
                            avisos.append(f'Arquivo vazio ignorado: {p}')
                except OSError as e:
                    avisos.append(str(e))
    return sorted(set(arquivos), key=lambda p: str(p).casefold()), avisos


def classificar(arquivo, empresa, competencia):
    """Reconhece os nomes dos documentos; não atesta seu conteúdo fiscal."""
    ext = arquivo.suffix.lower()
    n = normalizar(re.sub(r'(?i)(recibo)(dctfweb|pgdasd?)', r'\1 \2', arquivo.stem))
    if ext not in {'.pdf', '.txt', '.zip', '.xml', '.rec'}:
        return set()
    # Nome oficial do relatório exportado pelo Domínio.
    m = re.fullmatch(r'SIMPLES NACIONAL (\d+) (\d{2})(\d{4})', n)
    if m:
        if ext == '.pdf' and int(m[1]) == empresa['codigo'] and f'{m[2]}-{m[3]}' == competencia:
            return {'RELATORIO SN'}
        return set()
    # Nomes dos PDFs CCP terminam frequentemente em MM-AA ou MM-AAAA.
    # Um mês explícito diferente no final não deve ser aproveitado.
    m = re.search(r'(?<!\d)(0[1-9]|1[0-2])[-_ ](20\d{2}|\d{2})(?:\s*\(\d+\))?$', arquivo.stem)
    if m:
        ano = m[2] if len(m[2]) == 4 else '20' + m[2]
        if f'{m[1]}-{ano}' != competencia:
            return set()
    resultado = set()
    if ext == '.pdf':
        if re.search(r'\bRELATORIO (?:DO )?(?:SN|SIMPLES NACIONAL)\b', n):
            resultado.add('RELATORIO SN')
        if re.search(r'\bRECIBO\b', n) and re.search(r'\bPGDAS(?: ?D)?\b', n):
            resultado.add('RECIBO PGDAS')
        if re.search(r'^(?:GUIA (?:DO )?DAS|DAS\b|PGDAS(?: ?D)? DAS\b|DOCUMENTO DE ARRECADACAO DO SIMPLES NACIONAL\b)', n):
            if not re.search(r'\b(?:RECIBO|RELATORIO)\b', n):
                resultado.add('GUIA DAS')
        if (re.search(r'\bREINF\b', n) and re.search(r'\b(?:RELATORIO|FECHAMENTO)\b', n)) or re.search(r'\bRELATORIO (?:DO )?FECHAMENTO\b', n):
            resultado.add('RELATORIO REINF')
        if re.search(r'\bRECIBO\b', n) and re.search(r'\bDCTF ?WEB\b', n):
            resultado.update(('RECIBO DCTFWEB', 'RECIBO DCTFWEB MIT'))
        elif re.search(r'\bRECIBO\b', n) and re.search(r'\bMIT\b', n):
            resultado.add('RECIBO DCTFWEB MIT')
        if re.search(r'\bPIS\b', n) and re.search(r'\bCOFINS\b', n):
            if re.search(r'\bRELATORIO\b', n):
                resultado.add('RELATORIO PIS COFINS')
            if re.search(r'\bDARF\b', n):
                resultado.add('DARF PIS COFINS')
        if re.search(r'\bCSLL\b', n) and re.search(r'\bIRPJ\b', n):
            if re.search(r'\bRELATORIO\b', n):
                resultado.add('RELATORIO CSLL IRPJ')
            if re.search(r'\bDARF\b', n):
                resultado.add('DARF CSLL IRPJ')
        if re.search(r'\b(?:ISS|ISSQN)\b', n):
            for tipo in ('GUIA', 'RELATORIO', 'RECIBO'):
                if re.search(r'\b' + tipo + r'\b', n):
                    resultado.add(tipo + ' ISS')
    if re.search(r'\bSINTEGRA\b', n):
        resultado.add('SINTEGRA')
    if re.search(r'\b(?:EFD|SPED) ?(?:CONTR(?:IBUICOES|IBUICAO)?|PIS COFINS)\b', n):
        resultado.add('EFD CONTR')
    if re.search(r'\bDIRBI\b', n):
        resultado.add('DIRBI')
    if re.search(r'\bGISS(?:ONLINE)?\b', n):
        resultado.add('GISS')
    return resultado


def status_documentos(empresa, arquivos, competencia, incompleto=False):
    mes, ano = competencia.split('-')
    por_tipo = defaultdict(list)
    for arquivo in arquivos:
        for tipo in classificar(arquivo, empresa, competencia):
            por_tipo[tipo].append(arquivo)
    simples = any(normalizar(doc['nome']) == 'GUIA DAS' for doc in empresa['documentos'])
    movimento = apurar_movimento(por_tipo.get('RELATORIO SN', []), empresa, competencia) if simples else ('nao_aplicavel', None, '')
    resultados = []
    for doc in empresa['documentos']:
        nome = doc['nome']
        encontrados = por_tipo.get(normalizar(nome), [])
        nota = ''
        if 'sem_mov' in doc:
            data = doc['sem_mov']
            if data in (competencia, f'{mes}-{ano[-2:]}'):
                nota = f'SEM MOV {data} (Word)'
            elif not data:
                nota = 'SEM MOV (Word sem competência)'
            elif doc['trimestral'] and data in (f'{(int(mes)-1)//3+1}TRI-{ano[-2:]}', f'{(int(mes)-1)//3+1}TRI-{ano}'):
                nota = f'SEM MOV {data} (Word)'
        if normalizar(nome) == 'GUIA DAS' and movimento[0] == 'com_movimento' and nota:
            nota = 'RPA POSITIVA — anotação SEM MOV do Word não aplicada'
        if encontrados:
            status = 'presente'
        elif normalizar(nome) == 'GUIA DAS' and movimento[0] == 'sem_movimento' and not incompleto:
            status = 'dispensado'
            nota = 'SEM MOVIMENTO — RPA R$ 0,00 (Relatório SN)'
        elif normalizar(nome) == 'GUIA DAS' and por_tipo.get('RELATORIO SN') and movimento[0] == 'indeterminado':
            status = 'incerto'
            nota = 'RPA NÃO VERIFICADA — GUIA NÃO LOCALIZADA'
        elif doc['trimestral'] and int(mes) not in (3, 6, 9, 12):
            status = 'trimestral'
        elif incompleto:
            status = 'incerto'
        else:
            status = 'ausente'
        resultados.append((nome, status, nota, encontrados))
    return resultados, movimento


def conferencias(raiz, competencia, cadastro, control):
    if not re.fullmatch(r'(0[1-9]|1[0-2])-\d{4}', competencia):
        raise ValueError('Competência inválida. Use MM-AAAA.')
    pastas, avisos = localizar_empresas(raiz)
    resultados = []
    for empresa in sorted(cadastro['empresas'], key=lambda e: e['codigo']):
        control.checkpoint()
        pasta, aviso = pasta_empresa(empresa, pastas, cadastro['codigos_compartilhados'])
        locais, erros = pastas_competencia(pasta, competencia) if pasta else ([], [])
        arquivos, erros_arquivos = listar_arquivos(locais)
        erros.extend(erros_arquivos)
        if len(locais) > 1:
            erros.append('Mais de uma pasta da competência encontrada; documentos reunidos.')
        mensagem = aviso
        if pasta and not locais:
            mensagem = (mensagem + ' | ' if mensagem else '') + 'Pasta da competência não localizada.'
        documentos, movimento = status_documentos(
            empresa, arquivos, competencia, incompleto=bool(erros or not locais)
        )
        resultados.append((empresa, mensagem, erros, documentos, movimento))
    return resultados, avisos


DINHEIRO = re.compile(r'(?<![\d.,-])-?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}(?![\d.,])')


def sem_acentos(texto):
    return ''.join(c for c in unicodedata.normalize('NFKD', texto) if not unicodedata.combining(c))


def ler_rpa_texto(texto, empresa, competencia):
    texto = sem_acentos(texto).upper()
    # A identificação vem do cabeçalho, antes da tabela e dos estabelecimentos.
    cabecalho = re.split(r'TOTAL DE RECEITAS BRUTAS', texto, maxsplit=1)[0]
    cnpj = re.search(r'^\s*CNPJ\s*:\s*([\d./-]+)', cabecalho, re.M)
    if not cnpj or re.sub(r'\D', '', cnpj[1]) != empresa['cnpj']:
        raise ValueError('CNPJ do relatório não corresponde à empresa.')
    periodo = re.search(r'^\s*(?:PERIODO|COMPETENCIA)\s*:\s*(\d{2})[/-](\d{4})(?!\d)', cabecalho, re.M)
    if not periodo or f'{periodo[1]}-{periodo[2]}' != competencia:
        raise ValueError('Competência do relatório não corresponde à conferência.')
    if 'SIMPLES NACIONAL' not in cabecalho or 'TOTAL DE RECEITAS BRUTAS' not in texto:
        raise ValueError('Formato de relatório SN não reconhecido.')
    # Somente a seção RPA: não aceitar zeros do RBT12, RBA, alíquota, DAS etc.
    inicio = re.search(r'RECEITA BRUTA DO PERIODO DE APURACAO\s*\(RPA\)', texto)
    if not inicio:
        raise ValueError('Campo RPA não localizado.')
    trecho = texto[inicio.end():]
    fim = re.search(r'RECEITA BRUTA ACUMULADA', trecho)
    if not fim:
        raise ValueError('Final da seção RPA não localizado.')
    bloco = trecho[:fim.start()]
    valores = DINHEIRO.findall(bloco)
    # O relatório apresenta três colunas: mercado interno, externo e total.
    # Aceitar mais de uma linha (competência/caixa) apenas se cada linha fechar.
    if not valores or len(valores) % 3:
        raise ValueError('Colunas da RPA incompletas ou ambíguas.')
    # Não confiar em zeros se houver números não reconhecidos na seção.
    restante = DINHEIRO.sub('', bloco)
    if re.search(r'\d', restante):
        raise ValueError('Há números não reconhecidos na seção RPA.')
    totais = []
    for i in range(0, len(valores), 3):
        a, b, total = [Decimal(v.replace('.', '').replace(',', '.')) for v in valores[i:i+3]]
        if min(a, b, total) < 0 or a + b != total:
            raise ValueError('Colunas da RPA inconsistentes.')
        totais.append(total)
    # Caso existam competência e caixa, basta uma delas ter receita para exigir guia.
    return max(totais)


def ler_rpa_pdf(arquivo, empresa, competencia):
    from pypdf import PdfReader
    with arquivo.open('rb') as f:
        pdf = PdfReader(f)
        if pdf.is_encrypted:
            raise ValueError('PDF protegido.')
        if not pdf.pages:
            raise ValueError('PDF sem páginas.')
        texto = pdf.pages[0].extract_text(extraction_mode='layout')
    if not texto.strip():
        raise ValueError('PDF sem texto extraível.')
    return ler_rpa_texto(texto, empresa, competencia)


def apurar_movimento(relatorios, empresa, competencia):
    if not relatorios:
        return 'indeterminado', None, 'Relatório SN não localizado.'
    valores, falhas = [], []
    for arquivo in relatorios:
        try:
            valores.append(ler_rpa_pdf(arquivo, empresa, competencia))
        except Exception as e:
            falhas.append(f'{arquivo.name}: {type(e).__name__}: {e}')
    if falhas:
        return 'indeterminado', None, ' | '.join(falhas)
    if len(set(valores)) != 1:
        return 'indeterminado', None, 'Relatórios SN com valores de RPA divergentes.'
    valor = valores[0]
    return ('sem_movimento' if valor == 0 else 'com_movimento'), valor, ''
