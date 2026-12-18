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
    return [];
  }};
  const page=(body,buttons=[],inputs=[],boxes=[],tables=[tax,revenue])=>Object.assign(document,{
    body:element(body),buttons:buttons.map(x=>element(x)),inputs,boxes,tables});
  const context={document,Event,HTMLInputElement:Input,getComputedStyle:()=>({visibility:'visible'}),
    location:new URL('https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx'),window:1,top:1};
  const step=vm.runInNewContext('('+code.slice(code.indexOf('function portalStep'),code.indexOf('const hostName'))+')',context);
  return {page,step,clicks,tax,revenue,Input,element};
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
  page(header+'Declaração transmitida com sucesso!',['Imprimir Recibo','Gerar DAS']);run('success','guide');
  page(header+'Geração de DAS Principal: 60,00',['Gerar DAS','Pagar Online']);run('guide','downloadGuide');
  page(header+'Declaração transmitida com sucesso!',['Imprimir Recibo']);run('downloadGuide','receipt');run('receipt','files');
  assert.deepEqual(clicks.slice(-4),['Transmitir','Gerar DAS','Gerar DAS','Imprimir Recibo']);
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
  assert.equal(step(j,'amending',true).error,'existing');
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
