from requests_pkcs12 import Pkcs12Adapter
import requests

WSDL='https://satnfe.sef.sc.gov.br/ws/distribuicao/nfedownloadv2.asmx?WSDL'

def probe(cert,password):
    with requests.Session() as session:
        session.mount('https://satnfe.sef.sc.gov.br/',Pkcs12Adapter(pkcs12_filename=cert,pkcs12_password=password))
        response=session.get(WSDL,timeout=(10,30),allow_redirects=False)
        response.raise_for_status()
        from defusedxml.ElementTree import fromstring
        root=fromstring(response.content)
        if root.tag!='{http://schemas.xmlsoap.org/wsdl/}definitions':
            raise ValueError('Resposta não é WSDL')
        operations=sorted({x.attrib['name'] for x in root.findall('.//{http://schemas.xmlsoap.org/wsdl/}portType/{http://schemas.xmlsoap.org/wsdl/}operation') if 'name' in x.attrib})
        return operations
