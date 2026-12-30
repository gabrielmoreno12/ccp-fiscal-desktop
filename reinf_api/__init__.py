"""EFD-Reinf REST client: R-2099 closing without movement, batch consultation."""

from reinf_api.engine import (
    ProductionBlocked,
    ReinfError,
    consult_lote,
    recover_pending,
    send_lote,
    send_r2099_sem_movimento,
)
from reinf_api.events import FUTURE_EVENTS, build_r2099_sem_movimento
from reinf_api.identity import normalize_inscricao
from reinf_api.store import DATABASE, pending

__all__ = [
    'DATABASE',
    'FUTURE_EVENTS',
    'ProductionBlocked',
    'ReinfError',
    'build_r2099_sem_movimento',
    'consult_lote',
    'normalize_inscricao',
    'pending',
    'recover_pending',
    'send_lote',
    'send_r2099_sem_movimento',
]
