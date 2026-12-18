-- Migração 0008 do banco do piloto de compras de Contagem (18/12/2026): a secretaria de cada linha do plano anual, lida do
-- PDF que o órgão publica (passo 12 do sistema 1, contato/plano_pdf.py e contato/secretaria_do_plano.py).
-- AVISO DE NÚMERO: o terceiro pacote (PR 169) usa até a 0007. Se outra PR em andamento também criar a 0008, a segunda a ser
-- publicada precisa ser renumerada antes (o aplicador de migrações para quando dois arquivos têm o mesmo número).
--
-- Uma linha por linha do plano. A tabela do plano (item_do_plano_anual) não muda: a unidade requisitante dela continua sendo o
-- que o portal federal traz (vazia em 427 das 580 linhas de Contagem), e a secretaria lida do PDF fica aqui, ao lado, para a
-- releitura do plano não apagar nem sobrescrever uma coisa com a outra.
ALTER TABLE secretaria ADD COLUMN apelidos TEXT NOT NULL DEFAULT '[]';   -- lista JSON de outros nomes oficiais da mesma secretaria

CREATE TABLE secretaria_do_item_do_plano (
    id_pca TEXT NOT NULL,
    numero_item INTEGER NOT NULL,
    secretaria_id INTEGER REFERENCES secretaria (id),   -- nulo quando o nome lido não está no cadastro ou nada foi lido
    nome_lido TEXT,                           -- o nome como o portal ou o PDF escreve, nulo quando nada foi lido
    origem TEXT NOT NULL CHECK (origem IN ('portal', 'pdf', 'nenhuma')),
    como TEXT NOT NULL CHECK (como IN ('portal', 'pdf_unico', 'pdf_numero', 'pdf_descricao', 'pdf_unidade_unica', 'nao_casou')),
    motivo TEXT,                              -- por que não casou, ou por que o nome não entrou no cadastro
    calculada_em TEXT NOT NULL,
    PRIMARY KEY (id_pca, numero_item),
    FOREIGN KEY (id_pca, numero_item) REFERENCES item_do_plano_anual (id_pca, numero_item)
);
CREATE INDEX secretaria_do_item_do_plano_secretaria ON secretaria_do_item_do_plano (secretaria_id);

-- A carga lê o cadastro de secretarias sem ser um usuário da tela. A regra de acesso por linha da 0004 deixa passar só o que o
-- usuário da sessão pode ver, e a carga roda sem usuário. A carga diz quem é com app.papel = 'carga' dentro da própria transação
-- (set_config local, só no código da função do banco do piloto), e estas duas regras abrem a leitura do cadastro para ela.
CREATE POLICY le_na_carga ON prefeitura FOR SELECT TO compras_acesso
  USING (compras_variavel('app.papel') = 'carga');
CREATE POLICY le_na_carga ON secretaria FOR SELECT TO compras_acesso
  USING (compras_variavel('app.papel') = 'carga');
