"""Send and consult asynchronous Reinf batches with crash-safe persistence."""
from batch import Cancelled, Control
from reinf_api.events import FUTURE_EVENTS, build_r2099_sem_movimento, wrap_lote
from reinf_api.identity import classify_inscricao, competencia_ok, contribuinte_nr_insc
from reinf_api.logging import emit
from reinf_api.retorno import parse_retorno
from reinf_api.schema import validate_event, validate_lote_envio
from reinf_api.sign import load_a1, sign_event, verify_event
from reinf_api import store
from requests.exceptions import RequestException
from reinf_api.transport import RequestsTransport, UncertainPost

NETWORK_ERRORS = (UncertainPost, RequestException)

DEFAULT_ENV = 'restrita'
POLL_LIMIT = 8


class ReinfError(RuntimeError):
    pass


class ProductionBlocked(ReinfError):
    pass


def resolve_environment(cfg):
    raw = str((cfg or {}).get('reinf_env') or (cfg or {}).get('ambiente') or DEFAULT_ENV).strip().lower()
    aliases = {
        '2': 'restrita', 'restrita': 'restrita', 'producao restrita': 'restrita',
        'produção restrita': 'restrita', 'pre-producao': 'restrita',
        '1': 'producao', 'producao': 'producao', 'produção': 'producao',
    }
    env = aliases.get(raw)
    if env is None:
        raise ReinfError('Ambiente Reinf inválido')
    if env == 'producao' and (cfg or {}).get('allow_production') is not True:
        raise ProductionBlocked('Produção bloqueada; habilite allow_production de forma explícita')
    return env, (1 if env == 'producao' else 2)


def _password(cfg):
    if cfg.get('password'):
        return cfg['password']
    import credentials
    name = cfg.get('profile') or 'CCP'
    try:
        profiles = credentials.profiles(cfg.get('settings') or {})
        return credentials.profile_password_or_empty(name, profiles.get(name) or {})
    except Exception:
        return credentials.password()


def _transport(cfg, env, log):
    if cfg.get('transport') is not None:
        return cfg['transport'], None
    password = _password(cfg)
    data, _key, _cert = load_a1(cfg['cert'], password)
    transport = RequestsTransport(env, data, password, log=log)
    return transport, transport


def _control(cfg):
    return cfg.get('control') or Control()


def _lote_status(parsed):
    eventos = parsed['eventos']
    if parsed['cd'] == 1 or not eventos:
        return 'processing'
    accepted = [item for item in eventos if item['status'] == 'accepted']
    rejected = [item for item in eventos if item['status'] == 'rejected']
    if accepted and rejected:
        return 'partial'
    if rejected and not accepted:
        return 'rejected'
    if accepted and len(accepted) == len(eventos):
        return 'accepted'
    return 'processing'


def _apply_consulta(attempt_id, parsed, base):
    current = None
    with store.connect(base) as db:
        row = db.execute('SELECT status FROM attempts WHERE id=?', (attempt_id,)).fetchone()
        current = row['status'] if row else None
    if parsed.get('cd') == 9:
        store.update_attempt(
            attempt_id,
            status=current or 'processing',
            protocol=parsed.get('protocolo') or None,
            error=parsed.get('desc') or None,
            base=base,
        )
        return current or 'processing'
    status = _lote_status(parsed)
    receipts = [item['receipt'] for item in parsed['eventos'] if item['receipt']]
    errors = [item['error'] for item in parsed['eventos'] if item['error']]
    store.update_attempt(
        attempt_id,
        status=status if status != 'processing' else 'processing',
        protocol=parsed.get('protocolo') or None,
        receipt=';'.join(receipts) if receipts else None,
        error=';'.join(errors) if errors else (parsed['desc'] if status == 'rejected' else None),
        base=base,
    )
    for item in parsed['eventos']:
        store.save_event_result(
            attempt_id, item['id'], item['status'], item.get('receipt'), item.get('error'), base=base)
    return status


def consult_lote(protocolo, cfg, log=None, base=None):
    env, _tp = resolve_environment(cfg)
    transport, owned = _transport(cfg, env, log)
    try:
        result = transport.get_lote(protocolo)
        emit(log, 'Consulta lote HTTP ' + str(result.status_code))
        if result.status_code not in (200, 404, 422):
            raise ReinfError('Consulta de lote falhou com HTTP ' + str(result.status_code))
        parsed = parse_retorno(result.content, validate=True)
        parsed['http'] = result.status_code
        return parsed
    finally:
        if owned:
            owned.close()


def _poll(transport, protocolo, control, log):
    last = None
    for _ in range(POLL_LIMIT):
        control.checkpoint()
        result = transport.get_lote(protocolo)
        emit(log, 'Consulta lote HTTP ' + str(result.status_code))
        if result.status_code == 429:
            control.wait(2)
            continue
        if result.status_code not in (200, 404, 422):
            control.wait(1)
            continue
        last = parse_retorno(result.content, validate=True)
        if last['cd'] != 1:
            return last
        control.wait(0.2)
    return last


