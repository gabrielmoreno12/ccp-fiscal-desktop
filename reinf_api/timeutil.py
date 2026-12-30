"""Timestamps in America/Sao_Paulo, with the same UTC-3 fallback used by SAT-SC."""
from datetime import datetime, timedelta, timezone


def sao_paulo_tz():
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        return ZoneInfo('America/Sao_Paulo')
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=-3))


def sao_paulo_now():
    return datetime.now(sao_paulo_tz())


def synced_at(moment=None):
    current = moment or sao_paulo_now()
    if current.tzinfo is None:
        current = current.replace(tzinfo=sao_paulo_tz())
    return current.astimezone(sao_paulo_tz()).isoformat(timespec='seconds')
