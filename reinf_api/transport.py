"""mTLS transport for official Reinf endpoints. Tests inject an in-process simulator."""
from dataclasses import dataclass

import requests
from requests_pkcs12 import Pkcs12Adapter

from reinf_api.logging import emit

HOSTS = {
    'restrita': 'https://pre-reinf.receita.economia.gov.br',
    'producao': 'https://reinf.receita.economia.gov.br',
}
POST_PATH = '/recepcao/lotes'
GET_PATH = '/consulta/lotes/{protocolo}'
GET_R1000_PATH = '/consulta/reciboevento/R1000/{tp_insc}/{nr_insc}'


@dataclass
class HttpResult:
    status_code: int
    content: bytes
    headers: dict


class TransportError(RuntimeError):
    pass


class UncertainPost(TransportError):
    """POST left the client; the outcome is unknown."""


class RequestsTransport:
    def __init__(self, env, pkcs12_data, password, timeout=(10, 35), log=None):
        if env not in HOSTS:
            raise TransportError('Ambiente Reinf inválido')
        self.env = env
        self.host = HOSTS[env]
        self.timeout = timeout
        self.log = log
        self.session = requests.Session()
        self.session.mount(self.host + '/', Pkcs12Adapter(
            pkcs12_data=pkcs12_data, pkcs12_password=password))

    def close(self):
        self.session.close()

    def post_lote(self, payload):
        emit(self.log, 'POST lote Reinf ambiente=' + self.env)
        try:
            response = self.session.post(
                self.host + POST_PATH,
                data=payload,
                headers={'Content-Type': 'application/xml', 'Accept': 'application/xml'},
                timeout=self.timeout,
                allow_redirects=False,
            )
        except requests.exceptions.RequestException as exc:
            raise UncertainPost('Queda após iniciar o POST do lote') from exc
        return HttpResult(response.status_code, response.content or b'', dict(response.headers))

    def get_lote(self, protocolo):
        emit(self.log, 'GET consulta lote Reinf ambiente=' + self.env)
        try:
            response = self.session.get(
                self.host + GET_PATH.format(protocolo=protocolo),
                headers={'Accept': 'application/xml'},
                timeout=self.timeout,
                allow_redirects=False,
            )
        except requests.exceptions.RequestException as exc:
            raise UncertainPost('Queda na consulta do lote') from exc
        return HttpResult(response.status_code, response.content or b'', dict(response.headers))

    def get_recibo_r1000(self, tp_insc, nr_insc):
        emit(self.log, 'GET consulta R-1000 Reinf ambiente=' + self.env)
        path = GET_R1000_PATH.format(tp_insc=int(tp_insc), nr_insc=nr_insc)
        try:
            response = self.session.get(
                self.host + path,
                headers={'Accept': 'application/xml'},
                timeout=self.timeout,
                allow_redirects=False,
            )
        except requests.exceptions.RequestException as exc:
            raise UncertainPost('Queda na consulta do R-1000') from exc
        return HttpResult(response.status_code, response.content or b'', dict(response.headers))
