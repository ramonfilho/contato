## Sem tag, 28/12/2026 (branch documento-aprovado-2026-12-28)

- O PDF de cada documento aprovado fica guardado no banco, com a impressão digital dele, e todo download entrega o mesmo arquivo. Entram o pedido, o estudo técnico, o mapa de preços, o termo de referência, a requisição, o edital e a minuta.
- Na mesma linha ficam o nome, a função, a matrícula e a hora de quem pediu e de quem aprovou. Quem grava é um gatilho do banco, junto da aprovação.
- O pedido não tem aprovação própria. Ele fecha com a do estudo técnico, que é quando os dados dele travam. O edital e a minuta fecham na autorização, e ganham outro arquivo quando os números são gravados.
- Apagar a conta tira o cadastro e o nome nos rascunhos. O nome fica no documento enviado ou aprovado, e o devolvido volta a ser rascunho.
- A aprovação de antes da migração 0073 ganha a linha com o nome de hoje, e o primeiro download guarda o arquivo.
- A saída dos dados do teste apaga os arquivos e os nomes guardados, porque ela promete documentos sem nome.
- O que o PDF precisa saiu das páginas para `contato/papel_da_compra.py` (as partes do pedido, a tabela dos preços e a escrita) e `contato/como_se_escreve.py` (a quantidade e o CNPJ), com o texto igual. Assim a função do banco escreve o PDF sem carregar nenhuma página, e `test_nenhuma_funcao_do_banco_carrega_as_telas` cobra isso.
