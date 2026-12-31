// Run with node --test tests/test_bridge_flow.js. No network or Chrome profile.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const code=fs.readFileSync(__dirname+'/../chrome-bridge/background.js','utf8');
const job={cnpj:'12345678000199',period:'11/2026',revenue:'1000.00',das:'60.00',factor:false,
  expires:Date.now()/1000+600,mode:'pgdas-v2',annex:'III',regime:'competencia',id:'fixture'};
const header='CNPJ da Matriz 12.345.678/0001-99 Declaração Original Período de Apuração 11/2026 Regime Competência ';
const activity='Não sujeitos ao fator “r” e tributados pelo Anexo III, sem retenção/substituição tributária de ISS, com ISS devido ao próprio Município';
const summary=header+'Resumo da Declaração no Simples Nacional - Valor Devido por Tributo';
function fixture(){
  const clicks=[];
  const element=(innerText,extra={})=>({innerText,getClientRects:()=>[1],getAttribute:()=>null,closest:()=>null,
    click(){clicks.push(this.innerText);this.checked=true;},...extra});
  class Input{
    constructor(title){Object.assign(this,element('',{title,labels:[]}));this.value='';}
    set value(x){this.v=x;}get value(){return this.v;}
    focus(){}blur(){}dispatchEvent(){}
  }
  const table=(name,...rows)=>element(name,{rows:rows.map(row=>element('',{cells:row.map(x=>element(x))}))});
  const tax=table('Total geral da empresa (R$)',['IRPJ','ISS','TOTAL'],['9,99','1,01','60,00']);
  const revenue=table('Receitas',['Tipo','Receita do PA'],['Total','1.000,00']);
  const document={body:element(''),querySelectorAll(s){
    if(s==='table')return this.tables;
    if(s.startsWith('a,button'))return this.buttons;
    if(s.startsWith('input:not'))return this.inputs;
    if(s==='input[type=checkbox]')return this.boxes;
    if(s==='input[type=checkbox]:checked')return this.boxes.filter(b=>b.checked);
    if(s==='a,label,[role=checkbox],tr,li,div,span')return this.activities||[];
    if(s==='.glyphicon-check,.fa-check-square,.fa-check-square-o,[aria-checked=true]')return this.icons||[];
    return [];
  }};
  const page=(body,buttons=[],inputs=[],boxes=[],tables=[tax,revenue])=>Object.assign(document,{
    body:element(body),buttons:buttons.map(x=>typeof x==='string'?element(x):x),inputs,boxes,tables,activities:[],icons:[]});
  const context={document,Event,HTMLInputElement:Input,getComputedStyle:()=>({visibility:'visible'}),
    location:new URL('https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx'),window:1,top:1};
  const step=vm.runInNewContext('('+code.slice(code.indexOf('function portalStep'),code.indexOf('const hostName'))+')',context);
  return {page,step,clicks,tax,revenue,Input,element,table,document};
}
test('Procurador, competência, receita nacional sem ISS retido, transmissão e documentos',()=>{
  const {page,step,clicks,Input,element}=fixture();
  const run=(phase,next)=>assert.equal(step(job,phase,true)?.next,next,phase);
  page('Titular',['Alterar perfil de acesso']);run('start','switch');
  const cnpj=new Input('Procurador de pessoa jurídica - CNPJ');
  cnpj.parentElement=element(cnpj.title,{contains:()=>true,querySelectorAll:()=>[element('Alterar')]});
  page('Titular',[],[cnpj]);run('switch','verify');assert.equal(cnpj.value,job.cnpj);
  page('Procurador de: 12.345.678/0001-99');run('verify','period');
  const pa=new Input('');
  page(header+'Informe o Período de Apuração',['Salvar'],[pa]);run('period','rpa');assert.equal(pa.value,job.period);
  const a=new Input('Receitas no mercado interno'),b=new Input('Receitas no mercado externo');
  page(header+'Receita bruta total',['Salvar'],[a,b]);run('rpa','activities');
  assert.equal(a.value,'1000,00');assert.equal(b.value,'0,00');
  const box=new Input(activity);
  page(header+activity,['Salvar'],[],[box]);run('activities','selected');run('selected','allocation');
  const f=new Input('');
  page(header+'Prestação de Serviços, exceto para o exterior > '+activity+' Receita (R$)',['Calcular'],[f]);
  run('allocation','summary');assert.equal(f.value,'1000,00');
  page(summary,['Transmitir']);assert.equal(step(job,'summary').total,'60.00');run('summary','success');
  page(header+'Declaração transmitida com sucesso!',['Imprimir Recibo','Gerar DAS']);run('success','files');
  page(header+'Geração de DAS Principal: 60,00',['Gerar DAS','Pagar Online']);run('guideSummary','downloadGuide');
  page(header+'Declaração transmitida com sucesso!',['Gerar DAS']);run('guide','guideSummary');
  assert.deepEqual(clicks.slice(-4),['Transmitir','Imprimir Recibo','Gerar DAS','Gerar DAS']);
});
test('Divergência de R$ 0,01 e outras condições inseguras impedem o clique',()=>{
  const {step,page,clicks,tax,revenue}=fixture();
  page(summary,['Transmitir']);
  for(const changes of [{das:'59.99'},{cnpj:'12345678000100'},{period:'10/2026'},{revenue:'999.99'},{expires:1}])
    assert.ok(!step({...job,...changes},'summary',true)?.next);
  for(const text of ['Retificadora','Geração de DAS','Saldo devedor']){
    page(summary+' '+text,['Transmitir']);assert.ok(!step(job,'summary',true)?.next);
  }
  page(summary,['Transmitir','Transmitir']);assert.equal(step(job,'summary',true),null);
  page(summary,['Transmitir'],[],[],[tax,tax,revenue]);assert.ok(step(job,'summary',true).error);
  page(summary.replace('Competência','Caixa'),['Transmitir']);assert.ok(step(job,'summary',true).error);
  assert.deepEqual(clicks,[]);
});
test('Retificação explícita, receita anterior, folha opcional e valores fixos',()=>{
  const {page,step,Input,clicks}=fixture();
  const prompt=header+'Já existe uma declaração transmitida para este PA. Você deseja retificar a declaração anterior?';
  page(prompt,['Não','Sim']);
  assert.equal(step(job,'rpa',true).error,'existing');
  const j={...job,allowRectification:true};
  assert.equal(step(j,'rpa',true).next,'amending');
  const h=header.replace('Original','Retificadora');
  const a=new Input('Receitas no mercado interno'),b=new Input('Receitas no mercado externo');
  a.value='900,00'; b.value='0,00';
  page(h+'Receita bruta total',['Salvar'],[a,b]);
  // RPA may already be marked Retificadora without the Bridge seeing the
  // prompt. This is allowed only after the verified period and profile.
  assert.equal(step(j,'amending').rectifying,true);
  j.rectifying=true;
  assert.equal(step(j,'amending',true).next,'activities');
  assert.equal(a.value,'1000,00');
  const months=Array.from({length:13},()=>new Input(''));
  page(h+'Folha de Salários, incluídos encargos',['Calcular'],months);
  months[5].value='500,00';
  assert.equal(step(j,'summary',true).error,'payroll');
  assert.equal(months[5].value,'500,00');
  months[5].value='';
  assert.equal(step(j,'summary',true).next,'salary');
  assert.ok(months.every(x=>x.value==='0,00'));
  page(h+'Valores fixos para recolhimento do ICMS ou ISS',['Calcular'],[new Input('')]);
  assert.equal(step(j,'salary',true).next,'calculated');
  page(h+'Resumo da declaração no simples nacional',['Transmitir']);
  assert.equal(step(j,'calculated',true).next,'success');
  assert.deepEqual(clicks,['Sim','Salvar','Calcular','Calcular','Transmitir']);
});
test('Diagnóstico RPA: cabeçalho horizontal Retificadora, sem modal e com campos preenchidos',()=>{
  const {page,step,Input,table,clicks}=fixture();
  const labels=['CNPJ da Matriz','Nome Empresarial','Início de Atividade','Declaração','Período de Apuração','Regime'];
  const data=['12.345.678/0001-99','Empresa Fictícia','01/01/2020','Retificadora','11/2026','Competência'];
  const body=labels.join(' ')+' '+data.join(' ')+' Receita Bruta Total do Período de Apuração Receitas no mercado interno Receitas no mercado externo';
  const a=new Input('Receitas no mercado interno'),b=new Input('Receitas no mercado externo');
  a.value='900,00';b.value='0,00';
  const j={...job,allowRectification:true};
  page(body,['Salvar'],[a,b],[],[table('Identificação',labels,data)]);
  assert.equal(step(job,'rpa',true).error,'existing');
  assert.equal(step(j,'rpa',false).rectifying,true);
  assert.equal(clicks.length,0);
  const result=step(j,'rpa',true,'activities');
  assert.equal(result.next,'activities');assert.equal(result.rectifying,true);
  assert.equal(a.value,'1000,00');assert.equal(b.value,'0,00');
  for(const wrong of [{cnpj:'99999999000199'},{period:'10/2026'}]){
    assert.equal(step({...j,...wrong},'rpa',true).error,'identity');
  }
  assert.equal(step(j,'summary',true).error,'existing');
  assert.deepEqual(clicks,['Salvar']);
});
test('Atividade em DIV, A e SPAN, pré-selecionada na retificadora, não é desmarcada',()=>{
  const {page,step,element,document,clicks}=fixture();
  const j={...job,allowRectification:true,rectifying:true};
  const h=header.replace('Original','Retificadora');
  const text=activity+' do estabelecimento';
  const icon=element('',{matches:()=>true});
  let selected=true;
  const span=element(text,{contains:e=>e===span});
  const anchor=element(text,{contains:e=>[anchor,span,icon].includes(e),click(){clicks.push('atividade');selected=!selected;}});
  const row=element(text,{
    className:'list-group-item',
    contains:e=>[row,anchor,span,icon].includes(e),
    matches:()=>false,
    querySelector:s=>s==='input[type=checkbox]'?null:s.includes('glyphicon-check')&&selected?icon:s.includes('glyphicon-unchecked')&&!selected?icon:s.includes('a,button')?anchor:null
  });
  span.parentElement=anchor;anchor.parentElement=row;span.closest=()=>anchor;
  icon.parentElement=anchor;
  page(h+'Atividades Econômicas com Receita no Período de Apuração',['Salvar']);
  document.activities=[row,anchor,span];
  assert.equal(step(j,'activities',true).next,'allocation');
  assert.deepEqual(clicks,['Salvar']);assert.ok(selected);
  selected=false;
  assert.equal(step(j,'activities',true).next,'selected');
  assert.equal(step(j,'selected',true).next,'allocation');
  assert.deepEqual(clicks,['Salvar','atividade','Salvar']);
});
test('Gerar DAS do conteúdo tem prioridade sobre a opção homônima do menu',()=>{
  const {page,step,element,clicks}=fixture();
  const menu=element('Gerar DAS',{matches:()=>false});
  const action=element('Gerar DAS',{matches:()=>true});
  page(header+'Declaração transmitida com sucesso!',[menu,element('Imprimir Recibo')]);
  assert.equal(step(job,'success',true).next,'files');
  page(header+'Geração de DAS Principal: 60,00',[menu,action,'Pagar Online']);
  assert.equal(step(job,'guideSummary',true).next,'downloadGuide');
  assert.deepEqual(clicks,['Imprimir Recibo','Gerar DAS']);
});
test('Guia de outro CNPJ não é gerada',()=>{
  const {page,step,clicks}=fixture();
  page(header.replace('12.345','99.999')+'Geração de DAS Principal: 60,00',['Gerar DAS']);
  assert.equal(step(job,'guide',true).error,'identity');
  assert.deepEqual(clicks,[]);
});
test('Mudança da página entre leitura e ação não dispensa a reserva',()=>{
  const {page,step,clicks}=fixture();
  page(summary,['Transmitir']);
  assert.equal(step(job,'summary',true,'salary').error,'blocked');
  assert.deepEqual(clicks,[]);
});

