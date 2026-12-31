"""R-2099 without movement for every registered company, using the existing engine."""
from batch import Cancelled, Control
from core import valid_cnpj
from reinf_api.engine import (
    NETWORK_ERRORS, ProductionBlocked, ReinfError, recover_pending, resolve_environment,
    send_r2099_sem_movimento,
)
from reinf_api.identity import classify_inscricao, competencia_ok, contribuinte_nr_insc
from reinf_api.logging import emit
from reinf_api.procuracao import display_error
from reinf_api import store
import registry

MAX_EVENTOS_LOTE = 50
PENDING_R1000 = 'Pendente R-1000'
PENDING_R1000_MSG = (
    'Pendente R-1000: vigência não confirmada na consulta oficial nem por marcação explícita. '
    'O lote não envia R-1000 automaticamente.'
)
SKIP_ACCEPTED = ('accepted', 'already_exists')
RESUME_STATUSES = (
    'pending', 'uncertain', 'processing', 'rejected', 'Pendente R-1000',
    'failed', 'cancelled', 'incomplete',
)


def registered_companies(path):
    """Companies from the existing Desktop registry. No parallel list."""
    rows = []
    seen = set()
    for row in registry.load(path):
        cnpj = row.get('cnpj') or ''
        if valid_cnpj(cnpj) and cnpj not in seen:
            seen.add(cnpj)
            rows.append({'code': row['code'], 'alias': row['alias'], 'cnpj': cnpj})
    return rows


def company_header(cnpj):
    tp_insc, nr_insc = classify_inscricao(cnpj, 1)
    return contribuinte_nr_insc(nr_insc, tp_insc)


def _control(cfg):
    return cfg.get('control') or Control()


def _clock(cfg):
    clock = (cfg or {}).get('clock')
    if clock is not None:
        return clock
    import time
    return time.time


class LeaseAbort(RuntimeError):
    """Lease lost; remaining companies stay pending."""


def _emit_progress(emit_fn, payload):
    if emit_fn:
        emit_fn(payload)


def _safe_log(log, message):
    emit(log, message)


def _item_status_from_attempt(attempt):
    if not attempt:
        return None
    status = attempt.get('status')
    if status in SKIP_ACCEPTED and attempt.get('receipt'):
        return 'accepted'
    if status in store.UNCERTAIN or status in ('prepared', 'sent', 'posting'):
        return 'uncertain' if status != 'processing' else 'processing'
    if status == 'rejected':
        return 'rejected'
    return status


def _recover_company(cfg, company, competencia, log, base):
    header = company_header(company)
    pending = [row for row in store.attempts_for(header, competencia, base)
               if row['status'] in store.UNCERTAIN or row['status'] in ('prepared', 'sent', 'posting')]
    if not pending:
        return store.latest_attempt(header, competencia, base)
    recover_pending(dict(cfg, company=header, cnpj=company, competencia=competencia), log, base)
    return store.latest_attempt(header, competencia, base)


def _mark_inflight_uncertain(company, competencia, base, error):
    header = company_header(company)
    latest = store.latest_attempt(header, competencia, base)
    if latest and latest['status'] in ('prepared', 'sent', 'posting', 'processing', 'incomplete'):
        store.update_attempt(latest['id'], status='uncertain', error=error, base=base)
        return store.latest_attempt(header, competencia, base)
    return latest


def _failed_conclusivo(item, latest):
    error = str((item or {}).get('error') or (latest or {}).get('error') or '')
    if latest and latest.get('status') == 'rejected' and error:
        return True
    upper = error.upper()
    return any(code in upper for code in (
        'MS0003', 'MS0004', 'MS0005', 'MS0006', 'MS0007', 'MS0013', 'MS0015',
        'MS0016', 'MS0017', 'MS0020', 'MS1009', 'MS7006',
    ))


