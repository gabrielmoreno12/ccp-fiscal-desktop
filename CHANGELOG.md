# v0.99-beta.19 · Bridge 0.15.4

- Cadastro CCP compartilhado com o Organizador. Atividade e faturamento informado por empresa.
- Lote de NFS-e Nacional e SAT-SEF com opção de exportar XMLs. Empresas mistas consultam ambas as fontes.
- Conferência de DAS com importação em lote, situação dos arquivos mensais, filtro de concluídas e Pendente* para SINTEGRA.

# v0.99-beta.18 · Bridge 0.15.4

- Compara o DAS principal pelas duas bases, com alíquotas, partilha por segregação, retenção e impacto em reais. Recalcula RBA e RBAA pela receita mensal.

- Edição e remoção de RBA manual por matriz e competência, com histórico e indicação no TXT.

- Auditoria mensal de receitas, RBT12 e Fator R na Conferência RBA. Alertas antes de transmitir individualmente, iniciar ou retomar um lote.

- Conferência mensal do RBA por CNPJ matriz, com importação de PDFs, histórico de retificações e TXT.
- Consulta de declarações pela Bridge com retomada após intervenção. Menu do DAS com cópia do CNPJ e indicadores da declaração processada.
- A troca de perfil permite três novas tentativas com intervalo de três segundos quando o e-CAC informa suspeita de acesso automatizado.

# v0.99-beta.17 · Bridge 0.15.3

- PGDAS-D permite selecionar empresas com Ctrl ou Shift e transmitir um lote personalizado.
- Bridge 0.15.3 mostra o faturamento SN e identifica a tela do envio no popup. A rotina reconhece avanços manuais entre as etapas de apuração antes da transmissão. Na troca para CINARA CCP, seleciona Titular e confere a identidade ativa.

# v0.99-beta.16 · Bridge 0.15.2

- Bridge 0.15.2 e Desktop reconhecem serviços sujeitos ao Fator R no Anexo III com ISS próprio sem retenção. Folha incompleta exige conferência.
- PGDAS-D indica conclusão com documentos validados na sessão. Conferência exibe a causa da pendência. Guia de uso no menu Sistema.

- Fechamento mensal e revisão de inconsistências consultam no SQLite os registros da competência selecionada.

# v0.99-beta.15 · Bridge 0.15.1

- Conferência de DAS: **Editar receita** para qualquer empresa com relatório SN identificado, independentemente do cadastro de faturamento manual, da existência de notas ou da divergência de receita. Preserva valores originais e registra confirmação por CNPJ e competência.
- Recalcula DAS no escopo homologado (Anexos I e III sem retenção/segregação especial); receita zero gera somente recibo. Casos não homologados aceitam edição, mas não envio automático.
- Bridge recebe a receita aprovada e mantém validações de identidade, tributo, total, transmissão e documentos; edição não libera reenvio sem confirmação.
- Restaurar original revoga a aprovação; uma nova importação exige nova revisão.

# v0.99-beta.14 · Bridge 0.15.0

- Comércio com faturamento manual no Domínio por opção no cadastro e aprovação por competência. Consulta ausente exige confirmação de que não houve notas.

- PGDAS-D com aviso sonoro opcional, salto seguro antes da reserva, navegação pela página inicial e retomada limitada. Folha preexistente preservada e auditada.
- Histórico de operações e limpeza compartilhada com o Desktop. Exportação local em JSON e conferência dos PDFs na superpasta ao concluir o lote ou sob demanda.
- Leitura de recibos tolera espaços extras no título extraído do PDF.

# v0.99-beta.13

- Bridge 0.14.2 · Geração de DAS após recibo validado quando a tela omite o período. Confere perfil, resumo, saldo e principal. Somente baixar PDFs pode recuperar a guia diretamente da tela de geração sem retransmitir. O pop-up formata o valor em reais e detalha divergências.

# v0.99-beta.12

- Bridge 0.14.1 · ICMS e ISS fixos ficam vazios antes de calcular. Na entrada do PGDAS-D, o Bridge avisa sobre a verificação humana e acompanha a liberação de Prosseguir após confirmação manual.

