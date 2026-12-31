// The installer supplies the full unpacked extension in a fixed directory.
// Unpacked extensions do not receive Chrome Web Store updates: after
// extension-update files change, the running service worker stays old until
// chrome.runtime.reload(). Popup/monitor must trigger that reload even when a
// PGDAS job is waiting, otherwise a stale worker leaves the Desktop on
// "Aguardando Chrome".
async function checkInstalledBridge(){
  const current=chrome.runtime.getManifest().version;
  let diskVersion=null;
  try{
    const disk=await (await fetch(chrome.runtime.getURL('manifest.json'),{cache:'no-store'})).json();
    diskVersion=disk&&disk.version||null;
  }catch{}
  let info=null;
  try{info=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'installed-version'});}catch{}
  const installed=info&&info.version;
  const folderMismatch=Boolean(installed&&diskVersion&&diskVersion!==installed);
  const stale=Boolean((diskVersion&&diskVersion!==current)||(installed&&installed!==current));
  if(stale){
    if(folderMismatch||(installed&&installed!==current&&diskVersion===current)){
      const hint=document.createElement('p');
      hint.textContent='Bridge '+installed+' disponível. Carregue a pasta do Desktop em chrome://extensions · '+(info.folder||'');
      hint.style.overflowWrap='anywhere';
      document.body.prepend(hint);
      return;
    }
    let stage=null;
    try{
      const poll=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'job-poll',protocol:12});
      stage=poll&&poll.status&&poll.status.stage;
    }catch{}
    if(stage==='submitting'||stage==='confirmed')return;
    chrome.runtime.reload();
    return;
  }
  if(!installed||installed===current)return;
}
checkInstalledBridge().catch(()=>{});
