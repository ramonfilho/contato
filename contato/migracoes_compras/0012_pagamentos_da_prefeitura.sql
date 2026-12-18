-- Migração 0012 (neste ramo) do banco do piloto de compras de Contagem (18/12/2026): os pagamentos da prefeitura por credor, e a prova
-- de dinheiro dos órgãos de fora que compram em Contagem.
-- AVISO DE NÚMERO: o carregador de migrações recusa salto de número, então neste ramo (a partir da PR 182, que tem a 0011) o único número
-- possível é 0012. Mas a 0012, a 0013 e a 0014 já são das PRs 174, 177 e 179, que renumeram depois da 182. O número final desta é 0015:
-- quem fundir por último renomeia o arquivo para 0015_pagamentos_da_prefeitura.sql e mais nada (o conteúdo não depende do número).
--
-- Critério do Ramon, 18/12/2026: "entra todo e qualquer dinheiro que tenha sido transitado na prefeitura." E: "se o dinheiro sai da
-- prefeitura para um órgão e existe qualquer arquivo, processo ou contrato que mencione isso, deve estar no sistema. Sem falta."
-- Entrada: o relatório "Pagamento de despesa" do portal Contas Públicas da prefeitura, lido todo dia (contato/pagamentos_do_municipio.py).
-- O que acontece: pagamento_a_credor guarda uma linha por mês e credor público (valor somado e até 3 números de NAP). A função ligar casa o
-- nome do credor com um CNPJ que o banco já conhece. Credor público que não casa vai para credor_publico_sem_cnpj, e fica lá até uma
-- pessoa ligar ou decidir. As nove entradas abaixo são a prova achada à mão em 18/12/2026 para as 168 compras de 2026 de órgãos do
-- Estado e do Ministério da Justiça: com prova entram como 'incluido', sem prova ficam em 'duvida' com os lugares onde se procurou.
-- Saída: as duas tabelas e as linhas de orgao_do_cliente.
-- Nada é apagado: o usuário do piloto não tem DELETE.
CREATE TABLE pagamento_a_credor (
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL CHECK (mes BETWEEN 1 AND 12),
    credor TEXT NOT NULL,                        -- o nome como o portal escreve (o relatório não traz CNPJ)
    credor_normalizado TEXT NOT NULL,
    pagamentos INTEGER NOT NULL,
    valor_centavos BIGINT NOT NULL,              -- soma do valor líquido do mês, em centavos
    naps TEXT NOT NULL,                          -- até 3 números de NAP / liquidação, para abrir no portal
    fonte TEXT NOT NULL,                         -- o endereço do relatório
    lido_em TEXT NOT NULL,                       -- AAAA-MM-DD da leitura
    PRIMARY KEY (ano, mes, credor)
);
CREATE INDEX pagamento_a_credor_nome ON pagamento_a_credor (credor_normalizado);

CREATE TABLE credor_publico_sem_cnpj (
    credor TEXT PRIMARY KEY,
    motivo TEXT NOT NULL,                        -- por que não foi ligado (nenhum CNPJ com o nome, ou mais de um)
    pagamentos INTEGER NOT NULL,
    valor_centavos BIGINT NOT NULL,
    de_mes TEXT NOT NULL,                        -- AAAA-MM do primeiro pagamento lido
    ate_mes TEXT NOT NULL,
    naps TEXT NOT NULL,
    visto_em TEXT NOT NULL,
    cnpj_ligado TEXT                             -- preenchido quando a rotina ou uma pessoa liga o credor a um CNPJ
);

INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, prova, origem, esfera, poder, decidido_em) VALUES
('16695025000197', 'Polícia Militar de Minas Gerais', 'incluido',
 'compra em Contagem em 2026 (89 compras no PNCP) e pagamento da prefeitura a ele: critério do Ramon de 18/12/2026, "entra todo e qualquer dinheiro que tenha sido transitado na prefeitura"',
 '19 pagamentos da prefeitura a POLÍCIA MILITAR DE MINAS GERAIS entre 2025-01 e 2026-12, somando R$ 3.030.612 (R$ 1.091.837 em 2025 e R$ 1.938.776 em 2026). Primeiro: NAP 44874, Restos a Pagar, R$ 122.448,97, 2025-01. Fonte: contaspublicas.contagem.mg.gov.br, relatório Pagamento de despesa',
 'semente', 'E', 'E', '2026-12-18'),
('16907746000113', 'Secretaria de Estado de Fazenda de Minas Gerais', 'incluido',
 'compra em Contagem em 2026 (4 compras no PNCP) e pagamento da prefeitura a ele: critério do Ramon de 18/12/2026',
 'Pagamentos da prefeitura a quatro grafias da SEF-MG (SECRETARIA DE ESTADO DA FAZENDA - SEFAZ, 2 pagamentos, R$ 330.970 em 2025, Secretaria de Estado de Fazenda de Minas Gerais, 13, R$ 87.250, SECRETARIA DO ESTADO DA FAZENDA, 2, R$ 1.133, e SECRETARIA DE ESTADO DA FAZENDA DE MINAS GERAIS, 4, R$ 537), cerca de R$ 420 mil. Fonte: relatório Pagamento de despesa do portal Contas Públicas',
 'semente', 'E', 'E', '2026-12-18'),
('17504325000104', 'Centrais de Abastecimento de Minas Gerais S.A. (CEASA-MG)', 'incluido',
 'compra em Contagem em 2026 (2 compras no PNCP) e pagamento da prefeitura a ela: critério do Ramon de 18/12/2026. É empresa estatal e não órgão: conferir se fica',
 '9 pagamentos da prefeitura a CENTRAIS DE ABASTECIMENTO DE MINAS GERAIS S.A CEASA MG, R$ 1.443 em 2025. Fonte: relatório Pagamento de despesa do portal Contas Públicas',
 'semente', 'E', 'E', '2026-12-18'),
