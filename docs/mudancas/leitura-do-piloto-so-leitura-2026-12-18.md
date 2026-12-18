## Sem tag, 18/12/2026 (branch leitura-do-piloto-so-leitura-2026-12-18)

Operação só de leitura da função do banco do piloto. Parte do ramo do PR 171.

**Para que serve.** O Mac não pode ler o portal federal nem abrir o banco da nuvem. Para medir a ligação do plano com dados reais, ele precisa pedir à função do banco o que o piloto já guardou.

**O que muda.**
- `contato/leitura_do_piloto.py`: `pagina(conjunto, depois_de, limite, cnpj)`. Sete conjuntos fechados (planos, itens_do_plano, compras, leituras_de_documentos, documentos, citacoes, contratos), colunas escritas à mão, página de até 500 linhas e corte em 3,5 MB, paginada pela chave primária. Roda em `SET TRANSACTION READ ONLY`.
- `contato/lambdas/compras_banco.py`: operação `leitura.pagina`, na mesma função e no mesmo perfil de chamada das outras. Nenhum endereço público nem permissão nova.

**Limites.** Não sai usuário, senha, sessão, convite, cadastro de acesso nem chamada de IA. O fornecedor de documento com 11 dígitos vira nulo. O piloto não guarda texto de edital, só a citação da linha do plano.

**Como provar.** `tests/test_leitura_do_piloto.py` (8 testes): páginas sem repetir linha, filtro de CNPJ, CPF nulo, pedido fora da lista recusado, nenhuma tabela proibida, transação que recusa escrita, corte por tamanho e ausência de endereço novo no Terraform.
