"""Cross-check Anexo I DAS conference against the local SAT-SC cache."""
from decimal import Decimal

from das_tax import calculate_commerce
from sat import read_cache


MISSING = 'Cache SAT-SC ausente para a empresa e competência. A receita SAT-SC não foi tratada como zero.'
INCOMPLETE = 'Cache SAT-SC incompleto, com notas a conferir ou sincronização não confirmada. Não equivale a conferência exata.'
ORIGIN = 'Origem da receita conferida: SAT-SC (cache local)'


def _replace_das(lines, calculated, due, basis):
    updated = [line for line in lines if not line.startswith(('DAS calculado:', 'Diferença DAS:'))]
    updated.extend(['DAS calculado: ' + str(calculated),
                    'Diferença DAS: ' + str(calculated - due),
                    'Base do DAS Proposto: ' + basis])
    return updated


def confirm_empty_period(base, data, lines):
    """SN may omit the annex at zero. Do not ignore conflicting SAT sales."""
    period = f"{data['year']:04d}-{data['month']:02d}"
    sat = read_cache(base, data['cnpj'], period)
    if not sat['missing'] and (sat['sales'] or sat['review'] or sat['sale_notes'] or (sat['rows'] and not sat['complete'])):
        lines.append('REVISÃO MANUAL OBRIGATÓRIA — movimento ou pendência no SAT-SC.')
        return
    lines.append('Sem movimento confirmado: NFS-e')


def cross_check(base, data, calc, lines):
    """Append SAT-SC evidence for Comércio. Never treat missing cache as zero."""
    period = f"{data['year']:04d}-{data['month']:02d}"
    evidence = read_cache(base, data['cnpj'], period)
    lines = list(lines)
    if calc and data['revenue']>0 and data['due']>0 and (evidence['missing'] or not evidence['sales']):
        import pgdas_manual
        if pgdas_manual.enabled(base,data['cnpj']) and pgdas_manual.evidence_state(evidence)!='incompatível':
            if evidence['missing']:
                lines.append(MISSING)
            else:
                lines.extend(['Receita SAT-SC: 0.00','Diferença receita: '+str(-data['revenue'])])
            return pgdas_manual.propose(lines,evidence)
    lines.append(ORIGIN)
    if evidence['missing']:
        lines.append(MISSING)
        lines.append('REVISÃO MANUAL OBRIGATÓRIA — comércio: cache SAT-SC ausente.')
        return lines
    lines.append('Situação do cache SAT-SC: ' + evidence['status'])
    if evidence['cancelled']:
        lines.append('Notas canceladas SAT-SC: ' + str(evidence['cancelled']))
    if not evidence['complete']:
        if evidence['sales'] is not None:
            lines.append('Receita SAT-SC parcial: ' + str(evidence['sales']))
        lines.append(INCOMPLETE)
        if 'fechamento da competência' in evidence['status']:
            lines.append('Sincronize o SAT-SC novamente após o fechamento da competência e o prazo mínimo de 24h.')
        lines.append('REVISÃO MANUAL OBRIGATÓRIA — comércio: evidência SAT-SC incompleta.')
        return lines
    actual = evidence['sales']
    if not isinstance(actual, Decimal):
        actual = Decimal(str(actual))
    lines.append('Receita SAT-SC: ' + str(actual))
    lines.append('Diferença receita: ' + str(actual - data['revenue']))
    if calc is None:
        return lines
    try:
        if actual > 0:
            independent = calculate_commerce(actual, data['rbt12'], data['year'])
            lines = _replace_das(lines, independent['total'], data['due'],
                                 'receita SAT-SC; RBT12 informado pelo Domínio.')
            lines.extend('SAT-SC ' + name + ': ' + str(value) for name, value in independent['amounts'].items())
        elif actual == 0 and not evidence.get('sale_notes') and data['revenue'] == data['due'] == calc['total'] == 0:
            lines.append('Sem movimento confirmado: SAT-SC')
        elif actual == 0:
            lines = _replace_das(lines, Decimal('0.00'), data['due'],
                                 'nenhuma venda SAT-SC localizada; revisão obrigatória.')
    except ValueError as exc:
        lines.append('Cálculo independente do Anexo I indisponível: ' + str(exc))
        lines.append('REVISÃO MANUAL OBRIGATÓRIA — comércio: DAS proposto permanece o do relatório SN.')
    return lines
