-- Migração do banco do piloto de compras de Contagem (20/12/2026): os contratos do Fundo Municipal de Saúde passam a ser da Secretaria
-- Municipal de Saúde, e os do Fundo Municipal de Educação, da Secretaria Municipal de Educação.
-- NÚMERO PROVISÓRIO: 0038. As 0035, 0036 e 0037 estão reservadas por PRs abertos, então a checagem de numeração acusa o salto, e isso é
-- esperado. Quem entrar depois renumera na junta. Nada no conteúdo depende do número.
-- Decisão 54 do Ramon, 20/12/2026: "Decisão 54, sim." A pergunta era: "ligo os contratos do Fundo Municipal de Saúde à Secretaria de
-- Saúde e os do Fundo Municipal de Educação à Secretaria de Educação?"
-- O fato: o cadastro não reconhecia "FMS   FUNDO MUNICIPAL DE SAÚDE" (485 contratos em contrato_do_cliente) nem "FME   FUNDO MUNICIPAL
-- DE EDUCAÇÃO" (187). O cadastro liga um nome de secretaria dos contratos e das compras a uma secretaria pelo nome ou por um apelido
-- (coluna secretaria.apelidos, a 0008), comparados sem acento, sem maiúscula e com os espaços juntados (plano_pdf.no_cadastro). Sem
-- apelido, a busca geral e a aba de fornecedores só mostravam esses contratos ao setor central: a Saúde via 75 e a Educação 3.
-- O que esta migração faz: acrescenta apelidos à Secretaria Municipal de Saúde (slug saude) e à de Educação (slug educacao) da prefeitura
-- de Contagem, sem tirar nenhum que já esteja lá e sem repetir (rodar de novo não muda nada). A grafia é a que está nos dados:
-- Saúde: "FMS FUNDO MUNICIPAL DE SAÚDE" (485 contratos, e o mesmo nome sem acento com 3) e "FUNDO MUNICIPAL DE SAÚDE" (12, vem escrito
--   "SAúDE" no portal, e é o mesmo fundo sem a sigla na frente).
-- Educação: "FME FUNDO MUNICIPAL DE EDUCAÇÃO" (187, e o mesmo nome sem acento com 3).
-- Nenhum outro órgão é ligado. O contato/dados/cadastro_do_piloto_de_compras.json leva os mesmos apelidos, porque semear_cadastro regrava
-- a coluna inteira a partir dele e desfaria esta migração se o arquivo não os tivesse.
-- Nada é apagado nem regravado nos contratos: a ligação é feita na leitura, pelo nome que cada contrato já traz.
UPDATE secretaria s
SET apelidos = (
    s.apelidos::jsonb || COALESCE((
        SELECT jsonb_agg(novo.nome ORDER BY novo.ordem)
        FROM (VALUES (1, 'FMS FUNDO MUNICIPAL DE SAÚDE'), (2, 'FUNDO MUNICIPAL DE SAÚDE')) AS novo (ordem, nome)
        WHERE NOT s.apelidos::jsonb @> to_jsonb(novo.nome)
    ), '[]'::jsonb)
)::text
FROM prefeitura p
WHERE s.prefeitura_id = p.id AND p.slug = 'contagem' AND s.slug = 'saude';

UPDATE secretaria s
SET apelidos = (
    s.apelidos::jsonb || COALESCE((
        SELECT jsonb_agg(novo.nome ORDER BY novo.ordem)
        FROM (VALUES (1, 'FME FUNDO MUNICIPAL DE EDUCAÇÃO')) AS novo (ordem, nome)
        WHERE NOT s.apelidos::jsonb @> to_jsonb(novo.nome)
    ), '[]'::jsonb)
)::text
FROM prefeitura p
WHERE s.prefeitura_id = p.id AND p.slug = 'contagem' AND s.slug = 'educacao';
