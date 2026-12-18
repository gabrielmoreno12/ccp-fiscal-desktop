const e=document.getElementById('enabled'),s=document.getElementById('status');
let current=null;
async function render(){
 const v=await chrome.storage.local.get(['enabled','status','pilot','pilotPaused','pilotCancelled']);
 e.checked=!!v.enabled;s.textContent=v.status||'Aguardando documentos';
 current=v.pilot&&v.pilot.expires>Date.now()/1000?v.pilot:null;
 const labels={received:'Pacote recebido', 'profile-required':'Selecione manualmente o perfil correto', 'profile-confirmed':'Perfil confirmado', 'pgdas-opened':'Abertura do PGDAS solicitada', 'manual-check':'PGDAS aberto — conferência manual necessária',blocked:'Bloqueado — confira a aba',paused:'Pausado',cancelled:'Encerrado'};
 document.getElementById('job').textContent=current?current.cnpj+' | '+current.period:'Nenhum pacote ativo';
 document.getElementById('stage').textContent=current?('DAS esperado: R$ '+current.das.replace('.',',')+' — '+(labels[current.stage]||current.stage)):'';
 const stopped=!current||v.pilotCancelled===current.id;
 document.getElementById('pause').disabled=stopped||v.pilotPaused===current.id;
 document.getElementById('resume').disabled=stopped||v.pilotPaused!==current.id;
 document.getElementById('stop').disabled=stopped;
}
e.addEventListener('change',()=>chrome.storage.local.set({enabled:e.checked}));
document.getElementById('pause').onclick=()=>current&&chrome.storage.local.set({pilotPaused:current.id});
document.getElementById('resume').onclick=()=>chrome.storage.local.remove('pilotPaused');
document.getElementById('stop').onclick=()=>current&&chrome.storage.local.set({pilotCancelled:current.id});
chrome.storage.onChanged.addListener(render);render();
document.getElementById('monitor').onclick=()=>chrome.tabs.create({url:chrome.runtime.getURL('monitor.html'),active:false});
