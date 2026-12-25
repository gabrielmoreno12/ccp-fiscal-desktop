"""SAT-SC batch consultation by competência. Does not persist secrets."""
from datetime import date, timedelta
from batch import Cancelled
from core import valid_cnpj
import registry
from sat import confirmed_status, sales_from_rows, sync


def previous_competence(today=None):
    current = today or date.today()
    previous = current.replace(day=1) - timedelta(days=1)
    return previous.year, previous.month


def period_key(year, month):
    year, month = int(year), int(month)
    if not 1 <= month <= 12:
        raise ValueError('Competência inválida')
    return f'{year:04d}-{month:02d}'


def registered_companies(path):
    companies = []
    seen = set()
    for row in registry.load(path):
        cnpj = row.get('cnpj') or ''
        if valid_cnpj(cnpj) and cnpj not in seen:
            seen.add(cnpj)
            companies.append(cnpj)
    return companies


def company_result(cnpj, period, status, until, rows):
    totals = sales_from_rows(rows)
    complete = confirmed_status(status) and totals['review'] == 0
    return dict(cnpj=cnpj, period=period, status=status, until=until, rows=rows,
                complete=complete, sales=totals['sales'], review=totals['review'],
                cancelled=totals['cancelled'], sale_notes=totals['sale_notes'])


def fiscal_status(result):
    if not result:
        return 'Falha — diagnóstico'
    if not result.get('complete'):
        return 'Parcial — conferir'
    if not result.get('rows'):
        return 'Sem notas localizadas'
    return 'Consulta concluída'


def execute(base, cert, password, companies, period, control, emit, *, online=True, query=sync):
    pending = []
    results = {}
    for index, cnpj in enumerate(companies):
        result = None
        status = 'Falha — diagnóstico'
        try:
            control.checkpoint()
            emit(('sat_batch', cnpj, 'Consultando', None, index))
            emit(f'Aplicativo: lote SAT empresa {index + 1}/{len(companies)}')
            sat_status, until, rows = query(base, cert, password, cnpj, period, online, control)
            result = company_result(cnpj, period, sat_status, until, rows)
            status = fiscal_status(result)
            if not result['complete']:
                pending.append(cnpj)
        except Cancelled:
            status = 'Cancelada / pendente'
            pending.append(cnpj)
            emit(('sat_batch', cnpj, status, result, index + 1))
            for rest in companies[index + 1:]:
                pending.append(rest)
                emit(('sat_batch', rest, 'Cancelada / pendente', None, index + 1))
            return pending, results
        except Exception as exc:
            pending.append(cnpj)
            message = type(exc).__name__
            if isinstance(exc, RuntimeError) and str(exc).startswith(('Certificado A1:', 'Falha TLS:')):
                message += ' | ' + str(exc)
            emit('Falha técnica: lote SAT ' + message)
        if result:
            results[cnpj] = result
        emit(('sat_batch', cnpj, status, result, index + 1))
    return pending, results
