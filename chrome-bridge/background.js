const revenueOrigin=s=>{try {
  const u=new URL(s);
  return u.protocol==='https:'&&/(^|\.)receita\.(fazenda|economia|federal)\.gov\.br$/.test(u.hostname);
}catch{return false;}};
const fiscalPdf=item=>item&&[item.url,item.finalUrl,item.referrer].some(revenueOrigin)&&
  (/\.pdf$/i.test(item.filename)||/^application\/pdf(?:;|$)/i.test(item.mime||''));
const officialDocument=(item,phase)=>{
  const url=item.finalUrl||item.url;
  if(!revenueOrigin(url))return false;
  const path=new URL(url).pathname;
  const name=item.filename.split(/[\\/]/).pop();
  const type=phase==='files'?'RECIBO':'DAS';
  return (/^PGDASD-(DAS|RECIBO)-\d+(?: \(\d+\))?\.pdf$/i.exec(name)?.[1]?.toUpperCase()===type)||
    (/pgdasd2018/i.test(path)&&!/pagar|pagamento|pix|transmitir/i.test(path)&&
     (phase==='files'?/recibo/i:/imprimirdas|visualizardas|\/das\/(imprimir|visualizar)/i).test(path));
};
const downloadFor=(p,item)=>p&&p.stage!=='paused'&&officialDocument(item,p.phase)&&['downloadGuide','files'].includes(p.phase)&&!stopped.has(p.stage)&&
  Number.isFinite(Date.parse(item.startTime))&&Date.parse(item.startTime)>=p.actionTime&&
  Date.parse(item.startTime)<p.expires*1000;
// Some responses provide a PDF MIME type without a .pdf suffix. Preserve
// the server's ordinary filename whenever possible, and let the Desktop
// validate and name the final document from its contents.
chrome.downloads.onDeterminingFilename.addListener((item,suggest)=>{
  if(!fiscalPdf(item)||/\.pdf$/i.test(item.filename)){suggest();return;}
  chrome.storage.local.get(['enabled','pilot','pilotCancelled','pilotPaused','manualCapture']).then(({enabled=true,pilot,pilotCancelled,pilotPaused,manualCapture})=>{
    if(enabled&&downloadFor(pilot,item)&&pilot.id!==pilotCancelled&&pilot.id!==pilotPaused)
      suggest({filename:'CCP_PGDAS_'+pilot.id+'_'+(pilot.phase==='downloadGuide'?'DAS':'RECIBO')+'.pdf',conflictAction:'uniquify'});
    else suggest();
  }).catch(()=>suggest());
  return true;
});
let tracking=Promise.resolve();
function serializeTracking(fn){
  const task=tracking.then(fn);
  tracking=task.catch(()=>{});
  return task;
}
chrome.downloads.onChanged.addListener(async delta => {
  if(delta.state?.current !== 'complete') return;
  const [item] = await chrome.downloads.search({id:delta.id});
  if(!item || !/\.pdf$/i.test(item.filename)) return;
  if(!fiscalPdf(item))return;
  const {enabled=true,pilot,pilotCancelled,pilotPaused,manualCapture}=await chrome.storage.local.get(['enabled','pilot','pilotCancelled','pilotPaused','manualCapture']); if(!enabled)return;
  // Do not link downloads from a previous company or an abandoned attempt
  // to a new job. Manual capture remains available with no active job.
  const id=downloadFor(pilot,item)&&pilot.id!==pilotCancelled&&pilot.id!==pilotPaused?pilot.id:null;
  if(pilot&&!id)return;
  if(!pilot&&(!manualCapture||!['files','downloadGuide'].some(phase=>officialDocument(item,phase))))return;
  if(id){
    const name=item.filename.split(/[\\/]/).pop();
    const kind=/(?:-|_)RECIBO\b/i.test(name)?'receipt':/(?:-|_)DAS\b/i.test(name)?'guide':null;
    if(kind){
      await serializeTracking(async()=>{
      const {trackedDownloads={}}=await chrome.storage.local.get('trackedDownloads');
      trackedDownloads[delta.id]={id,kind,added:Date.now()};
      await chrome.storage.local.set({trackedDownloads});
      });
    }
  }
  chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'download',id,manual:!id,path:item.filename},async response=>{
    const error=chrome.runtime.lastError?.message;
    await chrome.storage.local.set({status:error||response?.message||'Sem resposta do componente local'});
  });
});

