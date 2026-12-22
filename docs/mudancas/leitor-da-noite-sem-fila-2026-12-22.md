## Sem tag, 22/12/2026 (branch leitor-sem-fila-2026-12-22)

- A etapa desligada da fila dos pedidos sem nada parecido (item 0.1.13) saiu do leitor da noite das 00:30
  (`contato/leitor_da_noite.py`): o ponto de entrada `atender_fila`, a função `fila_nao_ligada`, o teto `TEMPO_DA_FILA_S` e a chave
  "fila" do resultado. Frase do Ramon, 22/12/2026 às 15:33:01: "Fila de pedidos: eu nunca aceitei essa arquitetura."
- A etapa nunca rodou no ar (saía sempre com "nao_ligada"), nenhuma tabela nem operação da fila existe na main, e nada lia a chave
  "fila" do resultado. O tempo total da noite continua 6.300 s, o default do Terraform, e os 5 minutos que eram da fila ficam de folga.
  O Terraform não mudou: as descrições de `compras_leitura_de_imagem.tf` ainda citam a fila e saem no próximo pacote que mexer nele.
