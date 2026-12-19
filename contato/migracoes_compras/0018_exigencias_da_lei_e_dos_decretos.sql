-- Migração 0018 do banco do piloto de compras de Contagem (19/12/2026): a lista do que a Lei 14.133 e os decretos de Contagem mandam
-- cada documento da compra conter, com o artigo que obriga (item 0.1.5).
-- NÚMERO: a 0014, a 0015, a 0016 e a 0017 estão reservadas para pacotes em andamento, e a publicação só passa quando elas entrarem,
-- porque contato.db.listar_migracoes recusa numeração com salto.
--
-- Para que serve: a conferência dos documentos (item 6.1) compara cada documento com esta lista e mostra o erro com o artigo.
-- Entrada: contato/dados/exigencias_da_lei_e_dos_decretos.jsonl, que a função da migração grava a cada publicação
-- (contato/exigencias_da_compra.py).
-- O que acontece: a carga grava a exigência nova, atualiza a que mudou e marca com a data a que saiu do arquivo. Nada é apagado, porque
-- o usuário do piloto não tem DELETE, e a exigência retirada fica com retirada_em preenchida.
-- Saída: exigencia_do_documento_da_compra. A norma é apontada por norma, número, ano e artigo, sem chave estrangeira para a tabela das
-- normas.
CREATE TABLE exigencia_do_documento_da_compra (
    chave TEXT PRIMARY KEY,                      -- norma, artigo, dispositivo e documento, como lei-14133-2021-art-18-par1-i-estudo-tecnico
    documento TEXT NOT NULL CHECK (documento IN ('estudo_tecnico', 'termo_de_referencia', 'pesquisa_de_precos', 'edital', 'contrato',
                                                 'processo')),  -- processo: a norma manda fazer e não diz em qual documento
    exigencia TEXT NOT NULL,                     -- o que precisa constar, em uma frase
    norma TEXT NOT NULL CHECK (norma IN ('lei', 'decreto')),
    numero INTEGER NOT NULL,
    ano INTEGER NOT NULL,
    artigo TEXT NOT NULL,                        -- 18, 44-A
    dispositivo TEXT NOT NULL,                   -- caput, II, "§ 1º, II", "XXIII, a", "parágrafo único"
    trecho TEXT NOT NULL,                        -- o texto literal do dispositivo que obriga
    trecho_do_comando TEXT,                      -- o texto literal que abre a lista ("conterá os seguintes elementos"), quando o dispositivo é item dela
    quando_se_aplica TEXT NOT NULL CHECK (quando_se_aplica IN ('sempre', 'valor', 'modalidade', 'objeto', 'situacao')),
    condicao TEXT,                               -- a condição que a norma põe, vazia quando a exigência vale sempre
    conferencia TEXT NOT NULL CHECK (conferencia IN ('texto', 'pessoa')),  -- texto: lendo o documento dá para dizer. pessoa: pede avaliação
    gravada_em TEXT NOT NULL,
    atualizada_em TEXT NOT NULL,                 -- a última vez em que o conteúdo mudou
    retirada_em TEXT,                            -- quando a exigência saiu do arquivo. Vazia enquanto ela vale
    CHECK ((quando_se_aplica = 'sempre') = (condicao IS NULL))
);
CREATE INDEX exigencia_do_documento_da_compra_documento ON exigencia_do_documento_da_compra (documento) WHERE retirada_em IS NULL;
CREATE INDEX exigencia_do_documento_da_compra_norma ON exigencia_do_documento_da_compra (norma, numero, ano, artigo);