# v0.99-beta.11

- FEAT-008 · Conferência de DAS classifica como Disponível a empresa com receita e DAS zerados no SN e ausência de movimento confirmada na importação. O PGDAS-D permite envio individual ou em lote e requer apenas o recibo validado. Bridge 0.14.0, monitor, fechamento, recuperação e exportação de documentos dispensam a guia nesse caso.

# v0.99-beta.10

- FEAT-007: tela EFD-Reinf para lote de R-2099 sem movimento de todas as empresas cadastradas, com um certificado de procurador do perfil, `ideContri` da empresa cliente, progresso, recibo, erro por empresa e retomada de pendentes.
- R-1000 no lote: consulta oficial por empresa com cache `synced_at`; sem vigência confirmada a empresa fica Pendente R-1000, sem POST e sem envio automático de R-1000. Marcação explícita disponível.
- Fase 2: depois do envio de todas as empresas, a Bridge busca o PDF oficial no Totalizador do R-2099, confere o recibo e grava o arquivo com nome configurável. `pdf_ok` só com arquivo salvo e recibo conferido.
- RISK-011: heartbeat da trava do lote a cada empresa, reconferência pré-POST de `accepted`/`uncertain`/`processing` e aborto limpo se a trava for perdida. A reconferência reserva o item em `BEGIN IMMEDIATE` com o token do lote; o POST só ocorre se o token ainda for o dono. Lote zumbi não rebaixa `accepted`. Cache de consulta R-1000 expira em 30 minutos e rejeita timestamp futuro além de 2 minutos; marcação manual permanece. Fase 2 usa timeout de 150 s, polling e `pdf_erro` com `relatório indisponível`. Retomar PDFs roda em worker. `r2099_send_mode=web` fica reservado e responde `não implementado`.
- Etapas `send`/`pdf`/`dctfweb` por empresa e competência; DCTFWeb não entra nesta entrega.
- Produção permanece bloqueada por padrão. A aba EFD-Reinf só libera Produção por ação explícita, com confirmação digitada; a liberação não persiste ao reabrir o app.
- Bridge 0.13.0: a extensão passa a capturar o PDF oficial da EFD-Reinf. O protocolo permanece 12 porque as ações `reinf-pdf-*` são aditivas e o Desktop antigo as ignora. Bridge anterior a 0.13.0 deixa a fase 2 em `pdf_pendente` e a UI pede a atualização.
- Item `processing` de lote morto vira `uncertain`, consulta o fechamento oficial e só então aceita com recibo válido ou libera reenvio se a consulta comprovar inexistência. `reinf-pdf-result` só aceita PDF dentro do staging. A aba EFD-Reinf mostra recibo, protocolo, PDF e motivo, com botão para abrir a pasta.
- O fechamento do Desktop usa a espera cancelável do RISK-012. O lote Reinf em andamento continua bloqueando o fechamento. O backup confere as tabelas novas da EFD-Reinf. `failed` inconclusivo vira `uncertain` e é consultado antes de qualquer POST. O Desktop revalida o `pdf_path` do staging.
- RISK-012: o backup grava primeiro numa pasta temporária no mesmo diretório do destino, faz flush/fsync, verifica a integridade e só então publica com `os.replace`. Falha ou cancelamento remove o temporário e não deixa cópia final parcial. Ao fechar, o primeiro aviso já oferece Aguardar ou Cancelar backup. A mensagem de arquivo parcial só afirma ausência depois de join e da remoção confirmada do temporário. Na inicialização, temporários órfãos com mais de 1 h são removidos.
- RISK-010: o primeiro acesso concorrente a `monitor.sqlite3` espera o bloqueio (`busy_timeout` de 10 s), inicializa o esquema sob `BEGIN IMMEDIATE` e repete de forma limitada se o banco ainda estiver ocupado. Evita `database is locked` na criação simultânea das tabelas.
- RISK-010: a espera total de `connect`/`initialize` fica limitada a 10 s. O polling da UI usa teto de 2 s e pula o ciclo se o banco continuar ocupado.
- RISK-010: o Dependency audit ignora explicitamente GHSA-rr9w-vmjp-9cg9 (pillow 13.0.0, sem 13.1.0 publicada, ImageMath não usado) e GHSA-26xg-pprf-xrpv (zeep 4.3.3, WS-Security não usado). Detalhes em KNOWN_ISSUES.md.
- RISK-010: pin `pypdf>=7.2.0,<8` corrige GHSA-vxwm-8m4v-3m2w / CVE-2026-150312. Os ignores de pillow e zeep permanecem. KI-007 sai das pendências.
- RISK-010: se a reclassificação da Conferência de DAS encontra o monitor ocupado, a tabela e `last_notes` permanecem como estavam para nova tentativa no próximo ciclo.

