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
