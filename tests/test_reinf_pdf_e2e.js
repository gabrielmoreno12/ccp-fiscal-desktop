const assert = require('assert');
const fs = require('fs');
const path = require('path');

const background = fs.readFileSync(path.join(__dirname, '..', 'chrome-bridge', 'background.js'), 'utf8');
assert.ok(!/ok:false,recibo:read\.protocol,error:'Captura do PDF oficial ainda depende/.test(background),
  'fase 2 ainda responde sempre ok:false');
assert.ok(/reportCapture|pdf-capture|request-pdf/.test(background),
  'fase 2 precisa capturar o PDF oficial');

const nav = require('../chrome-bridge/reinf_pdf.js');
assert.strictEqual(typeof nav.portal, 'function');
assert.ok(nav.pdfLabels.includes('relatorio de fechamento (pdf)'));
console.log('reinf pdf e2e contract ok');
