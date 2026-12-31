# Origem dos esquemas XSD da EFD-Reinf

Arquivos versionados neste diretório para validação local. Nenhum XSD foi reescrito.

## Eventos (leiaute 2.1.2 / v2_01_02)

- Pacote: **XSD EFD-Reinf v2.1.2 - 23092026**
- Página oficial: https://www.gov.br/sped/pt-br/assuntos/escrituracoes-digitais/efd-reinf/documento-tecnicos/versao-atual/esquemas-xsd
- Download: https://www.gov.br/sped/pt-br/assuntos/escrituracoes-digitais/efd-reinf/documento-tecnicos/versao-atual/esquemas-xsd/xsd-efd-reinf-v2-1-2-23092026.zip
- SHA-256 do zip: `ff878035d2b80fe435bb5bb48a8e863d44685aff7ffc9d88b7ba11bc207c2559`
- Publicado em 23/09/2026. Mantém o namespace `v2_01_02`. A republicação amplia a regra do atributo `id` (zeros à esquerda ou à direita nas 14 posições da inscrição). Inclui CNPJ alfanumérico (NT 03/2026).

| Arquivo | SHA-256 |
|---------|---------|
| `R-1000-evtInfoContribuinte-v2_01_02.xsd` | `bc9df8486bb88af8f21590760df5507ca6e23fa10226dd2ab8d2d62856c0f4c0` |
| `R-2099-evtFechamento-v2_01_02.xsd` | `af9c331eeecf2ed33c582233e89cfc7903c4335dc7761b9a3fcc033415c1843f` |
| `R-4010-evt4010PagtoBeneficiarioPF-v2_01_02.xsd` | `1117909497a6bcd93b0ce633aa51d793f075944bc1f85fcacafc9b28262fd357` |
| `R-4020-evt4020PagtoBeneficiarioPJ-v2_01_02.xsd` | `39da69e212d97dcb8f75e6c9fc8b41924eb461c4b2fcac18b14088d9f269793f` |
| `R-9001-evtTotal-v2_01_02.xsd` | `e09bb0e88f787cb07de2db8ed77b438f2abca678bbd3c2b1d180656eaafe3f21` |
| `R-9011-evtTotalContrib-v2_01_02.xsd` | `e9e008cecead4d796bc5f04a9a02cae1f69f65c7428535fe1bc155678cfbd2d2` |

O XSD do R-1000 veio do mesmo pacote oficial de 23/09/2026. Os XSDs de retorno R-9001 (`evtTotal`) e R-9011 (`evtTotalContrib`) também vêm desse pacote: o recibo do evento processado está em `infoRecEv/nrRecArqBase`, e `ideStatus/cdRetorno` admite `0|1|2`. Os XSDs de R-4010 e R-4020 ficam versionados para a entrega seguinte. Esta versão do Desktop não monta nem transmite esses eventos. Alteração e exclusão do R-1000 também ficam para depois.

## Lote assíncrono (comunicação v1_00_00, CNPJ alfanumérico)

- Pacote: **XSD EFD-Reinf v2.1.2 - CNPJ Alfanumérico**
- Download: https://www.gov.br/sped/pt-br/assuntos/escrituracoes-digitais/efd-reinf/documento-tecnicos/versao-atual/esquemas-xsd/xsd-2.1.2
- SHA-256 do zip: `26a82d92bdccc4dddc56150e08080e60043315964b9f7e6800a3402f6218d4b9`
- O pacote de 23/09/2026 não republicou os XSDs de lote. Os arquivos abaixo vêm do pacote de CNPJ alfanumérico (maio/2026), que atualiza `nrInsc` para `[0-9A-Z]`.

| Arquivo | SHA-256 |
|---------|---------|
| `envioLoteEventosAssincrono-v1_00_00.xsd` | `fb73c6ee909467556df22cf06ff13350c872ecb0c791a30961912d594c361102` |
| `retornoLoteEventosAssincrono-v1_00_00.xsd` | `89075d4e8595368f79554a64aba1eda54f957c63e2b6d4babece39da45923f61` |
| `retornoRecibosChaveEvento-v1_05_01.xsd` | `1c7a3d63d222d3735fe2c48bbd5115e134c70128ac654aee4461bc76f44742af` |

O XSD de retorno da consulta de recibo (`retornoRecibosChaveEvento-v1_05_01.xsd`) também vem do pacote de CNPJ alfanumérico. O manual v2.8 indica esse schema para `GET /consulta/reciboevento/R1000/{tpInsc}/{nrInsc}`.

## Assinatura XMLDSig

- Arquivo: `xmldsig-core-schema.xsd`
- Origem: W3C, https://www.w3.org/TR/xmldsig-core/xmldsig-core-schema.xsd
- SHA-256: `d102ad3df7664c307e0c2c776ba4a90513b1969974d8a940bae1a77f9f21e15d`
- O XSD do R-2099 e o do R-1000 importam este schema em `./xmldsig-core-schema.xsd`. O pacote oficial da Receita não o inclui.

## Manuais consultados em 2026-12-31

- Manual de Orientação do Desenvolvedor v2.8 (agosto/2026): https://www.gov.br/sped/pt-br/assuntos/escrituracoes-digitais/efd-reinf/manuais-e-documentos-tecnicos/manualorientacaodesenvolvedor-reinf-v2-8.pdf
- Leiaute vigente informado no portal: v. 2.1.2b
