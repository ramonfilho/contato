## Sem tag, 02/01/2027 (branch entrar-cai-em-compras-2027-01-02)

**Depois de entrar, a pessoa cai em Compras, com a última compra dela no alto (Decisão 417, Ramon, 02/01/2027, às 08:34: "417: sim").**

- A última compra que ela abriu vem primeiro, em Sua última compra, mesmo quando está com outra pessoa (`listar` em `contato/compra_em_andamento.py`). Com filtro, a lista é só a que ela pediu.
- A sessão que acaba no meio de uma compra leva a Compras, com essa compra no alto (`/compras?alto=N`). O texto que ela não enviou espera na página dessa compra, e não entra no formulário de outra (`contato/tela_estatica/interface.js`).
- Quem abre o link de uma compra estando fora do sistema entra e cai nessa compra (`_depois_de_entrar` em `contato/tela_do_piloto.py`). A senha errada no caminho e a espera do sistema fora do ar não perdem o link.
- O link só vale para as páginas de uma compra deste sistema. Outro endereço cai em Compras. A compra de outra secretaria responde como a que não existe.
- A aba diz qual dos dois casos é: o campo `caiu` da entrada sai ligado quando ela já mostrava aquela compra, ou quando o clique saiu de uma página do sistema.
- Sem migração. Nos segundos em que só a tela é nova, a lista abre sem a compra no alto.
- Este ramo já traz o PR 535 e o PR 460 (senha esquecida), que mudam as mesmas linhas da entrada.
