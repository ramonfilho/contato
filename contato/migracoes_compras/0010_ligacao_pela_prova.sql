-- Migração 0010 do banco do piloto de compras de Contagem (18/12/2026): a ligação da linha do plano à compra e ao contrato só pela
-- prova escrita (item 9 do sistema 1, pacote 3, contato/ligacao_pela_prova.py). Mexe só na tabela ligacao_do_plano_anual (migração 0005),
-- que na nuvem ainda está vazia. A 0009 é da PR 171 (leitor dos documentos das compras) e precisa estar aplicada antes.
--
-- 1- como ganha "edital" (o plano e o item que o edital cita) e "grupo" (o código da futura contratação que o edital cita).
-- 2- prova: de onde veio a ligação (o documento, o número e a regra), em JSON. O banco recusa a linha de "edital" ou "grupo" sem ela.
-- 3- vigente: o papel da nuvem só tem SELECT, INSERT e UPDATE (nada de DELETE), então a ligação que a prova de hoje não sustenta mais
--    fica com vigente = falso e deixa de contar nos painéis, sem apagar.
ALTER TABLE ligacao_do_plano_anual DROP CONSTRAINT ligacao_do_plano_anual_como_check;
ALTER TABLE ligacao_do_plano_anual ADD CONSTRAINT ligacao_do_plano_anual_como_check
    CHECK (como IN ('identificador', 'edital', 'grupo', 'comparacao', 'modelo'));
ALTER TABLE ligacao_do_plano_anual ADD COLUMN prova TEXT;
ALTER TABLE ligacao_do_plano_anual ADD COLUMN vigente BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE ligacao_do_plano_anual ADD CONSTRAINT ligacao_do_plano_anual_prova_check
    CHECK (como NOT IN ('edital', 'grupo') OR COALESCE(prova, '') <> '');
