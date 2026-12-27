-- Migração 0058 do banco do piloto de compras (27/12/2026): a pesquisa de preços.
--
-- Para que serve: o sistema acha sozinho o preço de cada item do pedido nas compras públicas já concluídas, a pessoa confere e envia, e o valor segue para
-- o termo de referência, a requisição e o edital (decreto municipal 826/2023).
-- As quatro primeiras tabelas são a base dos preços: dado público, igual para todos, gravado só pela carga (contato/precos_no_banco.py). As três últimas são
-- de cada compra, e só quem vê o processo as lê e escreve. Nelas nada é apagado nem trocado: o que a pessoa faz vira linha nova, e é isso que o processo
-- guarda como prova (art. 3º, IV a VII). O apagar em cadeia serve só à limpeza do dado de teste, porque a tela não tem permissão de apagar.
-- Quem busca por palavra escreve a MESMA expressão do índice (contato/busca_de_precos.py, VETOR), senão ele não é usado.

CREATE TABLE orgao_do_preco (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nome TEXT NOT NULL,
  cidade TEXT NOT NULL,
  uf TEXT NOT NULL CHECK (uf ~ '^[A-Z]{2}$'),
  UNIQUE (nome, cidade, uf)
);

CREATE TABLE empresa_do_preco (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  cnpj TEXT NOT NULL UNIQUE CHECK (cnpj ~ '^[0-9A-Z]{12}[0-9]{2}$'),   -- só empresa: pessoa física nunca entra
  nome TEXT NOT NULL
);

CREATE TABLE preco_de_compra_concluida (
  id BIGINT PRIMARY KEY,                             -- do Tribunal de Contas de Minas, o número do item lá. Do Portal Nacional, um número negativo tirado da chave de lá
  orgao_id INTEGER NOT NULL REFERENCES orgao_do_preco (id),
  empresa_id INTEGER REFERENCES empresa_do_preco (id),
  dia DATE NOT NULL,                                 -- a assinatura do contrato, ou o resultado no Portal
  quantidade REAL,
  preco NUMERIC(14, 4) NOT NULL CHECK (preco > 0),   -- de uma unidade, em reais
  unidade TEXT,
  compra TEXT NOT NULL,                              -- como a pessoa acha a compra na fonte: "contrato 193/2024" ou o número de controle do Portal
  descricao TEXT NOT NULL CHECK (length(descricao) BETWEEN 1 AND 400)
);
-- As palavras e o mês da compra no mesmo índice (contato/busca_de_precos.py, INDICE): a busca pede as palavras nos meses mais novos e só vai para trás quando não bastam.
CREATE INDEX idx_preco_pelas_palavras ON preco_de_compra_concluida USING gin ((
  to_tsvector('portuguese', translate(lower(descricao), 'áàâãäéèêëíìîïóòôõöúùûüç', 'aaaaaeeeeiiiiooooouuuuc'))
  || array_to_tsvector(ARRAY['mes:' || ((extract(year FROM dia) * 12 + extract(month FROM dia))::integer)::text])));

CREATE TABLE palavra_dos_precos (
  palavra TEXT PRIMARY KEY,                          -- o radical, como o Postgres o escreve
  vezes INTEGER NOT NULL CHECK (vezes > 0)           -- em quantas descrições da base ele aparece, contado numa amostra: a palavra rara diz mais sobre o produto
);

CREATE TABLE precos_achados_do_item (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id) ON DELETE CASCADE,
  item_id INTEGER NOT NULL REFERENCES item_do_pedido (id) ON DELETE CASCADE,
  item_como_estava TEXT NOT NULL,   -- o resumo do texto, da unidade e da quantidade do item no dia da pesquisa: se ele muda, só a pesquisa dele é refeita
  precos JSONB NOT NULL CHECK (jsonb_typeof(precos) = 'array'),   -- cada preço com fonte, data, órgão, empresa, se vale e por quê, como estava no dia da pesquisa
  conferido BOOLEAN NOT NULL DEFAULT false,          -- o modelo pequeno disse, de cada preço, se é o mesmo item
  sem_comparacao TEXT CHECK (length(sem_comparacao) BETWEEN 1 AND 600),   -- o serviço feito para um contrato só não tem preço comparável, e aqui está por quê
  pesquisados_em TEXT NOT NULL,
  usuario_id INTEGER NOT NULL REFERENCES usuario (id)
);
CREATE INDEX idx_achados_por_processo ON precos_achados_do_item (processo_id, item_id, id DESC);

