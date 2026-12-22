## Sem tag, 22/12/2026 (branch alarme-de-erro-volta-em-minutos)

- Os 11 alarmes que ligam com 1 erro numa janela só passam a olhar janelas de 5 minutos em vez de 1 hora (Decisão 95 do chat do Escritório). São os 9 do bloco `funcao_com_erro` de `carga_mapa/terraform/alerta.tf`, o `prorrogacao_com_erro` e o `leitura_do_modelo_com_erro`.
- O motivo é medido: com 1 hora, o alarme do catálogo ligou pelo erro das 13:09 de 22/12/2026 e só voltou ao normal sozinho às 16:11. Enquanto ele fica ligado, uma falha nova não manda e-mail.
- Com 5 minutos o mesmo erro prende o alarme uns 15 minutos. O preço não muda, porque o alarme continua de resolução padrão.
- Os alarmes que pedem 2 pontos (laço, reserva, histórico, leitor lento e outras modalidades) ficam como estão.
- O teste novo `test_todo_alarme_que_liga_com_um_erro_so_olha_janelas_de_5_minutos` (em `tests/test_alarmes.py`) falha quando um alarme de 1 erro volta a usar 1 hora.