// Remove only tracked browser copies after the Desktop confirms an archived
// document for the same job and kind. Never remove unrelated downloads.
async function cleanArchivedDownloads(){
  const {trackedDownloads={}}=await chrome.storage.local.get('trackedDownloads');
  if(!Object.keys(trackedDownloads).length)return;
  for(const [downloadId,entry] of Object.entries(trackedDownloads)){
    try{
      entry.added??=Date.now();
      if(Date.now()-entry.added>86400000){delete trackedDownloads[downloadId];continue;}
      const [item]=await chrome.downloads.search({id:Number(downloadId)});
      if(item && item.exists!==false){
        const verified=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'verify-copy',path:item.filename,id:entry.id,kind:entry.kind});
        if(!verified?.ok)continue;
        await chrome.downloads.removeFile(Number(downloadId));
        await chrome.downloads.erase({id:Number(downloadId)});
      }
      delete trackedDownloads[downloadId];
    }catch{/* Retry later; preserve the browser copy on failure. */}
  }
  await chrome.storage.local.set({trackedDownloads});
}
chrome.alarms.create('cleanup-archived',{periodInMinutes:1});
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='cleanup-archived')serializeTracking(cleanArchivedDownloads).catch(()=>{});});
let polling=false;
const commands=['ping','inspect','controls','open-profile','profile-form','pgdas-menu','open-pgdas','documents-menu','fill-cnpj','verify-profile','open-simples','period-form','fill-period','official-table','monthly-menu','query-menu'];
let reinfPdfReady=false;
try{importScripts('reinf_pdf.js');reinfPdfReady=typeof ReinfPdfNav!=='undefined';}catch{reinfPdfReady=false;}
const reinfAnswered=new Set();
const REINF_SKEW_SECONDS=2;
function reinfNow(){return Date.now()/1000;}
function reinfExpired(req, fallbackTimeout){
  if(!req||req.created==null||req.created==='')return false;
  const created=Number(req.created), timeout=Number(req.timeout!=null?req.timeout:fallbackTimeout);
  if(!Number.isFinite(created)||!Number.isFinite(timeout))return true;
  const now=reinfNow();
  if(created-now>REINF_SKEW_SECONDS)return false;
  return now>created+timeout+REINF_SKEW_SECONDS;
}
function reinfPending(req, fallbackTimeout){
  return !!(req&&req.id&&!req.done&&!reinfAnswered.has(req.id)&&!reinfExpired(req, fallbackTimeout));
}
async function rememberReinfAnswer(id){
  if(!id)return;
  reinfAnswered.add(id);
  try{
    const {reinfAnsweredIds=[]}=await chrome.storage.local.get('reinfAnsweredIds');
    const next=[id,...reinfAnsweredIds.filter(x=>x!==id)].slice(0,40);
    await chrome.storage.local.set({reinfAnsweredIds:next});
  }catch{}
}
async function restoreReinfAnswers(){
  try{
    const {reinfAnsweredIds=[]}=await chrome.storage.local.get('reinfAnsweredIds');
    for(const id of reinfAnsweredIds)reinfAnswered.add(id);
  }catch{}
}
async function cleanupReinfOrphans(){
  try{await native({action:'reinf-pdf-cleanup'});}catch{}
}
async function runReinfPdfCapability(){
  const polled=await native({action:'reinf-pdf-capability-poll'});
  const req=polled&&polled.request;
  if(!reinfPending(req, 8))return false;
  await native({action:'reinf-pdf-capability-result',result:{
    id:req.id,ok:true,protocol:12,reinfPdf:true,
    version:chrome.runtime.getManifest().version
  }});
  await rememberReinfAnswer(req.id);
  return true;
}
async function runReinfPdf(){
  const polled=await native({action:'reinf-pdf-poll'});
  const job=polled&&polled.job;
  if(!reinfPending(job, 150))return false;
  try{
  if(!reinfPdfReady){
    await native({action:'reinf-pdf-result',result:{id:job.id,ok:false,error:'Módulo de PDF Reinf indisponível'}});
    return true;
  }
  const tabs=await chrome.tabs.query({});
  const tab=tabs.find(t=>/^https:\/\/(cav|www3\.cav)\.receita\.(fazenda|economia|federal)\.gov\.br\//i.test(t.url||''));
  if(!tab){
    await native({action:'reinf-pdf-result',result:{id:job.id,ok:false,error:'Abra o e-CAC autenticado para baixar o PDF oficial.'}});
    return true;
  }
  const step=async action=>{
    const [out]=await chrome.scripting.executeScript({target:{tabId:tab.id},func:(act,j)=>ReinfPdfNav.portal(act,j),args:[action,{period:job.period,recibo:job.recibo,cnpj:job.cnpj}]});
    return out&&out.result;
  };
  const wait=ms=>new Promise(r=>setTimeout(r,ms));
  try{
    if((tab.url||'').includes('www3.cav.receita'))await step('open-lista');
    await wait(400);
    await step('search');
    await wait(600);
    const total=await step('total');
    if(total&&total.code==='mismatch'){
      await native({action:'reinf-pdf-result',result:{id:job.id,ok:false,recibo:total.protocol,error:total.msg}});
      return true;
    }
    await wait(600);
    let read=null;
    for(let i=0;i<20;i++){
      read=await step('read-totalizer');
      if(read&&(read.code==='receipt'||read.code==='mismatch'))break;
      await wait(500);
    }
    if(!read||read.code==='mismatch'){
      await native({action:'reinf-pdf-result',result:{id:job.id,ok:false,recibo:read&&read.protocol,error:(read&&read.msg)||'Totalizador sem recibo conferido'}});
      return true;
    }
    if(read.code!=='receipt'){
      await native({action:'reinf-pdf-result',result:{id:job.id,ok:false,error:'Totalizador sem recibo conferido'}});
      return true;
    }
    const requested=await step('request-pdf');
    if(!requested||requested.code==='unavailable'){
      await native({action:'reinf-pdf-result',result:{id:job.id,ok:false,recibo:read.protocol,error:'relatório indisponível'}});
      return true;
    }
    if(requested.code==='mismatch'){
      await native({action:'reinf-pdf-result',result:{id:job.id,ok:false,recibo:requested.protocol,error:requested.msg}});
      return true;
    }
    let captured=null;
    for(let i=0;i<30;i++){
      const [out]=await chrome.scripting.executeScript({target:{tabId:tab.id},func:()=>ReinfPdfNav.capturePdf()});
      captured=out&&out.result;
      if(captured&&captured.code==='pdf')break;
      await wait(500);
    }
    if(!captured||captured.code!=='pdf'){
      await native({action:'reinf-pdf-result',result:{id:job.id,ok:false,recibo:read.protocol,error:'relatório indisponível'}});
      return true;
    }
    const raw=atob(captured.base64);
    for(let offset=0;offset<raw.length;offset+=18000){
      const slice=raw.slice(offset,offset+18000);
      const chunk=btoa(slice);
      const ack=await native({action:'reinf-pdf-chunk',id:job.id,offset,data:chunk});
      if(!ack||!ack.ok)throw Error('Falha ao gravar bloco do PDF oficial');
    }
    await native({action:'reinf-pdf-result',result:{id:job.id,ok:true,recibo:read.protocol}});
  }catch(e){
    await native({action:'reinf-pdf-result',result:{id:job.id,ok:false,error:String(e&&e.message||e)}});
  }
  }finally{
    await rememberReinfAnswer(job.id);
  }
  return true;
}
let reloadScheduled=false;
const RELOAD_ATTEMPT_LIMIT=2;
async function diskManifestVersion(){
  if(typeof fetch!=='function'||!chrome.runtime.getURL)return null;
  const disk=await (await fetch(chrome.runtime.getURL('manifest.json'),{cache:'no-store'})).json();
  return disk&&disk.version||null;
}
async function warnBridge(message){
  try{await chrome.storage.local.set({status:message});}catch{}
}
async function reloadIfSafe(marker){
  if(reloadScheduled||typeof chrome.runtime.reload!=='function')return false;
  reloadScheduled=true;
  const {pilot}=await chrome.storage.local.get('pilot');
  if(pilot&&['submitting','confirmed'].includes(pilot.stage)){reloadScheduled=false;return false;}
  // Persist the attempt marker before reload(); the worker dies on reload.
  if(marker)await chrome.storage.local.set(marker);
  try{await chrome.storage.local.set({status:'Arquivos da Bridge atualizados. Recarregando a extensão.'});}catch{}
  chrome.runtime.reload();
  return true;
}
async function ensureExtensionFresh(){
  if(!chrome.runtime||typeof chrome.runtime.getManifest!=='function')return false;
  const running=chrome.runtime.getManifest().version;
  let disk=null,info=null;
  try{disk=await diskManifestVersion();}catch{}
  try{info=await native({action:'installed-version'});}catch{}
  const installed=info&&info.version;
  const fingerprint=info&&info.fingerprint;
  // Loaded folder is not the Desktop extension-update copy: reload cannot
  // pick up the new files. Warn and keep PGDAS running.
  if(installed&&disk&&installed!==disk){
    await warnBridge('Bridge '+installed+' disponível. Carregue a pasta do Desktop em chrome://extensions · '+(info.folder||''));
    return false;
  }
  if(installed&&installed!==running&&(!disk||disk===running)){
    await warnBridge('Bridge '+installed+' disponível. Carregue a pasta do Desktop em chrome://extensions · '+(info&&info.folder||''));
    return false;
  }
  const stored=await chrome.storage.local.get(['bridgeFingerprint','reloadAttempts']);
  if(!stored.bridgeFingerprint&&fingerprint)
    await chrome.storage.local.set({bridgeFingerprint:fingerprint});
  const diskChanged=Boolean(disk&&disk!==running);
  const fingerprintChanged=Boolean(fingerprint&&stored.bridgeFingerprint&&stored.bridgeFingerprint!==fingerprint);
  if(!diskChanged&&!fingerprintChanged)return false;
  const target=(fingerprint||'')+'|'+(disk||installed||running);
  const attempts=Number((stored.reloadAttempts&&stored.reloadAttempts[target])||0);
  if(attempts>=RELOAD_ATTEMPT_LIMIT){
    await warnBridge('Atualização da Bridge pendente. Recarregue em chrome://extensions se o PGDAS não iniciar.');
    return false;
  }
  const reloadAttempts=Object.assign({},stored.reloadAttempts||{},{[target]:attempts+1});
  return reloadIfSafe({
    bridgeFingerprint:fingerprint||stored.bridgeFingerprint||null,
    reloadedForFingerprint:fingerprint||stored.bridgeFingerprint||null,
    reloadAttempts,
    reloadTarget:target
  });
}
async function pollControl(){
  if(polling)return;
  polling=true;
  try{
    try{await ensureExtensionFresh();}catch{}
    const {enabled=true}=await chrome.storage.local.get('enabled');
    if(!enabled)return;
    if(await runJob())return;
    try{await runReinfPdfCapability();}catch{}
    try{await runReinfPdf();}catch{}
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
chrome.runtime.onInstalled.addListener(()=>{setupAlarm();restoreReinfAnswers();cleanupReinfOrphans();ensureExtensionFresh();});
chrome.runtime.onStartup.addListener(()=>{setupAlarm();restoreReinfAnswers();cleanupReinfOrphans();ensureExtensionFresh();});
if(chrome.runtime.onUpdateAvailable)chrome.runtime.onUpdateAvailable.addListener(()=>{ensureExtensionFresh().catch(()=>{});});
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='ccp-control')pollControl();});
chrome.storage.onChanged.addListener((c,area)=>{if(area==='local'&&(c.enabled?.newValue||c.pilotCancelled||c.pilotPaused))pollControl();});
setupAlarm();
restoreReinfAnswers();
ensureExtensionFresh().catch(()=>{});

