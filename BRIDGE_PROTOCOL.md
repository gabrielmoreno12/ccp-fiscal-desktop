# BRIDGE_PROTOCOL — Comunicação Desktop ↔ Bridge

## Arquitetura

Native Messaging do Chrome:

- Extensão Chrome (Manifest V3) ↔ Host nativo (processo Python) ↔ Desktop.
- Comunicação via stdio com mensagens JSON delimitadas por tamanho.

## Componentes

- `chrome-bridge/manifest.json` — manifesto da extensão
- `chrome-bridge/native_host.py` — host nativo
- `chrome-bridge/background.js`, `monitor.js` etc. — lógica da extensão
- Módulos `bridge_*.py` no Desktop — controle, jobs, monitoramento e janela

## Registro no Windows

O instalador deve registrar o host em:

- `HKEY_CURRENT_USER\Software\Google\Chrome\NativeMessagingHosts\<nome-do-host>`
  (ou HKLM, conforme escopo)

O manifesto JSON do host aponta para o executável e lista `allowed_origins` da extensão.

## Mensagens

Estrutura conceitual: JSON com tipo de comando, payload e identificadores de operação.

Comandos típicos incluem controle de jobs, monitoramento de status, transmissão assistida e diagnóstico.

## Handshake e compatibilidade

Recomendado (e prioritário implementar de forma robusta):

- Troca inicial de versões (Desktop, Bridge, protocolo).
- Verificação de versões mínimas suportadas.
- Em caso de incompatibilidade: bloquear operações fiscais e mostrar diagnóstico claro.

## Segurança

- Apenas origens autorizadas no manifesto.
- Sem exposição de credenciais nas mensagens.
- Timeout e recuperação de comunicação.
- Validação de respostas antes de alterar estados fiscais.

## Versionamento

Desktop e Bridge podem evoluir de forma semi-independente. Releases do Desktop podem exigir versão mínima do Bridge (ex.: Bridge 0.12.0 na v0.99-beta.4/5).

## Estado atual

A integração está funcional nas releases recentes. Handshake formal de compatibilidade e documentação detalhada de todos os comandos ainda estão em evolução.

FEAT-007 sobe a Bridge para **0.13.0**. O protocolo permanece **12**: as ações `reinf-pdf-capability`, `reinf-pdf-capability-poll`, `reinf-pdf-capability-result`, `reinf-pdf-poll`, `reinf-pdf-chunk` e `reinf-pdf-result` são aditivas; Desktop e Bridge 0.12.0 ignoram o que não conhecem, e o handshake PGDAS continua exigindo protocolo 12. A extensão navega o Totalizador, confere o recibo, captura o PDF oficial e envia os bytes em blocos. Antes da fase 2 o Desktop consulta a capability e a versão; Bridge < 0.13.0 ou sem resposta deixa `pdf_pendente` e a UI mostra `Atualize a Bridge para 0.13.0 para baixar os PDFs`. Relatório ausente vira `pdf_erro` com `relatório indisponível`.

## PGDAS-D sem movimento · Bridge 0.14.0

O protocolo 12 recebe o campo booleano `noMovement` em `pgdas-v2` e `documents-only`. Para o fluxo sem movimento, o Desktop exige conferência concluída para o mesmo CNPJ e PA, com receita, imposto e partilha zerados. Só uma consulta de produção completa pode confirmar ausência de notas normais. No Anexo I, o cache SAT-SC deve confirmar a ausência de vendas. O SN sem anexo usa a consulta NFS-e e verifica se há indícios de vendas no SAT-SC.

A extensão aceita esse modo apenas com receita e DAS iguais a `0.00`. Preenche mercado interno e externo com zero e segue ao resumo sem marcar atividades. A validação de matriz, PA, regime, receita e total e a reserva única continuam obrigatórias. Tela desconhecida ou resumo ausente não autoriza a transmissão.

O host só aceita o recibo para esse pacote. O Desktop confere CNPJ, período, receita e débito do PDF antes de registrar o arquivo e verificar sua integridade. O lote persistido identifica a modalidade pelo DAS canônico `0.00`, exclusivo desse fluxo. A retomada de documentos nunca transmite. Os demais envios continuam exigindo recibo e guia.

## Bridge 0.14.1 · Entrada e valores fixos do PGDAS-D

Na entrada, o estado não terminal `captcha` orienta a pessoa a confirmar “Sou humano”. O Bridge não interage com o desafio nem lê a resposta do hCaptcha. Só aciona Prosseguir após observar o botão passar de bloqueado para habilitado no mesmo documento, uma vez, sob o perfil confirmado. Se a transição não for visível, a pessoa também pode clicar em Prosseguir. A espera mantém o limite de validade do pacote e aceita pausa e cancelamento.

Em Valores Fixos, campos vazios ficam intocados. Zeros são removidos sem foco e sem blur. A fase `fixedCheck` relê os campos antes do cálculo. Valor não nulo ou máscara que repõe zeros bloqueia o avanço. A regra vale para ICMS e ISS, inclusive no envio sem movimento. Receita e folha continuam com suas regras próprias.

## Bridge 0.14.2 · Geração de DAS

A página de geração pode omitir a matriz e o período de apuração. A extensão verifica o perfil de procurador ativo no e-CAC e a confirmação do recibo pelo Desktop para o mesmo pacote. Quando falta o cabeçalho fiscal, exige as tabelas de resumo e saldo devedor com dois totais iguais ao principal e ao DAS esperado. CNPJ ou PA visível incompatível impede a geração. O vencimento e a validade do cálculo não definem o PA. O PDF continua sujeito à validação de CNPJ, competência e principal antes do arquivamento.

Para recuperar uma guia, abra Geração de DAS na empresa e competência corretas. Selecione a linha na Conferência de DAS e use **Somente baixar PDFs**. A recuperação reaproveita o recibo original somente se coincidem o registro da tentativa, o relatório, o CNPJ, o período, o valor, a pasta e a integridade do arquivo. Sem esse comprovante, inicie na tela de transmissão concluída. O modo de documentos não reserva nem transmite e não aciona Pagar Online.