def _recover_dead_claim(company, cfg, previous, log, base):
    """Dead processing or inconclusive failed: uncertain, consult, never POST first."""
    latest = None
    if previous:
        latest = store.latest_attempt(company_header(company), competencia_ok(cfg['competencia']), base)
    inconclusive_failed = (
        previous and previous.get('status') == 'failed' and not _failed_conclusivo(previous, latest)
    )
    if not previous or (previous.get('status') != 'processing' and not inconclusive_failed):
        return None
    env, _tp = resolve_environment(cfg)
    competencia = competencia_ok(cfg['competencia'])
    header = company_header(company)
    token = previous.get('claim_token')
    current_owner = (cfg or {}).get('batch_owner')
    if token and current_owner and token == current_owner and not store.claim_lote_morto(
            competencia, env, token, now=(_clock(cfg)()), base=base):
        return None
    if token and not store.claim_lote_morto(competencia, env, token, now=_clock(cfg)(), base=base):
        return None
    store.mark_dead_claim_uncertain(competencia, env, header, base=base)
    latest = store.latest_attempt(header, competencia, base)
    if latest and latest['status'] in ('prepared', 'sent', 'posting', 'processing', 'incomplete'):
        store.update_attempt(
            latest['id'], status='uncertain',
            error='lote anterior morreu; consulta oficial obrigatória', base=base)
    from reinf_api.engine import consult_fechamento
    from reinf_api.retorno import recibo_valido
    try:
        parsed = consult_fechamento(
            dict(cfg, company=header, cnpj=company, competencia=competencia,
                 protocol=(latest or {}).get('protocol') or previous.get('protocol')),
            log=log)
    except Exception:
        store.save_batch_item(
            competencia, env, header, selected=True, status='uncertain',
            error='queda na consulta do fechamento; não reenviar', base=base)
        return store.batch_item(competencia, env, header, base)
    receipt = (parsed or {}).get('receipt')
    if parsed and parsed.get('found') and receipt and recibo_valido(receipt):
        if latest:
            store.update_attempt(
                latest['id'], status='accepted', receipt=receipt,
                protocol=(parsed.get('protocolo') or latest.get('protocol')), base=base)
        store.save_batch_item(
            competencia, env, header, selected=True, status='accepted',
            receipt=receipt, protocol=(parsed.get('protocolo') or (latest or {}).get('protocol')),
            error=None, attempt_id=(latest or {}).get('id'), base=base)
        return store.batch_item(competencia, env, header, base)
    if parsed and parsed.get('found'):
        store.save_batch_item(
            competencia, env, header, selected=True, status='uncertain',
            error='consulta encontrou fechamento sem recibo válido; não reenviar', base=base)
        return store.batch_item(competencia, env, header, base)
    store.save_batch_item(
        competencia, env, header, selected=True, status='pending',
        error=None, base=base)
    return None