function runtimeFixture({divergent=false,recover=false}={}){
  const j={...job,allowRectification:true};
  const f=fixture(),{page,step,Input,element}=f;
  const h=header.replace('Original','Retificadora');
  const stored={enabled:true,pilot:{...j,phase:'rpa',stage:'period',tabId:1}};
  const docs=[],events=[],downloads=[],listeners={};
  const event=name=>({addListener(fn){(listeners[name]??=[]).push(fn);}});
  const status={stage:'period'};
  let reserved=false;
  function select(phase){
    const a=new Input('Receitas no mercado interno'),b=new Input('Receitas no mercado externo');
    a.value='900,00';b.value='0,00';
    switch(phase){
      case 'rpa':page(h+'Receita Bruta Total do Período de Apuração',['Salvar'],[a,b]);break;
      case 'activities':{const box=new Input(activity);box.checked=true;page(h+activity,['Salvar'],[],[box]);break;}
      case 'allocation':page(h+'Prestação de Serviços, exceto para o exterior > '+activity+' Receita (R$)',['Salvar'],[new Input('')]);break;
      case 'summary':
        if(divergent)f.tax.rows[1].cells[2].innerText='60,01';
        page(h+'Resumo da declaração no Simples Nacional',['Transmitir']);break;
      case 'success':case 'guide':page(h+'Declaração transmitida com sucesso!',['Gerar DAS','Imprimir Recibo']);break;
      case 'guideSummary':page(h+'Geração de DAS Principal: 60,00',['Gerar DAS']);break;
      case 'downloadGuide':page(h+'Declaração transmitida com sucesso!',['Imprimir Recibo']);break;
    }
  }
  if(recover){j.mode='documents-only';j.allowRectification=false;stored.pilot.phase='success';select('success');}else select('rpa');
  const chrome={
    storage:{local:{
      async get(keys){return Object.fromEntries((Array.isArray(keys)?keys:[keys]).map(k=>[k,stored[k]]));},
      async set(obj){Object.assign(stored,obj);},
      async remove(k){delete stored[k];}
    },onChanged:event('storage')},
    runtime:{onInstalled:event('install'),onStartup:event('startup'),onMessage:event('message'),
      getURL:s=>'chrome-extension://fixture/'+s,
      async sendNativeMessage(name,msg,cb){
        switch(msg.action){
          case 'job-poll':return {job:j,status,docs:[...docs]};
          case 'job-progress':status.stage=msg.stage;events.push(msg.stage);return {ok:true};
          case 'reserve':
            events.push('reserve');assert.equal(status.stage,'summary');assert.equal(msg.total,j.das);
            assert.ok(!reserved);reserved=true;return {ok:true};
          case 'download':downloads.push(msg);if(cb)await cb({message:'recebido'});return {ok:true};
        }
      }
    },
    downloads:{onChanged:event('downloadChanged'),onDeterminingFilename:event('filename'),
      async search(){return [stored.downloadItem];},
      async download(item){downloads.push(item);return 1;}
    },
    tabs:{onUpdated:event('tabUpdated'),onCreated:event('tabCreated'),async get(){return {id:1,status:'complete',url:'https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx'};}},
    alarms:{create(){},onAlarm:event('alarm'),async get(){return true;}},
    scripting:{async executeScript({target,args:[data,phase,execute,expected]}){
      if(phase==='guard')return [{result:{ok:true}}];
      if(execute&&phase==='rpa')assert.equal(stored.pilot.rectifying,true,'persistir retificação antes de Salvar');
      if(execute&&expected==='success')assert.ok(reserved,'não transmitir sem reserva');
      const result=step(data,phase,execute,expected);
      if(execute&&result?.next){
        if(result.next==='downloadGuide')docs.push('guide');
        if(result.next==='files')docs.push('receipt');
        select(result.next);
      }
      return [{result,documentId:'frame'}];
    }}
  };
  const context={chrome,URL,Date,console,setTimeout:fn=>fn()};
  vm.createContext(context);
  vm.runInContext(code,context);
  return {j,stored,docs,events,downloads,listeners,context,clicks:f.clicks};
}
test('Orquestração completa: retificação direta, reserva única, guia, recibo e conclusão',async()=>{
  const x=runtimeFixture();
  await vm.runInContext('runJob()',x.context);
  assert.deepEqual(x.events,['revenue','activity','allocation','summary','reserve','submitting','confirmed','documents','documents','documents','complete']);
  assert.deepEqual(x.docs,['receipt','guide']);
  assert.ok(x.clicks.indexOf('Imprimir Recibo')<x.clicks.indexOf('Gerar DAS'));
  assert.equal(x.clicks.filter(c=>c==='Transmitir').length,1);
  await vm.runInContext('runJob()',x.context);
  assert.equal(x.clicks.filter(c=>c==='Transmitir').length,1);
});
test('Orquestração divergente em um centavo não reserva nem transmite',async()=>{
  const x=runtimeFixture({divergent:true});
  await vm.runInContext('runJob()',x.context);
  assert.equal(x.events.at(-1),'divergent');
  assert.ok(!x.events.includes('reserve'));assert.ok(!x.clicks.includes('Transmitir'));
});
test('Captura de downloads vincula apenas PDF oficial, recente e do pacote atual',async()=>{
  const x=runtimeFixture();
  x.stored.pilot={...x.j,phase:'downloadGuide',stage:'documents',actionTime:Date.now()-1000};
  x.stored.downloadItem={url:'https://sinac.cav.receita.fazenda.gov.br/pgdasd2018.app/Das/Imprimir',
    filename:'C:/Downloads/guia.pdf',mime:'application/pdf',startTime:new Date().toISOString()};
  const handler=x.listeners.downloadChanged[0];
  await handler({id:1,state:{current:'complete'}});
  assert.equal(x.downloads[0].id,x.j.id);
  x.stored.downloadItem.startTime=new Date(Date.now()-90000).toISOString();
  await handler({id:2,state:{current:'complete'}});assert.equal(x.downloads.length,1);
  x.stored.downloadItem.startTime=new Date().toISOString();
  x.stored.downloadItem.url='https://example.com/test.pdf';
  await handler({id:3,state:{current:'complete'}});assert.equal(x.downloads.length,1);
  x.stored.downloadItem.url='https://sinac.cav.receita.fazenda.gov.br/pgdasd2018.app/Das/Imprimir';
  x.stored.downloadItem.filename='C:/Downloads/document';
  const name=await new Promise(resolve=>x.listeners.filename[0](x.stored.downloadItem,resolve));
  assert.equal(name.filename,'CCP_PGDAS_fixture_DAS.pdf');
});
test('Visualizador em outra aba: apenas documento oficial, sem duplicar ou abrir pagamento',async()=>{
  const x=runtimeFixture();
  x.stored.pilot={...x.j,phase:'files',stage:'documents',tabId:1,actionTime:Date.now()-1000};
  const url='https://sinac.cav.receita.fazenda.gov.br/pgdasd2018.app/Recibo/Imprimir';
  const tab={id:2,openerTabId:1,url};
  const capture=(t,u)=>{x.context.viewerTab=t;x.context.viewerUrl=u;return vm.runInContext('captureViewer(viewerTab,viewerUrl)',x.context);};
  await capture(tab,url);await capture(tab,url);
  await capture({...tab,id:3},url.replace('Recibo/Imprimir','Recibo/Pagar'));
  await capture({...tab,id:4,openerTabId:42},url);
  assert.equal(x.downloads.length,1);
  assert.equal(x.downloads[0].filename,'CCP_PGDAS_fixture_RECIBO.pdf');
});

