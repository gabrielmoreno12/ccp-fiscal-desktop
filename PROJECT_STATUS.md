# PROJECT_STATUS — CCP Fiscal

## Beta.19 · Comércio e conferência mensal

Em Cadastro de empresas, use **Vincular cadastro CCP** para selecionar o cadastro_ccp.json do Organizador. O caminho fica no perfil local. **Atividade e faturamento** grava no mesmo arquivo. O cadastro local de pastas fornece o destino de XML para CNPJs vinculados localmente.

Na Consulta em lote, use **Carregar cadastro** ou cole CNPJs. O lote consulta NFS-e Nacional para serviço, SAT-SEF para comércio e os dois para empresa mista. FATURAMENTO INFORMADO dispensa as consultas automáticas. Em Conferência de DAS, lance os valores mensais em **Editar receita**. Empresas com as duas receitas positivas precisam de segregação na apuração antes de transmitir.

**Importação em lote na superpasta** lê os relatórios SN. **Conferir documentos na superpasta** consulta as pastas da competência, inclusive subpastas, por presença e nome como no Organizador. O relatório SN com RPA zero dispensa a guia. Recibo PGDAS, guia aplicável e SINTEGRA cadastrado determinam a conclusão do DAS. Pendente* indica que falta só SINTEGRA. As demais obrigações ficam nos detalhes. Execute a consulta novamente após alterar arquivos ou reabrir o Desktop.

## Simulação comparativa das guias

Em Conferência RBA, reimporte o PDF SN Domínio, importe a declaração da mesma competência e processe. A grade mostra os dois DAS simulados e a diferença. O detalhe e o TXT trazem a soma do RBA e RBAA, a janela da RBT12, a base por segregação, a faixa, a alíquota efetiva e os tributos. Os dois cenários usam a mesma distribuição da receita do mês do Domínio para medir o efeito das bases históricas. A simulação usa o principal, antes de juros e multa.

O motor cobre o exercício homologado de 2026, revenda interna normal e serviços III/V com Fator R quando aplicável. Retenção de ISS é avaliada por segregação. Excesso de sublimite, início de atividade com proporcionalização, ajustes especiais, receitas incompatíveis e dados ausentes exigem revisão. Um ajuste isolado de RBA não substitui as receitas mensais.

## Ajuste manual do RBA

Na última Conferência RBA da competência, selecione uma empresa e clique em **Editar RBA** ou dê dois cliques no valor do Domínio. Informe o valor em reais e, se desejar, o motivo. **Remover ajuste** restaura o valor da fonte. Cada ação cria uma nova conferência e mantém as anteriores disponíveis.

O ajuste local substitui somente a base comparativa do Domínio para essa matriz e competência. O PGDAS-D permanece como referência. Os PDFs originais, receitas mensais e declarações não mudam. Divergências entre PDFs continuam nos alertas. É possível informar o RBA sem PDF do Domínio, com a ausência sinalizada. Resolva conflitos de origem antes de editar. Reprocessar mantém o ajuste até a remoção ou troca da fonte Domínio.

## Auditoria histórica em desenvolvimento

Na Conferência RBA, processe as competências em ordem cronológica por matriz. Para atualizar um histórico antigo, reimporte os PDFs originais e reprocesse o mês de análise após corrigir períodos anteriores. Cada processamento preserva seu diagnóstico. A tabela e o TXT distinguem o RBA do diagnóstico mensal. Clique na linha para ver as diferenças, a cobertura das fontes e a primeira divergência observada.

A soma usa os 12 meses anteriores ao PA até 2026. A partir de 2027 exclui também o mês imediatamente anterior. O relatório do próprio mês prevalece sobre valores históricos embutidos, com alerta se conflitarem. Uma lacuna não vira zero. Validar manualmente início de atividade, proporcionalização e dados ausentes. O Fator R é indicativo apenas para atividades sujeitas, usa FS12, receitas dos dois mercados e corte de 28%, sem alterar a apuração. Não há consulta independente à folha no eSocial.

Antes de enviar, o Desktop consulta as divergências salvas para o CNPJ na janela até o PA. O aviso permite desistir sem despachar e sem criar fila. A ausência de alerta não certifica cobertura. Não altera a Bridge nem libera novos anexos para transmissão.

