-- Migração 0012 do banco do piloto de compras de Contagem (18/12/2026): a busca da tela passa a procurar também dentro do texto dos
-- documentos das compras (edital, termo de referência, projeto básico e estudo técnico), a entender singular e plural e a tolerar
-- erro de digitação pequeno.
-- AVISO DE NÚMERO: esta migração nasceu como 0012 só porque o aplicador (contato/db.py, listar_migracoes) recusa numeração com salto e
-- a main termina na 0011. Os números 0012, 0013 e 0014 estão reservados para os PRs 174, 177 e 179, e a 0015 para a ligação. Quem
-- publica renumera este arquivo (a sugestão é 0016) com `git mv` e confere que o teste test_busca_no_texto_dos_documentos passa.
--
-- Palavras do Ramon, 18/12/2026: "esse mesmo leitor pode fornecer texto também para busca, para as pessoas poderem buscar não só
-- título, mas também conteúdo do documento?" e "Vamos fazer a unificação do leitor e da busca. Superando esses limites de busca."
-- Entrada: o texto que o leitor já tirava de cada arquivo (contato/referencia_ao_plano.py) e jogava fora depois de achar as citações.
-- O que acontece: o leitor passa a mandar o texto junto (operação documentos_da_compra.gravar_texto), a função do banco o guarda aqui e
-- o próprio Postgres monta os dois índices: `palavras` (as palavras como estão no texto, sem acento e em minúscula, para o acerto
-- exato) e `busca` (as palavras reduzidas ao radical pelo dicionário português do Postgres, onde "remédios" e "remédio" viram "remed").
-- O erro de digitação usa a extensão pg_trgm (trigramas: pedaços de três letras, e a semelhança é a fração deles que as duas palavras
-- repartem) sobre a tabela palavra_dos_documentos, a lista de palavras que os documentos têm. pg_trgm e unaccent vêm na lista de
-- extensões do RDS PostgreSQL 16 e são "trusted" desde o Postgres 13. Esta migração roda com o usuário dono do banco (a função
-- carga-mapa-compras-migracao), que pode criá-la. A extensão fica no esquema public, e o código chama public.similarity.
-- Saída: texto_do_documento_da_compra e palavra_dos_documentos. Nada é apagado: o usuário do piloto não tem DELETE, e a releitura
-- do mesmo arquivo atualiza a linha pela mesma chave.
CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public;

-- Sem acento e em minúscula, letra a letra: a conta preserva o número de caracteres, e por isso a posição achada no texto dobrado é a
-- mesma do texto original (é assim que o trecho sai com o acento certo).
CREATE FUNCTION dobra_texto(t TEXT) RETURNS TEXT LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$ SELECT translate(t, 'ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüçABCDEFGHIJKLMNOPQRSTUVWXYZ', 'aaaaaeeeeiiiiooooouuuucaaaaaeeeeiiiiooooouuuucabcdefghijklmnopqrstuvwxyz') $$;

-- O dicionário português do Postgres (snowball) acerta "remédios" e "remédio", mas deixa "hospitais" longe de "hospital", "itens" longe
-- de "item", "aquisições" longe de "aquisição" e "pneus" longe de "pneu". Esta função leva o plural ao singular antes dele, com sete
-- regras sobre o texto já sem acento: oes e aes viram ao, ais vira al, eis vira el, ens vira em, ares, eres e ores perdem o es, e o s depois de vogal cai. As regras
-- valem só para palavra de mais de quatro letras, para "mais", "pais" e "leis" ficarem quietas. A mesma função trata o texto
-- guardado e o que a pessoa digita, então as duas pontas sempre concordam. Plural irregular fora dessas regras não é entendido.
CREATE FUNCTION normaliza_busca(t TEXT) RETURNS TEXT LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$ SELECT regexp_replace(regexp_replace(regexp_replace(regexp_replace(regexp_replace(regexp_replace(dobra_texto(t),
        '([a-z]{2,})(oes|aes)\y', '\1ao', 'g'),
        '([a-z]{3,})ais\y', '\1al', 'g'),
        '([a-z]{3,})eis\y', '\1el', 'g'),
        '([a-z]{2,})ens\y', '\1em', 'g'),
        '([a-z]{3,}[aeo]r)es\y', '\1', 'g'),
        '([a-z]{3,}[aeiou])s\y', '\1', 'g') $$;

CREATE TABLE texto_do_documento_da_compra (
    chave_compra TEXT NOT NULL,
    sequencial_documento INTEGER NOT NULL,
    texto TEXT NOT NULL,                      -- o texto como o arquivo trouxe, cortado em MAXIMO_DO_TEXTO caracteres
    caracteres INTEGER NOT NULL,              -- o tamanho do texto inteiro, antes do corte
    truncado BOOLEAN NOT NULL DEFAULT FALSE,  -- verdadeiro quando o texto passou do corte e a busca só vê o começo
    gravado_em TEXT NOT NULL,
    palavras TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', dobra_texto(texto))) STORED,
    busca TSVECTOR GENERATED ALWAYS AS (to_tsvector('portuguese', normaliza_busca(texto))) STORED,
    PRIMARY KEY (chave_compra, sequencial_documento),
    FOREIGN KEY (chave_compra, sequencial_documento) REFERENCES documento_da_compra (chave_compra, sequencial_documento) ON DELETE CASCADE
);
CREATE INDEX texto_do_documento_da_compra_palavras ON texto_do_documento_da_compra USING gin (palavras);
CREATE INDEX texto_do_documento_da_compra_busca ON texto_do_documento_da_compra USING gin (busca);

CREATE TABLE palavra_dos_documentos (
    palavra TEXT PRIMARY KEY CHECK (palavra ~ '^[a-z]{4,40}$')   -- só letras, sem acento, de 4 a 40 letras
);
