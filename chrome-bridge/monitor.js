const el=id=>document.getElementById(id);
const labels={received:'Recebido',waiting:'Aguardando aba do e-CAC',profile:'Perfil do procurador',period:'Competência',revenue:'Faturamento',activity:'Atividade',allocation:'Receita da atividade',summary:'DAS confere',submitting:'Aguardando confirmação',confirmed:'Transmissão confirmada',documents:'Aguardando PDFs',complete:'Guia e recibo arquivados',blocked:'Tela não reconhecida',existing:'Tentativa anterior',identity:'Dados incompatíveis',payroll:'Folha inesperada',divergent:'DAS divergente',unknown:'Resultado incerto',paused:'Pausado',cancelled:'Encerrado'};
let snapshot=null,busy=false,view='Visão geral',selected=null,annotations={};
const views=['Visão geral','Empresas','Processamento','Concluídas','Pendências','Diagnóstico','Configurações'];
const stamp=t=>t?new Date(t*1000).toLocaleString('pt-BR'):'—';
const money=s=>Number(s).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=String(text);if(cls)n.className=cls;return n;}
const annotationKey=d=>d.cnpj+'|'+d.period;
/* Octicons
MIT License

Copyright (c) 2026 GitHub Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
 */
const marks=["M6.906.664a1.749 1.749 0 0 1 2.187 0l5.25 4.2c.415.332.657.835.657 1.367v7.019A1.75 1.75 0 0 1 13.25 15h-3.5a.75.75 0 0 1-.75-.75V9H7v5.25a.75.75 0 0 1-.75.75h-3.5A1.75 1.75 0 0 1 1 13.25V6.23c0-.531.242-1.034.657-1.366l5.25-4.2Zm1.25 1.171a.25.25 0 0 0-.312 0l-5.25 4.2a.25.25 0 0 0-.094.196v7.019c0 .138.112.25.25.25H5.5V8.25a.75.75 0 0 1 .75-.75h3.5a.75.75 0 0 1 .75.75v5.25h2.75a.25.25 0 0 0 .25-.25V6.23a.25.25 0 0 0-.094-.195Z","M1.75 16A1.75 1.75 0 0 1 0 14.25V1.75C0 .784.784 0 1.75 0h8.5C11.216 0 12 .784 12 1.75v12.5c0 .085-.006.168-.018.25h2.268a.25.25 0 0 0 .25-.25V8.285a.25.25 0 0 0-.111-.208l-1.055-.703a.749.749 0 1 1 .832-1.248l1.055.703c.487.325.779.871.779 1.456v5.965A1.75 1.75 0 0 1 14.25 16h-3.5a.766.766 0 0 1-.197-.026c-.099.017-.2.026-.303.026h-3a.75.75 0 0 1-.75-.75V14h-1v1.25a.75.75 0 0 1-.75.75Zm-.25-1.75c0 .138.112.25.25.25H4v-1.25a.75.75 0 0 1 .75-.75h2.5a.75.75 0 0 1 .75.75v1.25h2.25a.25.25 0 0 0 .25-.25V1.75a.25.25 0 0 0-.25-.25h-8.5a.25.25 0 0 0-.25.25ZM3.75 6h.5a.75.75 0 0 1 0 1.5h-.5a.75.75 0 0 1 0-1.5ZM3 3.75A.75.75 0 0 1 3.75 3h.5a.75.75 0 0 1 0 1.5h-.5A.75.75 0 0 1 3 3.75Zm4 3A.75.75 0 0 1 7.75 6h.5a.75.75 0 0 1 0 1.5h-.5A.75.75 0 0 1 7 6.75ZM7.75 3h.5a.75.75 0 0 1 0 1.5h-.5a.75.75 0 0 1 0-1.5ZM3 9.75A.75.75 0 0 1 3.75 9h.5a.75.75 0 0 1 0 1.5h-.5A.75.75 0 0 1 3 9.75ZM7.75 9h.5a.75.75 0 0 1 0 1.5h-.5a.75.75 0 0 1 0-1.5Z","M6 2c.306 0 .582.187.696.471L10 10.731l1.304-3.26A.751.751 0 0 1 12 7h3.25a.75.75 0 0 1 0 1.5h-2.742l-1.812 4.528a.751.751 0 0 1-1.392 0L6 4.77 4.696 8.03A.75.75 0 0 1 4 8.5H.75a.75.75 0 0 1 0-1.5h2.742l1.812-4.529A.751.751 0 0 1 6 2Z","M0 8a8 8 0 1 1 16 0A8 8 0 0 1 0 8Zm1.5 0a6.5 6.5 0 1 0 13 0 6.5 6.5 0 0 0-13 0Zm10.28-1.72-4.5 4.5a.75.75 0 0 1-1.06 0l-2-2a.751.751 0 0 1 .018-1.042.751.751 0 0 1 1.042-.018l1.47 1.47 3.97-3.97a.751.751 0 0 1 1.042.018.751.751 0 0 1 .018 1.042Z","M6.457 1.047c.659-1.234 2.427-1.234 3.086 0l6.082 11.378A1.75 1.75 0 0 1 14.082 15H1.918a1.75 1.75 0 0 1-1.543-2.575Zm1.763.707a.25.25 0 0 0-.44 0L1.698 13.132a.25.25 0 0 0 .22.368h12.164a.25.25 0 0 0 .22-.368Zm.53 3.996v2.5a.75.75 0 0 1-1.5 0v-2.5a.75.75 0 0 1 1.5 0ZM9 11a1 1 0 1 1-2 0 1 1 0 0 1 2 0Z","M2.5 1.75v11.5c0 .138.112.25.25.25h3.17a.75.75 0 0 1 0 1.5H2.75A1.75 1.75 0 0 1 1 13.25V1.75C1 .784 1.784 0 2.75 0h8.5C12.216 0 13 .784 13 1.75v7.736a.75.75 0 0 1-1.5 0V1.75a.25.25 0 0 0-.25-.25h-8.5a.25.25 0 0 0-.25.25Zm13.274 9.537v-.001l-4.557 4.45a.75.75 0 0 1-1.055-.008l-1.943-1.95a.75.75 0 0 1 1.062-1.058l1.419 1.425 4.026-3.932a.75.75 0 1 1 1.048 1.074ZM4.75 4h4.5a.75.75 0 0 1 0 1.5h-4.5a.75.75 0 0 1 0-1.5ZM4 7.75A.75.75 0 0 1 4.75 7h2a.75.75 0 0 1 0 1.5h-2A.75.75 0 0 1 4 7.75Z","M8 0a8.2 8.2 0 0 1 .701.031C9.444.095 9.99.645 10.16 1.29l.288 1.107c.018.066.079.158.212.224.231.114.454.243.668.386.123.082.233.09.299.071l1.103-.303c.644-.176 1.392.021 1.82.63.27.385.506.792.704 1.218.315.675.111 1.422-.364 1.891l-.814.806c-.049.048-.098.147-.088.294.016.257.016.515 0 .772-.01.147.038.246.088.294l.814.806c.475.469.679 1.216.364 1.891a7.977 7.977 0 0 1-.704 1.217c-.428.61-1.176.807-1.82.63l-1.102-.302c-.067-.019-.177-.011-.3.071a5.909 5.909 0 0 1-.668.386c-.133.066-.194.158-.211.224l-.29 1.106c-.168.646-.715 1.196-1.458 1.26a8.006 8.006 0 0 1-1.402 0c-.743-.064-1.289-.614-1.458-1.26l-.289-1.106c-.018-.066-.079-.158-.212-.224a5.738 5.738 0 0 1-.668-.386c-.123-.082-.233-.09-.299-.071l-1.103.303c-.644.176-1.392-.021-1.82-.63a8.12 8.12 0 0 1-.704-1.218c-.315-.675-.111-1.422.363-1.891l.815-.806c.05-.048.098-.147.088-.294a6.214 6.214 0 0 1 0-.772c.01-.147-.038-.246-.088-.294l-.815-.806C.635 6.045.431 5.298.746 4.623a7.92 7.92 0 0 1 .704-1.217c.428-.61 1.176-.807 1.82-.63l1.102.302c.067.019.177.011.3-.071.214-.143.437-.272.668-.386.133-.066.194-.158.211-.224l.29-1.106C6.009.645 6.556.095 7.299.03 7.53.01 7.764 0 8 0Zm-.571 1.525c-.036.003-.108.036-.137.146l-.289 1.105c-.147.561-.549.967-.998 1.189-.173.086-.34.183-.5.29-.417.278-.97.423-1.529.27l-1.103-.303c-.109-.03-.175.016-.195.045-.22.312-.412.644-.573.99-.014.031-.021.11.059.19l.815.806c.411.406.562.957.53 1.456a4.709 4.709 0 0 0 0 .582c.032.499-.119 1.05-.53 1.456l-.815.806c-.081.08-.073.159-.059.19.162.346.353.677.573.989.02.03.085.076.195.046l1.102-.303c.56-.153 1.113-.008 1.53.27.161.107.328.204.501.29.447.222.85.629.997 1.189l.289 1.105c.029.109.101.143.137.146a6.6 6.6 0 0 0 1.142 0c.036-.003.108-.036.137-.146l.289-1.105c.147-.561.549-.967.998-1.189.173-.086.34-.183.5-.29.417-.278.97-.423 1.529-.27l1.103.303c.109.029.175-.016.195-.045.22-.313.411-.644.573-.99.014-.031.021-.11-.059-.19l-.815-.806c-.411-.406-.562-.957-.53-1.456a4.709 4.709 0 0 0 0-.582c-.032-.499.119-1.05.53-1.456l.815-.806c.081-.08.073-.159.059-.19a6.464 6.464 0 0 0-.573-.989c-.02-.03-.085-.076-.195-.046l-1.102.303c-.56.153-1.113.008-1.53-.27a4.44 4.44 0 0 0-.501-.29c-.447-.222-.85-.629-.997-1.189l-.289-1.105c-.029-.11-.101-.143-.137-.146a6.6 6.6 0 0 0-1.142 0ZM11 8a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM9.5 8a1.5 1.5 0 1 0-3.001.001A1.5 1.5 0 0 0 9.5 8Z","M6.823 7.823a.25.25 0 0 1 0 .354l-2.396 2.396A.25.25 0 0 1 4 10.396V5.604a.25.25 0 0 1 .427-.177Z","m4.177 7.823 2.396-2.396A.25.25 0 0 1 7 5.604v4.792a.25.25 0 0 1-.427.177L4.177 8.177a.25.25 0 0 1 0-.354Z"];
function mark(i){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('viewBox','0 0 16 16');
 const path=document.createElementNS(svg.namespaceURI,'path');
 path.setAttribute('d',marks[i]);svg.append(path);return svg;
}
function nav(){
 if(el('nav').childElementCount){[...el('nav').children].forEach((b,i)=>b.classList.toggle('active',views[i]===view));return;}
 el('nav').replaceChildren(...views.map(v=>{const b=node('button',v,view===v?'active':'');b.title=v;b.setAttribute('aria-label',v);b.replaceChildren(mark(views.indexOf(v)),node('span',v));b.onclick=()=>{view=v;el('filter').value='';el('search').value='';render();};return b;}));
}
function records(){
 const list=(snapshot?.documents||[]).map(d=>({...d,status:d.files?.receipt?.available&&d.files?.guide?.available?'Concluído':'Pendente',tag:annotations[d.id]||''}));
 const j=snapshot?.job,s=snapshot?.status;
 if(j&&!list.some(d=>d.id===j.id)){
   const stopped=['blocked','existing','identity','payroll','divergent','unknown','cancelled'].includes(s?.stage);
   list.unshift({id:j.id,cnpj:j.cnpj,companyName:j.companyName,period:j.period,das:j.das,files:{},status:stopped?'Pendente':'Em andamento',stage:s?.stage});
 }else if(j){
   const d=list.find(d=>d.id===j.id);d.stage=s?.stage;
   if(d.status!=='Concluído'&&!['blocked','existing','identity','payroll','divergent','unknown','cancelled'].includes(s?.stage))d.status='Em andamento';
 }
 for(const a of snapshot?.audits||[]){
   const match=list.find(d=>annotationKey(d)===a.id);
   if(match)match.audit=a.status;
   else list.push(a);
 }
 return list;
}
function metrics(list){
 const done=list.filter(d=>d.status==='Concluído').length;
 const arr=[['Empresas',list.length,''],['Concluídas',done,'good'],['Pendências',list.filter(d=>d.status==='Pendente').length,'warn'],['Em andamento',list.filter(d=>d.status==='Em andamento').length,'']];
 el('metrics').replaceChildren(...arr.map(([label,n,c],i)=>{let b=node('button',undefined,'metric '+c);b.append(node('small',label),node('b',n));b.onclick=()=>{view=['Empresas','Concluídas','Pendências','Processamento'][i];render();};return b;}));
 let pct=list.length?Math.round(done/list.length*100):0;el('bar').style.width=pct+'%';el('progressText').textContent=pct+'% concluído entre os registros exibidos';
}
async function openDoc(id,kind){
 try{let r=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'open-document',id,kind});if(!r?.ok)throw Error('Arquivo indisponível ou Desktop desatualizado.');}
 catch(e){el('connection').textContent=String(e.message||e);}
}
function docCell(d,kind){
 const td=node('td'),file=d.files?.[kind];
 if(file?.available){let b=node('button','Abrir PDF','doc');b.title=file.path;b.onclick=e=>{e.stopPropagation();openDoc(d.id,kind);};td.append(b);}
 else td.textContent=file?'Arquivo ausente':'—';
 return td;
}
function rows(list){
 const q=el('search').value.toLowerCase(),f=el('filter').value;
 const filtered=list.filter(d=>(d.cnpj+' '+(d.companyName||'')+' '+d.period).toLowerCase().includes(q)&&(!f||d.status===f||d.audit===f)&&
 (view!=='Concluídas'||d.status==='Concluído')&&(view!=='Pendências'||d.status==='Pendente')&&(view!=='Processamento'||d.status==='Em andamento'));
 el('rows').replaceChildren(...filtered.map(d=>{
   const tr=node('tr');tr.dataset.id=d.id;if(d.id===selected)tr.className='selected';
   const company=node('td',d.companyName||d.cnpj);if(d.companyName)company.append(node('small',d.cnpj));
   tr.append(company,node('td',d.period),node('td',d.das?money(d.das):'—'),docCell(d,'receipt'),docCell(d,'guide'));
   let td=node('td');td.append(node('span',d.status,'pill '+(d.status==='Concluído'?'good':'warn')));
   if(d.audit){td.replaceChildren(node('span',d.audit,'pill '+(d.audit==='Divergência'?'bad':d.audit==='Disponível para envio de DAS'?'good':'warn')),node('small','Documentos · '+d.status));}
   const note=annotations[annotationKey(d)]||annotations[d.id];if(note?.state&&note.state!=='Automática')td.append(node('small',note.state));
   if(note?.label)td.append(node('small',note.label));tr.append(td);
   tr.onclick=()=>{selected=d.id;render();};return tr;
 }));
 el('count').textContent=filtered.length+' registro(s)';
}
function details(list){
 const d=list.find(x=>x.id===selected);el('detail').hidden=!d||!['Visão geral','Empresas','Concluídas','Pendências','Processamento'].includes(view);
 if(!d)return;
 if(el('details').contains(document.activeElement)&&['INPUT','SELECT'].includes(document.activeElement.tagName))return;
 const box=el('details');box.replaceChildren(node('p',(d.companyName?d.companyName+' · ':'')+d.cnpj+' · '+d.period),node('p','DAS '+money(d.das)),node('p','Situação: '+d.status));
 if(d.stage)box.append(node('p','Etapa: '+(labels[d.stage]||d.stage)));
 const tag=node('input');tag.placeholder='Etiqueta ou observação';tag.value=d.tag||'';
 const state=node('select');
 for(const value of ['Automática','Em revisão','Refazer','Arquivado','Pendente','Bloqueado','Disponível para envio de DAS']){const o=node('option',value);state.append(o);}
 const note=annotations[annotationKey(d)]||annotations[d.id];
 state.value=note?.state||'Automática';
 tag.value=note?.label||'';
 const save=node('button','Salvar etiqueta e situação');
 save.onclick=async()=>{try{
   const r=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'annotate',id:annotationKey(d),label:tag.value,state:state.value});
   if(!r?.ok)throw Error('Não foi possível salvar. Atualize o Desktop.');
   annotations[annotationKey(d)]={label:tag.value,state:state.value};render();
 }catch(e){el('connection').textContent=e.message;}};
 box.append(node('p','Organização local'),tag,state,save);
 if(note)box.append(node('p','Etiqueta: '+(note.label||'—')+' · '+note.state));
 for(const [kind,label] of [['receipt','Recibo PGDAS'],['guide','Guia DAS']]){
   const f=d.files?.[kind];box.append(node('p',label+' · '+(f?.available?'Arquivado':f?'Arquivo ausente':'Aguardando')));
   if(f)box.append(node('small',f.path));
 }
}
async function render(){
 const j=snapshot?.job,s=snapshot?.status,v=await chrome.storage.local.get(['pilotPaused','pilotCancelled','enabled']);
 const list=records();nav();metrics(list);
 el('title').textContent=view;el('subtitle').textContent='Monitoramento local do PGDAS-D';
 const main=['Visão geral','Empresas','Concluídas','Pendências','Processamento'].includes(view);
 el('overview').hidden=view!=='Visão geral';el('companies').hidden=!main;
 el('diagnostic').hidden=view!=='Diagnóstico';el('historyPanel').hidden=view!=='Diagnóstico';el('queuePanel').hidden=view!=='Pendências';el('settings').hidden=view!=='Configurações';
 el('identity').textContent=j?j.cnpj+' | '+j.period:'Nenhum pacote ativo';
 el('amount').textContent=j?money(j.das):'—';el('stage').textContent=j?(labels[s?.stage]||'Aguardando Chrome'):'—';
 el('age').textContent=s?.time?stamp(s.time):'—';
 const stopped=!j||v.pilotCancelled===j.id;
 el('pause').disabled=stopped||v.pilotPaused===j?.id;el('resume').disabled=stopped||v.pilotPaused!==j?.id;el('stop').disabled=stopped;
 el('controlStatus').textContent=v.enabled===false?'Monitoramento desativado no popup':stopped&&j?'Encerramento solicitado':j&&v.pilotPaused===j.id?'Pausa solicitada':'';
 rows(list);details(list);
 const history=snapshot?.events||[],queue=snapshot?.pending||[];
 el('historyTitle').textContent='Histórico · '+history.length+' eventos recentes';
 el('queueTitle').textContent='Fila de PDFs · '+queue.length+' registros';
 table('history',history.map(([t,id,stage,d])=>[stamp(t),labels[stage]||stage,d,id]));
 table('queue',queue.map(([t,name,path,status])=>[stamp(t),name,path,status]));
}
function table(id,rows){el(id).replaceChildren(...rows.map(row=>{let tr=node('tr');tr.append(...row.map(x=>node('td',x??'')));return tr;}));}
async function refresh(){
 if(busy)return;busy=true;
 try{
 const v=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'monitor'});
 if(!Array.isArray(v?.events)||!Array.isArray(v?.pending))throw Error('Atualize o Desktop para a versão compatível');
 snapshot=v;annotations=v.annotations||{};el('connection').textContent=Array.isArray(v.documents)?'Receptor conectado · '+new Date().toLocaleTimeString('pt-BR'):'Atualize o Desktop para listar documentos arquivados';
 await render();
 }catch(e){el('connection').textContent='Falha de consulta · '+String(e.message||e)+' · Dados podem estar desatualizados';el('pause').disabled=el('resume').disabled=el('stop').disabled=true;}
 finally{busy=false;}
}
el('refresh').onclick=refresh;el('search').oninput=()=>{rows(records());};el('filter').onchange=()=>rows(records());
el('pause').onclick=async()=>{if(snapshot?.job)await chrome.storage.local.set({pilotPaused:snapshot.job.id});await refresh();};
el('resume').onclick=async()=>{let v=await chrome.storage.local.get('pilotPaused');if(snapshot?.job?.id===v.pilotPaused)await chrome.storage.local.remove('pilotPaused');await refresh();};
el('stop').onclick=async()=>{if(snapshot?.job&&confirm('Encerrar o pacote ativo?'))await chrome.storage.local.set({pilotCancelled:snapshot.job.id});await refresh();};
function theme(dark){document.documentElement.classList.toggle('dark',dark);el('theme').textContent=dark?'Tema claro':'Tema escuro';}
chrome.storage.local.get('monitorDark').then(v=>theme(v.monitorDark===true));
async function toggle(){let dark=!document.documentElement.classList.contains('dark');theme(dark);await chrome.storage.local.set({monitorDark:dark});}
el('theme').onclick=toggle;el('themeSettings').onclick=toggle;
chrome.storage.onChanged.addListener((changes,area)=>{if(area==='local'&&changes.monitorDark)theme(changes.monitorDark.newValue===true);});
function layout(compact,folded){
 document.body.classList.toggle('compact',compact);
 document.body.classList.toggle('folded',folded);
 el('density').textContent=compact?'Confortável':'Compactar';
 el('fold').title=folded?'Expandir menu':'Recolher menu';
 el('fold').setAttribute('aria-label',el('fold').title);
 el('fold').replaceChildren(mark(folded?8:7));
}
chrome.storage.local.get(['compact','folded']).then(v=>layout(!!v.compact,!!v.folded));
for(const id of ['density','fold'])el(id).onclick=()=>{
 const compact=document.body.classList.contains('compact')!==(id==='density');
 const folded=document.body.classList.contains('folded')!==(id==='fold');
 layout(compact,folded);chrome.storage.local.set({compact,folded});
};
render();refresh();setInterval(refresh,5000);

