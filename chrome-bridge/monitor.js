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
/* Only enumerated labels, structural positions and booleans leave the frame. */
function inspectPgdas(){
  if(!['cav.receita.fazenda.gov.br','sinac.cav.receita.fazenda.gov.br'].includes(location.hostname)||
     location.protocol!=='https:'||!document.body)return null;
  const norm=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f"“”]/g,'').replace(/\s+/g,' ').trim().toLowerCase();
  const body=norm(document.body.innerText);
  const screens=[
    ['retificar','deseja retificar a declaracao anterior'],['confirmada','declaracao transmitida com sucesso'],
    ['guia','geracao de das'],['resumo','resumo da declaracao no simples nacional'],
    ['folha','folha de salarios, incluidos'],['fixos','valores fixos para recolhimento'],
    ['atividades','atividades economicas com receita'],['faturamento','receita bruta total do periodo'],
    ['receitas','exigibilidade suspensa'],['periodo','informe o periodo de apuracao'],
    ['consulta','consultar declaracoes'],['menu','declaracao mensal'],
    ['perfil','procurador de pessoa juridica'],['ecac','alterar perfil de acesso']];
  const screen=screens.find(([,s])=>body.includes(s))?.[0]||'outra';
  if(screen==='outra'&&!body.includes('cnpj da matriz')&&!location.pathname.toLowerCase().includes('pgdasd2018'))return null;
  const visible=e=>e.getClientRects().length>0&&getComputedStyle(e).visibility==='visible';
  const labels=['sim','nao','salvar','calcular','transmitir','gerar das','imprimir recibo','visualizar','expandir',
    'declarar/retificar','declaracao mensal','consultar declaracoes','prestacao de servicos, exceto para o exterior',
    'receitas no mercado interno','receitas no mercado externo','receita (r$)','periodo de apuracao','total'];
  function classify(e){
    const s=norm(e.innerText||e.getAttribute('aria-label')||e.labels?.[0]?.innerText).replace(/^\$\s*/,'').replace(/:$/,'');
    if(labels.includes(s))return labels[labels.indexOf(s)];
    if(/^nao sujeitos ao fator r e tributados pelo anexo iii, sem retencao\s*\/\s*substituicao tributaria de iss, com iss devido ao proprio municipio/.test(s))return 'anexo-iii-local';
    return 'outro';
  }
  const known=['A','BUTTON','INPUT','SELECT','LABEL','DIV','LI','SPAN','TD','TR','FORM','TABLE','SECTION','I'];
  const tag=e=>known.includes(e?.tagName)?e.tagName:'OUTRO';
  const controls=[];
  for(const e of document.querySelectorAll('a,button,input,select,label,[role=button],[role=checkbox],[onclick],.fa-check-square-o,.glyphicon-check')){
    if(['password','hidden','file'].includes(e.type)||(!visible(e)&&e.type!=='checkbox'))continue;
    const label=classify(e);
    if(label==='outro'&&!['INPUT','SELECT','BUTTON'].includes(e.tagName)&&!e.matches('[role=checkbox],.fa-check-square-o,.glyphicon-check'))continue;
    const kind=['text','tel','checkbox','radio','number','button','submit','select-one'].find(t=>t===e.type)||'outro';
    controls.push({tag:tag(e),kind,label,visible:visible(e),disabled:!!e.disabled,
      checked:!!e.checked||e.getAttribute('aria-checked')==='true'||!!e.querySelector('.fa-check-square-o,.fa-check-square,.glyphicon-check'),
      parent:tag(e.parentElement),container:tag(e.parentElement?.parentElement),
      menu:!!e.closest('nav,aside,.sidebar,.list-group'),dialog:!!e.closest('.alert,.modal,[role=dialog]')});
    if(controls.length>=100)break;
  }
  return {screen,frame:window===top?'principal':'interno',matrix:body.includes('cnpj da matriz'),
    period:body.includes('periodo de apuracao'),amended:body.includes('retificadora'),
    original:body.includes('original'),competence:body.includes('regime de competencia'),
    tables:[...document.querySelectorAll('table')].filter(visible).slice(0,12).map(t=>({
      rows:t.rows.length,columns:t.rows[0]?.cells.length||0,total:!!t.querySelector('th')&&[...t.querySelectorAll('th')].some(e=>norm(e.innerText)==='total'),
      company:norm(t.innerText).includes('total geral da empresa')})),controls};
}

