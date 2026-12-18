-- Migração 0013 do banco do piloto de compras de Contagem (18/12/2026): a leitura da ligação por secretaria (item 9 do sistema 1).
-- A 0008 (secretaria de cada linha) e a 0010 (colunas prova e vigente da ligação) precisam estar aplicadas antes.
--
-- O tipo de contratação e a prioridade estão no PDF do plano e o portal não publica nenhum dos dois. Das 580 linhas de 2026, 163 são
-- prorrogação ou renovação: quem atende essas linhas é um contrato que já existe.
ALTER TABLE secretaria_do_item_do_plano ADD COLUMN tipo_de_contratacao TEXT
    CHECK (tipo_de_contratacao IN ('nova', 'prorrogacao', 'renovacao', 'nula'));
ALTER TABLE secretaria_do_item_do_plano ADD COLUMN prioridade TEXT CHECK (prioridade IN ('alta', 'media', 'baixa'));

-- Uma linha por pedido já lido. A impressão é o sha256 do pedido inteiro: enquanto as linhas e os contratos da secretaria não mudam, o
-- pedido é o mesmo e não é lido (nem pago) de novo.
CREATE TABLE leitura_da_ligacao_por_secretaria (
    impressao TEXT PRIMARY KEY CHECK (impressao ~ '^[0-9a-f]{64}$'),
    cnpj_orgao TEXT NOT NULL,
    ano INTEGER NOT NULL,
    documento TEXT NOT NULL,                  -- ano, secretaria e parte do pedido, o mesmo texto do registro de chamadas de IA
    leitor TEXT NOT NULL,                     -- o modelo que leu, ou quem leu quando a leitura foi feita numa sessão
    linhas INTEGER NOT NULL,                  -- quantas linhas do plano o pedido trazia
    alvos INTEGER NOT NULL,                   -- quantas compras e contratos o pedido trazia
    ligadas INTEGER NOT NULL,                 -- quantas linhas a resposta ligou
    recusadas INTEGER NOT NULL DEFAULT 0,     -- quantas ligações da resposta caíram na conferência
    lida_em TEXT NOT NULL
);
CREATE INDEX leitura_da_ligacao_por_secretaria_orgao ON leitura_da_ligacao_por_secretaria (cnpj_orgao, ano);
