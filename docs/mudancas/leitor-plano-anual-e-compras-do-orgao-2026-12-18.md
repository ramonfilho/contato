## Sem tag, 18/12/2026 (branch leitor-plano-anual-e-compras-do-orgao-2026-12-18)

- Entram o leitor do plano anual de contratações de um órgão (`contato/plano_anual.py`), o leitor das compras que um órgão
  publicou desde uma data (`contato/compras_do_orgao.py`), a gravação delas no banco do piloto com o histórico de mudança
  do plano (`contato/banco_do_piloto.py`, esquema em `contato/esquema_do_piloto/`) e a rotina anual e mensal
  (`contato/rotina_do_piloto.py`). São os passos 9, 10 e 11 do sistema 1 do piloto de compras. O órgão é o CNPJ que se
  passa: nenhum programa traz o nome de uma cidade.
- `carga_mapa/pncp.py` ganha `montar_url_pca`, `montar_url_compras_do_orgao` e `Cliente.ler_url`, o mesmo pedido com
  intervalo de 3 s e novas tentativas para qualquer endereço de consulta. `Cliente.pagina` passa a chamá-lo e a mensagem de
  erro dele não muda.
- Medido no Portal em 18/12/2026 (3 pedidos, com pausa entre eles): a consulta do plano recusa janela de mais de 365 dias
  (HTTP 422), a página tem 500 itens e o plano passa de uma página para a outra (915 itens em 2 páginas, 335 do plano de
  2025 e 580 do de 2026, R$ 1.643.502.889,79), 427 dos 580 itens de 2026 vêm sem a unidade requisitante, e a lista de compras
  por CNPJ levou 55 s para 50 compras de pregão eletrônico (70 no total da modalidade em 2026).
- Os testes usam essas respostas gravadas (`tests/fixtures/portal_orgao/`): 580 itens do plano, 335 do de 2025 e 50
  compras. Nada foi publicado, migrado nem provado na nuvem. O banco do piloto, a pasta de migrações dele e a função
  da nuvem que chamará estas peças (passo 2) ainda não existem, e o relógio da rotina também não. Este ramo não muda
  permissão, papel nem agenda da AWS.
