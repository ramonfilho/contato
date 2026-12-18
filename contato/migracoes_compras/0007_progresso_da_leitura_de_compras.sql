-- Onde a leitura das compras de um órgão parou (terceiro pacote do piloto, 18/12/2026). A função dos leitores (fora da rede
-- privada, sem banco) lê o portal por páginas dentro do tempo de uma Lambda e, quando o tempo acaba, a próxima chamada
-- (o relógio do dia seguinte, ou a mesma entrada mandada de novo) continua da página em que a anterior parou.
-- Uma linha por órgão, ano da janela e modalidade. O ciclo é o dia (AAAA-MM-DD) em que a leitura começou: linha de um
-- ciclo antigo não vale, e a leitura recomeça da página 1.
CREATE TABLE progresso_da_leitura_de_compras (
    cnpj_orgao TEXT NOT NULL,
    ano INTEGER NOT NULL,                     -- o ano da janela lida (as janelas são de 1º de janeiro a 31 de dezembro, ou até o ciclo)
    modalidade INTEGER NOT NULL,
    ciclo TEXT NOT NULL,
    proxima_pagina INTEGER NOT NULL CHECK (proxima_pagina >= 1),
    recebidos INTEGER NOT NULL CHECK (recebidos >= 0),   -- compras recebidas do portal até a última página gravada
    total_na_fonte INTEGER NOT NULL,
    concluida_em TEXT,                        -- vazio enquanto falta página
    atualizada_em TEXT NOT NULL,
    PRIMARY KEY (cnpj_orgao, ano, modalidade)
);
