# UPDATER — Mecanismo de atualização automática

## Visão geral

O atualizador interno (`updater.py`) permite que o Desktop detecte, baixe e prepare a instalação de novas versões a partir do repositório de distribuição, sem acesso manual ao GitHub.

## Endpoints

- Repositório: `gabrielmoreno12/ccp-fiscal-releases`
- Última release: `https://api.github.com/repos/gabrielmoreno12/ccp-fiscal-releases/releases/latest`
- Lista (para beta): `.../releases?per_page=30`
- Assets esperados: `CCP_Fiscal_Setup.exe` e `CCP_Fiscal_Setup.sha256`

## Fluxo

1. Consulta assíncrona da API do GitHub.
2. Seleção da release elegível (não draft, canal compatível, versão superior, assets presentes).
3. Download do instalador para diretório temporário.
4. Download e verificação do SHA-256.
5. Comparação local do hash calculado vs esperado.
6. Se válido, prepara a execução do instalador.
7. Encerramento controlado do aplicativo e instalação.
8. Reinicialização esperada do Desktop.

## Comparação de versões

Numérica/semântica (não lexicográfica). Versões beta são pré-releases. O canal Beta inclui pré-releases; o canal estável ignora.

## Contratos

- Só considera uma release válida se ambos os assets existirem.
- Redirecionamentos limitados a hosts GitHub oficiais.
- Timeout e limites de tamanho aplicados.
- Falha de rede não impede o uso normal do aplicativo.

## Estados conceituais

IDLE → CHECKING → UPDATE_AVAILABLE → DOWNLOADING → VERIFYING → READY_TO_INSTALL → INSTALLING → RESTARTING → COMPLETED / FAILED

## Limitações atuais conhecidas

- Reinicialização automática e validação pós-instalação dependem do comportamento do instalador Inno Setup e do sistema.
- Não há assinatura Authenticode no momento.
- Testes automatizados completos do ciclo de update ainda são limitados.

## Preservação de dados

O instalador deve preservar `%LOCALAPPDATA%\CCP-NFSe` (configurações, cache, bancos locais). Dados de usuário não são sobrescritos.
