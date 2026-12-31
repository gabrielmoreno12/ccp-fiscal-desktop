"""R-2099 send mode. API is the default; WEB via Bridge is reserved."""
from reinf_api.engine import ReinfError, send_r2099_sem_movimento

MODES = ('api', 'web')


def resolve_send_mode(cfg):
    raw = str((cfg or {}).get('r2099_send_mode') or 'api').strip().lower()
    if raw not in MODES:
        raise ReinfError('r2099_send_mode inválido; use api ou web')
    return raw


def send_r2099(cfg, log=None, base=None):
    mode = resolve_send_mode(cfg)
    if mode == 'web':
        raise ReinfError('não implementado: envio web do R-2099 pela Bridge fica para etapa futura')
    return send_r2099_sem_movimento(cfg, log=log, base=base)
