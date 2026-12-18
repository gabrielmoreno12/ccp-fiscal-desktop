chrome.downloads.onChanged.addListener(async delta => {
  if(delta.state?.current !== 'complete') return;
  const [item] = await chrome.downloads.search({id:delta.id});
  if(!item || !/\.pdf$/i.test(item.filename)) return;
  const trusted = [item.url,item.finalUrl,item.referrer].some(s=>{try {const u=new URL(s);return u.protocol==='https:' && /(^|\.)receita\.fazenda\.gov\.br$|(^|\.)receita\.economia\.gov\.br$|(^|\.)receita\.federal\.gov\.br$/.test(u.hostname)}catch{return false}});
  if(!trusted) return;
  const {enabled=false}=await chrome.storage.local.get('enabled'); if(!enabled)return;
  chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'download',path:item.filename},async response=>{
    const error=chrome.runtime.lastError?.message;
    await chrome.storage.local.set({status:error||response?.message||'Sem resposta do componente local'});
  });
});
async function pollControl(){
  const {enabled=false}=await chrome.storage.local.get('enabled');
  if(!enabled)return;
  try {
    const p=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'poll'});
    if(['ping','inspect','controls'].includes(p?.command) && /^[a-f0-9]{32}$/.test(p.id)){
      let screen=null;
      if(p.command==='inspect'||p.command==='controls'){
        const [tab]=await chrome.tabs.query({active:true,lastFocusedWindow:true});
        screen='unavailable';
        if(tab?.url){
          const u=new URL(tab.url);
          if(u.protocol==='https:' && /(^|\.)receita\.(fazenda|economia|federal)\.gov\.br$/.test(u.hostname)){
            screen=/pgdas/i.test(u.pathname)?'pgdas':/simples/i.test(u.hostname+u.pathname)?'simples':/^(cav|ecac)\./i.test(u.hostname)?'ecac':'other';
          } else screen='other';
        }
      }
      if(p.command==='controls'){
        if(screen==='ecac'){
          const [tab]=await chrome.tabs.query({active:true,lastFocusedWindow:true});
          try{
            const [result]=await chrome.scripting.executeScript({target:{tabId:tab.id},func:()=>{
              if(location.protocol!=='https:' || !/^(cav|ecac)\.receita\.(fazenda|economia|federal)\.gov\.br$/i.test(location.hostname))return 'other';
              const normalize=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().replace(/\s+/g,' ').toLowerCase();
              const candidates=[...document.querySelectorAll('a,button,input[type=button],input[type=submit],[role=button]')].filter(e=>{
                if(!e.getClientRects().length||e.disabled||e.getAttribute('aria-disabled')==='true'||getComputedStyle(e).visibility!=='visible')return false;
                return [e.textContent,e.value,e.title,e.getAttribute('aria-label')].some(t=>/^(alterar|trocar|mudar) perfil( de acesso)?$/.test(normalize(t)));
              });
              return candidates.length===1?'profile-found':candidates.length>1?'profile-ambiguous':'profile-missing';
            }});
            screen=result?.result||'unavailable';
          }catch(e){screen='unavailable';}
        }else screen='other';
      }
      const ack=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'ack',id:p.id,screen});
      if(ack?.ok)await chrome.storage.local.set({status:p.command!=='ping'?'Identificação: '+screen:'Comunicação bidirecional confirmada'});
    }
  } catch(e){await chrome.storage.local.set({status:String(e.message||e)});}
}
async function setupAlarm(){if(!await chrome.alarms.get('ccp-control'))await chrome.alarms.create('ccp-control',{periodInMinutes:0.5});}
chrome.runtime.onInstalled.addListener(setupAlarm);
chrome.runtime.onStartup.addListener(setupAlarm);
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='ccp-control')pollControl();});
chrome.storage.onChanged.addListener((c,area)=>{if(area==='local'&&c.enabled?.newValue)pollControl();});
setupAlarm();
