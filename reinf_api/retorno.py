"""Parse asynchronous lote responses without logging fiscal XML."""
import re

from lxml import etree

from reinf_api.schema import parse_xml, validate_lote_retorno, validate_recibo_retorno

NS = {'r': 'http://www.reinf.esocial.gov.br/schemas/retornoLoteEventosAssincrono/v1_00_00'}
NS_RECIBO = {'r': 'http://www.reinf.esocial.gov.br/schemas/retornoRecibosChaveEvento/v1_05_01'}
OCORRENCIA_DESC_LIMIT = 500
# Recibo oficial observado: grupos alfanuméricos separados por hífen
# (ex.: 10000-03-1000-2612-10000). Vazio ou só espaços não vale.
RECIBO_OK = re.compile(r'^[0-9A-Za-z]+(?:-[0-9A-Za-z]+){2,}$')


def recibo_valido(value):
    text = str(value or '').strip()
    return bool(text) and bool(RECIBO_OK.fullmatch(text))


def _text(node, path):
    found = node.find(path, NS)
    return (found.text or '').strip() if found is not None and found.text else ''


def parse_retorno(xml_bytes, validate=True):
    if validate:
        root = validate_lote_retorno(xml_bytes)
    else:
        root = parse_xml(xml_bytes)
    lote = root.find('r:retornoLoteEventosAssincrono', NS)
    if lote is None:
        raise ValueError('Retorno de lote sem estrutura esperada')
    status = lote.find('r:status', NS)
    cd = int(_text(status, 'r:cdResposta') or '0')
    desc = _text(status, 'r:descResposta')
    protocolo = _text(lote, 'r:dadosRecepcaoLote/r:protocoloEnvio')
    eventos = []
    for evento in lote.findall('r:retornoEventos/r:evento', NS):
        inner = evento.find('r:retornoEvento', NS)
        receipt = ''
        error = ''
        event_status = 'processing'
        if inner is not None and len(inner):
            payload = inner[0]
            # R-9001/evtTotal e R-9011: o recibo oficial é infoRecEv/nrRecArqBase.
            # O XSD do evento admite cdRetorno 0|1|2. Homologação e o fluxo de
            # sucesso usam 0 = sucesso e 1 = erro. Não há fallback para nrRecibo.
            receipt = (_find_local(payload, 'nrRecArqBase') or '').strip()
            cd_evt = _find_local(payload, 'cdRetorno')
            desc_evt = _find_local(payload, 'descRetorno') or _find_local(payload, 'descResposta')
            ocorrencias = _format_ocorrencias(_ocorrencias(payload))
            if cd_evt == '1':
                event_status = 'rejected'
                error = ocorrencias or desc_evt or 'ocorrencia 1'
            elif cd_evt == '0' and recibo_valido(receipt):
                event_status = 'accepted'
            elif cd_evt == '0' or not cd_evt or not str(cd_evt).isdigit() or cd_evt not in ('0', '1'):
                # Sem código, código desconhecido, ou sucesso sem recibo válido:
                # não confirma. Recibo sozinho também não basta.
                event_status = 'uncertain'
                error = ocorrencias or desc_evt or 'retorno sem confirmação conclusiva'
            elif cd in (3, 7, 8, 9):
                event_status = 'rejected'
                error = ocorrencias or desc_evt or desc
        eventos.append({
            'id': evento.get('Id'),
            'receipt': receipt,
            'status': event_status,
            'error': error,
            'duplicate': evento.get('evtDupl') == 'true',
        })
    return {
        'cd': cd,
        'desc': desc,
        'protocolo': protocolo,
        'eventos': eventos,
    }


def _find_local(node, name):
    for child in node.iter():
        if isinstance(child.tag, str) and etree.QName(child).localname == name and child.text:
            return child.text.strip()
    return ''


def _child_text(node, name):
    for child in node:
        if isinstance(child.tag, str) and etree.QName(child).localname == name and child.text:
            return child.text.strip()
    return ''


def _ocorrencias(node):
    """Collect occurrence codes and descriptions. Does not keep fiscal XML."""
    found = []
    for child in node.iter():
        if not isinstance(child.tag, str):
            continue
        local = etree.QName(child).localname
        if local not in ('regOcorrs', 'ocorrencia'):
            continue
        code = _child_text(child, 'codResp') or _child_text(child, 'codigo')
        desc = _child_text(child, 'dscResp') or _child_text(child, 'descricao')
        if code or desc:
            found.append((code, desc))
    return found


def sanitize_ocorrencia_desc(desc):
    text = str(desc or '').replace('<', '').replace('>', '')
    if len(text) > OCORRENCIA_DESC_LIMIT:
        return text[:OCORRENCIA_DESC_LIMIT]
    return text


def _format_ocorrencias(items):
    parts = []
    for code, desc in items:
        desc = sanitize_ocorrencia_desc(desc)
        if code and desc:
            parts.append(code + ' ' + desc)
        elif code or desc:
            parts.append(code or desc)
    return '; '.join(parts)


def parse_recibo_r1000(xml_bytes, validate=True):
    if validate:
        root = validate_recibo_retorno(xml_bytes)
    else:
        root = parse_xml(xml_bytes)
    status = root.find('r:ideStatus', NS_RECIBO)
    cd = int((status.findtext('r:cdRetorno', default='0', namespaces=NS_RECIBO) or '0'))
    desc = (status.findtext('r:descRetorno', default='', namespaces=NS_RECIBO) or '').strip()
    periodos = []
    for evento in root.findall('r:retornoEventos/r:evento', NS_RECIBO):
        ini_valid = (evento.findtext('r:iniValid', default='', namespaces=NS_RECIBO) or '').strip()
        fim_valid = (evento.findtext('r:fimValid', default='', namespaces=NS_RECIBO) or '').strip()
        if ini_valid:
            periodos.append({'iniValid': ini_valid, 'fimValid': fim_valid or None})
    return {'cd': cd, 'desc': desc, 'periodos': periodos}
