# CCP Fiscal Desktop v0.42-beta.1

## Segurança, desempenho e estabilidade

A atualização inclui o Desktop e o receptor nativo da Bridge. A extensão permanece em 0.10.1. O protocolo e as regras de apuração, transmissão e bloqueio de reenvio continuam os mesmos.

### Atualizador

- Exige um instalador e um arquivo SHA-256 nos caminhos exatos da mesma versão no repositório oficial. O canal estável ignora etiquetas beta mesmo com metadados de pré-lançamento incorretos.
- Se houver digest do instalador na API do GitHub, ele precisa corresponder ao checksum. O arquivo baixado sempre passa pela comparação SHA-256. O tamanho anunciado, quando disponível, tem de respeitar o limite de 250 MiB e corresponder ao conteúdo recebido.
- A integridade é conferida com informações do mesmo repositório. Isso não constitui assinatura digital independente. As novas verificações de download passam a valer para atualizações iniciadas a partir desta versão.

### Documentos e lotes

- Documentos e relatórios usa uma tabela que formata as linhas sob demanda. A pesquisa reaproveita texto normalizado. A ordenação preserva o pacote selecionado, e uma mudança de filtros limpa a seleção.
- Ao abrir um documento ou comparar a cópia de Downloads, o receptor consulta a chave do pacote e o tipo de PDF. O monitor mantém o limite de 400 pacotes recentes.
- A listagem verifica metadados locais, inclusive o limite de 30 MiB e arquivos duplicados sob nomes diferentes. A abertura do PDF e a conclusão do lote também exigem o cabeçalho PDF. Essa checagem básica não substitui a validação fiscal do conteúdo na captura e na exportação ZIP.
- A consulta à fila lê os dados já confirmados sem reservar uma transação de escrita. Uma consulta não inicia nem reenvia declarações.

### Persistência e recuperação

- Cadastro, configurações e controle da Bridge usam arquivos temporários exclusivos e sincronização em disco antes da substituição. A senha continua no cofre do sistema.
- O agendador verifica a cópia do dia. Se ela estiver inválida, cria outra sem apagar a anterior. Uma nova tentativa no mesmo dia não ocupa a vaga de outra data na retenção de sete datas diárias. Cópias manuais ficam fora dessa rotação.
- O agendador pode reaproveitar a verificação na mesma sessão se os metadados permanecerem iguais. A restauração sempre verifica novamente os arquivos. A validação rejeita manifestos vinculados ou inválidos e arquivos auxiliares SQLite fora do manifesto.
- Em caso de erro, use a verificação manual de backups e consulte o [guia de recuperação](recuperacao.md). O backup de dados internos não substitui uma cópia das pastas de PDFs e XMLs.

### Verificação

Na integração contínua do Windows, executar a suíte Python, os testes da Bridge, a interface com dados simulados, o empacotamento e o teste de atualização da v0.41-beta.1 para a v0.42-beta.1 com reinício. Testes de regressão em tests/test_042.py, tests/test_recovery.py, tests/test_updater.py e tests/test_document_library.py. Dados sintéticos, sem credenciais reais ou transmissão ao e-CAC.
