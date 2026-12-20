-- Migração do banco do piloto de compras (20/12/2026): os 7 cadastros de órgão do Estado e da União saem da lista de órgãos da
-- prefeitura de Contagem, e a tabela passa a guardar quais classificações esperam a confirmação do setor no dia da implantação.
-- AVISO DE NÚMERO: foi pedida como 0031 provisória (a PR 217 leva a 0029 e a PR 216 vai para a 0030). Está como 0029 porque a
-- conferência da numeração (db.listar_migracoes) recusa salto, e a main termina na 0028. A fila renumera quando a ordem das PRs
-- fechar. Nada no conteúdo depende do número.
-- As decisões do Ramon de 20/12/2026, literais:
-- Decisão 29: "2.6.4- Decisão 29: Mantém eles fora, categorizados assim, mas com a confirmação pendente no dia da implantação, assim
-- como os que ficamos em dúvida." e "Decisão 29: mesma coisa: sai, e fica em lista pendente."
-- Decisão 24, sobre a TransCon e a FUNEC: "Decisão 24: não para as duas, com a ressalva da classificação".
-- Item 2.6.1: "A confirmação de que órgão entra e que órgão sai precisa estar no checklist de implantação do teste."
-- O fato: os 7 cadastros entraram pela migração 0012, com a prova de dinheiro da prefeitura (pagamento ou convênio) e origem
-- 'semente': a Polícia Militar (16695025000197), a Secretaria de Estado de Fazenda (16907746000113), a CEASA-MG (17504325000104),
-- a Secretaria de Estado de Justiça e Segurança Pública (05487631000109) e três unidades do Ministério da Justiça e Segurança
-- Pública (00394494010441, 00394494011928 e 00394494011090).
-- O que esta migração faz:
-- 1- cria a coluna confirmacao_pendente em orgao_do_cliente. Nula quer dizer que não há nada a confirmar. Com texto, a classificação
--    de hoje espera a confirmação do setor no dia da implantação, e o texto diz por quê, com a decisão citada.
-- 2- põe os 7 em 'excecao' com origem 'pessoa', do mesmo jeito que orgaos_do_cliente.decidir, e marca a confirmação pendente. A
--    prova continua na linha, a esfera e o poder também, e o motivo antigo fica escrito depois do novo.
-- 3- marca a confirmação pendente na TransCon (08435854000102) e na FUNEC (16694465000120), que continuam em 'excecao' com o motivo
--    da migração 0026.
-- 4- marca a confirmação pendente em todo órgão que está em 'duvida' (Decisão 27). O órgão novo que a rotina da noite ou a ligação
--    dos pagamentos abrir em dúvida já nasce com a mesma marca (orgaos_do_cliente.CONFIRMACAO_DA_DUVIDA, o mesmo texto daqui).
-- A Câmara Municipal (18561209000190) fica como a 0026 deixou, sem marca.
-- Efeitos:
-- 1- orgaos_do_cliente.listar deixa de devolver os 7. A leitura das compras e a do plano anual e a cópia dos contratos do portal federal
--    param de trazer compra e contrato novos deles, e a compra nova deles vai para compra_de_orgao_fora_da_lista.
-- 2- a fila da leitura de documentos (documentos_da_compra.pendentes, que desde a 0026 só traz compra de órgão 'incluido') pula as
--    compras dos 7 que esperavam leitura e as conta em puladas_fora_da_lista, na chave 'excecao'. Nada é escrito nem apagado nelas, e
--    elas voltam sozinhas para a fila se uma pessoa incluir o órgão.
-- 3- ligar compra publicada a um processo só aceita órgão 'incluido' (PR 200), então a compra deles deixa de se ligar a processo.
-- 4- a rotina da noite (classificar) e a ligação dos pagamentos não mudam órgão decidido por pessoa, então nenhuma das duas os põe de volta.
-- 5- orgaos_do_cliente.pendentes_de_confirmacao (só leitura) devolve a lista pendente inteira para o dia da implantação.
-- Nada é apagado: as compras, os documentos, os textos lidos, as partes e os contratos que já estão no banco ficam, cada linha com o
-- CNPJ do órgão de origem.
ALTER TABLE orgao_do_cliente
    ADD COLUMN confirmacao_pendente TEXT
        CHECK (confirmacao_pendente IS NULL OR length(btrim(confirmacao_pendente)) > 0);

UPDATE orgao_do_cliente
SET situacao = 'excecao', origem = 'pessoa', decidido_em = '2026-12-20',
    motivo = 'decisão do Ramon em 20/12/2026: "2.6.4- Decisão 29: Mantém eles fora, categorizados assim, mas com a confirmação '
          || 'pendente no dia da implantação, assim como os que ficamos em dúvida." e "Decisão 29: mesma coisa: sai, e fica em lista '
          || 'pendente." É cadastro de órgão do Estado ou da União, e a prova de dinheiro da prefeitura (migração 0012) fica na coluna '
          || 'prova. Motivo anterior: ' || motivo,
    confirmacao_pendente = 'Decisão 29 do Ramon, 20/12/2026: "Mantém eles fora, categorizados assim, mas com a confirmação pendente no '
          || 'dia da implantação, assim como os que ficamos em dúvida." e "Decisão 29: mesma coisa: sai, e fica em lista pendente." O '
          || 'setor confirma no dia da implantação se o órgão fica fora.'
WHERE cnpj IN ('16695025000197', '16907746000113', '17504325000104', '05487631000109', '00394494010441', '00394494011928',
               '00394494011090');

UPDATE orgao_do_cliente
SET confirmacao_pendente = 'Decisão 24 do Ramon, 20/12/2026: "Decisão 24: não para as duas, com a ressalva da classificação". A '
          || 'classificação de hoje (fora da lista desde a migração 0026) espera a confirmação do setor no dia da implantação.'
WHERE cnpj IN ('08435854000102', '16694465000120');

UPDATE orgao_do_cliente
SET confirmacao_pendente = 'Decisão 27 e Decisão 29 do Ramon, 20/12/2026 ("assim como os que ficamos em dúvida."): o órgão em dúvida '
          || 'espera a confirmação do setor no dia da implantação.'
WHERE situacao = 'duvida' AND confirmacao_pendente IS NULL;
