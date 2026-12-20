-- Migração do banco do piloto de compras (20/12/2026): o usuário central da prefeitura cadastra os usuários dela pela tela.
-- AVISO DE NÚMERO: escrita como 0032 porque a 0031 da main é a do modelo de documento e a numeração não aceita salto. O número provisório combinado
-- era 0033, e a fila de publicação renumera (nada no conteúdo depende do número).
-- O problema: a tabela usuario não tinha regra de acesso por linha, e o papel compras_acesso não lia nem gravava nela. Só script
-- criava usuário. Agora o papel compras_acesso lê e insere usuário, mas só o central e só na prefeitura dele.
-- A regra vale só para o papel compras_acesso (current_user). O usuário restrito da função do banco, que faz o login e conta os
-- erros de senha, e o dono do banco seguem vendo a tabela inteira, como antes. Sem usuário na sessão, compras_acesso não vê nenhuma linha.
-- Colunas: o papel compras_acesso não lê senha_hash, erros_seguidos nem bloqueado_ate, e não grava ve_custo (nasce falso) nem
-- erros_seguidos. Não há UPDATE nem DELETE para ele, então trocar senha e desativar usuário ficam fora desta migração.

ALTER TABLE usuario ENABLE ROW LEVEL SECURITY;

CREATE POLICY o_central_ve_e_cria_usuario_da_propria_prefeitura ON usuario
  USING (current_user <> 'compras_acesso'
         OR (compras_variavel('app.papel') = 'central'
             AND prefeitura_id = compras_variavel('app.prefeitura_id')::integer));

GRANT SELECT (id, prefeitura_id, email, nome, papel, secretaria_id) ON usuario TO compras_acesso;
GRANT INSERT (prefeitura_id, email, nome, senha_hash, papel, secretaria_id) ON usuario TO compras_acesso;
