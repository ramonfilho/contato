## Sem tag, 24/12/2026 (branch segunda-busca-por-sentido-2026-12-24)

- A lista das 20 compras que o modelo lê na página `/compras-parecidas` passa a seguir uma nota de sentido que desconta o que é igual em todo texto
  (`Comparador`, em `contato/vetor_de_sentido.py`). Do pedido sai a média dos pedidos, e da compra sai a média das compras. As médias ficam em
  `contato/centros_do_sentido.json`, só com números, e `scripts/centros_do_sentido.py` as refaz quando o modelo mudar.
- Por que: o cosseno cru fica entre 0,75 e 0,90 para qualquer par de textos. Quando a base de Contagem foi de 246 para 704 compras, a de texto genérico
  empurrou a certa para baixo, e em 2 pedidos conhecidos a certa saiu da lista.
- O cosseno cru continua saindo no campo `sentido`, e o limiar da busca do redator continua sobre ele. A `nota` sai ao lado.
- O segundo vetor de cada compra sai do objeto sem o texto que quase toda compra repete (`contato/objeto_da_compra.py`), e a nota da compra é a melhor das
  duas. A cópia noturna calcula e grava os dois. A migração `0048_segundo_vetor_da_compra.sql` (número provisório) cria as colunas
  `vetor_sem_padrao` e `regra_sem_padrao` em `vetor_de_sentido_da_compra`. Sem o segundo vetor, a compra vale pelo primeiro.
- A espera cai sem mudar a lista. O vetor do pedido sai antes de a página ler o processo, e o banco prepara a busca enquanto ele é calculado
  (`compras_para_escolher.preparar`). Os cartões saem enquanto o modelo escolhe (`compras_para_escolher.cartoes`). As chamadas ao banco vão uma por vez.
- A função do banco guarda as compras e os vetores na memória da cópia dela (`contato/compras_na_memoria.py`), e a cada pedido lê do banco só a linha que
  mudou. A versão de cada linha é o `xmin` e o `ctid` do Postgres, então a memória nunca fica atrás do banco.
- A tela guarda até 4 conexões abertas por endereço (`contato/nuvem.py`), e as do modelo que escolhe são abertas enquanto a busca corre.
- Se `preparar` falha, a busca faz tudo numa chamada só, como antes. A medida no registro da tela ganha `ms_do_preparo` e `ms_dos_cartoes`.
- Nenhum recurso novo na nuvem.
- Só vai ao ar depois de prova cega nova, porque muda a busca.
- Testes: `tests/test_busca_em_paralelo.py`, `tests/test_compras_na_memoria.py`, `tests/test_segundo_vetor.py`, `tests/test_vetor_de_sentido.py`,
  `tests/test_compras_para_escolher.py`, `tests/test_juiz_da_base_de_leitura.py` e `tests/test_tela_velocidade.py`.
