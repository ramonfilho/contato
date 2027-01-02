## Sem tag, 02/01/2027 (branch entrar-cai-em-compras-2027-01-02)

**Espera o sim do Ramon: depois de entrar, a pessoa cai sempre em Compras, com a última compra dela no alto.**

- A entrada não leva mais à página em que a pessoa estava, nem quando a sessão acaba sozinha (`/entrar` em `contato/tela_do_piloto.py`). O link de uma compra num e-mail também passa por Compras, se ela não estiver dentro do sistema.
- A última compra que ela abriu vem primeiro, em Sua última compra, mesmo quando está com outra pessoa (`listar` em `contato/compra_em_andamento.py`). Com filtro, a lista é só a que ela pediu.