('05487631000109', 'Secretaria de Estado de Justiça e Segurança Pública (SEJUSP-MG)', 'incluido',
 'compra em Contagem em 2026 (10 compras no PNCP) e convênio com a prefeitura: critério do Ramon de 18/12/2026',
 'Duas transferências do portal de convênios e instrumentos congêneres (Transferências Recebidas) com concedente SEJUSP, em 2019 e 2020, e o contrato 174/2023 (SICOM, seq 3561488) que cita o convênio 1451000748/2020 com a SEJUSP-MG. É dinheiro da SEJUSP para a prefeitura, que é relação de convênio com o órgão',
 'semente', 'E', 'E', '2026-12-18'),
('00394494010441', 'Ministério da Justiça e Segurança Pública (unidade 0441)', 'incluido',
 'compra em Contagem em 2026 (13 compras no PNCP) de unidade do Ministério da Justiça, com convênio com a prefeitura: critério do Ramon de 18/12/2026. Prova pela raiz 00394494 do CNPJ, que é a do Ministério',
 'Seis transferências recebidas do Ministério da Justiça e Segurança Pública (2018, 2019, 2020 e 2024) no portal de convênios, e os convênios 880220/2018 (contrato 11688/2022, SICOM seq 3560990) e 880248/2018 (contrato 162/2023, SICOM seq 3561464) entre a prefeitura e o Ministério',
 'semente', 'F', 'E', '2026-12-18'),
('00394494011928', 'Ministério da Justiça e Segurança Pública (unidade 1928)', 'incluido',
 'compra em Contagem em 2026 (9 compras no PNCP) de unidade do Ministério da Justiça, com convênio com a prefeitura: critério do Ramon de 18/12/2026. Prova pela raiz 00394494',
 'Mesma prova da unidade 0441: seis transferências recebidas do Ministério da Justiça e os convênios 880220/2018 e 880248/2018, ligados pela raiz 00394494 do CNPJ',
 'semente', 'F', 'E', '2026-12-18'),
('00394494011090', 'Ministério da Justiça e Segurança Pública (unidade 1090)', 'incluido',
 'compra em Contagem em 2026 (3 compras no PNCP) de unidade do Ministério da Justiça, com convênio com a prefeitura: critério do Ramon de 18/12/2026. Prova pela raiz 00394494',
 'Mesma prova da unidade 0441: seis transferências recebidas do Ministério da Justiça e os convênios 880220/2018 e 880248/2018, ligados pela raiz 00394494 do CNPJ',
 'semente', 'F', 'E', '2026-12-18')
ON CONFLICT (cnpj) DO UPDATE SET situacao = 'incluido', motivo = EXCLUDED.motivo, prova = EXCLUDED.prova, decidido_em = EXCLUDED.decidido_em
WHERE orgao_do_cliente.origem <> 'pessoa';

-- Sem prova de dinheiro da prefeitura em 18/12/2026: ficam em dúvida, com os lugares onde se procurou, e a rotina procura de novo.
INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, prova, origem, esfera, poder, decidido_em) VALUES
('03389126000198', 'Corpo de Bombeiros Militar de Minas Gerais', 'duvida',
 'sem prova de dinheiro da prefeitura (4 compras em 2026). Procurado em 18/12/2026: texto das compras do PNCP, contratos do SICOM 2022 a 2026, 24 meses de pagamentos por nome do credor, transferências recebidas',
 NULL, 'semente', 'E', 'E', '2026-12-18'),
('17322264000164', 'Instituto de Metrologia e Qualidade de Minas Gerais (IMEQ)', 'duvida',
 'sem prova de dinheiro da prefeitura (35 compras em 2026). Procurado em 18/12/2026: texto das compras do PNCP, contratos do SICOM 2022 a 2026, 24 meses de pagamentos, transferências recebidas. Nenhum achado',
 NULL, 'semente', 'E', 'E', '2026-12-18'),
('65179400000151', 'Instituto Mineiro de Agropecuária (IMA)', 'duvida',
 'sem prova de dinheiro da prefeitura. Procurado em 18/12/2026: contratos do SICOM 2022 a 2026 (por CNPJ e por texto), 24 meses de pagamentos por nome, 76 transferências recebidas (só a SEAPA aparece, em 2022). Nenhum achado',
 NULL, 'semente', 'E', 'E', '2026-12-18')
ON CONFLICT (cnpj) DO NOTHING;

-- A Câmara (18561209000190): o documento do repasse que faltava na linha da 0011.
UPDATE orgao_do_cliente SET prova = 'Lei 5.539 de 18/12/2024 (LOA 2025), Câmara Municipal R$ 85.000.000: https://portal.contagem.mg.gov.br/arquivos/lei_5539_loa_2025_31101148.pdf. '
 || 'Lei 5.679 de 18/12/2025 (LOA 2026), Câmara Municipal R$ 96.500.000: https://portal.contagem.mg.gov.br/arquivos/lei_e_anexo_n_5679_09025435.pdf. '
 || 'Pagamentos no portal Contas Públicas: 18 pagamentos a CAMARA MUNICIPAL DE CONTAGEM, R$ 141.146.278 (R$ 90.454.201 em 2025 e R$ 50.692.076 em 2026 até 18/12)'
WHERE cnpj = '18561209000190' AND origem <> 'pessoa';
