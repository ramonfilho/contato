-- Migração 0045 do banco do piloto de compras de Contagem (23/12/2026): 11 decisões do Tribunal de Contas de Minas relidas com o texto inteiro.
-- NÚMERO: o próximo depois da 0044, que entra antes. Nada no conteúdo depende do número.
--
-- Para que serve: a ementa destas 11 estava guardada cortada, e o rótulo que a 0043 e contato/rotulos_das_decisoes.py puseram foi dado ao
-- pedaço. O texto foi completado a partir do PDF do diário, e o Fable 5.2 leu de novo, com três leituras e uma quarta onde divergiram.
-- O que acontece: 7 linhas são corrigidas (em 4 muda a classe ou o grupo, e nas outras 3 a passagem ou a origem). Nas 4 que faltam nada muda.
-- Só é tocada a linha que ainda tem um rótulo do Fable. No banco que ainda não recebeu os rótulos da manhã esta mudança não acha linha
-- nenhuma, e o módulo grava em seguida o rótulo já certo, porque o arquivo contato/dados/rotulos_das_decisoes_do_modelo_forte.jsonl traz o
-- mesmo conteúdo. Nenhuma linha nasce ou sai, e a lista de exigências não é tocada.
-- Por que não há tabela nova: o rótulo já mora em decisao_do_tribunal, uma linha por decisão, e só o valor muda.
UPDATE decisao_do_tribunal AS d SET
  grupo = n.grupo, resultado = n.resultado, decisao = n.decisao, causa = n.causa, causa_id = n.causa_id,
  causas = n.causas, documento = n.documento, artigo = n.artigo, trecho = n.trecho, como_causa = n.como_causa, carregado_em = '2026-12-23'
FROM (VALUES
  ('Denúncia Denunciante : Israel Padrini Costa Alves 1153128', '27836-1327bb43', 'improcedente', 'improcedente',
   'Improcedente, segundo a ementa.',
   '', '', ARRAY[]::text[],
   '', '',
   '',
   'modelo (Fable 5.2, três leituras)'),
  ('Denúncia 1170858', '27711-271af78d', 'com_causa', 'procedente',
   'Procedente, segundo a ementa.',
   'Negativa de recebimento de recurso interposto tempestivamente', 'julgamento_habilitacao_desclassificacao', ARRAY['julgamento_habilitacao_desclassificacao']::text[],
   'ata da sessão e decisão de julgamento', '',
   'INABILITAÇÃO. NEGATIVA DE RECEBIMENTO DE RECURSO INTERPOSTO TEMPESTIVAMENTE. OFENSA À LEGISLAÇÃO DE REGÊNCIA.',
   'modelo (Fable 5.2, três leituras)'),
  ('Denúncia 1170947', '27729-6b4aefd8', 'com_causa', 'procedente',
   'Procedente, segundo a ementa.',
   'pagamento fora da ordem cronológica ou sem liquidação regular', 'pagamento_ordem_cronologica', ARRAY['pagamento_ordem_cronologica']::text[],
   'processo de pagamento', 'nao citado no texto da ementa',
   'OFENSA À NATUREZA PRÉ-PAGA DOS BENEFÍCIOS. IRREGULARIDADE. SUSPENSÃO CAUTELAR DA LICITAÇÃO. DECISÃO MONOCRÁTICA REFERENDADA.',
   'modelo (Fable 5.2, três leituras)'),
  ('Representação 1185003', '28050-1fa51ac1', 'com_causa', 'cautelar (suspensão ou medida)',
   'Cautelar (suspensão ou medida).',
   'planejamento falho: termo de referência, projeto básico ou estudo técnico incompleto, objeto ou quantitativo sem justificativa', 'planejamento_termo_de_referencia', ARRAY['planejamento_termo_de_referencia']::text[],
   'termo de referência, projeto básico ou estudo técnico preliminar', 'nao citado no texto da ementa',
   'CESSÃO/PERMISSÃO DE USO DE BEM IMÓVEL. DOAÇÃO DE BENS MÓVEIS. AUSÊNCIA DE COMPROVAÇÃO DOS REQUISITOS AUTORIZADORES. FUNDADO RECEIO DE GRAVE LESÃO AO ERÁRIO.',
   'modelo (Fable 5.2, três leituras)'),
  ('Denúncia 1110113', '27703-ac72765d', 'com_causa', 'procedente',
   'Procedente, segundo a ementa.',
   'contratação direta (dispensa, inexigibilidade, credenciamento) sem os requisitos da lei', 'contratacao_direta_sem_requisito', ARRAY['contratacao_direta_sem_requisito']::text[],
   'processo de contratação direta', 'art. 26 da Lei Federal n 8.666/93',
   'O descumprimento da obrigação de divulgação de informações contraria os princípios constitucionais da publicidade e da transparência e ofende o caput do art. 26 da Lei Federal n 8.666/93.',
   'modelo (Fable 5.2, quarta leitura)'),
  ('Denúncia 1114474', '28090-25833cff', 'com_causa', 'parcialmente procedente',
   'parcialmente procedente, multa, recomendação, arquivamento, sem sanção por ausência de dolo ou erro grosseiro',
   'falha de publicidade ou prazo: edital alterado sem reabrir prazo, divulgação, impugnação ou esclarecimento', 'publicidade_e_prazos', ARRAY['publicidade_e_prazos']::text[],
   'edital e publicações', 'art. 33, caput, da Lei n. 8.666/1993',
   'A não divulgação dos documentos licitatórios realizados pelo poder público fora das hipóteses constitucionais de sigilo subverte o princípio constitucional da publicidade, ao transformar o sigilo, que é excepcional, em regra',
   'modelo (Fable 5.2, quarta leitura)'),
  ('Representação 1127167', '28213-13d7ebe0', 'sem_causa_escrita', 'procedente',
   'Procedente, segundo a ementa.',
   '', '', ARRAY[]::text[],
   '', '',
   '',
   'modelo (Fable 5.2, quarta leitura)')
) AS n (numero, chave, grupo, resultado, decisao, causa, causa_id, causas, documento, artigo, trecho, como_causa)
WHERE d.tribunal = 'TCE-MG' AND d.numero = n.numero AND d.chave = n.chave
  AND d.como_causa IN ('modelo (Fable 5.2, três leituras)', 'modelo (Fable 5.2, quarta leitura)');
