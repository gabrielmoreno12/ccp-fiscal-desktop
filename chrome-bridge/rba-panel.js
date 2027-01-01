'use strict';

const PGDAS = 'https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx?id=10009&origem=menu';
const PORTAL = 'cav.receita.fazenda.gov.br';
const SIMPLES = 'sinac.cav.receita.fazenda.gov.br';
const KEY = 'ccp-rba-collection';
let period = '';
const ui = Object.fromEntries([...document.querySelectorAll('[id]')].map(el => [el.id, el]));
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
let batch = [];
let running = false;
let stopped = false;

// Executado no DOM visível das páginas oficiais, dentro da sessão do usuário.
function portalPage(step, cnpj, period) {
  if(!/^(0[1-9]|1[0-2])\/\d{4}$/.test(period))return null;
  const [month,year]=period.split('/');
  const compact=year+month;
  const normal = value => String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = el => el && el.getClientRects().length && !el.disabled
    && getComputedStyle(el).visibility === 'visible';
  const text = document.body?.innerText || '';
  const actions = 'a,button,input[type=button],input[type=submit]';
  const label = el => normal(el.innerText || el.value || el.title);
  const controls = (root, pattern) => [...root.querySelectorAll(actions)]
    .filter(el => visible(el) && pattern.test(label(el)));
  const profile = text.match(/Procurador de:\s*(\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2})/i);
  const titular = text.match(/Titular[^\r\n]*?:\s*(\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2})/i);
  const digits = value => value?.replace(/\D/g, '') || '';
  const automation=/suspeita.*acesso automatizado|acesso automatizado.*suspeita/i.test(normal(text));
  const fill = (field, value) => {
    field.focus();
    field.value = value;
    for (const type of ['input', 'change']) field.dispatchEvent(new Event(type, {bubbles: true}));
    return digits(field.value) === value;
  };

  if (location.hostname === 'cav.receita.fazenda.gov.br') {
    if (step === 'profile') {
      return {kind: 'profile', current: digits(profile?.[1] || titular?.[1]),
        titular: digits(titular?.[1]), automation, pgdas: new URL(location.href).searchParams.get('id') === '10009'};
    }
    if (step === 'open-profile') {
      const button = document.getElementById('btnPerfil');
      if (visible(button)) {
        button.click();
        return {kind: 'clicked'};
      }
    }
    if (step === 'switch-profile') {
      if(automation){
        const ok=controls(document,/^ok$/);
        if(ok.length===1){ok[0].click();return {kind:'dismissed'};}
      }
      if (digits(titular?.[1]) === cnpj && profile) {
        const titularButton=controls(document,/^titular$/);
        if(titularButton.length===1){titularButton[0].click();return {kind:'clicked'};}
        return {kind:'manual-titular'};
      }
      const field = document.getElementById('txtNIPapel2');
      if (!visible(field) || field.readOnly || !/^\d{14}$/.test(cnpj)) return null;
      for (let parent = field.parentElement, depth = 0; parent && depth < 6;
        parent = parent.parentElement, depth++) {
        const buttons = controls(parent, /^alterar$/);
        if (buttons.length > 1) break;
        if (buttons.length === 1 && fill(field, cnpj)) {
          buttons[0].click();
          return {kind: 'clicked'};
        }
      }
    }
    if(/suspeita.*acesso automatizado|acesso automatizado.*suspeita/i.test(normal(text)))
      return {kind:'automation'};
    return null;
  }

  if (location.hostname !== 'sinac.cav.receita.fazenda.gov.br'
      || !/\/pgdasd2018\.app(?:\/|$)/i.test(location.pathname)) return null;
  if (/\/captcha\/?$/i.test(location.pathname) || /entrada\s*-\s*captcha/i.test(text)) {
    return {kind: 'captcha'};
  }
  if (step === 'open-query') {
    const year = document.getElementById('ano');
    if (visible(year)) return {kind: 'year-form'};
    const consult = controls(document, /^consultar declaracoes$/);
    if (consult.length === 1 && consult[0].matches('a[href]')
      && new URL(consult[0].href).origin === location.origin
      && /\/Consulta\/?$/i.test(new URL(consult[0].href).pathname)) {
      consult[0].click();
      return {kind: 'clicked'};
    }
    const monthly = controls(document, /^[^a-z]*declaracao mensal$/);
    if (monthly.length === 1) {
      monthly[0].click();
      return {kind: 'clicked'};
    }
  }
  if (step === 'submit-year') {
    const year = document.getElementById('ano');
    if (!visible(year) || year.readOnly) return null;
    const form = year.form || year.closest('form');
    const buttons = controls(form || document, /^consultar$/);
    if (buttons.length === 1 && fill(year, period.slice(3))) {
      buttons[0].click();
      return {kind: 'clicked'};
    }
  }
  if (step === 'read-year' && new RegExp('exibindo dados das declaracoes de '+year+'\\b').test(normal(text))) {
    const candidates = [];
    for (const anchor of document.querySelectorAll('a[href]')) {
      const url = new URL(anchor.href);
      if (!visible(anchor) || url.origin !== location.origin
          || !/\/Consulta\/Declaracao\/?$/i.test(url.pathname)) continue;
      const number = url.searchParams.get('idDeclaracao') || '';
      if (!number.startsWith(cnpj.slice(0, 8) + compact) || !/^\d{17}$/.test(number)) continue;
      const row = anchor.closest('tr');
      if (!row || !/declaracao (original|retificadora)/.test(normal(row.innerText))) continue;
      const date = row.innerText.match(/(\d{2})\/(\d{2})\/(\d{4})\s+(\d{2}):(\d{2}):(\d{2})/);
      if (!date) return {kind: 'ambiguous'};
      const [, day, month, year, hour, minute, second] = date;
      candidates.push({number, date: date[0], order: year + month + day + hour + minute + second,
        url: url.href});
    }
    candidates.sort((a, b) => b.order.localeCompare(a.order) || b.number.localeCompare(a.number));
    if (candidates.some(c => c.number > candidates[0].number ||
        (c.number === candidates[0].number && c.order !== candidates[0].order))) return {kind:'ambiguous'};
    if (candidates.length) return {kind: 'declaration', ...candidates[0]};
    const monthVisible = new RegExp('(?:PA\\s*'+period+'|declaracao\\s+original)','i').test(text);
    if (new RegExp('PA\\s*'+period,'i').test(text)) return {kind: 'ambiguous'};
    if (/nao existem declaracoes transmitidas/.test(normal(text))
      || monthVisible || new RegExp('PA\\s+\\d{2}/'+year+'\\b').test(text)) return {kind: 'missing'};
  }
  return null;
}

