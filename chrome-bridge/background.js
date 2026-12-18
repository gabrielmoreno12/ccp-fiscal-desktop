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
const commands=['ping','inspect','controls','open-profile','profile-form','pgdas-menu','open-pgdas','documents-menu','fill-cnpj','verify-profile','open-simples','period-form','fill-period','official-table','monthly-menu','query-menu'];
async function pollControl(){
  if(polling)return;
  polling=true;
  try{
    const {enabled=false}=await chrome.storage.local.get('enabled');
    if(!enabled)return;
    if(await runJob())return;
    const p=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'poll'});
    if(!commands.includes(p?.command)||!/^[a-f0-9]{32}$/.test(p.id))return;
    let screen=null,values=null;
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
        const ecacOnly=['controls','open-profile','profile-form','fill-cnpj','open-simples'].includes(p.command);
        if(ecacOnly?screen==='ecac':['ecac','pgdas','simples'].includes(screen)){
          const mutates=['open-profile','open-pgdas','fill-cnpj','open-simples','fill-period','monthly-menu','query-menu'].includes(p.command);
          const {lastAttempt}=await chrome.storage.local.get('lastAttempt');
          if(mutates && lastAttempt===p.id)screen='already-attempted';
          else{
            if(mutates)await chrome.storage.local.set({lastAttempt:p.id});
            try{
              const [result]=await chrome.scripting.executeScript({target:{tabId:tab.id},args:[p.command,p.cnpj||null,p.period||null],func:(cmd,cnpj,period)=>{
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
                if(['profile-form','fill-cnpj'].includes(cmd)){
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
                  if(fields.length!==1)return fields.length?'form-ambiguous':'form-missing';
                  if(cmd==='profile-form')return 'form-found';
                  if(!/^\d{14}$/.test(cnpj||''))return 'unavailable';
                  const field=fields[0];
                  field.focus(); field.value=cnpj; field.dispatchEvent(new Event('input',{bubbles:true})); field.dispatchEvent(new Event('change',{bubbles:true}));
                  return field.value.replace(/\D/g,'')===cnpj?'cnpj-filled':'unavailable';
                }
                if(cmd==='open-simples'){
                  const list=matches(/^simples nacional$/);
                  if(list.length!==1)return list.length?'simples-ambiguous':'simples-missing';
                  if(list[0].matches('input[type=submit],button[type=submit]'))return 'unavailable';
                  list[0].click();return 'simples-opened';
                }
                if(['verify-profile','period-form','fill-period','official-table','monthly-menu','query-menu'].includes(cmd)){
                  const body=document.body.innerText;
                  const ids=[...body.matchAll(/Procurador de:\s*(\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2})/gi)].map(m=>m[1].replace(/\D/g,''));
                  if(!ids.length)return 'profile-unverified';
                  if(ids.some(id=>id!==cnpj))return 'profile-mismatch';
                  if(cmd==='verify-profile')return 'profile-match';
                  if(!/pgdas-d\s*2018/i.test(body))return 'unavailable';
                  if(cmd==='monthly-menu'||cmd==='query-menu'){
                    const prefix=cmd==='monthly-menu'?'monthly':'query';
                    const list=matches(cmd==='monthly-menu'?/^declaracao mensal$/:/^consultar declaracoes$/);
                    if(list.length!==1)return prefix+(list.length?'-ambiguous':'-missing');
                    const e=list[0];if(e.matches('input[type=submit],button[type=submit]')||e.closest('form')&&e.matches('button:not([type])'))return 'unavailable';
                    e.click();return prefix+'-opened';
                  }
                  if(cmd==='period-form'||cmd==='fill-period'){
                    const fields=[...document.querySelectorAll('input[type=text],input:not([type]),input[type=tel]')].filter(e=>{
                      if(!visible(e)||e.readOnly)return false;
                      const labels=[e.title,e.placeholder,e.getAttribute('aria-label'),...Array.from(e.labels||[],l=>l.textContent)];
                      if(labels.some(t=>/periodo de apuracao|mm\/aaaa/.test(norm(t))))return true;
                      for(let p=e.parentElement,depth=0;p&&depth<4;p=p.parentElement,depth++){
                        const inputs=[...p.querySelectorAll('input[type=text],input:not([type]),input[type=tel]')].filter(visible);
                        if(inputs.length>1)break;
                        if(inputs.length===1&&/informe o periodo de apuracao/.test(norm(p.innerText)))return true;
                      }return false;
                    });
                    if(fields.length!==1)return fields.length?'period-ambiguous':'period-missing';
                    if(cmd==='period-form')return 'period-found';
                    if(!/^(0[1-9]|1[0-2])\/2026$/.test(period||''))return 'unavailable';
                    const field=fields[0];field.focus();field.value=period;field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));
                    return field.value===period?'period-filled':'unavailable';
                  }
                  // Require explicit displayed competence, not merely a period elsewhere on page.
                  const periods=[...body.matchAll(/(?:per[ií]odo de apura[çc][ãa]o|compet[eê]ncia)\s*:\s*(\d{2}\/\d{4})/gi)].map(m=>m[1]);
                  if(!periods.length||periods.some(x=>x!==period))return 'period-unverified';
                  const tables=[...document.querySelectorAll('table')].filter(t=>visible(t)&&/resumo da declaracao no simples nacional/.test(norm(t.innerText)));
                  const keys=['IRPJ','CSLL','COFINS','PIS','CPP','IPI','ICMS','ISS','TOTAL'];
                  const found=[];
                  for(const t of tables){
                    const rows=[...t.rows];
                    for(let i=0;i<rows.length-1;i++){
                      const h=[...rows[i].cells].map(c=>norm(c.innerText));
                      if(h.join('|')!=='irpj|csll|cofins|pis/pasep|inss/cpp|ipi|icms|iss|total')continue;
                      const v=[...rows[i+1].cells].map(c=>c.innerText.trim());
                      if(v.length===9&&v.every(x=>/^(?:\d+|\d{1,3}(?:\.\d{3})+),\d{2}$/.test(x)))found.push(Object.fromEntries(keys.map((k,j)=>[k,v[j]])));
                    }
                  }
                  if(found.length!==1)return found.length?'official-ambiguous':'official-missing';
                  return {screen:'official-found',values:found[0]};
                }
                const guide=matches(/^(gerar|emitir|imprimir|baixar) (a )?(guia )?das$/).filter(e=>!norm(e.textContent).includes('pagar')).length;
                const receipt=matches(/^(consultar|imprimir|baixar|emitir|visualizar) (o )?recibo( de entrega)?$/).length;
                const query=matches(/^(consultar (declaracoes|apuracoes)( transmitidas)?|consulta de declaracoes|declaracoes transmitidas)$/).length;
                return guide&&receipt?'docs-both':guide?'docs-guide':receipt?'docs-receipt':query?'docs-query':'docs-missing';
              }});
              const answer=result?.result;
              if(answer&&typeof answer==='object'){screen=answer.screen;values=answer.values;}else screen=answer||'unavailable';
            }catch(e){screen='unavailable';}
          }
        }else screen='other';
      }
    }
    const ack=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'ack',id:p.id,screen,values});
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

