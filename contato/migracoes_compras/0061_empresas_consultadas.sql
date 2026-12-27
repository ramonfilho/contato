-- Migração do banco do piloto de compras (27/12/2026): as empresas consultadas na pesquisa de preços.
-- A 0059 é a da vez do redator e a 0060 é a da segurança, que chegam pelos pacotes delas. Até lá os testes completam as duas (tests/migracoes_reservadas.py).
--
-- Para que serve: o decreto municipal 826/2023 (art. 5º, § 2º, IV) pede, no processo, a relação das empresas que foram consultadas e não mandaram o preço.
-- Cada linha é o que a pessoa fez: anotou a empresa que recebeu o pedido, ou desfez a anotação. Nada é apagado nem trocado, como nas outras tabelas da pesquisa.
-- Se a empresa respondeu não fica aqui: a resposta é a cotação que já mora em acao_na_pesquisa_de_precos, e a leitura junta as duas (contato/empresas_consultadas.py).

CREATE TABLE consulta_a_empresa (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id) ON DELETE CASCADE,
  item_id INTEGER NOT NULL REFERENCES item_do_pedido (id) ON DELETE CASCADE,
  acao TEXT NOT NULL CHECK (acao IN ('consultou', 'desfez')),
  empresa TEXT CHECK (length(btrim(empresa)) BETWEEN 2 AND 160),
  cnpj TEXT CHECK (cnpj ~ '^[0-9A-Z]{12}[0-9]{2}$'),
  dia DATE,                                          -- o dia em que o pedido de preço foi mandado
  consulta_id INTEGER REFERENCES consulta_a_empresa (id) ON DELETE CASCADE,   -- a anotação desfeita
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  feita_em TEXT NOT NULL,
  CHECK ((acao = 'consultou') = (num_nonnulls(empresa, dia) = 2)),
  CHECK ((acao = 'desfez') = (consulta_id IS NOT NULL))
);
CREATE INDEX idx_consulta_por_processo ON consulta_a_empresa (processo_id, item_id, id);

ALTER TABLE consulta_a_empresa ENABLE ROW LEVEL SECURITY;
CREATE POLICY ve_a_consulta_do_processo_que_ve ON consulta_a_empresa FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = consulta_a_empresa.processo_id));
CREATE POLICY consulta_so_no_processo_que_ve ON consulta_a_empresa FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM item_do_pedido i WHERE i.id = consulta_a_empresa.item_id AND i.processo_id = consulta_a_empresa.processo_id));

GRANT SELECT ON consulta_a_empresa TO compras_acesso;
GRANT INSERT (processo_id, item_id, acao, empresa, cnpj, dia, consulta_id, usuario_id, feita_em) ON consulta_a_empresa TO compras_acesso;

-- A trava do próprio banco (27/12/2026). O programa já confere a vez e o valor fechado antes de gravar (contato/pesquisa_de_precos.py, na_vez), e aqui o banco recusa também, para quem
-- chegar por outro caminho. O que a pessoa faz só entra na etapa dos preços, antes de enviar ou depois de devolvida, e por quem faz a parte da secretaria: ela mesma, ou o setor de
-- compras na compra que ele abriu. O preço que o sistema acha entra antes disso também, e para de entrar quando a pesquisa é enviada ou a etapa passa.
DO $fora$
BEGIN
  EXECUTE format($f$
    CREATE FUNCTION trava_da_pesquisa_de_precos() RETURNS TRIGGER
      LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
    DECLARE
      passo_dos_precos CONSTANT INTEGER := (SELECT passo FROM etapa_do_processo WHERE slug = 'pesquisa-de-precos');
      movimento RECORD;
      compra RECORD;
      ultima TEXT;
      pode BOOLEAN;
    BEGIN
      SELECT m.id, m.para_etapa INTO movimento FROM movimento_do_processo m WHERE m.processo_id = NEW.processo_id ORDER BY m.id DESC LIMIT 1;
      SELECT e.passo, dono.papel IS NOT DISTINCT FROM 'central' AS do_central INTO compra
        FROM processo p JOIN etapa_do_processo e ON e.slug = coalesce(movimento.para_etapa, 'pedido') LEFT JOIN usuario dono ON dono.id = p.aberto_por WHERE p.id = NEW.processo_id;
      SELECT a.acao INTO ultima FROM andamento_da_compra a
        WHERE a.processo_id = NEW.processo_id AND a.etapa = 'pesquisa-de-precos'
          AND a.depois_do_movimento = coalesce(movimento.id, 0)
        ORDER BY a.id DESC LIMIT 1;
      pode := ultima IS NULL OR ultima = 'devolveu';
      IF TG_TABLE_NAME = 'precos_achados_do_item' THEN
        pode := pode AND compra.passo <= passo_dos_precos;
      ELSE
        pode := pode AND compra.passo = passo_dos_precos;
        IF TG_TABLE_NAME <> 'anexo_da_cotacao' THEN      -- o arquivo entra junto da resposta, que já passou por aqui
          pode := pode AND (compra.do_central OR (SELECT u.papel <> 'central' FROM usuario u WHERE u.id = NEW.usuario_id));
        END IF;
      END IF;
      IF pode IS NOT TRUE THEN
        RAISE EXCEPTION 'Os preços desta compra não mudam agora: a etapa dos preços não está aberta, ou a vez é de outro setor.' USING ERRCODE = 'check_violation';
      END IF;
      RETURN NEW;
    END $c$
  $f$, current_schema());
END $fora$;
REVOKE EXECUTE ON FUNCTION trava_da_pesquisa_de_precos() FROM PUBLIC;

CREATE TRIGGER trava_a_acao BEFORE INSERT ON acao_na_pesquisa_de_precos FOR EACH ROW EXECUTE FUNCTION trava_da_pesquisa_de_precos();
CREATE TRIGGER trava_a_consulta BEFORE INSERT ON consulta_a_empresa FOR EACH ROW EXECUTE FUNCTION trava_da_pesquisa_de_precos();
CREATE TRIGGER trava_o_anexo BEFORE INSERT ON anexo_da_cotacao FOR EACH ROW EXECUTE FUNCTION trava_da_pesquisa_de_precos();
CREATE TRIGGER trava_o_preco_achado BEFORE INSERT ON precos_achados_do_item FOR EACH ROW EXECUTE FUNCTION trava_da_pesquisa_de_precos();
