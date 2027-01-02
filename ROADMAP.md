# ROADMAP — CCP Fiscal

Prioridades classificadas conforme criticidade.

## P0 — Críticas

- [x] Publicar releases com assets obrigatórios (`CCP_Fiscal_Setup.exe` + `.sha256`)
- [ ] Garantir que o workflow impeça publicação de releases incompletas
- [ ] Validar ciclo completo de atualização automática em Windows real
- [ ] Consolidar documentação permanente (em andamento)
- [x] Garantir que agentes trabalhem sempre na branch completa correta (`develop/bridge-estabilidade-012` congelada)

## P1 — Estabilidade e confiabilidade

- [ ] Publicação atômica (draft → validação → publicar)
- [ ] Validação pós-instalação (versão iniciada, host registrado, dados preservados)
- [ ] Handshake de compatibilidade Desktop–Bridge
- [ ] Testes automatizados do atualizador (versões, assets ausentes, checksum inválido, timeouts)
- [ ] Padronização de commits e disparo de publicação por push descritivo

## P2 — Segurança e evolução

- [ ] Assinatura Authenticode dos executáveis e instalador
- [ ] Rollback controlado com preservação de dados
- [ ] SBOM e auditoria periódica de dependências
- [ ] Melhorias arquiteturais e redução de débito técnico

## Curto prazo

- Completar conjunto de documentação permanente.
- Adotar padrão de publicação por push com mensagem descritiva.
- Testar update automático da beta.5 em ambiente real.

## Médio prazo

- Handshake Bridge + testes do updater no CI.
- Publicação atômica.
- Validação pós-instalação.

## Longo prazo

- Authenticode, SBOM, rollback robusto.
- Expansão de automações fiscais com mínima intervenção humana.

## Abertura de 2027 · proposta para retomada

- [ ] Validar em piloto os 13 meses de dezembro/2025 a dezembro/2026 com exportação mensal do Domínio, declaração completa de dezembro e folha para Fator R. Complementar lacunas e retificações.
- [ ] Importar em lote e reconciliar por matriz, competência e documento, diferenciando ausência de receita zero.
- [ ] Conferir RBA de dezembro, RBT12 e FS12 de janeiro e fevereiro. Tratar início de atividade separadamente.
- [ ] Atualizar a janela mensalmente, reabrir competências afetadas por correções e homologar o cálculo monetário de 2027.
