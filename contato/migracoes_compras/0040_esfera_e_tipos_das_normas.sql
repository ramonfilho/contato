-- Migração do primeiro dos três pacotes do catálogo das normas com versões por data (Decisão 104, 22/12/2026): a tabela do texto
-- das normas por artigo ganha a esfera (municipal, estadual ou federal) e os tipos lei complementar e decreto-lei.
-- NÚMERO: 0040, o próximo livre na main depois da 0039. O aplicador de migrações (db.listar_migracoes) recusa salto na numeração, e
-- nada no conteúdo depende do número.
--
-- Entrada: a norma_artigo da migração 0016, com 977 linhas da Lei 14.133 (federal) e dos decretos de Contagem (municipais).
-- O que acontece: a coluna esfera nasce preenchida pelo tipo (decreto vira municipal, lei vira federal), porque até hoje a tabela só
-- guarda a Lei 14.133 e decretos de Contagem. A chave da linha e a regra de uma versão vigente por artigo passam a incluir a esfera,
-- para o Decreto 855/2023 de Contagem e um decreto estadual de mesmo número e ano não se confundirem.
-- Saída: norma_artigo com esfera NOT NULL, tipo em lei, lei_complementar, decreto ou decreto_lei, e a chave (esfera, tipo, numero,
-- ano, artigo, ordem). Nada é apagado: só muda o formato, e a contagem de linhas fica igual.
ALTER TABLE norma_artigo ADD COLUMN esfera TEXT;
UPDATE norma_artigo SET esfera = CASE WHEN tipo = 'decreto' THEN 'municipal' ELSE 'federal' END;
ALTER TABLE norma_artigo ALTER COLUMN esfera SET NOT NULL;
ALTER TABLE norma_artigo ADD CONSTRAINT norma_artigo_esfera_check CHECK (esfera IN ('municipal', 'estadual', 'federal'));

ALTER TABLE norma_artigo DROP CONSTRAINT norma_artigo_tipo_check;
ALTER TABLE norma_artigo ADD CONSTRAINT norma_artigo_tipo_check CHECK (tipo IN ('lei', 'lei_complementar', 'decreto', 'decreto_lei'));

ALTER TABLE norma_artigo DROP CONSTRAINT norma_artigo_tipo_numero_ano_artigo_ordem_key;
ALTER TABLE norma_artigo ADD CONSTRAINT norma_artigo_chave UNIQUE (esfera, tipo, numero, ano, artigo, ordem);

DROP INDEX norma_artigo_uma_vigente;
CREATE UNIQUE INDEX norma_artigo_uma_vigente ON norma_artigo (esfera, tipo, numero, ano, artigo) WHERE situacao = 'vigente';
