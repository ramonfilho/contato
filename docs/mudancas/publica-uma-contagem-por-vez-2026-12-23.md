## Sem tag, 23/12/2026 (branch publica-uma-contagem-por-vez-2026-12-23)

- `scripts/publica.py`: há uma contagem das tabelas por vez (a operação `estado` da função `carga-mapa-migracao`). Antes de chamar, o
  programa espera a execução que já está em curso na função, lida no registro dela (START sem REPORT), e a de outro `publica.py` do mesmo
  Mac, por um arquivo de vez em `~/.cache/contato/`. A chamada sai uma vez só e espera a resposta até o limite da função (900 s).
- Contagem que não termina no limite, função que não desocupa em 32 minutos ou registro que não se lê param a publicação com o motivo. O
  programa não chama de novo.
- O motivo: em 23/12/2026 a contagem passou de 60 s. O comando `aws` desistia em 60 s e repetia sozinho até 3 vezes, enquanto cada execução
  seguia na nuvem por até 900 s. Dez contagens ao mesmo tempo zeraram o crédito de leitura do disco do banco.
- O que é contado não mudou: todas as tabelas, com contagem exata, antes e depois da publicação.
- Testes em `tests/test_publica_contagem.py`, um deles com o comando `aws` de verdade contra um servidor local lento.
