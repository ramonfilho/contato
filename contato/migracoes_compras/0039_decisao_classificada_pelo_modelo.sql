-- Migração 0039 do banco do piloto de compras de Contagem (22/12/2026): a decisão do tribunal ganha a origem "modelo" da causa.
-- NÚMERO: 0039, o próximo livre na main depois da 0038 (vetor de sentido da compra, PR 259).
--
-- Para que serve: o classificador das decisões novas (contato/classificador_das_decisoes.py, Decisão 101 de 22/12/2026) tem duas partes,
-- a regra da carga e o modelo barato. A causa que o modelo dá precisa de uma origem própria, separada da regra e da leitura feita na carga,
-- para quem usa a tabela saber quem leu. A lista de exigências (contato/exigencias_das_decisoes.py) já usa só a causa da leitura da carga, feita por modelo.
-- O que acontece: a lista fechada de origem mora na conferência decisao_do_tribunal_como_causa_check, escrita na 0027 junto da coluna,
-- e por isso a conferência é refeita com o valor novo. Nenhuma linha é copiada, apagada nem regravada.
-- Saída: a mesma tabela, que a atualização das decisões no leitor da noite (contato/atualizacao_da_noite.py) preenche.
ALTER TABLE decisao_do_tribunal DROP CONSTRAINT decisao_do_tribunal_como_causa_check;

ALTER TABLE decisao_do_tribunal ADD CONSTRAINT decisao_do_tribunal_como_causa_check CHECK (como_causa IN (
  '', 'regra', 'regra (texto da tese)', 'regra (frase confirmada sem classe)', 'leitura', 'modelo'));
