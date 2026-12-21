# CCP Fiscal v0.99 RC1

A candidata usa a identificação técnica `v0.99-beta.1` para que o atualizador da v0.42 a reconheça pelo canal Beta. A Bridge continua em 0.10.1. Os cálculos, os exercícios liberados, os critérios de envio e as credenciais permanecem inalterados.

## Como conferir

1. Em **Sistema → Homologação**, escolha **Executar testes**. O Desktop inicia um processo separado. Cada módulo recebe uma pasta descartável e dados fictícios. As funções de teste usam operações locais e bloqueiam as conexões de rede do Python nesse processo. A sessão normal do aplicativo é independente.
2. Confira módulo, resultado, tempo e evidência. Uma interrupção, falha ou saída incompleta impede a aprovação automática. Os tempos incluem a primeira importação de cada módulo. O limite de execução é de 90 segundos.
3. Use **Exportar relatório** e escolha um nome novo. O TXT registra versão, data e hora, duração, resultados e roteiro manual. A exportação é local. Guarde uma cópia antes de executar novamente ou fechar a janela.
4. Registre a etapa, o comportamento esperado e o observado em caso de falha. Revise o relatório antes de compartilhá-lo. Nunca anexe senhas, arquivos de certificado ou dados de clientes.

## Alcance da verificação local

| Módulo | Resultado esperado |
|---|---|
| Conferência de DAS | Repetir referências de 2026 dos Anexos I e III, com retenção, arredondamento e movimento zero. Manter exercícios sem tabela bloqueados. |
| NFS-e Nacional | Separar emitente, mês, substituições, estornos, devoluções e cancelamentos. Distinguir consulta parcial e ausência de notas. |
| NF-C SAT SEF | Apurar 90,00 de venda líquida no XML sintético, excluindo remessa, entrada e devolução. |
| Lotes | Processar 10, 100 e 500 itens com retorno parcial, falha e cancelamento. Repetir apenas os quatro pendentes por lote. |
| Fila | Recusar repetição, empresa externa e competência incompatível sem alterar a fila válida. |
| PGDAS-D e Bridge | Bloquear diferença de um centavo e reserva duplicada. Manter pendência com um único arquivo e reconciliar com o par da tentativa. |
| Documentos | Preservar arquivo existente, rejeitar cabeçalho inválido e neutralizar fórmula no CSV. |
| Fechamento | Sinalizar divergência e cadastro sem CNPJ. |
| Recuperação | Restaurar cadastro fictício, excluir credenciais da cópia e rejeitar cópia alterada. |
| Desempenho | Filtrar 20 mil registros em memória e totalizar apenas as 10 mil versões atuais. O tempo depende da máquina e não mede a velocidade dos portais. |
| Atualizações | Validar a ordem das versões e os endereços permitidos sem baixar um instalador. |

A rotina de documentos usa arquivos mínimos para exercitar o controle local. A legibilidade fiscal de um PDF e a operação de um portal exigem verificações próprias. Os valores de referência são testes de regressão do código existente.

## Testes da versão no Windows

A integração contínua executa a suíte Python, os cenários simulados da Bridge, a interface, os atalhos, o empacotamento e o teste de instalação em uma máquina descartável. O instalador da v0.42-beta.1 é verificado pelo identificador de origem e pelo resumo SHA-256 da distribuição oficial. O teste exige a instalação limpa da candidata, resposta do receptor, execução dos 11 módulos pelo binário, desinstalação, instalação da v0.42 e atualização com reabertura confirmada e cadastro fictício preservado. A saída do Desktop anterior é simulada por um processo curto. O instalador, o receptor e o novo Desktop são reais. Os resultados ficam no histórico de execução associado ao commit.

A auditoria de dependências é separada. A instalação requer acesso às origens de distribuição. As rotinas fiscais dos testes usam dados fictícios, sem transmissão, certificado real ou acesso ao e-CAC.

## Roteiro de aceite no escritório

- [ ] Fazer backup antes da atualização e testar a [recuperação](recuperacao.md) apenas em um perfil descartável. Conferir atalhos, versão aberta, canal e registro da Bridge.
- [ ] Comparar referências do escritório com os valores esperados por competência, retenção e atividade. Toda diferença inexplicada exige revisão.
- [ ] Conferir perfil, certificado e extensão no computador de trabalho. Validar permissões de pasta, salvamento silencioso e ordem recibo → guia com material de teste. Não transmitir declarações para testar.
- [ ] Avaliar tema claro e escuro, escala do Windows, navegação rápida e redimensionamento. Conferir a preservação de seleção, totais e divisória do DAS.
- [ ] Registrar versão, equipamento, responsável, data, resultado e pendências. Revisar os resultados da automação e da auditoria.

Interromper a liberação em caso de valor fiscal incorreto, envio repetido ou indevido, perda de dados, mistura de empresas ou competências, exposição de credenciais, atualização sem reinício confirmado ou qualquer outra falha crítica. Corrigir e repetir o cenário e a suíte. A aprovação dos testes locais por si só não autoriza a publicação da v1.0.

## Correções incluídas

A fila permitia gravar duas vezes a mesma conclusão ou registrar uma empresa alheia ao lote. Na reinicialização, a leitura rejeitava o arquivo e a retomada ficava comprometida. A gravação agora valida a empresa antes de mudar a fila. A regressão confere os bytes do arquivo anterior e a única pendência após a releitura. Filas já danificadas precisam ser avaliadas separadamente.

Na primeira execução da suíte no Windows, uma janela fechada ainda chamou a sincronização de situações durante outro teste. O Qt registrou uma exceção fora do controle do teste. O fechamento aceito agora encerra os temporizadores da janela, inclusive o avanço adiado do lote. O fechamento recusado mantém a sincronização ativa. O teste da simulação também exige explicitamente zero chamadas ao banco.
