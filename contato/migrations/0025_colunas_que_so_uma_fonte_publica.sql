-- 0025: as informações que só uma fonte publica ganham lugar na tabela comum, na linha do contrato (15/12/2026).
--
-- Palavras do Ramon, 15/12/2026 às 11:54, "5.4- Ganham lugar.", sobre a pergunta se as colunas que só o tribunal
-- publica ficam na tabela do arquivo ou ganham lugar na tabela comum de contratos. Em 12/12/2026: "Se é contrato, tem
-- que ficar na mesma tabela dos outros contratos, diferenciando por fonte."
--
-- O que muda: a publicacao ganha seis colunas, vazias em toda linha que já existe. O nome de cada uma serve a qualquer
-- fonte que traga a mesma informação, e por isso não leva tribunal nem estado.
-- O que não muda: nenhuma linha da publicacao é trocada nem apagada, a tabela do arquivo do Tribunal fica inteira, com
-- as mesmas colunas, e a coluna publicada_em não é tocada.
-- Quem escreve: o leitor de tribunal (contato/tce_mg.py, _PARA_A_TABELA_COMUM), que leva cada coluna do arquivo para a
-- coluna daqui que diz a mesma coisa. O leitor do Portal não escreve nenhuma das seis, e nelas a linha dele fica vazia.
--
-- A trava na publicacao: coluna sem valor padrão só muda o cadastro da tabela e não regrava nenhuma linha. A regra de
-- valor de cada coluna entra como NOT VALID, como nas migrações 0013 e 0024: ela vale para toda gravação nova e não
-- varre as linhas antigas, que nascem vazias.

ALTER TABLE publicacao
  ADD COLUMN ano_do_exercicio INTEGER,           -- o ano do exercício em que a fonte entregou o contrato, quando ela entrega por ano
  ADD COLUMN chave_do_orgao_na_fonte TEXT,       -- a chave que a fonte dá ao órgão, dentro do cadastro dela
  ADD COLUMN natureza_do_objeto TEXT,            -- a natureza do objeto nas palavras da fonte (obras, compras e serviços, locação)
  ADD COLUMN veiculo_de_publicacao TEXT,         -- onde o órgão publicou o contrato, nas palavras da fonte
  ADD COLUMN valor_empenhado DOUBLE PRECISION,   -- quanto o órgão reservou para pagar o contrato
  ADD COLUMN valor_pago DOUBLE PRECISION;        -- quanto o órgão já pagou do contrato

ALTER TABLE publicacao
  ADD CONSTRAINT publicacao_ano_do_exercicio_check
    CHECK (ano_do_exercicio IS NULL OR ano_do_exercicio BETWEEN 2000 AND 2100) NOT VALID,
  ADD CONSTRAINT publicacao_chave_do_orgao_na_fonte_check
    CHECK (chave_do_orgao_na_fonte IS NULL OR chave_do_orgao_na_fonte <> '') NOT VALID,
  ADD CONSTRAINT publicacao_valor_empenhado_check CHECK (valor_empenhado IS NULL OR valor_empenhado >= 0) NOT VALID,
  ADD CONSTRAINT publicacao_valor_pago_check CHECK (valor_pago IS NULL OR valor_pago >= 0) NOT VALID;
