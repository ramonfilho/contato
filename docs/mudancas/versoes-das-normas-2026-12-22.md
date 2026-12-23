## Sem tag, 22/12/2026 (branch versoes-das-normas-2026-12-22)

- Migração `0042_versoes_e_citadas_das_normas.sql` do banco de compras (Decisões 104, 105 e 106): a tabela `norma_artigo_anterior`, a
  coluna `norma.conferida_em` e a tabela `norma_citada`.
- `normas.gravar` guarda a linha de um artigo na `norma_artigo_anterior` antes de trocá-la, com o dia em que ela entrou (`vista_desde`)
  e o dia em que foi trocada (`substituida_em`). Antes o texto anterior era sobrescrito no banco.
- A varredura mensal dos decretos, que já relê todas as normas guardadas com link no portal, passa a mandar à operação nova
  `normas.releitura` as normas que leu (o dia vira `conferida_em`) e as normas citadas e fora da base, com quem cita.
- `normas.buscar` traz `anteriores` quando `incluir_antigas` é verdadeiro, e `citada_nao_guardada` quando a norma pedida é citada nos
  decretos e não está na base. `normas.estado` traz `conferida_em` e `citadas_nao_guardadas`.
- `prova.versoes_das_normas` prova a gravação da versão no banco do ar numa transação que termina sempre desfeita.
- Testes: `tests/test_versoes_e_citadas_das_normas.py`.
