-- Migração 0037 do banco do piloto (20/12/2026, número provisório: a fila renumera na publicação): o anexo da cotação, o
-- arquivo que o fornecedor mandou ao servidor e que fica ligado ao processo da compra (item 4.4 do passo 4, pacote anexo-da-cotacao).
-- O arquivo não fica no banco: fica no S3, na pasta anexos-da-cotacao/<processo>/, e aqui ficam a chave dele, o nome que o
-- servidor mandou, o tamanho, a impressão digital SHA-256 (para provar que o arquivo guardado volta igual ao enviado) e a data da
-- cotação, que o item 4.5 usa para avisar quando ela passa de 6 meses.
-- Quem grava e lê: contato/anexo_da_cotacao_no_banco.py, em nome de um usuário (acesso_do_piloto.py). Quem manda o arquivo ao S3
-- é a tela (contato/anexo_da_cotacao.py), depois que o banco confirmou que o usuário vê o processo.

CREATE TABLE anexo_da_cotacao (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id),
  chave_do_arquivo TEXT NOT NULL UNIQUE,
  nome_do_arquivo TEXT NOT NULL CHECK (length(btrim(nome_do_arquivo)) BETWEEN 1 AND 200),
  tipo TEXT NOT NULL CHECK (tipo IN ('pdf', 'png', 'jpg', 'docx', 'xlsx')),
  tamanho_em_bytes INTEGER NOT NULL CHECK (tamanho_em_bytes BETWEEN 1 AND 4000000),
  sha256 TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  data_da_cotacao DATE NOT NULL CHECK (data_da_cotacao >= DATE '2000-01-01'),
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  enviado_em TEXT NOT NULL,
  -- a chave sempre nasce dentro da pasta do próprio processo, então o arquivo de um processo nunca é apontado por outro
  CHECK (chave_do_arquivo LIKE 'anexos-da-cotacao/' || processo_id || '/%')
);
CREATE INDEX idx_anexo_da_cotacao_por_processo ON anexo_da_cotacao (processo_id, id);

-- A regra de acesso por linha segue a do processo, que segue a da secretaria (migração 0004): quem não vê o processo não lê nem
-- grava anexo nenhum dele. Não há regra de UPDATE nem de DELETE: o anexo enviado não muda nem some.
ALTER TABLE anexo_da_cotacao ENABLE ROW LEVEL SECURITY;
CREATE POLICY ve_o_anexo_do_processo_que_ve ON anexo_da_cotacao FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = anexo_da_cotacao.processo_id));
CREATE POLICY anexa_so_ao_processo_que_ve_e_em_nome_proprio ON anexo_da_cotacao FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = anexo_da_cotacao.processo_id));

GRANT SELECT ON anexo_da_cotacao TO compras_acesso;
GRANT INSERT (processo_id, chave_do_arquivo, nome_do_arquivo, tipo, tamanho_em_bytes, sha256, data_da_cotacao, usuario_id, enviado_em)
  ON anexo_da_cotacao TO compras_acesso;
