// The popup and the monitor share the existing preference and the manifest version.
(() => {
  const root=document.documentElement;
  const toggle=document.getElementById('theme');
  const settings=document.getElementById('themeSettings');
  document.querySelector('.version').textContent='v'+chrome.runtime.getManifest().version;
  function apply(dark){
    root.dataset.theme=dark?'dark':'light';
    root.classList.toggle('dark',dark);
    toggle.title=dark?'Alternar para Luna Blue':'Alternar para Retro Black';
    toggle.setAttribute('aria-label',toggle.title);
    if(settings)settings.value=root.dataset.theme;
  }
  function save(dark){
    apply(dark);
    chrome.storage.local.set({monitorDark:dark});
  }
  toggle.onclick=()=>save(root.dataset.theme!=='dark');
  if(settings)settings.onchange=()=>save(settings.value==='dark');
  chrome.storage.onChanged.addListener((changes,area)=>{
    if(area==='local' && changes.monitorDark)apply(changes.monitorDark.newValue===true);
  });
  chrome.storage.local.get('monitorDark').then(v=>apply(v.monitorDark===true));
})();
