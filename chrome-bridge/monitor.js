const el=id=>document.getElementById(id);
const labels={skipped:'Pulado',sent:'Clique em Transmitir realizado. Aguardando confirmação',retry:'Retomando a partir do início',captcha:'Marque “Sou humano” no e-CAC. Se necessário, clique em Prosseguir.',received:'Recebido',waiting:'Aguardando aba do e-CAC',profile:'Perfil do procurador',period:'Competência',revenue:'Faturamento',activity:'Atividade',allocation:'Receita da atividade',summary:'DAS confere',submitting:'Aguardando confirmação',confirmed:'Transmissão confirmada',documents:'Aguardando PDFs',complete:'Documentação arquivada',blocked:'Tela não reconhecida',existing:'Tentativa anterior',identity:'Dados incompatíveis',payroll:'Folha inesperada',divergent:'DAS divergente',unknown:'Resultado incerto',paused:'Pausado',cancelled:'Encerrado'};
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
const selection=new Set();
let visible=[],anchor=null;
function go(next){
 view=next;lastRows='';
 el('filter').value='';el('search').value='';
 selection.clear();anchor=null;
 document.querySelector('main').scrollTop=0;
 render();
}
function nav(){
 if(!el('nav').childElementCount){
   views.forEach((name,i)=>{
     const button=node('button',undefined,'nav-btn');
     button.title=name;button.setAttribute('aria-label',name);
     button.append(mark(i),node('span',name,'nav-label'));
     if(i>0&&i<5)button.append(node('span','0','nav-badge '+(i===4?'red':i===2?'blue':'')));
     button.onclick=()=>go(name);
     el('nav').append(button);
   });
 }
 [...el('nav').children].forEach((button,i)=>{
   button.classList.toggle('active',views[i]===view);
   button.setAttribute('aria-current',views[i]===view?'page':'false');
 });
}
document.addEventListener('keydown',event=>{
 if(el('detail').open||event.metaKey)return;
 const tab=event.ctrlKey&&!event.altKey&&event.key==='Tab';
 const arrow=event.altKey&&!event.ctrlKey&&['ArrowDown','ArrowUp'].includes(event.key);
 if(!tab&&!arrow)return;
 event.preventDefault();
 const delta=(tab?event.shiftKey:event.key==='ArrowUp')?-1:1;
 go(views[(views.indexOf(view)+delta+views.length)%views.length]);
});
function records(){
 const j=snapshot?.job,s=snapshot?.status;
 const groups=new Map();
 const ordered=[...(snapshot?.documents||[])];
 if(j&&!ordered.some(d=>d.id===j.id))ordered.unshift({...j,files:{}});
 for(const d of ordered){
   const key=annotationKey(d);
   const prev=groups.get(key);
   const state=d.id===j?.id?s?.stage:null;
   const complete=d.files?.receipt?.available&&(d.das==='0.00'||d.files?.guide?.available);
   const status=state==='skipped'?'Pulado':state==='divergent'?'Divergência':
     state&&['blocked','existing','identity','payroll','unknown','cancelled'].includes(state)?'Pendente':
     complete&&(d.id!==j?.id||state==='complete')?'Concluído':d.id===j?.id?'Em andamento':'Pendente';
   const row={...d,status,stage:state,previous:[]};
   if(!prev)groups.set(key,row);
   else if(d.id===j?.id){row.previous=[prev,...prev.previous];groups.set(key,row);}
   else prev.previous.push(row);
 }
 for(const a of snapshot?.audits||[]){
   const match=groups.get(a.id);
   if(match){
     if(!(match.status==='Divergência'&&a.status==='Disponível para envio de DAS'))match.audit=a.status;
   }
   else groups.set(a.id,{...a,previous:[]});
 }
 return [...groups.values()];
}
function pending(d){
 return [d.status,d.audit].some(x=>['Pendente','Bloqueado','Divergência'].includes(x));
}
function primary(d){
 return ['Divergência','Bloqueado'].find(x=>x===d.status||x===d.audit)||d.status;
}
function metrics(list){
 const done=list.filter(d=>d.status==='Concluído').length;
 const data=[['Empresas',list.length,'',1],['Concluídas',done,'good',3],
             ['Pendências',list.filter(pending).length,'warn',4],
             ['Em andamento',list.filter(d=>d.status==='Em andamento').length,'',2]];
 data.forEach(([label,n,color,index],i)=>{
   let button=el('metrics').children[i];
   if(!button){
     button=node('button',undefined,'kpi-card '+color);
     button.append(node('small',label,'kpi-label'),node('b','0','kpi-val'));
     button.onclick=()=>go(views[index]);
     el('metrics').append(button);
   }
   button.lastChild.textContent=n;
   el('nav').children[index].lastChild.textContent=n;
 });
 const pct=list.length?Math.round(done/list.length*100):0;
 el('bar').style.width=pct+'%';
 el('bar').parentElement.setAttribute('aria-valuenow',pct);
 el('progressText').textContent=done+' de '+list.length+' concluídos · '+pct+'%';
}
async function openDoc(id,kind){
 try{let r=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'open-document',id,kind});if(!r?.ok)throw Error('Arquivo indisponível ou Desktop desatualizado.');}
 catch(e){el('connection').textContent=String(e.message||e);}
}
function docCell(d,kind){
 const td=node('td'),file=d.files?.[kind];
 if(kind==='guide'&&d.das==='0.00'&&!file)return node('td','Não se aplica');
 if(file?.available){let b=node('button','Abrir PDF','btn btn-sm doc');b.title=file.path;b.onclick=e=>{e.stopPropagation();openDoc(d.id,kind);};td.append(b);}
 else td.textContent=file?'Arquivo ausente':'—';
 return td;
}
function badge(status){
 const color={'Concluído':'green','Disponível para envio de DAS':'green',
   'Divergência':'red','Bloqueado':'red','Em andamento':'blue'}[status]||'yellow';
 return node('span',status,'badge b-'+color);
}
function updateSelection(){
 let total=0,amounts=0;
 for(const row of el('rows').rows){
   const d=visible[row.sectionRowIndex];
   if(!d)continue;
   const checked=selection.has(d.id);
   row.setAttribute('aria-selected',String(checked));
   if(checked&&d.das!=null&&d.das!==''&&Number.isFinite(Number(d.das))){
     total+=Math.round(Number(d.das)*100);amounts++;
   }
 }
 el('count').textContent='Selecionadas: '+selection.size+' de '+visible.length+
   (amounts?' · DAS: '+money(total/100)+(amounts<selection.size?' (parcial)':''):'');
 el('inspect').disabled=selection.size!==1;
 el('clear').disabled=!selection.size;
 el('all').disabled=!visible.length;
}
function choose(index,event){
 const id=visible[index].id;
 const start=visible.findIndex(d=>d.id===anchor);
 const toggle=event.ctrlKey||event.metaKey;
 if(!toggle)selection.clear();
 if(event.shiftKey&&start>=0){
   for(const d of visible.slice(Math.min(index,start),Math.max(index,start)+1))selection.add(d.id);
 }else{
   if(toggle&&selection.has(id))selection.delete(id);else selection.add(id);
   anchor=id;
 }
 updateSelection();
}
function inspect(){
 if(selection.size!==1)return;
 selected=selection.values().next().value;
 el('detailStatus').textContent='';
 details(visible);
 el('detail').showModal();
}
el('inspect').onclick=inspect;
el('close').onclick=()=>el('detail').close();
el('detail').onclose=()=>{selected=null;};
el('all').onclick=()=>{visible.forEach(d=>selection.add(d.id));updateSelection();};
el('clear').onclick=()=>{selection.clear();anchor=null;updateSelection();};
el('companyTable').onkeydown=e=>{
 if(e.ctrlKey&&e.key.toLowerCase()==='a'){e.preventDefault();el('all').click();}
};
function rows(list){
 const q=el('search').value.trim().toLowerCase(),f=el('filter').value;
 const digits=/^[0-9./ -]+$/.test(q)?q.replace(/\D/g,''):'';
 visible=list.filter(d=>((d.cnpj+' '+(d.companyName||'')+' '+d.period).toLowerCase().includes(q)||
   (digits&&d.cnpj.includes(digits)))&&
   (!f||d.status===f||(d.audit===f&&(f!=='Disponível para envio de DAS'||primary(d)===f)))&&(view!=='Concluídas'||d.status==='Concluído')&&
   (view!=='Pendências'||pending(d))&&(view!=='Processamento'||d.status==='Em andamento'));
 const ids=new Set(visible.map(d=>d.id));
 for(const id of selection)if(!ids.has(id))selection.delete(id);
 if(!ids.has(anchor))anchor=null;
 const focus=document.activeElement;
 const old=focus.closest('#rows tr');
 const rowIndex=old?.dataset.id,cell=focus.closest('td')?.cellIndex;
 el('rows').replaceChildren(...visible.map((d,index)=>{
   const tr=node('tr',undefined,'clickable');
   tr.dataset.id=d.id;tr.tabIndex=0;
   tr.classList.toggle('divergence',[d.audit,d.status].includes('Divergência')||d.stage==='divergent');
   const company=node('td',d.companyName||d.cnpj);
   if(d.companyName)company.append(node('small',d.cnpj));
   const td=node('td');
   td.append(badge(primary(d)));
   if(d.audit)td.append(node('small',primary(d)===d.status?'Conferência · '+d.audit:'Documentos · '+d.status));
   if(d.previous?.length)td.append(node('small',d.previous.length+' tentativa(s) anterior(es)'));
   if(d.stage)td.append(node('small',labels[d.stage]||d.stage));
   const note=annotations[annotationKey(d)]||annotations[d.id];
   if(note?.state&&note.state!=='Automática')td.append(node('small',note.state));
   if(note?.label)td.append(node('small',note.label));
   tr.append(company,td,node('td',d.period),node('td',d.das!=null&&d.das!==''?money(d.das):'—'),docCell(d,'receipt'),docCell(d,'guide'));
   tr.onclick=e=>choose(index,e);
   tr.ondblclick=e=>{if(!e.target.closest('button'))inspect();};
   tr.onkeydown=e=>{
     if(e.target!==tr)return;
     if(e.key===' '||e.key==='Enter'){e.preventDefault();choose(index,e);if(e.key==='Enter')inspect();}
     if(['ArrowDown','ArrowUp'].includes(e.key)){
       e.preventDefault();const next=index+(e.key==='ArrowDown'?1:-1);
       if(visible[next]){el('rows').rows[next].focus();choose(next,e);}
     }
   };
   return tr;
 }));
 if(!visible.length){
   const empty=node('tr'),td=node('td','Nenhuma empresa para estes filtros.');
   td.colSpan=6;empty.append(td);el('rows').append(empty);
 }
 updateSelection();
 if(old){
   const row=el('rows').rows[visible.findIndex(d=>d.id===rowIndex)];
   (row?.cells[cell]?.querySelector('button')||row)?.focus({preventScroll:true});
 }
}
function details(list){
 const d=list.find(x=>x.id===selected);
 if(!d)return;
 const box=el('details');box.replaceChildren(node('p',(d.companyName?d.companyName+' · ':'')+d.cnpj+' · '+d.period),node('p','DAS '+(d.das==null||d.das===''?'—':money(d.das))),node('p','Situação: '+primary(d)));
 if(d.stage)box.append(node('p','Etapa: '+(labels[d.stage]||d.stage)));
 const tag=node('input',undefined,'input');tag.maxLength=120;tag.setAttribute('aria-label','Etiqueta ou observação');tag.placeholder='Etiqueta ou observação';tag.value=d.tag||'';
 const state=node('select',undefined,'select');state.setAttribute('aria-label','Situação local');
 for(const value of ['Automática','Em revisão','Refazer','Arquivado','Pendente','Bloqueado','Disponível para envio de DAS']){const o=node('option',value);state.append(o);}
 const note=annotations[annotationKey(d)]||annotations[d.id];
 state.value=note?.state||'Automática';
 tag.value=note?.label||'';
 const save=node('button','Salvar etiqueta e situação','btn btn-primary');
 save.onclick=async()=>{save.disabled=true;try{
   const r=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'annotate',id:annotationKey(d),label:tag.value,state:state.value});
   if(!r?.ok)throw Error('Não foi possível salvar. Atualize o Desktop.');
   annotations[annotationKey(d)]={label:tag.value,state:state.value};el('detailStatus').textContent='Etiqueta e situação salvas.';render();
 }catch(e){el('detailStatus').textContent=e.message;}finally{save.disabled=false;}};
 for(const item of d.previous||[]){
   box.append(node('p','Tentativa anterior · '+stamp(item.stamp)+' · '+item.status));
   for(const k of ['receipt','guide'])if(item.files?.[k]?.available){
     const b=node('button',k==='guide'?'Guia anterior':'Recibo anterior','btn btn-sm');
     b.onclick=()=>openDoc(item.id,k);box.append(b);
   }
 }
 box.append(node('p','Organização local'),tag,state,save);
 if(note)box.append(node('p','Etiqueta: '+(note.label||'—')+' · '+note.state));
 for(const [kind,label] of [['receipt','Recibo PGDAS'],['guide','Guia DAS']]){
   if(kind==='guide'&&d.das==='0.00'&&!d.files?.guide)continue;
   const f=d.files?.[kind];box.append(node('p',label+' · '+(f?.available?'Arquivado':f?'Arquivo ausente':'Aguardando')));
   if(f)box.append(node('small',f.path));
 }
}
let lastRows='',lastEvents='',lastQueue='';
async function render(){
 const v=await chrome.storage.local.get(['pilotSkip','pilotPaused','pilotCancelled','enabled','pilot']);
 const j=snapshot?.job,s=snapshot?.status;
 const list=records();nav();metrics(list);
 el('title').textContent=view;el('subtitle').textContent='Monitoramento local do PGDAS-D';
 const main=['Visão geral','Empresas','Concluídas','Pendências','Processamento'].includes(view);
 el('overview').hidden=view!=='Visão geral';el('companies').hidden=!main;
 el('diagnostic').hidden=view!=='Diagnóstico';el('historyPanel').hidden=view!=='Diagnóstico';el('queuePanel').hidden=view!=='Pendências';el('settings').hidden=view!=='Configurações';
 el('process').hidden=!['Visão geral','Processamento'].includes(view);
 el('capture').textContent='Captura de PDFs · '+(v.enabled===false?'Desativada':'Ativa');
 el('identity').textContent=j?[j.companyName,j.cnpj,j.adjustedRevenue?'Receita informada':j.manualSN?'SN manual · Comércio':''].filter(Boolean).join(' · '):'Nenhum pacote ativo';
 el('amount').textContent=j?j.period+' · '+money(j.das):'—';const detail=v.pilot?.id===j?.id&&v.pilot?.stage===s?.stage?v.pilot?.detail:null;
 el('stage').textContent=j?(detail||labels[s?.stage]||'Aguardando Chrome'):'—';
 el('age').textContent=s?.time?stamp(s.time):'—';
 const stopped=!j||['skipped','blocked','existing','identity','payroll','divergent','unknown','cancelled','complete'].includes(s?.stage)||v.pilotCancelled===j.id||el('connection').classList.contains('offline');
 el('skip').disabled=stopped||v.enabled===false||j.mode!=='pgdas-v2'||v.pilotSkip===j.id||
   (v.pilot?.id===j.id&&v.pilot.reserved)||['submitting','sent','confirmed','documents'].includes(s?.stage);
 el('pause').disabled=stopped||v.pilotPaused===j?.id;el('resume').disabled=stopped||v.pilotPaused!==j?.id;el('stop').disabled=stopped;
 el('controlStatus').textContent=v.enabled===false?'Monitoramento desativado no popup':j&&v.pilotCancelled===j.id?'Encerramento solicitado':j&&v.pilotPaused===j.id?'Pausa solicitada':'';
 el('activity').hidden=stopped||v.enabled===false||v.pilotPaused===j?.id||
   ['skipped','blocked','existing','identity','payroll','divergent','unknown','cancelled','complete','paused'].includes(s?.stage);
 const signature=main?JSON.stringify([view,list,annotations,el('search').value,el('filter').value]):'';
 if(main&&signature!==lastRows)rows(list);
 lastRows=signature;
 el('runPanel').hidden=!['Processamento','Diagnóstico'].includes(view);
 if(!el('runPanel').hidden){
   const runs=snapshot?.runs||[];
   el('erase').disabled=!!j||!Array.isArray(snapshot?.runs);
   el('runCounts').textContent=['Sucesso','Pendente','Pulado','Erro','Intervenção','PDFs recuperados']
     .map(key=>key+' '+runs.filter(row=>row[7]===key).length).join(' · ');
   table('runs',runs);
 }
 if(selected&&!list.some(row=>row.id===selected)&&el('detail').open)el('detail').close();
 const history=snapshot?.events||[],queue=snapshot?.pending||[];
 el('historyTitle').textContent='Histórico · '+history.length+' eventos recentes';
 el('queueTitle').textContent='Fila de PDFs · '+queue.length+' registros';
 if(view==='Diagnóstico'&&lastEvents!==JSON.stringify(history)){lastEvents=JSON.stringify(history);table('history',history.map(([t,id,stage,d])=>[stamp(t),labels[stage]||stage,d,id]));}
 if(view==='Pendências'&&lastQueue!==JSON.stringify(queue)){lastQueue=JSON.stringify(queue);table('queue',queue.map(([t,name,path,status])=>[stamp(t),name,path,status]));}
}
function table(id,rows){el(id).replaceChildren(...rows.map(row=>{let tr=node('tr');tr.append(...row.map(x=>node('td',x??'')));return tr;}));}
async function monitorSnapshot(){
 const name='br.com.ccp.fiscal_bridge';
 if(!chrome.runtime.connectNative)return chrome.runtime.sendNativeMessage(name,{action:'monitor'});
 const port=chrome.runtime.connectNative(name);
 try{
   return await new Promise((resolve,reject)=>{
     let data='';
     const timer=setTimeout(()=>reject(Error('Tempo de resposta excedido')),20000);
     port.onDisconnect.addListener(()=>{clearTimeout(timer);reject(Error(chrome.runtime.lastError?.message||'Receptor desconectado'));});
     port.onMessage.addListener(v=>{
       if(typeof v?.part!=='string'){clearTimeout(timer);resolve(v);return;}
       data+=v.part;
       if(v.done){
         clearTimeout(timer);
         try{resolve(JSON.parse(data))}catch(e){reject(e)}
       }
     });
     port.postMessage({action:'monitor',stream:true});
   });
 }finally{port.disconnect();}
}
async function refresh(){
 if(busy)return;busy=true;
 try{
 const v=await monitorSnapshot();
 if(!Array.isArray(v?.events)||!Array.isArray(v?.pending))throw Error('Atualize o Desktop para a versão compatível');
 el('connection').classList.toggle('offline',!Array.isArray(v.documents));snapshot=v;annotations=v.annotations||{};el('connection').textContent=Array.isArray(v.documents)?'Receptor conectado · '+new Date().toLocaleTimeString('pt-BR'):'Atualize o Desktop para listar documentos arquivados';
 await render();
 }catch(e){el('connection').classList.add('offline');el('activity').hidden=true;el('connection').textContent='Falha de consulta · '+String(e.message||e)+' · Dados podem estar desatualizados';el('skip').disabled=el('erase').disabled=el('pause').disabled=el('resume').disabled=el('stop').disabled=true;}
 finally{busy=false;}
}
el('refresh').onclick=refresh;el('search').oninput=el('filter').onchange=()=>{lastRows='';rows(records());};
el('skip').onclick=async()=>{if(snapshot?.job)await chrome.storage.local.set({pilotSkip:snapshot.job.id});await refresh();};
el('erase').onclick=async()=>{
 const choice=el('scope'),scope=choice.value;
 if(busy||snapshot?.job||!confirm('Apagar '+choice.selectedOptions[0].textContent+' de todas as competências no Bridge e Desktop? Limpar resultados também remove aprovações manuais. A ação é irreversível. PDFs, bloqueios de envio, conferências e cadastros serão preservados.'))return;
 busy=true;
 try{
   const response=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'clear-pgdas',scope,confirm:true});
   el('eraseStatus').textContent=response?.ok?'Limpeza concluída.':response?.error||'Limpeza não confirmada.';
 }catch{el('eraseStatus').textContent='Verifique a conexão com o Desktop.';}
 finally{busy=false;await refresh();}
};
el('pause').onclick=async()=>{if(snapshot?.job)await chrome.storage.local.set({pilotPaused:snapshot.job.id});await refresh();};
el('resume').onclick=async()=>{let v=await chrome.storage.local.get('pilotPaused');if(snapshot?.job?.id===v.pilotPaused)await chrome.storage.local.remove('pilotPaused');await refresh();};
el('stop').onclick=async()=>{if(snapshot?.job&&confirm('Encerrar o pacote ativo?'))await chrome.storage.local.set({pilotCancelled:snapshot.job.id});await refresh();};
function layout(compact,folded){
 document.documentElement.dataset.compact=String(compact);
 el('compact').checked=compact;
 document.querySelector('aside').classList.toggle('collapsed',folded);
 document.body.classList.toggle('compact',compact);
 document.body.classList.toggle('folded',folded);
 el('density').textContent=compact?'Confortável':'Compactar';
 el('fold').title=folded?'Expandir menu':'Recolher menu';
 el('fold').setAttribute('aria-label',el('fold').title);
 el('fold').replaceChildren(mark(folded?8:7),node('span','Menu'));
}
el('compact').onchange=()=>el('density').click();
chrome.storage.local.get(['compact','folded']).then(v=>layout(!!v.compact,!!v.folded));
for(const id of ['density','fold'])el(id).onclick=()=>{
 const compact=document.body.classList.contains('compact')!==(id==='density');
 const folded=document.body.classList.contains('folded')!==(id==='fold');
 layout(compact,folded);chrome.storage.local.set({compact,folded});
};
el('manualCapture').onchange=()=>chrome.storage.local.set({manualCapture:el('manualCapture').checked});
chrome.storage.local.get('manualCapture').then(v=>el('manualCapture').checked=v.manualCapture===true);
render();refresh();setInterval(()=>{if(!document.hidden)refresh()},5000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});

