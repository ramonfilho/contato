## Sem tag, 21/12/2026 (branch tela-com-os-dois-bancos)

- A página Compras parecidas da tela do piloto procura nos dois bancos ao mesmo tempo, o do piloto (Contagem) e o da captação (o Brasil
  inteiro). O pedido que não acha nada nos dois entra na fila da noite (tabela pedido_sem_compra_parecida, migração 0036 do piloto).
- Decisão 66: quando a compra parecida de fora ainda não tem texto, o navegador do servidor baixa a lista de arquivos e o PDF direto do portal
  federal, tira o texto com o pdf.js 4.10.38 (contato/tela_estatica/) e manda à rota POST compras-parecidas/texto, que só aceita com a sessão,
  o JSON do próprio site e o bilhete da compra. O banco guarda o texto em texto_da_compra_de_fora (migração 0036), com quem mandou, até 60 por
  hora de cada usuário e nunca por cima de texto que já existe, e o próximo servidor recebe o começo do texto na página. A noite grava por
  cima do texto do navegador (texto_de_fora.gravar_da_noite e texto_de_fora.quais_tem).
- Portal recusando ou fora: o aviso diz o motivo na hora, sem pausa, e o botão Tentar de novo baixa outra vez. A baixa na hora pela função dos
  leitores, a trava "leitor" dividida com a noite, a espera de 90 s do leitor da noite e as pausas de 7 dias e de 30 minutos saíram, e
  contato/leitor_da_noite.py volta a ser o da main.
