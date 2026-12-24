## Sem tag, 23/12/2026 (branch aviso-norma-de-fora-2026-12-23)

- A chave `aviso_de_norma_de_fora` (AVISO_DE_NORMA_DE_FORA na tarefa do leitor da noite) passa a ligada, pela Decisão 214.
- Conferido antes: com a chave ligada, o código anterior avisaria em toda varredura as normas de fora citadas e não guardadas, entre elas
  as 9 federais da Decisão 106. Agora cada norma de fora avisa uma vez só. As já avisadas ficam em `normas_de_fora_avisadas`, no
  `varredura.json` do estado, e a mesma norma escrita sem o ano ou sem a esfera não conta como nova.
- O aviso traz a lista inteira, porque a norma não volta a ser avisada. A varredura que para num bloqueio não gasta o aviso.
- O relatório da noite traz `normas_de_fora_novas`. O aviso dos decretos de Contagem citados e fora da base
  também sai uma vez só por decreto, com a lista inteira e na mesma memória (Decisão 217.7). Antes, os 13 de hoje avisavam a cada 30 dias.
- Nenhum banco, tabela, migração nem mecanismo novo na nuvem. Testes em `tests/test_normas_atualizacao.py`.
