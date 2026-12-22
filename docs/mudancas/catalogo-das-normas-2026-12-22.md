## Sem tag, 22/12/2026 (branch catalogo-das-normas-2026-12-22)

Segundo dos três pacotes do catálogo das normas com versões por data (Decisão 104). Depende da migração 0040 (ramo normas-esfera-e-tipos-2026-12-22).

- A migração `0041_catalogo_das_normas.sql` cria a tabela `norma`, uma linha por norma guardada (esfera, tipo, número, ano), com artigos, versões, a situação da norma inteira (`vigente`, `revogada` ou `revogada_em_parte`), `revogada_por` e `mudou_em`, e preenche com o que já está na `norma_artigo`.
- `contato/normas_por_artigo.py`: `gravar` chama `refazer_catalogo` na mesma transação para as normas do lote, e devolve `normas_do_catalogo` (linhas do catálogo que nasceram ou mudaram). `estado_do_catalogo` conta normas e artigos por esfera e situação. `buscar` traz `situacao_da_norma` em cada artigo.
- `contato/lambdas/compras_banco.py`: operação nova `normas.estado` (só `usuario_id`, só leitura), e `normas.gravar` devolve também `normas_do_catalogo`.
- Ficam de fora, porque dependem de perguntas abertas: as normas citadas e não guardadas no catálogo, a fonte e o código da norma na fonte federal, e a data da última conferência sem mudança.
- Testes em `tests/test_catalogo_das_normas.py`, inclusive a igualdade entre o preenchimento da migração e o da gravação.
