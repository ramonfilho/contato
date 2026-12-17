## Sem tag, 17/12/2026 (branch aviso-so-se-a-carga-falhar-2026-12-17)

**O chat do Escritório só recebe aviso do arquivo novo quando a carga da fonte fechada falha ou não roda.** Ordem do Ramon,
17/12/2026: "O aviso é só se falhar, não que precise de conferência."

- Quando o Mac baixa um pacote que mudou, `contato/aviso_do_arquivo_novo.py` abre só uma pendência em
  `~/.claude/avisos/conferencia_ativos.json`, que o lembrete do chat não lê. Antes nascia uma linha no chat pedindo
  conferência.
- A rodada seguinte do Mac lê o `carga.json` (perfil `agentes`, sem permissão nova). Gravou: a pendência sai, sem linha.
  Falhou ou não rodou: nasce a linha `<fonte>_arquivo_novo` em `ativos.json`, com o que falhou e o dia.
- O aviso de rotina parada (2 dias no chat, 3 por e-mail) não mudou. Nada de terraform, permissão, papel, agenda ou código da
  carga das 21:00 mudou.
- Testes: gravou (nenhuma linha), falhou (linha de falha) e não rodou (linha de não rodou), em
  `tests/test_aviso_do_arquivo_novo.py` e `tests/test_tce_download.py`.
