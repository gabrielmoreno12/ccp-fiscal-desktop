// RISK-013: load the real Bridge service worker and prove a pgdas-v2 job is reported.
// Also proves a missing Reinf module cannot block PGDAS.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const EXT = path.join(__dirname, '..', 'chrome-bridge');
const JOB = {
  id: 'a'.repeat(32),
  mode: 'pgdas-v2',
  cnpj: '12345678000199',
  companyName: 'Empresa Teste',
  period: '12/2026',
  regime: 'competencia',
  annex: 'III',
  factor: false,
  allowRectification: true,
  revenue: '1000.00',
  das: '60.00',
  expires: Date.now() / 1000 + 900,
  fingerprint: 'x',
  desktopRequired: true,
};

function loadWorker({missingReinf = false} = {}) {
  const calls = [];
  const stored = {enabled: true};
  const listeners = {alarm: [], startup: [], install: [], storage: []};
  const event = bucket => ({addListener(fn) { listeners[bucket].push(fn); }});
  const manifest = JSON.parse(fs.readFileSync(path.join(EXT, 'manifest.json'), 'utf8'));
  const context = {
    URL, Date, console, setTimeout, clearTimeout,
    chrome: {
      storage: {
        local: {
          async get(keys) {
            if (keys == null) return {...stored};
            const list = Array.isArray(keys) ? keys : [keys];
            return Object.fromEntries(list.map(k => [k, stored[k]]));
          },
          async set(obj) { Object.assign(stored, obj); },
          async remove(key) {
            for (const k of Array.isArray(key) ? key : [key]) delete stored[k];
          },
        },
        onChanged: event('storage'),
      },
      runtime: {
        onInstalled: event('install'),
        onStartup: event('startup'),
        onMessage: {addListener() {}},
        getURL: s => 'chrome-extension://fixture/' + s,
        getManifest: () => manifest,
        async sendNativeMessage(_name, msg) {
          calls.push(msg);
          switch (msg.action) {
            case 'job-poll':
              return {job: JOB, status: null, docs: []};
            case 'job-progress':
              return {ok: true};
            case 'reinf-pdf-capability-poll':
              return {request: null};
            case 'reinf-pdf-poll':
              return {job: null};
            case 'reinf-pdf-cleanup':
              return {ok: true, removed: 0};
            case 'poll':
              return {command: null};
            default:
              return {ok: true};
          }
        },
        connectNative() {
          return {
            onMessage: {addListener() {}},
            onDisconnect: {addListener() {}},
            disconnect() {},
            postMessage() {},
          };
        },
      },
      downloads: {
        onChanged: {addListener() {}},
        onDeterminingFilename: {addListener() {}},
        async search() { return []; },
      },
      tabs: {
        onUpdated: {addListener() {}},
        onCreated: {addListener() {}},
        async query() { return []; },
        async get() { return null; },
      },
      alarms: {
        async get() { return true; },
        create() {},
        onAlarm: event('alarm'),
      },
      scripting: {async executeScript() { return [{result: null}]; }},
      windows: {async create() { return {id: 1}; }, async update() {}},
    },
  };
  context.importScripts = name => {
    if (missingReinf) throw new Error('Failed to load ' + name);
    const file = path.join(EXT, name);
    vm.runInContext(fs.readFileSync(file, 'utf8'), context, {filename: file});
  };
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(path.join(EXT, 'background.js'), 'utf8'), context, {
    filename: path.join(EXT, 'background.js'),
  });
  return {calls, stored, listeners, context};
}

async function drive(worker) {
  for (const fn of worker.listeners.startup) await fn();
  // Alarm listeners fire pollControl without returning its promise; await the
  // real cycle so job-progress is observed before assertions.
  const cycle = vm.runInContext('pollControl()', worker.context);
  const started = Date.now();
  while (Date.now() - started < 2000) {
    if (worker.calls.some(c => c.action === 'job-progress' && c.stage === 'received')) break;
    await new Promise(r => setTimeout(r, 20));
  }
  await Promise.race([cycle, new Promise(r => setTimeout(r, 50))]);
}

test('SW real 0.13.x inicia runJob pgdas-v2 e grava job-status', async () => {
  const worker = loadWorker();
  await drive(worker);
  const progress = worker.calls.filter(c => c.action === 'job-progress');
  assert.ok(worker.calls.some(c => c.action === 'job-poll'), 'job-poll must run');
  assert.ok(progress.some(c => c.id === JOB.id && c.stage === 'received'),
    'pgdas-v2 job must be reported as received');
  assert.equal(worker.stored.pilot && worker.stored.pilot.id, JOB.id);
});

test('falha ao carregar reinf_pdf.js não impede o job PGDAS', async () => {
  const worker = loadWorker({missingReinf: true});
  await drive(worker);
  assert.ok(worker.calls.some(c => c.action === 'job-progress' && c.stage === 'received'));
  assert.equal(worker.stored.pilot && worker.stored.pilot.id, JOB.id);
});