test('Confirmação de folha e ICMS vazio antes do cálculo',()=>{
  const {page,step,Input,clicks}=fixture();
  const fields=Array.from({length:13},()=>{const e=new Input('');e.value='0,00';return e;});
  page(header+'Folha de Salários, incluídos encargos. Um ou mais campos foram preenchidos com valor 0,00. Deseja continuar?',['Não','Sim'],fields);
  assert.equal(step(job,'salary',true).next,'accepted');
  fields[0].value='1,00';
  assert.equal(step(job,'salary',true).error,'payroll');
  const icms=new Input('ICMS (estado)');icms.value='0,00';
  page(header+'Valores Fixos Caso seu Estado ou Município tenha estabelecido valores fixos para recolhimento do ICMS ou ISS',['Calcular'],[icms]);
  assert.equal(step(job,'accepted',true).next,'calculated');assert.equal(icms.value,'');
  assert.deepEqual(clicks,['Sim','Calcular']);
});
test('Recuperação em retificadora não reserva nem transmite',async()=>{
 const x=runtimeFixture({recover:true});
 await vm.runInContext('runJob()',x.context);
 assert.deepEqual(x.docs,['receipt','guide']);
 assert.deepEqual(x.clicks,['Imprimir Recibo','Gerar DAS','Gerar DAS']);
 assert.ok(!x.events.includes('reserve'));
});

