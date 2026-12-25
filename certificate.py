import hashlib
import os
from pathlib import Path
from datetime import datetime, timedelta, timezone
from cryptography.hazmat.primitives.serialization.pkcs12 import load_key_and_certificates

WATCHED_PROFILES = ('CCP', 'WILSON')
WARNING_DAYS = (30, 15, 7)
PFX_LIMIT = 16 * 1024 * 1024
_STATUS_CACHE = {}


class CertificateError(ValueError):
    """Falha de certificado A1 com mensagem segura para o usuário."""


class InvalidPfxError(CertificateError):
    pass


class InvalidPasswordError(CertificateError):
    pass


class ExpiredCertificateError(CertificateError):
    pass


class CertificateNotYetValidError(CertificateError):
    pass


class MissingPrivateKeyError(CertificateError):
    pass


def _password_bytes(password):
    return password.encode('utf-8') if password else None


def _read_pfx_bytes(path):
    with Path(path).open('rb') as stream:
        data = stream.read(PFX_LIMIT + 1)
    if len(data) > PFX_LIMIT:
        raise InvalidPfxError('Certificado A1: arquivo excede o limite local')
    return data


def _classify_load_error(exc):
    text = str(exc).lower()
    if 'deserialize' in text:
        return InvalidPfxError('Certificado A1: PFX inválido ou incompatível')
    if 'password' in text:
        return InvalidPasswordError('Certificado A1: senha incorreta')
    return InvalidPfxError('Certificado A1: PFX inválido ou incompatível')


def _load_pfx(path, password):
    data = _read_pfx_bytes(path)
    try:
        key, cert, _chain = load_key_and_certificates(data, _password_bytes(password))
    except ValueError as exc:
        raise _classify_load_error(exc) from None
    except TypeError:
        raise InvalidPfxError('Certificado A1: PFX inválido ou incompatível') from None
    if key is None or cert is None:
        raise MissingPrivateKeyError('Certificado A1: sem chave privada')
    return data, cert


