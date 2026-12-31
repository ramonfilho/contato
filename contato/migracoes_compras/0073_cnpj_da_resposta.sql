-- O CNPJ da empresa que mandou o preço, escrito na anotação da resposta (28/12/2026).
-- Quem grava: contato/pesquisa_de_precos.py, na ação `cotou`. É opcional, porque pessoa física também manda proposta. O formato é o mesmo de consulta_a_empresa, e os dois últimos números quem confere é o programa.
ALTER TABLE acao_na_pesquisa_de_precos ADD COLUMN cnpj TEXT CHECK (cnpj ~ '^[0-9A-Z]{12}[0-9]{2}$');
GRANT INSERT (cnpj) ON acao_na_pesquisa_de_precos TO compras_acesso;
