-- Migração 0026 (15/12/2026): o índice que a comparação entre fontes usa para o contrato de órgão sem CNPJ.
--
-- O contrato que chega sem o CNPJ do órgão (a autarquia, o fundo e a câmara que o cadastro de órgãos não tem) é
-- procurado na outra fonte pela cidade, pelo fornecedor e pela janela da assinatura (contato/comparacao_entre_fontes.py,
-- consulta_dos_candidatos_sem_cnpj). O único índice que servia era o idx_publicacao_ibge, só da cidade: na medição de
-- 15/12/2026, a leitura dos contratos de Belo Horizonte por ele passou do teto do banco, e a de quatro cidades
-- pequenas juntas levou até 5,1 s.
--
-- A fonte vem na frente para o índice servir qualquer fonte procurada, e não só a do primeiro par, e a condição é a
-- mesma da consulta. A tabela tinha uns 2,9 milhões de linhas e 2.031 MB em 15/12/2026. Nenhuma linha muda. Sem
-- CONCURRENTLY (a migração roda numa transação), a montagem segura a gravação na publicacao enquanto dura, como a da
-- 0020, em que o passo inteiro da migração levou 18 segundos. Por isso a publicação desta mudança sai logo depois de
-- uma rodada da coleta.

CREATE INDEX idx_publicacao_contrato_por_cidade_fornecedor_e_assinatura
  ON publicacao (fonte, ibge, fornecedor_cnpj, assinada_em)
  WHERE etapa = 'contrato';
