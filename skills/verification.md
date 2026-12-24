# CCP Fiscal — Verification Skill

Skill de verificação do CCP Fiscal Desktop (v0.21).  
Um agente só considera uma alteração pronta depois de executar esta skill e anexar a evidência.

## Regras

- Não usar certificado A1 real, senha real ou XML de cliente.
- Não chamar ADN, BrasilAPI ou CNPJ.ws de verdade. APIs externas ficam mockadas.
- A senha do certificado e o conteúdo do PFX não podem aparecer em exceção, log ou nome de arquivo.
- Não inventar regra tributária. Estes testes cobrem parsing, classificação já implementada, cache e segurança — não a legislação.
- PySide6 e o keyring do Windows ficam fora desta suíte. A verificação é da lógica em `core.py`, `report.py` e `company.py`.

## Executar

Na raiz do repositório:

```bash
pip install -r requirements.txt pytest
pytest tests -q
```

Evidência esperada: `pytest` termina com código 0. Cole a saída no PR ou no relatório do agente.

## Feature map

| Feature | Teste | O que prova |
|---|---|---|
| CNPJ | `tests/test_core.py::test_valid_cnpj` | Aceita CNPJ válido e rejeita tamanho, dígito e sequência repetida |
| Pasta da empresa | `tests/test_core.py::test_company_folder_sanitizes_windows_names` | Remove caracteres inválidos do Windows e mantém o CNPJ |
| Classificação | `tests/test_report.py` | Nota normal, cancelada por evento e retenção de ISS |
| Consulta completa | `tests/test_report.py::test_complete_requires_zero_failures` | `complete` só é verdadeiro com histórico fechado, NSU inicial 0 e zero falhas |
| Lote pendente | `tests/test_batch.py` | Empresa com falhas de processamento permanece pendente para nova tentativa |
| Razão social | `tests/test_company.py` | Usa o nome histórico, grava cache e não chama a rede quando o cache resolve |
| Segredo | `tests/test_security.py` | PFX inválido falha sem ecoar a senha |

## Quando alterar o código

1. Rode `pytest tests -q` antes de encerrar a tarefa.
2. Bug corrigido vira asserção nova. Não descreva a correção só em comentário.
3. Fluxo novo em `core.py`, `report.py` ou `company.py` ganha uma linha nesta tabela e um teste.
4. Se a mudança depender de certificado real ou da API ADN, diga isso explicitamente. Não marque a tarefa como verificada só com esta suíte.
