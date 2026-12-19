from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as p:
 b=p.chromium.launch(channel='chrome')
 page=b.new_page(viewport={'width':1060,'height':800})
 errors=[]
 page.on("pageerror",lambda e: errors.append(str(e)))
 page.add_init_script("""window.chrome=window.chrome||{};window.chrome.storage={local:{get:async()=>({}),set:async()=>{}},onChanged:{addListener(){}}};
 chrome.tabs={onUpdated:{addListener(){}}};chrome.downloads={onChanged:{addListener(){}}};
 chrome.runtime={getManifest:()=>({version:'0.10.0'}),sendNativeMessage:async()=>({events:[],pending:[],documents:[{id:'test',cnpj:'00000000000000',companyName:'Exemplo',period:'11/2026',files:{receipt:{available:true},guide:{available:true}},das:'100.00'}]})};""")
 for name in ['monitor','popup']:
    page.goto(Path('chrome-bridge/'+name+'.html').resolve().as_uri())
    page.wait_for_timeout(300)
    print(name,errors)
    if name=='monitor':
        for button in page.locator('nav button').all(): button.click(timeout=5000)
        page.locator('nav button').first.click()
        page.click('#fold')
        page.click('#density')
    page.click('#theme',timeout=5000)
    page.wait_for_timeout(300)
    assert page.locator('html.dark').count()
    assert page.locator('body').is_visible()
 assert not errors,errors
 b.close()
