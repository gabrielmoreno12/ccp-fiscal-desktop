"""Official EFD-Reinf rejection codes for missing procuration or authorization.

Sources:
- Manual de Orientação do Desenvolvedor v2.8, itens 3.5, 3.6 e 8.1
- EFD-REINF Mensagens do Sistema versão 1.4 (março/2019), sped.rfb.gov.br
"""

# Manual v2.8 item 3.5/3.6: certificado do procurador habilitado assina e autentica.
# Tabela oficial de mensagens v1.4:
PROCURACAO_CODES = {
    'MS0015': (
        'Deve ser utilizado certificado digital do tipo e-CNPJ ou e-PJ cujo CNPJ base '
        'seja o mesmo do contribuinte responsável pela informação, ou do tipo e-CPF ou '
        'e-PF cujo CPF pertença ao representante legal do contribuinte ou qualquer '
        'certificado que pertença a um procurador devidamente habilitado no sistema de '
        'Procuração Eletrônica da RFB.'
    ),
    'MS0020': (
        'Ocorreu uma falha no acesso ao Sistema de Procuração Eletrônica. '
        'Por favor, tente novamente.'
    ),
    'MS7006': 'Acesso não permitido.',
}

# Certificado/assinatura: o lote ou o evento pode ser recusado antes da procuração.
CERTIFICADO_CODES = {
    'MS0003': 'Erro na cadeia do certificado digital do signatário ou do solicitante da informação.',
    'MS0004': (
        'A raiz do certificado digital do signatário ou do solicitante da informação '
        'deverá pertencer a Autoridade Certificadora Raiz Brasileira (ICP-Brasil).'
    ),
    'MS0005': 'O certificado digital do signatário ou do solicitante da informação encontra-se revogado.',
    'MS0006': 'O certificado digital do signatário ou do solicitante da informação encontra-se expirado.',
    'MS0007': 'O certificado digital do signatário ou do solicitante da informação não é válido.',
    'MS0013': 'Deve ser utilizado certificado digital para transmissão dos eventos.',
    'MS0016': 'O evento deve ser assinado.',
    'MS0017': 'Assinatura do evento inválida.',
}

# Manual v2.8 item 8.1: Produção Restrita exige certificado do próprio contribuinte.
RESTRITA_PROCURADOR = (
    'Produção Restrita não aceita certificado de procurador nem de representante legal '
    '(manual v2.8, item 8.1).'
)


def classify_rejection(error):
    """Return a short label for a stored occurrence blob, or None."""
    text = str(error or '')
    upper = text.upper()
    for code, desc in PROCURACAO_CODES.items():
        if code in upper:
            return code + ' — falta de procuração/autorização: ' + desc
    for code, desc in CERTIFICADO_CODES.items():
        if code in upper:
            return code + ' — certificado/assinatura: ' + desc
    if 'MS1009' in upper:
        return 'MS1009 — Não existem Informações do Contribuinte vigentes na data do evento.'
    return None


def display_error(error):
    labeled = classify_rejection(error)
    raw = str(error or '').strip()
    if labeled and raw and labeled not in raw:
        return labeled + ' | ' + raw
    return labeled or raw
