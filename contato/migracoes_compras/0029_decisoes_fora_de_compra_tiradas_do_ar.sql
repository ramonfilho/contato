-- Migração 0029 do banco do piloto de compras de Contagem (20/12/2026): tira de decisao_do_tribunal quatro decisões do TCE-MG que
-- só estavam lá porque a ementa gravada tinha o texto do item seguinte do diário colado no fim.
-- NÚMERO: 0029 desde 20/12/2026, o próximo livre da main depois da 0028. Outra PR aberta com o mesmo número é renumerada na
-- publicação, e nada no conteúdo depende do número.
--
-- Entrada: decisao_do_tribunal (migração 0027), com as 2.359 decisões do TCE-MG carregadas em 19/12/2026.
-- O que acontece: o separador de ementas (contato/decisoes_tribunais.py) passou a cortar a ementa no começo do item seguinte.
-- Três das quatro só eram compra por causa da cauda colada (1, 2 e 3). A quarta sai pela leitura de pessoa:
-- 1- Representação 1110009, edição 27590 (Lambari, conciliações bancárias e empenhos): a cauda colada era uma súmula sobre quarteirização.
-- 2- Denúncia 1092234, edição 27639 (Câmara de Piranga, débito previdenciário e prescrição): a cauda era uma errata com "edital de licitação".
-- 3- Representação 1107595, edição 28219 (Pains, honorários advocatícios pagos com recursos do Fundef): a cauda era outro item, de inexigibilidade.
-- 4- Representação 1098369, edição 27975 (contratação temporária de pessoal): continua com e_compra verdadeiro no código novo e sai
--    pela leitura fora_de_compra em leituras_tce_mg_2026-12-20.jsonl (não é compra). A recarga TEM de usar esse arquivo de leituras, o novo:
--    sem ele a 1098369 volta para o banco.
-- Nenhuma das quatro é decisão sobre compra, lida no texto bruto das edições. As chaves das 4 não existem na carga nova. As outras 2.355 chaves não mudam (chaves fixadas em
-- contato/dados/chaves_fixadas_das_decisoes.jsonl), e por isso a recarga atualiza as linhas no lugar, sem duplicar.
-- Nenhuma outra tabela aponta para decisao_do_tribunal (sem chave estrangeira, conferido nas migrações).
-- Saída: 4 linhas a menos. Rodar duas vezes não apaga mais nada.
DELETE FROM decisao_do_tribunal
WHERE tribunal = 'TCE-MG'
  AND (numero, chave) IN (
      ('Representação 1110009', '27590-d9147621'),
      ('Denúncia 1092234', '27639-549e0161'),
      ('Representação 1107595', '28219-d5eef82c'),
      ('Representação 1098369', '27975-99c7f979')
  );
