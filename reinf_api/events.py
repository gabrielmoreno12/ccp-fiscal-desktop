"""Event XML builders. R-4010 and R-4020 stay unimplemented on purpose."""
from lxml import etree

from reinf_api.identity import classify_inscricao, competencia_ok, contribuinte_nr_insc, event_id
from reinf_api.schema import EVENT_NS, parse_xml

FUTURE_EVENTS = ('R-4010', 'R-4020')
VER_PROC = 'CCPFiscal'
NSMAP_EMPTY = None


class EventNotImplemented(NotImplementedError):
    pass


def _text(parent, name, value):
    node = etree.SubElement(parent, name)
    node.text = str(value)
    return node


def build_r2099_sem_movimento(nr_insc, competencia, tp_amb=2, proc_emi=1, ver_proc=VER_PROC,
                              tp_insc=1, when=None, seq=1, ide_resp=None):
    """Build an unsigned R-2099 closing event with every movement flag set to N."""
    tp_amb = int(tp_amb)
    if tp_amb not in (1, 2):
        raise ValueError('tpAmb deve ser 1 ou 2')
    tp_insc, nr_insc = classify_inscricao(nr_insc, tp_insc)
    per = competencia_ok(competencia)
    ident = event_id(tp_insc, nr_insc, when=when, seq=seq)
    ns = EVENT_NS['R-2099']
    root = etree.Element('{%s}Reinf' % ns, nsmap={None: ns})
    evt = etree.SubElement(root, '{%s}evtFechaEvPer' % ns, id=ident)
    ide_evento = etree.SubElement(evt, '{%s}ideEvento' % ns)
    _text(ide_evento, '{%s}perApur' % ns, per)
    _text(ide_evento, '{%s}tpAmb' % ns, tp_amb)
    _text(ide_evento, '{%s}procEmi' % ns, int(proc_emi))
    _text(ide_evento, '{%s}verProc' % ns, ver_proc)
    ide_contri = etree.SubElement(evt, '{%s}ideContri' % ns)
    _text(ide_contri, '{%s}tpInsc' % ns, tp_insc)
    _text(ide_contri, '{%s}nrInsc' % ns, contribuinte_nr_insc(nr_insc, tp_insc))
    if ide_resp:
        resp = etree.SubElement(evt, '{%s}ideRespInf' % ns)
        _text(resp, '{%s}nmResp' % ns, ide_resp['nmResp'])
        _text(resp, '{%s}cpfResp' % ns, ide_resp['cpfResp'])
        if ide_resp.get('telefone'):
            _text(resp, '{%s}telefone' % ns, ide_resp['telefone'])
        if ide_resp.get('email'):
            _text(resp, '{%s}email' % ns, ide_resp['email'])
    info = etree.SubElement(evt, '{%s}infoFech' % ns)
    for flag in ('evtServTm', 'evtServPr', 'evtAssDespRec', 'evtAssDespRep',
                 'evtComProd', 'evtCPRB', 'evtAquis'):
        _text(info, '{%s}%s' % (ns, flag), 'N')
    xml = etree.tostring(root, xml_declaration=True, encoding='UTF-8')
    return {'id': ident, 'type': 'R-2099', 'xml': xml, 'tp_insc': tp_insc, 'nr_insc': nr_insc}


def build_r4010(*_args, **_kwargs):
    raise EventNotImplemented('R-4010 fica para entrega posterior')


def build_r4020(*_args, **_kwargs):
    raise EventNotImplemented('R-4020 fica para entrega posterior')


def wrap_lote(tp_insc, nr_insc, events):
    if not events or len(events) > 50:
        raise ValueError('Lote deve conter de 1 a 50 eventos')
    ns = 'http://www.reinf.esocial.gov.br/schemas/envioLoteEventosAssincrono/v1_00_00'
    root = etree.Element('{%s}Reinf' % ns, nsmap={None: ns})
    envio = etree.SubElement(root, '{%s}envioLoteEventos' % ns)
    ide = etree.SubElement(envio, '{%s}ideContribuinte' % ns)
    _text(ide, '{%s}tpInsc' % ns, tp_insc)
    header = nr_insc[:8] if int(tp_insc) == 1 and len(nr_insc) == 14 else nr_insc
    _text(ide, '{%s}nrInsc' % ns, header)
    bucket = etree.SubElement(envio, '{%s}eventos' % ns)
    for item in events:
        node = etree.SubElement(bucket, '{%s}evento' % ns, Id=item['id'])
        inner = parse_xml(item['xml'])
        node.append(inner)
    return etree.tostring(root, xml_declaration=True, encoding='UTF-8')
