"""In-process simulator of POST /recepcao/lotes and GET /consulta/lotes/{protocolo}.

Does not open a local HTTP port. Used only by tests and offline homologation.
"""
from reinf_api.transport import HttpResult, UncertainPost

NS_RET = 'http://www.reinf.esocial.gov.br/schemas/retornoLoteEventosAssincrono/v1_00_00'


def _retorno(cd, desc, protocolo='', eventos=None, tp_insc='1', nr_insc='00000000'):
    eventos = eventos or []
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<Reinf xmlns="{NS_RET}"><retornoLoteEventosAssincrono>',
        f'<ideContribuinte><tpInsc>{tp_insc}</tpInsc><nrInsc>{nr_insc}</nrInsc></ideContribuinte>',
        f'<status><cdResposta>{cd}</cdResposta><descResposta>{desc}</descResposta></status>',
    ]
    if protocolo:
        parts.append(
            '<dadosRecepcaoLote><dhRecepcao>2026-12-30T12:00:00</dhRecepcao>'
            '<versaoAplicativoRecepcao>sim</versaoAplicativoRecepcao>'
            f'<protocoloEnvio>{protocolo}</protocoloEnvio></dadosRecepcaoLote>'
        )
    if eventos:
        parts.append('<retornoEventos>')
        for item in eventos:
            inner = item['xml']
            parts.append(f'<evento Id="{item["id"]}"><retornoEvento>{inner}</retornoEvento></evento>')
        parts.append('</retornoEventos>')
    parts.append('</retornoLoteEventosAssincrono></Reinf>')
    return ''.join(parts).encode('utf-8')


def _recibo(event_id, recibo):
    return (
        '<Reinf xmlns="http://www.reinf.esocial.gov.br/schemas/evtTotal/v2_01_02">'
        '<evtTotal>'
        '<ideRecRetorno><ideStatus><cdRetorno>0</cdRetorno>'
        '<descRetorno>SUCESSO</descRetorno></ideStatus></ideRecRetorno>'
        '<infoRecEv>'
        f'<nrRecArqBase>{recibo}</nrRecArqBase>'
        '<dhRecepcao>2026-12-31T00:00:00</dhRecepcao>'
        '<dhProcess>2026-12-31T00:00:01</dhProcess>'
        '<tpEv>R-1000</tpEv>'
        f'<idEv>{event_id}</idEv>'
        '<hash>abc123sintetico</hash>'
        '</infoRecEv></evtTotal></Reinf>'
    )


def _rejeicao(event_id, motivo):
    return (
        '<Reinf xmlns="http://www.reinf.esocial.gov.br/schemas/evtTotal/v2_01_02">'
        '<evtTotal>'
        '<ideRecRetorno><ideStatus><cdRetorno>1</cdRetorno>'
        f'<descRetorno>{motivo}</descRetorno></ideStatus></ideRecRetorno>'
        '<infoRecEv>'
        '<dhRecepcao>2026-12-31T00:00:00</dhRecepcao>'
        '<dhProcess>2026-12-31T00:00:01</dhProcess>'
        '<tpEv>R-1000</tpEv>'
        f'<idEv>{event_id}</idEv>'
        '<hash>abc123sintetico</hash>'
        '</infoRecEv></evtTotal></Reinf>'
    )


class LocalSimulator:
    def __init__(self, mode='success', nr_insc='00000000'):
        self.mode = mode
        self.nr_insc = nr_insc
        self.posts = 0
        self.gets = 0
        self.lotes = {}
        self.seq = 0
        self.crash_after_store = False

    def post_lote(self, payload):
        self.posts += 1
        self.seq += 1
        protocolo = f'2.202612.{self.seq:019d}'
        from lxml import etree
        root = etree.fromstring(payload)
        ids = [node.get('Id') for node in root.findall('.//{*}evento')]
        if self.mode == 'reject_lote':
            body = _retorno(7, 'Lote recusado', nr_insc=self.nr_insc)
            return HttpResult(422, body, {})
        stored = {'ids': ids, 'payload_sha': payload, 'protocolo': protocolo}
        self.lotes[protocolo] = stored
        if self.mode == 'crash_after_post' or self.crash_after_store:
            raise UncertainPost('Queda simulada após o POST')
        body = _retorno(1, 'Lote em processamento', protocolo, nr_insc=self.nr_insc)
        return HttpResult(201, body, {})

    def get_lote(self, protocolo):
        self.gets += 1
        if self.mode == 'crash_during_consult' and self.gets == 1:
            raise UncertainPost('Queda simulada na consulta')
        stored = self.lotes.get(protocolo)
        if not stored:
            return HttpResult(404, _retorno(9, 'Lote nao encontrado', nr_insc=self.nr_insc), {})
        eventos = []
        if self.mode == 'partial':
            for index, event_id in enumerate(stored['ids']):
                if index == 0:
                    eventos.append({'id': event_id, 'xml': _recibo(event_id, '10000-03-1000-2612-10000')})
                else:
                    eventos.append({'id': event_id, 'xml': _rejeicao(event_id, 'Evento recusado')})
            body = _retorno(3, 'Lote processado com ocorrencias', protocolo, eventos, nr_insc=self.nr_insc)
            return HttpResult(200, body, {})
        if self.mode == 'reject_event':
            eventos = [{'id': event_id, 'xml': _rejeicao(event_id, 'Evento recusado')}
                       for event_id in stored['ids']]
            body = _retorno(3, 'Lote processado com ocorrencias', protocolo, eventos, nr_insc=self.nr_insc)
            return HttpResult(200, body, {})
        eventos = [{'id': event_id, 'xml': _recibo(event_id, '10000-03-1000-2612-10000')}
                   for event_id in stored['ids']]
        body = _retorno(2, 'Lote processado', protocolo, eventos, nr_insc=self.nr_insc)
        return HttpResult(200, body, {})

    def get_recibo_r1000(self, tp_insc, nr_insc):
        self.consultas = getattr(self, 'consultas', 0) + 1
        periodos = getattr(self, 'r1000_periodos', None) or []
        if not periodos:
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Reinf xmlns="http://www.reinf.esocial.gov.br/schemas/retornoRecibosChaveEvento/v1_05_01">'
                '<ideStatus><cdRetorno>0</cdRetorno><descRetorno>Nenhum evento encontrado</descRetorno>'
                '</ideStatus></Reinf>'
            ).encode('utf-8')
            return HttpResult(404, xml, {})
        eventos = []
        for item in periodos:
            fim = f'<fimValid>{item["fimValid"]}</fimValid>' if item.get('fimValid') else ''
            eventos.append(f'<evento><iniValid>{item["iniValid"]}</iniValid>{fim}</evento>')
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Reinf xmlns="http://www.reinf.esocial.gov.br/schemas/retornoRecibosChaveEvento/v1_05_01">'
            '<ideStatus><cdRetorno>1</cdRetorno><descRetorno>Um ou mais eventos encontrados</descRetorno>'
            '</ideStatus><retornoEventos>' + ''.join(eventos) + '</retornoEventos></Reinf>'
        ).encode('utf-8')
        return HttpResult(200, xml, {})