def process_company(company, cfg, log=None, base=None):
    """Send or recover one company's R-2099. Never raises to stop the batch."""
    env, _tp = resolve_environment(cfg)
    competencia = competencia_ok(cfg['competencia'])
    header = company_header(company)
    control = _control(cfg)
    previous = store.batch_item(competencia, env, header, base)
    if not previous:
        store.save_batch_item(
            competencia, env, header, selected=True, status='pending', base=base)
        previous = store.batch_item(competencia, env, header, base)
    recovered = _recover_dead_claim(company, cfg, previous, log, base)
    if recovered is not None:
        return recovered
    latest_failed = store.latest_attempt(header, competencia, base)
    if previous and previous.get('status') == 'failed' and _failed_conclusivo(previous, latest_failed):
        return previous
    accepted = store.r2099_accepted(header, competencia, base)
    if accepted:
        store.save_batch_item(
            competencia, env, header, selected=True, status='accepted',
            receipt=accepted.get('receipt'), protocol=accepted.get('protocol'),
            error=None, attempt_id=accepted['id'], base=base)
        return store.batch_item(competencia, env, header, base)

    latest = store.latest_attempt(header, competencia, base)
    if latest and latest['event_type'] == 'R-2099' and (
            latest['status'] in store.UNCERTAIN or latest['status'] in ('prepared', 'sent', 'posting')):
        _safe_log(log, 'Pendencia anterior; consulta obrigatoria antes de novo POST')
        try:
            latest = _recover_company(cfg, company, competencia, log, base)
        except NETWORK_ERRORS:
            latest = _mark_inflight_uncertain(
                company, competencia, base, 'queda na consulta; retomar por GET')
        except Cancelled:
            latest = _mark_inflight_uncertain(
                company, competencia, base, 'cancelado em voo; consulte o protocolo')
            store.save_batch_item(
                competencia, env, header, selected=True, status='uncertain',
                protocol=(latest or {}).get('protocol'),
                error='cancelado em voo; consulte o protocolo',
                attempt_id=(latest or {}).get('id'), base=base)
            raise
        accepted = store.r2099_accepted(header, competencia, base)
        if accepted:
            store.save_batch_item(
                competencia, env, header, selected=True, status='accepted',
                receipt=accepted.get('receipt'), protocol=accepted.get('protocol'),
                attempt_id=accepted['id'], base=base)
            return store.batch_item(competencia, env, header, base)
        if latest and latest['status'] in store.UNCERTAIN:
            store.save_batch_item(
                competencia, env, header, selected=True, status='uncertain',
                protocol=latest.get('protocol'), error=latest.get('error') or 'estado incerto',
                attempt_id=latest['id'], base=base)
            return store.batch_item(competencia, env, header, base)
        if latest and latest['status'] == 'rejected':
            store.save_batch_item(
                competencia, env, header, selected=True, status='rejected',
                protocol=latest.get('protocol'), error=display_error(latest.get('error')),
                attempt_id=latest['id'], base=base)
            return store.batch_item(competencia, env, header, base)

    from reinf_api.engine import confirm_r1000_vigente
    try:
        vigente = confirm_r1000_vigente(
            dict(cfg, cnpj=company, nr_insc=company, company=header),
            competencia, log=log, base=base)
    except NETWORK_ERRORS:
        store.save_batch_item(
            competencia, env, header, selected=True, status='uncertain',
            error='queda na consulta de R-1000; retomar sem POST de R-2099', base=base)
        return store.batch_item(competencia, env, header, base)
    if not vigente:
        store.save_batch_item(
            competencia, env, header, selected=True, status=PENDING_R1000,
            error=PENDING_R1000_MSG, receipt=None, base=base)
        return store.batch_item(competencia, env, header, base)

    payload = dict(cfg, cnpj=company, nr_insc=company, company=header, competencia=competencia)
    try:
        control.checkpoint()
        from reinf_api.send_mode import send_r2099
        result = send_r2099(payload, log=log, base=base)
    except Cancelled:
        latest = _mark_inflight_uncertain(
            company, competencia, base, 'cancelado em voo; consulte o protocolo')
        store.save_batch_item(
            competencia, env, header, selected=True, status='uncertain',
            protocol=(latest or {}).get('protocol'),
            error='cancelado em voo; consulte o protocolo',
            attempt_id=(latest or {}).get('id'), base=base)
        raise
    except ProductionBlocked:
        raise
    except store.LeaseLost:
        raise
    except NETWORK_ERRORS:
        latest = _mark_inflight_uncertain(
            company, competencia, base, 'queda de rede; consulte antes de reenviar')
        store.save_batch_item(
            competencia, env, header, selected=True, status='uncertain',
            protocol=(latest or {}).get('protocol'),
            error='queda de rede; consulte antes de reenviar',
            attempt_id=(latest or {}).get('id'), base=base)
        return store.batch_item(competencia, env, header, base)
    except ReinfError as exc:
        latest = store.latest_attempt(header, competencia, base)
        status = _item_status_from_attempt(latest) or 'failed'
        if 'R-1000' in str(exc):
            status = PENDING_R1000
            error = PENDING_R1000_MSG
        else:
            error = display_error(str(exc) if latest is None else (latest.get('error') or str(exc)))
        if latest and latest['status'] in store.UNCERTAIN:
            status = 'uncertain' if latest['status'] != 'processing' else 'processing'
        store.save_batch_item(
            competencia, env, header, selected=True, status=status,
            receipt=(latest or {}).get('receipt'), protocol=(latest or {}).get('protocol'),
            error=error, attempt_id=(latest or {}).get('id'), base=base)
        return store.batch_item(competencia, env, header, base)
    except Exception as exc:
        latest = store.latest_attempt(header, competencia, base)
        status = 'uncertain' if latest and latest['status'] in store.UNCERTAIN else 'failed'
        store.save_batch_item(
            competencia, env, header, selected=True, status=status,
            error=type(exc).__name__, attempt_id=(latest or {}).get('id'), base=base)
        return store.batch_item(competencia, env, header, base)

    latest = store.latest_attempt(header, competencia, base)
    status = result.get('status') or (latest or {}).get('status') or 'failed'
    receipt = None
    eventos = result.get('eventos') or []
    if eventos:
        receipt = eventos[0].get('receipt')
    if not receipt and latest:
        receipt = latest.get('receipt')
    if status in SKIP_ACCEPTED and not receipt:
        status = 'uncertain'
        error = 'sucesso sem recibo; não confirmar'
    else:
        error = display_error((latest or {}).get('error') or result.get('error'))
        if status == 'rejected':
            error = display_error((latest or {}).get('error') or error)
    store.save_batch_item(
        competencia, env, header, selected=True, status=status if status != 'already_exists' else 'accepted',
        receipt=receipt, protocol=result.get('protocolo') or (latest or {}).get('protocol'),
        error=None if status in SKIP_ACCEPTED and receipt else error,
        attempt_id=result.get('attempt') or (latest or {}).get('id'), base=base)
    return store.batch_item(competencia, env, header, base)


