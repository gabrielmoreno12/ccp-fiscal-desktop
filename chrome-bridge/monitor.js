const el=id=>document.getElementById(id);
const labels={received:'Recebido',waiting:'Mantenha uma única aba do e-CAC aberta',profile:'Perfil do procurador',period:'Competência',revenue:'Faturamento',activity:'Atividade',allocation:'Receita da atividade',summary:'DAS confere',submitting:'Aguardando confirmação do portal',confirmed:'Transmissão confirmada',documents:'Aguardando os dois PDFs',complete:'Guia e recibo arquivados',blocked:'Tela não reconhecida ou ambígua',existing:'Tentativa anterior ou retificação não reconhecida',identity:'Dados do portal incompatíveis',payroll:'Folha com valor ou formato inesperado',divergent:'DAS divergente',unknown:'Resultado incerto. Consulte o portal antes de tentar novamente',paused:'Pausado',cancelled:'Encerrado'};
let snapshot=null,busy=false;
const stamp=t=>t?new Date(t*1000).toLocaleString('pt-BR'):'—';
function table(id,rows){
 const q=el('search').value.toLocaleLowerCase('pt-BR');const body=el(id);body.replaceChildren();
 for(const row of rows){if(!row.join(' ').toLocaleLowerCase('pt-BR').includes(q))continue;
 const tr=document.createElement('tr');for(const value of row){const td=document.createElement('td');td.textContent=String(value??'');tr.append(td);}body.append(tr);}
}
async function render(){
 const j=snapshot?.job,s=snapshot?.status;
 const v=await chrome.storage.local.get(['pilotPaused','pilotCancelled','enabled']);
 el('identity').textContent=j?j.cnpj+' | '+j.period:'Nenhum pacote ativo';
 el('amount').textContent=j?Number(j.das).toLocaleString('pt-BR',{style:'currency',currency:'BRL'}):'—';
 el('stage').textContent=j?(labels[s?.stage]||'Aguardando Chrome')+(s?.total?' • e-CAC R$ '+s.total.replace('.',','):''):'—';
 el('age').textContent=j?((s?.time?Math.max(0,Math.floor(Date.now()/1000-s.time))+'s':'Sem retorno')+' / '+Math.max(0,Math.floor(j.expires-Date.now()/1000))+'s'):'—';
 const stopped=!j||v.pilotCancelled===j.id;
 el('pause').disabled=stopped||v.pilotPaused===j.id;
 el('resume').disabled=stopped||v.pilotPaused!==j.id;
 el('stop').disabled=stopped;
 el('controlStatus').textContent=v.enabled===false?'Monitoramento fiscal desativado no popup':stopped&&j?'Encerramento solicitado':j&&v.pilotPaused===j.id?'Pausa solicitada':'';
 const history=snapshot?.events||[],queue=snapshot?.pending||[];
 el('historyTitle').textContent='Histórico — '+history.length+' eventos recentes';
 el('queueTitle').textContent='Fila de PDFs — '+queue.length+' registros exibidos';
 table('history',history.map(([t,id,stage,d])=>[stamp(t),labels[stage]||stage,d,id]));
 table('queue',queue.map(([t,name,path,status])=>[stamp(t),name,path,status]));
}
async function refresh(){
 if(busy)return;busy=true;
 try{
 const v=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'monitor'});
 if(!Array.isArray(v?.events)||!Array.isArray(v?.pending))throw Error('Atualize o Desktop para a versão compatível');
 snapshot=v;el('connection').textContent='Receptor local respondeu às '+new Date().toLocaleTimeString('pt-BR');await render();
 }catch(e){el('connection').textContent='Falha de consulta: '+String(e.message||e)+' — dados anteriores podem estar desatualizados';el('pause').disabled=el('resume').disabled=el('stop').disabled=true;}
 finally{busy=false;}
}
el('refresh').onclick=refresh;el('search').oninput=()=>{if(snapshot)render();};
el('pause').onclick=async()=>{if(snapshot?.job)await chrome.storage.local.set({pilotPaused:snapshot.job.id});await refresh();};
el('resume').onclick=async()=>{const v=await chrome.storage.local.get('pilotPaused');if(snapshot?.job?.id===v.pilotPaused)await chrome.storage.local.remove('pilotPaused');await refresh();};
el('stop').onclick=async()=>{if(snapshot?.job&&confirm('Encerrar o pacote ativo?'))await chrome.storage.local.set({pilotCancelled:snapshot.job.id});await refresh();};
refresh();setInterval(refresh,5000);