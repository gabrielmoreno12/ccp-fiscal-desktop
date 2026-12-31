// RISK-013: leftover Reinf PDF requests must not block the PGDAS poll.
// Must fail on develop/bridge-estabilidade-012 (5b3f7d83) before the fix.
// Run: node --test tests/test_risk013_reinf_pgdas.js
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const code = fs.readFileSync(__dirname + '/../chrome-bridge/background.js', 'utf8');
const CAPABILITY_ID = 'a'.repeat(32);
const JOB_ID = 'b'.repeat(32);
const PGDAS_ID = 'c'.repeat(32);

function clock(startMs) {
  let now = startMs;
  class FakeDate extends Date {
    constructor(...args) {
      if (args.length) super(...args);
      else super(now);
    }
    static now() { return now; }
  }
  return {
    Date: FakeDate,
    now: () => now,
    advance(seconds) { now += seconds * 1000; },
    seconds: () => now / 1000,
  };
}

function fixture({capability, job, pgdasJob = null, nowMs = 1_700_000_000_000} = {}) {
  const time = clock(nowMs);
  const calls = [];
  const stored = {enabled: true};
  const event = () => ({addListener() {}});
  const chrome = {
    storage: {
      local: {
        async get(keys) {
          const list = Array.isArray(keys) ? keys : [keys];
          return Object.fromEntries(list.map(k => [k, stored[k]]));
        },
        async set(obj) { Object.assign(stored, obj); },
        async remove(k) { delete stored[k]; },
      },
      onChanged: event(),
    },
    runtime: {
      onInstalled: event(), onStartup: event(), onMessage: event(),
      getURL: s => 'chrome-extension://fixture/' + s,
      getManifest: () => ({version: '0.13.1'}),
      async sendNativeMessage(_name, msg) {
        calls.push(msg.action);
        switch (msg.action) {
          case 'job-poll':
            return {job: pgdasJob, status: pgdasJob ? {stage: 'received'} : null, docs: []};
          case 'job-progress':
            return {ok: true};
          case 'reinf-pdf-capability-poll':
            return {request: capability};
          case 'reinf-pdf-capability-result':
            return {ok: true};
          case 'reinf-pdf-poll':
            return {job: job || null};
          case 'reinf-pdf-result':
            return {ok: true};
          case 'poll':
            return {command: 'ping', id: PGDAS_ID};
          case 'ack':
            return {ok: true};
          default:
            return {ok: true};
        }
      },
    },
    downloads: {onChanged: event(), onDeterminingFilename: event(), async search() { return []; }},
    tabs: {
      onUpdated: event(), onCreated: event(),
      async query() { return []; },
      async get() { return null; },
    },
    alarms: {create() {}, onAlarm: event(), async get() { return true; }},
    scripting: {async executeScript() { return [{result: null}]; }},
    windows: {async create() { return {}; }, async update() {}},
  };
  const context = {
    chrome, URL, Date: time.Date, console, setTimeout: fn => fn(),
    importScripts() {},
  };
  vm.createContext(context);
  vm.runInContext(code, context);
  return {calls, stored, context, time};
}

async function poll(x) {
  await vm.runInContext('pollControl()', x.context);
}

test('capability pendente não impede o poll do PGDAS no mesmo ciclo', async () => {
  const x = fixture({
    capability: {id: CAPABILITY_ID, done: false, created: 1_700_000_000, timeout: 8},
  });
  await poll(x);
  assert.ok(x.calls.includes('poll'), 'PGDAS poll must run even with a pending Reinf capability');
  assert.ok(x.calls.includes('ack'), 'PGDAS command must be acknowledged');
});

test('capability já respondida não impede o poll do PGDAS', async () => {
  const x = fixture({
    capability: {id: CAPABILITY_ID, done: false, created: 1_700_000_000, timeout: 8},
  });
  await poll(x);
  x.calls.length = 0;
  await poll(x);
  assert.ok(x.calls.includes('poll'), 'answered capability id must be ignored on the next cycle');
  assert.equal(x.calls.filter(a => a === 'reinf-pdf-capability-result').length, 0);
});

test('capability expirada é ignorada e o poll do PGDAS segue', async () => {
  const created = 1_700_000_000;
  const x = fixture({
    capability: {id: CAPABILITY_ID, done: false, created, timeout: 8},
    nowMs: (created + 8 + 2.5) * 1000,
  });
  await poll(x);
  assert.ok(x.calls.includes('poll'), 'expired capability must not block PGDAS poll');
  assert.equal(x.calls.filter(a => a === 'reinf-pdf-capability-result').length, 0);
});

test('job Reinf já respondido ou expirado não impede o poll do PGDAS', async () => {
  const answered = fixture({
    job: {id: JOB_ID, done: true, created: 1_700_000_000, timeout: 150},
  });
  await poll(answered);
  assert.ok(answered.calls.includes('poll'));
  assert.equal(answered.calls.filter(a => a === 'reinf-pdf-result').length, 0);

  const expired = fixture({
    job: {id: JOB_ID, done: false, created: 1_700_000_000, timeout: 150},
    nowMs: (1_700_000_000 + 150 + 2.5) * 1000,
  });
  await poll(expired);
  assert.ok(expired.calls.includes('poll'));
  assert.equal(expired.calls.filter(a => a === 'reinf-pdf-result').length, 0);
});

test('job PGDAS ativo continua sendo atendido com capability Reinf pendente', async () => {
  const pgdasJob = {
    id: 'd'.repeat(32), cnpj: '12345678000199', period: '11/2026',
    revenue: '1000.00', das: '60.00', factor: false, annex: 'III',
    regime: 'competencia', mode: 'pgdas-v2', expires: 1_700_000_000 + 600,
  };
  const x = fixture({
    capability: {id: CAPABILITY_ID, done: false, created: 1_700_000_000, timeout: 8},
    pgdasJob,
  });
  await poll(x);
  assert.ok(x.calls.includes('job-poll'));
  assert.ok(x.calls.includes('job-progress'), 'active PGDAS job must still be reported');
});
