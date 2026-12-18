"""Assisted PGDAS browser pilot. No fiscal writes or credential handling."""
from urllib.parse import urlsplit

ECAC="https://cav.receita.fazenda.gov.br/autenticacao/login"
PGDAS="https://www8.receita.fazenda.gov.br/SimplesNacional/"

def portal_status(url):
    p=urlsplit(url)
    if p.scheme!="https" or p.username or p.password:
        return "Página não reconhecida"
    host=p.hostname or ""
    if host=="cav.receita.fazenda.gov.br":
        return "e-CAC aberto — confirme autenticação e perfil"
    if host=="www8.receita.fazenda.gov.br":
        return "Portal Simples Nacional aberto — confirme PGDAS-D"
    if host=="gov.br" or host.endswith(".gov.br"):
        return "Página governamental — autenticação assistida"
    return "Página não reconhecida"

def open_browser(browser):
    from selenium import webdriver
    if browser=="Chrome":
        options=webdriver.ChromeOptions()
        driver=webdriver.Chrome(options=options)
    elif browser=="Edge":
        options=webdriver.EdgeOptions()
        driver=webdriver.Edge(options=options)
    else:
        raise ValueError("Navegador não suportado")
    try:
        driver.set_page_load_timeout(45)
        driver.get(ECAC)
        return driver
    except Exception:
        driver.quit()
        raise
