-- Migração 0020 (12/12/2026): o índice que a comparação dos contratos do Tribunal de Contas de Minas com o Portal usa.
--
-- A operação contratos_do_tribunal.comparar_com_o_portal (contato/tce_mg.py) procura, para cada fatia de contratos do
-- Tribunal, os contratos do Portal (fonte pncp, etapa contrato) dos mesmos CNPJs, assinados numa janela de datas. O
-- único índice que servia era o idx_publicacao_orgao, só do CNPJ: o banco lia toda publicação de cada órgão da fatia,
-- de qualquer data e de qualquer etapa, e só depois descartava o que ficava fora da janela. Na medição de 12/12/2026,
-- pelos contadores do índice, uma fatia de 200 contratos de 2021 e 2022 leu 1.042 publicações de 19 órgãos para achar
-- 0 candidatas. A tabela publicacao (1,5 GB) é maior que a memória do banco (1 GB), então essas leituras vão ao disco,
-- e às 14:45 de 12/12 o saldo de leitura em rajada do banco chegou a 0%.
--
-- Este índice guarda só os contratos do Portal (a condição é a mesma da consulta) e põe a data de assinatura logo
-- depois do CNPJ, então a janela de datas é aplicada dentro do índice e o banco só vai à tabela pelas candidatas.
-- Nenhuma linha muda. Sem CONCURRENTLY (a migração roda numa transação), a montagem segura a gravação na publicacao
-- enquanto dura, e por isso a publicação desta mudança sai logo depois de uma rodada da coleta.

CREATE INDEX idx_publicacao_contrato_do_portal_por_orgao_e_assinatura
  ON publicacao (cnpj_orgao, assinada_em)
  WHERE fonte = 'pncp' AND etapa = 'contrato';
