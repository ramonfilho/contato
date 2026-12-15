## Sem tag, 15/12/2026 (branch deploy-mais-rapido-2026-12-15)

- A seção de cada PR no histórico passa a morar num arquivo próprio, `docs/mudancas/<ramo>.md`, em vez do topo do
  `CHANGELOG.md`. Até aqui toda PR escrevia de 13 a 28 linhas depois da linha 4 do mesmo arquivo, e a segunda PR a
  entrar conflitava sempre. O `CHANGELOG.md merge=union` no `.gitattributes` foi testado no GitHub em 15/12/2026 (PRs
  de teste 143, 144 e 145, fechadas) e o GitHub marcou conflito nas três, então ele não entrou.
- `python scripts/junta_mudancas.py` põe as seções de `docs/mudancas/` no topo do `CHANGELOG.md`, a que entrou por
  último na linha principal em cima, e apaga os arquivos. `python scripts/junta_mudancas.py mover` é para a PR aberta
  antes desta mudança: leva a seção que o ramo escreveu no topo para o arquivo do ramo e devolve o `CHANGELOG.md`.
- O teste `tests/test_mudancas.py` reprova o ramo que muda as seções do `CHANGELOG.md` sem ser pela junção, e a
  mensagem traz o comando que conserta.
- A CI roda a suíte em paralelo (`pytest-xdist`, um trabalhador por núcleo do runner, os testes do mesmo arquivo no
  mesmo trabalhador). Em série a suíte levava 4 min 22 s na CI (mediana de 15/12/2026) e 154 s no Mac.
- Os 26 testes de `tests/test_busca_dos_termos_refeita.py` ganham a marca `em_serie` e rodam depois, sozinhos. O caminho
  curto da busca guarda a transação aberta mais antiga do servidor Postgres inteiro, e um teste de outro trabalhador
  com transação aberta fazia a conta de publicações refeitas dobrar (2 falhas em 4 rodadas paralelas). A cobertura das
  duas rodadas é somada, e o piso de 60% é conferido na soma.
