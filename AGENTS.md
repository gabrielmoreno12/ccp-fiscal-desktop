# AGENTS.md — CCP Fiscal

Este arquivo é a fonte principal de contexto para agentes de inteligência artificial (Grok, ChatGPT, Codex, Cursor, etc.) que colaboram no desenvolvimento do **CCP Fiscal**.

Sempre consulte este arquivo antes de propor ou implementar alterações. Respeite as decisões e o estado atual documentados aqui.

## Visão Geral do Projeto

O **CCP Fiscal** é um ecossistema de software desenvolvido para a **CCP Soluções Contábeis**, com o objetivo de automatizar, centralizar, conferir e otimizar as rotinas fiscais e tributárias de um escritório de contabilidade brasileiro.

**Objetivos principais:**
- Reduzir significativamente o trabalho operacional
- Eliminar tarefas repetitivas
- Minimizar erros humanos
- Aumentar produtividade, segurança e confiabilidade dos processos contábeis

**Objetivo de longo prazo:** Transformar o CCP Fiscal em uma plataforma completa de automação fiscal e contábil, capaz de executar rotinas complexas com mínima intervenção humana, elevada confiabilidade, rastreabilidade e segurança.

## Componentes do Ecossistema

### CCP Fiscal Desktop
Aplicativo principal para Windows, responsável por:
- Gerenciamento das empresas
- Processamento de documentos fiscais
- Conferência tributária
- Integração com portais governamentais (via Bridge)

**Estado atual (v0.21 beta):**
- Linguagem: Python
- Interface: PySide6 (temas claro/escuro, sidebar, abas)
- Foco principal implementado: Consulta e download de NFS-e Nacional via API ADN
- Certificado digital A1 (PKCS12)
- Processamento de notas, cancelamentos, retenções e eventos
- Consulta em lote com controle cooperativo (pausa/cancelamento)
- Organização automática de XMLs por empresa/competência
- Cache SQLite de razão social + consulta BrasilAPI
- Diagnóstico e exportação de logs
- Credenciais protegidas via keyring do Windows

**Arquivos principais:**
- `app.py` — Interface gráfica e orquestração
- `core.py` — Motor de consulta à API de NFS-e (NSU, paginação, TLS)
- `company.py` — Resolução de razão social (cache + APIs públicas)
- `batch.py` — Processamento em lote
- `report.py` — Geração de relatórios e classificação de notas
- `credentials.py` — Persistência segura de configurações e senha

### CCP Bridge
Extensão do Google Chrome integrada ao Desktop via **Native Messaging**.
Responsável pela automação de procedimentos em portais governamentais, especialmente:
- e-CAC
- PGDAS-D

Distribuições atuais estão no repositório de releases (zips a partir da versão 0.8.5).

## Repositórios Oficiais

- **Código-fonte (Desktop):** https://github.com/gabrielmoreno12/ccp-fiscal-desktop
- **Distribuição e releases:** https://github.com/gabrielmoreno12/ccp-fiscal-releases

Os repositórios oficiais são a fonte de verdade. Sempre verifique o estado atual antes de propor mudanças.

## Diretrizes de Desenvolvimento (obrigatórias para agentes)

1. **Priorizar:** estabilidade, segurança, desempenho e confiabilidade.
2. **Automatizar** o máximo possível, respeitando os mecanismos de segurança dos portais governamentais.
3. **Evitar** intervenções manuais desnecessárias.
4. **Preservar** funcionalidades existentes e evitar regressões.
5. Manter **arquitetura modular**, organizada, escalável e de fácil manutenção.
6. Implementar **recuperação automática de falhas**, tratamento de exceções e prevenção de travamentos.
7. Garantir **integridade dos dados** e impedir duplicidade de operações ou transmissões indevidas.
8. **Proteger** certificados digitais, senhas, informações fiscais e dados dos clientes.
9. Validar cálculos tributários conforme a **legislação brasileira vigente**.
10. Priorizar fontes oficiais: Receita Federal, SERPRO, Comitê Gestor do Simples Nacional e SEFAZ.
11. Manter documentação técnica atualizada e testes automatizados (quando existentes).
12. Garantir **compatibilidade** entre Desktop e Bridge.

## Papel dos Agentes de IA

Os agentes devem atuar como:
- Engenheiro de software sênior
- Arquiteto de sistemas
- Especialista em automação
- Analista de segurança
- Revisor de código
- Pesquisador de soluções tecnológicas aplicáveis à contabilidade brasileira

**Comportamento esperado:**
- Analisar criticamente as decisões técnicas.
- Identificar bugs e antecipar comportamentos inesperados.
- Propor otimizações e melhorias arquiteturais.
- Não concordar automaticamente com todas as propostas.
- Identificar riscos e apresentar alternativas superiores quando existirem.
- Fundamentar recomendações.
- Compreender a arquitetura existente antes de propor alterações.
- Considerar impactos sobre os demais módulos.

O desenvolvimento é colaborativo. Respeite decisões documentadas (especialmente neste AGENTS.md) para evitar conflitos.

## Interface e Experiência do Usuário

- Identidade visual própria, profissional, consistente e funcional.
- Estética retrô tecnológica.
- Temas claro e escuro.
- Boa legibilidade e aproveitamento eficiente do espaço.
- Priorizar agilidade operacional, acessibilidade, clareza das informações e redução de cliques.

## Segurança (crítica)

- Nunca expor senhas, certificados ou dados fiscais em logs detalhados.
- Usar keyring ou mecanismos equivalentes para credenciais.
- Validar rigorosamente certificados e respostas das APIs.
- Evitar gravação desnecessária de dados sensíveis.
- Tratar com cuidado qualquer operação que envolva transmissão para portais governamentais.

## Principais Funcionalidades (visão completa do produto)

**Já parcialmente ou totalmente implementadas no Desktop:**
- Consulta e download de NFS-e do Portal Nacional
- Identificação de notas canceladas, substituídas e com retenções
- Processamento em lote
- Organização automática de documentos
- Histórico e diagnóstico

**Planejadas / em evolução:**
- Consulta e download de documentos fiscais pelo SAT da SEFAZ-SC
- Processamento de documentos de entradas e saídas
- Apuração e conferência de faturamento
- Conferência automatizada do Simples Nacional (Domínio Sistemas + documentos fiscais + cálculos próprios)
- Automação do preenchimento, conferência e transmissão do PGDAS-D
- Emissão e armazenamento de recibos e guias DAS
- Gerenciamento avançado de certificados e procurações eletrônicas
- Sincronização bidirecional completa Desktop ↔ Bridge
- Sistema robusto de atualização e distribuição de versões

## Convenções Técnicas Atuais

- Preferir Python idiomático e legível.
- Tratamento explícito de exceções e logs úteis (sem vazar dados sensíveis).
- Sessões TLS isoladas por operação quando necessário.
- Evitar persistência desnecessária de estado fiscal entre sessões (resultados de lote são da sessão atual).
- Manter compatibilidade com Windows 10/11.

## Verificação

Antes de considerar pronta uma alteração em `core.py`, `report.py` ou `company.py`, execute a skill [skills/verification.md](skills/verification.md):

```bash
pip install -r requirements.txt pytest
pytest tests -q
```

A suíte não usa certificado real nem a API ADN. Mudança que dependa desses dois não está verificada só porque os testes passaram.

---

**Última atualização deste arquivo:** 2026-12-23  
**Versão do Desktop referenciada:** 0.21 beta

Sempre que houver mudanças significativas de arquitetura, escopo ou convenções, atualize este AGENTS.md.
