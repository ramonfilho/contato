-- Migração 0064 do banco do piloto de compras (27/12/2026): as três liberações que vêm de fora da compra, com o dia, o número, o que foi respondido e o arquivo, e
-- os números que só são obrigatórios no fim.
-- NÚMERO: da 0058 à 0063 são de outros pacotes do mesmo lote. Esta só sobe com elas ou depois delas.
-- Para que serve: a CCOAF diz se há dinheiro, o jurídico dá o parecer e a autoridade autoriza. No teste quem registra é o setor de compras, em nome de cada um.
-- Quem grava e lê: contato/compra_em_andamento.py e contato/liberacoes_da_compra.py, sempre em nome de um usuário (contato/acesso_do_piloto.py).

-- A liberação já é uma linha de andamento_da_compra ("por" diz de quem é a resposta). Aqui ela ganha o que veio escrito no papel de fora.
ALTER TABLE andamento_da_compra
  ADD COLUMN resposta TEXT,
  ADD COLUMN dia TEXT CHECK (dia ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'),                 -- o dia da resposta, escrito no papel. A hora do registro continua em feito_em
  ADD COLUMN numero TEXT CHECK (length(btrim(numero)) BETWEEN 1 AND 60),
  ADD COLUMN texto TEXT CHECK (length(btrim(texto)) BETWEEN 1 AND 60000),            -- o parecer, quando a pessoa cola o texto no lugar do arquivo
  ADD CONSTRAINT a_resposta_e_de_quem_libera CHECK (
    (resposta IS NULL AND dia IS NULL AND numero IS NULL AND texto IS NULL)
    OR (dia IS NOT NULL AND (por, acao, resposta) IN (
      ('orcamento', 'aprovou', 'ha_dinheiro'), ('orcamento', 'devolveu', 'nao_ha_dinheiro'),
      ('juridico', 'aprovou', 'favoravel'), ('juridico', 'devolveu', 'com_correcoes'), ('juridico', 'devolveu', 'contrario'),
      ('autoridade', 'aprovou', 'autorizada'), ('autoridade', 'devolveu', 'nao_autorizada'))));

-- O arquivo que veio com a resposta, como o PDF do parecer. O número dele é o da linha do andamento.
CREATE TABLE arquivo_da_liberacao (
  andamento_id INTEGER PRIMARY KEY REFERENCES andamento_da_compra (id) ON DELETE CASCADE,
  processo_id INTEGER NOT NULL REFERENCES processo (id) ON DELETE CASCADE,
  nome TEXT NOT NULL CHECK (length(nome) BETWEEN 1 AND 160),
  tipo TEXT NOT NULL CHECK (tipo IN ('application/pdf', 'image/png', 'image/jpeg')),
  arquivo BYTEA NOT NULL CHECK (length(arquivo) BETWEEN 1 AND 4000000)
);
CREATE INDEX idx_arquivo_da_liberacao_por_processo ON arquivo_da_liberacao (processo_id);

-- Os campos da compra crescem a cada pacote. O nome de cada um mora no código (compra_em_andamento.TAMANHO_DOS_CAMPOS), que recusa o que não conhece, e o banco só confere a forma.
ALTER TABLE campo_da_compra DROP CONSTRAINT campo_da_compra_campo_check;
ALTER TABLE campo_da_compra ADD CONSTRAINT campo_da_compra_campo_check CHECK (campo ~ '^[a-z][a-z_]{2,59}$');

ALTER TABLE arquivo_da_liberacao ENABLE ROW LEVEL SECURITY;
CREATE POLICY ve_o_arquivo_do_processo_que_ve ON arquivo_da_liberacao FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = arquivo_da_liberacao.processo_id));
-- anexa só na liberação que a própria pessoa registrou, no processo dela
CREATE POLICY anexa_so_na_liberacao_que_registrou ON arquivo_da_liberacao FOR INSERT TO compras_acesso
  WITH CHECK (EXISTS (SELECT 1 FROM andamento_da_compra a WHERE a.id = arquivo_da_liberacao.andamento_id AND a.processo_id = arquivo_da_liberacao.processo_id
                      AND a.por IN ('orcamento', 'juridico', 'autoridade') AND a.usuario_id = compras_variavel('app.usuario_id')::integer));

GRANT SELECT ON arquivo_da_liberacao TO compras_acesso;
GRANT INSERT (andamento_id, processo_id, nome, tipo, arquivo) ON arquivo_da_liberacao TO compras_acesso;
GRANT INSERT (resposta, dia, numero, texto) ON andamento_da_compra TO compras_acesso;
