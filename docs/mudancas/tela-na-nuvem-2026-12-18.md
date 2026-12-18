## Sem tag, 18/12/2026 (branch tela-na-nuvem-2026-12-18)

**A tela do piloto de compras ganha a função e o endereço próprio na AWS, só em código.** Nada foi aplicado: a publicação cria as peças depois do merge.

- Terraform (`carga_mapa/terraform/compras_tela.tf`): a função `carga-mapa-compras-tela` (nome fixo, o único que a permissão da publicação aceita para o endereço), fora da rede privada, com um papel que só chama a função `carga-mapa-compras-banco`. O segredo que assina a sessão (`CONTATO_TELA_SEGREDO`, 48 caracteres) é sorteado pelo Terraform, como a senha do banco do piloto, e nunca sai da AWS. Endereço próprio da função (autorização `NONE`, mais as duas permissões que a AWS pede) e a saída `compras_tela_endereco`.
- Tela (`contato/tela_do_piloto.py`): o handler responde 403 a todo pedido que não traga o cabeçalho `x-repasse-bring` com o segredo do repasse (`CONTATO_TELA_REPASSE`), comparado em tempo constante. Sem o segredo configurado, tudo é 403.
- Pacote: `scripts/aws/montar_pacote_lambda.sh tela` monta `contato_lambda_tela_arm64.zip` (a tela, os estáticos e o boto3, sem TOML). O fluxo `publica.yml` monta o zip antes do plano e passa o segredo do repasse por `TF_VAR_tela_segredo_do_repasse`, vindo do segredo `CONTATO_TELA_REPASSE` do repositório.
- Prova: `tests/test_tela_do_piloto.py` (403 sem cabeçalho, com cabeçalho errado, vazio, sem segredo na função, e 200 com o certo) e `tests/test_pacote_lambda.py` (zip da tela).