def execute_batch(companies, cfg, selected=None, log=None, emit_fn=None, base=None, resume=False):
    """Process selected companies. One failure never stops the others."""
    env, _tp = resolve_environment(cfg)
    competencia = competencia_ok(cfg['competencia'])
    control = _control(cfg)
    selected_set = None if selected is None else {company_header(item) for item in selected}
    headers = []
    for item in companies:
        cnpj = item['cnpj'] if isinstance(item, dict) else item
        headers.append((cnpj, company_header(cnpj), item if isinstance(item, dict) else {'cnpj': cnpj}))

    if len(headers) > MAX_EVENTOS_LOTE:
        # Each company is a distinct contributor, so each lote still has one event.
        # The official cap of 50 events per lote remains enforced by wrap_lote.
        pass

    clock = _clock(cfg)
    owner = store.acquire_batch_lease(competencia, env, now=clock(), base=base)
    original_cfg = cfg
    cfg = dict(cfg, batch_owner=owner, clock=clock)
    results = []
    try:
        for index, (cnpj, header, meta) in enumerate(headers):
            try:
                store.heartbeat_batch_lease(competencia, env, owner, now=clock(), base=base)
            except store.LeaseLost:
                for rest_cnpj, rest_header, rest_meta in headers[index:]:
                    rest_chosen = selected_set is None or rest_header in selected_set
                    if rest_chosen:
                        store.abort_owned_pending(
                            competencia, env, rest_header, owner, base=base)
                raise LeaseAbort('Trava do lote perdida; empresas restantes ficam pendentes')
            chosen = selected_set is None or header in selected_set
            previous = store.batch_item(competencia, env, header, base)
            if not chosen:
                store.save_batch_item(
                    competencia, env, header, selected=False,
                    status=(previous or {}).get('status') or 'desmarcada',
                    receipt=(previous or {}).get('receipt'),
                    protocol=(previous or {}).get('protocol'),
                    error=(previous or {}).get('error'),
                    attempt_id=(previous or {}).get('attempt_id'),
                    base=base)
                _emit_progress(emit_fn, {
                    'index': index, 'total': len(headers), 'code': meta.get('code'),
                    'status': 'desmarcada', 'company': header,
                })
                continue
            if previous and previous.get('status') in ('accepted',) and previous.get('receipt'):
                results.append(previous)
                _emit_progress(emit_fn, {
                    'index': index + 1, 'total': len(headers), 'code': meta.get('code'),
                    'status': 'accepted', 'receipt': previous.get('receipt'), 'company': header,
                })
                continue
            try:
                control.checkpoint()
            except Cancelled:
                store.save_batch_item(
                    competencia, env, header, selected=True, status='cancelled',
                    error='lote cancelado antes do envio', base=base)
                for rest_cnpj, rest_header, rest_meta in headers[index + 1:]:
                    rest_chosen = selected_set is None or rest_header in selected_set
                    if rest_chosen:
                        store.save_batch_item(
                            competencia, env, rest_header, selected=True, status='cancelled',
                            error='lote cancelado antes do envio', base=base)
                raise
            _safe_log(log, 'Lote EFD-Reinf empresa %d/%d' % (index + 1, len(headers)))
            _emit_progress(emit_fn, {
                'index': index, 'total': len(headers), 'code': meta.get('code'),
                'status': 'processing', 'company': header,
            })
            try:
                item = process_company(cnpj, cfg, log=log, base=base)
            except Cancelled:
                raise
            except ProductionBlocked:
                raise
            except store.LeaseLost:
                store.abort_owned_pending(competencia, env, header, owner, base=base)
                for rest_cnpj, rest_header, rest_meta in headers[index + 1:]:
                    rest_chosen = selected_set is None or rest_header in selected_set
                    if rest_chosen:
                        store.abort_owned_pending(
                            competencia, env, rest_header, owner, base=base)
                raise LeaseAbort('Trava do lote perdida; empresas restantes ficam pendentes')
            except Exception as exc:
                store.save_batch_item(
                    competencia, env, header, selected=True, status='failed',
                    error=type(exc).__name__, base=base)
                item = store.batch_item(competencia, env, header, base)
            results.append(item)
            _emit_progress(emit_fn, {
                'index': index + 1, 'total': len(headers), 'code': meta.get('code'),
                'status': item.get('status'), 'receipt': item.get('receipt'),
                'error': item.get('error'), 'company': header,
            })
        # Fase 2 só começa depois que a fase 1 terminou o envio de todas as empresas.
        from reinf_api.pdf import OLD_BRIDGE_MSG, bridge_supports_pdf, download_company_pdf, pdf_enabled
        pdf_results = []
        bridge_ready = (not pdf_enabled(cfg)) or bridge_supports_pdf((cfg or {}).get('bridge'))
        if pdf_enabled(cfg) and not bridge_ready:
            cfg['bridge_update_required'] = True
            original_cfg['bridge_update_required'] = True
        for cnpj, header, meta in headers:
            if selected_set is not None and header not in selected_set:
                continue
            try:
                store.heartbeat_batch_lease(competencia, env, owner, now=clock(), base=base)
            except store.LeaseLost:
                raise LeaseAbort('Trava do lote perdida; PDFs restantes ficam pendentes')
            item = store.batch_item(competencia, env, header, base)
            if not item or item.get('status') != 'accepted' or not item.get('receipt'):
                pdf_results.append(item)
                continue
            if pdf_enabled(cfg) and not bridge_ready:
                store.save_pdf_state(
                    competencia, env, header, pdf_status='pdf_pendente',
                    pdf_error=OLD_BRIDGE_MSG, pdf_receipt=item.get('receipt'), base=base)
                pdf_results.append(store.batch_item(competencia, env, header, base))
                continue
            meta_row = meta if isinstance(meta, dict) else {'cnpj': cnpj}
            if 'cnpj' not in meta_row:
                meta_row = dict(meta_row, cnpj=cnpj)
            pdf_results.append(download_company_pdf(meta_row, cfg, competencia, env, header, base) or item)
        return pdf_results
    except LeaseAbort:
        return [store.batch_item(competencia, env, header, base) for _c, header, _m in headers
                if selected_set is None or header in selected_set]
    finally:
        store.release_batch_lease(competencia, env, owner, base)


