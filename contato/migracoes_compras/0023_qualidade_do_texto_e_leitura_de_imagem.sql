-- Migração 0023 do banco do piloto de compras de Contagem (19/12/2026): a medida de cada texto dos documentos das compras, guardada na
-- própria linha do texto, e a fila da leitura de imagem (o PDF escaneado, o PDF grande e o texto de fonte quebrada), para a
-- atualização diária na nuvem.
-- NÚMERO: nasceu como 0018 e passou a 0023 em 19/12/2026, o próximo livre da main depois da 0022 das partes dos documentos. Outra PR aberta com o mesmo número é
-- renumerada na publicação.
--
-- Entrada: os textos que já estão no banco (vieram do Mac em 19/12/2026, por pdftotext e tesseract) e os documentos que a leitura
-- da nuvem marcou como escaneado, grande demais ou formato não lido.
-- O que acontece:
-- 1- texto_do_documento_da_compra ganha o método que tirou o texto (pdfminer, pdftotext, tesseract_por_0_90_180_270...), a medida
--    do Mac (contato/qualidade_do_texto.py: legibilidade, lixo, páginas, páginas ruins e se é ilegível), se a fonte está quebrada e
--    a data da medida. Com isso a nuvem recusa o texto de medida pior (documentos_da_compra.gravar_texto). As colunas nascem nulas:
--    ADD COLUMN sem valor padrão só muda o catálogo e não regrava a tabela. Os textos de antes desta migração ganham a medida pela
--    carga do arquivo do Mac (scripts/carga_das_medidas_do_texto.py, que traz também o método) e, o que sobrar, pela operação
--    documentos_da_compra.medir_textos, com o método nulo.
-- 2- leitura_de_imagem_do_documento é a fila do que a função dos leitores não lê: o arquivo escaneado, o maior que 20 MiB, o que a
--    pdfminer recusa e o texto de fonte quebrada ou ilegível. A leitura de imagem (contato/leitura_de_imagem.py, no Fargate, com a chave
--    desligada até o Ramon ver o custo) tira dali o que fazer e grava o resultado. Uma linha por arquivo, e repetir não duplica.
-- 3- A fila nasce com os arquivos escaneados, grandes demais e de formato não lido que ainda não têm texto.
-- Saída: as colunas novas e a fila. Nada é apagado.

ALTER TABLE texto_do_documento_da_compra
    ADD COLUMN metodo TEXT,              -- pdfminer, pdftotext, tesseract_por_0_90_180_270... Nulo quando não se sabe
    ADD COLUMN legibilidade REAL,        -- palavras comuns sobre o total de palavras mais 5 (0,25 a 0,35 no edital bom)
    ADD COLUMN lixo REAL,                -- a parte dos caracteres que não é letra, número nem pontuação comum (0,5 a 0,6 na fonte Type 3)
    ADD COLUMN paginas INTEGER,          -- as páginas do texto, separadas por "\f"
    ADD COLUMN paginas_ruins INTEGER,    -- as páginas com "(cid:", legibilidade abaixo de 0,12 ou lixo acima de 0,3
    ADD COLUMN ilegivel BOOLEAN,         -- o "ilegivel" da medida do Mac
    ADD COLUMN fonte_quebrada BOOLEAN,   -- "(cid:N)" ou caractere de controle demais
    ADD COLUMN medido_em TEXT;

CREATE TABLE leitura_de_imagem_do_documento (
    chave_compra TEXT NOT NULL,
    sequencial_documento INTEGER NOT NULL,
    motivo TEXT NOT NULL CHECK (motivo IN ('escaneado', 'grande_demais', 'formato_nao_lido', 'fonte_quebrada', 'ilegivel', 'vazio')),
    situacao TEXT NOT NULL CHECK (situacao IN ('esperando', 'lido', 'ilegivel', 'sem_leitor', 'falhou')),
    entrou_em TEXT NOT NULL,
    tentativas INTEGER NOT NULL DEFAULT 0,
    tentada_em TEXT,                     -- a última tentativa da leitura de imagem
    resultado TEXT,                      -- o que a última tentativa disse, até 300 caracteres
    metodo TEXT,                         -- o método do texto que a leitura de imagem achou
    legibilidade REAL,
    paginas INTEGER,
    paginas_com_ocr INTEGER,
    segundos REAL,
    PRIMARY KEY (chave_compra, sequencial_documento),
    FOREIGN KEY (chave_compra, sequencial_documento) REFERENCES documento_da_compra (chave_compra, sequencial_documento) ON DELETE CASCADE
);
CREATE INDEX leitura_de_imagem_do_documento_situacao ON leitura_de_imagem_do_documento (situacao, entrou_em);

INSERT INTO leitura_de_imagem_do_documento (chave_compra, sequencial_documento, motivo, situacao, entrou_em)
SELECT d.chave_compra, d.sequencial_documento, d.situacao, 'esperando', d.lido_em
FROM documento_da_compra d
WHERE d.situacao IN ('escaneado', 'grande_demais', 'formato_nao_lido')
  AND NOT EXISTS (SELECT 1 FROM texto_do_documento_da_compra t
                  WHERE t.chave_compra = d.chave_compra AND t.sequencial_documento = d.sequencial_documento);
