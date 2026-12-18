const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const code=fs.readFileSync(__dirname+'/../chrome-bridge/monitor.js','utf8').split('/* Only enumerated')[1].split('*/').slice(1).join('*/');
const els={},el=id=>els[id]??={textContent:''};
let timers=[],blob,clicks=0,enabled=true,downloads;
const listener={addListener(){}};
const button={innerText:'Salvar',tagName:'BUTTON',type:'submit',getClientRects:()=>[1],closest:()=>null,getAttribute:()=>null,querySelector:()=>null,click(){clicks++}};
const page={body:{innerText:'CNPJ da Matriz 12.345.678/0001-99 Retificadora Receita Bruta Total do Período de Apuração'},querySelectorAll:s=>s==='table'?[]:[button,{...button,tagName:'INPUT',type:'text',innerText:'',value:'57.250,00'},{...button,type:'password',value:'PRIVATE'},{...button,innerText:'PRIVATE'}]};
const chrome={runtime:{sendMessage:async()=>{enabled=false;return {idle:true}},getManifest:()=>({version:'0.8.4'})},storage:{onChanged:listener},tabs:{query:async()=>[{id:5}],get:async()=>({url:'https://cav.receita.fazenda.gov.br/ecac/?PRIVATE'}),onUpdated:listener},downloads:{onChanged:{addListener(fn){downloads=fn}},search:async()=>[{startTime:new Date().toISOString(),url:'https://sinac.cav.receita.fazenda.gov.br/PRIVATE',filename:'PRIVATE.pdf'}],download:async()=>{}},scripting:{executeScript:async({func})=>[{result:func()}]}};
const ctx={chrome,el,document:page,location:new URL('https://sinac.cav.receita.fazenda.gov.br/pgdasd2018/?PRIVATE'),window:1,top:2,snapshot:null,getComputedStyle:()=>({visibility:'visible'}),URL:{createObjectURL:x=>{blob=x}},Blob,setTimeout:f=>timers.push(f)};
vm.runInNewContext(code,ctx);
(async()=>{
 await els.diagStart.onclick();await new Promise(setImmediate);assert.equal(enabled,false);
 page.body.innerText='Resumo da Declaração no Simples Nacional 3.435,01';button.innerText='Transmitir';
 await timers.shift()();await downloads({id:1,state:{current:'complete'}});
 els.diagStop.onclick();await els.diagExport.onclick();const s=await blob.text();
 assert.equal(s,els.diagPreview.textContent);assert.equal(JSON.parse(s).events.length,3);
 for(const word of ['faturamento','resumo','transmitir','salvar','PDF da Receita concluído'])assert.ok(s.includes(word),word);
 for(const word of ['12.345','PRIVATE','password','57.250','3.435','https:'])assert.ok(!s.includes(word),word);
 assert.equal(clicks,0);els.diagClear.onclick();assert.equal(els.diagPreview.textContent,'');
 console.log('PASS: start, stop, redaction, transition, PDF, export, clear, no clicks');
})()
