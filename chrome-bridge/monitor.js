const el=id=>document.getElementById(id);
const labels={received:'Recebido',waiting:'Aguardando aba do e-CAC',profile:'Perfil do procurador',period:'Competência',revenue:'Faturamento',activity:'Atividade',allocation:'Receita da atividade',summary:'DAS confere',submitting:'Aguardando confirmação',confirmed:'Transmissão confirmada',documents:'Aguardando PDFs',complete:'Guia e recibo arquivados',blocked:'Tela não reconhecida',existing:'Tentativa anterior',identity:'Dados incompatíveis',payroll:'Folha inesperada',divergent:'DAS divergente',unknown:'Resultado incerto',paused:'Pausado',cancelled:'Encerrado'};
let snapshot=null,busy=false,view='Visão geral',selected=null,annotations={};
const views=['Visão geral','Empresas','Processamento','Concluídas','Pendências','Diagnóstico','Configurações'];
const stamp=t=>t?new Date(t*1000).toLocaleString('pt-BR'):'—';
const money=s=>Number(s).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=String(text);if(cls)n.className=cls;return n;}
const annotationKey=d=>d.cnpj+'|'+d.period;
function nav(){
 el('nav').replaceChildren(...views.map(v=>{const b=node('button',v,view===v?'active':'');b.onclick=()=>{view=v;el('filter').value='';el('search').value='';render();};return b;}));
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
   if(d.audit){td.replaceChildren(node('span',d.audit,'pill good'),node('small','Documentos · '+d.status));}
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
render();refresh();setInterval(refresh,5000);
