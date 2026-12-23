## Sem tag, 23/12/2026 (branch publica-chama-o-leitor-2026-12-23)

- `scripts/publica.py`: assim que a publicação termina, o programa chama uma rodada do leitor `carga-mapa-laco-pncp` e confere essa
  rodada, com a mesma conferência de antes. Até aqui ele esperava a rodada do relógio, que começa a cada 15 minutos. No lote 6 foram
  mais de 11 minutos de espera por uma rodada de 28 s.
- A chamada só sai com espaço livre: ele parado, a rodada cabendo antes da do relógio, e o leitor lento dos contratos
  antigos parado até lá. A rodada a mais muda a hora que o leitor lento lê para se afastar (`carga_mapa/vez.py`), e uma recusa do Portal
  dobra a pausa dele, que não cai sozinha.
- A chamada direta não prova o relógio. O programa lê antes se ele segue ligado e chama a função certa, e reprova quando chama outra. A
  PR que muda `laco.tf`, `main.tf` da carga ou o teto dos serviços continua esperando a rodada do relógio.
- `scripts/caminho_do_leitor.py`: arquivo novo de `contato/dados/` que nenhum módulo do leitor nomeia deixou de fazer a publicação
  esperar. A regra antiga olhava a palavra "dados" no texto dos módulos, e segurou os lotes 4 e 5 de 23/12/2026 sem motivo.
- Sem espaço, com o relógio desligado, com o registro que não se lê ou com a chamada que falha, o programa espera o relógio como antes.
- Nenhuma permissão nova: o perfil `agentes` já chama a função (conferido com `--invocation-type DryRun`, que não a executa).
- Testes em `tests/test_publica_leitor.py`, com o leitor simulado.