(()=>{
  const start=el('diagStart'),stop=el('diagStop'),save=el('diagExport'),clear=el('diagClear');
  const status=el('diagStatus'),preview=el('diagPreview');
  let run=null,events=[],last='',busy=false;
  const report=()=>JSON.stringify({schema:1,bridge:chrome.runtime.getManifest().version,events},null,2);
  function ui(message){
    status.textContent=message;
    start.disabled=!!run||busy;stop.disabled=!run;
    clear.disabled=save.disabled=!!run||!events.length;
  }
  function finish(reason){
    run=null;preview.textContent=report();
    ui(reason+' · '+events.length+' registro(s). A automação deve ser reativada manualmente.');
  }
  function add(entry){
    if(!run)return;
    events.push({seconds:Math.round((Date.now()-run.time)/1000),...entry});
    if(events.length>=150)finish('Limite atingido');
    else ui('Gravando · '+events.length+' registro(s) · '+(entry.frames?.map(f=>f.screen).join(' / ')||entry.event));
  }
  async function sample(session){
    if(run!==session)return;
    if(Date.now()-session.time>=900000)return finish('Tempo encerrado');
    try{
      const tab=await chrome.tabs.get(session.id);
      if(run!==session)return;
      if(!tab.url?.startsWith('https://cav.receita.fazenda.gov.br/'))return finish('Aba do e-CAC indisponível');
      const results=await chrome.scripting.executeScript({target:{tabId:session.id,allFrames:true},func:inspectPgdas});
      if(run!==session)return;
      const frames=results.map(x=>x.result).filter(Boolean).slice(0,6);
      const key=JSON.stringify(frames);
      if(key!==last){last=key;add(frames.length?{frames}:{event:'aguardando tela'});}
    }catch{
      if(run===session&&last!=='erro'){last='erro';add({event:'aba em transição ou sem acesso'});}
    }
    if(run===session)setTimeout(()=>sample(session),750);
  }
  chrome.storage.onChanged.addListener((changes,area)=>{
    if(run&&area==='local'&&changes.enabled?.newValue===true)finish('Bridge reativada');
  });
  chrome.tabs.onUpdated.addListener((id,change,tab)=>{
    if(run&&tab.openerTabId===run.id&&change.url&&/^https:\/\/([\w.-]+\.)?receita\.fazenda\.gov\.br\//i.test(change.url))
      add({event:'nova aba da Receita'});
  });
  chrome.downloads.onChanged.addListener(async delta=>{
    const current=run;
    if(!current||!['complete','interrupted'].includes(delta.state?.current))return;
    const [item]=await chrome.downloads.search({id:delta.id});
    if(run!==current||!item||Date.parse(item.startTime)<current.time)return;
    if([item.url,item.finalUrl,item.referrer].some(x=>/^https:\/\/([\w.-]+\.)?receita\.fazenda\.gov\.br\//i.test(x))&&
       (item.mime==='application/pdf'||/\.pdf$/i.test(item.filename)))
      add({event:delta.state.current==='complete'?'PDF da Receita concluído':'PDF da Receita interrompido'});
  });
  start.onclick=async()=>{
    if(run||busy)return;
    if(events.length&&!confirm('Iniciar outra gravação e descartar a anterior?'))return;
    busy=true;ui('Verificando a aba do e-CAC…');
    try{
      const tabs=await chrome.tabs.query({url:'https://cav.receita.fazenda.gov.br/*'});
      if(tabs.length!==1){status.textContent='Mantenha uma única aba do e-CAC aberta.';return;}
      if(snapshot?.job){status.textContent='Encerre o processo no Desktop antes de gravar.';return;}
      const res=await chrome.runtime.sendMessage({type:'diagnostic-offline'});
      if(!res?.idle){status.textContent='Aguarde o fim do processo e tente novamente.';return;}
      events=[];last='';preview.textContent='';
      run={id:tabs[0].id,time:Date.now()};ui('Gravando…');sample(run);
    }catch{status.textContent='Falha ao iniciar. Confira a extensão e a aba do e-CAC.';}
    finally{busy=false;ui(status.textContent);}
  };
  stop.onclick=()=>finish('Gravação encerrada');
  clear.onclick=()=>{events=[];preview.textContent='';ui('Registros apagados.');};
  save.onclick=async()=>{
    const url=URL.createObjectURL(new Blob([report()],{type:'application/json'}));
    try{await chrome.downloads.download({url,filename:'CCP_Bridge_Diagnostico.json',saveAs:true});}
    catch{ui('Exportação cancelada ou indisponível.');}
    finally{setTimeout(()=>URL.revokeObjectURL(url),60000);}
  };
})();
