-- Migração 0035 (23/12/2026): a linha de cada rodada de programa ganha as contagens e as tentativas (item 0.1.18). Ela nasceu como 0034 no
-- pacote 365 e virou 0035 porque a 0034 ficou com o índice da aba de fornecedores (pacote 360), que entra no mesmo lote, antes desta.
--
-- O problema: a tabela já guarda começo, fim, estado e erro de cada rodada, mas só dos programas que rodam em contêiner. As funções da
-- nuvem (a cópia noturna, os leitores do Portal, o catálogo) não deixavam linha, e nenhuma linha dizia quanto a rodada leu e gravou.
-- O que muda: três colunas, vazias em toda linha que já existe.
--   lidas       quantas linhas a rodada leu da fonte dela
--   gravadas    quantas linhas a rodada gravou ou mudou
--   tentativas  o maior número de vezes que uma chamada da rodada foi feita (1 é nenhuma repetição, 4 é o máximo)
-- Quem grava: contato/jobs/base.py (os programas do contêiner) e as operações runs.abrir e runs.fechar da função do banco
-- (contato/registro.py), chamadas por carga_mapa/rodada.py. Quem lê: a consulta livre (consulta.ler).
-- Por que esta tabela: contato/bancos.toml já a tem como "uma linha por rodada de programa, com custo e erro". Nenhuma tabela nova.
-- Trava: coluna sem valor padrão só muda o cadastro da tabela e não regrava linha. A conferência entra como NOT VALID e vale para
-- toda gravação nova, sem varrer as antigas, que nascem vazias.

ALTER TABLE historico_de_execucao_dos_programas_com_custo_e_erro
  ADD COLUMN lidas INTEGER,
  ADD COLUMN gravadas INTEGER,
  ADD COLUMN tentativas INTEGER;

ALTER TABLE historico_de_execucao_dos_programas_com_custo_e_erro
  ADD CONSTRAINT historico_contagens_da_rodada_check
    CHECK ((lidas IS NULL OR lidas >= 0) AND (gravadas IS NULL OR gravadas >= 0) AND (tentativas IS NULL OR tentativas >= 1)) NOT VALID;
