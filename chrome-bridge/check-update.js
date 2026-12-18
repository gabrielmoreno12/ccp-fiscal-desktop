// The installer supplies the full unpacked extension in a fixed directory.
async function checkInstalledBridge(){
  const current=chrome.runtime.getManifest().version;
  const info=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'installed-version'});
  if(!info?.version||info.active)return;
  const parts=v=>v.split('.').map(Number);
  const a=parts(info.version),b=parts(current);
  const diff=a.findIndex((n,i)=>n!==b[i]);
  if(diff<0||a[diff]<=b[diff])return;
  const disk=await (await fetch(chrome.runtime.getURL('manifest.json'),{cache:'no-store'})).json();
  if(disk.version!==info.version){
    const hint=document.createElement('p');
    hint.textContent='Bridge '+info.version+' disponível. Carregue a pasta do Desktop em chrome://extensions · '+info.folder;
    hint.style.overflowWrap='anywhere';
    document.body.prepend(hint);return;
  }
  const poll=await chrome.runtime.sendNativeMessage('br.com.ccp.fiscal_bridge',{action:'job-poll'});
  if(poll && poll.job===null)chrome.runtime.reload();
}
checkInstalledBridge().catch(()=>{});
