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
let polling=false;
const commands=['ping','inspect','controls','open-profile','profile-form','pgdas-menu','open-pgdas','documents-menu'];
async function pollControl(){
  if(polling)return;
  polling=true;
  try{
    const {enabled=false}=await chrome.storage.local.get('enabled');
    if(!enabled)return;
    const p=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'poll'});
    if(!commands.includes(p?.command)||!/^[a-f0-9]{32}$/.test(p.id))return;
    let screen=null;
    if(p.command!=='ping'){
      const [tab]=await chrome.tabs.query({active:true,lastFocusedWindow:true});
      screen='unavailable';
      if(tab?.url){
        const u=new URL(tab.url);
        if(u.protocol==='https:' && /(^|\.)receita\.(fazenda|economia|federal)\.gov\.br$/.test(u.hostname)){
          screen=/pgdas/i.test(u.pathname)?'pgdas':/simples/i.test(u.hostname+u.pathname)?'simples':/^(cav|ecac)\./i.test(u.hostname)?'ecac':'other';
        }else screen='other';
      }
      if(p.command!=='inspect'){
        const ecacOnly=['controls','open-profile','profile-form'].includes(p.command);
        if(ecacOnly?screen==='ecac':['ecac','pgdas','simples'].includes(screen)){
          const mutates=['open-profile','open-pgdas'].includes(p.command);
          const {lastAttempt}=await chrome.storage.local.get('lastAttempt');
          if(mutates && lastAttempt===p.id)screen='already-attempted';
          else{
            if(mutates)await chrome.storage.local.set({lastAttempt:p.id});
            try{
              const [result]=await chrome.scripting.executeScript({target:{tabId:tab.id},args:[p.command],func:(cmd)=>{
                if(location.protocol!=='https:' || !/(^|\.)receita\.(fazenda|economia|federal)\.gov\.br$/i.test(location.hostname))return 'other';
                if(['controls','open-profile','profile-form'].includes(cmd)&&!/^(cav|ecac)\.receita\.(fazenda|economia|federal)\.gov\.br$/i.test(location.hostname))return 'other';
                const norm=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().replace(/\s+/g,' ').toLowerCase();
                const visible=e=>e.getClientRects().length&&!e.disabled&&e.getAttribute('aria-disabled')!=='true'&&getComputedStyle(e).visibility==='visible';
                const elements=[...document.querySelectorAll('a,button,input[type=button],input[type=submit],[role=button]')].filter(visible);
                const matches=re=>elements.filter(e=>[e.textContent,e.value,e.title,e.getAttribute('aria-label')].some(t=>re.test(norm(t))));
                const profile=/^(alterar|trocar|mudar) perfil( de acesso)?$/;
                const pgdas=/^(pgdas-d|pgdas-d e defis|pgdas-d e defis 2018|pgdas-d e defis - a partir de 2018|programa gerador do documento de arrecadacao do simples nacional)( - a partir de 2018)?$/;
                if(['controls','open-profile','pgdas-menu','open-pgdas'].includes(cmd)){
                  const isProfile=['controls','open-profile'].includes(cmd);
                  const prefix=isProfile?'profile':'pgdas';
                  let list=matches(isProfile?profile:pgdas);
                  if(!isProfile){
                    const exact=list.filter(e=>{
                      if(!e.matches('a[href]'))return false;
                      try{const u=new URL(e.href,location.href);return u.origin===location.origin&&u.pathname.toLowerCase()==='/ecac/aplicacao.aspx'&&u.searchParams.get('id')==='10009';}catch{return false;}
                    });
                    if(exact.length)list=[exact.find(e=>new URL(e.href).searchParams.get('origem')==='menu')||exact[0]];
                  }
                  if(list.length!==1)return prefix+(list.length?'-ambiguous':'-missing');
                  if(cmd.startsWith('open-')){
                    const e=list[0];
                    if(e.matches('input[type=submit]')||e.matches('button[type=submit]')||e.closest('form')&&e.matches('button:not([type])'))return 'unavailable';
                    e.click();
                    return prefix+'-opened';
                  }
                  return prefix+'-found';
                }
                if(cmd==='profile-form'){
                  const target='procurador de pessoa juridica - cnpj';
                  const fields=[...document.querySelectorAll('input:not([type=hidden]):not([type=password])')].filter(e=>{
                    if(!visible(e)||e.readOnly)return false;
                    const labels=[e.title,e.placeholder,e.getAttribute('aria-label'),...Array.from(e.labels||[],l=>l.textContent)];
                    if(labels.some(t=>norm(t)===target))return true;
                    for(let p=e.parentElement,depth=0;p&&depth<5;p=p.parentElement,depth++){
                      const inputs=[...p.querySelectorAll('input:not([type=hidden]):not([type=button]):not([type=submit])')].filter(visible);
                      if(inputs.length>1)break;
                      if(inputs.length===1&&inputs[0]===e&&norm(p.innerText).includes(target)&&!norm(p.innerText).includes('cnpj matriz'))return true;
                    }
                    return false;
                  });
                  return fields.length===1?'form-found':fields.length?'form-ambiguous':'form-missing';
                }
                const guide=matches(/^(gerar|emitir|imprimir|baixar) (a )?(guia )?das$/).filter(e=>!norm(e.textContent).includes('pagar')).length;
                const receipt=matches(/^(consultar|imprimir|baixar|emitir|visualizar) (o )?recibo( de entrega)?$/).length;
                const query=matches(/^(consultar (declaracoes|apuracoes)( transmitidas)?|consulta de declaracoes|declaracoes transmitidas)$/).length;
                return guide&&receipt?'docs-both':guide?'docs-guide':receipt?'docs-receipt':query?'docs-query':'docs-missing';
              }});
              screen=result?.result||'unavailable';
            }catch(e){screen='unavailable';}
          }
        }else screen='other';
      }
    }
    const ack=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'ack',id:p.id,screen});
    if(ack?.ok)await chrome.storage.local.set({status:p.command==='ping'?'Comunicação bidirecional confirmada':'Resultado: '+screen});
  }catch(e){await chrome.storage.local.set({status:String(e.message||e)});}
  finally{polling=false;}
}
async function setupAlarm(){if(!await chrome.alarms.get('ccp-control'))await chrome.alarms.create('ccp-control',{periodInMinutes:0.5});}
chrome.runtime.onInstalled.addListener(setupAlarm);
chrome.runtime.onStartup.addListener(setupAlarm);
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='ccp-control')pollControl();});
chrome.storage.onChanged.addListener((c,area)=>{if(area==='local'&&c.enabled?.newValue)pollControl();});
setupAlarm();
