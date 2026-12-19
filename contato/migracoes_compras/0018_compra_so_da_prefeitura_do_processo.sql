-- Migração do banco do piloto de compras (19/12/2026): a compra publicada só se liga ao processo da prefeitura dona dela.
-- AVISO DE NÚMERO: escrita como 0018 porque a main vai até a 0017 (a do catálogo federal em lotes). Outros ramos abertos também
-- usam 0018, e a fila de publicação renumera (nada no conteúdo depende do número).
-- O problema: compra_publicada_do_orgao não diz de que prefeitura é, e a regra de ligar (migração 0014) só conferia o papel
-- central e o processo visível. O central de uma segunda prefeitura ligaria ao processo dele uma compra de outra e leria os dados.
-- O caminho que já liga órgão a cliente é orgao_do_cliente (migração 0011), pelo CNPJ. A lista não diz de que prefeitura é, porque
-- o banco do piloto tem um cliente só. A prefeitura dona dela passa a ser marcada no cadastro (dona_da_lista_de_orgaos), e o banco
-- aceita uma só, até a lista ganhar a coluna da prefeitura quando houver um segundo cliente.
-- Regra nova: a compra cabe no processo quando o CNPJ dela está incluído na lista de órgãos e a secretaria do processo é da
-- prefeitura dona da lista. Prefeitura sem a marca (a de teste, por exemplo) não liga compra nenhuma.

ALTER TABLE prefeitura ADD COLUMN dona_da_lista_de_orgaos BOOLEAN NOT NULL DEFAULT false;
CREATE UNIQUE INDEX uma_prefeitura_dona_da_lista_de_orgaos ON prefeitura (dona_da_lista_de_orgaos) WHERE dona_da_lista_de_orgaos;

-- O papel compras_acesso não lê compra_publicada_do_orgao nem orgao_do_cliente, então a conferência roda com os direitos do dono,
-- numa função que só responde verdadeiro ou falso. O search_path fica preso ao esquema do piloto.
DO $$
BEGIN
  EXECUTE format($f$
    CREATE FUNCTION compra_e_da_prefeitura_do_processo(chave TEXT, processo_alvo INTEGER) RETURNS BOOLEAN
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
        SELECT EXISTS (
          SELECT 1 FROM compra_publicada_do_orgao c
          JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao AND o.situacao = 'incluido'
          JOIN processo p ON p.id = processo_alvo
          JOIN secretaria s ON s.id = p.secretaria_id
          JOIN prefeitura f ON f.id = s.prefeitura_id AND f.dona_da_lista_de_orgaos
          WHERE c.chave_origem = chave)
      $c$ $f$, current_schema());
END
$$;
REVOKE EXECUTE ON FUNCTION compra_e_da_prefeitura_do_processo(TEXT, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION compra_e_da_prefeitura_do_processo(TEXT, INTEGER) TO compras_acesso;

DROP POLICY so_o_central_liga_a_compra_publicada ON compra_publicada_do_processo;
CREATE POLICY so_o_central_liga_compra_da_propria_prefeitura ON compra_publicada_do_processo FOR INSERT TO compras_acesso
  WITH CHECK (compras_variavel('app.papel') = 'central'
              AND usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = compra_publicada_do_processo.processo_id)
              AND compra_e_da_prefeitura_do_processo(chave_compra, processo_id));
