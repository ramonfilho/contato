## Sem tag, 02/01/2027 (branch limpeza-guarda-os-exemplos-2027-01-02)

**A limpeza de teste deixa as compras de exemplo, e cada prova pode apagar só as contas dela.**

- `dado_de_teste.apagar` sem campo apaga o dado de teste, menos a conta das compras de exemplo e as compras dela.
- `dado_de_teste.apagar` com `contas` apaga só essas contas de teste e o que elas abriram. A conta dos exemplos pede também a `palavra`.
- Migração 0079: a função nova `apagar_contas_de_teste`, e a `apagar_dado_de_teste` passa a usá-la. Nenhuma tabela e nenhum dado muda.
- Antes da 0079, a limpeza geral recusa inteira enquanto a conta dos exemplos existir.
