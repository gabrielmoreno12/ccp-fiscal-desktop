"""XMLDSig enveloped signature required by the EFD-Reinf developer manual."""
from cryptography.hazmat.primitives.serialization import Encoding, pkcs12
from lxml import etree
from signxml import XMLSigner, XMLVerifier, methods
from signxml.algorithms import CanonicalizationMethod, DigestAlgorithm, SignatureMethod

from certificate import checked_pfx
from reinf_api.schema import PARSER, parse_xml

C14N = CanonicalizationMethod.CANONICAL_XML_1_0
DSIG = 'http://www.w3.org/2000/09/xmldsig#'


class SignatureError(ValueError):
    pass


def load_a1(path, password):
    data = checked_pfx(path, password)
    key, cert, _chain = pkcs12.load_key_and_certificates(
        data, password.encode('utf-8') if password else None)
    if key is None or cert is None:
        raise SignatureError('Certificado A1: sem chave privada')
    return data, key, cert


def _signer():
    return XMLSigner(
        method=methods.enveloped,
        signature_algorithm=SignatureMethod.RSA_SHA256,
        digest_algorithm=DigestAlgorithm.SHA256,
        c14n_algorithm=C14N,
    )


def sign_event(xml_bytes, key, cert):
    root = parse_xml(xml_bytes)
    event = root[0]
    ident = event.get('id')
    if not ident:
        raise SignatureError('Evento sem atributo id')
    signed = _signer().sign(
        root,
        key=key,
        cert=cert.public_bytes(Encoding.PEM),
        reference_uri='#' + ident,
        id_attribute='id',
    )
    # Manual: KeyInfo must contain only X509Certificate (EndCertOnly).
    for extra in signed.findall('.//{%s}X509SubjectName' % DSIG):
        extra.getparent().remove(extra)
    payload = etree.tostring(signed, xml_declaration=True, encoding='UTF-8')
    verify_event(payload, cert)
    return payload


def verify_event(xml_bytes, cert):
    root = parse_xml(xml_bytes)
    XMLVerifier().verify(
        root,
        x509_cert=cert.public_bytes(Encoding.PEM),
        id_attribute='id',
    )
    signature = root.find('{%s}Signature' % DSIG)
    if signature is None:
        raise SignatureError('Assinatura ausente após assinar')
    c14n = signature.find('.//{%s}CanonicalizationMethod' % DSIG)
    method = signature.find('.//{%s}SignatureMethod' % DSIG)
    digest = signature.find('.//{%s}DigestMethod' % DSIG)
    if c14n is None or c14n.get('Algorithm') != C14N.value:
        raise SignatureError('Canonicalização diferente da exigida pelo manual')
    if method is None or method.get('Algorithm') != SignatureMethod.RSA_SHA256.value:
        raise SignatureError('Algoritmo de assinatura diferente do manual')
    if digest is None or digest.get('Algorithm') != DigestAlgorithm.SHA256.value:
        raise SignatureError('Digest diferente do manual')
    return True
