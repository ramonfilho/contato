## A migração do rastro da IA, antes do código (02/01/2027)

- 0080 (a 0079 é da limpeza do dado de teste, que sobe antes): a tabela `chamada_de_ia` ganha a versão da instrução, o resumo do que a IA recebeu, o que ela recebeu e o que respondeu. É o passo 3 dos nove passos.
- Ela só acrescenta. O código que está no ar não conhece as colunas e continua gravando igual.
- Nenhuma tela e nenhuma operação devolve as colunas novas, e o papel que lê em nome da pessoa não alcança a tabela.
- Para desfazer: `scripts/desfaz_o_banco_ate_a_0079.sql`. Ele vem antes de qualquer roteiro de migração mais antiga.