Referências fiscais: [Resolução CGSN 140](https://normas.receita.fazenda.gov.br/sijut2consulta/link.action?idAto=92278), [Perguntas e respostas, itens 5.3 e 5.6](https://www8.receita.fazenda.gov.br/SimplesNacional/arquivos/manual/PerguntaoSN.pdf) e [Manual PGDAS-D, seção 8.2](https://www8.receita.fazenda.gov.br/SimplesNacional/Arquivos/manual/Manual_PGDAS-D_2018_v4.pdf).

Registro do estado real do projeto. Atualizado em 2026-12-31.

## Versões atuais

| Componente | Versão | Observação |
|------------|--------|------------|
| Desktop (código) | v0.99-beta.19 | Branch `develop/bridge-estabilidade-012` |

**Regra:** toda alteração futura deve ser feita nesta branch ou em branches derivadas. Não usar `main` para desenvolvimento ou releases.
| Desktop (última release com assets) | v0.99-beta.14 | Publicada com instalador + SHA-256 verificados: `CCP_Fiscal_Setup.exe` (81.258.616 bytes) e `CCP_Fiscal_Setup.sha256` (66 bytes) |
| Bridge | 0.15.4 | Código da extensão nesta branch; protocolo 12 preservado |
| Repositório de distribuição | ccp-fiscal-releases | Canal oficial de instaladores |

## Beta.15 · Edição de receita

Na Conferência de DAS, selecione uma empresa e clique em **Editar receita**. Digite o valor não negativo e confirme a competência. O SN e as consultas permanecem intactos; o DAS proposto passa a usar a receita informada. A aprovação pertence ao relatório ajustado e não é transferida a novas importações. O envio automático permanece restrito a atividades e exercícios homologados e ao valor confirmado no e-CAC; as demais empresas podem ser editadas mas continuam bloqueadas para envio automático. Receita zero exige somente recibo. Restaurar original revoga a aprovação.

## Beta.14 · PGDAS-D

O histórico PGDAS-D separa o clique local, a confirmação e a conclusão. Inclui limpeza compartilhada e exportação pelo Desktop. O sino é configurável no Desktop. O Bridge preserva valores válidos da folha e permite pular antes da reserva. A conferência automática da superpasta lê o lote executado ou o trecho retomado. A conferência manual usa as empresas com dados fiscais válidos da competência carregada. Ambas usam o padrão de nomes do arquivo oficial e verificam o conteúdo, sem importar nem enviar. Sem movimento confirmado dispensa a guia.

Validação offline com dados sintéticos. Pendentes de homologação no e-CAC a navegação pelo início, a incidência de CAPTCHA e o fluxo completo de produção. A beta.14 foi publicada com os dois assets verificados. A PR #23 e o workflow de publicação passaram nos testes Windows, incluindo instalação e reinício.

### Receita manual de comércio

Em Cadastro de Empresas, habilitar o faturamento manual do Domínio por CNPJ antes de importar o SN. Em Conferência de DAS, selecionar uma empresa e usar **Revisar faturamento manual**. Conferir receita, DAS e competência. Com SAT-SC ausente, confirmar também que não houve notas. A aprovação é revogável no mesmo botão e só vale para a conferência aprovada. Depois, importar as disponíveis no PGDAS-D.

Somente revenda interna comum do Anexo I, com receita e DAS positivos. Consulta SAT-SC incompleta, venda ou pendência impedem a exceção. A presença de NFS-e normal ou pendência nos resultados carregados bloqueia a aprovação. O Bridge exige o perfil correto, revenda comum, receita, ICMS, ISS zerado no resumo e DAS compatíveis. O envio personalizado requer recibo e guia. A identificação da atividade comercial no e-CAC aguarda homologação real.

## Último commit aprovado (fonte da beta.14)

`f367efcb32dc972020396ee3f1b093bc21854c84`  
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
- Cliente REST da EFD-Reinf para R-1000 de inclusão, R-2099 sem movimento e consulta de lote.
- Tela EFD-Reinf com lote de R-2099 sem movimento, consulta/marcação de R-1000 e fase 2 do PDF oficial pela Bridge após o envio de todas as empresas. A trava do lote é renovada a cada empresa e reconferida antes de cada POST. DCTFWeb permanece fora. A captura autenticada do PDF no e-CAC ainda precisa de homologação real; o fluxo Desktop → host → extensão foi exercitado com simulador, sem e-CAC.

## Pendências e divergências conhecidas

- Documentação permanente incompleta (este conjunto de arquivos está sendo consolidado).
- Branch `main` e branches `develop/*` divergem em estrutura; agentes devem trabalhar na develop ativa.
- Publicação via push com mensagem descritiva é o padrão desejado (execuções manuais não seguem o padrão visual das anteriores).
- Validação completa do ciclo de atualização automática em máquina Windows real ainda depende de teste manual.

## Próximas etapas imediatas

1. Consolidar documentação permanente (AGENTS.md, RELEASE_PROCESS.md, UPDATER.md).
2. Garantir que toda release futura saia com assets obrigatórios e via push descritivo.
3. Validar o ciclo de update automático na prática.
4. Homologação de FEAT-006/FEAT-006b na Produção Restrita com o e-CNPJ da própria CCP concluída em 2026-12-30: R-1000 de inclusão (recibo 50950-03-1000-2612-50950) e R-2099 (recibo 40432-03-2099-2611-40432). Próximo passo: piloto da FEAT-007 em Produção com 1 ou 2 empresas e procuração EFD-REINF-Geral, após OK do Gabriel.
5. Homologar no e-CAC autenticado o caminho Totalizador → Relatório de fechamento (PDF) após R-2099 enviado por webservice.

## FEAT-008 integrada (#20) · PGDAS-D sem movimento

A Bridge 0.14.0 permite concluir com recibo único. A [beta.11](https://github.com/gabrielmoreno12/ccp-fiscal-releases/releases/tag/v0.99-beta.11) foi publicada com instalador e SHA-256 conferidos. Reexecutar a Conferência de DAS para obter a nova evidência de ausência de movimento. A revisão cobre testes sintéticos. Falta conferir a navegação de um PA sem receita no portal real, inclusive eventuais telas intermediárias. Ao integrar os PRs paralelos, preservar a compatibilidade com as alterações de RISK-013 e RISK-014.

## Bridge 0.14.1 · PGDAS-D

A entrada com hCaptcha requer confirmação humana. O Bridge detecta a tela e aguarda a liberação de Prosseguir. Os campos fixos de ICMS e ISS devem ficar vazios. Verificação com telas simuladas, sem transmissão fiscal real.

[Beta.12 publicada](https://github.com/gabrielmoreno12/ccp-fiscal-releases/releases/tag/v0.99-beta.12) pelo fluxo de distribuição com instalador e SHA-256 conferidos. Instalação, atualização e reinício aprovados no Windows.

## Bridge 0.14.2 · Geração e recuperação da guia DAS

Correção do cenário RISK-014 sobre a beta.12. Na tela sem período, a retomada depende do recibo validado e dos valores concordantes. Somente baixar PDFs reconhece um recibo íntegro da tentativa original na pasta da competência. Testes com portal simulado, sem transmissão real. Confira o fluxo em BRIDGE_PROTOCOL.md.

[Beta.13 publicada](https://github.com/gabrielmoreno12/ccp-fiscal-releases/releases/tag/v0.99-beta.13) com instalador e SHA-256 conferidos. Instalação, atualização e reinício aprovados no Windows. O PR #22 cobre a geração com PA ausente e a recuperação somente da guia após recibo validado.

## Conferência mensal de RBA

Disponível em Apuração → Conferência RBA. Importe os relatórios SN e as declarações da competência, depois processe. A coleta é aberta no popup da Bridge, por fila exportada pelo Desktop. Importar o andamento vincula o número e data da última declaração consultada aos PDFs baixados. O histórico fica em rba.sqlite3 e o operador escolhe onde salvar o TXT. O menu da Conferência de DAS mostra indicadores da última conferência importada e copia CNPJ. Validação sintética; homologação no e-CAC real pendente.
