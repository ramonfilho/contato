-- Migração 0053 do banco do piloto de compras de Contagem (25/12/2026): a marca do item que o portal recusou, para todas as filas dos leitores das compras.
-- NÚMERO: a 0052 é a das palavras prontas da busca geral (PR 429). O código de produção recusa a numeração com salto, então esta só sobe com ela ou depois dela.
--
-- Para que serve: o leitor para na primeira recusa, porque o robô é honesto. Sem memória dela, a rodada seguinte começava pelo mesmo item, parava nele outra vez, e os de
-- trás nunca eram lidos. A regra mora em carga_mapa/recusa_do_portal.py, e esta tabela só guarda a marca de cada item entre as rodadas.
-- Entrada: a fila (contato/recusas_no_banco.py, FILAS), o item dela e a marca, que é um texto: "o portal recusou 2 vezes, a última em 2026-12-25T00:41:10-03:00: HTTP 500
-- ao pedir o arquivo 1 da compra".
-- O que acontece: uma linha por item de cada fila. A marca nova troca a antiga, e o item que o portal entrega fica sem marca, porque a função do banco não apaga linha.
-- Saída: a tabela nova, vazia. Nada é apagado nem regravado.

CREATE TABLE item_recusado_pelo_portal (
    fila TEXT NOT NULL,
    item TEXT NOT NULL,      -- o nome que o leitor dá: a chave da compra, a chave com o número do arquivo ("...#3"), o mês, o órgão com o ano
    marca TEXT,              -- nula quando o portal já entregou o item
    PRIMARY KEY (fila, item)
);
