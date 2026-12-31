const assert = require('assert');
const nav = require('../chrome-bridge/reinf_pdf.js');

assert.strictEqual(nav.receiptOf('Numero do recibo 10000-03-2099-2612-10000'), '10000-03-2099-2612-10000');
assert.ok(nav.pdfLabels.includes('relatorio de fechamento (pdf)'));
assert.ok(nav.pdfLabels.includes('relatorio do fechamento (pdf)'));
assert.strictEqual(nav.receiptOf('sem recibo'), '');
console.log('reinf_pdf nav ok');