async function runJob(){
  const host='br.com.ccp.fiscal_bridge';
  const {job}=await chrome.runtime.sendNativeMessage(host,{action:'job-poll'});
  if(!job){await chrome.storage.local.remove(['pilot']);return false;}
  if(job.mode!=='pilot'||job.annex!=='III'||job.regime!=='competencia'||!/^\d{14}$/.test(job.cnpj)||! /^(0[1-9]|1[0-2])\/2026$/.test(job.period))return true;
  const state=await chrome.storage.local.get(['pilot','pilotPaused','pilotCancelled']);
  const prev=state.pilot?.id===job.id?state.pilot:null;
  const report=async(stage,tabId=prev?.tabId??null)=>{
    await chrome.storage.local.set({pilot:{...job,stage,tabId}});
    await chrome.runtime.sendNativeMessage(host,{action:'job-progress',id:job.id,stage});
  };
  if(state.pilotCancelled===job.id){await report('cancelled');return true;}
  if(state.pilotPaused===job.id){await report('paused');return true;}
  if(!prev){await report('received');return true;}
  if(['manual-check','blocked','cancelled'].includes(prev.stage))return true;
  let tab;
  if(prev.tabId!==null){try{tab=await chrome.tabs.get(prev.tabId);}catch{await report('blocked');return true;}}
  else{[tab]=await chrome.tabs.query({active:true,lastFocusedWindow:true});}
  if(!tab?.url)return true;
  const u=new URL(tab.url);
  if(u.origin!=='https://cav.receita.fazenda.gov.br')return true;
  if(prev.tabId!==null&&prev.tabId!==tab.id){await report('blocked');return true;}
  if(tab.status!=='complete')return true;
  const [result]=await chrome.scripting.executeScript({target:{tabId:tab.id},args:[job.cnpj],func:(cnpj)=>{
    if(location.origin!=='https://cav.receita.fazenda.gov.br')return 'blocked';
    const text=document.body.innerText;
    const ids=[...text.matchAll(/Procurador de:\s*(\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2})/gi)].map(m=>m[1].replace(/\D/g,''));
    if(!ids.length||ids.some(x=>x!==cnpj))return 'profile-required';
    if(/PGDAS-D\s*2018/i.test(text)&&/CNPJ da Matriz/i.test(text))return 'manual-check';
    return 'profile-confirmed';
  }});
  const stage=result?.result||'blocked';
  if(stage==='profile-confirmed'){
    if(prev.stage==='pgdas-opened'){await report('blocked',tab.id);return true;}
    // Only the observed official service route; never submit declarations.
    await report('pgdas-opened',tab.id);
    await chrome.tabs.update(tab.id,{url:'https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx?id=10009&origem=menu'});
  }else await report(stage,tab.id);
}
