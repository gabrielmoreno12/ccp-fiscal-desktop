// RISK-013: unpacked extension must reload itself after extension-update.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const EXT = path.join(__dirname, '..', 'chrome-bridge');

function loadWorker({running = '0.13.0', disk = '0.13.1', fingerprint = 'new', storedFingerprint = 'old', reinf = true, stage = null} = {}) {
  const calls = [];
  let reloads = 0;
  const stored = {
    enabled: true,
    bridgeFingerprint: storedFingerprint,
    pilot: stage ? {id: 'a'.repeat(32), stage, expires: Date.now() / 1000 + 600} : undefined,
  };
  const listeners = {alarm: [], startup: [], install: [], update: []};
  const event = bucket => ({addListener(fn) { listeners[bucket].push(fn); }});
  const context = {
    URL, Date, console, setTimeout, clearTimeout,
    fetch: async () => ({json: async () => ({version: disk})}),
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
        onInstalled: event('install'),
        onStartup: event('startup'),
        onUpdateAvailable: event('update'),
        onMessage: {addListener() {}},
        getURL: s => 'chrome-extension://fixture/' + s,
        getManifest: () => ({version: running}),
        reload() { reloads += 1; },
        async sendNativeMessage(_name, msg) {
          calls.push(msg.action);
          if (msg.action === 'installed-version') {
            return {version: disk, folder: 'C:/ext', active: Boolean(stage), fingerprint};
          }
          if (msg.action === 'job-poll') return {job: null, status: stage ? {stage} : null, docs: []};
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
      tabs: {onUpdated: {addListener() {}}, onCreated: {addListener() {}}, async query() { return []; }},
      alarms: {async get() { return true; }, create() {}, onAlarm: event('alarm')},
      scripting: {async executeScript() { return [{result: null}]; }},
      windows: {async create() { return {id: 1}; }, async update() {}},
    },
  };
  context.importScripts = name => {
    if (!reinf) throw new Error('missing ' + name);
    vm.runInContext(fs.readFileSync(path.join(EXT, name), 'utf8'), context, {filename: name});
  };
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(path.join(EXT, 'background.js'), 'utf8'), context, {filename: 'background.js'});
  return {calls, stored, listeners, context, reloads: () => reloads};
}

async function flush() {
  await new Promise(r => setTimeout(r, 30));
}

test('SW recarrega quando o manifest em disco é mais novo', async () => {
  const worker = loadWorker({running: '0.13.0', disk: '0.13.1'});
  await flush();
  await vm.runInContext('ensureExtensionFresh()', worker.context);
  assert.ok(worker.reloads() >= 1);
});

test('SW recarrega com job PGDAS aguardando, mas não durante submitting', async () => {
  const waiting = loadWorker({running: '0.13.0', disk: '0.13.1', stage: 'waiting'});
  await flush();
  await vm.runInContext('ensureExtensionFresh()', waiting.context);
  assert.ok(waiting.reloads() >= 1);

  const submitting = loadWorker({running: '0.13.0', disk: '0.13.1', stage: 'submitting'});
  await vm.runInContext('ensureExtensionFresh()', submitting.context);
  assert.equal(submitting.reloads(), 0);
});

test('SW não recarrega quando versão e fingerprint conferem', async () => {
  const worker = loadWorker({
    running: '0.13.1', disk: '0.13.1', fingerprint: 'same', storedFingerprint: 'same',
  });
  await vm.runInContext('ensureExtensionFresh()', worker.context);
  assert.equal(worker.reloads(), 0);
});

test('onUpdateAvailable recarrega a extensão unpacked quando seguro', async () => {
  const worker = loadWorker({running: '0.13.1', disk: '0.13.1', fingerprint: 'same', storedFingerprint: 'same'});
  assert.equal(worker.listeners.update.length, 1);
  await worker.listeners.update[0]();
  await flush();
  assert.equal(worker.reloads(), 1);
});

test('popup check-update recarrega mesmo com job ativo se a versão divergir', async () => {
  const code = fs.readFileSync(path.join(EXT, 'check-update.js'), 'utf8');
  let reloads = 0;
  const hints = [];
  const context = {
    document: {
      body: {prepend(node) { hints.push(node); }},
      createElement() { return {style: {}}; },
    },
    fetch: async () => ({json: async () => ({version: '0.13.1'})}),
    chrome: {
      runtime: {
        getManifest: () => ({version: '0.13.0'}),
        getURL: s => s,
        reload() { reloads += 1; },
        async sendNativeMessage(_name, msg) {
          if (msg.action === 'installed-version') return {version: '0.13.1', folder: 'C:/ext', active: true};
          if (msg.action === 'job-poll') return {job: {id: 'a'.repeat(32)}, status: {stage: 'waiting'}};
          return {ok: true};
        },
      },
    },
  };
  vm.createContext(context);
  vm.runInContext(code, context);
  await flush();
  assert.equal(reloads, 1);
  assert.equal(hints.length, 0);
});
