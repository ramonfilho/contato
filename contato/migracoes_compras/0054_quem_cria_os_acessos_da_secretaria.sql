-- Migração 0054 do banco do piloto de compras (26/12/2026): dentro de uma secretaria, só quem tem o poder cria os acessos dela.
--
-- Para que serve: Ramon, 26/12/2026: "dentro do perfil secretaria eu tenho que ter perfil só que pode gerar acessos. E aí eu crio esses perfis no início do sistema e eles
-- criam os acessos." Até aqui só o setor central criava usuário, e ninguém bloqueava nem trocava senha pela tela.
-- Quem usa: contato/acesso_do_piloto.py (cadastrar_usuario e mudar_usuario). Como se prova: tests/test_quem_cria_acessos.py.
--
-- 1- usuario.cria_acessos: o poder. Só usuário de secretaria o tem, e só o central o dá e o tira.
-- 2- usuario.acesso_bloqueado_em: o dia e a hora em que alguém bloqueou o acesso, ou nulo. Não é a espera de 15 minutos por senha errada (bloqueado_ate).
-- 3- usuario.sessoes_valem_desde: em segundos desde 1970. A sessão aberta antes disso não vale mais: é o que derruba quem estava dentro quando a senha foi trocada.
-- 4- A regra de acesso por linha do papel compras_acesso, uma por comando. O central vê e cria na prefeitura dele, e muda só usuário de secretaria. Quem tem o poder vê a
--    própria secretaria, e cria e muda só usuário comum dela: a linha com o poder fica fora do alcance dele, antes e depois da mudança, e por isso ele não o passa adiante.
--    Papel, secretaria, e-mail e nome ninguém muda por aqui, porque a permissão de escrita é só das colunas abaixo.
-- Saída: três colunas novas, vazias para quem já existe. Nada é apagado.

ALTER TABLE usuario ADD COLUMN cria_acessos BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE usuario ADD COLUMN acesso_bloqueado_em TEXT;
ALTER TABLE usuario ADD COLUMN sessoes_valem_desde BIGINT NOT NULL DEFAULT 0;
ALTER TABLE usuario ADD CONSTRAINT so_a_secretaria_cria_acessos CHECK (papel = 'secretaria' OR NOT cria_acessos);

DROP POLICY o_central_ve_e_cria_usuario_da_propria_prefeitura ON usuario;

CREATE POLICY fora_do_papel_de_acesso_ve_tudo ON usuario
  USING (current_user <> 'compras_acesso') WITH CHECK (current_user <> 'compras_acesso');

CREATE POLICY ve_os_usuarios_de_quem_cuida ON usuario FOR SELECT
  USING (prefeitura_id = compras_variavel('app.prefeitura_id')::integer
         AND (compras_variavel('app.papel') = 'central'
              OR (compras_variavel('app.cria_acessos') = 'sim' AND papel = 'secretaria' AND secretaria_id = compras_variavel('app.secretaria_id')::integer)));

CREATE POLICY cria_usuario_so_onde_pode ON usuario FOR INSERT
  WITH CHECK (prefeitura_id = compras_variavel('app.prefeitura_id')::integer
              AND (compras_variavel('app.papel') = 'central'
                   OR (compras_variavel('app.cria_acessos') = 'sim' AND papel = 'secretaria' AND NOT cria_acessos
                       AND secretaria_id = compras_variavel('app.secretaria_id')::integer)));

CREATE POLICY muda_so_usuario_de_secretaria_de_quem_cuida ON usuario FOR UPDATE
  USING (prefeitura_id = compras_variavel('app.prefeitura_id')::integer AND papel = 'secretaria'
         AND (compras_variavel('app.papel') = 'central'
              OR (compras_variavel('app.cria_acessos') = 'sim' AND NOT cria_acessos AND secretaria_id = compras_variavel('app.secretaria_id')::integer)))
  WITH CHECK (prefeitura_id = compras_variavel('app.prefeitura_id')::integer AND papel = 'secretaria'
              AND (compras_variavel('app.papel') = 'central'
                   OR (compras_variavel('app.cria_acessos') = 'sim' AND NOT cria_acessos AND secretaria_id = compras_variavel('app.secretaria_id')::integer)));

GRANT SELECT (cria_acessos, acesso_bloqueado_em) ON usuario TO compras_acesso;
GRANT INSERT (cria_acessos) ON usuario TO compras_acesso;
GRANT UPDATE (cria_acessos, acesso_bloqueado_em, senha_hash, erros_seguidos, bloqueado_ate, sessoes_valem_desde) ON usuario TO compras_acesso;
