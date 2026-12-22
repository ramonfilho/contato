-- Migração do banco do piloto de compras de Contagem (20/12/2026, estendida em 21/12/2026): cada nome de secretaria, de órgão ou de fundo
-- que os contratos e as compras de Contagem trazem passa a ser ligado à secretaria certa, quando há fonte pública clara.
-- Número: o próximo livre da main (a 0035 é a dos itens do pedido). Não há reserva antecipada de número, e a pasta fica contínua de 1 a 36.
-- Decisão 54 do Ramon, 20/12/2026: "Decisão 54, sim." (Fundo Municipal de Saúde na Saúde e Fundo Municipal de Educação na Educação).
-- Ordem do Ramon, 21/12/2026: "As secretarias já vão cadastradas aqui. Na implantação a gente só muda coisas pontuais que forem necessárias,
-- como as do checklist."
-- O fato: o cadastro liga o nome que o contrato traz a uma secretaria pelo nome ou por um apelido (coluna secretaria.apelidos, a 0008),
-- comparados sem acento, sem maiúscula e com a pontuação virando espaço (plano_pdf.no_cadastro). Nome sem apelido só aparece ao setor central.
-- O que esta migração faz, sem apagar nada e sem repetir apelido (rodar de novo não muda nada):
--  1. cadastra as duas unidades da estrutura oficial que faltavam: a Chefia de Gabinete e o IPREVICON (indireta);
--  2. acrescenta apelidos: os dois fundos da Decisão 54 e, para os outros nomes, só os que têm fonte pública clara (o portal da prefeitura,
--     portal.contagem.mg.gov.br/portal/secretarias, e a Lei Complementar 380/2025). A fonte de cada fundo é o que a página mostra: Cultura
--     (FMIC e FUMPAC) e Obras (Saneamento) o citam na competência, a Habitação só diz "monitorar os recursos" do FUMHIS, e a Controladoria só
--     traz o Fundo Municipal de Controle Interno como item de menu, sem texto de competência (as duas ligações ficam, e viram linha do
--     checklist de implantação para a prefeitura confirmar). Os nomes
--     sem fonte clara (Unidade Única, a Prefeitura inteira, o fundo da assistência social e outros) NÃO entram, e ficam só para o setor central.
-- A lista das ligações, com a fonte de cada uma, está em docs/mudancas/decisao-54-fundos-nas-secretarias.md. contato/dados/cadastro_do_piloto_de_compras.json
-- leva os mesmos apelidos, porque semear_cadastro regrava a coluna inteira a partir dele e desfaria esta migração se o arquivo não os tivesse.
-- Nada é apagado nem regravado nos contratos: a ligação é feita na leitura, pelo nome que cada contrato já traz.
INSERT INTO secretaria (prefeitura_id, slug, nome, administracao, apelidos)
SELECT p.id, nova.slug, nova.nome, nova.administracao, '[]'
FROM prefeitura p, (VALUES
    ('chefia-de-gabinete', 'Chefia de Gabinete', 'direta'),
    ('iprevicon', 'Instituto de Previdência dos Servidores Públicos do Município de Contagem - IPREVICON', 'indireta')
) AS nova (slug, nome, administracao)
WHERE p.slug = 'contagem'
ON CONFLICT (prefeitura_id, slug) DO NOTHING;

