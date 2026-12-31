// RISK-013: service-worker restart must not loop chrome.runtime.reload().
// reload() terminates the context; storage persists across boots.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const EXT = path.join(__dirname, '..', 'chrome-bridge');
const JOB = {
  id: 'a'.repeat(32), mode: 'pgdas-v2', cnpj: '12345678000199',
  period: '12/2026', regime: 'competencia', annex: 'III', factor: false,
  revenue: '1000.00', das: '60.00', expires: Date.now() / 1000 + 900,
  desktopRequired: true,
};

function boot(stored, env) {
  let reloads = 0;
  const calls = [];
  const context = {
    URL, Date, console, setTimeout, clearTimeout,
    fetch: async () => ({json: async () => ({version: env.disk})}),
    chrome: {
      storage: {
        local: {
          async get(keys) {
            const list = Array.isArray(keys) ? keys : [keys];
            return Object.fromEntries(list.map(k => [k, stored[k]]));
          },
          async set(obj) { Object.assign(stored, obj); },
          async remove(key) { for (const k of Array.isArray(key) ? key : [key]) delete stored[k]; },
        },
        onChanged: {addListener() {}},
      },
      runtime: {
        onInstalled: {addListener() {}},
        onStartup: {addListener() {}},
        onUpdateAvailable: {addListener() {}},
        onMessage: {addListener() {}},
        getURL: s => s,
        getManifest: () => ({version: env.running}),
        reload() {
          reloads += 1;
          context.__dead = true;
          throw new Error('SW terminated');
        },
        async sendNativeMessage(_name, msg) {
          if (context.__dead) return new Promise(() => {});
          calls.push(msg);
          if (msg.action === 'installed-version') {
            return {version: env.installed, folder: 'C:/ext', active: true, fingerprint: env.fingerprint};
          }
          if (msg.action === 'job-poll') return {job: JOB, status: null, docs: []};
          if (msg.action === 'job-progress') return {ok: true};
          if (msg.action === 'reinf-pdf-cleanup') return {ok: true, removed: 0};
          if (msg.action === 'reinf-pdf-capability-poll') return {request: null};
          if (msg.action === 'reinf-pdf-poll') return {job: null};
          if (msg.action === 'poll') return {command: null};
          return {ok: true};
        },
        connectNative() {
          return {onMessage: {addListener() {}}, onDisconnect: {addListener() {}}, disconnect() {}, postMessage() {}};
        },
      },
      downloads: {onChanged: {addListener() {}}, onDeterminingFilename: {addListener() {}}, async search() { return []; }},
      tabs: {onUpdated: {addListener() {}}, onCreated: {addListener() {}}, async query() { return []; }, async get() { return null; }},
      alarms: {async get() { return true; }, create() {}, onAlarm: {addListener() {}}},
      scripting: {async executeScript() { return [{result: null}]; }},
      windows: {async create() { return {id: 1}; }, async update() {}},
    },
  };
  context.importScripts = name => {
    if (!env.reinf) throw new Error('missing ' + name);
    vm.runInContext(fs.readFileSync(path.join(EXT, name), 'utf8'), context, {filename: name});
  };
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(path.join(EXT, 'background.js'), 'utf8'), context, {filename: 'background.js'});
  return {context, calls, reloads: () => reloads, dead: () => Boolean(context.__dead)};
}

async function boots(stored, env, n = 6) {
  let reloads = 0;
  let reachedJob = false;
  for (let i = 0; i < n; i++) {
    const worker = boot(stored, env);
    await new Promise(r => setTimeout(r, 40));
    reloads += worker.reloads();
    if (!worker.dead()) {
      try { await vm.runInContext('pollControl()', worker.context); } catch {}
      if (worker.calls.some(c => c.action === 'job-progress' && c.stage === 'received')) reachedJob = true;
    }
  }
  return {reloads, reachedJob, stored};
}

test('A: update de fingerprint não entra em laço e o PGDAS chega ao runJob', async () => {
  const stored = {enabled: true, bridgeFingerprint: 'F1'};
  const result = await boots(stored, {
    running: '0.13.2', disk: '0.13.2', installed: '0.13.2', fingerprint: 'F2', reinf: true,
  });
  assert.ok(result.reloads <= 2, 'no máximo 2 reloads em 6 boots, veio ' + result.reloads);
  assert.ok(result.reloads >= 1, 'a atualização precisa recarregar ao menos uma vez');
  assert.equal(stored.bridgeFingerprint, 'F2');
  assert.ok(result.reachedJob, 'depois do reload o job PGDAS deve chegar ao runJob');
});

test('B: falha de reinf_pdf.js não recarrega e o PGDAS segue', async () => {
  const stored = {enabled: true, bridgeFingerprint: 'F'};
  const result = await boots(stored, {
    running: '0.13.1', disk: '0.13.1', installed: '0.13.1', fingerprint: 'F', reinf: false,
  });
  assert.equal(result.reloads, 0);
  assert.ok(result.reachedJob, 'PGDAS deve chegar ao runJob sem o módulo Reinf');
});

test('C: pasta carregada diferente de extension-update avisa e não recarrega', async () => {
  const stored = {enabled: true, bridgeFingerprint: 'F'};
  const result = await boots(stored, {
    running: '0.13.0', disk: '0.13.0', installed: '0.13.1', fingerprint: 'F', reinf: true,
  });
  assert.equal(result.reloads, 0);
  assert.ok(String(stored.status || '').includes('Carregue a pasta do Desktop'));
  assert.ok(result.reachedJob, 'PGDAS deve chegar ao runJob no caso C');
});

test('controle: versão e fingerprint iguais não recarregam', async () => {
  const stored = {enabled: true, bridgeFingerprint: 'F'};
  const result = await boots(stored, {
    running: '0.13.1', disk: '0.13.1', installed: '0.13.1', fingerprint: 'F', reinf: true,
  });
  assert.equal(result.reloads, 0);
  assert.ok(result.reachedJob);
});

test('reload que não atualiza a versão para após o limite e o PGDAS segue', async () => {
  const stored = {enabled: true, bridgeFingerprint: 'F'};
  const result = await boots(stored, {
    running: '0.13.1', disk: '0.13.2', installed: '0.13.2', fingerprint: 'F2', reinf: true,
  });
  assert.ok(result.reloads <= 2, 'limite de tentativas deve impedir laço, veio ' + result.reloads);
  assert.ok(result.reloads >= 1);
  assert.ok(result.reachedJob, 'após esgotar tentativas o pollControl deve chegar ao runJob');
});

test('marcador de tentativa fica gravado antes do reload encerrar o SW', async () => {
  const stored = {enabled: true, bridgeFingerprint: 'F1'};
  const worker = boot(stored, {
    running: '0.13.2', disk: '0.13.2', installed: '0.13.2', fingerprint: 'F2', reinf: true,
  });
  await new Promise(r => setTimeout(r, 40));
  assert.equal(worker.reloads(), 1);
  assert.equal(stored.bridgeFingerprint, 'F2');
  assert.ok(stored.reloadAttempts);
  assert.equal(stored.reloadAttempts['F2|0.13.2'], 1);
});