function report(status) {
  ui.status.textContent = status;
}

function render() {
  ui.empresas.replaceChildren(...batch.map(item => {
    const line = document.createElement('tr');
    for (const value of [item.name, item.cnpj, item.status || 'Na fila']) {
      const cell = line.insertCell();
      cell.textContent = value;
    }
    return line;
  }));
  ui.coletar.disabled = running || !batch.length;
  ui.fila.disabled = running;
  ui.reiniciar.disabled = running || !batch.length;
  ui.portal.disabled = running;
  ui.pular.disabled = running || !batch.some(item => !item.done);
  ui.pausar.disabled = !running;
  ui.exportar.disabled = !batch.length;
}

async function save() {
  await chrome.storage.local.set({[KEY]: {period,batch}});
  render();
}

async function listTabs() {
  const previous = ui.portal.value;
  const tabs = await chrome.tabs.query({url: PREFIX});
  ui.portal.replaceChildren(...tabs.map(tab => new Option(tab.title || 'e-CAC', tab.id)));
  if (tabs.some(tab => String(tab.id) === previous)) ui.portal.value = previous;
  if (!tabs.length) report('Abra o e-CAC no Chrome, autentique-se e atualize a lista de abas.');
}

const PREFIX = 'https://' + PORTAL + '/*';

async function probe(tabId, step, cnpj, host = PORTAL) {
  const frames = await chrome.webNavigation.getAllFrames({tabId});
  const frame = frames?.find(item => {
    try { return new URL(item.url).host === host; } catch { return false; }
  });
  if (!frame) return null;
  try {
    const [response] = await chrome.scripting.executeScript({
      target: {tabId, frameIds: [frame.frameId]}, func: portalPage, args: [step, cnpj, period]
    });
    return response?.result;
  } catch (error) {
    if (/removed|no frame|cannot access|document/i.test(error.message)) return null;
    throw error;
  }
}

