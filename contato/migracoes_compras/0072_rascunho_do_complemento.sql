-- Migração 0072 do banco do piloto de compras (28/12/2026): o que a pessoa escreveu em Complete o pedido e ainda não confirmou.
-- NÚMERO: a 0071 é de outro pacote em construção (o das 120 pessoas). Esta não depende dela, e só acrescenta uma tabela.
-- Para que serve: quem clica em Deixar para depois, recarrega, sai pelo menu ou perde a sessão encontra o que escreveu, em qualquer aparelho.

CREATE TABLE rascunho_do_complemento (
  processo_id INTEGER NOT NULL REFERENCES processo (id) ON DELETE CASCADE,
  usuario_id INTEGER NOT NULL REFERENCES usuario (id) ON DELETE CASCADE,
  campos JSONB NOT NULL CHECK (jsonb_typeof(campos) = 'object' AND length(campos::text) <= 100000),   -- só os campos da página que ela tocou. Vazio depois que o envio é aceito
  chegou BIGINT NOT NULL,                       -- a hora em que o pedido chegou à porta do sistema, em milésimos de segundo. O que chegou antes não troca o que chegou depois
  gravado_em TEXT NOT NULL,
  PRIMARY KEY (processo_id, usuario_id)
);

-- Cada pessoa só alcança o próprio rascunho, e só nas compras que ela vê
ALTER TABLE rascunho_do_complemento ENABLE ROW LEVEL SECURITY;
CREATE POLICY ve_so_o_proprio_rascunho ON rascunho_do_complemento FOR SELECT TO compras_acesso
  USING (usuario_id = compras_variavel('app.usuario_id')::integer AND EXISTS (SELECT 1 FROM processo WHERE processo.id = rascunho_do_complemento.processo_id));
CREATE POLICY escreve_so_o_proprio_rascunho ON rascunho_do_complemento FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer AND EXISTS (SELECT 1 FROM processo WHERE processo.id = rascunho_do_complemento.processo_id));
CREATE POLICY troca_so_o_proprio_rascunho ON rascunho_do_complemento FOR UPDATE TO compras_acesso
  USING (usuario_id = compras_variavel('app.usuario_id')::integer)
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer AND EXISTS (SELECT 1 FROM processo WHERE processo.id = rascunho_do_complemento.processo_id));
GRANT SELECT, INSERT ON rascunho_do_complemento TO compras_acesso;
GRANT UPDATE (campos, chegou, gravado_em) ON rascunho_do_complemento TO compras_acesso;

-- O rascunho esquecido sai pela rotina do dia (teste.do_dia): o de conta apagada e o que passou de 30 dias sem ninguém mexer. O da compra apagada sai junto com ela, pelo ON DELETE CASCADE.
-- Quem apaga é esta função do dono, porque o usuário do ar não apaga em tabela nenhuma. A migração só cria a função, e nada é apagado na hora dela.
CREATE FUNCTION limpar_rascunho_do_complemento() RETURNS INTEGER
  LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  n INTEGER;
BEGIN
  DELETE FROM rascunho_do_complemento r WHERE r.gravado_em::timestamptz < now() - INTERVAL '30 days'
    OR EXISTS (SELECT 1 FROM usuario u WHERE u.id = r.usuario_id AND u.apagada_em IS NOT NULL);
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END
$c$;
REVOKE EXECUTE ON FUNCTION limpar_rascunho_do_complemento() FROM PUBLIC;
