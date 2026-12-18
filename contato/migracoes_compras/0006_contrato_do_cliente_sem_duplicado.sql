-- Migração 0006 do banco do piloto de compras (18/12/2026): a cópia noturna dos contratos do cliente, passo 8 do piloto.
-- Palavras do Ramon, 12/12/2026: "Se é contrato, tem que ficar na mesma tabela dos outros contratos, diferenciando por
-- fonte." E de 18/12/2026: "A deduplicação de contratos já existe na base de dados do sistema de captação. Vamos trazer
-- para cá." Os números 0002 a 0005 são das migrações das outras peças do piloto (a 0005 é a da ligação do plano).
--
-- 1- contrato_do_cliente: uma linha por contrato, de qualquer fonte, chave (fonte, chave_origem) da cópia principal.
-- 2- copia_do_contrato_do_cliente: uma linha por cópia lida (inclusive a principal), com a fonte e o link dela, apontando
--    para a linha do contrato. Quando duas fontes trazem o mesmo contrato, as duas ficam aqui e uma só fica em 1.
-- 3- Nada é apagado: o contrato que passa a ser cópia de outro ganha absorvido_por_fonte e absorvido_por_chave, e a visão
--    contrato_do_cliente_sem_duplicado só mostra o que não foi absorvido, com as fontes e os links de todas as cópias.

CREATE TABLE contrato_do_cliente (
  fonte TEXT NOT NULL CHECK (fonte ~ '^[a-z0-9_]+$'),
  chave_origem TEXT NOT NULL,
  cnpj_orgao TEXT,
  orgao TEXT,
  secretaria_codigo TEXT,
  secretaria TEXT,
  objeto TEXT,
  valor DOUBLE PRECISION CHECK (valor IS NULL OR valor >= 0),
  fornecedor_cnpj TEXT,
  fornecedor TEXT,
  assinada_em TEXT,
  vigencia_inicio TEXT,
  vigencia_fim TEXT,
  fim_da_vigencia_corrigido TEXT,
  aditivos INTEGER CHECK (aditivos IS NULL OR aditivos >= 0),
  rescindido INTEGER CHECK (rescindido IS NULL OR rescindido IN (0, 1)),
  rescindido_em TEXT,
  tipo TEXT,
  situacao TEXT,
  cancelada INTEGER NOT NULL DEFAULT 0 CHECK (cancelada IN (0, 1)),
  absorvido_por_fonte TEXT,
  absorvido_por_chave TEXT,
  copiado_em TEXT NOT NULL CHECK (copiado_em ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}-03:00$'),
  atualizado_em TEXT NOT NULL CHECK (atualizado_em ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}-03:00$'),
  PRIMARY KEY (fonte, chave_origem),
  CHECK ((absorvido_por_fonte IS NULL) = (absorvido_por_chave IS NULL))
);

CREATE INDEX idx_contrato_do_cliente_secretaria ON contrato_do_cliente (secretaria_codigo, secretaria);
CREATE INDEX idx_contrato_do_cliente_fornecedor ON contrato_do_cliente (fornecedor_cnpj);

CREATE TABLE copia_do_contrato_do_cliente (
  fonte TEXT NOT NULL CHECK (fonte ~ '^[a-z0-9_]+$'),
  chave_origem TEXT NOT NULL,
  contrato_fonte TEXT NOT NULL,
  contrato_chave TEXT NOT NULL,
  link TEXT,
  copiado_em TEXT NOT NULL CHECK (copiado_em ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}-03:00$'),
  atualizado_em TEXT NOT NULL CHECK (atualizado_em ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}-03:00$'),
  PRIMARY KEY (fonte, chave_origem)
);

CREATE INDEX idx_copia_do_contrato_do_cliente_contrato ON copia_do_contrato_do_cliente (contrato_fonte, contrato_chave);

CREATE VIEW contrato_do_cliente_sem_duplicado AS
SELECT c.*,
       (SELECT string_agg(DISTINCT k.fonte, ', ' ORDER BY k.fonte) FROM copia_do_contrato_do_cliente k
         WHERE k.contrato_fonte = c.fonte AND k.contrato_chave = c.chave_origem) AS fontes,
       (SELECT string_agg(k.link, ' | ' ORDER BY k.fonte, k.chave_origem) FROM copia_do_contrato_do_cliente k
         WHERE k.contrato_fonte = c.fonte AND k.contrato_chave = c.chave_origem AND k.link IS NOT NULL) AS links
  FROM contrato_do_cliente c
 WHERE c.absorvido_por_fonte IS NULL;
