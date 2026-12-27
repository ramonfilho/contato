-- Migração 0055 do banco do piloto de compras (26/12/2026): a resposta que o modelo deu na tela Compras parecidas, guardada para as próximas vezes.
-- NÚMERO: a 0054 é a de quem cria os acessos da secretaria. Se esta subir antes dela, troca de número com ela.
--
-- Para que serve: as mesmas palavras darem a mesma resposta. O modelo muda de resposta de uma vez para a outra com a mesma pergunta (Ramon, 26/12/2026: "resultado diferente
-- para palavra em caixa baixa e outro para caixa alta"). Quem usa: contato/respostas_guardadas.py. Como se prova: tests/test_mesmas_palavras.py.
-- Entrada: a chave, que é o resumo (sha256) da pergunta inteira, e a resposta, só com chaves de compra e a palavra do modelo. O texto do pedido não entra.
-- Saída: a tabela nova, vazia. Nada é apagado nem regravado.

CREATE TABLE resposta_guardada_do_modelo (
    chave TEXT PRIMARY KEY CHECK (chave ~ '^[0-9a-f]{64}$'),
    resposta JSONB NOT NULL,
    guardada_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
