"""XSD validation against the official schemas stored in the repository."""
from pathlib import Path
import sys

from lxml import etree

from reinf_api.logging import emit

EVENT_NS = {
    'R-1000': 'http://www.reinf.esocial.gov.br/schemas/evtInfoContribuinte/v2_01_02',
    'R-2099': 'http://www.reinf.esocial.gov.br/schemas/evtFechamento/v2_01_02',
    'R-4010': 'http://www.reinf.esocial.gov.br/schemas/evt4010PagtoBeneficiarioPF/v2_01_02',
    'R-4020': 'http://www.reinf.esocial.gov.br/schemas/evt4020PagtoBeneficiarioPJ/v2_01_02',
}
EVENT_XSD = {
    'R-1000': 'R-1000-evtInfoContribuinte-v2_01_02.xsd',
    'R-2099': 'R-2099-evtFechamento-v2_01_02.xsd',
    'R-4010': 'R-4010-evt4010PagtoBeneficiarioPF-v2_01_02.xsd',
    'R-4020': 'R-4020-evt4020PagtoBeneficiarioPJ-v2_01_02.xsd',
}
LOTE_ENVIO = 'envioLoteEventosAssincrono-v1_00_00.xsd'
LOTE_RETORNO = 'retornoLoteEventosAssincrono-v1_00_00.xsd'
RECIBO_RETORNO = 'retornoRecibosChaveEvento-v1_05_01.xsd'
PARSER = etree.XMLParser(resolve_entities=False, no_network=True, dtd_validation=False, huge_tree=False)


class SchemaError(ValueError):
    pass


def schema_dir():
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        return Path(sys._MEIPASS) / 'schemas' / 'reinf'
    return Path(__file__).resolve().parent.parent / 'schemas' / 'reinf'


def parse_xml(data):
    raw = data if isinstance(data, (bytes, bytearray)) else str(data).encode('utf-8')
    if len(raw) > 54 * 1024 * 1024:
        raise SchemaError('XML excede o limite de 54 MB do lote')
    head = raw[:4096].upper()
    if b'<!DOCTYPE' in head or b'<!ENTITY' in head:
        raise SchemaError('XML com DTD ou entidade externa recusado')
    return etree.fromstring(raw, PARSER)


def _schema(name):
    path = schema_dir() / name
    if not path.is_file():
        raise SchemaError('XSD oficial ausente: ' + name)
    return etree.XMLSchema(etree.parse(str(path), PARSER))


def validate(data, xsd_name, log=None):
    document = parse_xml(data)
    schema = _schema(xsd_name)
    if not schema.validate(document):
        emit(log, 'XML rejeitado pelo XSD ' + xsd_name)
        raise SchemaError('XML incompatível com o XSD ' + xsd_name)
    return document


def validate_event(data, event_type, log=None):
    if event_type not in EVENT_XSD:
        raise SchemaError('Tipo de evento sem XSD nesta entrega')
    return validate(data, EVENT_XSD[event_type], log)


def validate_lote_envio(data, log=None):
    return validate(data, LOTE_ENVIO, log)


def validate_lote_retorno(data, log=None):
    return validate(data, LOTE_RETORNO, log)


def validate_recibo_retorno(data, log=None):
    return validate(data, RECIBO_RETORNO, log)
