-- 0002_contato.sql: o esquema do contato (roadmap 2.5). Fontes, lidas em 22/10/2026:
--   sistemas_contato_desenho_2026-10-21.md, seção 9 (conta_envio, canal_pessoa, mensagem, resposta,
--     bloqueio, ligacao), A.1 com a atualização de 22/10 (porta) e A.11 (uf em municipio, orgao e pessoa).
-- A 0001 já criou essas tabelas com as colunas da seção 9 e da A.1, e municipio e orgao já nascem com
-- uf NOT NULL. Aqui entra o que faltava:
--   1- pessoa.uf vira NOT NULL com duas letras (A.11: toda consulta filtra por uf). O SQLite não altera
--      coluna, então a tabela é refeita e as linhas copiadas com o mesmo id. Linha antiga sem uf herda
--      o uf do órgão (cnpj_orgao), e sem órgão com uf a migração para e volta atrás, em vez de inventar
--      estado. Nenhuma tabela da 0001 declara REFERENCES pessoa, e por isso o DROP é seguro.
--   2- os índices das consultas dos jobs e as chaves únicas que deixam a captura idempotente: a mesma
--      porta do mesmo órgão e o mesmo canal da mesma pessoa não entram duas vezes, e o job de captura
--      (levantamento.para_orgao, roadmap 3.6) pode rodar de novo sem duplicar.
-- Roda inteira dentro do BEGIN IMMEDIATE do db.migrar, declaração por declaração.

CREATE TABLE pessoa_nova (
  id INTEGER PRIMARY KEY,
  cnpj_orgao TEXT,
  uf TEXT NOT NULL CHECK (length(uf) = 2),
  nome TEXT NOT NULL, cargo TEXT, pasta TEXT,
  papel_publico TEXT,              -- A.6: prefeito, vice, secretario, diretor, vereador, nao_eleito, suplente, lideranca
  liberado_em TEXT,                -- A.6: só no partido, a data em que o quem_quando liberou a pessoa
  fonte TEXT, url_fonte TEXT, data_ato TEXT,
  base_legal TEXT,                 -- legitimo_interesse_LIA_v1
  saiu INTEGER NOT NULL DEFAULT 0, saiu_em TEXT
);                                 -- sem CPF, sem título de eleitor, sem telefone pessoal

INSERT INTO pessoa_nova (id, cnpj_orgao, uf, nome, cargo, pasta, papel_publico, liberado_em,
                         fonte, url_fonte, data_ato, base_legal, saiu, saiu_em)
  SELECT p.id, p.cnpj_orgao, COALESCE(p.uf, o.uf), p.nome, p.cargo, p.pasta, p.papel_publico, p.liberado_em,
         p.fonte, p.url_fonte, p.data_ato, p.base_legal, p.saiu, p.saiu_em
  FROM pessoa p LEFT JOIN orgao o ON o.cnpj = p.cnpj_orgao;

DROP TABLE pessoa;
ALTER TABLE pessoa_nova RENAME TO pessoa;

-- Índices. A.11: toda consulta filtra por uf. A.1: as portas de um órgão já têm idx_porta_orgao
-- (orgao_id, estado, ordem) na 0001, e aqui entram a chave única e a busca por estado. Seção 9: a
-- mensagem por pessoa e passo e por hora agendada, a resposta pela mensagem, o bloqueio pela conta,
-- a ligação pela pessoa, a conta por canal e estado. runs por instância, job e início é o que o
-- batimento e o guarda das 07:00 (engenharia 3.7) consultam.
CREATE INDEX idx_municipio_uf ON municipio (uf);
CREATE INDEX idx_orgao_ibge ON orgao (ibge);
CREATE INDEX idx_orgao_uf_tipo ON orgao (uf, tipo);
CREATE INDEX idx_pessoa_orgao ON pessoa (cnpj_orgao);
CREATE INDEX idx_pessoa_uf ON pessoa (uf);
CREATE UNIQUE INDEX idx_canal_pessoa_unico ON canal_pessoa (pessoa_id, plataforma, endereco);
CREATE INDEX idx_mensagem_pessoa ON mensagem (pessoa_id, passo);
CREATE INDEX idx_mensagem_agendada ON mensagem (agendada_para);
CREATE INDEX idx_resposta_mensagem ON resposta (mensagem_id);
CREATE INDEX idx_bloqueio_conta ON bloqueio (conta_id, fim);
CREATE INDEX idx_ligacao_pessoa ON ligacao (pessoa_id);
CREATE UNIQUE INDEX idx_porta_unica ON porta (orgao_id, canal, endereco);
CREATE INDEX idx_porta_estado ON porta (estado, tentada_em);
CREATE INDEX idx_conta_envio_canal ON conta_envio (canal, estado);
CREATE INDEX idx_onda_ibge ON onda (codigo_ibge);
CREATE INDEX idx_runs_job ON runs (instancia, job, inicio);
