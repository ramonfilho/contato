-- Migração do banco do piloto de compras (27/12/2026): a limpeza pode tirar só o dado de teste de uma prova.
-- Para que serve: a de sempre tira todo e-mail @teste.invalid. Em 27/12/2026 a medida de carga criou 715 usuários, e a limpeza levou junto a Maria, o acesso
-- de teste que o Ramon tinha criado no roteiro.
-- Entrada: o começo do e-mail dos usuários da prova. O que acontece: dentro da mesma transação, os outros usuários de teste ganham um sufixo que a limpeza
-- não conhece, ela roda inteira, com todas as recusas dela, e o sufixo sai. Saída: a mesma contagem da apagar_dado_de_teste().
-- A compra de teste (chave TESTE-) não guarda de que prova é, e sai em qualquer uma das duas.
-- Quem usa: a operação dado_de_teste.apagar com o campo prova. Como se prova: tests/test_dado_de_teste.py.
DO $$
BEGIN
  EXECUTE format($f$
    CREATE FUNCTION apagar_dado_de_teste(prova TEXT) RETURNS JSONB
      LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
    DECLARE
      n JSONB;
    BEGIN
      UPDATE usuario SET email = email || '.fica' WHERE email LIKE '%%@teste.invalid' AND NOT starts_with(email, prova);
      n := apagar_dado_de_teste();
      UPDATE usuario SET email = left(email, -5) WHERE email LIKE '%%@teste.invalid.fica';
      RETURN n;
    END
    $c$ $f$, current_schema());
END
$$;
REVOKE EXECUTE ON FUNCTION apagar_dado_de_teste(TEXT) FROM PUBLIC;
