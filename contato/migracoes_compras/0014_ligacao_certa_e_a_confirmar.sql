-- Migração 0014 do banco do piloto de compras de Contagem (18/12/2026): a ligação "certa" só com objeto, secretaria e valor fechando (ou o edital citando a
-- linha), e o estado separado "a_confirmar" para todo o resto (item 9 do sistema 1, contato/ligacao_conferida.py). Mexe só em ligacao_do_plano_anual
-- (migrações 0005, 0012 e 0013) e em rodada_da_noite. AVISO DE NÚMERO: o ramo desta PR não tem a da PR 179 (leitor de atas), que o coordenador numerou 0014, e o aplicador de migrações recusa salto de número. Este arquivo é 0014 só para o teste rodar, e quem publica renumera para 0015 quando a 179 entrar antes.
--
-- 1- situacao ganha "a_confirmar": a ligação que o programa ou a leitura achou, mas em que objeto, secretaria ou valor não fecham. O motivo de cada
--    um que não fechou fica gravado em `motivo` e em `prova`. A conferência às cegas de 18/12 confirmou só 5 de 20 prováveis, então a_confirmar nunca conta como certa.
-- 2- como ganha "carga" (a carga única preparada fora da nuvem, com o objeto lido por pessoa ou agente) e "regra" (a rotina da noite, com o objeto pelo
--    vocabulário de compras ou por parecença com o que a carga já ligou à mesma linha). As duas gravam a prova.
-- 3- prova passa a ser obrigatória também para "carga" e "regra".
-- 4- rodada_da_noite ganha o passo "ligacao_conferida".
ALTER TABLE ligacao_do_plano_anual DROP CONSTRAINT ligacao_do_plano_anual_situacao_check;
ALTER TABLE ligacao_do_plano_anual ADD CONSTRAINT ligacao_do_plano_anual_situacao_check
    CHECK (situacao IN ('certa', 'duvida', 'a_confirmar'));
ALTER TABLE ligacao_do_plano_anual DROP CONSTRAINT ligacao_do_plano_anual_como_check;
ALTER TABLE ligacao_do_plano_anual ADD CONSTRAINT ligacao_do_plano_anual_como_check
    CHECK (como IN ('identificador', 'edital', 'grupo', 'comparacao', 'modelo', 'carga', 'regra'));
ALTER TABLE ligacao_do_plano_anual DROP CONSTRAINT ligacao_do_plano_anual_prova_check;
ALTER TABLE ligacao_do_plano_anual ADD CONSTRAINT ligacao_do_plano_anual_prova_check
    CHECK (como NOT IN ('edital', 'grupo', 'carga', 'regra') OR COALESCE(prova, '') <> '');
ALTER TABLE rodada_da_noite DROP CONSTRAINT rodada_da_noite_passo_check;
ALTER TABLE rodada_da_noite ADD CONSTRAINT rodada_da_noite_passo_check
    CHECK (passo IN ('copia', 'compras', 'documentos', 'ligacao_pela_prova', 'candidatos', 'ligacao_conferida'));

-- 5- alvo_sem_ligacao: a compra, o contrato ou a ata que a rotina da noite olhou e nenhuma linha do plano atende, com o motivo. Sem DELETE: o que passou a ter
--    ligação fica com vigente = falso.
CREATE TABLE alvo_sem_ligacao (
    tipo_alvo TEXT NOT NULL CHECK (tipo_alvo IN ('compra', 'contrato', 'ata')),
    fonte_do_alvo TEXT NOT NULL,
    chave_alvo TEXT NOT NULL,
    motivo TEXT NOT NULL CHECK (motivo IN ('nenhuma_linha_com_o_assunto')),
    detalhe TEXT NOT NULL,
    vigente BOOLEAN NOT NULL DEFAULT TRUE,
    calculada_em TEXT NOT NULL,
    PRIMARY KEY (tipo_alvo, fonte_do_alvo, chave_alvo)
);