// Runs in an isolated world. Probe first, then re-evaluate inside the same document.
function portalStep(j, phase, execute=false, expected=null) {
  const ecac=location.origin==='https://cav.receita.fazenda.gov.br';
  if(!ecac && !/^https:\/\/[\w.-]+\.receita\.fazenda\.gov\.br$/.test(location.origin))return null;
  if(!document.body || Date.now()>=j.expires*1000)return null;
  const norm=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f"'“”]/g,'').replace(/\s+/g,' ').trim().toLowerCase();
  const body=norm(document.body.innerText);
  const visible=e=>e.getClientRects().length&&!e.disabled&&e.getAttribute('aria-disabled')!=='true'&&getComputedStyle(e).visibility==='visible';
  const list=(selector,root=document)=>Array.from(root.querySelectorAll(selector)).filter(visible);
  const one=a=>a.length===1?a[0]:null;
  const controls=(re,root)=>list('a,button,input[type=submit],input[type=button],[role=button]',root)
    .filter(e=>[e.innerText,e.value,e.title,e.getAttribute('aria-label')].some(s=>re.test(norm(s).replace(/^\$\s*/,''))));
  const fields=list('input:not([type]),input[type=text],input[type=tel]').filter(e=>!e.readOnly);
  const digits=s=>s.replace(/\D/g,'');
  const block=(error='blocked')=>({error});
  const click=(e,next,stage,prepare=()=>true)=>{
    if(!e)return null;
    if(execute){
      if((expected&&next!==expected)||!prepare() || !visible(e) || Date.now()>=j.expires*1000)return block();
      e.click();
    }
    return {next,stage};
  };
  const put=(field,value,check)=>{
    field.focus();
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(field,value);
    for(const type of ['input','change'])field.dispatchEvent(new Event(type,{bubbles:true}));
    field.blur();
    return check(field.value);
  };
  const cash=s=>{
    const v=norm(s).replace(/^r\$\s*/,'');
    return /^(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}$/.test(v)?v.replace(/\./g,'').replace(',','.'):null;
  };
  const empty=e=>!e.value.trim()||cash(e.value)==='0.00';
  const putRevenue=e=>put(e,j.revenue.replace('.',','),v=>cash(v)===j.revenue);
  const label=e=>norm([e.placeholder,e.title,e.getAttribute('aria-label'),...Array.from(e.labels||[],l=>l.innerText)].join(' '));
  function container(e,re,group=fields){
    for(let p=e.parentElement;p&&p!==document.body;p=p.parentElement){
      if(group.filter(x=>p.contains(x)).length!==1)break;
      if(re.test(norm(p.innerText)))return p;
    }
    return null;
  }
  const ids=[...body.matchAll(/procurador de:\s*([\d./-]{14,18})/g)].map(m=>digits(m[1]));
  if(['start','switch','verify','guard'].includes(phase)){
    if(!ecac||window!==top)return null;
    if(ids.length===1&&ids[0]===j.cnpj){
      if(phase==='guard')return {ok:true};
      return {next:'period',stage:'profile',navigate:true};
    }
    if(phase==='guard')return block('identity');
    if(phase==='verify')return null;
    const re=/procurador de pessoa juridica\s*-\s*cnpj/;
    const field=one(fields.filter(e=>re.test(label(e))||container(e,re)));
    if(!field)return phase==='start'?click(controls(/^(alterar|trocar) perfil( de acesso)?$/)[0],'switch','profile'):null;
    const box=container(field,re);
    if(!box)return null;
    for(let p=box;p&&fields.filter(e=>p.contains(e)).length===1;p=p.parentElement){
      const button=one(controls(/^alterar$/,p));
      if(button)return click(button,'verify','profile',()=>put(field,j.cnpj,v=>digits(v)===j.cnpj));
    }
    return null;
  }
  if(!body.includes('cnpj da matriz'))return null;
  // The identity header may be a horizontal table or a stack of labels.
  const header={};
  for(const table of list('table')){
    const rows=Array.from(table.rows).filter(visible).map(r=>Array.from(r.cells,c=>norm(c.innerText)));
    for(let i=0;i<rows.length-1;i++){
      const labels=rows[i].map(x=>x.replace(/:$/,''));
      if(!labels.includes('cnpj da matriz'))continue;
      if(header['cnpj da matriz'])return block('identity');
      labels.forEach((key,k)=>header[key]=rows[i+1][k]);
    }
  }
  const matrices=[...body.matchAll(/cnpj da matriz\s*:?\s*([\d./-]{14,18})/g)].map(m=>m[1]);
  if(header['cnpj da matriz'])matrices.push(header['cnpj da matriz']);
  if(!matrices.length)return null;
  if(matrices.some(id=>digits(id)!==j.cnpj))return block('identity');
  if(phase==='period'||phase==='declare'||phase==='form'){
    if(/informe o periodo de apuracao/.test(body)){
      const f=one(fields);
      if(!f||digits(f.value)&&f.value!==j.period)return block('identity');
      return click(one(controls(/^salvar$/)),'rpa','period',()=>put(f,j.period,v=>v===j.period));
    }
    if(phase==='form')return null;
    const declare=one(controls(/^declarar\s*\/\s*retificar$/));
    if(declare)return click(declare,'form','period');
    if(phase==='period')return click(one(controls(/^declaracao mensal$/)),'declare','period');
    return null;
  }
  const periods=[...body.matchAll(/(?:periodo de apuracao|declaracao do periodo|\bpa\b)\s*:?\s*(\d{2}\/\d{4})/g)].map(m=>m[1]);
  if(header['periodo de apuracao'])periods.push(header['periodo de apuracao']);
  if(periods.some(x=>x!==j.period))return block('identity');
  const button=re=>{
    const options=controls(re).filter(e=>!e.closest('nav,aside,.sidebar,.list-group'));
    return one(options)||one(options.filter(e=>e.matches?.('button,.btn,input[type=submit]')));
  };
  const documentLink=(element,kind,next,stage)=>{
    if(!element)return null;
    const candidates=[element.getAttribute('href')||''];
    const handler=element.getAttribute('onclick')||'';
    for(const match of handler.matchAll(/['"]([^'"]+)['"]/g))candidates.push(match[1]);
    const urls=new Set();
    for(const raw of candidates){
      if(!raw||/^(javascript:|#)/i.test(raw))continue;
      try{
        const u=new URL(raw,location.href);
        const route=kind==='receipt'?/\/(?:recibo|imprimirrecibo)$/i:/\/(?:imprimirdas|visualizardas|das\/imprimir|das\/visualizar)$/i;
        if(u.origin===location.origin&&route.test(u.pathname)&&!u.username&&!u.password)urls.add(u.href);
      }catch{}
    }
    if(urls.size>1)return block();
    if(execute||!urls.size)return click(element,next,stage);
    return {captureUrl:[...urls][0],kind,next,stage};
  };
  const amended=header.declaracao==='retificadora'||/declaracao\s*:?\s*retificadora\b/.test(body);
  const original=header.declaracao==='original'||/declaracao\s*:?\s*original\b/.test(body);
  const competence=header.regime==='competencia'||/regime( de apuracao)?\s*:?\s*(de )?competencia\b/.test(body);
  if(/deseja retificar a declaracao anterior/.test(body)){
    if(phase==='amending')return null;
    if(phase!=='rpa'||!j.allowRectification||!periods.length||!competence||
       !body.includes('ja existe uma declaracao transmitida para este pa'))return block('existing');
    return click(button(/^sim$/),'amending','period');
  }
  // A previously authorized retification can open RPA directly, with no visible
  // confirmation (or after the operator has already clicked Sim). Require
  // the verified matrix, exact PA and regime before adopting that state.
  const directAmendment=amended&&j.allowRectification===true&&
    ['rpa','amending'].includes(phase)&&periods.length>0&&competence&&
    /receita bruta total do periodo|receita bruta total|receitas no mercado interno/.test(body);
  if(j.mode!=='documents-only'&&/retificadora/.test(body)&&(!amended||!j.allowRectification||(!j.rectifying&&!directAmendment)))return block('existing');
  if(phase==='success'){
    if(!/declaracao transmitida com sucesso/.test(body)||!periods.length)return null;
    return documentLink(button(/^imprimir recibo$/),'receipt','files','confirmed');
  }
  if(phase==='guide'){
    if(/declaracao transmitida com sucesso/.test(body)&&periods.length)
      return click(button(/^gerar das$/),'guideSummary','documents');
    return null;
  }
  if(phase==='guideSummary'){
    if(!/geracao de das/.test(body))return null;
    if(!periods.length||[...body.matchAll(/principal:/g)].length!==1)return block('identity');
    const principal=body.match(/principal:\s*([\d.,]+)/);
    if(!principal||cash(principal[1])!==j.das)return block('divergent');
    return documentLink(button(/^gerar das$/),'guide','downloadGuide','documents');
  }
  if(phase==='downloadGuide')return null;
  if(/regime\s*:?\s*(de )?caixa/.test(body))return block('identity');
  if(!periods.length||!competence||!((j.rectifying||directAmendment)?amended:original))return null;
  if(j.factor!==false)return block();
  const canFill=e=>empty(e)||cash(e.value)===j.revenue||(amended&&cash(e.value)!==null);
  const save=one(controls(/^salvar$/));
  if(['rpa','amending'].includes(phase)){
    if(!/receita bruta total|receitas no mercado interno/.test(body))return null;
    const named=re=>one(fields.filter(e=>re.test(label(e))||container(e,re)));
    const domestic=named(/mercado interno/),foreign=named(/mercado externo/);
    if(fields.length!==2||!domestic||!foreign||domestic===foreign||!canFill(domestic)||!empty(foreign))return null;
    const result=click(save,'activities','revenue',()=>putRevenue(domestic)&&put(foreign,'0,00',v=>cash(v)==='0.00')&&cash(domestic.value)===j.revenue);
    return result&&amended&&!result.error?{...result,rectifying:true}:result;
  }
  const activity=/^nao sujeitos ao fator r e tributados pelo anexo iii\b/;
  const matchesActivity=s=>activity.test(s)&&/sem retencao\s*(\/|ou)\s*substituicao tributaria (de|do) iss/.test(s)&&s.includes('iss devido ao proprio municipio');
  if(['activities','expand','selected'].includes(phase)){
    // PGDAS renders activity checkboxes as hidden inputs or icon links.
    const rows=list('a,label,[role=checkbox],tr,li,div,span').filter(e=>{
      const s=norm(e.innerText);
      return s.length<270&&matchesActivity(s);
    });
    // Bootstrap can render the same activity as a DIV > A > SPAN and a
    // hidden checkbox. Collapse nested candidates, not distinct activities.
    const target=one(rows.filter(e=>!rows.some(child=>child!==e&&e.contains?.(child))));
    if(target){
      let row=target;
      for(let p=target.parentElement;p&&p!==document.body;p=p.parentElement){
        if(norm(p.innerText)!==norm(target.innerText))break;
        row=p;
      }
      const input=row.querySelector('input[type=checkbox]');
      const marked='.glyphicon-check,.fa-check-square,.fa-check-square-o,[aria-checked=true]';
      const unmarked='.glyphicon-unchecked,.fa-square,.fa-square-o,[aria-checked=false]';
      const checked=input?input.checked:row.getAttribute('aria-checked')==='true'||row.matches(marked)||!!row.querySelector(marked)||
        /(?:^|\s)(?:list-group-item-success|active|selected|checked)(?:\s|$)/.test(String(row.className));
      const unchecked=input?!input.checked:row.getAttribute('aria-checked')==='false'||row.matches(unmarked)||!!row.querySelector(unmarked);
      if([...document.querySelectorAll('input[type=checkbox]:checked')].some(e=>!row.contains(e)&&e!==input))return block();
      // Custom checkbox icons are also used by PGDAS. Ignore decorative
      // sidebar icons, but stop on any other selected economic activity.
      for(const icon of list(marked)){
        if(row.contains(icon)||icon.contains(row)||icon.closest('nav,aside,.sidebar'))continue;
        for(let p=icon.parentElement;p&&p!==document.body;p=p.parentElement){
          const s=norm(p.innerText);
          if(!s)continue;
          if(s.length>270)break;
          if(/^(revenda|venda|locacao|prestacao|servicos|atividades|sujeitos|nao sujeitos|escritorios)\b/.test(s))return block();
          break;
        }
      }
      if(checked&&!unchecked){
        const saveButton=one(controls(/^salvar$/).filter(e=>!e.closest('nav,aside,.sidebar,.list-group')));
        return click(saveButton,'allocation','activity');
      }
      if(!unchecked||checked)return null;
      if(phase==='selected')return null;
      const action=target.closest('a,button,label,[role=checkbox]')||row.querySelector('a,button,label,[role=checkbox]')||(input&&visible(input)?input:null)||row;
      return click(action,'selected','activity');
    }
    const boxes=list('input[type=checkbox]');
    const field=one(boxes.filter(e=>matchesActivity(label(e))||matchesActivity(norm(container(e,/fator r/,boxes)?.innerText))));
    if(field){
      if(boxes.some(e=>e!==field&&e.checked))return block();
      if(!field.checked)return phase==='selected'?null:click(field,'selected','activity');
      return click(one(controls(/^salvar$/)),'allocation','activity');
    }
    if(phase!=='activities')return null;
    return click(one(controls(/^prestacao de servicos,? exceto para o exterior$/)),'expand','activity');
  }
  if(phase==='allocation'){
    const f=one(fields);
    const desc=body.split(/prestacao de servicos,? exceto para o exterior\s*[>:-]?\s*/).pop();
    if(!f||!matchesActivity(desc)||!canFill(f)||!/\breceita\s*\(r\$\)/.test(body))return null;
    if(list('select').some(e=>e.value&&e.value!=='0')||list('input:checked').length)return block();
    return click(one(controls(/^(salvar|calcular)$/)),'summary','allocation',()=>putRevenue(f));
  }
  if(!['summary','salary','accepted','calculated'].includes(phase))return null;
  const zero=e=>put(e,'0,00',v=>cash(v)==='0.00');
  if(phase==='salary'&&/folha de salarios/.test(body)&&
     /um ou mais campos foram preenchidos com valor 0,00\. deseja continuar/.test(body)){
    if(fields.some(e=>!empty(e)))return block('payroll');
    const modal=one(list('.modal,.alert,[role=dialog]').filter(e=>/um ou mais campos foram preenchidos com valor 0,00/.test(norm(e.innerText))));
    const yes=modal?one(controls(/^sim$/,modal)):one(controls(/^sim$/));
    return click(yes,'accepted','allocation');
  }
  if(phase==='summary'&&/folha de salarios,? incluidos encargos/.test(body)){
    if(!fields.length||fields.length>13||fields.some(e=>!empty(e)))return block('payroll');
    return click(button(/^calcular$/),'salary','allocation',()=>fields.every(zero)&&fields.every(empty));
  }
  if(phase!=='calculated'&&/valores fixos para recolhimento|valores fixos de icms e iss/.test(body)){
    if(!fields.length||fields.length>2||!fields.every(empty))return block();
    // Clear zero values so fixed ICMS/ISS fields remain genuinely blank.
    const clear=e=>put(e,'',v=>v==='');
    return click(button(/^calcular$/),'calculated','allocation',()=>fields.every(clear)&&fields.every(e=>e.value===''));
  }
  if(!/resumo da declaracao no simples nacional/.test(body)||/geracao de das|saldo devedor/.test(body))return null;
  const totals=[],revenues=[];
  for(const table of list('table')){
    const rows=Array.from(table.rows).filter(visible).map(r=>Array.from(r.cells,c=>norm(c.innerText)));
    const content=norm(table.innerText);
    for(let i=0;i<rows.length-1;i++){
      const header=rows[i],values=rows[i+1];
      if(header.at(-1)==='total'&&header.includes('irpj')&&header.includes('iss')){
        // Never borrow the total label from another table, or pick a subtotal.
        const title=/^total geral da empresa(?:\s*\(r\$\))?:?$/;
        const after=rows.slice(i+1).filter(row=>row.some(Boolean));
        if(after.length!==1||values.length!==header.length)return block('identity');
        const rowLabel=values.slice(0,-1).some(x=>title.test(x));
        const section=rows.slice(0,i).some(row=>row.length===1&&title.test(row[0]))||
          title.test(norm(table.caption?.innerText))||title.test(content)||
          title.test(norm(table.previousElementSibling?.innerText));
        if(!rowLabel&&!section)return block('identity');
        totals.push(cash(values.at(-1)));
      }
      const idx=header.findIndex(h=>/^receita do pa/.test(h));
      if(idx>=0&&idx===header.length-1){
        const total=one(rows.slice(i+1).filter(row=>row[0]==='total'));
        revenues.push(total?cash(total.at(-1)):null);
      }
    }
  }
  if(totals.length!==1||!totals[0]||revenues.length!==1||revenues[0]!==j.revenue)return block('identity');
  if(totals[0]!==j.das)return {error:'divergent',total:totals[0]};
  const send=one(controls(/^transmitir$/));
  if(!send)return null;
  return {...click(send,'success','submitting'),total:totals[0]};
}

const hostName='br.com.ccp.fiscal_bridge';
async function native(message){
  const result=await chrome.runtime.sendNativeMessage(hostName,{protocol:12,...message});
  if(message.action==='job-poll'&&(!result||!Object.hasOwn(result,'job')||result.job===undefined))
    throw Error(result?.error||'Receptor indisponível. Estado preservado.');
  return result;
}
function pdfChannel(){
  if(!chrome.runtime.connectNative)return {request:native,close(){}};
  const port=chrome.runtime.connectNative(hostName);
  let pending,closed=false;
  port.onMessage.addListener(r=>pending?.resolve(r));
  port.onDisconnect.addListener(()=>{
    closed=true;
    pending?.reject(Error(chrome.runtime.lastError?.message||'Conexão interrompida'));
  });
  return {
    request(message){
      if(closed)return Promise.reject(Error('Canal fechado'));
      return new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>reject(Error('Tempo esgotado na captura')),15000);
        pending={resolve:r=>{clearTimeout(timer);resolve(r)},reject:e=>{clearTimeout(timer);reject(e)}};
        port.postMessage(message);
      });
    },
    close(){if(!closed)port.disconnect();}
  };
}
const stopped=new Set(['blocked','cancelled','divergent','identity','unknown','complete','existing','payroll']);
async function openMonitor(){
  const url=chrome.runtime.getURL('monitor.html');
  const [existing]=await chrome.tabs.query({url});
  if(existing){
    await chrome.tabs.update(existing.id,{active:true});
    await chrome.windows.update(existing.windowId,{focused:true});
  }else await chrome.windows.create({url,type:'popup',width:1250,height:800});
}
// Fetch within the authenticated portal tab. No navigation, print dialog or
// browser download is initiated. The native host stages bounded chunks locally.
async function capturePdf(tabId,documentId,url,kind,jobId){
  const [result]=await chrome.scripting.executeScript({
    target:{tabId,documentIds:[documentId]},world:'MAIN',
    func:async (url)=>{
      const u=new URL(url);
      if(u.origin!==location.origin)return null;
      const response=await fetch(u.href,{signal:AbortSignal.timeout(30000),credentials:'include',redirect:'error',cache:'no-store'});
      if(!response.ok||new URL(response.url).origin!==location.origin)return null;
      const reader=response.body.getReader(),parts=[];let size=0;
      while(true){
        const {done,value}=await reader.read();if(done)break;
        size+=value.length;if(size>30*1024*1024){await reader.cancel();return null;}parts.push(value);
      }
      const bytes=new Uint8Array(size);let offset=0;
      for(const part of parts){bytes.set(part,offset);offset+=part.length;}
      if(String.fromCharCode(...bytes.slice(0,5))!=='%PDF-')return null;
      let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
      return btoa(binary);
    },args:[url]
  });
  const encoded=result?.result;
  if(typeof encoded!=='string'||!encoded.length)throw Error('Portal não retornou PDF autenticado');
  const transfer=pdfChannel();
  try{
    if(!(await transfer.request({action:'pdf-abort',id:jobId,kind}))?.ok)throw Error('Falha ao preparar captura');
    for(let i=0;i<encoded.length;i+=32768){
      const flags=await chrome.storage.local.get(['pilotPaused','pilotCancelled','enabled']);
      if(flags.enabled===false||flags.pilotPaused===jobId||flags.pilotCancelled===jobId)throw Error('Captura suspensa');
      const reply=await transfer.request({action:'pdf-chunk',id:jobId,kind,offset:i/4*3,data:encoded.slice(i,i+32768)});
      if(!reply?.ok)throw Error('Falha ao gravar bloco local');
    }
    if(!(await transfer.request({action:'pdf-finish',id:jobId,kind}))?.ok)throw Error('Falha ao finalizar PDF');
  }catch(e){
    await native({action:'pdf-abort',id:jobId,kind}).catch(()=>{});
    throw e;
  }finally{transfer.close();}
}
async function runJob(){
  const initial=await native({action:'job-poll'});
  const j=initial.job;
  if(j===null){await chrome.storage.local.remove('pilot');return false;}
  if(!j?.id)throw Error('Resposta local incompleta');
  if(!['pgdas-v2','documents-only'].includes(j.mode)||j.annex!=='III'||j.regime!=='competencia'||j.factor!==false||
     !/^\d{14}$/.test(j.cnpj)||! /^(0[1-9]|1[0-2])\/2026$/.test(j.period)||
     ![j.revenue,j.das].every(v=>/^\d+\.\d\d$/.test(v)&&v!=='0.00'))return true;
  const {pilot}=await chrome.storage.local.get('pilot');
  let state=pilot?.id===j.id?pilot:{...j,phase:j.mode==='documents-only'?'success':'start',rectifying:j.mode==='documents-only',tabId:null};
  const report=async(stage,extra={})=>{
    const proposed={...state,...extra,stage};
    delete proposed.pendingReport;
    // Persist the intent, but expose a terminal stage only after native acknowledgement.
    await chrome.storage.local.set({pilot:{...state,pendingReport:proposed}});
    const result=await native({action:'job-progress',id:j.id,stage,total:proposed.total});
    if(!result?.ok)throw Error('Confirmação pendente. Confira o Desktop.');
    state=proposed;
    await chrome.storage.local.set({pilot:state});
    return true;
  };
  if(stopped.has(initial.status?.stage)){
    if(state.stage!==initial.status.stage||state.pendingReport)
      await chrome.storage.local.set({pilot:{...state,stage:initial.status.stage,pendingReport:null}});
    return true;
  }
  if((await chrome.storage.local.get('pilotCancelled')).pilotCancelled===j.id)return report('cancelled');
  if(state.pendingReport){
    const pending=state.pendingReport;
    await report(pending.stage,pending);
  }
  if(stopped.has(state.stage))return true;
  if(!state.stage){
    if(initial.status)return report('unknown');
    await report('received');
    await openMonitor();
  }
  const allowed=async()=>{
    const v=await chrome.storage.local.get(['pilotPaused','pilotCancelled','enabled']);
    if(v.pilotCancelled===j.id){await report('cancelled');return false;}
    if(v.enabled===false||v.pilotPaused===j.id){
      if(state.stage==='submitting'){await report('unknown');return false;}
      if(state.stage!=='paused')await report('paused');
      return false;
    }
    return Date.now()<j.expires*1000;
  };
  if(state.stage==='paused'){
    if(!await allowed())return true;
    await report(['files','downloadGuide'].includes(state.phase)?'documents':'received');
  }
  const inject=(target,phase,execute=false,expected=null)=>chrome.scripting.executeScript({target,func:portalStep,args:[{...j,rectifying:state.rectifying===true},phase,execute,expected]});
  const guard=async()=> (await inject({tabId:state.tabId},'guard'))[0]?.result?.ok;
  for(let tries=0;tries<45;tries++){
    if(!await allowed())return true;
    const current=await native({action:'job-poll'});
    if(current.job?.id!==j.id||stopped.has(current.status?.stage))return true;
    if(state.phase==='files'||state.phase==='downloadGuide'){
      if(['receipt','guide'].every(k=>current.docs?.includes(k)))return report('complete');
      if(state.phase==='files'&&current.docs?.includes('receipt')){
        await report('documents',{phase:'guide'});continue;
      }
      if(Date.now()-state.actionTime>90000){
        await chrome.storage.local.set({status:'PDF não confirmado. Confira a pasta e use Somente PDFs. Não retransmita.'});
        return report('unknown');
      }
      if(state.stage!=='documents')await report('documents');
      await new Promise(resolve=>setTimeout(resolve,1000));
      continue;
    }
    if(state.tabId===null){
      const tabs=await chrome.tabs.query({url:'https://cav.receita.fazenda.gov.br/*'});
      if(tabs.length!==1)return report('waiting');
      state.tabId=tabs[0].id;
      await chrome.storage.local.set({pilot:state});
    }
    const tab=await chrome.tabs.get(state.tabId).catch(()=>null);
    if(!tab||!tab.url?.startsWith('https://cav.receita.fazenda.gov.br/'))return report('identity');
    if(j.mode==='documents-only'&&!['success','guide','guideSummary'].includes(state.phase))return report('blocked');
    const profile=['start','switch','verify'].includes(state.phase);
    if(tab.status==='complete'){
      if(!profile&&!await guard())return report('identity');
      const results=await inject({tabId:tab.id,allFrames:!profile},state.phase);
      const found=results.filter(x=>x.result);
      if(found.length>1)return report('blocked');
      if(found.length){
        const {result:r,documentId}=found[0];
        if(r.error)return report(r.error,{total:r.total});
        if(!await allowed())return true;
        if(r.captureUrl){
          try{
            if(!await allowed())return true;
            if(!await guard())return report('identity');
            await capturePdf(tab.id,documentId,r.captureUrl,r.kind,j.id);
          }catch(e){
            const phase=state.phase;
            if(!await allowed())return true;
            if(!['success','guideSummary'].includes(phase)||!await guard())return report('unknown');
            const active=await native({action:'job-poll'});
            if(active.job?.id!==j.id||stopped.has(active.status?.stage))return true;
            await report(r.stage,{phase:r.next,actionTime:Date.now()});
            if(!active.docs?.includes(r.kind)){
              await chrome.storage.local.set({status:'Captura direta indisponível. Usando botão oficial do portal.'});
              if(!await allowed())return true;
              const [fallback]=await inject({tabId:tab.id,documentIds:[documentId]},phase,true,r.next).catch(()=>[]);
              if(fallback?.result?.next!==r.next)return report('unknown');
            }
            continue;
          }
          await report(r.stage,{phase:r.next,actionTime:Date.now()});
        }else if(r.navigate){
          if(!await allowed())return true;
          await chrome.tabs.update(tab.id,{url:'https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx?id=10009&origem=menu'});
          await report(r.stage,{phase:r.next});
        }else{
          const phase=state.phase;
          if(r.stage==='submitting'){
            await report('summary',{total:r.total});
            if(!await allowed())return true;
            if(!await guard())return report('identity');
            if(!await allowed())return true;
            if(!(await native({action:'reserve',id:j.id,total:r.total}))?.ok)return report('existing');
          }
          const reserved=r.stage==='submitting';
          const capturing=['files','downloadGuide'].includes(r.next);
          const next={phase:r.next,actionTime:Date.now(),rectifying:state.rectifying===true||r.rectifying===true||r.next==='amending'};
          // After reservation always observe the result. Never automatically submit again.
          await report(r.stage,reserved?next:{rectifying:next.rectifying});
          if(!await allowed())return true;
          if(!profile&&!await guard())return report('identity');
          const check=await native({action:'job-poll'});
          if(check.job?.id!==j.id||stopped.has(check.status?.stage))return true;
          if(!await allowed())return true;
          if(capturing){
            state={...state,...next,actionTime:Date.now()};
            await chrome.storage.local.set({pilot:state});
          }
          const [done]=await inject({tabId:tab.id,documentIds:[documentId]},phase,true,r.next).catch(()=>[]);
          if(done?.result?.error)return report(done.result.error);
          if(!done&&capturing)return report('unknown');
          if(done&&done.result?.next!==r.next)return report(reserved?'unknown':'blocked');
          if(!reserved&&!capturing){
            // Lost execution response may mean navigation. Observe the next screen only.
            state={...state,...next};
            await chrome.storage.local.set({pilot:state});
          }
        }
        tries=0;
      }
    }
    await new Promise(resolve=>setTimeout(resolve,850));
  }
  if(['downloadGuide','files'].includes(state.phase))return report('documents');
  return report(state.phase==='success'?'unknown':'blocked');
}

