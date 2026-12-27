-- Migração do banco do piloto de compras (27/12/2026): a limpeza pode tirar só o dado de teste de uma prova, e nenhuma limpeza leva a nomeação de gente de verdade.
-- Para que serve: a de sempre tira todo e-mail @teste.invalid. Em 27/12/2026 a medida de carga criou 715 usuários, e a limpeza levou junto a Maria, o acesso
-- de teste que o Ramon tinha criado no roteiro.
-- Entrada: o nome da prova, que é o começo do e-mail dos usuários dela. O nome vale inteiro: "carga-1" tira carga-1@ e carga-1-a@, e nunca carga-10@.
-- O que acontece: dentro da mesma transação, os outros usuários de teste ganham um sufixo que a limpeza não conhece, ela roda inteira, com todas as recusas
-- dela, e o sufixo sai. Saída: a mesma contagem da apagar_dado_de_teste().
-- A compra de teste (chave TESTE-) não guarda de que prova é, e sai em qualquer uma das duas.
-- A nomeação de quem aprova (migração 0057) saía junto com quem nomeou. Agora ela fica, sem o nome de quem nomeou, e só sai com quem foi nomeado.
-- Nomeação nova continua levando quem nomeou: a regra da linha dessa tabela só deixa gravar com o usuário da sessão.
-- Quem usa: a operação dado_de_teste.apagar, com o campo prova e sem ele. Como se prova: tests/test_dado_de_teste.py.
ALTER TABLE aprovador_do_documento ALTER COLUMN nomeado_por DROP NOT NULL;
ALTER TABLE aprovador_do_documento DROP CONSTRAINT aprovador_do_documento_nomeado_por_fkey;
ALTER TABLE aprovador_do_documento ADD CONSTRAINT aprovador_do_documento_nomeado_por_fkey FOREIGN KEY (nomeado_por) REFERENCES usuario (id) ON DELETE SET NULL;
DO $$
BEGIN
  EXECUTE format($f$
    CREATE FUNCTION apagar_dado_de_teste(prova TEXT) RETURNS JSONB
      LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
    DECLARE
      da_prova TEXT := rtrim(prova, '-');
      n JSONB;
    BEGIN
      IF length(da_prova) < 4 THEN
        RAISE EXCEPTION 'o nome da prova precisa de 4 letras ou mais: nada foi apagado';
      END IF;
      UPDATE usuario SET email = email || '.fica'
        WHERE email LIKE '%%@teste.invalid' AND NOT (starts_with(email, da_prova || '-') OR starts_with(email, da_prova || '@'));
      n := apagar_dado_de_teste();
      UPDATE usuario SET email = left(email, -5) WHERE email LIKE '%%@teste.invalid.fica';
      RETURN n;
    END
    $c$ $f$, current_schema());
END
$$;
REVOKE EXECUTE ON FUNCTION apagar_dado_de_teste(TEXT) FROM PUBLIC;
