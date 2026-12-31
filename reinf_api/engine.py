"""Send and consult asynchronous Reinf batches with crash-safe persistence."""
from batch import Cancelled, Control
from reinf_api.contribuinte import periodo_cobre, validate_contribuinte
from reinf_api.events import (
    FUTURE_EVENTS, build_r1000_inclusao, build_r2099_sem_movimento, wrap_lote,
)
from reinf_api.identity import classify_inscricao, competencia_ok, contribuinte_nr_insc
from reinf_api.logging import emit
from reinf_api.retorno import parse_recibo_r1000, parse_retorno
from reinf_api.schema import validate_event, validate_lote_envio
from reinf_api.sign import load_a1, sign_event, verify_event
from reinf_api import store
from requests.exceptions import RequestException
from reinf_api.transport import RequestsTransport, UncertainPost

NETWORK_ERRORS = (UncertainPost, RequestException)

DEFAULT_ENV = 'restrita'
DEFAULT_POLL_DELAYS = (2, 3, 5, 8, 13, 21)
DEFAULT_POLL_BUDGET = 60
ALREADY_EXISTS = ('já existe', 'ja existe', 'ms0022', 'ms1005')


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


def _sleeper(cfg, control):
    sleeper = (cfg or {}).get('sleep')
    if sleeper is not None:
        return sleeper
    return control.wait


def _clock(cfg):
    clock = (cfg or {}).get('clock')
    if clock is not None:
        return clock
    import time
    return time.monotonic


def _poll_delays(cfg):
    delays = (cfg or {}).get('poll_delays') or DEFAULT_POLL_DELAYS
    return tuple(float(item) for item in delays)


def _lote_status(parsed):
    eventos = parsed['eventos']
    if parsed['cd'] == 1 or not eventos:
        return 'processing'
    accepted = [item for item in eventos if item['status'] == 'accepted']
    rejected = [item for item in eventos if item['status'] == 'rejected']
    already = [item for item in eventos if item['status'] == 'already_exists']
    uncertain = [item for item in eventos if item['status'] == 'uncertain']
    if already and not rejected and not uncertain:
        return 'already_exists' if not accepted else 'accepted'
    if accepted and (rejected or uncertain):
        return 'partial'
    if rejected and not accepted and not uncertain:
        return 'rejected'
    if accepted and len(accepted) == len(eventos):
        return 'accepted'
    if uncertain:
        return 'uncertain'
    return 'processing'


def _already_exists(text):
    blob = str(text or '').lower()
    return any(token in blob for token in ALREADY_EXISTS)


def _apply_consulta(attempt_id, parsed, base):
    current = None
    with store.connect(base) as db:
        row = db.execute(
            '''SELECT status, company, competencia, event_type, event_id, ini_valid, fim_valid
               FROM attempts WHERE id=?''',
            (attempt_id,),
        ).fetchone()
        current = row['status'] if row else None
        meta = dict(row) if row else {}
    if parsed.get('cd') == 9:
        store.update_attempt(
            attempt_id,
            status=current or 'processing',
            protocol=parsed.get('protocolo') or None,
            error=parsed.get('desc') or None,
            base=base,
        )
        return current or 'processing'
    for item in parsed['eventos']:
        if item['status'] == 'rejected' and _already_exists(item.get('error')):
            item['status'] = 'already_exists'
    status = _lote_status(parsed)
    receipts = [item['receipt'] for item in parsed['eventos'] if item['receipt']]
    errors = [item['error'] for item in parsed['eventos'] if item['error'] and item['status'] != 'already_exists']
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
        if meta.get('event_type') == 'R-1000' and item['status'] in ('accepted', 'already_exists'):
            ini_valid = meta.get('ini_valid') or meta.get('competencia')
            fim_valid = meta.get('fim_valid')
            store.save_r1000_periodo(
                meta['company'], ini_valid, fim_valid, item.get('receipt'), item['id'],
                status=item['status'], base=base)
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


def _poll(transport, protocolo, control, log, cfg=None):
    last = None
    sleeper = _sleeper(cfg, control)
    clock = _clock(cfg)
    delays = _poll_delays(cfg)
    budget = float((cfg or {}).get('poll_budget') or DEFAULT_POLL_BUDGET)
    started = clock()
    attempts = max(len(delays) + 1, 1)
    for index in range(attempts):
        control.checkpoint()
        result = transport.get_lote(protocolo)
        emit(log, 'Consulta lote HTTP ' + str(result.status_code))
        if result.status_code == 429:
            sleeper(2)
            continue
        if result.status_code not in (200, 404, 422):
            sleeper(1)
            continue
        last = parse_retorno(result.content, validate=True)
        if last['cd'] != 1:
            return last
        if index >= len(delays) or (clock() - started) >= budget:
            break
        sleeper(delays[index])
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
                parsed = _poll(transport, attempt['protocol'], control, log, cfg)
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


