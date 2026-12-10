-- Migração 0011 (10/12/2026): a tabela antiga compra sai do banco.
--
-- A tabela compra (migração 0003) recebeu as compras do Portal Nacional de 16/11 a 10/12/2026. A tabela publicacao
-- (migração 0006) guarda as mesmas compras desde 08/12/2026, com a etapa compra, e a migração 0010 copiou para ela as
-- que só existiam na antiga. Em 10/12/2026 o leitor de 15 minutos deixou de gravar na antiga, e nenhum programa a lê.
--
-- A trava: a migração só apaga quando toda linha da tabela compra tem a mesma compra na publicacao, pela chave do
-- Portal (numero_controle numa, chave_origem na outra, com a fonte pncp). Se faltar uma única, o bloco levanta erro,
-- a transação da migração volta atrás e a tabela fica como estava. Nenhuma linha da publicacao é tocada.

DO $$
DECLARE
  faltam BIGINT;
BEGIN
  SELECT COUNT(*) INTO faltam
  FROM compra c
  WHERE NOT EXISTS (SELECT 1 FROM publicacao p WHERE p.fonte = 'pncp' AND p.chave_origem = c.numero_controle);
  IF faltam > 0 THEN
    RAISE EXCEPTION 'a migracao 0011 nao apaga a tabela compra: % compras dela nao estao na publicacao', faltam;
  END IF;
END $$;

DROP TABLE compra;