test('Reserva recusada pelo Desktop interrompe a transmissão mesmo quando o valor confere', async()=>{
  const x=runtimeFixture();
  const runtime=x.context.chrome.runtime;
  const original=runtime.sendNativeMessage;
  let attempts=0;
  runtime.sendNativeMessage=async(name,msg,cb)=>{
    if(msg.action==='reserve'){
      attempts++;
      return {ok:false};
    }
    return original(name,msg,cb);
  };
  await vm.runInContext('runJob()',x.context);
  assert.equal(attempts,1);
  assert.ok(!x.clicks.includes('Transmitir'));
  assert.equal(x.events.at(-1),'existing');
  assert.deepEqual(x.docs,[]);
});

test('Subtotal, rótulo em outra tabela e guia sem período não permitem clique',()=>{
  const f=fixture();
  const h=['IRPJ','ISS','Total'],v=['50,00','10,00','60,00'];
  for(const table of [
    f.table('Total geral da empresa',h,v,['5,00','5,00','10,00'],['55,00','15,00','70,00']),
    f.table('Subtotal',h,v)
  ]){
    f.page(summary+' Total geral da empresa',['Transmitir'],[],[],[table,f.revenue]);
    assert.ok(f.step(job,'summary',true).error);
  }
  f.page('CNPJ da Matriz 12.345.678/0001-99 Geração de DAS Principal: 60,00',['Gerar DAS']);
  // A tela de resultado do DAS pode omitir o PA; CNPJ e Principal conferidos bastam.
  assert.equal(f.step(job,'guideSummary',true).next,'downloadGuide');
  f.page('CNPJ da Matriz 12.345.678/0001-99 Período de Apuração 10/2026 Geração de DAS Principal: 60,00',['Gerar DAS']);
  assert.equal(f.step(job,'guideSummary',true).error,'identity');
  assert.deepEqual(f.clicks,['Gerar DAS']);
});
test('Pausa antes do primeiro Salvar mantém a fase e retoma sem duplicar',async()=>{
  const x=runtimeFixture(),rt=x.context.chrome.runtime,send=rt.sendNativeMessage;
  rt.sendNativeMessage=async(n,m)=>{
    const response=await send(n,m);
    if(m.stage==='revenue')x.stored.pilotPaused=x.j.id;
    return response;
  };
  await vm.runInContext('runJob()',x.context);
  assert.equal(x.stored.pilot.phase,'rpa');assert.equal(x.clicks.length,0);
  delete x.stored.pilotPaused;rt.sendNativeMessage=send;
  await vm.runInContext('runJob()',x.context);
  assert.equal(x.stored.pilot.stage,'complete');
  assert.equal(x.clicks.filter(c=>c==='Transmitir').length,1);
});
test('Confirmação perdida não conclui localmente nem repete transmissão',async()=>{
  const x=runtimeFixture(),rt=x.context.chrome.runtime,send=rt.sendNativeMessage;
  rt.sendNativeMessage=async(n,m)=>m.stage==='complete'?{ok:false}:send(n,m);
  await assert.rejects(vm.runInContext('runJob()',x.context));
  assert.notEqual(x.stored.pilot.stage,'complete');
  rt.sendNativeMessage=send;
  await vm.runInContext('runJob()',x.context);
  assert.equal(x.stored.pilot.stage,'complete');
  assert.equal(x.clicks.filter(c=>c==='Transmitir').length,1);
});
test('Erro local não apaga o estado e pausa impede capturas',async()=>{
  const x=runtimeFixture();
  x.context.chrome.runtime.sendNativeMessage=async()=>({message:'erro'});
  await assert.rejects(vm.runInContext('runJob()',x.context));
  assert.equal(x.stored.pilot.id,x.j.id);
  x.stored.pilotPaused=x.j.id;
  x.stored.pilot.phase='files';x.stored.pilot.actionTime=Date.now()-500;
  x.stored.downloadItem={url:'https://sinac.cav.receita.fazenda.gov.br/pgdasd2018.app/Recibo',filename:'recibo.pdf',startTime:new Date().toISOString()};
  let count=0;x.context.chrome.runtime.sendNativeMessage=async()=>{count++};
  await x.listeners.downloadChanged[0]({id:1,state:{current:'complete'}});
  delete x.stored.pilotPaused;
  x.stored.downloadItem.url='https://cav.receita.fazenda.gov.br/comprovante.pdf';
  await x.listeners.downloadChanged[0]({id:2,state:{current:'complete'}});
  assert.equal(count,0);
});
test('Uma conexão para 1 MiB, blocos íntegros e encerramento',async()=>{
  const x=runtimeFixture(),chunks=[];let ports=0,closed=0;
  await new Promise(setImmediate); // Allow the independent Desktop watcher to initialize.
  const bytes=Buffer.alloc(1024*1024,0x41);bytes.write('%PDF-');
  x.context.chrome.scripting.executeScript=async()=>[{result:bytes.toString('base64')}];
  Object.assign(x.context,{setTimeout,clearTimeout});
  x.context.chrome.runtime.connectNative=()=>{
    ports++;let cb;
    return {onMessage:{addListener(f){cb=f}},onDisconnect:{addListener(){}},disconnect(){closed++},
      postMessage(m){if(m.action==='pdf-chunk')chunks.push(Buffer.from(m.data,'base64'));cb({ok:true})}};
  };
  await vm.runInContext("capturePdf(1,'frame','local','guide','fixture')",x.context);
  assert.equal(ports,1);assert.equal(closed,1);assert.equal(chunks.length,43);
  assert.deepEqual(Buffer.concat(chunks),bytes);
});

