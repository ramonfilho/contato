## Sem tag, 25/12/2026 (branch testes-sem-vizinho-2026-12-25)

- O teste da rodada registrada falhava por acaso no processo do teste do Spark, e travou o GitHub por mais de 35 minutos. Ele trocava o `time.sleep` do
  processo inteiro, e a linha de execução que o Spark deixa ligada enchia a lista de pausas. Agora a troca vale só para o programa em teste
  (`TempoDoModulo`, em `tests/vizinhos.py`), nele e nos outros cinco arquivos que faziam igual.
- A linha de execução que o programa larga sem esperar termina antes do teste seguinte (`esperar_quem_ficou`, no `tests/conftest.py`). Era a causa do
  `test_a_busca_e_o_modelo_lentos_juntos_cabem_no_prazo_e_mostram_as_3_da_busca` falhar por acaso.
- O trabalho do pytest no GitHub ganhou limite de 30 minutos.
- Nada muda no que vai ao ar. Testes: `tests/test_vizinhos.py`, que também barra o próximo teste que trocar o relógio do processo inteiro.
