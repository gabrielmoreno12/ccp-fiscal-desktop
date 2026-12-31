"""Validate explicit R-1000 contributor configuration. No client defaults."""
import re

from reinf_api.identity import IdentityError, competencia_ok, normalize_inscricao

CLASS_TRIB = re.compile(r'\d{2}')
CPF = re.compile(r'\d{11}')
DATE = re.compile(r'(19|20)[0-9]{2}-(0[1-9]|1[0-2])-[0-3][0-9]')
FLAG = {'0', '1', 0, 1}
SIT_PJ = {'0', '1', '2', '3', '4', 0, 1, 2, 3, 4}


class ContribuinteError(ValueError):
    pass


def _flag(value, name):
    if value not in FLAG:
        raise ContribuinteError(name + ' deve ser 0 ou 1')
    return str(int(value))


def _optional_text(value, name, maxlen):
    if value in (None, ''):
        return None
    text = str(value).strip()
    if not text or len(text) > maxlen:
        raise ContribuinteError(name + ' inválido')
    return text


def validate_contribuinte(data, tp_insc=1):
    if not isinstance(data, dict) or not data:
        raise ContribuinteError('Informe a configuração explícita do contribuinte para o R-1000')
    try:
        ini_valid = competencia_ok(data.get('iniValid'))
    except IdentityError as exc:
        raise ContribuinteError('iniValid inválido; use AAAA-MM') from exc
    fim_valid = data.get('fimValid')
    if fim_valid not in (None, ''):
        try:
            fim_valid = competencia_ok(fim_valid)
        except IdentityError as exc:
            raise ContribuinteError('fimValid inválido; use AAAA-MM') from exc
        if fim_valid < ini_valid:
            raise ContribuinteError('fimValid anterior a iniValid')
    else:
        fim_valid = None
    class_trib = str(data.get('classTrib') or '')
    if not CLASS_TRIB.fullmatch(class_trib):
        raise ContribuinteError('classTrib deve ter 2 dígitos')
    contato = data.get('contato')
    if not isinstance(contato, dict):
        raise ContribuinteError('contato do contribuinte é obrigatório')
    nome = _optional_text(contato.get('nmCtt'), 'nmCtt', 70)
    cpf = str(contato.get('cpfCtt') or '')
    if not nome or not CPF.fullmatch(cpf):
        raise ContribuinteError('contato exige nmCtt e cpfCtt com 11 dígitos')
    result = {
        'iniValid': ini_valid,
        'fimValid': fim_valid,
        'classTrib': class_trib,
        'indEscrituracao': _flag(data.get('indEscrituracao'), 'indEscrituracao'),
        'indDesoneracao': _flag(data.get('indDesoneracao'), 'indDesoneracao'),
        'indAcordoIsenMulta': _flag(data.get('indAcordoIsenMulta'), 'indAcordoIsenMulta'),
        'contato': {
            'nmCtt': nome,
            'cpfCtt': cpf,
            'foneFixo': _optional_text(contato.get('foneFixo'), 'foneFixo', 13),
            'foneCel': _optional_text(contato.get('foneCel'), 'foneCel', 13),
            'email': _optional_text(contato.get('email'), 'email', 60),
        },
    }
    if int(tp_insc) == 1:
        sit = data.get('indSitPJ')
        if sit not in SIT_PJ:
            raise ContribuinteError('indSitPJ é obrigatório para CNPJ')
        result['indSitPJ'] = str(int(sit))
    elif data.get('indSitPJ') not in (None, ''):
        raise ContribuinteError('indSitPJ só se aplica a pessoa jurídica')
    if data.get('indUniao') not in (None, ''):
        result['indUniao'] = _flag(data.get('indUniao'), 'indUniao')
    if data.get('dtTransfFinsLucr') not in (None, ''):
        stamp = str(data.get('dtTransfFinsLucr'))
        if not DATE.fullmatch(stamp):
            raise ContribuinteError('dtTransfFinsLucr inválida')
        result['dtTransfFinsLucr'] = stamp
    if data.get('dtObito') not in (None, ''):
        stamp = str(data.get('dtObito'))
        if not DATE.fullmatch(stamp):
            raise ContribuinteError('dtObito inválida')
        result['dtObito'] = stamp
    if data.get('indPertIRRF') not in (None, ''):
        if str(data.get('indPertIRRF')) != 'S':
            raise ContribuinteError('indPertIRRF só aceita S quando informado')
        result['indPertIRRF'] = 'S'
    houses = data.get('softHouse') or []
    if houses:
        if not isinstance(houses, (list, tuple)) or len(houses) > 99:
            raise ContribuinteError('softHouse inválida')
        cleaned = []
        for item in houses:
            if not isinstance(item, dict):
                raise ContribuinteError('softHouse inválida')
            cnpj = normalize_inscricao(item.get('cnpjSoftHouse'))
            if len(cnpj) != 14:
                raise ContribuinteError('cnpjSoftHouse deve ter 14 caracteres')
            cleaned.append({
                'cnpjSoftHouse': cnpj,
                'nmRazao': _optional_text(item.get('nmRazao'), 'nmRazao', 115),
                'nmCont': _optional_text(item.get('nmCont'), 'nmCont', 70),
                'telefone': _optional_text(item.get('telefone'), 'telefone', 13),
                'email': _optional_text(item.get('email'), 'email', 60),
            })
            if not cleaned[-1]['nmRazao'] or not cleaned[-1]['nmCont']:
                raise ContribuinteError('softHouse exige nmRazao e nmCont')
        result['softHouse'] = cleaned
    info_efr = data.get('infoEFR')
    if info_efr:
        if not isinstance(info_efr, dict) or info_efr.get('ideEFR') not in ('S', 'N'):
            raise ContribuinteError('infoEFR inválido')
        block = {'ideEFR': info_efr['ideEFR']}
        if info_efr.get('cnpjEFR'):
            cnpj = normalize_inscricao(info_efr.get('cnpjEFR'))
            if len(cnpj) != 14:
                raise ContribuinteError('cnpjEFR deve ter 14 caracteres')
            block['cnpjEFR'] = cnpj
        result['infoEFR'] = block
    return result


def periodo_cobre(ini_valid, fim_valid, competencia):
    competencia = competencia_ok(competencia)
    if competencia < ini_valid:
        return False
    if fim_valid and competencia > fim_valid:
        return False
    return True
