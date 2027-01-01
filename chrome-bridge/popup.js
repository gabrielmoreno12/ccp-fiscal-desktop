document.getElementById('rba').onclick=()=>chrome.tabs.create({url:chrome.runtime.getURL('rba-panel.html')});
const e=document.getElementById('enabled'),s=document.getElementById('status');
let current=null;
async function render(){
 const v=await chrome.storage.local.get(['enabled','status','pilot','pilotSkip','pilotPaused','pilotCancelled']);
 e.checked=v.enabled!==false;s.textContent=v.status||'Aguardando documentos';
 current=v.pilot&&v.pilot.expires>Date.now()/1000?v.pilot:null;
const labels={skipped:'Pulado',sent:'Clique em Transmitir realizado. Aguardando confirmação',retry:'Retomando a partir do início',captcha:'Marque “Sou humano” no e-CAC. Se necessário, clique em Prosseguir.',received:'Recebido',waiting:'Mantenha uma única aba do e-CAC aberta',profile:'Perfil do procurador',period:'Competência',revenue:'Faturamento',activity:'Atividade',allocation:'Receita da atividade',summary:'DAS confere',submitting:'Aguardando confirmação do portal',confirmed:'Transmissão confirmada',documents:'Aguardando documentação',complete:'Documentação arquivada',blocked:'Tela não reconhecida ou ambígua',existing:'Tentativa anterior ou retificação não reconhecida',identity:'Dados do portal incompatíveis',payroll:'Folha com formato inesperado ou alterada',divergent:'DAS divergente',unknown:'Resultado incerto. Consulte o portal antes de tentar novamente',paused:'Pausado',cancelled:'Encerrado'};
 document.getElementById('job').textContent=current?[current.companyName,current.cnpj,current.period,current.adjustedRevenue?'Receita informada':current.manualSN?'SN manual · Comércio':''].filter(Boolean).join(' · '):'Nenhum pacote ativo';
 document.getElementById('identify').disabled=!current;
 document.getElementById('revenue').textContent=current?'Faturamento SN: '+Number(current.revenue).toLocaleString('pt-BR',{style:'currency',currency:'BRL'}):'';
 document.getElementById('stage').textContent=current?('DAS esperado: R$ '+Number(current.das).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2})+' — '+(current.detail||labels[current.stage]||current.stage)):'';
 const paused=current && v.pilotPaused===current.id;
 const stopped=!current||v.pilotCancelled===current.id;
 const terminal=current && ['skipped','blocked','existing','identity','payroll','divergent','unknown','cancelled','complete'].includes(current.stage);
 const running=!stopped && !paused && e.checked && !terminal;
 const badge=document.getElementById('state');
 badge.textContent=!e.checked?'Desativado':stopped?'Inativo':paused?'Pausado':terminal?(current.stage==='complete'?'Concluído':'Verificar'):'Em andamento';
 badge.className='badge '+(running?'b-blue':!e.checked||stopped?'b-gray':paused?'b-yellow':current.stage==='complete'?'b-green':'b-red');
 document.getElementById('activity').hidden=!running;
 document.getElementById('skip').disabled=!!terminal||stopped||!e.checked||current.mode!=='pgdas-v2'||current.reserved||v.pilotSkip===current.id;
 document.getElementById('pause').disabled=!!terminal||stopped||v.pilotPaused===current.id;
 document.getElementById('resume').disabled=!!terminal||stopped||v.pilotPaused!==current.id;
 document.getElementById('stop').disabled=!!terminal||stopped;
}
document.getElementById('identify').onclick=async()=>{
 const screen=document.getElementById('screen');
 try{const reply=await chrome.runtime.sendMessage({type:'identify-stage',id:current?.id});screen.textContent=reply?.label||'Tela não reconhecida.';}
 catch{screen.textContent='Não foi possível consultar a aba do e-CAC.';}
};
e.addEventListener('change',()=>chrome.storage.local.set({enabled:e.checked}));
document.getElementById('skip').onclick=()=>current&&chrome.storage.local.set({pilotSkip:current.id});
document.getElementById('pause').onclick=()=>current&&chrome.storage.local.set({pilotPaused:current.id});
document.getElementById('resume').onclick=()=>chrome.storage.local.remove('pilotPaused');
document.getElementById('stop').onclick=()=>current&&chrome.storage.local.set({pilotCancelled:current.id});
chrome.storage.onChanged.addListener(render);render();
document.getElementById('monitor').onclick=()=>chrome.windows.create({url:chrome.runtime.getURL('monitor.html'),type:'popup',width:1060,height:800});