def pending_companies(companies, competencia, env, base=None):
    pending = []
    for item in companies:
        cnpj = item['cnpj'] if isinstance(item, dict) else item
        header = company_header(cnpj)
        row = store.batch_item(competencia, env, header, base)
        if row and row.get('status') == 'accepted' and row.get('receipt'):
            continue
        pending.append(item)
    return pending


def resume_pdf_only(companies, cfg, selected=None, base=None):
    """Retry PDF capture without sending R-2099 again."""
    from reinf_api.pdf import OLD_BRIDGE_MSG, bridge_supports_pdf, download_company_pdf, pdf_enabled
    env, _tp = resolve_environment(cfg)
    competencia = competencia_ok(cfg['competencia'])
    clock = _clock(cfg)
    owner = store.acquire_batch_lease(competencia, env, now=clock(), base=base)
    selected_set = None if selected is None else {company_header(item) for item in selected}
    results = []
    bridge_ready = (not pdf_enabled(cfg)) or bridge_supports_pdf((cfg or {}).get('bridge'))
    if pdf_enabled(cfg) and not bridge_ready:
        cfg['bridge_update_required'] = True
    try:
        for item in companies:
            control = _control(cfg)
            control.checkpoint()
            store.heartbeat_batch_lease(competencia, env, owner, now=clock(), base=base)
            cnpj = item['cnpj'] if isinstance(item, dict) else item
            header = company_header(cnpj)
            if selected_set is not None and header not in selected_set:
                continue
            row = store.batch_item(competencia, env, header, base)
            if not row or row.get('status') != 'accepted' or not row.get('receipt'):
                continue
            if row.get('pdf_status') == 'pdf_ok':
                results.append(row)
                continue
            if pdf_enabled(cfg) and not bridge_ready:
                store.save_pdf_state(
                    competencia, env, header, pdf_status='pdf_pendente',
                    pdf_error=OLD_BRIDGE_MSG, pdf_receipt=row.get('receipt'), base=base)
                results.append(store.batch_item(competencia, env, header, base))
                continue
            meta = item if isinstance(item, dict) else {'cnpj': cnpj}
            results.append(download_company_pdf(meta, cfg, competencia, env, header, base))
        return results
    finally:
        store.release_batch_lease(competencia, env, owner, base)