def _guard_legacy_ids(company, competencia, tp_insc, nr_insc, base):
    blocked = store.legacy_post_reached(company, competencia, tp_insc, nr_insc, base)
    if blocked:
        raise ReinfError(
            'Há tentativa com Id no formato antigo após possível POST; '
            'consulte o protocolo ou faça revisão manual antes de qualquer novo envio')
    for row in store.prepared_legacy(company, competencia, tp_insc, nr_insc, base):
        store.retire_prepared_legacy(row['id'], base)


def consult_fechamento(cfg, log=None):
    """Official closing consult (R-9011 / lote) before any resend after a dead claim."""
    env, _tp = resolve_environment(cfg)
    transport, owned = _transport(cfg, env, log)
    try:
        company = cfg.get('company') or cfg.get('cnpj')
        competencia = cfg.get('competencia')
        probe = getattr(transport, 'consult_fechamento', None)
        if callable(probe):
            parsed = probe(company, competencia)
            emit(log, 'Consulta fechamento R-9011')
            return parsed or {'found': False}
        protocolo = cfg.get('protocol')
        if protocolo:
            parsed = consult_lote(protocolo, cfg, log=log)
            eventos = parsed.get('eventos') or []
            receipt = eventos[0].get('receipt') if eventos else None
            found = bool(receipt) or parsed.get('cd') in (0, 2)
            return {'found': found, 'protocolo': protocolo, 'receipt': receipt, 'parsed': parsed}
        return {'found': False}
    finally:
        if owned:
            owned.close()


def consult_r1000(cfg, log=None):
    env, _tp = resolve_environment(cfg)
    tp_insc, nr_insc = classify_inscricao(cfg.get('nr_insc') or cfg.get('cnpj') or cfg.get('company'),
                                          cfg.get('tp_insc', 1))
    header = contribuinte_nr_insc(nr_insc, tp_insc)
    transport, owned = _transport(cfg, env, log)
    try:
        getter = getattr(transport, 'get_recibo_r1000', None)
        if getter is None:
            raise ReinfError('Transporte sem consulta oficial de R-1000')
        result = getter(tp_insc, header)
        emit(log, 'Consulta R-1000 HTTP ' + str(result.status_code))
        if result.status_code == 404:
            return {'cd': 0, 'desc': 'Nenhum evento encontrado', 'periodos': [], 'http': 404}
        if result.status_code != 200:
            return {
                'cd': 0,
                'desc': 'Consulta de R-1000 não confirmou vigência',
                'periodos': [],
                'http': result.status_code,
            }
        parsed = parse_recibo_r1000(result.content, validate=True)
        parsed['http'] = result.status_code
        if parsed.get('cd') != 1:
            parsed['periodos'] = []
        return parsed
    finally:
        if owned:
            owned.close()


def confirm_r1000_vigente(cfg, competencia, log=None, base=None):
    """Return a covering R-1000 period or None. Never POSTs R-1000."""
    tp_insc, nr_insc = classify_inscricao(cfg.get('nr_insc') or cfg.get('cnpj') or cfg.get('company'),
                                          cfg.get('tp_insc', 1))
    header = contribuinte_nr_insc(nr_insc, tp_insc)
    local = store.r1000_vigente(header, competencia, base)
    if local:
        return local
    cached = store.r1000_consulta_vigente(header, competencia, base)
    if cached:
        return cached
    marked = store.r1000_marcado(header, competencia, base)
    if marked:
        return marked
    transport = cfg.get('transport')
    can_consult = transport is None or hasattr(transport, 'get_recibo_r1000')
    if not can_consult:
        return None
    parsed = consult_r1000(cfg, log=log)
    if parsed.get('http') == 200 and parsed.get('cd') == 1:
        covering = None
        for periodo in parsed.get('periodos') or []:
            store.save_r1000_consulta(
                header, periodo['iniValid'], periodo.get('fimValid'), 200, 1, base=base)
            if periodo_cobre(periodo['iniValid'], periodo.get('fimValid'), competencia):
                covering = periodo
        return covering
    return None


