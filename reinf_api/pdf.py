"""Official EFD-Reinf closing PDF via Bridge. Never generates a PDF locally."""
from pathlib import Path
import re

from reinf_api.identity import competencia_ok
from reinf_api.retorno import recibo_valido
from reinf_api import store
import registry

# Live e-CAC capture is not homologated in this environment. Navigation follows
# e-CAC > EFD-Reinf > Fechamento R-2099 > período > Totalizador >
# Relatório de fechamento (PDF). Tests inject a Bridge fake.
PDF_FLAG_DEFAULT = True
PDF_DISABLED_MSG = (
    'pdf_pendente: Bridge indisponível para baixar o PDF oficial do Totalizador. '
    'Retome a fase 2 depois. O envio accepted permanece.'
)
OLD_BRIDGE_MSG = 'Atualize a Bridge para 0.13.0 para baixar os PDFs'
DEFAULT_NAME = 'RELATORIO REINF {nome} {mm-aa}.pdf'
NAME_TOKENS = ('{nome}', '{cnpj}', '{mm-aa}', '{aaaa-mm}', '{codigo}')
PORTAL_RECEIPT = re.compile(r'^\d+-\d+-2099-\d+-\d+$')


class PdfError(RuntimeError):
    pass


def pdf_enabled(cfg):
    if (cfg or {}).get('reinf_pdf_bridge') is False:
        return False
    return True


def sanitize_name(value):
    text = str(value or '').replace('\x00', ' ')
    text = re.sub(r'[<>:"/\\|?*]', ' ', text)
    text = ' '.join(text.split()).strip(' .')
    return text[:120]


def month_folder(competencia):
    competencia = competencia_ok(competencia)
    return competencia[5:7] + '-' + competencia[2:4]


def pdf_filename(pattern, *, nome, cnpj, competencia, codigo=''):
    competencia = competencia_ok(competencia)
    chosen = str(pattern or DEFAULT_NAME)
    rendered = (chosen
                .replace('{nome}', sanitize_name(nome) or cnpj)
                .replace('{cnpj}', cnpj)
                .replace('{mm-aa}', month_folder(competencia))
                .replace('{aaaa-mm}', competencia)
                .replace('{codigo}', sanitize_name(codigo)))
    rendered = sanitize_name(rendered)
    if not rendered.lower().endswith('.pdf'):
        rendered += '.pdf'
    return rendered


def destination_path(cfg, company_row, competencia):
    destination = (cfg or {}).get('out') or (cfg or {}).get('destination')
    folders = (cfg or {}).get('folders') or {}
    if not destination:
        raise PdfError('Configure a pasta de destino')
    folder = registry.target(destination, company_row['cnpj'], folders)
    month = folder / competencia_ok(competencia)
    return month / pdf_filename(
        (cfg or {}).get('reinf_pdf_name') or DEFAULT_NAME,
        nome=company_row.get('alias') or company_row['cnpj'],
        cnpj=company_row['cnpj'],
        competencia=competencia,
        codigo=company_row.get('code') or '',
    )


def receipts_match(portal, stored):
    left = str(portal or '').strip()
    right = str(stored or '').strip()
    return bool(left) and bool(right) and left == right


def official_pdf_bytes(payload):
    raw = payload if isinstance(payload, (bytes, bytearray)) else b''
    if not raw.startswith(b'%PDF-') or b'%%EOF' not in raw[-2048:]:
        raise PdfError('Arquivo oficial não apresenta estrutura básica de PDF')
    return bytes(raw)


