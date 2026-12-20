-- Migração 0024 do banco do piloto de compras (19/12/2026): a esfera do órgão (municipal, estadual, federal ou distrital) guardada em
-- cada documento da compra, para a base de leitura do redator (item 0.1.4) nunca misturar o material da prefeitura com o de outro órgão.
-- NÚMERO: nasceu como 0016 e é 0024 desde 19/12/2026, o próximo livre depois da 0023 (leitura de imagem). Outros PRs estão na frente da fila, e o
-- agente de publicação renumera.
-- Entrada: a esfera de cada órgão em orgao_do_cliente (M, E, F ou D, como o portal classifica), achada pelo CNPJ da compra do documento
-- (compra_publicada_do_orgao.cnpj_orgao). A Polícia Militar, a SEF-MG, a CEASA e a SEJUSP já estão lá como E, e o Ministério da
-- Justiça como F (migração 0012), e por isso os documentos deles entram como estadual e federal.
-- O que acontece:
-- 1- Os 25 órgãos do "23- ok." e os 4 fundos de previdência entraram na 0011 sem esfera. Todos são do município (a Prefeitura, as duas
--    autarquias, a FUNEC e os fundos municipais), e por isso recebem M. Só muda a linha que ainda está sem esfera.
-- 2- documento_da_compra ganha a coluna esfera, escrita por extenso. contato/documentos_da_compra.gravar preenche a coluna a cada gravação,
--    pelo órgão da compra.
-- 3- As linhas que já existem recebem a esfera do órgão da compra delas.
-- Documento de órgão sem esfera conhecida fica com a esfera nula, e a base de leitura nunca o conta como material de Contagem.
-- Saída: orgao_do_cliente com a esfera dos 29 órgãos do município, e documento_da_compra.esfera.
UPDATE orgao_do_cliente SET esfera = 'M'
WHERE esfera IS NULL AND cnpj IN (
    '18715508000131', '18715508000212', '55645676000124', '08435854000102', '16694465000120', '16937362000143', '34623198000181',
    '19105716000181', '15022337000177', '28939667000173', '28707309000135', '52675877000186', '31846404000124', '58339062000102',
    '34937886000116', '43718115000129', '19180316000130', '18767094000194', '44165203000103', '31747151000131', '14237130000157',
    '41839487000188', '18465249000138', '39747213000117', '18965790000105',
    '14425687000111', '14425666000104', '10584543000157', '21120498000104');

ALTER TABLE documento_da_compra ADD COLUMN esfera TEXT CHECK (esfera IN ('municipal', 'estadual', 'federal', 'distrital'));

-- A tradução do código do portal para a palavra, num lugar só: a migração e o gravar do leitor usam a mesma função.
CREATE FUNCTION esfera_por_extenso(codigo TEXT) RETURNS TEXT LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$ SELECT CASE codigo WHEN 'M' THEN 'municipal' WHEN 'E' THEN 'estadual' WHEN 'F' THEN 'federal' WHEN 'D' THEN 'distrital' END $$;

UPDATE documento_da_compra d SET esfera = esfera_por_extenso(o.esfera)
FROM compra_publicada_do_orgao c JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao
WHERE c.chave_origem = d.chave_compra;
