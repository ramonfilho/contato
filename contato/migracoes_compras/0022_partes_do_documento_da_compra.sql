-- Migração 0022 do banco do piloto de compras (19/12/2026): as partes de cada documento da compra (edital, termo de referência,
-- estudo técnico, minuta de contrato e anexo), para a IA ler só a parte certa (item 0.1.3 do fluxo da compra).
-- NÚMERO: nasceu como 0015, passou a 0017 e depois a 0022 em 19/12/2026, porque a main recebeu a 0015 (catálogo federal) e a 0016 (normas por artigo). Outros PRs
-- podem entrar na frente, e o agente de publicação renumera.
-- Entrada: o texto de cada documento com as páginas separadas por quebra de página (texto_do_documento_da_compra, migração 0013),
-- cortado por contato/partes_do_documento_da_compra.py (regra versão 2, que passou a reconhecer a ata de registro de preços como tipo próprio).
-- O que acontece: cada parte é uma linha com o tipo, a página inicial e a final, se a separação é segura ou duvidosa (e o motivo da
-- dúvida), o texto da parte e a versão da regra que separou. A chave é (compra, documento, ordem da parte), então gravar de novo o
-- mesmo documento atualiza as mesmas linhas e não duplica. O papel da função do banco não apaga linha, então a regra nova marca as
-- linhas da separação antiga como não vigentes (vigente = FALSE) e as que ela acha de novo voltam a valer, como na
-- referencia_ao_plano_na_compra (migração 0009).
-- Saída: parte_do_documento_da_compra.
CREATE TABLE parte_do_documento_da_compra (
    chave_compra TEXT NOT NULL,
    sequencial_documento INTEGER NOT NULL,
    ordem INTEGER NOT NULL CHECK (ordem >= 1),        -- a posição da parte dentro do documento, a partir de 1
    tipo TEXT NOT NULL CHECK (tipo IN ('edital', 'termo_de_referencia', 'estudo_tecnico', 'minuta_de_contrato', 'ata_de_registro_de_precos', 'anexo', 'nao_identificada')),
    pagina_inicial INTEGER NOT NULL CHECK (pagina_inicial >= 1),
    pagina_final INTEGER NOT NULL,
    titulo TEXT,                                      -- o título achado na página, vazio quando a parte é não identificada
    separacao TEXT NOT NULL CHECK (separacao IN ('segura', 'duvidosa')),
    motivo TEXT,                                      -- por que a separação é duvidosa, vazio quando é segura
    texto TEXT NOT NULL,
    versao_da_regra TEXT NOT NULL,                    -- VERSAO_DA_REGRA de contato/partes_do_documento_da_compra.py quando separou
    vigente BOOLEAN NOT NULL DEFAULT TRUE,            -- falso quando uma separação mais nova do mesmo documento não tem mais esta parte
    gravado_em TEXT NOT NULL,
    PRIMARY KEY (chave_compra, sequencial_documento, ordem),
    CHECK (pagina_final >= pagina_inicial),
    CHECK (separacao = 'segura' OR motivo IS NOT NULL),
    FOREIGN KEY (chave_compra, sequencial_documento) REFERENCES documento_da_compra (chave_compra, sequencial_documento) ON DELETE CASCADE
);
CREATE INDEX parte_do_documento_da_compra_por_tipo ON parte_do_documento_da_compra (chave_compra, tipo) WHERE vigente;
