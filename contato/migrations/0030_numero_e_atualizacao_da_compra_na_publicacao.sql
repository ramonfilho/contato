-- Migração 0030 (20/12/2026, provisória: o pacote do índice de palavras também usa 0030, e quem fundir depois renumera): a
-- compra do portal federal ganha, na tabela comum, o número que o órgão deu a ela e a hora em que o portal a atualizou.
--
-- Palavras do Ramon, 20/12/2026, 14:54:13: "Mas pq precisamos de algo separado por contagem? Se leu Brasil, contagem tá ali
-- no meio e é só uma query diferente, não?" O piloto de Contagem passa a receber as compras pela lista que a captação já
-- lê, e a busca do piloto procura a compra pelo número dela (numero_da_compra) e a leitura dos documentos relê o arquivo
-- quando a hora de atualização muda (atualizada_no_portal_em). A lista da captação não guardava nenhum dos dois campos.
--
-- O que muda: a publicacao ganha duas colunas de texto, vazias em toda linha que já existe. Os nomes são os mesmos que a
-- tabela de compras do piloto já usa. O leitor da captação (carga_mapa/publicacao.py, linha) passa a preencher as duas nas
-- compras novas e nas compras que o portal atualizar.
-- O que não muda: nenhuma linha é trocada nem apagada, e a cópia noturna do piloto não apaga o número nem a hora que o piloto
-- já tem quando a captação ainda não os tem (a compra que o portal não atualizou continua com a coluna vazia na captação).
--
-- Trava: coluna de texto sem valor padrão só muda o cadastro da tabela e não regrava linha. A regra da hora entra como NOT
-- VALID, como nas migrações 0013 e 0024: vale para toda gravação nova e não varre as linhas antigas, que nascem vazias.

ALTER TABLE publicacao
  ADD COLUMN numero_da_compra TEXT,         -- o número que o órgão deu à compra (numeroCompra no portal federal), como texto
  ADD COLUMN atualizada_no_portal_em TEXT;  -- a hora da última atualização da compra no portal (dataAtualizacaoGlobal)

ALTER TABLE publicacao
  ADD CONSTRAINT publicacao_atualizada_no_portal_em_check
    CHECK (atualizada_no_portal_em IS NULL OR contato_hora_valida(atualizada_no_portal_em)) NOT VALID,
  ADD CONSTRAINT publicacao_numero_da_compra_check
    CHECK (numero_da_compra IS NULL OR numero_da_compra <> '') NOT VALID;
