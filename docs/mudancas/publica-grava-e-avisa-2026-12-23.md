## Sem tag, 23/12/2026 (branch publica-grava-e-avisa-2026-12-23)

- `scripts/publica.py`: cada rodada grava sozinha tudo o que a tela mostra num arquivo, linha por linha e com a hora em cada
  linha, em `estrategia/escritorio_2026-10/dados/publicacoes/` da pasta empregabilidade. O nome traz o número da PR, a data e a
  hora. Pasta que não se grava vira um aviso, e a publicação segue. Senha, chave e token saem do texto antes da gravação.
- Enquanto espera, o programa escreve a cada 25 s o que está esperando e quanto falta. Vale para a CI, o porteiro, a contagem das
  tabelas, a contagem de outra publicação, a rodada de publicação no GitHub, o log dela e a rodada do leitor do Portal. O quanto
  falta vem do limite de cada espera e, na contagem e na publicação, também do tempo que a última levou, guardado em
  `~/.cache/contato/duracoes_da_publicacao.json`.
- O Ctrl+C escreve em uma frase o que continua na nuvem e o comando que retoma, e o programa sai com 130.
- O motivo: em 23/12/2026 o programa ficou minutos sem escrever nada durante a contagem e foi interrompido por parecer travado.
- O que é publicado e conferido não mudou. Testes em `tests/test_publica_tela.py`, sem chamar a nuvem.