async function waitFor(check, message, seconds = 22) {
  const deadline = Date.now() + seconds * 1000;
  while (!stopped && Date.now() < deadline) {
    await chrome.storage.local.set({rbaCollecting:Date.now()});
    const result = await check();
    if (result) return result;
    await pause(550);
  }
  throw new Error(stopped ? 'Coleta pausada pelo usuário.' : message);
}

async function focusPortal(tabId) {
  const tab = await chrome.tabs.update(tabId, {active: true});
  await chrome.windows.update(tab.windowId, {focused: true});
}

async function collect(tabId, item) {
  const {cnpj} = item;
  const profile = () => probe(tabId, 'profile', cnpj);
  let context = await waitFor(async () => {
    const value = await profile();
    return value?.current ? value : null;
  }, 'Sessão ou perfil do procurador indisponível.');
  const switched = context.current !== cnpj;
  if (switched) {
    await waitFor(() => probe(tabId, 'open-profile', cnpj), 'Controle Alterar perfil indisponível.');
    for(let attempt=0;attempt<4;attempt++){
      const switchedResult=await waitFor(()=>probe(tabId,'switch-profile',cnpj),'Campo ou botão de procurador não identificado.');
      if(switchedResult.kind==='dismissed'){
        await waitFor(async()=>!(await profile())?.automation, 'Confira o aviso do e-CAC e retome.');
        const retry=await waitFor(()=>probe(tabId,'switch-profile',cnpj),'Confira a troca de perfil e retome.');
        if(retry.kind!=='clicked')throw new Error('Confira a troca de perfil e retome.');
      }
      if(switchedResult.kind==='manual-titular')throw new Error('Selecione Titular no e-CAC e retome.');
      context=await waitFor(async()=>{
        const value=await profile();
        return value?.current===cnpj||value?.automation?value:null;
      },'O e-CAC não confirmou o CNPJ. Verifique a sessão ou procuração e retome.');
      if(context.current===cnpj&&!context.automation)break;
      if(!context.automation||attempt===3)throw new Error('Troca de perfil recusada. Confira a sessão e retome.');
      await pause(3000);
      if(stopped)throw new Error('Coleta pausada pelo usuário.');
    }
  }
  if (switched || !context.pgdas) {
    await chrome.tabs.update(tabId, {url: PGDAS});
    await waitFor(async () => (await chrome.tabs.get(tabId)).status === 'complete',
      'O PGDAS-D ainda não terminou de carregar.');
  }

  let view = await waitFor(() => probe(tabId, 'open-query', cnpj, SIMPLES),
    'Menu do PGDAS-D indisponível.');
  for (let count = 0; view.kind === 'clicked' && count < 3; count++) {
    await pause(1000);
    view = await waitFor(() => probe(tabId, 'open-query', cnpj, SIMPLES),
      'Menu Consultar Declarações indisponível.');
  }
  if (view.kind === 'captcha') throw new Error('Conclua a verificação no PGDAS-D e retome neste painel.');
  if (view.kind !== 'year-form') throw new Error('Formulário de consulta não identificado.');

  const current = await profile();
  if (current?.current !== cnpj) throw new Error('O perfil mudou antes da consulta.');
  if (!await probe(tabId, 'read-year', cnpj, SIMPLES)) {
    await waitFor(() => probe(tabId, 'submit-year', cnpj, SIMPLES), 'Filtro de ano não disponível.');
  }
  const result = await waitFor(() => probe(tabId, 'read-year', cnpj, SIMPLES),
    'O PGDAS-D não confirmou o resultado de ano selecionado.');
  if (result.kind === 'missing') return {missing:true,status: 'Sem declaração transmitida para competência selecionada'};
  if (result.kind !== 'declaration') throw new Error('A declaração de competência selecionada não pôde ser identificada com segurança.');

  const confirmed = await profile();
  if (confirmed?.current !== cnpj) throw new Error('O perfil mudou antes do download.');
  if (stopped) throw new Error('Coleta pausada pelo usuário.');
  item.number = result.number;
  item.transmission = result.date;
  await save();
  const filename = 'Conferencia-PGDAS-'+period.replace('/','-')+'/PGDASD-DECLARACAO-' + result.number + '.pdf';
  const id = await chrome.downloads.download({url: result.url, filename, conflictAction: 'uniquify'});
  await waitFor(async () => {
    const [download] = await chrome.downloads.search({id});
    if (download?.state === 'interrupted') {
      throw new Error('Download interrompido. Abra a declaração na coluna Declaração e confira se o PDF foi salvo.');
    }
    return download?.state === 'complete';
  }, 'Download ainda não confirmado. Verifique a lista de downloads.', 65);
  return {status: 'PDF baixado', number: result.number, transmission: result.date};
}

