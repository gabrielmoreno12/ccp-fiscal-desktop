"""EFD-Reinf REST client: R-1000 inclusion, R-2099 closing without movement, batch consultation."""

from reinf_api.engine import (
    ProductionBlocked,
    ReinfError,
    confirm_r1000_vigente,
    consult_lote,
    consult_r1000,
    recover_pending,
    send_lote,
    send_r1000_inclusao,
    send_r2099_sem_movimento,
)
from reinf_api.lote import execute_batch, pending_companies, registered_companies
from reinf_api.events import FUTURE_EVENTS, build_r1000_inclusao, build_r2099_sem_movimento
from reinf_api.identity import normalize_inscricao
from reinf_api.store import DATABASE, pending

__all__ = [
    'DATABASE',
    'FUTURE_EVENTS',
    'ProductionBlocked',
    'ReinfError',
    'build_r1000_inclusao',
    'build_r2099_sem_movimento',
    'confirm_r1000_vigente',
    'consult_lote',
    'consult_r1000',
    'execute_batch',
    'pending_companies',
    'registered_companies',
    'normalize_inscricao',
    'pending',
    'recover_pending',
    'send_lote',
    'send_r1000_inclusao',
    'send_r2099_sem_movimento',
]
