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