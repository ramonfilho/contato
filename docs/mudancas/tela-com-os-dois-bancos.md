## Sem tag, 21/12/2026 (branch tela-com-os-dois-bancos)

- A página Compras parecidas da tela do piloto procura nos dois bancos ao mesmo tempo, o do piloto (Contagem) e o da captação (o Brasil
  inteiro). O pedido que não acha nada nos dois entra na fila da noite (tabela pedido_sem_compra_parecida, migração 0036 do piloto).
- Decisão 66: quando a compra parecida de fora ainda não tem texto, o navegador do servidor baixa a lista de arquivos e o PDF direto do portal
  federal, tira o texto com o pdf.js 4.10.38 (contato/tela_estatica/) e manda à rota POST compras-parecidas/texto, que só aceita com a sessão,
  o JSON do próprio site e o bilhete daquele arquivo (assinado com a sessão, a compra e o número do arquivo). O banco guarda o texto em
  texto_da_compra_de_fora (migração 0036) como linha de quem mandou, até 60 por hora de cada usuário, nunca por cima de texto que já existe e
  nunca no arquivo que a noite já leu. O texto do navegador só volta ao servidor que o mandou, e o texto que a noite leu vale para todos e
  passa na frente (texto_de_fora.gravar_da_noite). A noite conta como lida só a chave que ela mesma leu, e a que só tem texto de navegador
  aparece como pedida (texto_de_fora.quais_tem). O redator e qualquer leitor futuro leem só por texto_de_fora.texto_conferido, que devolve
  só o texto da noite (conferência de 21/12/2026: um usuário logado podia guardar texto falso para todos).
- A espera da parte de fora com ?esperar=1, e na rota que o script pede, caiu de 9 para 3 s (critério do Ramon: "dependendo do pedido do
  servidor, 3 segundos é até aceitável. 1 é o máximo ideal").
- Portal recusando ou fora: o aviso diz o motivo na hora, sem pausa, e o botão Tentar de novo baixa outra vez. A baixa na hora pela função dos
  leitores, a trava "leitor" dividida com a noite, a espera de 90 s do leitor da noite e as pausas de 7 dias e de 30 minutos saíram, e
  contato/leitor_da_noite.py volta a ser o da main.