CREATE TABLE acao_na_pesquisa_de_precos (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id) ON DELETE CASCADE,
  item_id INTEGER NOT NULL REFERENCES item_do_pedido (id) ON DELETE CASCADE,
  acao TEXT NOT NULL CHECK (acao IN ('tirou', 'pos', 'justificou', 'cotou', 'desfez_a_cotacao')),
  preco_id BIGINT,                                   -- o preço que a pessoa tirou ou pôs de volta, ou a ação da cotação desfeita
  texto TEXT CHECK (length(texto) <= 2000),          -- o motivo de tirar, ou a justificativa
  empresa TEXT CHECK (length(btrim(empresa)) BETWEEN 2 AND 160),
  valor NUMERIC(14, 4) CHECK (valor > 0),
  dia DATE,                                          -- a data da resposta da empresa
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  feita_em TEXT NOT NULL,
  CHECK ((acao = 'cotou') = (num_nonnulls(empresa, valor, dia) = 3)),
  CHECK ((acao IN ('tirou', 'pos', 'desfez_a_cotacao')) = (preco_id IS NOT NULL)),
  CHECK (acao <> 'tirou' OR length(btrim(texto)) > 0)
);
CREATE INDEX idx_acao_por_processo ON acao_na_pesquisa_de_precos (processo_id, item_id, id);

CREATE TABLE anexo_da_cotacao (
  acao_id INTEGER PRIMARY KEY REFERENCES acao_na_pesquisa_de_precos (id) ON DELETE CASCADE,
  processo_id INTEGER NOT NULL REFERENCES processo (id) ON DELETE CASCADE,
  nome TEXT NOT NULL CHECK (length(nome) BETWEEN 1 AND 160),
  tipo TEXT NOT NULL CHECK (tipo IN ('application/pdf', 'image/png', 'image/jpeg')),
  arquivo BYTEA NOT NULL CHECK (length(arquivo) BETWEEN 1 AND 4000000)
);

ALTER TABLE precos_achados_do_item ENABLE ROW LEVEL SECURITY;
ALTER TABLE acao_na_pesquisa_de_precos ENABLE ROW LEVEL SECURITY;
ALTER TABLE anexo_da_cotacao ENABLE ROW LEVEL SECURITY;

CREATE POLICY ve_os_precos_do_processo_que_ve ON precos_achados_do_item FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = precos_achados_do_item.processo_id));
CREATE POLICY grava_precos_so_no_processo_que_ve ON precos_achados_do_item FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM item_do_pedido i WHERE i.id = precos_achados_do_item.item_id AND i.processo_id = precos_achados_do_item.processo_id));
CREATE POLICY ve_a_acao_do_processo_que_ve ON acao_na_pesquisa_de_precos FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = acao_na_pesquisa_de_precos.processo_id));
CREATE POLICY age_so_no_processo_que_ve ON acao_na_pesquisa_de_precos FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM item_do_pedido i WHERE i.id = acao_na_pesquisa_de_precos.item_id AND i.processo_id = acao_na_pesquisa_de_precos.processo_id));
CREATE POLICY ve_o_anexo_do_processo_que_ve ON anexo_da_cotacao FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = anexo_da_cotacao.processo_id));
CREATE POLICY anexa_so_no_processo_que_ve ON anexo_da_cotacao FOR INSERT TO compras_acesso
  WITH CHECK (EXISTS (SELECT 1 FROM acao_na_pesquisa_de_precos a WHERE a.id = anexo_da_cotacao.acao_id AND a.processo_id = anexo_da_cotacao.processo_id
                      AND a.usuario_id = compras_variavel('app.usuario_id')::integer));

GRANT SELECT ON orgao_do_preco, empresa_do_preco, preco_de_compra_concluida, palavra_dos_precos TO compras_acesso;
GRANT SELECT ON precos_achados_do_item, acao_na_pesquisa_de_precos, anexo_da_cotacao TO compras_acesso;
GRANT INSERT (processo_id, item_id, item_como_estava, precos, conferido, sem_comparacao, pesquisados_em, usuario_id) ON precos_achados_do_item TO compras_acesso;
GRANT INSERT (processo_id, item_id, acao, preco_id, texto, empresa, valor, dia, usuario_id, feita_em) ON acao_na_pesquisa_de_precos TO compras_acesso;
GRANT INSERT (acao_id, processo_id, nome, tipo, arquivo) ON anexo_da_cotacao TO compras_acesso;
