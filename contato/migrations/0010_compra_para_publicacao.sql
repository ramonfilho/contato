-- Migração 0010 (09/12/2026): as compras que só existem na tabela antiga compra entram na tabela publicacao.
--
-- A tabela compra recebe as compras do Portal Nacional desde 16/11/2026, e a tabela publicacao só começou a receber em
-- 08/12/2026, às 15:23. O retrato de 09/12/2026 (analises/contagens/compras_so_na_tabela_antiga.py) achou 3.261 compras
-- só na antiga, todas de dispensa (modalidade 8), publicadas de 16/11 a 08/12/2026. Delas, 2.857 são dos dias 07 e
-- 08/12 e foram lidas antes de a gravação na tabela nova começar. As outras 404 são de dias em que a tabela nova já
-- tem o total que o Portal lista hoje: o Portal listava essas compras quando elas foram lidas e, pelo registro de
-- leitura, deixou de listar. Nenhuma das 3.261 tinha valor negativo nem número de controle fora do padrão.
--
-- A cópia só insere. Ela não apaga nem altera linha da tabela compra, e não mexe na publicação que a tabela nova já
-- tem. Cada coluna da compra vai para a coluna de mesmo nome, a fonte é pncp e a etapa é compra, porque a tabela antiga
-- só guarda compra do Portal Nacional. A coluna que a tabela antiga não tem (esfera, poder, situação, valor final e as
-- outras) fica nula, e cancelada fica com o padrão da tabela (0), porque a antiga nunca guardou a situação da compra.
-- A compra com valor negativo ou com número de controle vazio fica de fora, porque a tabela nova recusa os dois.
-- Rodar de novo não copia nada.
--
-- Correção de 09/12/2026, feita depois da cópia. Este comentário dizia que a releitura completava a compra que o
-- Portal ainda lista, e a medição do mesmo dia mostrou que a cópia sozinha impedia isso. A linha copiada entrou na
-- conta do registro de leitura, os dias 07 e 08/12 passaram a parecer inteiros (2.398 gravadas para 2.380 listadas, e
-- 2.634 para 2.615) e a conferência do laço, que só relê o dia com menos de 98 por cento gravado, deixaria os dois de
-- fora. O conserto está em contato/publicacao.py: a conta do dia (contar_do_dia) deixa de fora a compra copiada que
-- nenhum leitor regravou. Com isso a conferência relê o dia quando ele sai da janela aberta, e a releitura regrava a
-- linha inteira pela mesma chave. A compra que o Portal não lista mais fica como copiada, e a marca de produto dela
-- vem do recálculo só das copiadas (contato/marca.py, recalcular com so_copiadas), que não refaz a marca das outras.

INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, uf, ibge, municipio, modalidade, modo_disputa,
                        objeto, valor_estimado, publicada_em, abre_em, encerra_em, link_origem, lido_em, atualizado_em)
SELECT 'pncp', c.numero_controle, 'compra', c.cnpj_orgao, c.orgao, c.uf, c.ibge, c.municipio, c.modalidade,
       c.modo_disputa, c.objeto, c.valor_estimado, c.publicada_em, c.abre_em, c.encerra_em, c.link_origem, c.lido_em,
       c.atualizado_em
FROM compra c
WHERE c.numero_controle <> ''
  AND (c.valor_estimado IS NULL OR c.valor_estimado >= 0)
  AND NOT EXISTS (SELECT 1 FROM publicacao p WHERE p.fonte = 'pncp' AND p.chave_origem = c.numero_controle)
ON CONFLICT (fonte, chave_origem) DO NOTHING;
