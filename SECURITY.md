# Segurança do CCP Fiscal

- Nunca publique certificados digitais A1 (PFX/P12), senhas, arquivos XML de clientes, relatórios, bancos de dados, arquivos de configuração ou tokens.
- A validade e os avisos de vencimento do A1 são calculados só em memória. Não grave metadados do certificado, senha ou chave privada em disco, log ou mensagem de erro.
- Use apenas dados fictícios em testes e revisões de código.
- As configurações locais ficam em `%LOCALAPPDATA%\\CCP-NFSe` e não devem ser removidas pelo instalador.
- O código-fonte **deve ser privado** se a intenção for distribuição apenas dos executáveis. Confira a visibilidade em **Settings → General → Danger Zone → Change repository visibility**. Esta configuração não é alterada pelo aplicativo.
- Se o repositório de código-fonte ficar privado, configure o secret `SOURCE_READ_TOKEN` em `ccp-fiscal-releases` com permissão de **leitura de Contents** apenas do repositório `ccp-fiscal-desktop`, para a compilação entre repositórios.
- Não coloque o token no código-fonte, na release ou no instalador.
- O canal Beta pode oferecer pré-lançamentos. Mantenha o canal estável para uso em produção. Publique uma release estável apenas após testar o executável no Windows e validar a instalação, a consulta fiscal e o diagnóstico.
- SHA-256 verifica a integridade com o arquivo publicado, mas não substitui assinatura Authenticode e reputação de editor para distribuir amplamente.