def ensure_r1000_vigente(cfg, competencia, log=None, base=None):
    try:
        found = confirm_r1000_vigente(cfg, competencia, log=log, base=base)
    except NETWORK_ERRORS as exc:
        raise ReinfError('Não foi possível confirmar R-1000 vigente; envio do R-2099 bloqueado') from exc
    if found:
        return found
    raise ReinfError(
        'Não há R-1000 vigente para o contribuinte nesta competência; envie o R-1000 antes do R-2099')


def send_lote(events, cfg, log=None, base=None):
    env, tp_amb = resolve_environment(cfg)
    control = _control(cfg)
    company = cfg.get('company') or cfg.get('cnpj')
    competencia = competencia_ok(cfg['competencia'])
    tp_insc, nr_insc = classify_inscricao(cfg.get('nr_insc') or company, cfg.get('tp_insc', 1))
    header = contribuinte_nr_insc(nr_insc, tp_insc)
    if any(item['type'] == 'R-2099' for item in events):
        ensure_r1000_vigente(cfg, competencia, log=log, base=base)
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
    batch_owner = (cfg or {}).get('batch_owner')
    if batch_owner:
        decision = store.guard_pre_post(
            header, competencia, env, batch_owner,
            now=(cfg.get('clock')() if cfg.get('clock') else None), base=base)
        if decision != 'ok':
            raise ReinfError('Reconferência pré-POST bloqueou reenvio: ' + decision)
        hook = (cfg or {}).get('before_post')
        if hook:
            hook()
        store.assert_claim_owner(
            header, competencia, env, batch_owner,
            now=(cfg.get('clock')() if cfg.get('clock') else None), base=base)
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
        _guard_legacy_ids(header, competencia, tp_insc, nr_insc, base)
        first = signed[0]
        attempt_id, number, sha, size = store.insert_attempt(
            header, competencia, first['id'], first['type'], lote, env, status='prepared', base=base,
            ini_valid=first.get('ini_valid'), fim_valid=first.get('fim_valid'))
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
            consulta = _poll(transport, protocolo, control, log, cfg)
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


def send_r1000_inclusao(cfg, log=None, base=None):
    env, tp_amb = resolve_environment(cfg)
    tp_insc, nr_insc = classify_inscricao(cfg.get('nr_insc') or cfg.get('cnpj'), cfg.get('tp_insc', 1))
    header = contribuinte_nr_insc(nr_insc, tp_insc)
    info = validate_contribuinte(cfg.get('contribuinte'), tp_insc)
    ini_valid = info['iniValid']
    existing = store.r1000_vigente(header, ini_valid, base)
    if existing and existing.get('ini_valid') == ini_valid:
        return {'status': existing['status'], 'attempt': None, 'periodo': existing, 'posts_blocked': True}
    previous = store.r1000_pendente(header, ini_valid, base)
    if any(row['status'] in ('accepted', 'already_exists') for row in previous):
        row = [item for item in previous if item['status'] in ('accepted', 'already_exists')][-1]
        store.save_r1000_periodo(
            header, ini_valid, info.get('fimValid'), row.get('receipt'), row['event_id'],
            status=row['status'], base=base)
        return {'status': row['status'], 'attempt': row['id'], 'posts_blocked': True}
    if any(row['status'] in store.UNCERTAIN or row['status'] in ('prepared', 'sent', 'posting')
           for row in previous):
        recover_pending(dict(cfg, competencia=ini_valid), log, base)
        previous = store.r1000_pendente(header, ini_valid, base)
        if any(row['status'] in ('accepted', 'already_exists') for row in previous):
            row = [item for item in previous if item['status'] in ('accepted', 'already_exists')][-1]
            return {'status': row['status'], 'attempt': row['id'], 'posts_blocked': True}
        if any(row['status'] in store.UNCERTAIN or row['status'] == 'sent' for row in previous):
            raise ReinfError('Inclusão R-1000 pendente ou incerta; consulte antes de reenviar')
    event = build_r1000_inclusao(
        nr_insc, info, tp_amb=tp_amb, tp_insc=tp_insc, seq=int(cfg.get('seq') or 1))
    payload = dict(cfg, competencia=ini_valid)
    result = send_lote([event], payload, log=log, base=base)
    if result['status'] in ('accepted', 'already_exists'):
        receipt = None
        eventos = result.get('eventos') or []
        if eventos:
            receipt = eventos[0].get('receipt')
        store.save_r1000_periodo(
            header, ini_valid, info.get('fimValid'), receipt, event['id'],
            status=result['status'], base=base)
    return result