ui.fila.addEventListener('change', async () => {
  try {
    const file = ui.fila.files[0];
    if (!file) return;
    const loaded = JSON.parse((await file.text()).replace(/^\uFEFF/, ''));
    if (!/^(0[1-9]|1[0-2])\/\d{4}$/.test(loaded.period) || !Array.isArray(loaded.empresas)
        || !loaded.empresas.length || loaded.empresas.some(row => !/^\d{14}$/.test(row.cnpj))) {
      throw new Error('Selecione o arquivo da fila RBA gerado pelo Desktop.');
    }
    const previous = new Map((loaded.period===period?batch:[]).map(item => [item.cnpj, item]));
    period=loaded.period;
    batch = [...new Map(loaded.empresas.map(row => [row.cnpj, row])).values()]
      .map(row => ({...previous.get(row.cnpj), cnpj: row.cnpj, name: String(row.name || row.cnpj)}));
    await save();
    report(batch.length + ' CNPJ(s) na fila.');
  } catch (error) { report(error.message); }
});

ui.reiniciar.addEventListener('click', async () => {
  if(running || !confirm('Consultar novamente todas as empresas desta fila?'))return;
  batch=batch.map(({name,cnpj})=>({name,cnpj}));
  await save();
  report('Fila reiniciada. Inicie a consulta para buscar retificações.');
});
ui.coletar.addEventListener('click', () =>
  navigator.locks.request('ccp-portal',{ifAvailable:true}, lock=>
    lock ? runCollection() : report('A Bridge está em uso. Retome após a operação atual.')));

async function runCollection() {
  const tabId = Number(ui.portal.value);
  if (!tabId) return report('Selecione a aba autenticada do e-CAC.');
  const {pilot}=await chrome.storage.local.get('pilot');
  if(pilot&&pilot.expires>Date.now()/1000&&!['complete','cancelled','skipped','blocked','identity','unknown','existing','payroll','divergent'].includes(pilot.stage))
    return report('Finalize ou encerre o envio ativo no Desktop antes da consulta RBA.');
  let item;
  running = true;
  await chrome.storage.local.set({rbaCollecting:Date.now()});
  stopped = false;
  render();
  try {
    for (item of batch.filter(row => !row.done)) {
      if (stopped) break;
      report('Consultando ' + item.name + ' (' + item.cnpj + ')…');
      Object.assign(item, await collect(tabId, item), {done: true});
      await save();
    }
    report(stopped ? 'Coleta pausada.' : 'Fila processada. Importe os PDFs baixados na Conferência RBA do Desktop.');
  } catch (error) {
    item.status = error.message;
    await save();
    report(item.name + ' — ' + error.message);
    if (!stopped) await focusPortal(tabId).catch(() => {});
  } finally {
    running = false;
    await chrome.storage.local.remove('rbaCollecting');
    render();
  }
}

ui.pausar.addEventListener('click', () => {
  stopped = true;
  report('Pausa solicitada.');
});
ui.pular.addEventListener('click', async () => {
  const item = batch.find(row => !row.done);
  if (!item) return;
  item.done = true;
  item.status = item.status || 'Pendente por decisão do operador';
  await save();
  report(item.name + ' marcado como pendente. Clique em retomar para seguir.');
});
ui.atualizar.addEventListener('click', listTabs);
ui.exportar.addEventListener('click', async () => {
  const blob = new Blob([JSON.stringify({period, empresas: batch}, null, 2)],
    {type: 'application/json'});
  const url = URL.createObjectURL(blob);
  try {
    await chrome.downloads.download({url, filename: 'Conferencia-PGDAS-'+period.replace('/','-')+'/andamento.json',
      conflictAction: 'overwrite'});
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
});

(async () => {
  const saved=(await chrome.storage.local.get(KEY))[KEY];
  period=saved?.period||'';batch=saved?.batch||[];
  render();
  await listTabs();
})().catch(error => report(error.message));
