-- Migração 0043 do banco do piloto de compras de Contagem (23/12/2026): a decisão do tribunal ganha as duas origens do modelo forte.
-- NÚMERO: o próximo livre na main depois da 0042. Outra PR aberta com o mesmo número é renumerada na publicação, e nada no conteúdo
-- depende do número.
--
-- Para que serve: o Ramon mandou rotular de novo, com o modelo mais forte, as decisões que o Sonnet 5.5 tinha rotulado (23/12/2026: "rotule
-- as decisões aqui com o modelo mais forte, com o framework necessário para obter a maior assertividade no Fable 5.2."). O rótulo novo
-- precisa dizer de onde veio: três leituras iguais do Fable 5.2 ou, quando elas divergiram, a quarta leitura dele.
-- O que acontece: a lista fechada da coluna como_causa é refeita com os dois valores. Nenhuma linha é mudada aqui. Quem troca os rótulos é
-- contato/rotulos_das_decisoes.py, chamado pela função da migração logo depois.
ALTER TABLE decisao_do_tribunal DROP CONSTRAINT decisao_do_tribunal_como_causa_check;

ALTER TABLE decisao_do_tribunal ADD CONSTRAINT decisao_do_tribunal_como_causa_check CHECK (como_causa IN (
  '', 'regra', 'regra (texto da tese)', 'regra (frase confirmada sem classe)', 'leitura', 'modelo',
  'modelo (Fable 5.2, três leituras)', 'modelo (Fable 5.2, quarta leitura)'));
