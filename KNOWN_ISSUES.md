# KNOWN_ISSUES — Problemas conhecidos

## Em aberto

| ID | Gravidade | Descrição | Impacto | Status |
|----|-----------|-----------|---------|--------|
| KI-001 | Média | Branch `main` diverge da estrutura completa das branches `develop/*` | Agentes podem trabalhar na versão errada | Documentado; usar develop ativa |
| KI-002 | Baixa | Publicações via workflow_dispatch aparecem como "Manually run" em vez de push descritivo | Dificulta rastreio visual | Padrão de push a ser adotado nas próximas |
| KI-003 | Média | Validação completa do ciclo de update (instalação + reinício + Bridge) depende de teste manual em Windows | Risco de regressão não detectada automaticamente | Pendente teste real |
| KI-004 | Baixa | Reinicialização automática após update pode falhar em alguns cenários (código de saída do instalador) | Usuário precisa abrir o app manualmente | Investigar logs Inno Setup |
| KI-005 | Média | pillow 13.0.0: GHSA-rr9w-vmjp-9cg9 / CVE-2026-137940 ignorado no pip-audit | Crash só com ImageMath, não usado pelo app | Revisar quando sair Pillow 13.1.0 |
| KI-006 | Média | zeep 4.3.3: GHSA-26xg-pprf-xrpv / CVE-2026-150361 ignorado no pip-audit | App não verifica assinatura WS-Security | Revisar até 2027-02-28; permanece em 4.x |
| KI-007 | Alta | pypdf 6.21.4: GHSA-vxwm-8m4v-3m2w / CVE-2026-150312 **não** ignorado | DoS por CMap em PDF; `PdfReader` em `das_report.py` | Pendente PR seguinte; audit continua acusando 1 vulnerabilidade |

## Exceções explícitas do Dependency audit

O workflow `.github/workflows/dependency-audit.yml` passa `--ignore-vuln` somente para os IDs abaixo. O pypdf não entra nessa lista.

### KI-005 — pillow 13.0.0 — GHSA-rr9w-vmjp-9cg9 / CVE-2026-137940

- Pacote/versão resolvida no CI: `pillow==13.0.0` (dependência de pdfplumber/reportlab).
- Ignore: `--ignore-vuln GHSA-rr9w-vmjp-9cg9`.
- Justificativa: não há versão corrigida publicada (PyPI latest em 2026-12-31: 13.0.0). A falha exige `PIL.ImageMath` divide/modulo com operando `-1` em imagem modo `I`.
- Evidência de não uso: busca no código (`*.py`) não encontra `ImageMath`, `from PIL` nem `import PIL`. O app abre PDF com `pdfplumber` em `das_report.py`, `pgdas_documents.py` e testes, e gera PDF com `reportlab` em `document_library.py`.
- Revisão: quando Pillow 13.1.0 for publicada, subir o pin e remover este ignore.

### KI-006 — zeep 4.3.3 — GHSA-26xg-pprf-xrpv / CVE-2026-150361

- Pacote/versão resolvida no CI: `zeep==4.3.3`. Pin atual: `zeep>=4.3,<5`.
- Ignore: `--ignore-vuln GHSA-26xg-pprf-xrpv`.
- Justificativa: a falha está em `zeep.wsse.signature.Signature`, `MemorySignature`, `BinarySignature` e `verify_envelope()`. O SAT-SC em `sat.py` importa só `Client`, `Settings`, `Transport` e `xsd`. Não há `wsse` nem `verify_envelope` no repositório. A assinatura da EFD-Reinf usa `signxml` em `reinf_api/sign.py`.
- Condição: permanecer em 4.x até homologar o major 5.x em PR próprio.
- Revisão: 2027-02-28 (60 dias a partir de 2026-12-31).

### KI-007 — pypdf 6.21.4 — GHSA-vxwm-8m4v-3m2w / CVE-2026-150312

- Pacote/versão: `pypdf==6.21.4`. Pin atual: `pypdf>=5,<7`. Correção publicada: 7.2.0.
- Este ID **não** é ignorado. O `pip-audit` deve continuar falhando com 1 vulnerabilidade até o PR seguinte tratar o upgrade de major.
- Uso: `PdfReader` em `das_report.py` (fallback de leitura) e `tests/test_document_library.py`.

## Resolvidos recentemente

| Versão | Descrição |
|--------|-----------|
| v0.99-beta.5 | Release publicada com assets corretos a partir da branch completa |
| v0.99-beta.4 | Bridge 0.12.0 — melhorias de transmissão, retomada e integridade de PDFs |

## Como reportar

Registrar aqui com gravidade, passos para reproduzir, versão afetada e, quando resolvido, o commit ou versão da correção.
