# CCP Fiscal Desktop

Aplicativo Windows para consulta de NFS-e Nacional com certificado A1 e procuração, incluindo consulta por CNPJ e mês, download de XML de serviços prestados, processamento em lote, relatório de diagnóstico, indicadores de faturamento, temas claro/escuro e cache cadastral.

## Versões

- Confira a versão do Desktop em `updater.py` e a da extensão em `chrome-bridge/manifest.json`. A branch de desenvolvimento conjunto é `develop/pgdas-bridge`.
- [Instaladores e notas de versão](https://github.com/gabrielmoreno12/ccp-fiscal-releases/releases).

## Compilação automatizada

O workflow [Windows build](.github/workflows/windows.yml) executa testes com `unittest`, compila o executável com PyInstaller e empacota o instalador com Inno Setup. O instalador produzido fica em **Actions → execução do workflow → Artifacts**.

O repositório separado `ccp-fiscal-releases` possui o workflow de publicação que cria releases beta e, depois da validação, estáveis. As versões estáveis são descobertas pelo atualizador do aplicativo por meio da API pública do GitHub, sem token embutido. O usuário aprova o download e a execução; o arquivo é validado pelo SHA-256 publicado na mesma release.

## Execução local para desenvolvimento

No Windows, usando Python 3.12:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install -r requirements.txt
python app.py
python -m unittest discover -s tests -v
```

## Proteção de dados

- **Não** publique certificados A1/PFX, senhas, XMLs, PDFs, cadastros de clientes, arquivos SQLite ou relatórios contendo dados fiscais.
- As configurações e dados do programa permanecem na máquina, dentro de `%LOCALAPPDATA%\CCP-NFSe`; o instalador não deve apagar essa pasta.
- Confira o resultado dos testes e execute a versão beta num Windows real antes de publicar a versão estável.
- O checksum SHA-256 comprova consistência com a release, mas **não substitui** assinatura de código confiável para aplicativos distribuídos a terceiros.

Confira [SECURITY.md](SECURITY.md) para mais detalhes.