def validity_level(not_valid_before, not_valid_after, now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    if not_valid_before.tzinfo is None:
        not_valid_before = not_valid_before.replace(tzinfo=timezone.utc)
    if not_valid_after.tzinfo is None:
        not_valid_after = not_valid_after.replace(tzinfo=timezone.utc)
    if now < not_valid_before:
        return 'not_yet_valid'
    if now > not_valid_after:
        return 'expired'
    remaining = not_valid_after - now
    if remaining <= timedelta(days=7):
        return 'warning_7'
    if remaining <= timedelta(days=15):
        return 'warning_15'
    if remaining <= timedelta(days=30):
        return 'warning_30'
    return 'valid'


def inspect_pfx(path, password, now=None):
    """Lê validade do A1 somente em memória. Não rejeita certificado expirado."""
    _data, cert = _load_pfx(path, password)
    now = now or datetime.now(timezone.utc)
    not_before = cert.not_valid_before_utc
    not_after = cert.not_valid_after_utc
    level = validity_level(not_before, not_after, now)
    remaining = not_after - now
    days_remaining = remaining.days if remaining.total_seconds() > 0 else 0
    expires_on = not_after.astimezone().strftime('%d/%m/%Y')
    return {
        'not_valid_before': not_before,
        'not_valid_after': not_after,
        'days_remaining': days_remaining,
        'level': level,
        'expires_on': expires_on,
    }


def checked_pfx(path, password):
    data, cert = _load_pfx(path, password)
    now = datetime.now(timezone.utc)
    if now < cert.not_valid_before_utc:
        raise CertificateNotYetValidError('Certificado A1: ainda não está válido')
    if now > cert.not_valid_after_utc:
        raise ExpiredCertificateError('Certificado A1: expirado')
    return data


def certificate_user_message(exc):
    if isinstance(exc, ExpiredCertificateError):
        return 'Certificado A1: expirado'
    if isinstance(exc, CertificateNotYetValidError):
        return 'Certificado A1: ainda não está válido'
    if isinstance(exc, InvalidPasswordError):
        return 'Certificado A1: senha incorreta'
    if isinstance(exc, MissingPrivateKeyError):
        return 'Certificado A1: sem chave privada'
    if isinstance(exc, InvalidPfxError):
        return str(exc) if str(exc).startswith('Certificado A1:') else 'Certificado A1: PFX inválido ou incompatível'
    if isinstance(exc, CertificateError):
        return str(exc) if str(exc).startswith('Certificado A1:') else 'Certificado A1: PFX inválido ou incompatível'
    if isinstance(exc, OSError):
        return 'Certificado A1: arquivo indisponível; verifique sincronização local'
    return 'Certificado A1: senha incorreta, PFX inválido, incompatível ou fora da validade'


def available_password(session_password='', stored_password='', remember=False):
    if session_password:
        return session_password
    if remember and stored_password:
        return stored_password
    return ''


def clear_status_cache():
    """Descarta o cache em memória da validade do A1. Não grava nada em disco."""
    _STATUS_CACHE.clear()


def _password_digest(password):
    if not password:
        return ''
    return hashlib.sha256(str(password).encode('utf-8')).hexdigest()


def _pfx_stat(path):
    try:
        info = os.stat(path)
    except OSError:
        return None
    if not os.path.isfile(path):
        return None
    return (info.st_mtime_ns, info.st_size, getattr(info, 'st_ino', 0))


def _status_cache_key(path, password, stat):
    return (os.path.normcase(os.path.abspath(path)), stat, _password_digest(password))


def _aware(moment):
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def _materialize_status(cached, now=None):
    status = dict(cached)
    if status.get('state') != 'ok':
        return status
    now = _aware(now or datetime.now(timezone.utc))
    not_before = _aware(status['not_valid_before'])
    not_after = _aware(status['not_valid_after'])
    remaining = not_after - now
    status['not_valid_before'] = not_before
    status['not_valid_after'] = not_after
    status['level'] = validity_level(not_before, not_after, now)
    status['days_remaining'] = remaining.days if remaining.total_seconds() > 0 else 0
    status['expires_on'] = not_after.astimezone().strftime('%d/%m/%Y')
    return status


def status_for_certificate(path, password, now=None):
    path = str(path or '').strip()
    if not path:
        return {'state': 'unconfigured'}
    stat = _pfx_stat(path)
    if stat is None:
        return {'state': 'missing_file'}
    if not password:
        return {'state': 'password_unavailable'}
    key = _status_cache_key(path, password, stat)
    cached = _STATUS_CACHE.get(key)
    if cached is not None:
        return _materialize_status(cached, now)
    try:
        info = inspect_pfx(path, password, now=now)
    except InvalidPasswordError:
        status = {'state': 'wrong_password'}
        _STATUS_CACHE[key] = status
        return dict(status)
    except (InvalidPfxError, MissingPrivateKeyError, CertificateError):
        status = {'state': 'invalid_pfx'}
        _STATUS_CACHE[key] = status
        return dict(status)
    except OSError:
        return {'state': 'missing_file'}
    info['state'] = 'ok'
    _STATUS_CACHE[key] = dict(info)
    return _materialize_status(info, now)


def format_profile_status(name, status):
    state = status.get('state')
    if state == 'unconfigured':
        return f'{name}: não configurado'
    if state == 'missing_file':
        return f'{name}: arquivo indisponível'
    if state == 'password_unavailable':
        return f'{name}: senha não disponível'
    if state == 'wrong_password':
        return f'{name}: senha incorreta'
    if state == 'invalid_pfx':
        return f'{name}: PFX inválido'
    expires_on = status.get('expires_on', '')
    level = status.get('level')
    if level == 'expired':
        return f'{name}: expirado em {expires_on}'
    if level == 'not_yet_valid':
        return f'{name}: ainda não válido · vence em {expires_on}'
    if level == 'warning_7':
        return f'{name}: vence em {expires_on} · aviso 7 dias'
    if level == 'warning_15':
        return f'{name}: vence em {expires_on} · aviso 15 dias'
    if level == 'warning_30':
        return f'{name}: vence em {expires_on} · aviso 30 dias'
    return f'{name}: válido até {expires_on}'


def warning_level_label(level):
    return {
        'expired': 'expirado',
        'not_yet_valid': 'ainda não válido',
        'warning_7': 'vence em até 7 dias',
        'warning_15': 'vence em até 15 dias',
        'warning_30': 'vence em até 30 dias',
    }.get(level, '')
