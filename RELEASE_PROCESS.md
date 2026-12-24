# RELEASE_PROCESS — CCP Fiscal

Contrato de publicação entre o repositório de desenvolvimento, o de distribuição e o atualizador.

## Repositórios

- **Desenvolvimento:** `gabrielmoreno12/ccp-fiscal-desktop`
- **Distribuição:** `gabrielmoreno12/ccp-fiscal-releases`

## Versionamento

A versão deve ser idêntica em:

- Tag (`v0.99-beta.5`)
- `APP_TAG` em `updater.py`
- `AppVersion` em `installer/CCP.iss`
- Nome da release

Formato: `vX.Y-beta.Z` (pré-release) ou `vX.Y.Z` (estável).

## Assets obrigatórios

Toda release instalável deve conter:

- `CCP_Fiscal_Setup.exe`
- `CCP_Fiscal_Setup.sha256`

Uma release sem esses arquivos **não** é considerada publicada para o atualizador automático.

## Fluxo padrão de publicação

1. Atualizar versão no código (`updater.py` + `installer/CCP.iss`) e commitar (`chore: bump to ...`).
2. Identificar o SHA completo do commit aprovado.
3. Disparar o workflow de build no repositório de releases de forma que a execução apareça como **push** com mensagem descritiva:
   ```
   Publicar CCP Fiscal v0.99-beta.X e Bridge Y.Z.W | resumo do que foi feito
   ```
4. O workflow valida versão, roda testes, gera o executável, monta o instalador, calcula o SHA-256 e publica a release.
5. Confirmar que a release contém os dois assets.

## Notas da release

Formato observado:

```
Bridge X.Y.Z • descrição do que mudou. Avisos de teste. Fonte aprovada <SHA completo>
```

## Regras

- Não criar release sem assets.
- Não considerar a criação de uma tag como publicação concluída.
- Não publicar a partir da branch `main` simplificada quando o objetivo for o instalador completo.
- Preferir publicação atômica (draft → upload → validação → publicar) quando o workflow permitir.
