"""Safe Reinf logs: never emit password, private key material or fiscal XML."""
import re

SECRET = re.compile(
    r'(password|passwd|senha|private[_ ]?key|pkcs12|BEGIN (RSA |EC )?PRIVATE KEY)',
    re.I,
)
XMLISH = re.compile(r'<\?xml|</?Reinf|</?evtFechaEvPer|</?evtInfoContri|</?Signature', re.I)


def sanitize(message):
    text = str(message)
    if SECRET.search(text) or XMLISH.search(text):
        return 'mensagem omitida por segurança'
    return text


def emit(log, message):
    if log:
        log(sanitize(message))