def recover_pending(cfg, log=None, base=None):
    """Consult before any resend. Never POST again from an uncertain attempt."""
    env, _tp = resolve_environment(cfg)
    control = _control(cfg)
    recovered = []
    transport, owned = _transport(cfg, env, log)
    try:
        for attempt in store.pending(base):
            control.checkpoint()
            if attempt['status'] in ('prepared',):
                store.update_attempt(attempt['id'], status='incomplete',
                                     error='envio nao iniciado; reenvio automatico bloqueado', base=base)
                recovered.append(store.latest_attempt(attempt['company'], attempt['competencia'], base))
                continue
            if not attempt.get('protocol'):
                store.update_attempt(attempt['id'], status='uncertain',
                                     error='POST sem protocolo; consulte e nao reenvie', base=base)
                recovered.append(dict(attempt, status='uncertain'))
                continue
            try:
                parsed = _poll(transport, attempt['protocol'], control, log)
            except NETWORK_ERRORS:
                parsed = None
            if parsed is None:
                store.update_attempt(attempt['id'], status='processing',
                                     error='consulta sem retorno conclusivo', base=base)
            else:
                _apply_consulta(attempt['id'], parsed, base)
            recovered.append(store.attempts_for(attempt['company'], attempt['competencia'], base)[-1])
        return recovered
    finally:
        if owned:
            owned.close()


def send_lote(events, cfg, log=None, base=None):
    env, tp_amb = resolve_environment(cfg)
    control = _control(cfg)
    company = cfg.get('company') or cfg.get('cnpj')
    competencia = competencia_ok(cfg['competencia'])
    tp_insc, nr_insc = classify_inscricao(cfg.get('nr_insc') or company, cfg.get('tp_insc', 1))
    header = contribuinte_nr_insc(nr_insc, tp_insc)
    password = None if cfg.get('transport') is not None and cfg.get('key') is not None else _password(cfg)
    if cfg.get('key') is not None and cfg.get('cert_obj') is not None:
        key, cert = cfg['key'], cfg['cert_obj']
        pfx = cfg.get('pfx')
    else:
        pfx, key, cert = load_a1(cfg['cert'], password or _password(cfg))
    signed = []
    for item in events:
        if item['type'] in FUTURE_EVENTS:
            raise ReinfError(item['type'] + ' ainda não é transmitido nesta entrega')
        xml = item['xml']
        payload = sign_event(xml, key, cert)
        verify_event(payload, cert)
        validate_event(payload, item['type'], log)
        signed.append(dict(item, xml=payload))
    lote = wrap_lote(tp_insc, header, signed)
    validate_lote_envio(lote, log)
    owner = store.acquire_lease(header, competencia, base=base)
    transport = None
    owned = None
    try:
        pending = [row for row in store.attempts_for(header, competencia, base)
                   if row['status'] in store.UNCERTAIN]
        if pending:
            emit(log, 'Pendencia anterior; consulta obrigatoria antes de novo POST')
            recover_pending(dict(cfg, transport=cfg.get('transport'), control=control), log, base)
            still = [row for row in store.attempts_for(header, competencia, base)
                     if row['status'] in store.UNCERTAIN]
            if still:
                raise ReinfError('Estado incerto persistido; reenvio automatico bloqueado')
        first = signed[0]
        attempt_id, number, sha, size = store.insert_attempt(
            header, competencia, first['id'], first['type'], lote, env, status='prepared', base=base)
        emit(log, f'Tentativa {number} gravada sha256={sha} bytes={size}')
        store.mark_posting(attempt_id, base)
        transport, owned = _transport(cfg, env, log)
        try:
            control.checkpoint()
            response = transport.post_lote(lote)
        except UncertainPost:
            store.update_attempt(attempt_id, status='uncertain',
                                 error='queda no POST; consultar antes de reenviar', base=base)
            raise ReinfError('Resultado do POST incerto; consulte o lote antes de qualquer reenvio')
        emit(log, 'POST lote HTTP ' + str(response.status_code))
        if response.status_code == 422:
            parsed = parse_retorno(response.content, validate=True)
            store.update_attempt(attempt_id, status='rejected', error=parsed['desc'], base=base)
            return {'status': 'rejected', 'attempt': attempt_id, 'retorno': parsed, 'posts_blocked': False}
        if response.status_code != 201:
            store.update_attempt(attempt_id, status='uncertain',
                                 error='HTTP ' + str(response.status_code), base=base)
            raise ReinfError('POST sem confirmação; estado incerto persistido')
        parsed = parse_retorno(response.content, validate=True)
        protocolo = parsed.get('protocolo')
        if not protocolo:
            store.update_attempt(attempt_id, status='uncertain',
                                 error='HTTP 201 sem protocolo', base=base)
            raise ReinfError('Protocolo ausente após o POST')
        store.update_attempt(attempt_id, status='processing', protocol=protocolo, base=base)
        try:
            consulta = _poll(transport, protocolo, control, log)
        except NETWORK_ERRORS:
            store.update_attempt(attempt_id, status='processing', protocol=protocolo,
                                 error='queda na consulta; retomar por GET', base=base)
            raise ReinfError('Consulta interrompida; retome pela consulta do protocolo')
        if consulta is None or consulta['cd'] == 1:
            store.update_attempt(attempt_id, status='processing', protocol=protocolo, base=base)
            return {'status': 'processing', 'attempt': attempt_id, 'protocolo': protocolo}
        status = _apply_consulta(attempt_id, consulta, base)
        return {
            'status': status,
            'attempt': attempt_id,
            'protocolo': protocolo,
            'eventos': store.event_results(attempt_id, base),
            'sha256': sha,
            'bytes': size,
        }
    except Cancelled:
        raise
    finally:
        store.release_lease(header, competencia, owner, base)
        if owned:
            owned.close()


def send_r2099_sem_movimento(cfg, log=None, base=None):
    env, tp_amb = resolve_environment(cfg)
    event = build_r2099_sem_movimento(
        cfg.get('nr_insc') or cfg.get('cnpj'),
        cfg['competencia'],
        tp_amb=tp_amb,
        tp_insc=cfg.get('tp_insc', 1),
        seq=int(cfg.get('seq') or 1),
    )
    return send_lote([event], cfg, log=log, base=base)