// Some portal buttons open a PDF viewer instead of starting a download.
// Only newly opened, official document-view routes may be downloaded,
// never payment links or arbitrary pages. Deduplicate creation/update events.
const capturedViewers=new Set();
async function captureViewer(tab,url){
  if(!url||!tab.openerTabId)return;
  const {pilot:p,enabled=true,pilotCancelled,pilotPaused}=await chrome.storage.local.get(['pilot','enabled','pilotCancelled','pilotPaused']);
  if(!enabled||!p||p.tabId!==tab.openerTabId||p.id===pilotCancelled||p.id===pilotPaused||p.stage==='paused'||Date.now()>=p.expires*1000||stopped.has(p.stage)||
     Date.now()-p.actionTime>60000||!['downloadGuide','files'].includes(p.phase))return;
  let u;try{u=new URL(url);}catch{return;}
  if(!revenueOrigin(u.href)||/pagar|pagamento|pix|transmitir/i.test(u.pathname))return;
  const path=u.pathname.toLowerCase();
  if(!(/pgdasd2018/.test(path)&&
    (p.phase==='files'?/recibo|imprimirrecibo/.test(path):/imprimirdas|visualizardas|\/das\/imprimir|\/das\/visualizar/.test(path))))return;
  const key=p.id+':'+p.phase+':'+tab.id+':'+u.href;
  if(capturedViewers.has(key))return;
  capturedViewers.add(key);
  if(capturedViewers.size>256)capturedViewers.delete(capturedViewers.values().next().value);
  try{
  if((await native({action:'job-poll'})).job?.id!==p.id){capturedViewers.delete(key);return;}
  const flags=await chrome.storage.local.get(['pilotPaused','pilotCancelled','enabled']);
  if(flags.pilotPaused===p.id||flags.pilotCancelled===p.id||flags.enabled===false){capturedViewers.delete(key);return;}
  const extension='CCP_PGDAS_'+p.id+'_'+(p.phase==='files'?'RECIBO':'DAS')+'.pdf';
  await chrome.downloads.download({url:u.href,filename:extension,saveAs:false,conflictAction:'uniquify'});
  }catch(e){capturedViewers.delete(key);throw e;}
}
chrome.tabs.onCreated.addListener(tab=>captureViewer(tab,tab.url||tab.pendingUrl).catch(()=>{}));
chrome.tabs.onUpdated.addListener((id,change,tab)=>{
  if(change.url||change.status==='complete')captureViewer(tab,change.url||tab.url).catch(()=>{});
});

// Keep a single native channel while enabled. Alarms still recover a disconnected host.
let channel;
async function connectDesktop(){
  const {enabled=true}=await chrome.storage.local.get('enabled');
  if(!enabled){channel?.disconnect();channel=null;return;}
  if(channel||!chrome.runtime.connectNative)return;
  const port=channel=chrome.runtime.connectNative(hostName);
  port.onDisconnect.addListener(()=>{
    void chrome.runtime.lastError;
    if(channel===port)channel=null;
  });
  port.onMessage.addListener(message=>{if(message.ready)pollControl();});
  port.postMessage({action:'watch'});
}
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='ccp-control')connectDesktop();});
chrome.storage.onChanged.addListener((c,area)=>{if(area==='local'&&c.enabled)connectDesktop();});
connectDesktop();

chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
  if(msg?.type!=='diagnostic-offline'||sender.url!==chrome.runtime.getURL('monitor.html'))return;
  (async()=>{
    await chrome.storage.local.set({enabled:false});
    for(let i=0;i<50&&polling;i++)await new Promise(r=>setTimeout(r,100));
    reply({idle:!polling});
  })().catch(()=>reply({idle:false}));
  return true;
});
