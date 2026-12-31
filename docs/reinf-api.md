# EFD-Reinf via API REST (FEAT-006)

Primeira entrega: fechamento **R-2099 sem movimento** e consulta de lote assíncrono. R-4010 e R-4020 ficam para depois; o pacote `reinf_api` já reserva os construtores e os XSDs desses eventos.

Nenhuma chamada real à Receita faz parte desta entrega. Os testes usam um simulador em processo, sem porta HTTP local.

## Fontes oficiais confirmadas em 2026-12-30

- Manual de Orientação do Desenvolvedor **v2.8** (agosto/2026), com adequações de CNPJ alfanumérico: [PDF](https://www.gov.br/sped/pt-br/assuntos/escrituracoes-digitais/efd-reinf/manuais-e-documentos-tecnicos/manualorientacaodesenvolvedor-reinf-v2-8.pdf)
- Leiaute vigente no portal: **v. 2.1.2b** (namespace dos XSDs: `v2_01_02`)
- XSDs versionados em `schemas/reinf/`, com origem e SHA-256 em `schemas/reinf/ORIGIN.md`
- Pacote de eventos: **XSD EFD-Reinf v2.1.2 - 23092026**
- Pacote de lote com CNPJ alfanumérico: **XSD EFD-Reinf v2.1.2 - CNPJ Alfanumérico**

## Endpoints (manual v2.8)

| Ambiente | POST lote | GET consulta |
|----------|-----------|--------------|
| Produção Restrita (`tpAmb` 2, padrão) | `https://pre-reinf.receita.economia.gov.br/recepcao/lotes` | `https://pre-reinf.receita.economia.gov.br/consulta/lotes/{protocolo}` |
| Produção (`tpAmb` 1, bloqueada) | `https://reinf.receita.economia.gov.br/recepcao/lotes` | `https://reinf.receita.economia.gov.br/consulta/lotes/{protocolo}` |

Produção só é aceita com `allow_production=True` explícito. mTLS usa o A1 já carregado por `certificate.checked_pfx` e `requests-pkcs12`, no mesmo padrão de `core.py`. A senha vem do cofre (`credentials.py` / keyring). O lote tem no máximo 50 eventos.

## XML, XSD e assinatura

- R-2099 sem movimento: todos os indicadores de `infoFech` = `N`
- CNPJ alfanumérico: pontuação é removida; letras permanecem
- `nrInsc` de pessoa jurídica no evento e no lote usa a raiz de 8 caracteres
- O `Id` do evento (36 posições) usa a mesma inscrição de `ideContri/nrInsc`: CNPJ com raiz de 8 completada com zeros à direita até 14; CPF com 11 dígitos completados à direita. O XSD só confere o formato `ID[0-9]{1}[0-9A-Z]{14}[0-9]{19}`; a Receita rejeita Id com CNPJ completo (MS1010)
- Rejeição de evento persiste código e descrição de cada ocorrência (`codResp`/`dscResp` ou `codigo`/`descricao`) no campo `error`; o XML fiscal não vai para o banco nem para o log
- Assinatura XMLDSig enveloped, RSA-SHA256, digest SHA-256, C14N 1.0, certificado EndCertOnly
- A assinatura é verificada imediatamente depois de assinar
- O XSD oficial exige `ds:Signature`; a validação ocorre no XML já assinado

## Persistência e recuperação

Arquivo: `%LOCALAPPDATA%\CCP-NFSe\reinf.sqlite`

A tentativa é gravada **antes** do POST, com hash e tamanho do lote (o XML fiscal não vai para o banco nem para o log). Estados `posting`, `uncertain`, `processing` e `incomplete` impedem reenvio automático. Se o POST cair sem protocolo, o estado fica `uncertain` e a recuperação **não** gera segunda escrita. Se o protocolo já foi gravado, a recuperação consulta `GET /consulta/lotes/{protocolo}`.

Um único executor por empresa/competência: lease transacional em SQLite. `synced_at` usa `America/Sao_Paulo`.

O backup fiscal inclui `reinf.sqlite`. Cópias antigas sem esse arquivo ou sem as tabelas novas continuam restauráveis.

## Plano de homologação

1. Esta PR **não** transmite para a Receita.
2. Homologação funcional na **Produção Restrita**. O manual exige certificado do próprio contribuinte e **não** aceita procurador nem representante legal. Por isso o teste usa o CNPJ e o e-CNPJ da própria CCP como contribuinte.
3. A procuração **EFD-REINF-Geral** só será validada no piloto em produção, com empresa autorizada, depois de OK do Gabriel.
4. Conferir recibo individual de cada evento, inclusive lote parcial.
5. Simular queda depois do POST e confirmar que a retomada consulta e não reenvia.
6. Só então avaliar liberar Produção com configuração explícita.

## Uso interno (sem UI nesta entrega)

```python
from reinf_api import send_r2099_sem_movimento, recover_pending

cfg = {
    'cert': caminho_pfx,
    'password': senha,          # ou perfil no keyring
    'cnpj': '12ABC3450001Z9',
    'competencia': '2026-11',
    'reinf_env': 'restrita',    # padrão
}
send_r2099_sem_movimento(cfg)
recover_pending(cfg)
```

A integração PySide6 fica opcional e fora desta primeira entrega.
