# Fechamento mensal · v0.37-beta.1

Abra **Apuração → Fechamento mensal**. Selecione o mês e o ano. Use **Atualizar** depois de uma consulta, alteração de situação ou movimentação de documentos.

![Exemplo de fechamento com 24 empresas fictícias](fechamento-claro.png)

## Interpretação

A lista reúne cadastro, conferências, resumos de NFS-e, arquivos registrados e fila salva. Uma empresa sem CNPJ vinculado pode aparecer separadamente de um relatório. Os cartões resumem a competência e a exportação CSV respeita os filtros da tabela. Um traço significa falta de registro. NFS-e mostra a última consulta completa em produção e XMLs indica quantos arquivos o Desktop gravou na última exportação registrada a partir desta versão.

A barra indica a parcela com os dois PDFs localizados e sem alertas prioritários da Central. Ela não representa quitação do DAS, confirmação oficial de envio ou revisão do conteúdo dos arquivos. Um recibo e uma guia de pacotes distintos não contam como par. Se uma tentativa não corresponder ao pacote, confira o e-CAC antes de qualquer reenvio.

Selecione uma ou mais linhas e clique em **Preparar consulta em lote** para preencher os CNPJs e a competência. A consulta só começa na tela de destino. Um duplo clique abre a etapa indicada. A Central não envia declarações.

## Retomar com segurança

1. Em **PGDAS-D Beta**, confira o lote salvo e o CNPJ de qualquer tentativa interrompida. Um pacote já entregue ao Bridge pode permanecer ativo mesmo após fechar o Desktop. Verifique o retorno no e-CAC.
2. Reimporte os relatórios em **Conferência de DAS** para a mesma competência e selecione a superpasta original.
3. Clique em **Retomar lote**. O Desktop exige relatórios idênticos e nova validação das empresas que ainda não começaram. A confirmação autoriza envio real. A aplicação não retoma por conta própria ao abrir.
4. As empresas que já tiveram uma tentativa não voltam à fila automaticamente. O sistema separa para revisão inclusive uma interrupção entre gravar a intenção e entregar o pacote ao Bridge.
5. Se a base mudou, ou se restam apenas casos para revisão, confira o histórico e escolha **Descartar fila**. O comando preserva os PDFs, o histórico e as travas de transmissão. Não desfaz uma declaração.

A fila local guarda uma competência por vez. Não há sincronização de filas entre computadores.

## Prévia de 2027

O Desktop aceita o cabeçalho dos relatórios SN compatíveis e compara a receita informada com a consulta de NFS-e. O valor do DAS SN vem do relatório. Não há cálculo de DAS proposto nem liberação de envio para 2027. A validação da competência no Bridge continua limitada a 2026. A consulta automática de NFS-e usa produção quando habilitada.

## Treinamento

**Simular lote** abre uma demonstração local com três empresas fictícias. A empresa B é bloqueada por divergência. Para as outras duas, o treinamento gera primeiro o recibo e depois a guia. Os PDFs são exemplos temporários, sem valor fiscal, removidos ao sair quando não estiverem em uso. A simulação não reproduz o portal, não usa o certificado e não escreve no histórico de produção.

**Permitir reenvio real com confirmação** é uma opção separada que permite repetir uma declaração de verdade. Não a utilize para treinar.

![Tema escuro com empresas fictícias](fechamento-escuro.png)
