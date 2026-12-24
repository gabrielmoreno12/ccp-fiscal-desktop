# AGENTS.md — CCP Fiscal

Ponto de entrada obrigatório para qualquer agente que trabalhe no projeto.

## Contexto

CCP Fiscal é o sistema de automação fiscal e contábil da CCP Soluções Contábeis.  
Componentes principais: **CCP Fiscal Desktop** (Windows, Python + PySide6) e **CCP Bridge** (extensão Chrome + Native Messaging).

Repositórios:

- Código: https://github.com/gabrielmoreno12/ccp-fiscal-desktop
- Distribuição: https://github.com/gabrielmoreno12/ccp-fiscal-releases

## Branch de trabalho (congelada)

**Branch oficial de desenvolvimento:** `develop/bridge-estabilidade-012`

Toda alteração, correção, feature e publicação deve ser feita nesta branch ou em uma branch derivada dela.

A branch `main` é uma versão simplificada (foco NFS-e) e **não deve ser usada** para desenvolvimento ou geração de releases com instalador.

## Documentação permanente

Consultar e manter atualizados:

- `PROJECT_STATUS.md` — estado real do projeto
- `RELEASE_PROCESS.md` — como publicar
- `CHANGELOG.md` — histórico
- `SECURITY.md` — políticas de segurança
- Demais arquivos listados na estrutura documental (ARCHITECTURE, UPDATER, BRIDGE_PROTOCOL, KNOWN_ISSUES, ROADMAP) conforme forem criados.

## Regras obrigatórias

- Consultar o estado remoto antes de alterar.
- Não documentar como implementado o que ainda não existe.
- Manter versão consistente (`APP_TAG`, `AppVersion`, tag, nome da release).
- Toda release instalável deve ter `CCP_Fiscal_Setup.exe` + `CCP_Fiscal_Setup.sha256`.
- Commits seguem o padrão `<tipo>: resumo` (`feat`, `fix`, `docs`, `chore`, `refactor`, `test`...).
- Publicações devem ser disparadas de forma que apareçam como push com mensagem descritiva.
- Não expor certificados, senhas, tokens ou dados de clientes.
- Atualizar a documentação afetada no mesmo conjunto de alterações.

## Objetivo

O GitHub é a fonte central de verdade. Qualquer agente deve conseguir entender o estado atual, continuar o trabalho e publicar versões compatíveis sem depender de conversas anteriores.
