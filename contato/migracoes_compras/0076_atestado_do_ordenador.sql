-- Migração 0076 do banco do piloto de compras (31/12/2026): a conferência das correções e o atestado do ordenador de despesas, depois do parecer do jurídico com ressalvas.
-- Para que serve: o Decreto 730/2018 (artigos 3º, § 2º, 4º e 6º) dispensa o segundo parecer quando o ordenador de despesas atesta que as recomendações foram seguidas. Antes disso, a Gerência de
-- Análise de Ressalvas, do setor de compras, confere se as correções atendem a elas (Decreto 1.519/2025, artigo 23, IV e V). As duas são respostas separadas da autorização de abrir a disputa.
-- Quem grava e lê: contato/compra_em_andamento.py e contato/liberacoes_da_compra.py. No teste quem registra o atestado é o setor de compras, como nas três liberações da 0063.
ALTER TABLE andamento_da_compra DROP CONSTRAINT andamento_da_compra_por_check;
ALTER TABLE andamento_da_compra ADD CONSTRAINT andamento_da_compra_por_check CHECK (por IN ('secretaria', 'compras', 'aprovador', 'orcamento', 'juridico', 'ressalvas', 'ordenador', 'autoridade'));

ALTER TABLE andamento_da_compra DROP CONSTRAINT a_resposta_e_de_quem_libera;
ALTER TABLE andamento_da_compra ADD CONSTRAINT a_resposta_e_de_quem_libera CHECK (
  (resposta IS NULL AND dia IS NULL AND numero IS NULL AND (texto IS NULL OR (etapa = 'termo-de-referencia' AND acao = 'aprovou') OR (etapa = 'estudo-tecnico' AND acao IN ('aprovou', 'devolveu'))))
  OR (dia IS NOT NULL AND (por, acao, resposta) IN (
    ('orcamento', 'aprovou', 'ha_dinheiro'), ('orcamento', 'devolveu', 'nao_ha_dinheiro'),
    ('juridico', 'aprovou', 'favoravel'), ('juridico', 'devolveu', 'com_correcoes'), ('juridico', 'devolveu', 'contrario'),
    ('ressalvas', 'aprovou', 'atendidas'), ('ressalvas', 'devolveu', 'pendentes'),
    ('ordenador', 'aprovou', 'atestado'), ('ordenador', 'devolveu', 'nao_atestado'),
    ('autoridade', 'aprovou', 'autorizada'), ('autoridade', 'devolveu', 'nao_autorizada'))));

-- o atestado assinado é um arquivo, como o parecer
DROP POLICY anexa_so_na_liberacao_que_registrou ON arquivo_da_liberacao;
CREATE POLICY anexa_so_na_liberacao_que_registrou ON arquivo_da_liberacao FOR INSERT TO compras_acesso
  WITH CHECK (EXISTS (SELECT 1 FROM andamento_da_compra a WHERE a.id = arquivo_da_liberacao.andamento_id AND a.processo_id = arquivo_da_liberacao.processo_id
                      AND a.por IN ('orcamento', 'juridico', 'ordenador', 'autoridade') AND a.usuario_id = compras_variavel('app.usuario_id')::integer));
