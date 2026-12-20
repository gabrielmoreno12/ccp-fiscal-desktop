# Estatísticas fiscais

Abra **Estatísticas** abaixo de **Visão geral**. Ao abrir a aba ou clicar em **Atualizar**, o Desktop lê o histórico local. O painel não consulta o portal, não transmite declarações e não altera a situação das empresas.

![Tela clara com dados fictícios](estatisticas-claro.png)

## Como usar

- Escolha a competência. A busca aceita parte do nome ou do CNPJ. Os cartões contam apenas empresas com algum registro no período que atendem aos filtros.
- Selecione o indicador para atualizar a evolução de seis meses e as cinco maiores empresas. Aponte para o mês para ver o valor e quantas empresas têm dados. Clique para mudar a competência.
- Clique em uma situação na legenda para filtrar o painel. Clique novamente para desfazer. A situação considerada é a última da conferência em cada mês.
- Clique na barra da empresa ou dê dois cliques na linha para pesquisar seu CNPJ. Use **Limpar filtros** para voltar à lista sem trocar de competência ou indicador.
- Na tabela, clique no título da coluna para ordenar. Passe o mouse sobre a empresa para consultar o CNPJ e a data da última consulta de notas registrada.

## Como ler os dados

Cada CNPJ conta uma vez por mês. Uma nova conferência substitui a anterior. A exclusão da conferência retira os valores de apuração do painel, mas preserva o histórico independente de consultas e documentos. Quem tem só notas ou PDFs aparece em **Sem conferência**.

A **Receita SN** e o **DAS SN** vêm do relatório importado. O **DAS proposto** é o valor da conferência, inclusive quando há divergência. Este total não indica pagamento ou transmissão. Na tabela, a diferença é o proposto menos o DAS SN. No ranking e na evolução da diferença absoluta, os sinais são desconsiderados para evitar que diferenças opostas se anulem.

As **NFS-e emitidas** incluem todas as situações da última consulta completa em produção, por mês de emissão. O faturamento usa apenas as normais. As normais com ISS retido já estão incluídas na contagem de normais. Consultas interrompidas, parciais e em homologação não substituem o último resumo. O painel não guarda XML, dados de tomadores nem cópias dos PDFs. A coluna de PDFs conta o recibo e a guia registrados para o último pacote, sem testar a existência dos arquivos no disco.

**Um traço significa dado ausente.** Versões anteriores podem ter guardado só a situação e o DAS proposto. Para completar um período, reimporte o relatório SN ou faça uma consulta completa de NFS-e. Não é preciso retransmitir a declaração. Os pontos do gráfico somam os valores disponíveis em cada mês. A variação percentual aparece apenas se os mesmos CNPJs têm o indicador nos dois últimos meses e o total anterior é positivo.

![Tela escura com dados fictícios](estatisticas-escuro.png)
