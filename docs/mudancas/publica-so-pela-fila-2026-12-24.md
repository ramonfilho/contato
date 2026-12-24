## Sem tag, 24/12/2026 (branch publica-so-pela-fila-2026-12-24)

- O `scripts/publica.py` só publica quando o roteiro da fila (`roda_lote_fila.sh`) o chama. O roteiro confere o veredito e a medida de cada pacote do lote, e
  quem chamava o programa direto passava por fora dessa conferência. Chamado direto, ele sai com 1 antes de falar com o GitHub ou com a AWS.
- O `--sem-merge` continua direto: ele só confere a PR que já entrou e nunca faz o merge.
- A frase do Ctrl+C passa a dizer como retomar: antes do merge, pelo roteiro da fila, e depois dele, com o `--sem-merge`.
- O merge feito pelo GitHub ou pelo `scripts/feature-finish.sh` continua publicando sem o roteiro, porque a publicação sai de todo commit que entra na `main`.
- O caminho de emergência para voltar atrás sem o roteiro fica escrito no `docs/runbook.md`, na seção "Publicar e conferir a publicação".
- Nada muda na nuvem. Testes: `tests/test_publica_pela_fila.py` e `tests/test_publica_tela.py`.
