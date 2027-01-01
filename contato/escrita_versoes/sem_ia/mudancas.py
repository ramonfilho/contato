"""Até que mudança da Decisão 382 o programa vai. 0 é a versão sem_ia_2. Serve para medir uma mudança por vez.

1 objeto pelo nome dos itens. 2 motivo do fabricante. 3 nada fora do pedido e fonte certa. 4 perguntas na ordem nova. 5 alterações pequenas. (Até aqui é a sem_ia_3.)
6 o que é exigido vem antes do resto, e o que não é exigido não gasta pergunta (386). 7 lugar e horário da última compra da secretaria. 8 fabricante sem motivo fica à vista (385).
"""
import os

ATE = 3         # as três mudanças da sem_ia_2 ficam sempre ligadas
M = int(os.environ.get('MUDANCAS_382', '8'))
