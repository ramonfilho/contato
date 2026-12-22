-- Migração 0038 (22/12/2026, número provisório: a fila renumera na publicação): o vetor de sentido de cada compra, para a base de
-- leitura do redator achar a compra parecida também pelo sentido, e não só pelas palavras (item 0.1.4, Decisão 91 do chat do
-- Escritório, registro 1183 do registro de decisões).
--
-- Palavras do Ramon, 22/12/2026: "B é RAG, certo? Isso já não deveria estar sendo feito por padrão?" e "91: Aceito." O aceite cobre esta
-- tabela nova e a prova paga de menos de 1 centavo de dólar.
--
-- O vetor é a lista de 1.024 números que o modelo Amazon Titan Text Embeddings V2 devolve para o objeto da compra, com norma 1, em 4
-- bytes cada (ordem little-endian). Quem calcula é a cópia noturna, fora da rede privada (contato/vetor_de_sentido.py, preencher), e a
-- função do banco só grava e lê (operações vetor_de_sentido.pendentes e vetor_de_sentido.gravar).
-- modelo e dimensoes: de que modelo e de que tamanho é o vetor. A busca só usa o vetor do modelo e do tamanho de hoje.
-- hash_do_texto: o md5 do objeto da compra quando o vetor foi calculado. Objeto que mudou deixa o vetor de fora da busca até a noite
--   seguinte refazer.
-- A chave da compra apaga em cascata: o caminho que apaga só dado de teste (migração 0037) apaga a compra TESTE- e, com ela, o vetor.
-- O usuário restrito ganha SELECT, INSERT e UPDATE pela concessão de sempre da função de migração, sem DELETE. Nenhuma linha existente
-- muda.

CREATE TABLE vetor_de_sentido_da_compra (
    chave_compra TEXT PRIMARY KEY REFERENCES compra_publicada_do_orgao (chave_origem) ON DELETE CASCADE,
    modelo TEXT NOT NULL,
    dimensoes INTEGER NOT NULL CHECK (dimensoes > 0),
    vetor BYTEA NOT NULL CHECK (octet_length(vetor) = 4 * dimensoes),
    hash_do_texto TEXT NOT NULL,
    gravado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