# v0.99-beta.9

- RISK-008: o retorno oficial do lote passa a ler o recibo em `infoRecEv/nrRecArqBase` (R-9001/evtTotal) e trata `cdRetorno=0` como sucesso. A consulta do protocolo promove `processing`/`sent` a `accepted` sem novo POST e grava o recibo e a vigência do R-1000.
- RISK-009: `accepted` só ocorre com `cdRetorno=0` e `nrRecArqBase` válido. Sucesso sem recibo, código ausente ou código desconhecido ficam `uncertain`, sem gravar `r1000_periodos` e sem liberar o R-2099.
- FEAT-006b: gera e envia o R-1000 de inclusão pelo mesmo motor da EFD-Reinf, com XSD oficial, XMLDSig, configuração explícita do contribuinte e idempotência por contribuinte + `iniValid`. O R-2099 só é enviado depois de R-1000 vigente confirmado no registro local ou na consulta oficial `GET /consulta/reciboevento/R1000/{tpInsc}/{nrInsc}` com HTTP 200 e `cdRetorno=1`. A consulta de lote usa backoff configurável. Descrição de ocorrência fica limitada e sem `<`/`>`. Id legado em `prepared` vira `superseded` sem bloquear o envio seguinte; Id legado após possível POST bloqueia novo envio. A recuperação do R-1000 preserva `iniValid`/`fimValid` gravados antes do POST.
- RISK-006: o Id do evento EFD-Reinf passa a usar a raiz de 8 caracteres do CNPJ completada com zeros até 14 posições (REGRA_VALIDA_ID_EVENTO). CPF continua com os 11 dígitos completados à direita. O retorno de rejeição persiste código e descrição de cada ocorrência (ex.: MS1010) no campo `error` já existente, sem gravar XML fiscal.
- FEAT-006: envio do R-2099 sem movimento e consulta de lote da EFD-Reinf pela API REST oficial, com XMLDSig, validação XSD (CNPJ alfanumérico), mTLS do A1, registro SQLite transacional e recuperação por consulta após queda no POST. Produção permanece bloqueada por padrão. Sem UI e sem chamada real à Receita nesta entrega.
- FEAT-006 (auditoria): falhas de rede no POST/GET viram estado incerto sem abortar as demais pendências; Produção só abre com `allow_production is True`; `wrap_lote` usa o parser XML endurecido; consulta 404/`cd=9` preserva a descrição no campo `error` sem mudar o status.
- LOTE-01: a grade do lote de consulta NFS-e é restaurada ao reabrir o Desktop, sem duplicar linhas nem totais. Consultas parciais, com erro ou pendentes não aparecem como zero.

# v0.99-beta.8

- FEAT-004: cronômetro de transmissão na aba PGDAS-D. Inicia em `00:00` no envio, usa relógio monotônico e para somente depois do último PDF da última empresa, inclusive em cancelamento, falha ou fechamento da janela.
- RISK-004: a restauração de backups SAT, do monitor e do histórico assistido aceita esquemas anteriores. Colunas acrescentadas depois da cópia (`synced_at`, `company`, `shares`) ficam nulas ou no padrão do esquema atual. Cache SAT restaurado sem `synced_at` permanece incompleto até nova sincronização (RISK-002).

# v0.99-beta.7

