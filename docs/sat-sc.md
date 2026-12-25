# SAT-SC em lote e Conferência de DAS · Comércio

## Consulta em lote

Em **Consultas → NF-C SAT SEF**, a competência padrão é o mês anterior, inclusive na virada de janeiro para dezembro do ano anterior.

**Consultar cadastro em lote** percorre as empresas com CNPJ vinculado. A execução ocorre fora da thread da interface, com progresso por empresa, isolamento de falha e cancelamento cooperativo. O cache local permanece em `%LOCALAPPDATA%\CCP-NFSe\sat.sqlite`. Senha e certificado não são gravados nesse cache.

Uma empresa com falha não interrompe as demais. Consulta parcial, cache não confirmado ou nota **A CONFERIR** permanece pendente.

## Conferência de DAS — Anexo I

A Conferência de DAS do Comércio lê o cache SAT-SC da mesma empresa e competência.

- A origem **SAT-SC (cache local)** e a **Receita SAT-SC** aparecem no relatório.
- A diferença contra a Receita SN segue a mesma semântica de divergência já usada no Anexo III.
- Vendas usam as regras de `sat_fiscal.py`: CFOP de venda, `vProd - vDesc`, exclusão de canceladas, devoluções (`finNFe` diferente de 1) e CFOPs fora da lista.
- Cache ausente **não** é tratado como receita zero confirmada.
- Cache incompleto, sincronização 9999 ou nota denegada/a conferir não fecha a conferência como igualdade exata.
- A conferência só aceita o cache como completo quando a última sincronização 118 sem truncamento ocorreu **depois** do fechamento da competência em `America/Sao_Paulo` mais o prazo mínimo de 24h do SAT-SC. Cache anterior a esse instante exige nova sincronização e revisão manual.
- Limite de 200 páginas grava sincronização incompleta no `sat.sqlite`; o status 118 anterior não permanece como conferência confirmada.
- Relatório SN com Anexo I e Anexo III misturados continua fora do escopo.
- O cruzamento de NFS-e do Anexo III (Serviços) permanece inalterado.
- O envio automático pelo Bridge continua restrito ao piloto do Anexo III.