def save_official_pdf(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise PdfError('Destino do PDF não pode ser link')
    data = official_pdf_bytes(payload)
    if path.exists() and path.read_bytes() == data:
        return path
    tmp = path.with_suffix('.part')
    tmp.write_bytes(data)
    tmp.replace(path)
    if not path.is_file() or path.read_bytes() != data:
        raise PdfError('Falha ao gravar o PDF oficial')
    return path


def bridge_supports_pdf(bridge):
    if bridge is None:
        return False
    probe = getattr(bridge, 'probe_reinf_pdf', None)
    if callable(probe):
        from reinf_api.bridge_pdf import capability_ok
        try:
            return capability_ok(probe())
        except Exception:
            return False
    support = getattr(bridge, 'supports_reinf_pdf', None)
    if callable(support):
        if not support():
            return False
        version = getattr(bridge, 'version', None) or getattr(bridge, 'bridge_version', None)
        if version:
            from reinf_api.bridge_pdf import BRIDGE_PDF_MIN_VERSION, version_tuple
            return version_tuple(version) >= version_tuple(BRIDGE_PDF_MIN_VERSION)
        return True
    return bool(support)


def download_company_pdf(company_row, cfg, competencia, env, header, base=None):
    """Phase 2 for one accepted company. Never changes send status."""
    item = store.batch_item(competencia, env, header, base)
    if not item or item.get('status') != 'accepted' or not item.get('receipt'):
        return item
    if item.get('pdf_status') == 'pdf_ok' and item.get('pdf_path') and Path(item['pdf_path']).is_file():
        return item
    if not pdf_enabled(cfg):
        store.save_pdf_state(
            competencia, env, header, pdf_status='pdf_pendente',
            pdf_error=PDF_DISABLED_MSG, pdf_receipt=item.get('receipt'), base=base)
        return store.batch_item(competencia, env, header, base)

    bridge = (cfg or {}).get('bridge')
    if not bridge_supports_pdf(bridge):
        store.save_pdf_state(
            competencia, env, header, pdf_status='pdf_pendente',
            pdf_error=OLD_BRIDGE_MSG, pdf_receipt=item.get('receipt'), base=base)
        return store.batch_item(competencia, env, header, base)

    stored = item['receipt']
    try:
        captured = bridge.fetch_reinf_pdf({
            'cnpj': company_row['cnpj'],
            'competencia': competencia,
            'recibo': stored,
            'profile': (cfg or {}).get('profile') or 'CCP',
        })
    except Exception as exc:
        store.save_pdf_state(
            competencia, env, header, pdf_status='pdf_erro',
            pdf_error='Falha da Bridge: ' + type(exc).__name__,
            pdf_receipt=stored, base=base)
        return store.batch_item(competencia, env, header, base)

    if (captured or {}).get('error') == 'relatório indisponível' or not (captured or {}).get('pdf'):
        store.save_pdf_state(
            competencia, env, header, pdf_status='pdf_erro',
            pdf_error='relatório indisponível',
            pdf_receipt=(captured or {}).get('recibo') or stored, base=base)
        return store.batch_item(competencia, env, header, base)

    portal_receipt = (captured or {}).get('recibo')
    if not receipts_match(portal_receipt, stored):
        store.save_pdf_state(
            competencia, env, header, pdf_status='pdf_erro',
            pdf_error='Recibo do Totalizador diverge do nrRecArqBase gravado; PDF não salvo.',
            pdf_receipt=portal_receipt, base=base)
        return store.batch_item(competencia, env, header, base)

    try:
        target = destination_path(cfg, company_row, competencia)
        saved = save_official_pdf(target, (captured or {}).get('pdf'))
    except Exception as exc:
        store.save_pdf_state(
            competencia, env, header, pdf_status='pdf_erro',
            pdf_error=str(exc) if isinstance(exc, PdfError) else type(exc).__name__,
            pdf_receipt=stored, base=base)
        return store.batch_item(competencia, env, header, base)

    store.save_pdf_state(
        competencia, env, header, pdf_status='pdf_ok', pdf_path=str(saved),
        pdf_error=None, pdf_receipt=stored, base=base)
    return store.batch_item(competencia, env, header, base)


def pending_pdf_companies(companies, competencia, env, base=None):
    pending = []
    for item in companies:
        from reinf_api.lote import company_header
        header = company_header(item['cnpj'] if isinstance(item, dict) else item)
        row = store.batch_item(competencia, env, header, base)
        if not row or row.get('status') != 'accepted' or not row.get('receipt'):
            continue
        if row.get('pdf_status') == 'pdf_ok' and row.get('pdf_path'):
            continue
        pending.append(item)
    return pending
