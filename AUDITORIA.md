# Auditoria técnica do CCP Fiscal Desktop e da Bridge

**19 e 20 de dezembro de 2026 · Recomendação de manter em homologação**

**Resultado final** — 22 grupos de achados tratados, incluindo uma mitigação fiscal que exige homologação. Os 111 testes Python e JavaScript passaram. As versões de teste mantêm os identificadores v0.36-beta.8 do Desktop e 0.10.0 da Bridge.

O risco mais grave foi a liberação indevida de uma competência para reenvio depois de cancelar uma repetição. A correção preserva a reserva anterior. A reinstalação também falhou no laboratório e passou após a correção do verificador de integridade. Os dois pontos que mais exigem homologação são a migração a partir de uma versão antiga e a partilha do ISS no caso A09.

A revisão gerou duas branches de trabalho com o nome `develop/auditoria-036b8`. Nenhuma alteração foi incorporada às branches de origem. Não houve criação de tag, atualização de release, publicação de instalador ou alteração de versão. Os artefatos de teste do Actions não devem ser distribuídos como nova versão.

## Escopo e evidências

| Repositório | Base verificada | Revisão de código avaliada |
|---|---|---|
| [Desktop e Bridge](https://github.com/gabrielmoreno12/ccp-fiscal-desktop/tree/develop/auditoria-036b8) | `develop/pgdas-bridge` em `264a6a786ced23f869befd20112ac5d7c990a049` | `37a7655d46da0a641bfc24b71e13c7a7b2d0f2ce` |
| [Releases](https://github.com/gabrielmoreno12/ccp-fiscal-releases/tree/develop/auditoria-036b8) | `main` em `a515d507bcc7633cb6627bc674032c7c82a2e78a` | `8a193ff8c5dad3d93e2d7e5318262961c726ac03` |

As bases continham **102 arquivos versionados**, 87 no Desktop com a extensão e 15 em releases. A conferência de inventário e conteúdo cobriu os dois recortes de código, inclusive arquivos de configuração, testes, ícone, documentação, scripts, fluxos e sete pacotes ZIP. A revisão manual concentrou-se nos caminhos que calculam, autorizam operações, gravam arquivos ou atualizam o aplicativo. Os testes dinâmicos cobrem os cenários descritos abaixo. Não se examinou cada commit antigo nem cada executável anexado às releases.

Usei perfis temporários, valores e identificadores sintéticos, simulações locais de páginas do portal e respostas controladas. Nenhum certificado de cliente foi usado. Não houve autenticação no e-CAC, envio de declaração, retificação, pagamento ou acesso às pastas do escritório. O modo de testes do produto pode liberar uma repetição real. Os testes desta auditoria usaram um portal simulado.

## Resultado por gravidade

A gravidade considera o dano potencial antes da correção. Um risco reproduzido no laboratório não demonstra que houve perda ou envio indevido no escritório.

| Grau | Quantidade | Critério |
|---|---:|---|
| Crítico | 1 | Possibilidade de liberar um reenvio fiscal sem a confirmação esperada |
| Alto | 10 | Decisão fiscal com evidência insuficiente, integridade de arquivos e distribuição |
| Médio | 9 | Perda de estado, interrupção, diagnóstico incorreto, instalação e desempenho |
| Baixo | 2 | Cobertura de testes e documentação de operação |
| **Total** | **22** | **Grupos de achados com correção ou mitigação** |

### Crítico

**C01 · Repetição cancelada reabria a competência.** Ao reservar uma tentativa, confirmar repetição em modo de teste e cancelar antes da segunda reserva, a cópia histórica deixava de participar da verificação. O teste na base permitiu nova elegibilidade em produção. Agora `bridge_job.eligible` considera também o histórico do mesmo CNPJ e período. O reenvio explícito mantém sua confirmação individual. O teste repetido bloqueou a mesma competência e liberou outra. A reserva concorrente foi exercitada com 24 tentativas e oito trabalhadores, com uma única aceitação.

### Altos

| ID | Falha e consequência | Tratamento e verificação |
|---|---|---|
| A01 | A conferência reutilizava resultados pelo CNPJ e mês, inclusive de testes. Uma consulta com notas a conferir podia sustentar uma comparação incompleta. | `core.py`, `safety.py` e `app.py` registram ambiente e momento da consulta. A conferência exige produção, período, empresa, completude e ausência de notas a conferir. O resultado de produção mais recente tem prioridade. Testes com ambiente restrito, origem ausente, período trocado e consulta parcial. |
| A02 | Relatórios SN com dois CNPJs, períodos ou totais incompatíveis podiam usar a primeira ocorrência. Uma segunda linha de partilha era ignorada e um montante com pontos malformados era aceito. | `das_report.py` rejeita campos conflitantes, partilhas ambíguas e agrupamento inválido. Dez verificações negativas nas duas modalidades do teste de fator R falhavam na base e passaram com a correção. Cabeçalhos idênticos podem se repetir. |
| A03 | A busca textual de E2220 aceitava o código dentro de descrições ou junto de outros erros. Valores negativos ou não finitos podiam entrar no relatório. | `core.py` valida a estrutura e os códigos, rejeita respostas de erro com documentos e lotes malformados. `report.py` recusa valores inválidos. Casos com código parcial, erro misto, redirecionamento, NaN e valor negativo. |
| A04 | A etapa de conclusão aceitava sucesso sem PDFs. O Desktop podia indicar conclusão com arquivos ausentes e a fila podia avançar. | A Bridge consulta o registro SQLite por pacote, empresa, competência e DAS. A conclusão e o avanço revalidam a existência dos dois arquivos. O lote também compara a impressão digital do relatório aprovado. Casos com arquivos ausentes, pacote, empresa, valor e mês diferentes. O teste na base aceitou conclusão sem PDFs e a branch a recusou. |
| A05 | Um novo download ou cancelamento podia modificar o arquivo já enfileirado. A limpeza periódica alcançava downloads antigos sem rastreamento do pacote. A fila podia ser retirada antes do registro local. | `native_host.py`, `background.js`, `app.py` e `bridge_archive.py` isolam as capturas, persistem o registro antes de retirar a entrada e limitam a limpeza a cópias correspondentes. O sistema compara conteúdo e evita apagar o próprio arquivo final. Foram testados reenvio de blocos, abortos, cópias diferentes e preservação da pasta definitiva. |
| A06 | O atualizador recalculava o hash de referência a partir do arquivo local depois da confirmação. Uma troca enquanto a pergunta estava aberta podia passar. | O SHA-256 verificado no download acompanha o caminho e a versão na fila. O lançador e o PowerShell conferem o arquivo contra o mesmo valor. Com um instalador fictício trocado, a base agendava a execução e a correção bloqueou a chamada simulada. |
| A07 | No repositório de releases, alterações no fluxo em main podiam publicar uma versão e substituir os anexos de uma tag existente. | Na branch de releases, a execução exige acionamento manual, SHA completo, correspondência de tag com o aplicativo e o instalador e uma release inédita. O comando de substituição foi removido. Foram conferidos o YAML e seus comandos sem disparar publicação. A mudança só valerá depois da integração autorizada. |
| A08 | O ensaio real no Windows interrompeu o atualizador após a saída do processo antigo. O PowerShell filho não encontrou Get-FileHash. Não houve confirmação da reabertura em 170 segundos. | `update_runner.py` calcula o SHA-256 pelo .NET e mantém o arquivo aberto somente para leitura até o instalador terminar. A falha foi registrada na [execução inicial da reinstalação](https://github.com/gabrielmoreno12/ccp-fiscal-desktop/actions/runs/50562295563). Esse erro aconteceu antes do instalador e não explica, por si só, um código de saída 5 do instalador. |
| A09 | A distribuição proporcional da quinta faixa no Anexo III podia produzir centavos diferentes da tabela expressa na LC 123, mesmo com o ISS limitado a 5%. | **Mitigação** em `das_tax.py` e `bridge_job.py`. Uma contraprova por tributo impede envio automático em caso de desacordo, inclusive em modo de teste. A proposta exibida foi mantida. A escolha de uma fórmula definitiva requer validação fiscal. Teste positivo, teste divergente e quatro casos de RBT12 inválida ou fora do escopo. |
| A10 | A recuperação ignorava arquivos REV. Com dois recibos compatíveis e números de apuração distintos, o programa escolheu o primeiro sem verificar a ambiguidade. Além disso, duas gravações independentes podiam deixar o par pela metade. | `bridge_archive.py` valida o conteúdo dos candidatos, exige uma única correspondência por tipo, rejeita vínculo com reserva incompatível e mantém o caso ambíguo para conferência. Não associa recibo e guia por data ou sufixo. `bridge_monitor.py` registra o par recuperado na mesma transação. Um teste manteve o banco vazio com dois recibos possíveis, outro recuperou apenas a revisão compatível. A falha simulada no segundo INSERT desfez também o primeiro. |

### Médios

| ID | Falha e consequência | Tratamento e verificação |
|---|---|---|
| M01 | Uma consulta SAT adiada pelo intervalo de espera reaproveitava o código 118 de uma consulta anterior e habilitava a exportação como se tivesse sido renovada. | `sat.py` diferencia sincronização efetiva e cache, inclusive no limite de 200 páginas. Teste com resposta anterior 118 e próxima consulta futura, sem acesso de rede. |
| M02 | A migração de SQLite podia disputar a criação da coluna de empresa. Uma atualização apenas de situação podia restaurar uma etiqueta antiga. | `bridge_monitor.py` repete a verificação sob transação de escrita e usa atualização atômica da situação. Testes de primeiro acesso simultâneo, 24 gravações e preservação de etiqueta. |
| M03 | A consulta das 400 últimas linhas podia separar os documentos do mesmo pacote. | O limite passou a incidir sobre pacotes e a consulta traz os respectivos documentos juntos. Um conjunto com 401 pacotes confirmou que a guia recente e o recibo antigo do mesmo pacote aparecem juntos. |
| M04 | Falhas de gravação podiam deixar temporários ou PDFs parciais. JSON nulo e pacotes incompletos podiam interromper a consulta de estado. | Limpeza de temporários no bloco final, descarte de gravação parcial criada pela operação e validação de arquivos de estado. Testes com substituição interrompida, JSON truncado e expiração inválida. |
| M05 | Reclassificar empresas repetia ordenação, filtragem, leitura de etiquetas e ajuste de colunas a cada linha e perdia a seleção. | `app.py` atualiza a tabela uma vez ao reconstruí-la, consolida eventos de geometria e restaura as linhas visíveis por CNPJ e período. A pesquisa de linhas do lote e a deduplicação passaram a usar índices. O teste do Qt confere a empresa antes e depois de reordenar e reclassificar. |
| M06 | A consulta de NFS-e montava texto detalhado por nota sem devolvê-lo. Isso consumia memória e CPU. | `report.py` passou a construir apenas o resultado utilizado. A comparação com 20 mil notas conservou os totais e as classificações. Medições abaixo. |
| M07 | Cancelar a conferência podia registrar uma falha de consulta. O aplicativo podia fechar durante a gravação ou ao conferir PDFs. | A exceção de cancelamento volta ao controlador. O fechamento protege conferência e gravação. O atualizador considera a fila em processamento. O esvaziamento da fila de conferência foi limitado a 25 mensagens por ciclo. Cobertura parcial, sem teste de desligamento forçado do Windows. |
| M08 | O caminho antigo via INSTALAR.bat copiava somente parte dos módulos e não preparava a Bridge. | `instalar.ps1` compila na árvore completa, inclui o ícone, prepara a extensão e registra o receptor. A seleção local usa Python 3.11 a 3.13 para suportar o cálculo de hash em fluxo. Esse caminho de desenvolvimento é distinto do instalador oficial. |
| M09 | O build não exercitava a instalação e a reabertura. Um pacote compilado podia ser aceito sem verificar a janela. | Acrescentado ensaio de instalação e reinstalação em máquina virtual descartável do GitHub com verificação de host, arquivos de extensão, marcador local, janela e versão. O registro de execução abaixo especifica o resultado. |

### Baixos

| ID | Achado | Tratamento |
|---|---|---|
| B01 | O teste de diagnóstico procurava um comentário que já havia sido removido de monitor.js. A etapa de Windows não executava os testes JavaScript. | O teste carrega diagnostic.js. A verificação inclui exportação sem dados privados e ausência de cliques no diagnóstico. Os fluxos de validação foram ampliados. |
| B02 | As instruções mencionavam versões antigas e contradiziam o canal Beta. Quatro ZIPs não tinham hash auxiliar. | Atualizadas as instruções e acrescentados hashes para 0.9.1 a 0.9.4. Os novos hashes representam os arquivos do Git auditado, sem comprovar sua autenticidade histórica. |

## Evidências de teste

### Comparação com a base e simulações fora do portal

| Cenário com dados fictícios | Resultado observado |
|---|---|
| Repetição cancelada, conclusão sem arquivos, instalador trocado enquanto a confirmação estava aberta | Reproduzidos em separado nos dois recortes. A base permitiu as três operações. As correções bloquearam as três. O lançamento do instalador adulterado foi simulado, sem executar o arquivo. |
| Consultas de NFS-e | Testes da classificação por situação, rejeição de campos inválidos, origem da consulta e validação do retorno sem documentos. A indisponibilidade da consulta não equivale a faturamento zero. |
| Importação de PDF de SN | PDF sintético com DAS de 60,00 lido corretamente. Cabeçalhos e valores em conflito levaram a revisão. Os ensaios com PDFs gerados em laboratório são complementares aos testes permanentes com texto. |
| PGDAS-D e armazenamento | Recibo de receita 8.400,00 antes da guia de principal 504,00 com acréscimos de 6,00. Cópias idênticas reutilizaram o destino, competência errada foi recusada e a recuperação encontrou dois documentos na pasta com acento. |
| Concorrência e falhas de disco | Uma reserva em 24 tentativas para a mesma chave. Exercitados início concorrente do banco, preservação de etiquetas, aborto de captura, arquivos incompletos e substituição interrompida. |
| Lotes e interface | Seleção após reclassificação e ordenação, cores, navegação e temas. O Qt foi exercitado no Windows. O monitor e o pop-up abriram no Chrome local com mensagens nativas simuladas. |
| Distribuição | Análise de sintaxe, conferência dos arquivos empacotados, identificação da extensão pelo manifesto, ícone com sete tamanhos, referências de HTML e integridade dos pacotes históricos. Nenhum pacote histórico foi executado como aplicativo. |

### Conferência fiscal e limites de validade

Mantidos os parâmetros de cálculo da versão 2026.1. Conferi as faixas e os parâmetros implementados dos Anexos I e III com a [LC 123/2006](https://planalto.gov.br/ccivil_03/leis/lcp/lcp123.htm) e o [Anexo III da Receita Federal](https://normas.receita.fazenda.gov.br/sijut2consulta/anexoOutros.action?idArquivoBinario=48432#page=1). Para o retorno E2220, consultei o [manual da API do ADN](https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/documentacao-atual/manual-contribuintes-api-adn-snnfse-v1-1-20261103.pdf). As correções protegem a entrada e a decisão de avançar. Não ampliam o conjunto de atividades autorizado para transmissão.

- O Anexo III foi testado um centavo abaixo, exatamente no limite e um centavo acima de 180 mil, 360 mil, 720 mil e 1,8 milhão de RBT12. Em 3,6 milhões, o teste verificou ISS de 500,00 para receita de 10 mil. Em 3.600.000,01 sem confirmação de ISS fora do DAS, o cálculo foi bloqueado.
- A suíte cobre também receita zero, arredondamento por tributo, retenções, comércio, substituição tributária, tributação monofásica, limite de 4,8 milhões e rejeição de competência de 2027. O cálculo de comércio está limitado às cinco primeiras faixas implementadas. Casos de sublimite, início de atividade e segregações especiais exigem validação contábil específica.
- Antes de distribuir, conferir em exemplos independentes do escritório o rateio do excedente de ISS na quinta faixa, os centavos por tributo e o enquadramento. Nenhum resultado foi certificado pelo portal. A igualdade entre o total e a soma das parcelas é um teste de consistência interna, insuficiente para validar sozinha a legislação.

#### Exemplo reproduzível de A09

Para RBT12 de 3.600.000,00, faturamento de 10.000,00 sem retenção e alíquota efetiva de 17,51%, a rotina original normaliza os percentuais federais a partir de 66,5%. A contraprova aplica os pesos impressos na nota da quinta faixa da LC 123 à parcela federal, com arredondamento por tributo. O anexo divulgado pela Receita também descreve a redistribuição do excedente. A conferência precisa considerar essa diferença de formulação.

| Método | IRPJ | CSLL | Cofins | PIS | CPP | ISS | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| Proposta do Desktop | 75,25 | 65,84 | 241,17 | 52,30 | 816,44 | 500,00 | 1.751,00 |
| Contraprova pela tabela da LC 123 | 75,31 | 65,80 | 241,19 | 52,29 | 816,40 | 500,00 | 1.750,99 |

O primeiro valor continua visível e o segundo serve para indicar revisão. Em outro exemplo, com faturamento de 123.456,00, o total coincidiu em 21.617,14, embora a partilha fosse diferente. Por isso o teste compara todas as parcelas. A mudança não habilita nova atividade nem realiza transmissão.

### Desempenho e memória

Executei três rodadas locais por revisão com 20.000 notas sintéticas de 10,00, sendo 4.000 canceladas. O cronômetro incluiu a coleta de lixo após descartar a resposta. A medição de alocações Python começou depois de construir as entradas. Os dois códigos devolveram 20.000 linhas, 4.000 cancelamentos e 160.000,00 de faturamento normal.

| Medida de construção do relatório | Base | Branch |
|---|---:|---:|
| Tempos em segundos | 0,537 / 0,502 / 0,526 | 0,298 / 0,249 / 0,223 |
| Mediana em segundos | 0,526 | 0,249 |
| Pico observado pelo tracemalloc | 17.899.387 bytes | 9.902.415 bytes |

O pico de alocações dessa etapa caiu cerca de 45%. Nas três rodadas corrigidas a memória rastreada após coleta ficou abaixo de 2 KB. A medição não abrange o consumo do processo inteiro, alocações nativas do Qt e a navegação longa. Não concluo que todo o aplicativo está livre de vazamentos.

Em outro ensaio local no Linux, usei um banco descartável com 5.000 pacotes, dois registros por pacote e um arquivo sintético compartilhado. Depois do aquecimento, 100 leituras do monitor retornaram os 400 pares previstos. A cada 25 leituras havia quatro descritores abertos no processo. O pico rastreado foi 779.800 bytes e o saldo após coleta se estabilizou em 176 bytes nas últimas três amostras. O ensaio mede leitura do banco e agrupamento, sem a renderização do Chrome.

### Validação de concorrência e revisões

Repeti em laboratório 25 vezes cada um dos três testes de reserva concorrente, primeiro acesso concorrente e reversão de gravação de um par. As 75 execuções passaram. Isso exercitou 600 pedidos de reserva em 25 perfis isolados, com um único aceite por perfil. Essas repetições não aumentam a contagem de testes distintos.

A recuperação foi repetida também com PDFs sintéticos legíveis, além dos testes unitários com extração simulada. Dois números de apuração compatíveis impediram a escolha automática. Com o recibo original divergente, a revisão 01 compatível foi recuperada. Os PDFs antigos foram preservados.

### Execuções de referência no GitHub

| Verificação | Evidência |
|---|---|
| [Falha descoberta pelo novo teste](https://github.com/gabrielmoreno12/ccp-fiscal-desktop/actions/runs/50562295563) | 93 testes Python e 15 JavaScript concluídos. A reinstalação falhou no comando Get-FileHash. O build foi corretamente rejeitado. |
| [Primeira reinstalação após correção](https://github.com/gabrielmoreno12/ccp-fiscal-desktop/actions/runs/50563038647) | 94 testes Python e 15 JavaScript passaram. Instalador retornou 0. A janela da v0.36-beta.8 e o sinal da versão foram confirmados dois segundos depois, na máquina virtual. |
| [Dependências da última revisão](https://github.com/gabrielmoreno12/ccp-fiscal-desktop/actions/runs/50587595635) | O pip-audit não encontrou vulnerabilidades conhecidas nos pacotes Python resolvidos. Esse resultado não cobre componentes do Windows, todas as ferramentas de distribuição ou falhas sem aviso publicado. |
| [Validação final no Windows](https://github.com/gabrielmoreno12/ccp-fiscal-desktop/actions/runs/50587595627) | **96 testes Python e 15 JavaScript aprovados**. Monitor, pop-up no Chrome e atalhos verificados. Compilação, instalação e reinstalação aprovadas. Código de saída 0 e sinal da janela da v0.36-beta.8 dois segundos depois. |

No ensaio de armazenamento SAT do Windows, o banco recebeu 3.001 registros. O filtro do período trouxe os mesmos 1.501 documentos em cerca de 163 ms na primeira leitura e 3 ms na leitura indexada. A cópia de segurança preservou os 3.001 registros. As duas leituras ocorreram na mesma revisão.

A suíte recebeu **21 métodos Python novos**. São 18 em `tests/test_audit.py`, dois em `tests/test_integrity.py` e um em `tests/test_sat_status.py`. Foram ampliados os cenários de leitura do SN e de ordenação, seleção e rolagem no Qt. A cobertura JavaScript passou a rodar também no fluxo Windows. O caso de diagnóstico usa a implementação atual e verifica que o modo de observação não clica em controles.

Na interface, a simulação do Desktop percorreu as 12 telas, alternou os temas e verificou a visibilidade exclusiva da página selecionada e a cor de fundo. A comparação de seleção usa os identificadores da empresa após reordenação. A verificação do monitor no Chrome usou uma resposta local com documentos fictícios, controles de navegação, densidade e tema. Os testes não substituem inspeção de cada combinação de resolução e escala.

O instalador foi construído com PyInstaller e Inno Setup. O ensaio usa um caminho com espaços, verifica a chave de registro do receptor e a origem esperada da extensão, compara os arquivos da extensão instalada com os do código-fonte e preserva um arquivo de controle na pasta local. A aprovação do ensaio exige tanto o identificador de janela da aplicação quanto um sinal de inicialização com a versão esperada.

O inventário foi confrontado com os identificadores dos arquivos no Git. Os dois conjuntos de código da auditoria, antes deste relatório, contêm 89 e 19 arquivos. O comparativo com as bases indicou 29 e oito arquivos novos ou alterados, respectivamente. Foram verificados a sintaxe Python e JavaScript, o carregamento dos três arquivos YAML e os sete arquivos ZIP históricos. Os sete arquivos de verificação SHA-256 conferem, incluindo quatro gerados durante a revisão. O fluxo de publicação não foi executado.

**Comparações de código** — [Desktop e Bridge](https://github.com/gabrielmoreno12/ccp-fiscal-desktop/compare/264a6a786ced23f869befd20112ac5d7c990a049...37a7655d46da0a641bfc24b71e13c7a7b2d0f2ce) e [distribuição](https://github.com/gabrielmoreno12/ccp-fiscal-releases/compare/a515d507bcc7633cb6627bc674032c7c82a2e78a...8a193ff8c5dad3d93e2d7e5318262961c726ac03). O commit posterior contém exclusivamente este relatório.

## Como repetir a verificação

Em um Windows descartável com perfil de teste, sem certificado e fora de pastas sincronizadas, usar a revisão de código indicada no início. Os comandos abaixo reproduzem a parte automatizada do Desktop e da Bridge. O fluxo do Actions especifica Python 3.12, Node 22 e Chrome.

```powershell
python -m pip install -r requirements.txt "pyinstaller>=6,<7" "playwright>=1.50,<2"
python -m unittest discover -s tests -v
node --test tests/test_bridge_flow.js tests/test_bridge_diagnostic.js
python tests/slate_browser.py
powershell -NoProfile -File ./tests/test_shortcut_icons.ps1
```

O teste de instalação em `tests/installer_smoke.ps1` só aceita um ambiente descartável do GitHub sem diretório do aplicativo ou chave do receptor preexistentes. Para reproduzir essa etapa, usar o fluxo Windows build na branch técnica. O fluxo de publicação do outro repositório fica fora do teste. Os ensaios avulsos de carga e geração de PDFs não fazem parte do comando unittest.

## O que permanece em homologação

1. **Atualização entre versões.** O ensaio faz instalação e reinstalação da mesma compilação. Um processo Python curto representa o Desktop que sai. Faltam o salto de uma versão beta anterior, o receptor da Bridge em uso, o bloqueio por antivírus e a combinação de atalhos fixados, OneDrive e permissões da estação. A primeira migração pode exigir executar o instalador aprovado manualmente se o atualizador antigo falhar antes de abrir o instalador corrigido. Comparar update.log e setup.log antes de atribuir um erro 5 à mesma causa.
2. **Portal e downloads.** Os testes usam respostas simuladas. Não verificam mudanças no HTML ao vivo, expiração real de sessão, comportamento de todos os navegadores, políticas da empresa ou janelas de salvamento. Validar o caminho silencioso em perfil de homologação controlado. Com mais de uma revisão possível, conferir os PDFs manualmente, sem retransmitir. A validação de empresa, competência, receita, partilha e valores não prova o vínculo entre documentos que não expõem um identificador comum de declaração.
3. **Fiscal.** Homologar A09 com exemplos validados pela equipe contábil antes de escolher uma alteração de cálculo. O envio automático continua restrito ao piloto do Anexo III sem retenção. Revisar descrições ambíguas, inclusive frases que negam estorno ou devolução. Os testes não tornam a classificação de texto livre uma prova fiscal.
4. **Desempenho.** Executar uma jornada prolongada em Windows com várias importações, alternância de abas, pausas e retomadas. Medir memória total, temporários, descritores e tempo de resposta. Os resultados locais de Python não medem o consumo do navegador ou da interface nativa.
5. **Segurança e distribuição.** O hash protege a comparação com o arquivo de referência. Se ambos forem substituídos na origem, é necessária uma garantia independente, como assinatura de código. A análise de dependências cobre os pacotes resolvidos naquela execução. Planejar a atualização das ações de automação com aviso de descontinuação e revisar permissões dos IDs antigos de extensão mantidos pelo registro. Nenhuma credencial ou configuração de acesso do repositório foi alterada.
6. **Liberação.** As mudanças em releases só entram em vigor após integração. A branch principal ainda segue o comportamento anterior. Para evitar publicação involuntária, revisar o gatilho antes de integrar. Após autorização, gerar uma versão inédita e verificar também o pacote da extensão e a atualização em relação à versão anterior. O teste atual não comprova distribuição automática de uma versão nova da Bridge.

**Decisão sugerida** — manter as alterações nas branches de auditoria até a validação fiscal e de migração. Aguardar aprovação antes de integrar, criar tag, substituir anexos ou distribuir uma versão.

## Anexo de cobertura por diretório

A lista relaciona os 102 arquivos das revisões de partida. A identificação usa os caminhos de cada repositório. A conferência do inventário não mede a porcentagem de linhas executadas pelos testes.

### Desktop e Bridge

**.github/workflows (2)**

`dependency-audit.yml`, `windows.yml`.

**Raiz (38)**

`.gitignore`, `CHANGELOG.md`, `INSTALAR.bat`, `LEIA-ME.txt`, `README.md`, `SECURITY.md`, `annotations_ui.py`, `app.py`, `batch.py`, `bridge_archive.py`, `bridge_control.py`, `bridge_job.py`, `bridge_monitor.py`, `bridge_window.py`, `ccp.ico`, `certificate.py`, `company.py`, `core.py`, `credentials.py`, `das_report.py`, `das_scan.py`, `das_tax.py`, `instalar.ps1`, `pgdas_assisted.py`, `pgdas_browser.py`, `pgdas_documents.py`, `registry.py`, `report.py`, `requirements.txt`, `safety.py`, `sat.py`, `sat_export.py`, `sat_fiscal.py`, `sat_storage.py`, `slate_icons.py`, `slate_ui.py`, `update_runner.py`, `updater.py`.

**chrome-bridge (12)**

`background.js`, `build-host.ps1`, `check-update.js`, `diagnostic.js`, `manifest.json`, `monitor.css`, `monitor.html`, `monitor.js`, `native_host.py`, `popup.html`, `popup.js`, `register-host.ps1`.

**installer (2)**

`CCP.iss`, `update-shortcut-icons.ps1`.

**tests (33)**

`slate_browser.py`, `test_bridge_capture.py`, `test_bridge_control.py`, `test_bridge_diagnostic.js`, `test_bridge_flow.js`, `test_bridge_job.py`, `test_bridge_monitor.py`, `test_certificate.py`, `test_das_commerce.py`, `test_das_factor_r.py`, `test_das_pages.py`, `test_das_retained.py`, `test_das_scan.py`, `test_das_table.py`, `test_das_tax.py`, `test_integrity.py`, `test_monitor_documents.py`, `test_pgdas_assisted.py`, `test_pgdas_browser.py`, `test_pgdas_documents.py`, `test_profiles.py`, `test_registry.py`, `test_safety.py`, `test_sat_export.py`, `test_sat_sales.py`, `test_sat_status.py`, `test_sat_storage.py`, `test_shared_state.py`, `test_shortcut_icons.ps1`, `test_slate_row_colors.py`, `test_slate_ui.py`, `test_smoke.py`, `test_updater.py`.


### Releases

**.github/workflows (1)**

`publish.yml`.

**Raiz (3)**

`.gitignore`, `README.md`, `RELEASE_CHECKLIST.md`.

**bridge (11)**

`CCP_Bridge_0.8.5.sha256`, `CCP_Bridge_0.8.5.zip`, `CCP_Bridge_0.8.6.sha256`, `CCP_Bridge_0.8.6.zip`, `CCP_Bridge_0.9.0.sha256`, `CCP_Bridge_0.9.0.zip`, `CCP_Bridge_0.9.1.zip`, `CCP_Bridge_0.9.2.zip`, `CCP_Bridge_0.9.3.zip`, `CCP_Bridge_0.9.4.zip`, `README.md`.
