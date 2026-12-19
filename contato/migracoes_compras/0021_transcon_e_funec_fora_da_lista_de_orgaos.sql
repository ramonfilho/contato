-- Migração do banco do piloto de compras (19/12/2026): a TransCon, a FUNEC e a Câmara Municipal saem da lista de órgãos da
-- prefeitura de Contagem.
-- AVISO DE NÚMERO: escrita como 0021 porque a main vai até a 0020 (a das exigências da requisição, do aviso e das atas, PR 192). Se
-- outro ramo tomar a 0021 antes, a fila de publicação renumera (nada no conteúdo depende do número).
-- Regra do Ramon de 19/12/2026, 16:57:13, que decide quem fica na lista: "se é dinheiro que sai da prefeitura e tem processo de compra
-- (tipo esse: termo de referência, estudo técnico, pedido, etc.), ou seja, se alguém da secretaria de compras vai precisar fazer algum
-- tipo de processo para que essas compras ocorram, então tem que ficar dentro. Se não, fica fora." E a ordem dele, na mesma conversa,
-- sobre a TransCon e a FUNEC: "2.6- oK, então separa."
-- O fato: a TransCon (08435854000102) e a FUNEC, Fundação de Ensino de Contagem (16694465000120), publicam as compras com CNPJ
-- próprio e conduzem os processos com setor de licitações próprio. As duas entraram pela semente da migração 0011 ("23- ok." de 18/12).
-- A Câmara Municipal (18561209000190) entrou pela semente da 0011, pelo critério de 18/12 (o dinheiro sai da prefeitura para ela). Nos
-- 3 editais dela, a compra é conduzida por agentes nomeados por portaria da própria Câmara. A prova do repasse (migração 0012) fica na linha.
-- O que esta migração faz: põe as três em 'excecao' com origem 'pessoa', do mesmo jeito que orgaos_do_cliente.decidir. Com isso:
-- 1- orgaos_do_cliente.listar deixa de devolver os três CNPJs. A leitura das compras e a do plano anual (que pedem a lista) e a cópia
--    dos contratos do portal federal (que pede a lista) param de trazer compra e contrato novos deles, e a compra nova deles vai para
--    compra_de_orgao_fora_da_lista. Os contratos do arquivo do Tribunal de Contas vêm pela cidade, sem CNPJ, e continuam chegando.
-- 2- a rotina da noite (classificar) e a ligação dos pagamentos não mudam órgão decidido por pessoa, então nenhuma das duas os põe de volta.
-- 3- ligar compra publicada a um processo só aceita órgão 'incluido' (PR 200), então a compra deles deixa de se ligar a processo.
-- Nada é apagado: as compras, os documentos, os textos e os contratos que já estão no banco ficam, cada linha com o CNPJ do órgão
-- de origem, e a busca da tela continua achando esses textos.
UPDATE orgao_do_cliente
SET situacao = 'excecao', origem = 'pessoa', decidido_em = '2026-12-19',
    motivo = 'decisão do Ramon em 19/12/2026, "2.6- oK, então separa.", pela regra das 16:57:13: "se alguém da secretaria de compras '
          || 'vai precisar fazer algum tipo de processo para que essas compras ocorram, então tem que ficar dentro. Se não, fica fora." '
          || 'A TransCon publica as compras com CNPJ próprio e conduz os processos com setor de licitações próprio.'
WHERE cnpj = '08435854000102';

UPDATE orgao_do_cliente
SET situacao = 'excecao', origem = 'pessoa', decidido_em = '2026-12-19',
    motivo = 'decisão do Ramon em 19/12/2026, "2.6- oK, então separa.", pela regra das 16:57:13: "se alguém da secretaria de compras '
          || 'vai precisar fazer algum tipo de processo para que essas compras ocorram, então tem que ficar dentro. Se não, fica fora." '
          || 'A FUNEC (Fundação de Ensino de Contagem) publica as compras com CNPJ próprio e conduz os processos com setor de licitações próprio.'
WHERE cnpj = '16694465000120';

UPDATE orgao_do_cliente
SET situacao = 'excecao', origem = 'pessoa', decidido_em = '2026-12-19',
    motivo = 'regra do Ramon de 19/12/2026 às 16:57:13: "se é dinheiro que sai da prefeitura e tem processo de compra (tipo esse: termo '
          || 'de referência, estudo técnico, pedido, etc.), ou seja, se alguém da secretaria de compras vai precisar fazer algum tipo de '
          || 'processo para que essas compras ocorram, então tem que ficar dentro. Se não, fica fora." Fato lido nos 3 editais da Câmara: '
          || 'a compra é conduzida por agentes nomeados por portaria da própria Câmara.'
WHERE cnpj = '18561209000190';