UPDATE secretaria s
SET apelidos = (
    s.apelidos::jsonb || COALESCE((
        SELECT jsonb_agg(novo.nome ORDER BY novo.ordem)
        FROM (VALUES
        (1, 'saude', 'FMS FUNDO MUNICIPAL DE SAÚDE'),
        (2, 'saude', 'FUNDO MUNICIPAL DE SAÚDE'),
        (3, 'educacao', 'FME FUNDO MUNICIPAL DE EDUCAÇÃO'),
        (4, 'obras', 'SECRETARIA MUNICIPAL DE OBRAS E SERVIÇOS URBANOS'),
        (5, 'obras', 'SEC MUN DE OBRAS E SERVICOS URBANOS'),
        (6, 'obras', 'FUNDO MUNICIPAL DE SANEAMENTO'),
        (7, 'transcon', 'TRANSCON AUTARQUIA MUNICIPAL DE TRÂNSITO E TRANS'),
        (8, 'transcon', 'TRANSCON AUTARQUIA MUNICIPAL DE TRANSITO E TRANSPO'),
        (9, 'transcon', 'TRANSCON AUTARQUIA MUNICIPAL DE TRÂNSITO E TRANSP'),
        (10, 'transcon', 'Autarquia Municipal de Trânsito e Transporte de Contagem'),
        (11, 'fundacao-de-ensino-de-contagem', 'FUNEC FUNDAÇÃO DE ENSINO DE CONTAGEM'),
        (12, 'direitos-humanos-e-cidadania', 'SECRETARIA MUNICIPAL DE DIREITOS HUMANOS E CIDADAN'),
        (13, 'meio-ambiente-e-desenvolvimento-sustentavel', 'SECRETARIA MUN. DE MEIO AMBIENTE E DESENV. SUSTENT'),
        (14, 'desenvolvimento-social-e-seguranca-alimentar', 'SECRETARIA MUN. DE DESENV. SOCIAL, TRABALHO E SAN'),
        (15, 'desenvolvimento-social-e-seguranca-alimentar', 'Secretaria Municipal de Desenvolvimento Social, Trabalho e Segurança Alimentar'),
        (16, 'planejamento-orcamento-e-gestao', 'SECRETARIA MUNICIPAL DE PLANEJAMENTO, ORÇAMENTO E'),
        (17, 'governo-e-participacao-popular', 'Secretaria Municipal de Governo'),
        (18, 'licitacao-e-contratos', 'SECRETARIA MUNICIPAL DE LICITAÇÕES E CONTRATOS'),
        (19, 'esportes-e-lazer', 'SECRETARIA MUNICIPAL DE ESPORTE,LAZER E JUVENT'),
        (20, 'esportes-e-lazer', 'SECRETARIA MUNICIPAL DE ESPORTE, LAZER E JUVENTUDE'),
        (21, 'esportes-e-lazer', 'SECRETARIA MUNICIPAL DE ESPORTE E LAZER'),
        (22, 'parques-e-pracas-de-contagem', 'PARC AUTARQUIA MUNICIPAL DE PARQUES E PRACAS DE C'),
        (23, 'parques-e-pracas-de-contagem', 'PARC AUTARQUIA MUNICIPAL DE PARQUES E PRAÇAS DE'),
        (24, 'parques-e-pracas-de-contagem', 'AUTARQUIA MUNICIPAL DE PARQUES E PRAÇAS CONTAGEM - PARC'),
        (25, 'administracao', 'SECRETARIA MUNICIPAL DE ADMINISTRCAO'),
        (26, 'desenvolvimento-economico', 'SECRETARIA MUNICIPAL DE DESENV.ECONÔMICO'),
        (27, 'cultura', 'FMIC FUNDO MUNICIPAL DE INCENTIVO À CULTURA'),
        (28, 'cultura', 'FUMPAC FUNDO MUNICIPAL DE PROTEÇÃO AO PATRIMÔNIO'),
        (29, 'habitacao', 'FUMHIS FUNDO MUNICIPAL DE HABITAÇÃO E INTERESSE'),
        (30, 'controladoria-geral-do-municipio', 'FMCI FUNDO MUNICIPAL DE CONTROLE INTERNO'),
        (31, 'iprevicon', 'INSTITUTO DE PREVIDENCIA SERV PUBLICOS IPREVICON'),
        (32, 'gabinete-da-prefeita', 'Gabinete do Prefeito'),
        (33, 'geral', 'Secretaria-Geral do Município')
        ) AS novo (ordem, slug, nome)
        WHERE novo.slug = s.slug AND NOT s.apelidos::jsonb @> to_jsonb(novo.nome)
    ), '[]'::jsonb)
)::text
FROM prefeitura p
WHERE s.prefeitura_id = p.id AND p.slug = 'contagem'
  AND s.slug = ANY (ARRAY['administracao', 'controladoria-geral-do-municipio', 'cultura', 'desenvolvimento-economico', 'desenvolvimento-social-e-seguranca-alimentar', 'direitos-humanos-e-cidadania', 'educacao', 'esportes-e-lazer', 'fundacao-de-ensino-de-contagem', 'gabinete-da-prefeita', 'geral', 'governo-e-participacao-popular', 'habitacao', 'iprevicon', 'licitacao-e-contratos', 'meio-ambiente-e-desenvolvimento-sustentavel', 'obras', 'parques-e-pracas-de-contagem', 'planejamento-orcamento-e-gestao', 'saude', 'transcon']);
