## Sem tag, 23/12/2026 (branch rotulos-das-onze-2026-12-23)

- Migração `0045_rotulos_das_decisoes_de_texto_completado.sql` do banco do piloto (item 0.1.8): 11 decisões do Tribunal de Contas de Minas
  estavam guardadas com a ementa cortada e foram relidas pelo Fable 5.2 com o texto inteiro. Em 4 muda o grupo ou a classe (Denúncias
  1153128, 1170858 e 1170947 e Representação 1185003), em 3 mudam a passagem ou a origem, e em 4 nada muda. O arquivo
  `contato/dados/rotulos_das_decisoes_do_modelo_forte.jsonl` recebe o mesmo conteúdo.
- Nenhuma tabela nova: o rótulo já mora em `decisao_do_tribunal`. A lista de exigências não muda.
