// Read-only EFD-Reinf closing PDF path, adapted from ccp-reinf-automatizador portal.js / pdf-capture.js.
// e-CAC > EFD-Reinf > Fechamento R-2099 > periodo > Totalizador > Relatorio de fechamento (PDF).
// Never sends R-2099 and never generates a PDF.
const ReinfPdfNav = (() => {
  const norm = s => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim().toLowerCase();
  const vis = e => !!e && e.getClientRects().length > 0 && !e.disabled && getComputedStyle(e).visibility !== 'hidden';
  const txt = e => e.innerText || e.value || e.getAttribute('aria-label') || e.title || '';
  const buttons = 'button,a,input[type=button],input[type=submit],[role=button]';
  const find = (root, sel, label) => [...root.querySelectorAll(sel)].filter(e => vis(e) && norm(txt(e)) === norm(label));
  const click = (root, label) => {
    const a = find(root, buttons, label);
    if (a.length !== 1) return false;
    a[0].click();
    return true;
  };
  const receiptOf = text => (String(text || '').match(/\d+-\d+-2099-\d+-\d+/) || [])[0] || '';
  const pdfLabels = ['relatorio de fechamento (pdf)', 'relatorio do fechamento (pdf)'];

  function periodBr(period) {
    return period.slice(5) + '/' + period.slice(0, 4);
  }

  function totalizerReceipt(doc, period) {
    const body = doc.body ? doc.body.innerText : '';
    const n = norm(body);
    const br = periodBr(period);
    if (!n.includes('fechamento dos eventos periodicos') || !body.includes(br) || !n.includes('numero do recibo')) return '';
    return receiptOf(body);
  }

  function findPdfButton(doc) {
    const found = [...doc.querySelectorAll(buttons)].filter(e => vis(e) && pdfLabels.includes(norm(txt(e))));
    return found.length === 1 ? found[0] : null;
  }

  async function portal(action, job) {
    const out = (code, msg, extra = {}) => ({code, msg, ...extra});
    const body = document.body ? document.body.innerText : '';
    const n = norm(body);
    const br = periodBr(job.period);
    if (action === 'open-lista') {
      if (location.hostname !== 'www3.cav.receita.fazenda.gov.br') return out('blocked', 'Selecione a aba EFD-Reinf.');
      if (!location.hash.includes('/2099/')) {
        location.hash = '#/2099/lista';
        return out('nav', 'R-2099 aberto pela rota oficial.');
      }
      return out('lista', 'Lista R-2099 aberta.');
    }
    if (action === 'search') {
      if (!location.hash.includes('/2099/lista')) return out('blocked', 'Página R-2099 não reconhecida.');
      const searchRoot = [...document.querySelectorAll('fieldset')].find(e => norm(e.querySelector('legend')?.innerText).includes('pesquisar periodos de apuracao'));
      const inputs = searchRoot ? [...searchRoot.querySelectorAll('input:not([type]),input[type=text],input[type=month]')].filter(vis) : [];
      if (inputs.length !== 2) return out('blocked', 'Campos do período de pesquisa não reconhecidos.');
      const expected = e => e.type === 'month' ? job.period : br;
      if (!inputs.every(e => e.value === expected(e))) {
        for (const field of inputs) {
          field.focus();
          field.value = expected(field);
          field.dispatchEvent(new Event('input', {bubbles: true}));
          field.dispatchEvent(new Event('change', {bubbles: true}));
        }
      }
      return click(searchRoot, 'Pesquisar') ? out('searched', 'Pesquisa da competência acionada.') : out('blocked', 'Botão Pesquisar não reconhecido.');
    }
    if (action === 'total') {
      const rows = [...document.querySelectorAll('tr')].filter(r => vis(r) && norm(r.cells[0]?.innerText) === br && norm(r.cells[1]?.innerText) === 'fechada' && /\d+-\d+-2099-\d+-\d+/.test(r.innerText));
      if (rows.length !== 1) return out('blocked', 'Linha fechada da competência não confirmada.');
      const protocol = receiptOf(rows[0].innerText);
      if (job.recibo && protocol !== job.recibo) return out('mismatch', 'Recibo da lista diverge do nrRecArqBase.', {protocol});
      return click(rows[0], 'Totalizador') ? out('wait', 'Totalizador aberto.', {protocol}) : out('blocked', 'Botão Totalizador não reconhecido.');
    }
    if (action === 'read-totalizer') {
      const protocol = totalizerReceipt(document, job.period);
      if (!protocol) return out('wait', 'Totalizador ainda sem número do recibo.');
      if (job.recibo && protocol !== job.recibo) return out('mismatch', 'Recibo do Totalizador diverge do nrRecArqBase gravado.', {protocol});
      return out('receipt', 'Recibo do Totalizador conferido.', {protocol});
    }
    if (action === 'request-pdf') {
      const protocol = totalizerReceipt(document, job.period);
      if (!protocol || (job.recibo && protocol !== job.recibo)) return out('mismatch', 'Recibo do Totalizador diverge; PDF não solicitado.', {protocol});
      const button = findPdfButton(document);
      if (!button) return out('unavailable', 'relatório indisponível', {protocol});
      button.click();
      return out('pdf-requested', 'Relatório oficial solicitado.', {protocol});
    }
    return out('blocked', 'Ação de PDF Reinf desconhecida.');
  }

  async function capturePdf() {
    const blobs = [];
    const original = URL.createObjectURL;
    URL.createObjectURL = function(blob) {
      const url = original.apply(this, arguments);
      if (blob instanceof Blob) blobs.push(blob);
      return url;
    };
    try {
      await new Promise(r => setTimeout(r, 50));
      for (const blob of blobs) {
        const head = await blob.slice(0, 5).text();
        if (head === '%PDF-') {
          const bytes = new Uint8Array(await blob.arrayBuffer());
          let binary = '';
          for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
          return {code: 'pdf', base64: btoa(binary)};
        }
      }
      return {code: 'wait'};
    } finally {
      URL.createObjectURL = original;
    }
  }

  return {portal, totalizerReceipt, findPdfButton, receiptOf, pdfLabels, capturePdf};
})();
if (typeof module !== 'undefined') module.exports = ReinfPdfNav;
