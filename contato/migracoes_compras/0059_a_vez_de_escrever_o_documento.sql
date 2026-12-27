-- A vez de escrever o documento (27/12/2026): só uma rodada do redator escreve cada documento por vez.
-- Por quê: a nuvem pode entregar o mesmo pedido duas vezes, e a tela chama de novo quando acha que parou. Sem a vez, duas rodadas pagariam o modelo pelo mesmo texto.
-- voltas_sem_parte conta as chamadas seguidas que não gravaram nenhuma parte pronta: a espera até a chamada seguinte cresce com ela, e o aviso sai por ela.
-- vez_de é a rodada que escreve agora, e vez_ate é até quando ela vale sem ser renovada. A rodada que morreu perde a vez sozinha.
ALTER TABLE documento_do_processo
  ADD COLUMN vez_de TEXT CHECK (length(vez_de) BETWEEN 1 AND 120),
  ADD COLUMN vez_ate TEXT,
  ADD COLUMN voltas_sem_parte INTEGER NOT NULL DEFAULT 0 CHECK (voltas_sem_parte >= 0),
  ADD CONSTRAINT a_vez_tem_prazo CHECK ((vez_de IS NULL) = (vez_ate IS NULL));
GRANT UPDATE (vez_de, vez_ate, voltas_sem_parte) ON documento_do_processo TO compras_acesso;

-- Os documentos por acabar que ninguém está escrevendo, de todas as secretarias, para o redator continuar todos quando a chave nova da Anthropic entra. Ela passa por cima da regra
-- de quem vê o quê porque o pedido é do sistema, e só devolve números. A hora marcada em chamado_em impede a página de chamar o redator de novo ao mesmo tempo.
CREATE FUNCTION documentos_parados(agora TEXT) RETURNS TABLE (usuario_id INTEGER, processo_id INTEGER, documento_id INTEGER, tipo TEXT)
LANGUAGE sql SECURITY DEFINER SET search_path FROM CURRENT AS $$
  UPDATE documento_do_processo d SET chamado_em = agora, voltas_sem_parte = 0
  WHERE (d.vez_de IS NULL OR d.vez_ate < agora)
    AND NOT EXISTS (SELECT 1 FROM documento_do_processo n WHERE n.processo_id = d.processo_id AND n.tipo = d.tipo AND n.versao > d.versao)
    AND (d.terminou_em IS NULL
         OR EXISTS (SELECT 1 FROM (SELECT DISTINCT ON (ordem) estado FROM parte_do_documento WHERE documento_id = d.id ORDER BY ordem, id DESC) p WHERE p.estado <> 'pronta'))
  RETURNING d.usuario_id, d.processo_id, d.id, d.tipo
$$;
