from pathlib import Path
from datetime import datetime, timezone
from cryptography.hazmat.primitives.serialization.pkcs12 import load_key_and_certificates

def checked_pfx(path, password):
    with Path(path).open('rb') as stream:
        data=stream.read(16*1024*1024+1)
    if len(data)>16*1024*1024:
        raise ValueError('Arquivo A1 excede limite local')
    key, cert, chain=load_key_and_certificates(data,password.encode('utf-8') if password else None)
    if key is None or cert is None:
        raise ValueError('Certificado A1 sem chave privada')
    now=datetime.now(timezone.utc)
    if not cert.not_valid_before_utc<=now<=cert.not_valid_after_utc:
        raise ValueError('Certificado A1 fora do período de validade')
    return data
