## Sem tag, 27/12/2026 (branch banco-na-frente-2026-12-27)

- As migrações 0059 a 0068 do banco do piloto de compras sobem sozinhas, antes dos pacotes que as usam. Cada pacote esperava o outro, porque o número da mudança não aceita
  salto. Com as dez já no banco, cada pacote sobe quando fica pronto, em qualquer ordem. Nenhuma tela e nenhuma função muda aqui.
- Elas só acrescentam: 12 tabelas, 13 colunas em três tabelas que já existem, índices, regras de acesso e funções que ninguém chama ainda. Do banco de hoje mudam duas linhas. O
  nome do campo da compra passa a aceitar mais nomes, e o papel de leitura passa a poder ler a coluna `ve_custo` da tabela `usuario`.
- A 0061 leva a trava dos preços do rascunho 438, que recusa preço fora da hora em três tabelas que a tela de hoje usa. Em todos os estados a que uma compra chega, a trava não
  recusa nada que a tela de hoje deixa gravar.
- A limpeza de uma prova (rascunho 447) fica no pacote dela, com número novo. Ela cria uma função que apaga e troca a regra de uma tabela em uso.
- A 0065 é nova: os tamanhos de um item saem com o item. Sem ela, a limpeza do dado de teste parava em toda compra de teste com tamanhos.
- A migração que já está na main não se edita, e o teste da numeração agora barra isso. Ele também conta sozinho, e o pacote que traz uma migração nova não mexe mais nele.
- Volta: `scripts/desfaz_o_banco_ate_a_0058.sql`, só enquanto nenhuma das tabelas novas tiver dado.
