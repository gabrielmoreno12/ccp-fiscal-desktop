"""CNPJ/CPF handling for EFD-Reinf. Letters in alphanumeric CNPJ are preserved."""
import re
from datetime import datetime

from reinf_api.timeutil import sao_paulo_now

SEPARATORS = re.compile(r'[.\-/\s]')
CNPJ = re.compile(r'[0-9A-Z]{8}|[0-9A-Z]{14}')
CPF = re.compile(r'[0-9]{11}')
COMPETENCIA = re.compile(r'20[1-9][0-9]-(0[1-9]|1[0-2])')
EVENT_ID = re.compile(r'ID([12])([0-9A-Z]{14})([0-9]{19})')


class IdentityError(ValueError):
    pass


def normalize_inscricao(value):
    """Remove punctuation only. Never drop letters from an alphanumeric CNPJ."""
    text = SEPARATORS.sub('', str(value or '')).upper()
    if not text:
        raise IdentityError('Inscrição vazia')
    return text


def classify_inscricao(value, tp_insc=None):
    nr = normalize_inscricao(value)
    if tp_insc in (None, 1, '1') and CNPJ.fullmatch(nr):
        return 1, nr
    if tp_insc in (None, 2, '2') and CPF.fullmatch(nr):
        return 2, nr
    raise IdentityError('Inscrição inválida para a EFD-Reinf')


def contribuinte_nr_insc(nr_insc, tp_insc):
    """R-2099 and lote header use the 8-character CNPJ root, except when the full 14 is required."""
    if tp_insc == 1 and len(nr_insc) == 14:
        return nr_insc[:8]
    return nr_insc


def event_id(tp_insc, nr_insc, when=None, seq=1):
    when = when or sao_paulo_now()
    if isinstance(when, datetime) and when.tzinfo is None:
        raise IdentityError('Horário do evento precisa de fuso')
    # REGRA_VALIDA_ID_EVENTO: CNPJ usa a mesma inscrição de ideContri/nrInsc
    # (raiz de 8, zeros à direita até 14). CPF permanece com 11 dígitos + zeros.
    tp = int(tp_insc)
    body = contribuinte_nr_insc(nr_insc, tp).ljust(14, '0')
    if len(body) != 14:
        raise IdentityError('Inscrição não cabe no identificador do evento')
    stamp = when.strftime('%Y%m%d%H%M%S')
    ident = f'ID{tp}{body}{stamp}{int(seq):05d}'
    if len(ident) != 36:
        raise IdentityError('Identificador do evento fora do leiaute')
    return ident


def competencia_ok(value):
    text = str(value or '')
    if not COMPETENCIA.fullmatch(text):
        raise IdentityError('Competência inválida; use AAAA-MM')
    return text


def is_legacy_event_id(ident, tp_insc, nr_insc):
    """True when a CNPJ event Id still carries the full 14-character inscription."""
    match = EVENT_ID.fullmatch(str(ident or ''))
    if not match:
        return False
    tp, body, _stamp = match.groups()
    tp_insc, nr_insc = classify_inscricao(nr_insc, tp_insc)
    if int(tp) != int(tp_insc) or tp_insc != 1 or len(nr_insc) != 14:
        return False
    current = contribuinte_nr_insc(nr_insc, tp_insc).ljust(14, '0')
    return body == nr_insc and body != current
