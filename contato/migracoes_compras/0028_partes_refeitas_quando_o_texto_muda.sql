-- Migração 0028 do banco do piloto de compras de Contagem (19/12/2026): as partes do documento guardam de qual texto gravado elas
-- valem, e a separação antiga que um texto novo substitui fica guardada inteira numa tabela própria, para nada sair sem rastro.
-- NÚMERO: 0028 desde 19/12/2026, o próximo livre da main depois da 0027. Outra PR aberta com o mesmo número é renumerada na
-- publicação, e nada no conteúdo depende do número.
--
-- Entrada: parte_do_documento_da_compra (migração 0022) e texto_do_documento_da_compra (migração 0013).
-- O que acontece:
-- 1- parte_do_documento_da_compra ganha md5_do_texto: o md5 do texto que estava gravado em texto_do_documento_da_compra quando as
--    partes foram gravadas. A leitura diária (contato/depois_do_texto_novo.py) manda o md5 do texto que ela acabou de guardar, e o
--    banco (contato/partes_no_banco.py) compara: documento sem parte vigente ganha as partes, documento cujas partes vieram de outro
--    texto tem as partes refeitas, e documento cujas partes já vieram deste texto fica intacto.
-- 2- As partes vigentes de hoje recebem o md5 do texto gravado agora. São as que a carga do Mac separou e que foram conferidas como
--    prontas em 19/12/2026, então elas contam como separadas do texto que está no banco e só são refeitas quando esse texto mudar.
--    Parte de documento sem texto gravado e parte não vigente ficam com o md5 nulo.
-- 3- parte_do_documento_da_compra_substituida recebe, antes de a separação nova gravar por cima, todas as linhas do documento (as
--    vigentes e as não vigentes), com a hora da troca e o md5 do texto novo que provocou a troca. A cópia e a gravação nova ficam
--    na mesma transação.
-- Saída: a coluna nova, preenchida nas partes vigentes com texto, e a tabela das partes substituídas, vazia. Nada é apagado.

ALTER TABLE parte_do_documento_da_compra ADD COLUMN md5_do_texto TEXT;   -- md5 do texto gravado quando a parte foi gravada

UPDATE parte_do_documento_da_compra p SET md5_do_texto = md5(t.texto)
FROM texto_do_documento_da_compra t
WHERE t.chave_compra = p.chave_compra AND t.sequencial_documento = p.sequencial_documento AND p.vigente;

CREATE TABLE parte_do_documento_da_compra_substituida (
    id BIGSERIAL PRIMARY KEY,
    chave_compra TEXT NOT NULL,
    sequencial_documento INTEGER NOT NULL,
    ordem INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    pagina_inicial INTEGER NOT NULL,
    pagina_final INTEGER NOT NULL,
    titulo TEXT,
    separacao TEXT NOT NULL,
    motivo TEXT,
    texto TEXT NOT NULL,
    versao_da_regra TEXT NOT NULL,
    vigente BOOLEAN NOT NULL,             -- se a linha valia quando foi substituída
    gravado_em TEXT NOT NULL,             -- quando a linha antiga tinha sido gravada
    md5_do_texto TEXT,                    -- o md5 do texto de que a linha antiga valia (nulo nas de antes desta migração sem texto)
    substituida_em TEXT NOT NULL,         -- quando a separação nova entrou no lugar
    md5_do_texto_novo TEXT NOT NULL,      -- o md5 do texto novo que provocou a troca
    FOREIGN KEY (chave_compra, sequencial_documento) REFERENCES documento_da_compra (chave_compra, sequencial_documento) ON DELETE CASCADE
);
CREATE INDEX parte_do_documento_da_compra_substituida_por_documento
    ON parte_do_documento_da_compra_substituida (chave_compra, sequencial_documento, substituida_em);
