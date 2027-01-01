# ARCHITECTURE — CCP Fiscal

## Visão geral

- **Desktop**: aplicativo Windows (Python + PySide6) para gestão fiscal, consulta de documentos, apuração e integração com portais.
- **Bridge**: extensão Chrome + host nativo (Native Messaging) para automação em e-CAC e PGDAS-D.
- Comunicação Desktop ↔ Bridge via Native Messaging (stdio).

## Tecnologias

- Python 3.12, PySide6
- SQLite (cache de empresas, histórico, estados)
- keyring (credenciais)
- requests / requests-pkcs12 (APIs e certificado A1)
- lxml / signxml (XSD oficial e XMLDSig da EFD-Reinf)
- defusedxml (parsing seguro)
- PyInstaller + Inno Setup (empacotamento e instalador)
- Chrome Extension (Manifest V3) + native host Python

## Módulos principais (Desktop)

| Módulo | Responsabilidade |
|--------|------------------|
| `app.py` | Interface principal, temas, navegação, threading de UI |
| `core.py` | Consulta NFS-e Nacional (ADN), paginação NSU, download XML |
| `batch.py` | Processamento em lote |
| `company.py` | Resolução de nomes e cache SQLite |
| `credentials.py` | Armazenamento seguro de senhas (keyring) |
| `updater.py` | Atualização automática |
| `certificate.py` | Tratamento de certificado A1/PKCS12, validade em memória e avisos de vencimento |
| `sat.py` / `sat_fiscal.py` / `sat_storage.py` | Integração SAT SEFAZ-SC, classificação de vendas e cache SQLite |
| `sat_batch.py` | Consulta SAT-SC em lote por competência, com isolamento de falha por empresa |
| `das_*.py` | Conferência DAS / Simples Nacional; `das_sat.py` cruza o cache SAT-SC no Anexo I |
| `pgdas_*.py` | Assistência e documentos PGDAS-D |
| `pgdas_timer.py` | Cronômetro da transmissão PGDAS-D com relógio monotônico |
| `reinf_api/` | Cliente REST da EFD-Reinf: R-1000 de inclusão, R-2099, lote assíncrono, XMLDSig, XSD e registro SQLite |
| `reinf_ui.py` | Tela EFD-Reinf: lote R-2099, retomada e fase 2 do PDF oficial |
| `bridge_*.py` | Comunicação e controle do Bridge |
| `report.py` | Relatórios e flags de conclusão |
| `safety.py` | Validações e sanitização |

## Persistência

- Dados locais em `%LOCALAPPDATA%\CCP-NFSe`
- Cache de empresas em SQLite
- Credenciais via keyring do sistema
- XMLs e relatórios organizados por empresa/período

## Fluxos principais

1. Consulta individual ou em lote de NFS-e → API ADN com certificado → XML + classificação.
2. Consulta SAT-SC individual ou em lote por competência → distribuição SEF/SC → cache local `sat.sqlite`.
3. Processamento de documentos de entrada/saída e identificação de canceladas/substituídas/retenções.
4. Conferência tributária e apuração: NFS-e no Anexo III e cache SAT-SC no Anexo I.
5. Comunicação com Bridge para preenchimento/transmissão assistida no e-CAC / PGDAS-D. O cronômetro da aba PGDAS-D inicia no envio e só para depois da gravação confirmada do último PDF da última empresa, ou no encerramento do fluxo.
6. Envio de R-1000 de inclusão e, somente com R-1000 vigente, R-2099 sem movimento, com consulta de lote EFD-Reinf pela API REST, em Produção Restrita por padrão, com registro em `reinf.sqlite`. O lote Desktop envia todas as empresas e só então pede o PDF oficial pela Bridge.
7. Atualização automática via releases do repositório de distribuição.

## Decisões relevantes

- Arquitetura modular por domínio.
- Threading cooperativo para não bloquear a UI.
- Separação estrita entre código (desktop) e artefatos de distribuição (releases).
- Segurança: sem credenciais no código, parsing seguro de XML, validação de URLs de update.
- Validade do A1: leitura PKCS12 em memória, sem persistir metadados do certificado.
- Configurações: debounce na digitação do caminho/senha do A1 e cache em memória da validade, invalidado por caminho, stat do arquivo, senha ou remoção de credenciais.
- EFD-Reinf: um único motor em `reinf_api`, sem porta HTTP local; Produção bloqueada salvo `allow_production`; tentativa gravada antes do POST; queda no POST consulta e não reenvia; R-2099 exige R-1000 vigente. A trava do lote é renovada a cada empresa e reconferida na mesma transação imediatamente antes do POST. `r2099_send_mode` padrão é `api`; `web` responde `não implementado`. Produção na UI só abre com liberação explícita da sessão; o motor continua recusando sem `allow_production is True`. Bridge mínima para o PDF oficial: 0.13.0.
- Lote R-2099: fase 1 (envio) e fase 2 (PDF oficial) são sequenciais; `batch_stages` guarda status próprio por etapa, inclusive a etapa futura `dctfweb`.

## Conferência RBA

rba.py valida conteúdo, compara inteiros em centavos e persiste snapshots em SQLite. rba_ui.py importa PDFs fora da thread gráfica, exporta TXT e apresenta histórico. chrome-bridge/rba-panel.* integra o painel consultivo do protótipo, com competência dinâmica e persistência local para retomada. A importação de PDFs confirma a identidade independentemente da fila.
