# Recuperação e simulação · v0.38-beta.1

## Consulta em lote de NFS-e

O Desktop guarda uma lista local por vez. Cada consulta completa sai das pendências após a gravação do progresso. Se houver interrupção entre o download de um XML e a gravação do progresso, a consulta pode se repetir. Arquivos iguais são preservados e arquivos diferentes não são sobrescritos.

Na mesma sessão, use **Repetir pendências**. Após reiniciar, abra **Consulta em lote → Retomar consultas**. Confira os CNPJs, a competência e o ambiente antes de confirmar. Use o mesmo perfil de procurador e, para XMLs, as mesmas pastas. Se preferir começar uma lista nova, use **Descartar fila**. A lista de notas detalhadas permanece disponível somente na sessão atual.

## PGDAS-D Beta

**Ver fila** exibe a superpasta, os CNPJs e a situação. Reimporte os relatórios idênticos na mesma competência e escolha a superpasta original. **Retomar lote** exige nova confirmação para transmitir as empresas ainda não iniciadas. Uma tentativa interrompida pode ter chegado ao portal. Confira o e-CAC antes de repetir. Veja também [Fechamento mensal](fechamento.md).

## Configurações → Backups e recuperação

- O Desktop procura um intervalo livre após abrir e mantém até sete cópias diárias em `%LOCALAPPDATA%\CCP-NFSe\Backups\Fiscal`. Cópias manuais e anteriores à restauração são mantidas separadamente.
- A cópia é montada numa pasta temporária no mesmo diretório, verificada e só então publicada com o nome final. Se o backup falhar, for cancelado ou o Desktop for fechado antes do fim, a pasta temporária é removida quando a interrupção termina. Ao fechar com backup em andamento, o primeiro aviso oferece Aguardar ou Cancelar backup. A ausência de arquivo parcial só é afirmada depois que a thread termina e o temporário some. Temporários órfãos com mais de 1 hora são removidos na inicialização.
- **Criar backup** permite escolher outra unidade. Proteja o destino. As cópias contêm dados fiscais sem criptografia. Uma cópia no mesmo disco não protege contra perda do equipamento.
- A cópia abrange os itens existentes do cadastro, aparência, pasta de saída, ambiente, último CNPJ salvo, cache SAT, histórico, estatísticas, filas e bloqueios. Certificados, senhas, perfis de procuradores, comandos da Bridge e pastas externas de recibos, guias, relatórios e XMLs não são copiados. Proteja essas pastas separadamente.
- **Localizar cópia** abre a pasta que contém manifesto.json. **Verificar integridade** verifica os arquivos e bancos. Use apenas cópias de procedência conhecida. A verificação detecta alterações acidentais, sem autenticar a origem.
- **Restaurar item** recupera um componente por vez e cria uma cópia anterior. Reabra o Desktop após cada recuperação. Um cadastro ilegível é preservado na pasta Recuperacao. O cadastro e as preferências escolhidas são substituídos. Os bancos recebem registros ausentes por chave, preservando registros atuais. O histórico de envio mantém confirmações e bloqueios. Um banco local corrompido pode exigir recuperação técnica.
- Uma fila atual com pendências de NFS-e impede restaurar outra. A recuperação do histórico preserva a fila PGDAS-D existente. Quando ela está vazia, os itens a iniciar de uma cópia antiga são recuperados para revisão no e-CAC. Nunca há transmissão automática ao restaurar.
- Em outro computador, restaure os bloqueios e históricos antes de operar. Confira as declarações no portal, inclusive as posteriores à cópia. Uma cópia não sincroniza computadores.

## Simular lote

Em **Fechamento mensal**, use **Simular lote** para treinar com três empresas fictícias. Em **PGDAS-D Beta**, depois de importar empresas disponíveis, também é possível escolher os totais locais com identificação fictícia. O valor do portal é simulado. A demonstração não acessa o e-CAC nem verifica a situação oficial.

Escolha uma divergência de um centavo, uma interrupção após o recibo ou uma falha na primeira guia. Em **Retomar simulação**, a guia pendente é criada sem repetir o recibo. Reiniciar, mudar as opções ou sair descarta os arquivos temporários quando não estiverem em uso. **Transmitir lote** e **Retomar lote** são ações reais.
