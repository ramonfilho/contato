## Sem tag, 23/12/2026 (branch registro-de-rodada-2026-12-23)

- O erro passageiro é tentado de novo até 3 vezes, com pausa de 2, 4 e 8 segundos, por uma regra só (`carga_mapa/rodada.py`). Ela vale nos
  pedidos às funções dos dois bancos, no cliente do Portal Nacional (`carga_mapa/pncp.py`) e na abertura do banco pelos programas do
  contêiner. O erro de dado ou de programa falha na primeira vez. A página do Portal que esgota o tempo continua no teto de antes
  (108 s, e 119 s nos contratos), e a repetição que não cabe no tempo da função não começa.
- A AWS não repete mais a cópia noturna (`maximum_retry_attempts` de 1 para 0).
- Cada rodada de cada função agendada deixa uma linha em `historico_de_execucao_dos_programas_com_custo_e_erro`, com três colunas novas por
  migração: `lidas`, `gravadas` e `tentativas`. As funções gravam pelas operações novas `runs.abrir` e `runs.fechar` da função do banco da
  captação. A linha presa em rodando por mais do dobro do tempo máximo do programa vira falha.
- A cópia noturna grava na linha da rodada as até 50 chaves que faltaram no piloto (item 0.1.19). O texto do erro era cortado em 500 caracteres.
- Dez alarmes novos avisam por e-mail o programa que não rodou (Decisão 212), por volta de US$ 1,00 por mês. Ficam de fora a rotina do plano
  anual (o CloudWatch olha no máximo 7 dias para trás) e a comparação entre fontes (a função do banco é chamada por todos).
- O papel do leitor de pagamentos e do plano, o do catálogo e o do leitor da noite passam a poder chamar a função do banco da captação.
- A carga das fontes e a das fontes fechadas gravam também as linhas lidas e gravadas. A rodada que leu e não gravou nada perdia as duas
  contagens, porque `Itens(0)` vale falso em Python, e isso foi corrigido em `contato/jobs/base.py`.
