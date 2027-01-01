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
  return {page,step,clicks,tax,revenue,Input,element,table,document,location:context.location};
}
test('Titular da empresa selecionada dispensa preenchimento de CNPJ',()=>{
  const {page,step,Input,clicks}=fixture();
  const company={...job,companyName:'10-CINARA CCP'};
  const field=new Input('Procurador de pessoa jurídica - CNPJ');
  page('Alterar perfil de acesso',['Titular'],[field]);
  assert.equal(step(company,'switch',true)?.next,'verify');
  assert.deepEqual(clicks,['Titular']);
  assert.equal(field.value,'');
  page('Titular: 12.345.678/0001-99',[]);
  assert.equal(step(company,'guard')?.ok,true);
  page('Titular: 12.345.678/0001-99 Procurador de: 11.111.111/0001-11',[]);
  assert.equal(step(company,'guard')?.error,'identity');
});

test('Fator R seleciona apenas serviço sujeito com ISS próprio',()=>{
  const {page,step,Input}=fixture();
  const label=activity.replace('Não sujeitos','Sujeitos').replace(' e tributados pelo Anexo III','');
  const subject=new Input(label);
  const regular=new Input(activity);
  page(header+label,['Salvar'],[],[subject,regular]);
  assert.equal(step({...job,factor:true},'activities',true)?.next,'selected');
  assert.ok(subject.checked);
  assert.ok(!regular.checked);
});
test('Procurador, competência, receita nacional sem ISS retido, transmissão e documentos',()=>{
  const {page,step,clicks,Input,element,location,document}=fixture();
  const run=(phase,next)=>assert.equal(step(job,phase,true)?.next,next,phase);
  page('Titular',['Página inicial','Alterar perfil de acesso']);run('start','home');
  page('Titular',['Alterar perfil de acesso']);assert.equal(step(job,'home'),null);
  location.pathname='/ecac/Default.aspx';
  document.readyState='complete';
  run('home','switch');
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
  assert.equal(step(j,'summary').payroll[5],'500.00');
  assert.equal(months[5].value,'500,00');

  assert.equal(step(j,'summary',true).next,'salary');
  assert.ok(months.every((x,i)=>x.value===(i===5?'500,00':'0,00')));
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

function runtimeFixture({divergent=false,recover=false,noMovement=false,commerce=false}={}){
  const j={...job,allowRectification:true};
  const f=fixture(),{page,step,Input,element}=f;
  if(noMovement){
    Object.assign(j,{noMovement:true,annex:'Não aplicável',revenue:'0.00',das:'0.00'});
    f.tax.rows[1].cells.forEach(cell=>cell.innerText='0,00');
    f.revenue.rows[1].cells[1].innerText='0,00';
  }
  const category=commerce?'Revenda de mercadorias, exceto para o exterior':'Prestação de Serviços, exceto para o exterior';
  const selection=commerce?'Sem substituição tributária':activity;
  if(commerce)Object.assign(j,{annex:'I',manualSN:true,icms:'13.60',das:'40.00'});
  if(commerce)f.tax.rows[1].cells[2].innerText='40,00';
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
      case 'activities':{const box=new Input(selection);box.checked=true;page(h+category+' > '+selection,['Salvar'],[],[box]);break;}
      case 'allocation':page(h+category+' > '+selection+' Receita (R$)',['Salvar'],[new Input('')]);break;
      case 'summary':
        if(divergent)f.tax.rows[1].cells[2].innerText='60,01';
        if(commerce){
          const table=f.table('Total geral da empresa (R$)',['IRPJ','ICMS','ISS','TOTAL'],['2,20','13,60','0,00','40,00']);
          page(h+'Resumo da declaração no Simples Nacional',['Transmitir'],[],[],[table,f.revenue]);
        }else page(h+'Resumo da declaração no Simples Nacional',['Transmitir']);
        break;
      case 'success':case 'guide':page(h+'Declaração transmitida com sucesso!',['Gerar DAS','Imprimir Recibo']);break;
      case 'guideSummary':page(h+'Geração de DAS Principal: '+j.das.replace('.',','),['Gerar DAS']);break;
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
  return {j,stored,docs,events,downloads,listeners,context,select,clicks:f.clicks};
}
test('Retoma no resumo após avanço manual e reserva somente uma vez',async()=>{
  const x=runtimeFixture();
  x.stored.pilot.phase='allocation';
  x.stored.pilot.rectifying=true;
  x.select('summary');
  await vm.runInContext('runJob()',x.context);
  assert.equal(x.events.filter(stage=>stage==='reserve').length,1);
  assert.equal(x.events.at(-1),'complete');
});
test('Orquestração completa: retificação direta, reserva única, guia, recibo e conclusão',async()=>{
  const x=runtimeFixture();
  await vm.runInContext('runJob()',x.context);
  assert.deepEqual(x.events,['revenue','activity','allocation','summary','reserve','submitting','sent','confirmed','documents','documents','documents','complete']);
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
  assert.equal(step(job,'salary').next,'accepted');
  fields[0].value='inválido';
  assert.equal(step(job,'salary',true).error,'payroll');
  const icms=new Input('ICMS (estado)');icms.value='0,00';
  page(header+'Valores Fixos Caso seu Estado ou Município tenha estabelecido valores fixos para recolhimento do ICMS ou ISS',['Calcular'],[icms]);
  assert.equal(step(job,'accepted',true).next,'fixedCheck');assert.equal(icms.value,'');
  assert.equal(step(job,'fixedCheck',true).next,'calculated');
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
  assert.ok(f.step(job,'guideSummary',true).error);
  assert.deepEqual(f.clicks,[]);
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

test('Sem movimento exige total zero, transmite uma vez e conclui só com recibo',async()=>{
 for(const recover of [false,true]){
   const x=runtimeFixture({noMovement:true,recover});
   await vm.runInContext('runJob()',x.context);
   assert.deepEqual(x.docs,['receipt']);
   assert.equal(x.events.at(-1),'complete');
   assert.equal(x.clicks.filter(c=>c==='Transmitir').length,recover?0:1);
   assert.ok(!x.clicks.includes('Gerar DAS'));
 }
 const x=runtimeFixture({noMovement:true,divergent:true});
 await vm.runInContext('runJob()',x.context);
 assert.ok(!x.clicks.includes('Transmitir'));
 assert.ok(!x.events.includes('reserve'));
});

test('Valores fixos não recebem foco e zeros só avançam após nova leitura',()=>{
 const {page,step,clicks,Input}=fixture();
 const icms=new Input('ICMS (estado)'),iss=new Input('ISS (município)');
 for(const field of [icms,iss]){
   field.focus=()=>assert.fail('não tocar campo vazio');
   field.blur=()=>{field.value='0,00';};
 }
 page(header+'Valores Fixos Caso seu Estado ou Município tenha estabelecido valores fixos para recolhimento do ICMS ou ISS',['Calcular'],[icms,iss]);
 assert.equal(step(job,'accepted',true).next,'calculated');
 assert.deepEqual([icms.value,iss.value],['','']);
 iss.value='0,00';
 assert.equal(step(job,'summary',true).next,'fixedCheck');
 assert.deepEqual([icms.value,iss.value],['','']);
 iss.value='0,00';
 assert.equal(step(job,'fixedCheck',true).error,'blocked');
 icms.value='1,00';
 assert.equal(step(job,'summary',true).error,'blocked');
 assert.equal(icms.value,'1,00');
 icms.value='0';
 assert.equal(step(job,'accepted',true).next,'fixedCheck');
 assert.equal(step(job,'fixedCheck',true).next,'calculated');
 assert.deepEqual([icms.value,iss.value],['','']);
 assert.deepEqual(clicks,['Calcular','Calcular']);
});

test('Entrada do PGDAS aguarda a pessoa e só prossegue uma vez no mesmo documento',async()=>{
 const x=runtimeFixture(),f=fixture(),button=f.element('Prosseguir',{disabled:true});
 x.stored.pilot.phase='period';
 f.page('PGDAS-D 2018 Entrada - Captcha Clique abaixo para prosseguir.',[button],[ ],[f.element('Sou humano')],[]);
 assert.equal(f.step(x.j,'period',true,'afterCaptcha').error,'blocked');
 let probes=0;
 x.context.chrome.scripting.executeScript=async({args:[data,phase,execute,expected]})=>{
   if(phase==='guard')return [{result:{ok:true}}];
   if(!execute){
     probes++;
     if(probes===50){assert.equal(x.stored.pilot.stage,'captcha');assert.deepEqual(f.clicks,[]);button.disabled=false;}
     if(probes>53){x.stored.pilotPaused=x.j.id;return [];}
   }
   return [{result:f.step(data,phase,execute,expected),documentId:'portal'}];
 };
 await vm.runInContext('runJob()',x.context);
 assert.deepEqual(f.clicks,['Prosseguir']);
 assert.equal(x.stored.pilot.phase,'period');
 assert.equal(x.events.at(-1),'paused');
 assert.ok(!x.events.includes('reserve'));
});

const guideHeader=['IRPJ','CSLL','COFINS','PIS/PASEP','INSS/CPP','IPI','ICMS','ISS','TOTAL'];
const guideRow=['106,01','92,76','339,77','73,68','1.150,25','0,00','0,00','887,87','2.650,34'];
const guidePage='Geração de DAS Resumo da Declaração no Simples Nacional - Valor Devido por Tributo Total geral da empresa (R$) Saldo devedor Total geral da empresa (R$) Principal: 2.650,34 Multa: 0,00 Juros: 0,00 Total: 2.650,34 Data de vencimento: 20/01/2027 Validade do cálculo: 20/01/2027';
const guideJob={...job,period:'12/2026',das:'2650.34',receiptVerified:true};

test('Guia de dezembro: principal com milhar e vencimento em janeiro não são divergência',()=>{
 const f=fixture(),tables=['Resumo','Saldo devedor'].map(label=>f.table(label,guideHeader,guideRow));
 const cnpj='CNPJ da Matriz 12.345.678/0001-99 ';
 for(const lead of [cnpj+'Período de Apuração 12/2026 ',cnpj,'']){
   f.page(lead+guidePage,['Gerar DAS','Pagar Online'],[],[],tables);
   assert.equal(f.step(guideJob,'guideSummary',true)?.next,'downloadGuide',lead);
 }
 assert.deepEqual(f.clicks,['Gerar DAS','Gerar DAS','Gerar DAS']);
});

test('Guia sem PA exige recibo validado e bloqueia qualquer identificação ou total divergente',()=>{
 const f=fixture(),tax=f.table('Resumo',guideHeader,guideRow);
 for(const [body,options={},tables=[tax,tax]] of [
   [guidePage,{receiptVerified:false}],
   ['Procurador de: 12.345.678/0001-90 '+guidePage],
   ['CNPJ: 12.345.678/0001-90 '+guidePage],
   ['CNPJ da Matriz 12.345.678/0001-90 '+guidePage],
   ['Período de Apuração (PA): 11/2026 '+guidePage],
   ['PA: 01/2027 '+guidePage],
   [guidePage.replace('2.650,34','2.650,35')],
   [guidePage.replace('2.650,34','26.50,34')],
   [guidePage+' Principal: 2.650,34'],
   [guidePage,{},[tax,f.table('Saldo',guideHeader,[...guideRow.slice(0,-1),'2.650,33'])]],
   [guidePage,{},[]],
   [guidePage,{noMovement:true}]
 ]){
   f.page(body,['Gerar DAS','Pagar Online'],[],[],tables);
   assert.ok(!f.step({...guideJob,...options},'guideSummary',true)?.next,body);
 }
 assert.deepEqual(f.clicks,[]);
});

test('Somente PDFs recupera a guia na tela já aberta sem retransmitir nem repetir o recibo',async()=>{
 const x=runtimeFixture({recover:true}),f=fixture();
 Object.assign(x.j,{das:guideJob.das,period:guideJob.period});
 x.docs.push('receipt');
 f.page(guidePage,['Gerar DAS','Pagar Online','Transmitir'],[],[],['Resumo','Saldo'].map(t=>f.table(t,guideHeader,guideRow)));
 x.context.chrome.scripting.executeScript=async({args:[data,phase,execute,expected]})=>{
   if(phase==='guard')return [{result:{ok:true}}];
   assert.equal(phase,'guide');
   const result=f.step(data,phase,execute,expected);
   if(execute&&result.next==='downloadGuide')x.docs.push('guide');
   return [{result,documentId:'guide'}];
 };
 await vm.runInContext('runJob()',x.context);
 assert.deepEqual(f.clicks,['Gerar DAS']);
 assert.deepEqual(x.docs,['receipt','guide']);
 assert.equal(x.events.at(-1),'complete');
 assert.ok(!x.events.includes('reserve'));
});

test('Pular com pausa, antes da reserva, não executa ação nem contamina o próximo pacote',async()=>{
 const x=runtimeFixture();
 x.stored.pilotSkip=x.stored.pilotPaused=x.j.id;
 await vm.runInContext('runJob()',x.context);
 assert.deepEqual(x.events,['skipped']);
 assert.deepEqual(x.clicks,[]);
 const y=runtimeFixture();
 y.stored.pilotSkip='anterior';
 await vm.runInContext('runJob()',y.context);
 assert.equal(y.events.at(-1),'complete');
});

test('Perda de tela admite uma retomada antes da reserva e nenhuma depois',async()=>{
 const x=runtimeFixture(),chrome=x.context.chrome;
 chrome.tabs.query=async()=>[{id:1}];
 chrome.scripting.executeScript=async({args})=>args[1]==='guard'?[{result:{ok:true}}]:[];
 await vm.runInContext('runJob()',x.context);
 assert.equal(x.stored.pilot.phase,'restart');
 await vm.runInContext('runJob()',x.context);
 assert.deepEqual(x.events,['retry','blocked']);
 const y=runtimeFixture();
 Object.assign(y.stored.pilot,{phase:'success',stage:'sent',reserved:true});
 y.context.chrome.scripting.executeScript=chrome.scripting.executeScript;
 await vm.runInContext('runJob()',y.context);
 assert.deepEqual(y.events,['unknown']);
});

test('Preserva folha preenchida e recusa alteração concorrente antes de calcular',()=>{
 const f=fixture(),a=new f.Input(''),b=new f.Input('');
 a.value='1.234,56';
 f.page(header+'Folha de Salários, incluídos encargos',['Calcular'],[a,b]);
 const payroll=f.step(job,'summary').payroll;
 assert.equal(payroll[0],'1234.56');
 a.value='1.235,56';
 assert.equal(f.step({...job,payroll},'summary',true,'salary').error,'payroll');
 assert.deepEqual(f.clicks,[]);
 assert.equal(b.value,'');
});

test('Pedido de salto simultâneo à reserva impede o clique sem liberar reenvio',async()=>{
 const x=runtimeFixture(),runtime=x.context.chrome.runtime,send=runtime.sendNativeMessage;
 runtime.sendNativeMessage=async(name,msg,cb)=>{
   const response=await send(name,msg,cb);
   if(msg.action==='reserve')x.stored.pilotSkip=x.j.id;
   return response;
 };
 await vm.runInContext('runJob()',x.context);
 assert.equal(x.events.at(-1),'unknown');
 assert.equal(x.events.filter(e=>e==='reserve').length,1);
 assert.ok(!x.clicks.includes('Transmitir'));
 await vm.runInContext('runJob()',x.context);
 assert.ok(!x.clicks.includes('Transmitir'));
});

test('Comércio manual seleciona revenda interna comum e confere ICMS e ISS',()=>{
 const f=fixture(),j={...job,annex:'I',manualSN:true,icms:'13.60',das:'40.00'};
 const title='Revenda de mercadorias, exceto para o exterior';
 const normal='Sem substituição tributária/tributação monofásica/antecipação com encerramento de tributação';
 const box=new f.Input(normal);
 f.page(header+'Atividades',[title]);
 assert.equal(f.step(j,'activities',true).next,'expand');
 f.page(header+title+' '+normal,['Salvar'],[],[box]);
 assert.equal(f.step(j,'expand',true).next,'selected');
 assert.equal(f.step(j,'selected',true).next,'allocation');
 const value=new f.Input('');
 f.page(header+title+' > '+normal+' Receita (R$)',['Salvar'],[value]);
 assert.equal(f.step(j,'allocation',true).next,'summary');
 assert.equal(value.value,'1000,00');
 const tax=f.table('Total geral da empresa (R$)',['IRPJ','ICMS','ISS','TOTAL'],['2,20','13,60','0,00','40,00']);
 f.page(summary,['Transmitir'],[],[],[tax,f.revenue]);
 assert.equal(f.step({...j,manualSN:false},'summary',true).error,'blocked');
 assert.equal(f.step({...j,icms:'13.61'},'summary',true).error,'identity');
 assert.equal(f.step(j,'summary',true).next,'success');
 assert.equal(f.clicks.filter(t=>t==='Transmitir').length,1);
 for(const label of ['Com substituição tributária','Sem substituição tributária com redução',activity]){
    f.page(header+title+' > '+label+' Receita (R$)',['Salvar'],[new f.Input('')]);
    assert.equal(f.step(j,'allocation',true),null);
 }
});

test('Lote de comércio manual usa a receita SN, transmite uma vez e exige os dois PDFs',async()=>{
 const x=runtimeFixture({commerce:true});
 await vm.runInContext('runJob()',x.context);
 assert.equal(x.events.at(-1),'complete');
 assert.equal(x.clicks.filter(v=>v==='Transmitir').length,1);
 assert.deepEqual(x.docs,['receipt','guide']);
});

test('Receita editada: lote de comércio, serviços e sem movimento preserva requisitos de documentos',async()=>{
 for(const options of [{commerce:true},{},{noMovement:true}]){
   const x=runtimeFixture(options);
   x.j.adjustedRevenue=true;
   delete x.j.manualSN;
   x.stored.pilot.adjustedRevenue=true;
   delete x.stored.pilot.manualSN;
   await vm.runInContext('runJob()',x.context);
   assert.equal(x.events.at(-1),'complete');
   assert.equal(x.clicks.filter(v=>v==='Transmitir').length,1);
   assert.deepEqual(x.docs,options.noMovement?['receipt']:['receipt','guide']);
 }
});

test('RBA identifica retificadora por ano, mês e matriz e ignora recibo e transmissão',()=>{
  const src=fs.readFileSync(__dirname+'/../chrome-bridge/rba-panel.js','utf8');
  const location=new URL('https://sinac.cav.receita.fazenda.gov.br/pgdasd2018.app/Consulta');
  const link=(number,day,type='Declaracao')=>({
    href:location.href+'/'+type+'?idDeclaracao='+number,
    getClientRects:()=>[1],click(){assert.fail('não deve clicar no resultado');},
    closest:()=>({innerText:'Declaração Retificadora '+day+'/04/2027 12:30:01'})
  });
  const links=[link('12345678202703001','01'),link('12345678202703002','02'),
    link('12345678202703003','03','Recibo'),link('12345678202703004','04','Transmitir'),
    link('12345678202704001','05'),link('99999999202703001','06')];
  const document={body:{innerText:'Exibindo dados das declarações de 2027 PA 03/2027'},querySelectorAll:()=>links};
  const step=vm.runInNewContext('('+src.slice(src.indexOf('function portalPage'),src.indexOf('function report'))+')',
    {URL,location,document,getComputedStyle:()=>({visibility:'visible'})});
  assert.equal(step('read-year',job.cnpj,'03/2027').number,'12345678202703002');
  assert.equal(step('read-year',job.cnpj,'03/2026'),null);
  assert.equal(step('read-year',job.cnpj,'05/2027').kind,'missing');
  links.push(link('12345678202703003','01'));
  assert.equal(step('read-year',job.cnpj,'03/2027').kind,'ambiguous');
  location.pathname='/pgdasd2018.app/Captcha';
  assert.equal(step('open-query',job.cnpj,'03/2027').kind,'captcha');
});
test('Aviso de acesso automatizado permite três tentativas de perfil com 3 s de intervalo',async()=>{
  const {step,page,clicks}=fixture();
  page('Suspeita de acesso automatizado',['OK','Transmitir']);
  assert.ok(step(job,'verify').retryProfile);
  assert.equal(step(job,'switch',true).next,'switch');
  assert.deepEqual(clicks,['OK']);
  const x=runtimeFixture(),delays=[];
  x.stored.pilot.phase='verify';
  x.context.setTimeout=(fn,ms)=>{delays.push(ms);fn();};
  x.context.chrome.scripting.executeScript=async ({args:[,phase,execute]})=>
    [{documentId:'p',result:execute?{next:'verify'}:{retryProfile:true}}];
  await vm.runInContext('runJob()',x.context);
  assert.deepEqual(delays,[3000,3000,3000]);
  assert.equal(x.stored.pilot.stage,'blocked');
  const y=runtimeFixture();
  y.stored.rbaCollecting=Date.now();
  await vm.runInContext('runJob()',y.context);
  assert.deepEqual(y.events,[]);
});