const dasTaxes=['IRPJ','CSLL','COFINS','PIS/PASEP','INSS/CPP','IPI','ICMS','ISS','TOTAL'];
const dasVals=['37,18','32,54','130,61','28,35','403,44','0,00','0,00','297,47','929,59'];
const dasInfo='Informações Importantes 1. A opção "Gerar DAS" gera um documento em formato PDF para pagamento na rede bancária credenciada; 2. A opção "Pagar Online" gera um documento para realização do pagamento por meio de débito em conta corrente. 3. comprovante de pagamento DARF, DAS e DJE.';
function dasPrint(periodLabel, extra=''){
  const period=periodLabel?` Período de Apuração ${periodLabel}`:'';
  return 'Titular 11.111.111/0001-11 Procurador de: 12.345.678/0001-99 '+
    'Declaração Mensal Gerar DAS Consultar Declarações Débitos DEVEDOR DEFIS Regime de Apuração Receitas Anteriores à Opção Ajuda Sair '+
    `CNPJ da Matriz 12.345.678/0001-99 Nome Empresarial Empresa Ficticia${period} Regime Competência `+
    'Geração de DAS Resumo da Declaração no Simples Nacional - Valor Devido por Tributo '+
    'Total geral da empresa (R$) '+dasTaxes.join(' ')+' '+dasVals.join(' ')+
    ' Saldo devedor Total geral da empresa (R$) '+dasTaxes.join(' ')+' '+dasVals.join(' ')+
    ' Principal: 929,59 Multa: 0,00 Juros: 0,00 Total: 929,59 '+
    'Data de vencimento: 20/01/2027 Validade do cálculo: 20/01/2027 '+
    'Consolidar para outra data Gerar DAS Pagar Online '+dasInfo+extra;
}
function dasFixture(period='12/2026'){
  const f=fixture();
  const j={...job,period,revenue:'15000.00',das:'929.59',allowRectification:true,rectifying:true};
  const t1=f.table('Resumo',dasTaxes,dasVals);
  const t2=f.table('Saldo',dasTaxes,dasVals);
  return {f,j,t1,t2};
}
test('Tela Geração de DAS 12/2026 com vencimento em 2027, duas tabelas iguais e retificação',()=>{
  const {f,j,t1,t2}=dasFixture();
  f.page(dasPrint(''),['Consolidar para outra data','Gerar DAS','Pagar Online'],[],[],[t1,t2]);
  assert.equal(f.step(j,'guideSummary',true).next,'downloadGuide');
  f.page(dasPrint('12/2026'),['Gerar DAS'],[],[],[t1,t2]);
  assert.equal(f.step(j,'guideSummary',false).next,'downloadGuide');
  const nov=dasFixture('11/2026');
  nov.f.page(dasPrint('11/2026').replaceAll('20/01/2027','20/12/2026'),['Gerar DAS'],[],[],[nov.t1,nov.t2]);
  assert.equal(nov.f.step(nov.j,'guideSummary',false).next,'downloadGuide');
  assert.deepEqual(f.clicks,['Gerar DAS']);
});
test('Geração de DAS bloqueia CNPJ, período, principal, DAS e totais divergentes',()=>{
  const {f,j,t1,t2}=dasFixture();
  const buttons=['Gerar DAS'];
  f.page(dasPrint('12/2026'),buttons,[],[],[t1,t2]);
  assert.equal(f.step({...j,cnpj:'99999999000199'},'guideSummary',true).error,'identity');
  assert.equal(f.step({...j,cnpj:'99999999000199'},'guideSummary',true).field,'cnpj');
  f.page(dasPrint('11/2026'),buttons,[],[],[t1,t2]);
  assert.equal(f.step(j,'guideSummary',true).error,'identity');
  assert.equal(f.step(j,'guideSummary',true).field,'periodo');
  f.page(dasPrint('12/2026'),buttons,[],[],[t1,t2]);
  assert.equal(f.step({...j,das:'929.58'},'guideSummary',true).error,'divergent');
  const other=f.table('Saldo divergente',dasTaxes,['37,18','32,54','130,61','28,35','403,44','0,00','0,00','297,47','800,00']);
  f.page(dasPrint('12/2026'),buttons,[],[],[t1,other]);
  assert.equal(f.step(j,'guideSummary',true).error,'identity');
  assert.equal(f.step(j,'guideSummary',true).field,'total');
  f.page(dasPrint('12/2026').replace('Principal: 929,59','Principal: 929,59 Multa: 0,00 Juros: 0,00 Total: 929,59 Principal: 929,59'),buttons,[],[],[t1,t2]);
  assert.equal(f.step(j,'guideSummary',true).error,'identity');
  f.page(dasPrint('12/2026',' valor principal: apenas informativo'),buttons,[],[],[t1,t2]);
  assert.equal(f.step(j,'guideSummary',false).next,'downloadGuide');
  f.page(dasPrint('12/2026').replace('12.345.678/0001-99 Nome','11.111.111/0001-11 Nome'),buttons,[],[],[t1,t2]);
  assert.equal(f.step(j,'guideSummary',true).error,'identity');
  assert.deepEqual(f.clicks,[]);
});
test('Mutação: afrouxar conferência de CNPJ, período, principal ou total derruba o teste',()=>{
  const mutations=[
    ["if(matrices.some(id=>digits(id)!==j.cnpj))return block('identity',{field:'cnpj',observed:maskTail(matrices.find(id=>digits(id)!==j.cnpj)||'')});",
      'if(false)return block(\'identity\');'],
    ["if(periods.some(x=>x!==j.period))return block('identity',{field:'periodo',expected:j.period,observed:periods.find(x=>x!==j.period)});",
      'if(false)return block(\'identity\');'],
    ["if(principalValue!==j.das)return {error:'divergent',field:'principal',total:principalValue};",
      'if(false)return {error:\'divergent\'};'],
    ["if(guideTotals.some(v=>!v)||new Set(guideTotals).size>1)",
      'if(false)']
  ];
  for(const [from,to] of mutations){
    assert.ok(code.includes(from),from);
    const mutated=code.replace(from,to);
    const f=fixture();
    const step=vm.runInNewContext('('+mutated.slice(mutated.indexOf('function portalStep'),mutated.indexOf('const hostName'))+')',{
      document:f.document,Event,HTMLInputElement:f.Input,getComputedStyle:()=>({visibility:'visible'}),
      location:new URL('https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx'),window:1,top:1
    });
    const j={...job,period:'12/2026',das:'929.59'};
    const t1=f.table('Resumo',dasTaxes,dasVals);
    const t2=f.table('Saldo',dasTaxes,dasVals);
    if(from.includes('matrices')){
      f.page(dasPrint('12/2026').replace('CNPJ da Matriz 12.345.678/0001-99','CNPJ da Matriz 11.111.111/0001-11'),['Gerar DAS'],[],[],[t1,t2]);
      assert.equal(step(j,'guideSummary',true).next,'downloadGuide');
    }else if(from.includes('periods')){
      f.page(dasPrint('11/2026'),['Gerar DAS'],[],[],[t1,t2]);
      assert.equal(step(j,'guideSummary',true).next,'downloadGuide');
    }else if(from.includes('principalValue')){
      f.page(dasPrint('12/2026'),['Gerar DAS'],[],[],[]);
      assert.equal(step({...j,das:'1.00'},'guideSummary',true).next,'downloadGuide');
    }else{
      const other=f.table('Saldo divergente',dasTaxes,['37,18','32,54','130,61','28,35','403,44','0,00','0,00','297,47','800,00']);
      f.page(dasPrint('12/2026'),['Gerar DAS'],[],[],[t1,other]);
      assert.equal(step(j,'guideSummary',true).next,'downloadGuide');
    }
  }
  // Reverter a correção do período ausente volta a bloquear a fixture 12/2026.
  const reverted=code.replace(
    '// The DAS result screen often omits "Período de Apuração". Competence is\n    // already required on the success screen ("declaração do período MM/AAAA").\n    // A period that is displayed here still has to match; a missing period is\n    // not treated as a mismatch. Due dates such as 20/01/2027 are ignored.\n    const calcStart=body.search(/principal\\s*:/);',
    'if(!periods.length)return block(\'identity\');\n    const calcStart=body.search(/principal\\s*:/);'
  );
  assert.notEqual(reverted,code);
  const f=fixture();
  const step=vm.runInNewContext('('+reverted.slice(reverted.indexOf('function portalStep'),reverted.indexOf('const hostName'))+')',{
    document:f.document,Event,HTMLInputElement:f.Input,getComputedStyle:()=>({visibility:'visible'}),
    location:new URL('https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx'),window:1,top:1
  });
  const t1=f.table('Resumo',dasTaxes,dasVals),t2=f.table('Saldo',dasTaxes,dasVals);
  f.page(dasPrint(''),['Gerar DAS'],[],[],[t1,t2]);
  assert.equal(step({...job,period:'12/2026',das:'929.59'},'guideSummary',true).error,'identity');
});
