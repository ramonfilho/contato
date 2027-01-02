## Sem tag, 02/01/2027 (branch pagina-do-pedido-rodadas-2027-01-02)

- Na página do pedido, a compra que está sem modelo diz quem escolheu seguir assim e quando (`contato/modelo_em_tres.py`, `por_que_sem`).
- Enquanto o estudo técnico não começou a ser escrito, as três compras parecidas continuam na página, com "Seguir sem modelo" marcado. Escolher uma e avançar grava a troca. Quem deixa como está não grava nada de novo.
- No Editar pedido, a unidade gravada que não está na lista da tela continua marcada, e a linha em que a pessoa não mexe não vira "unidade" (`contato/tela_visual.py` e `contato/tela_do_piloto.py`).
- A página do pedido termina com o histórico da compra, também quando ela é só de leitura (`contato/tela_do_complemento.py`).
- Depois dos preços, a verba que ninguém escolheu vem aberta na página do pedido. O link "Escolher a verba" saiu. Ela é gravada pela mesma operação de antes (`complemento.trocar_verba`).
- A etapa Pedido só fica verde com tudo preenchido, também na lista de compras e no painel Etapas. Para isso a lista lê quem pede em `campo_da_compra`, dentro da mesma regra de acesso por linha (`contato/compra_em_andamento.py`, `listar`).
- Nenhum banco, tabela, migração ou recurso novo na nuvem.
