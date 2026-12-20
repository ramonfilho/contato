-- Migração 0025 do banco do piloto de compras (19/12/2026): a compra que a busca fora de Contagem baixou do portal nacional entra nas
-- mesmas tabelas da compra de Contagem, com a origem, a esfera e o município escritos (item 0.1.4 do fluxo da compra).
-- NÚMERO: nasceu como 0019 e é 0025 desde 19/12/2026, o próximo livre depois da 0024 (esfera do documento, PR 193). Outros PRs estão na frente da fila, e o
-- agente de publicação renumera.
-- Entrada: a compra que a busca por objeto do portal (contato/busca_fora_de_contagem.py) escolheu, com o órgão, a esfera, o município,
-- a UF e o código do IBGE que o próprio portal traz.
-- O que acontece: compra_publicada_do_orgao ganha a coluna origem ('contagem' para tudo o que já existe, 'busca_fora' para o que vem da
-- busca) e as colunas esfera, municipio, uf e codigo_ibge, preenchidas só nas compras da busca. A leitura diária (pendentes), a contagem
-- e a busca da tela olham só origem = 'contagem', então a compra de fora nunca vira trabalho da rotina da prefeitura nem aparece na
-- tela dela. A base de leitura (contato/base_de_leitura.py) separa o material de fora do de Contagem pela lista de órgãos do cliente e
-- agora escreve a origem, o município e a UF em cada compra e em cada trecho.
-- Saída: as seis colunas novas. Nada é apagado: a compra de fora fica guardada para a próxima busca não baixar de novo.
ALTER TABLE compra_publicada_do_orgao
    ADD COLUMN origem TEXT NOT NULL DEFAULT 'contagem' CHECK (origem IN ('contagem', 'busca_fora')),
    ADD COLUMN esfera TEXT CHECK (esfera IN ('municipal', 'estadual', 'federal', 'distrital')),
    ADD COLUMN municipio TEXT,
    ADD COLUMN uf TEXT CHECK (uf ~ '^[A-Z]{2}$'),
    ADD COLUMN codigo_ibge TEXT CHECK (codigo_ibge ~ '^[0-9]{7}$'),
    ADD CONSTRAINT compra_de_fora_tem_esfera CHECK (origem = 'contagem' OR (esfera IS NOT NULL AND uf IS NOT NULL));
CREATE INDEX compra_publicada_do_orgao_origem ON compra_publicada_do_orgao (origem) WHERE origem <> 'contagem';

-- O contrato assinado de órgão federal (Ramon, 19/12/2026: "os contratos de órgãos federais, com a esfera do órgão guardada em cada um"):
-- entra na mesma tabela da compra, com a chave CNPJ-2-SEQUENCIAL/ANO do portal, e o texto dele é uma parte só do tipo 'contrato'.
ALTER TABLE parte_do_documento_da_compra DROP CONSTRAINT parte_do_documento_da_compra_tipo_check;
ALTER TABLE parte_do_documento_da_compra ADD CONSTRAINT parte_do_documento_da_compra_tipo_check
    CHECK (tipo IN ('edital', 'termo_de_referencia', 'estudo_tecnico', 'minuta_de_contrato', 'ata_de_registro_de_precos', 'contrato', 'anexo', 'nao_identificada'));
