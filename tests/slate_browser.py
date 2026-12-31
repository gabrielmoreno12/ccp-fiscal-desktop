"""Real monitor and popup DOM with a disposable, offline native host."""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

with sync_playwright() as p:
    exe=os.getenv('CCP_TEST_CHROMIUM')
    browser=p.chromium.launch(**({'executable_path':exe} if exe else {'channel':'chrome'}))
    page=browser.new_page(viewport={'width':1060,'height':800})
    page.set_default_timeout(3500)
    errors=[]
    page.on("pageerror",lambda e: errors.append(str(e)))
    page.add_init_script("""window.chrome=window.chrome||{};
    const job={mode:'pgdas-v2',id:'active',cnpj:'11111111111111',companyName:'Horizonte Serviços',period:'11/2026',das:'300.00',stage:'revenue'};
    window.prefs={pilot:{...job,expires:Date.now()/1000+3600}};
    window.calls=[];
    chrome.storage={local:{get:async()=>prefs,set:async v=>Object.assign(prefs,v),remove:async k=>delete prefs[k]},onChanged:{addListener(){}}};
    chrome.tabs={onUpdated:{addListener(){}}};chrome.downloads={onChanged:{addListener(){}}};
    chrome.runtime={getManifest:()=>({version:'0.13.0'}),sendNativeMessage:async(_,msg)=>{
        calls.push(msg.action);
        if(msg.action!=='monitor')return {ok:true};
        if(window.offline)throw Error('Teste offline');
        return {job:window.idle?null:job,runs:[['Exemplo','11111111111111','11/2026','—','—','—','—','Pulado',1,'','']],status:{stage:'revenue',time:1795000000},events:[],pending:[],
         documents:[{id:'test',cnpj:'00000000000000',companyName:'Exemplo Comercial',period:'11/2026',
           files:{receipt:{available:true},guide:{available:true}},das:'100.00'}],
         audits:[{id:'22222222222222|11/2026',cnpj:'22222222222222',companyName:'Oficina Modelo',period:'11/2026',status:'Divergência',das:'200.00'}]};
    }};
    """)
    for name in ['monitor','popup']:
        page.goto(Path('chrome-bridge/'+name+'.html').resolve().as_uri())
        expect(page.locator('#activity')).to_be_visible()
        expect(page.locator('#activity')).to_have_css('height','18px')
        expect(page.locator('#theme .moon')).to_be_visible()
        if os.environ.get('CCP_TEST_IMAGES'):
            page.screenshot(path='../'+name+'.png')
        page.click('#theme')
        expect(page.locator('#theme .sun')).to_be_visible()
        page.wait_for_timeout(260)
        if os.environ.get('CCP_TEST_IMAGES'):
            page.screenshot(path='../'+name+'dark.png')
        if name=='monitor':
            for button in page.locator('nav button').all():
                button.click()
                expect(page.locator('#title')).to_have_text(button.get_attribute('aria-label'))
            assert page.locator('#settings #themeSettings option').count()==2
            page.select_option('#themeSettings','light')
            expect(page.locator('html')).to_have_attribute('data-theme','light')
            page.keyboard.press('Alt+ArrowDown')
            expect(page.locator('#title')).to_have_text('Visão geral')
            page.evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',ctrlKey:true}))")
            expect(page.locator('#title')).to_have_text('Empresas')
            page.click('#fold')
            page.click('#density')
            rows=page.locator('#rows tr')
            expect(rows).to_have_count(3)
            expect(rows.nth(2).locator('td').first).to_have_css('background-color','rgb(179, 25, 16)')
            rows.first.click()
            rows.nth(2).click(modifiers=['Control'])
            expect(page.locator('#count')).to_contain_text('500,00')
            page.click('#refresh')
            expect(page.locator('#rows [aria-selected=true]')).to_have_count(2)
            rows.first.click()
            rows.nth(2).click(modifiers=['Shift'])
            expect(page.locator('#count')).to_contain_text('600,00')
            page.fill('#search','Oficina')
            expect(page.locator('#count')).to_contain_text('1 de 1')
            page.click('#inspect')
            page.fill('#details input','Revisar')
            page.click('#details button')
            expect(page.locator('#detailStatus')).to_contain_text('salvas')
            page.keyboard.press('Escape')
            page.fill('#search','')
            page.click('#all')
            expect(page.locator('#count')).to_contain_text('3 de 3')
            page.click('#clear')
            page.locator('.doc').first.click()
            assert 'open-document' in page.evaluate('calls')
            page.click('nav button[aria-label="Processamento"]')
            expect(page.locator('#runs')).to_contain_text('Pulado')
            page.click('#skip')
            assert page.evaluate('prefs.pilotSkip')=='active'
            expect(page.locator('#erase')).to_be_disabled()
            page.evaluate('window.idle=true')
            page.click('#refresh')
            page.once('dialog',lambda d:d.dismiss())
            page.click('#erase')
            assert 'clear-pgdas' not in page.evaluate('calls')
            page.once('dialog',lambda d:d.accept())
            page.click('#erase')
            assert 'clear-pgdas' in page.evaluate('calls')
            page.evaluate('window.offline=true')
            page.click('#refresh')
            expect(page.locator('#connection')).to_contain_text('Falha')
            expect(page.locator('#pause')).to_be_disabled()
        else:
            page.click('#pause')
            assert page.evaluate('prefs.pilotPaused')=='active'
            page.click('#skip')
            assert page.evaluate('prefs.pilotSkip')=='active'
            page.uncheck('#enabled')
            assert not page.evaluate('prefs.enabled')
        assert not errors,errors
    # Offline copy of the guide layout. No external requests or real tax data.
    guide = browser.new_page()
    tax = """<table><tr><th colspan="4">Total geral da empresa (R$)</th></tr>
        <tr><th>IRPJ</th><th>INSS/CPP</th><th>ISS</th><th>TOTAL</th></tr>
        <tr><td>612,22</td><td>1.150,25</td><td>887,87</td><td>2.650,34</td></tr></table>"""
    html = f"""<!doctype html><meta charset="utf-8"><nav><a>Gerar DAS</a></nav>
        <h1>Geração de DAS</h1><h2>Resumo da Declaração no Simples Nacional</h2>{tax}
        <h2>Saldo devedor</h2>{tax}<table>
        <tr><td>Principal:</td><td>2.650,34</td></tr><tr><td>Multa:</td><td>0,00</td></tr>
        <tr><td>Juros:</td><td>0,00</td></tr><tr><td>Total:</td><td>2.650,34</td></tr>
        <tr><td>Data de vencimento:</td><td>20/01/2027</td></tr>
        <tr><td>Validade do cálculo:</td><td>20/01/2027</td></tr></table>
        <button>Consolidar para outra data</button><a class="btn">$ Gerar DAS</a><button>Pagar Online</button>
        <script>window.clicked=[];document.onclick=e=>clicked.push(e.target.innerText)</script>"""
    guide.route('**/*',lambda route:route.fulfill(status=200,content_type='text/html; charset=utf-8',body=html))
    guide.goto('https://sinac.cav.receita.fazenda.gov.br/SimplesNacional/Aplicacoes/ATSP/pgdasd2018.app/Guia')
    source=(Path(__file__).resolve().parents[1]/'chrome-bridge'/'background.js').read_text(encoding='utf-8')
    step=source[source.index('function portalStep'):source.index('const hostName')]
    guide.evaluate('window.step='+step+';void 0')
    args=dict(cnpj='12345678000199',period='12/2026',das='2650.34',expires=4102444800,
              receiptVerified=True,mode='documents-only')
    for phase in ('guide','guideSummary'):
        assert guide.evaluate("j=>step(j,'"+phase+"',false).next",args)=='downloadGuide'
    assert guide.evaluate("j=>step(j,'guide',true,'downloadGuide').next",args)=='downloadGuide'
    assert guide.evaluate("clicked")==['$ Gerar DAS']
    guide.evaluate("document.querySelectorAll('table')[1].rows[2].cells[3].innerText='2.650,35'")
    assert guide.evaluate("j=>step(j,'guideSummary',true).error",args)=='identity'
    assert guide.evaluate("clicked")==['$ Gerar DAS']
    # Home must actually load before the profile dialog can be opened.
    guide.goto('https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx?id=10009')
    guide.set_content('<div>Procurador de: 11.111.111/1111-11</div><a href="/ecac/Default.aspx"><img alt="Início"></a><button>Alterar perfil de acesso</button>')
    guide.evaluate('window.step='+step+';void 0')
    assert guide.evaluate("j=>step(j,'start').next",args)=='home'
    assert guide.evaluate("j=>step(j,'home')",args) is None
    with guide.expect_navigation():
        guide.evaluate("j=>step(j,'start',true,'home')",args)
    guide.set_content('<button onclick="window.switched=true">Alterar perfil de acesso</button>')
    guide.evaluate('window.step='+step+';void 0')
    assert guide.evaluate("j=>step(j,'home',true,'switch').next",args)=='switch'
    assert guide.evaluate('window.switched')
    browser.close()
