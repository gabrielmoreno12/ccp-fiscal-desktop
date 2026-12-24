# WORKFLOW — CCP Fiscal

Convenções mínimas para commits, versionamento e publicação.  
Aplicam-se a todo o projeto (Desktop, Bridge e repositório de releases).

## Commits

Formato:

```
<tipo>: <resumo curto no imperativo>

<corpo opcional com o que mudou e por quê>
```

Tipos:

| Tipo | Quando usar |
|------|-------------|
| `feat` | Nova funcionalidade |
| `fix` | Correção de bug |
| `docs` | Documentação |
| `chore` | Tarefas de manutenção, bump de versão, CI |
| `refactor` | Mudança de código sem alterar comportamento |
| `test` | Adição ou ajuste de testes |
| `style` | Formatação, sem mudança de lógica |
| `perf` | Melhoria de desempenho |

Exemplos:

```
feat: indicador de progresso ao vivo na consulta individual

Mostra NSU atual e quantidade de notas processadas durante a execução.
```

```
fix: complete flag não exigia mais zero falhas

Permite marcar consulta como completa mesmo com falhas parciais.
```

```
chore: bump to v0.99-beta.5 for release
```

Regras:

- Primeira linha ≤ 72 caracteres.
- Imperativo (“adiciona”, “corrige”, “atualiza”), não passado.
- Um commit por mudança lógica.
- Não misturar feat + fix no mesmo commit.

## Versionamento

A versão deve ser idêntica em:

- Tag do GitHub (`v0.99-beta.5`)
- `APP_TAG` em `updater.py`
- `AppVersion` em `installer/CCP.iss`
- Nome da release
- Interface do aplicativo (quando exibida)

Formato de tag: `vX.Y-beta.Z` ou `vX.Y.Z` (estável).

## Publicação

1. Bump de versão no código (commit `chore:`).
2. Push no repositório de releases com mensagem descritiva:
   ```
   Publicar CCP Fiscal v0.99-beta.X e Bridge Y.Z.W | resumo do que foi feito
   ```
3. O workflow gera o instalador, o SHA-256 e publica a release com os assets.
4. Notas da release começam com `Bridge X.Y.Z •` e terminam com `Fonte aprovada <SHA>`.

Assets obrigatórios em toda release instalável:

- `CCP_Fiscal_Setup.exe`
- `CCP_Fiscal_Setup.sha256`

Uma release sem esses arquivos não é considerada publicada para o atualizador automático.

## Branches

- `main` — estado estável / simplificado.
- `develop/*` — desenvolvimento ativo da versão completa.
- Feature branches curtas a partir da develop relevante.

## Checklist rápido antes de publicar

- [ ] Versão consistente nos três lugares
- [ ] Commit messages seguem o padrão
- [ ] Testes passando
- [ ] Workflow de build disparado por push (não manual)
- [ ] Release contém os dois assets
- [ ] Notas descrevem o que mudou
