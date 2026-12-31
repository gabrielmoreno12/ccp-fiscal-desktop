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
