# KNOWN_ISSUES — Problemas conhecidos

## Em aberto

| ID | Gravidade | Descrição | Impacto | Status |
|----|-----------|-----------|---------|--------|
| KI-001 | Média | Branch `main` diverge da estrutura completa das branches `develop/*` | Agentes podem trabalhar na versão errada | Documentado; usar develop ativa |
| KI-002 | Baixa | Publicações via workflow_dispatch aparecem como "Manually run" em vez de push descritivo | Dificulta rastreio visual | Padrão de push a ser adotado nas próximas |
| KI-003 | Média | Validação completa do ciclo de update (instalação + reinício + Bridge) depende de teste manual em Windows | Risco de regressão não detectada automaticamente | Pendente teste real |
| KI-004 | Baixa | Reinicialização automática após update pode falhar em alguns cenários (código de saída do instalador) | Usuário precisa abrir o app manualmente | Investigar logs Inno Setup |

## Resolvidos recentemente

| Versão | Descrição |
|--------|-----------|
| v0.99-beta.5 | Release publicada com assets corretos a partir da branch completa |
| v0.99-beta.4 | Bridge 0.12.0 — melhorias de transmissão, retomada e integridade de PDFs |

## Como reportar

Registrar aqui com gravidade, passos para reproduzir, versão afetada e, quando resolvido, o commit ou versão da correção.
