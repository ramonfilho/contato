-- Migração 0062 do banco do piloto de compras (27/12/2026): o cargo, a matrícula e a portaria de nomeação de quem pede, de quem aprova e de quem conduz a licitação (Decisão 276).
-- Para que serve: todo documento da compra sai com o nome, o cargo e a matrícula de quem assina, e com a portaria de quem foi nomeado, sem ninguém digitar isso em cada compra.
-- Quem grava: a tela Usuários (contato/acesso_do_piloto.py). Quem lê: a compra (contato/compra_em_andamento.py), e dela o documento, a requisição e o PDF.
-- Vazio quer dizer que ninguém preencheu ainda, e o documento mostra que falta.
ALTER TABLE usuario ADD COLUMN cargo TEXT CHECK (length(btrim(cargo)) BETWEEN 1 AND 120);
ALTER TABLE usuario ADD COLUMN matricula TEXT CHECK (length(btrim(matricula)) BETWEEN 1 AND 30);
ALTER TABLE usuario ADD COLUMN portaria TEXT CHECK (length(btrim(portaria)) BETWEEN 1 AND 120);

GRANT SELECT (cargo, matricula, portaria) ON usuario TO compras_acesso;

-- A regra de linha da 0054 só deixa mudar o usuário de secretaria, por causa da senha e do bloqueio. Quem é do setor de compras também assina documento, e por isso só estes
-- três campos passam por aqui. O alcance é o de quem cuida dos usuários: o central, a prefeitura inteira, e quem tem o poder, a gente da secretaria dele.
CREATE FUNCTION compras_identifica_usuario(alvo INTEGER, novo_cargo TEXT, nova_matricula TEXT, nova_portaria TEXT) RETURNS INTEGER
LANGUAGE sql SECURITY DEFINER SET search_path FROM CURRENT AS $$
  UPDATE usuario SET cargo = novo_cargo, matricula = nova_matricula, portaria = nova_portaria
  WHERE id = alvo AND prefeitura_id = compras_variavel('app.prefeitura_id')::integer
    AND (compras_variavel('app.papel') = 'central'
         OR (compras_variavel('app.cria_acessos') = 'sim' AND papel = 'secretaria' AND secretaria_id = compras_variavel('app.secretaria_id')::integer))
  RETURNING id
$$;
REVOKE ALL ON FUNCTION compras_identifica_usuario(INTEGER, TEXT, TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION compras_identifica_usuario(INTEGER, TEXT, TEXT, TEXT) TO compras_acesso;
