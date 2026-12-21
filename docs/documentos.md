# Documentos, relatórios e produtividade · v0.41-beta.1

Abra **Gerenciamento → Documentos**. A tela exibe o último pacote de PDFs registrado para cada CNPJ e competência, inclusive quando só há um dos arquivos. A consulta inclui o histórico local além dos 400 pacotes recentes. Uma empresa sem qualquer registro de PDF deve ser acompanhada no Fechamento mensal.

- Use **Ctrl+F** para buscar por nome, CNPJ ou identificador de pacote. Combine competência e filtro de documentos. **F5** atualiza os arquivos. Clique no cabeçalho para ordenar.
- Dê dois cliques na coluna do recibo ou da guia para abrir o PDF. **Abrir pasta** usa o primeiro PDF disponível da linha selecionada.
- **Incluir anteriores** exibe revisões históricas. O total de DAS registrado usa apenas as versões atuais. Trata-se do principal registrado, sem acréscimos. A presença dos arquivos não comprova transmissão nem pagamento.
- Use Ctrl ou Shift para selecionar linhas. Sem seleção, as ações de cópia e exportação abrangem todas as linhas filtradas. Mudanças nos filtros limpam a seleção.
- **Copiar** ou **Ctrl+C** na tabela prepara os dados para colar em planilha. O CSV usa ponto e vírgula e UTF-8 com BOM. Importe a coluna CNPJ como texto para preservar zeros iniciais.
- **Relatório PDF** cria uma relação gerencial paginada. Nomes longos podem ser abreviados na impressão. O CSV preserva os nomes completos.
- **Exportar ZIP** reúne os documentos de pacotes atuais completos em pastas por CNPJ, ano e mês, com um índice CSV. Confira a quantidade exibida antes de salvar. O arquivo pode conter dados fiscais de várias empresas e não tem senha. Guarde-o em destino protegido.
- O ZIP exige recibo e guia do mesmo pacote. A exportação confere a identificação, competência e principal nos layouts suportados. Se um arquivo estiver indisponível, divergente ou ilegível, a operação é cancelada. Corrija a origem ou selecione apenas pacotes prontos.

Nenhuma ação desta tela transmite declarações, altera a situação da empresa ou sobrescreve arquivos existentes. Acesse também pelo Fechamento mensal ou pela Central de inconsistências para abrir os documentos da empresa na competência escolhida.
