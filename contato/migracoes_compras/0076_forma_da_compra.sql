-- Migração 0076 do banco do piloto de compras (31/12/2026): a forma da compra que a pessoa escolhe, e a justificativa de seguir sem estudo ou sem licitação.
-- Para que serve: a forma (dispensa por valor, licitação, fornecedor único, emergência ou compra por ata) mora em campo_da_compra, que já guarda quem gravou e quando, e nunca apaga a linha de antes.
-- O motivo dela, e o porquê de não haver estudo, são frases, e não cabiam nos 200 caracteres dos outros campos.
-- O texto da justificativa fica na linha de quem a aprovou ou devolveu, na etapa do estudo. O motivo de não haver licitação fica na da aprovação do termo.
-- Quem grava e lê: contato/compra_em_andamento.py. O tamanho de cada campo continua conferido no código.
ALTER TABLE campo_da_compra DROP CONSTRAINT campo_da_compra_valor_check;
ALTER TABLE campo_da_compra ADD CONSTRAINT campo_da_compra_valor_check CHECK (length(valor) BETWEEN 1 AND CASE WHEN campo IN ('motivo_da_forma', 'porque_sem_estudo') THEN 600 ELSE 200 END);

ALTER TABLE andamento_da_compra DROP CONSTRAINT a_resposta_e_de_quem_libera;
ALTER TABLE andamento_da_compra ADD CONSTRAINT a_resposta_e_de_quem_libera CHECK (
  (resposta IS NULL AND dia IS NULL AND numero IS NULL AND (texto IS NULL OR (etapa = 'termo-de-referencia' AND acao = 'aprovou') OR (etapa = 'estudo-tecnico' AND acao IN ('aprovou', 'devolveu'))))
  OR (dia IS NOT NULL AND (por, acao, resposta) IN (
    ('orcamento', 'aprovou', 'ha_dinheiro'), ('orcamento', 'devolveu', 'nao_ha_dinheiro'),
    ('juridico', 'aprovou', 'favoravel'), ('juridico', 'devolveu', 'com_correcoes'), ('juridico', 'devolveu', 'contrario'),
    ('autoridade', 'aprovou', 'autorizada'), ('autoridade', 'devolveu', 'nao_autorizada'))));
