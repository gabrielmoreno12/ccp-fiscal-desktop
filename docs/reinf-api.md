# EFD-Reinf via API REST (FEAT-006 / FEAT-007)

Entrega atual: **R-1000 de inclusão**, fechamento **R-2099 sem movimento** em lote pela tela **EFD-Reinf**, consulta de lote assíncrono e fase 2 do PDF oficial pela Bridge. A ordem obrigatória é R-1000 vigente e só então R-2099. Alteração e exclusão do R-1000, R-4010, R-4020 e DCTFWeb ficam para depois.

Nenhuma chamada real à Receita faz parte desta entrega. Os testes usam um simulador em processo, sem porta HTTP local.

## Fontes oficiais confirmadas em 2026-12-31

- Manual de Orientação do Desenvolvedor **v2.8** (agosto/2026), com adequações de CNPJ alfanumérico: [PDF](https://www.gov.br/sped/pt-br/assuntos/escrituracoes-digitais/efd-reinf/manuais-e-documentos-tecnicos/manualorientacaodesenvolvedor-reinf-v2-8.pdf)
- Leiaute vigente no portal: **v. 2.1.2b** (namespace dos XSDs: `v2_01_02`)
- XSDs versionados em `schemas/reinf/`, com origem e SHA-256 em `schemas/reinf/ORIGIN.md`
- Pacote de eventos: **XSD EFD-Reinf v2.1.2 - 23092026**
- Pacote de lote com CNPJ alfanumérico: **XSD EFD-Reinf v2.1.2 - CNPJ Alfanumérico**

## Endpoints (manual v2.8)

| Ambiente | POST lote | GET consulta de lote | GET consulta R-1000 |
|----------|-----------|----------------------|---------------------|
| Produção Restrita (`tpAmb` 2, padrão) | `https://pre-reinf.receita.economia.gov.br/recepcao/lotes` | `https://pre-reinf.receita.economia.gov.br/consulta/lotes/{protocolo}` | `https://pre-reinf.receita.economia.gov.br/consulta/reciboevento/R1000/{tpInsc}/{nrInsc}` |
| Produção (`tpAmb` 1, bloqueada) | `https://reinf.receita.economia.gov.br/recepcao/lotes` | `https://reinf.receita.economia.gov.br/consulta/lotes/{protocolo}` | `https://reinf.receita.economia.gov.br/consulta/reciboevento/R1000/{tpInsc}/{nrInsc}` |

A consulta de recibo do R-1000 está no item 6.1 do manual v2.8. O retorno segue `retornoRecibosChaveEvento-v1_05_01.xsd` e informa os períodos `iniValid`/`fimValid`. Essa consulta **não** devolve o número do recibo; o recibo vem da consulta do lote.

Produção só é aceita com `allow_production=True` explícito. Na aba EFD-Reinf a liberação é só por ação do usuário, com confirmação digitada `PRODUCAO`, e não persiste ao reabrir o app nem após o lote. mTLS usa o A1 já carregado por `certificate.checked_pfx` e `requests-pkcs12`, no mesmo padrão de `core.py`. A senha vem do cofre (`credentials.py` / keyring). O lote tem no máximo 50 eventos.

## XML, XSD e assinatura

- R-1000 de inclusão: `infoContri/inclusao`, com `idePeriodo` e `infoCadastro` exigidos pelo XSD oficial
- R-2099 sem movimento: todos os indicadores de `infoFech` = `N`
- CNPJ alfanumérico: pontuação é removida; letras permanecem
- `nrInsc` de pessoa jurídica no evento e no lote usa a raiz de 8 caracteres
- O `Id` do evento (36 posições) usa a mesma inscrição de `ideContri/nrInsc`: CNPJ com raiz de 8 completada com zeros à direita até 14; CPF com 11 dígitos completados à direita. O XSD só confere o formato `ID[0-9]{1}[0-9A-Z]{14}[0-9]{19}`; a Receita rejeita Id com CNPJ completo (MS1010)
- Retorno do lote: `status/cdResposta` (manual v2.8: 1 em processamento, 2 processado com sucesso, 3 processado com ocorrências). No evento, o retorno R-9001/`evtTotal` (e R-9011 no fechamento) traz `ideRecRetorno/ideStatus/cdRetorno` (`0` sucesso, `1` erro; o XSD também admite `2`) e o recibo em `infoRecEv/nrRecArqBase`. O parser lê só `nrRecArqBase`, sem fallback para `nrRecibo`. `accepted` exige `cdRetorno=0` e recibo preenchido no formato oficial; código ausente, desconhecido ou sucesso sem recibo fica `uncertain` e não grava vigência
- Rejeição de evento persiste código e descrição de cada ocorrência (`codResp`/`dscResp` ou `codigo`/`descricao`) no campo `error`. Cada descrição é limitada a 500 caracteres e perde `<` e `>` antes de gravar. MS1009 permanece rejeição, com a descrição preservada. O XML fiscal não vai para o banco nem para o log
- Assinatura XMLDSig enveloped, RSA-SHA256, digest SHA-256, C14N 1.0, certificado EndCertOnly
- A assinatura é verificada imediatamente depois de assinar
- O XSD oficial exige `ds:Signature`; a validação ocorre no XML já assinado

## Configuração do contribuinte (R-1000)

Os dados vêm de `cfg['contribuinte']`, validados e sem valor fixo de cliente:

- `iniValid` (AAAA-MM), `fimValid` opcional
- `classTrib` (2 dígitos)
- `indEscrituracao`, `indDesoneracao`, `indAcordoIsenMulta` (0 ou 1)
- `indSitPJ` obrigatório para CNPJ
- `contato.nmCtt` e `contato.cpfCtt`
- opcionais do leiaute: telefones, e-mail, `softHouse`, `infoEFR`, `indUniao`, datas, `indPertIRRF`

A inclusão é idempotente por contribuinte + `iniValid`. Inclusão já aceita ou pendente não gera novo POST. Retorno do portal com “já existe” (ex.: MS1005/MS0022) é resultado conclusivo.

## Ordem R-1000 → R-2099

Antes de qualquer POST de R-2099 o motor confirma R-1000 vigente na competência:

1. recibo local aceito em `r1000_periodos`, cobrindo a competência; ou
2. consulta oficial `GET /consulta/reciboevento/R1000/{tpInsc}/{nrInsc}` com HTTP 200, `cdRetorno=1` e período vigente. HTTP 422, `cdRetorno=3` ou qualquer outro resultado não confirmam vigência.

Sem confirmação, o envio é bloqueado com mensagem clara e **não** há POST. A homologação na Produção Restrita com o Id corrigido (protocolo `2.202612.34424887`) retornou MS1009 exatamente por falta desse evento.

## Persistência e recuperação

Arquivo: `%LOCALAPPDATA%\CCP-NFSe\reinf.sqlite` (esquema versão 3, com `r1000_periodos` e vigência do R-1000 na tentativa)

A tentativa é gravada **antes** do POST, com hash e tamanho do lote e, no R-1000, com `iniValid`/`fimValid` do evento enviado (o XML fiscal não vai para o banco nem para o log). A confirmação por consulta ou recuperação reusa esses valores; `fimValid` não vira nulo quando o evento tinha fim de vigência. Estados `sent`, `posting`, `uncertain`, `processing` e `incomplete` impedem reenvio automático. Se o POST cair sem protocolo, o estado fica `uncertain` e a recuperação **não** gera segunda escrita. Se o protocolo já foi gravado, a recuperação consulta `GET /consulta/lotes/{protocolo}`.

A consulta do lote usa backoff configurável (`poll_delays`, `poll_budget`, `sleep` e `clock` injetáveis). O padrão espera 2, 3, 5, 8, 13 e 21 segundos (cerca de um minuto) e deixa o lote em `processing` para recuperação posterior.

Id no formato antigo (CNPJ completo nas 14 posições, anterior ao PR #12):

- `prepared` (nunca houve POST): o registro antigo vira `superseded` (final, sem POST, não bloqueia o envio seguinte) e o envio segue com Id no formato novo
- `sent` ou qualquer estado em que o POST pode ter chegado à Receita: **não** há novo POST com Id novo; a mensagem exige consulta, recuperação ou revisão manual

Um único executor por empresa/competência: lease transacional em SQLite. `synced_at` usa `America/Sao_Paulo`.

O backup fiscal inclui `reinf.sqlite`. Cópias antigas sem esse arquivo, sem as tabelas novas ou sem `r1000_periodos` continuam restauráveis.

## Plano de homologação

1. Esta PR **não** transmite para a Receita.
2. Homologação funcional na **Produção Restrita**. O manual exige certificado do próprio contribuinte e **não** aceita procurador nem representante legal. Por isso o teste usa o CNPJ e o e-CNPJ da própria CCP como contribuinte.
3. Enviar primeiro o R-1000 de inclusão com a configuração real do contribuinte; só então o R-2099.
4. A procuração **EFD-REINF-Geral** só será validada no piloto em produção, com empresa autorizada, depois de OK do Gabriel.
5. Conferir recibo individual de cada evento, inclusive lote parcial.
6. Simular queda depois do POST e confirmar que a retomada consulta e não reenvia.
7. Só então avaliar liberar Produção com configuração explícita.

## Uso interno do motor

```python
from reinf_api import send_r1000_inclusao, send_r2099_sem_movimento, recover_pending

cfg = {
    'cert': caminho_pfx,
    'password': senha,          # ou perfil no keyring
    'cnpj': '12ABC3450001Z9',
    'competencia': '2026-11',
    'reinf_env': 'restrita',    # padrão
    'contribuinte': {
        'iniValid': '2026-01',
        'classTrib': '99',
        'indEscrituracao': 0,
        'indDesoneracao': 0,
        'indAcordoIsenMulta': 0,
        'indSitPJ': 0,
        'contato': {'nmCtt': 'Contato Sintetico', 'cpfCtt': '39053344705'},
    },
}
send_r1000_inclusao(cfg)
send_r2099_sem_movimento(cfg)
recover_pending(cfg)
```

## Lote Desktop (FEAT-007)

A tela **EFD-Reinf** usa o cadastro de empresas e os perfis de procurador `CCP`/`WILSON`. Um único certificado do perfil selecionado assina e autentica (manual v2.8, itens 3.5 e 3.6). O `ideContri` de cada evento é o da empresa cliente. Não há CNPJ de procurador fixo no código.

Procuração: o certificado do procurador habilitado no e-CAC (EFD-REINF-Geral) assina o XMLDSig e faz o mTLS. Rejeições mapeadas na tabela oficial *Mensagens do Sistema* v1.4: **MS0015** (certificado/procurador não habilitado), **MS0020** (falha no Sistema de Procuração Eletrônica), **MS7006** (acesso não permitido), além de MS0003–MS0007, MS0013, MS0016 e MS0017 para certificado/assinatura. A Produção Restrita **não** aceita procurador (manual v2.8, item 8.1). Produção continua bloqueada salvo `allow_production is True`.

R-1000: o lote consulta `GET /consulta/reciboevento/R1000/{tpInsc}/{nrInsc}` por empresa. Só HTTP 200 + `cdRetorno=1` confirma vigência; o cache local grava `synced_at` em America/Sao_Paulo. O cache de consulta vale **30 minutos** (TTL curto): cada lote reconsulta se o cache passou desse prazo. A marcação manual **R-1000 já vigente na Receita** continua válida sem TTL. Sem confirmação, a empresa fica **Pendente R-1000** e o lote segue. O lote **não** envia R-1000.

Fase 1 envia o R-2099 de todas as empresas selecionadas. Fase 2 só começa depois disso. A Bridge percorre e-CAC → EFD-Reinf → Fechamento R-2099 → período → Totalizador → Relatório de fechamento (PDF), confere o recibo com igualdade exata a `nrRecArqBase` e grava o PDF oficial com o nome configurável padrão `RELATORIO REINF {nome} {mm-aa}.pdf`. Recibo divergente = `pdf_erro` sem salvar. Relatório ausente = `pdf_erro` com motivo `relatório indisponível`. Timeout padrão da fase 2: **150 s** por empresa (configurável em `FileBridge(timeout=...)`). Falha de PDF não reverte `accepted` nem reenvia o evento. Bridge **0.13.0** / protocolo **12**. Bridge anterior ou sem capability deixa `pdf_pendente` e a UI pede atualização; isso não vira `pdf_erro`.

RISK-011: a trava por competência é renovada a cada empresa (heartbeat com o token do lote). A reconferência pré-POST ocorre em `BEGIN IMMEDIATE`: recusa `accepted`/`uncertain`/`processing`, reserva o item com o token do lote e só então o POST confere de novo se o token ainda é o dono do item e da trava. Se a trava se perdeu, o lote aborta e só rebaixa itens do próprio token que não estejam `accepted`/`uncertain`. Cache R-1000 com data futura além de 2 minutos é tratado como expirado. Item `processing` cujo token pertence a lote com trava expirada ou inexistente vira `uncertain`, o token é limpo e o fechamento é consultado (R-9011/consulta oficial) antes de qualquer reenvio.

`r2099_send_mode`: `api` (padrão) ou `web` (reservado). O modo `web` devolve `não implementado` e é o plano B se o PDF oficial não aparecer para R-2099 enviado por API.

Etapas por empresa+competência ficam em `batch_stages` (`send`, `pdf`, `dctfweb` reservada). A etapa DCTFWeb **não** é implementada neste PR.

A homologação autenticada no e-CAC do caminho do PDF após envio por webservice continua ponto em aberto: o aviso SPED de 09/05/2024 restringe o relatório ao fechamento feito exclusivamente pela aplicação WEB.

## Uso interno

O motor unitário continua disponível como na FEAT-006. O lote usa `reinf_api.lote.execute_batch`.
