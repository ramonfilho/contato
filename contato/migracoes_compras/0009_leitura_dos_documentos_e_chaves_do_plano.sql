-- Migração 0009 do banco do piloto de compras de Contagem (18/12/2026): os pacotes 1 e 2 da ligação do plano (item 9 do cartão
-- "Ligar cada linha do plano à secretaria, à compra publicada e ao contrato assinado").
-- AVISO DE NÚMERO: a 0008 é da PR 168 (secretaria do item do plano). Se outra PR em andamento também criar a 0009, a segunda a
-- ser publicada precisa ser renumerada antes (o aplicador de migrações para quando dois arquivos têm o mesmo número).
--
-- Pacote 2: o código do grupo no plano e a chave da compra no contrato. O portal federal traz o código do grupo
-- (grupoContratacaoCodigo, "928040-119/2026") ao lado do nome, e o leitor guardava só o nome. O contrato que a cópia noturna traz
-- da captação já tem a chave da compra de origem (publicacao.chave_compra, migração 0007 do contato-venda), e a cópia a descartava.
ALTER TABLE item_do_plano_anual ADD COLUMN grupo_contratacao_codigo TEXT;
ALTER TABLE contrato_do_cliente ADD COLUMN chave_da_compra TEXT;
CREATE INDEX contrato_do_cliente_chave_da_compra ON contrato_do_cliente (chave_da_compra);

-- Pacote 1: a leitura dos documentos de cada compra (edital, termo de referência, projeto básico e estudo técnico), para achar
-- a linha do plano anual que o texto cita. Guarda só a citação e a frase dela: nada de assinatura, nome de servidor nem PDF.
-- Uma linha por compra: onde a leitura está, e a situação dela.
CREATE TABLE leitura_de_documentos_da_compra (
    chave_compra TEXT PRIMARY KEY REFERENCES compra_publicada_do_orgao (chave_origem),
    atualizada_no_portal_em TEXT,             -- a atualização da compra no portal quando a lista de arquivos foi lida
    arquivos_na_lista INTEGER NOT NULL,       -- quantos arquivos ativos de edital, termo, projeto e estudo a lista trazia
    lista_lida_em TEXT NOT NULL,
    lista_motivo TEXT,                        -- por que a lista não foi lida (HTTP 404, por exemplo), nulo quando foi lida. A compra só volta depois da espera da configuração
    situacao TEXT NOT NULL CHECK (situacao IN ('citou', 'nao_citou', 'escaneado', 'sem_arquivo', 'nao_lido', 'erro', 'pendente'))
);
CREATE INDEX leitura_de_documentos_da_compra_situacao ON leitura_de_documentos_da_compra (situacao);

-- Uma linha por arquivo. O arquivo de uma situação final (todas menos 'falhou') não é baixado de novo, porque o portal não
-- troca o conteúdo de um sequencialDocumento: a troca vira um sequencial novo.
CREATE TABLE documento_da_compra (
    chave_compra TEXT NOT NULL REFERENCES leitura_de_documentos_da_compra (chave_compra) ON DELETE CASCADE,
    sequencial_documento INTEGER NOT NULL,
    tipo_id INTEGER,
    tipo_nome TEXT,
    titulo TEXT,                              -- cortado em 120 caracteres
    tamanho_bytes INTEGER,
    impressao_digital TEXT,                   -- sha256 do arquivo baixado, nulo quando não foi baixado
    situacao TEXT NOT NULL CHECK (situacao IN ('citou', 'nao_citou', 'escaneado', 'formato_nao_lido', 'grande_demais', 'falhou')),
    motivo TEXT,
    lido_em TEXT NOT NULL,
    PRIMARY KEY (chave_compra, sequencial_documento)
);

-- Uma linha por citação achada num arquivo. O texto do arquivo não fica: só a citação e as frases dela.
CREATE TABLE referencia_ao_plano_na_compra (
    chave_compra TEXT NOT NULL,
    sequencial_documento INTEGER NOT NULL,
    ordem INTEGER NOT NULL,
    id_pca TEXT,                              -- nulo quando o texto cita só o item ou o grupo
    ano_do_plano INTEGER,
    itens INTEGER[] NOT NULL DEFAULT '{}',    -- os números de item citados (vazio quando o texto cita só o grupo)
    grupo_codigo TEXT,
    classe_codigo TEXT,
    linha TEXT NOT NULL,                      -- só as frases da citação, até 400 caracteres
    vigente BOOLEAN NOT NULL DEFAULT TRUE,    -- falso quando uma releitura do arquivo deixou de achar esta citação. O papel da função do banco não apaga linha, por isso a citação some por UPDATE
    lida_em TEXT NOT NULL,
    PRIMARY KEY (chave_compra, sequencial_documento, ordem),
    FOREIGN KEY (chave_compra, sequencial_documento) REFERENCES documento_da_compra (chave_compra, sequencial_documento) ON DELETE CASCADE
);
CREATE INDEX referencia_ao_plano_na_compra_plano ON referencia_ao_plano_na_compra (id_pca);
