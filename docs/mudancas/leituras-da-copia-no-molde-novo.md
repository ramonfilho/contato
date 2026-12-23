## Sem tag, 22/12/2026 (branch leituras-da-copia-no-molde-novo)

- A parte `compras` e a parte `de_fora` de `compras.ler_do_cliente` (`contato/compras_do_cliente.py`) e a parte das ligações de
  `contratos.ler_do_cliente` (`contato/contratos_do_cliente.py`) passam a juntar primeiro as chaves pelo índice do órgão ou da
  cidade, numa lista que o banco monta uma vez, e só então andam a página pela posição e trazem as colunas pela chave primária.
  É o molde que a leitura dos contratos ganhou no pacote 229.
- Vem da Decisão 95 do Ramon (22/12/2026, 15:33:01: "95: prefiro resolver na raiz. Como podemos fazer isso?", e perto das 16:25:
  "95: SIM. E o teste que não precisa esperar 23:50"). As 6 rodadas da cópia que caíram de 18 a 21/12/2026 tiveram uma causa só,
  a ordem pela chave com LIMIT que deixou o banco andar a tabela publicacao inteira e passar dos 5 s por comando, e estas três
  leituras ainda tinham esse formato.
- O teste `tests/test_leituras_da_copia_pela_lista_de_chaves.py` compara as linhas da leitura nova, em páginas de 2, com as da
  consulta antiga, e confere o plano com o banco proibido de ordenar e de ler a tabela de ponta a ponta: a antiga anda um índice
  inteiro, e a nova não.
- Nada muda nas colunas devolvidas, na ordem, na paginação (`proxima`) nem nas operações da função `contato-venda-banco`.