- FEAT-002: debounce e cache em memória na leitura de validade do certificado A1; a UI deixa de descriptografar PKCS12 e consultar o keyring a cada tecla nas Configurações.
- FEAT-003: consulta SAT-SC em lote por competência, com mês anterior como padrão, cache local por empresa e cruzamento desse cache na Conferência de DAS do Comércio (Anexo I). Cache ausente ou incompleto não é tratado como receita zero confirmada. Serviços (Anexo III) permanece no cruzamento de NFS-e.
- RISK-002 / RISK-003: o cache SAT-SC só é tratado como completo após sincronização 118 sem truncamento posterior ao fechamento da competência + 24h; o limite de páginas persiste status incompleto; a consulta SAT fica bloqueada enquanto a Conferência de DAS está em andamento.

# v0.99-beta.6

- FEAT-001: aviso antecipado de vencimento do certificado A1 por perfil de procurador (`CCP` e `WILSON`), com validade lida só em memória e erros distintos para certificado expirado, senha incorreta e PFX inválido.

# v0.99-beta.5

- Publicação com instalador e SHA-256 a partir da branch completa.
- Documentação permanente inicial (AGENTS, PROJECT_STATUS, RELEASE_PROCESS).
- Fonte: 5bd9a331653a26ffe605e788e080af315618943a


# v0.99-beta.4 • Bridge 0.12.0

- Bloqueia resumo com subtotal ambíguo e guia sem competência. Exige o Desktop ativo para transmitir e preserva a reserva depois de uma interrupção.
- Confirma o encerramento no Desktop, conserva a etapa ao pausar e sincroniza o resultado antes da conclusão. Confira o e-CAC antes de refazer uma tentativa incerta.
- Valida o conteúdo arquivado, reconcilia a recuperação de PDFs com a tentativa e alerta sobre diferenças de composição da guia. A conferência prévia continua pelo total.
- Usa uma conexão por PDF e limita as anotações às empresas exibidas. O monitor agrupa tentativas por empresa e competência. O histórico anterior está nos detalhes.
- A captura de documentos fora de envios é opcional em Configurações. O instalador registra a extensão oficial.
- Abra o Bridge e confira a versão 0.12.0 antes de iniciar um envio. Se necessário, recarregue a extensão em chrome://extensions. Homologação com dados simulados, sem transmissão real.

# Histórico de versões

## v0.99 Beta 3 — Desktop e Bridge 0.11.0 (v0.99-beta.3)

- Mantém Luna Blue e Retro Black nas configurações. O botão de sol e lua troca o tema. Preferências anteriores de Claro e Escuro migram para os respectivos temas XP.
- Padroniza as barras verdes de 18 px, os botões e a seleção de várias empresas com Ctrl ou Shift.
- Realça as divergências em vermelho no Luna Blue e conserva a paleta de linhas do Retro Black.
- Ctrl + Tab e Ctrl + Shift + Tab percorrem os módulos. No monitor do Bridge, Alt + ↓ e Alt + ↑ também funcionam quando o Chrome reserva o atalho.
- Atualiza o monitor e o pop-up do Bridge. A seleção no monitor permite somar o DAS dos registros visíveis. Os detalhes e as etiquetas continuam individuais.

## v0.99 Beta 2 — Temas Windows XP (v0.99-beta.2)

- Disponibiliza Windows XP – Retro Black e Luna Blue em Configurações → Aparência.
- Preserva os temas Claro e Escuro e os dados durante a troca de aparência.
- Corrige a atualização tardia do histórico ao navegar para o Fechamento mensal.

## v0.99 RC1 — Homologação (v0.99-beta.1)

- [Windows XP – Retro Black e Luna Blue](docs/temas-xp.md) em Aparência, com categorias recolhíveis, atalhos, console e barra de progresso segmentada. Claro e Escuro continuam disponíveis.
- [Central de homologação](docs/homologacao-099.md) com 11 verificações isoladas, tempos, evidências, relatório TXT e roteiro de aceite no escritório.
- Correção na fila de consultas para rejeitar conclusões repetidas e empresas externas antes de gravar.
- Encerramento da sincronização e do avanço agendado do lote ao fechar a janela.
- Testes adicionais da Bridge e do instalador no Windows, incluindo instalação limpa, desinstalação, migração da v0.42-beta.1 e reinício.

