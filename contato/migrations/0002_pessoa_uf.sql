-- 0002_pessoa_uf.sql: a pessoa da eleição geral do TSE fica ligada ao estado (16/11/2026).
-- O candidato a governador, senador e deputado de 2022 não tem órgão nem cidade, então a pessoa ganha a coluna uf (a
-- sigla do estado, ou BR no presidente e no vice-presidente, que concorrem no Brasil inteiro). A regra "órgão ou cidade,
-- nunca os dois e nunca nenhum" vira "órgão, cidade ou estado, um só", e a lista de papéis ganha os oito da eleição
-- geral. A visão destino passa a mostrar a UF da pessoa sem cidade. Vale igual para o banco venda e o banco partido.
-- As linhas que já existem têm órgão ou cidade e uf nula, então passam nas duas regras novas sem mudar nada.

ALTER TABLE pessoa ADD COLUMN uf TEXT CHECK (uf IS NULL OR uf IN (
  'AC', 'AL', 'AM', 'AP', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MG', 'MS', 'MT', 'PA', 'PB', 'PE', 'PI', 'PR', 'RJ',
  'RN', 'RO', 'RR', 'RS', 'SC', 'SE', 'SP', 'TO', 'BR'));

ALTER TABLE pessoa DROP CONSTRAINT pessoa_check;
ALTER TABLE pessoa ADD CONSTRAINT pessoa_lugar_check CHECK (num_nonnulls(cnpj_orgao, ibge, uf) = 1);

ALTER TABLE pessoa DROP CONSTRAINT pessoa_papel_publico_check;
ALTER TABLE pessoa ADD CONSTRAINT pessoa_papel_publico_check CHECK (papel_publico IN (
  'prefeito', 'vice', 'secretario', 'chefe_gabinete', 'diretor', 'controlador', 'procurador', 'servidor', 'vereador',
  'nao_eleito', 'suplente', 'lideranca',
  'presidente', 'vice_presidente', 'governador', 'vice_governador', 'senador', 'deputado_federal', 'deputado_estadual',
  'deputado_distrital'));

-- destino: a mesma visão da 0001, com a UF da pessoa quando ela não tem órgão nem cidade.
CREATE OR REPLACE VIEW destino AS
SELECT
  t.id AS porta_id, t.canal, t.endereco, t.setor, t.origem, t.ordem, t.estado AS porta_estado,
  t.pessoa_id, p.nome AS pessoa_nome, p.cargo, p.papel_publico, p.cargo_ate,
  COALESCE(t.cnpj_orgao, p.cnpj_orgao) AS cnpj_orgao, o.razao AS orgao_razao, o.tipo AS orgao_tipo,
  COALESCE(o.ibge, p.ibge) AS ibge, mu.nome AS cidade, COALESCE(mu.uf, p.uf) AS uf
FROM porta t
LEFT JOIN pessoa p ON p.id = t.pessoa_id
LEFT JOIN orgao o ON o.cnpj = COALESCE(t.cnpj_orgao, p.cnpj_orgao)
LEFT JOIN municipio mu ON mu.ibge = COALESCE(o.ibge, p.ibge);
