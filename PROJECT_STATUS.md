# PROJECT_STATUS — CCP Fiscal

Registro do estado real do projeto. Atualizado em 2026-12-24.

## Versões atuais

| Componente | Versão | Observação |
|------------|--------|------------|
| Desktop (código) | v0.99-beta.7 | Branch `develop/bridge-estabilidade-012` |

**Regra:** toda alteração futura deve ser feita nesta branch ou em branches derivadas. Não usar `main` para desenvolvimento ou releases.
| Desktop (última release com assets) | v0.99-beta.7 | Publicada com instalador + SHA-256 |
| Bridge | 0.12.0 | Última mencionada nas releases |
| Repositório de distribuição | ccp-fiscal-releases | Canal oficial de instaladores |

## Último commit aprovado (fonte da beta.5)

`5bd9a331653a26ffe605e788e080af315618943a`  
(branch `develop/bridge-estabilidade-012`)

**Regra:** toda alteração futura deve ser feita nesta branch ou em branches derivadas. Não usar `main` para desenvolvimento ou releases.

## Branch de trabalho (congelada)

`develop/bridge-estabilidade-012` — contém a estrutura completa (installer, updater, testes, Bridge).

**Regra:** toda alteração futura deve ser feita nesta branch ou em branches derivadas. Não usar `main` para desenvolvimento ou releases.

A branch `main` possui uma versão simplificada focada em NFS-e e não gera o instalador completo.

## Funcionalidades implementadas (app completo)

- Consulta e download de NFS-e Nacional (ADN)
- Integração com SAT SEFAZ-SC, inclusive consulta em lote por competência
- Processamento em lote
- Conferência de DAS / Simples Nacional, com cruzamento de NFS-e no Anexo III e do cache SAT-SC no Anexo I
- Integração com Bridge (Native Messaging) para e-CAC e PGDAS-D
- Atualizador automático (detecção, download, verificação SHA-256)
- Temas, backups, diagnóstico, homologação
- Aviso antecipado de vencimento do certificado A1 por perfil de procurador (`CCP` e `WILSON`), com validade mantida só em memória
- Debounce e cache em memória na leitura de validade do certificado A1 nas Configurações, sem PKCS12/keyring a cada tecla
- Cronômetro de transmissão na aba PGDAS-D, com parada após o último PDF da última empresa

## Pendências e divergências conhecidas

- Documentação permanente incompleta (este conjunto de arquivos está sendo consolidado).
- Branch `main` e branches `develop/*` divergem em estrutura; agentes devem trabalhar na develop ativa.
- Publicação via push com mensagem descritiva é o padrão desejado (execuções manuais não seguem o padrão visual das anteriores).
- Validação completa do ciclo de atualização automática em máquina Windows real ainda depende de teste manual.

## Próximas etapas imediatas

1. Consolidar documentação permanente (AGENTS.md, RELEASE_PROCESS.md, UPDATER.md).
2. Garantir que toda release futura saia com assets obrigatórios e via push descritivo.
3. Validar o ciclo de update automático na prática.
