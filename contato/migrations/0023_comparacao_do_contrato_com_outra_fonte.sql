-- Migração 0023 (15/12/2026): a tabela que liga o mesmo contrato lido em duas fontes.
--
-- Palavras do Ramon. Em 12/12/2026 às 16:08:21: "Se é contrato, tem que ficar na mesma tabela dos outros contratos,
-- diferenciando por fonte." Em 14/12/2026: "Parece que a gente tá falando Minas, Minas, como se alguma coisa fosse
-- ser feita só para Minas no sistema, o que na minha visão não é verdade." Em 15/12/2026, "3.7.2- aprovado, pode
-- construir.", sobre o texto: "contrato de qualquer fonte entra na tabela comum, com a fonte escrita na linha. Quando
-- duas fontes trazem o mesmo contrato, as duas linhas ficam e são ligadas uma à outra."
--
-- O contrato de qualquer fonte mora na tabela publicacao, com a chave (fonte, chave_origem). Esta tabela guarda o
-- resultado de comparar um contrato de uma fonte com os contratos de outra fonte: a outra fonte tem o mesmo contrato
-- (e aí a linha traz a chave dele lá, que é a ligação entre as duas linhas da publicacao), a outra fonte não tem, ou
-- o órgão do contrato não tem CNPJ e por isso não foi procurado. É o lugar novo das três colunas da comparação com o
-- Portal que nasceram na tabela do arquivo de um tribunal (migração 0019): o resultado, a linha correspondente e a
-- regra que casou. A linha que falta aqui é o contrato ainda não comparado com aquela fonte.
--
-- Nenhuma coluna diz o nome de uma fonte: a fonte comparada e a fonte procurada são valores. Sem chave estrangeira,
-- de propósito, como na publicacao: a comparação de um contrato pode ser gravada antes de a linha dele chegar à
-- tabela comum. Nenhuma linha de tabela nenhuma é apagada ou mudada por esta migração, e a publicacao não ganha
-- coluna. O caminho de volta está em contato/migrations/volta/0023_comparacao_do_contrato_com_outra_fonte.sql.

CREATE TABLE comparacao_do_contrato_com_outra_fonte (
  fonte TEXT NOT NULL CHECK (fonte ~ '^[a-z][a-z0-9_]*$'),  -- a fonte do contrato comparado, como na coluna fonte da publicacao
  chave_origem TEXT NOT NULL CHECK (chave_origem <> ''),     -- a chave do contrato comparado dentro da fonte dele
  outra_fonte TEXT NOT NULL CHECK (outra_fonte ~ '^[a-z][a-z0-9_]*$'),  -- a fonte onde o mesmo contrato foi procurado
  resultado TEXT NOT NULL CHECK (resultado IN ('tem', 'nao_tem', 'orgao_sem_cnpj')),  -- a outra fonte tem, não tem, ou o órgão sem CNPJ não foi procurado
  chave_origem_na_outra_fonte TEXT CHECK (chave_origem_na_outra_fonte IS NULL OR resultado = 'tem'),  -- a chave do mesmo contrato na outra fonte: a ligação entre as duas linhas
  regra_que_casou TEXT CHECK (regra_que_casou IS NULL OR regra_que_casou IN ('mesmo_valor', 'mesmo_objeto')),  -- a régua que achou o mesmo contrato
  comparado_em TEXT NOT NULL CHECK (contato_hora_valida(comparado_em)),  -- quando a comparação rodou
  PRIMARY KEY (fonte, chave_origem, outra_fonte),
  CHECK (outra_fonte <> fonte)
);

-- Quem parte da linha da outra fonte acha a cópia pelo caminho inverso.
CREATE INDEX idx_comparacao_do_contrato_pela_outra_fonte
  ON comparacao_do_contrato_com_outra_fonte (outra_fonte, chave_origem_na_outra_fonte)
  WHERE chave_origem_na_outra_fonte IS NOT NULL;
