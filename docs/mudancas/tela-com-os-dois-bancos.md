## Sem tag, 21/12/2026 (branch tela-com-os-dois-bancos)

- A página Compras parecidas da tela do piloto procura nos dois bancos ao mesmo tempo, o do piloto (Contagem) e o da captação (o Brasil
  inteiro), e dispara a baixa do arquivo na hora quando a compra parecida ainda não tem o texto do edital lido. A mesma compra não redispara
  a baixa por 120 s, compra sem texto legível espera 7 dias, e a recusa do portal grava pausa de 30 minutos (migração 0036 do piloto, com as
  tabelas pedido_sem_compra_parecida e tentativa_de_baixa_na_hora).
- A baixa na hora e as rodadas da noite pegam a mesma trava "leitor", e o leitor da noite das 00:30 (contato/leitor_da_noite.py) passa a esperar
  até 90 s pela baixa soltar a trava, com a função pegar_a_trava da função dos leitores. Se a espera estoura, a noite não lê nada nessa etapa e
  tenta de novo na noite seguinte.