## v0.42-beta.1 — Segurança, desempenho e estabilidade

- Validação reforçada do instalador, conferência da cópia de segurança diária e gravação mais segura do cadastro e das configurações.
- Pesquisa e seleção de documentos em históricos extensos, consulta direta da Bridge e leitura da fila sem reserva de escrita.
- [Detalhes, limites e testes](docs/seguranca-042.md).

## v0.38-beta.1 — Recuperação de lotes, backups e simulação

- Consulta em lote de NFS-e com retomada das pendências após reinício. Visualização da fila do PGDAS-D por empresa.
- Backups diários e manuais, verificação de integridade e recuperação por componente.
- Simulador local com dados fictícios ou totais sem identificação, divergência e falhas de gravação simuladas.
- Consulte o [guia de recuperação](docs/recuperacao.md).

## v0.37-beta.1 — Fechamento mensal e retomada de lote

- Nova [Central de fechamento mensal](docs/fechamento.md) com filtros, conferência de arquivos e exportação CSV.
- Prévia de receitas para 2027. O cálculo do DAS e a transmissão continuam bloqueados nesse exercício. Nenhuma alíquota alterada.
- Fila local persistente e retomada com confirmação apenas para empresas ainda não iniciadas.
- Simulação separada com dados fictícios e PDFs temporários, sem acesso ao portal.
- Cancela a verificação inicial de atualizações ao fechar a janela, evitando acesso a controles já destruídos.

## v0.36-beta.10 — Estatísticas fiscais

- Adiciona o painel Estatísticas com filtros por competência, empresa e situação, evolução de seis meses e ranking por indicador.
- Mostra receita SN, DAS proposto, diferenças, notas emitidas, cancelamentos, ISS retido e registros de PDFs por empresa.
- Guarda resumos locais de novas conferências e consultas completas de produção. Meses sem dados ficam em branco no gráfico. A variação percentual exige o mesmo conjunto de empresas e uma base anterior positiva.
- Veja [o guia e as telas com dados fictícios](docs/estatisticas.md).

## v0.36-beta.9 — Estabilidade e Confiabilidade

- Bridge 0.10.1. A conclusão exige recibo e guia arquivados. Recuperações ambíguas exigem revisão.
- Mantém a reserva de envio ao cancelar uma repetição. Melhora a validação do relatório SN, origem das consultas, fila de PDFs e histórico.
- Confere a partilha na quinta faixa do Anexo III com ISS limitado. Diferenças exigem análise contábil, sem alterar a proposta exibida.
- Preserva seleção na Conferência de DAS e reduz as alocações no relatório de NFS-e.
- Verifica o instalador com SHA-256 no Windows sem depender do comando Get-FileHash no lançador. Se a versão anterior não iniciar a atualização, execute o instalador oficial desta beta manualmente.
- Apenas para homologação. O modo de testes do produto não impede transmissões reais. Ver AUDITORIA.md.


## 0.24 — beta
- Linear Slate global, contraste monetário, seleção de linhas suave e progresso arredondado.
- Mantém tema escuro e preferências locais.

## 0.23 — beta
- Valores monetários copiáveis e progresso segmentado.


## 0.22 — beta (em validação)
- Build Windows no GitHub Actions e instalador EXE independente de Python.
- Verificação de atualizações estáveis no GitHub Releases pelo aplicativo.
- Download do instalador após confirmação; conferência de SHA-256.
- Execução do instalador somente com confirmação e sem consulta fiscal em andamento.
- Testes automatizados de integridade e controles de versão.
- Distribuição de versões beta em repositório público separado.

## 0.21 — referência estável anterior
- Consulta cadastral com BrasilAPI e CNPJ.ws, cache local e diagnóstico.
- Consulta individual e em lote com download XML e identificação de empresas sem notas.
