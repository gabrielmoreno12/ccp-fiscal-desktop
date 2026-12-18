const e=document.getElementById('enabled'),s=document.getElementById('status');
chrome.storage.local.get(['enabled','status']).then(v=>{e.checked=!!v.enabled;s.textContent=v.status||'Aguardando documentos'});
e.addEventListener('change',()=>chrome.storage.local.set({enabled:e.checked}));