const e=document.getElementById('enabled'),s=document.getElementById('status');
let current=null;
async function render(){
 const v=await chrome.storage.local.get(['enabled','status','pilot','pilotPaused','pilotCancelled']);
 e.checked=v.enabled!==false;s.textContent=v.status||'Aguardando documentos';
 current=v.pilot&&v.pilot.expires>Date.now()/1000?v.pilot:null;
const labels={received:'Recebido',waiting:'Mantenha uma única aba do e-CAC aberta',profile:'Perfil do procurador',period:'Competência',revenue:'Faturamento',activity:'Atividade',allocation:'Receita da atividade',summary:'DAS confere',submitting:'Aguardando confirmação do portal',confirmed:'Transmissão confirmada',documents:'Aguardando os dois PDFs',complete:'Guia e recibo arquivados',blocked:'Tela não reconhecida ou ambígua',existing:'Tentativa anterior ou retificação não reconhecida',identity:'Dados do portal incompatíveis',payroll:'Folha com valor ou formato inesperado',divergent:'DAS divergente',unknown:'Resultado incerto. Consulte o portal antes de tentar novamente',paused:'Pausado',cancelled:'Encerrado'};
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
document.getElementById('monitor').onclick=()=>chrome.windows.create({url:chrome.runtime.getURL('monitor.html'),type:'popup',width:1060,height:800});
function theme(dark){document.documentElement.classList.toggle('dark',dark);document.getElementById('theme').textContent=dark?'Tema claro':'Tema escuro';}
chrome.storage.local.get('monitorDark').then(v=>theme(v.monitorDark===true));
document.getElementById('theme').onclick=async()=>{const dark=!document.documentElement.classList.contains('dark');theme(dark);await chrome.storage.local.set({monitorDark:dark});};

chrome.storage.onChanged.addListener((changes,area)=>{if(area==='local'&&changes.monitorDark)theme(changes.monitorDark.newValue===true);});
