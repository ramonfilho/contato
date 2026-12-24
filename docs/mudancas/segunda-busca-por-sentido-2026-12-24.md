## Sem tag, 24/12/2026 (branch segunda-busca-por-sentido-2026-12-24)

- A lista das 20 compras que o modelo lê na página `/compras-parecidas` passa a seguir uma nota de sentido que desconta o que é igual em todo texto
  (`Comparador`, em `contato/vetor_de_sentido.py`). Do pedido sai a média dos pedidos, e da compra sai a média das compras. As médias ficam em
  `contato/centros_do_sentido.json`, só com números, e `scripts/centros_do_sentido.py` as refaz quando o modelo mudar.
- Por que: o cosseno cru fica entre 0,75 e 0,90 para qualquer par de textos. Quando a base de Contagem foi de 246 para 704 compras, a de texto genérico
  empurrou a certa para baixo, e em 2 pedidos conhecidos a certa saiu da lista.
- O cosseno cru continua saindo no campo `sentido`, e o limiar da busca do redator continua sobre ele. A `nota` sai ao lado.
- A nota usa os vetores que já estão guardados. Não há migração nem preenchimento.
- A espera cai sem mudar a lista. O vetor do pedido sai antes de a página ler o processo, e o banco prepara a busca enquanto ele é calculado
  (`compras_para_escolher.preparar`). Os cartões saem enquanto o modelo escolhe (`compras_para_escolher.cartoes`). As chamadas ao banco vão uma por vez.
- A função do banco guarda as compras e os vetores na memória da cópia dela (`contato/compras_na_memoria.py`), e a cada pedido lê do banco só a linha que
  mudou. A versão de cada linha é o `xmin` e o `ctid` do Postgres, então a memória nunca fica atrás do banco.
- A tela guarda até 4 conexões abertas por endereço (`contato/nuvem.py`), e as do modelo que escolhe são abertas enquanto a busca corre.
- A função `carga-mapa-compras-sentido` lê o arquivo dos pesos do modelo inteiro (1,1 GB) antes do pedido (`comecar_a_leitura`, em
  `carga_mapa/sentido/sentido.py`). A leitura começa quando a cópia sobe, depois da carga do modelo, e corre em outra linha de execução. O pedido não
  espera por ela, e o toque de 5 em 5 minutos espera por até 30 s. Antes, a palavra que a cópia nunca tinha visto vinha do disco da imagem na hora.
  A imagem da função é montada de novo na publicação.
- A memória dessa função vai de 2.048 para 2.560 MB (`carga_mapa/terraform/compras_sentido.tf`), para os pesos inteiros caberem com o lote da noite. No pior
  caso da conta, as 5 cópias acordadas passam de US$ 2,01 para US$ 4,30 por mês (`custo_por_mes`, Decisão 241).
- Se `preparar` falha, a busca faz tudo numa chamada só, como antes. A medida no registro da tela ganha `ms_do_preparo` e `ms_dos_cartoes`.
- Nenhum banco, tabela, migração ou recurso novo na nuvem. Muda só a memória da função do vetor.
- Só vai ao ar depois de prova cega nova, porque muda a busca.
- Testes: `tests/test_busca_em_paralelo.py`, `tests/test_compras_na_memoria.py`, `tests/test_vetor_de_sentido.py`, `tests/test_compras_para_escolher.py`,
  `tests/test_juiz_da_base_de_leitura.py`, `tests/test_tela_velocidade.py`, `tests/test_sentido_da_imagem.py` e `tests/test_copias_do_sentido.py`.
