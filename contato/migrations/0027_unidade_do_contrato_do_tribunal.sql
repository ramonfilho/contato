-- Migração 0027 (18/12/2026): a unidade (a secretaria) que assinou cada contrato do Tribunal de Contas de Minas.
--
-- Palavras do Ramon, 18/12/2026: "O leitor do Tribunal de Contas, vamos com a opção A." (a opção A: "o leitor da
-- captação passa a carregar a coluna da secretaria: fica um leitor só, e o dado serve a qualquer cidade depois").
--
-- O que muda: a tabela do arquivo do Tribunal ganha duas colunas, vazias em toda linha que já existe. As duas não levam
-- tribunal nem estado no nome, porque servem a qualquer fonte que traga a unidade.
-- O que não muda: nenhuma linha é trocada nem apagada pela migração, nenhuma regra de valor é criada e a publicacao não
-- é tocada. Ela já tem unidade_codigo e unidade (o Portal as preenche), mas o contrato do Tribunal não as leva para lá:
-- quem lê essas colunas (situação do órgão, lista do contrato potencial, comparação entre fontes) continua vendo o mesmo.
-- Quem escreve: contato/tce_mg.py, que lê o cadastro de unidades do pacote de órgãos (orgaoUnidade.csv) e casa cada
-- contrato pelo órgão e pelo código da unidade.
--
-- Trava: coluna de texto sem valor padrão só muda o cadastro da tabela (ALTER TABLE ADD COLUMN, sem regravar linha). O
-- Postgres pede a trava exclusiva da tabela por um instante, o tempo de esperar as transações abertas terminarem.

ALTER TABLE contrato_do_tribunal_de_contas_de_minas
  ADD COLUMN unidade_codigo TEXT,  -- cod_unidade do contrato, completado com zeros até 5 dígitos como o cadastro de unidades escreve
  ADD COLUMN unidade TEXT;         -- dsc_unidade do cadastro de unidades do mesmo órgão (a secretaria), nas palavras do Tribunal
