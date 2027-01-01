-- Migração 0068 do banco do piloto de compras (27/12/2026): o código de quem esqueceu a senha.
-- NÚMERO: a 0061 à 0067 são de pacotes que ainda não entraram. Esta não usa nada delas, e o número muda se um deles ficar para trás.
-- Para que serve: quem esqueceu a senha recebe por e-mail um código de 6 números e cria a senha nova sozinho. Cada linha é um pedido de código.
-- O e-mail que não é de conta nenhuma também ganha a linha, com usuario_id vazio: os limites e as respostas são os mesmos, e ninguém descobre pela tela quem tem cadastro.
-- O e-mail, o endereço de rede e o código não ficam aqui. Ficam o resumo dos dois primeiros, para contar os pedidos, e a assinatura do código, feita com o segredo da tela,
-- que o banco não conhece. Quem lesse esta tabela não chegaria ao código.
-- Quem grava e lê: contato/senha_esquecida.py. DESFAZER: DROP TABLE codigo_da_senha CASCADE e DROP FUNCTION limpar_codigos_da_senha(). Nenhuma senha se perde.
CREATE TABLE IF NOT EXISTS codigo_da_senha (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  pessoa TEXT NOT NULL CHECK (pessoa ~ '^[0-9a-f]{64}$'),                 -- o resumo do e-mail digitado
  endereco TEXT CHECK (endereco ~ '^[0-9a-f]{64}$'),                      -- o resumo do endereço de rede, vazio quando o site não o disse
  usuario_id INTEGER,                                                     -- vazio quando ninguém recebe o código. Sem REFERENCES, como no registro de acesso: a linha dura um dia
  assinatura TEXT NOT NULL CHECK (assinatura ~ '^[0-9a-f]{64}$'),
  pedido_em TIMESTAMPTZ NOT NULL,
  vence_em TIMESTAMPTZ NOT NULL,
  erros SMALLINT NOT NULL DEFAULT 0 CHECK (erros BETWEEN 0 AND 5),        -- no quinto o código não vale mais
  saiu BOOLEAN NOT NULL DEFAULT TRUE,                                     -- falso quando o serviço de e-mail recusou
  usado_em TIMESTAMPTZ,
  CHECK (vence_em > pedido_em)
);
CREATE INDEX IF NOT EXISTS codigo_da_senha_da_pessoa ON codigo_da_senha (pessoa, id DESC);
CREATE INDEX IF NOT EXISTS codigo_da_senha_do_endereco ON codigo_da_senha (endereco, pedido_em);

-- O papel que lê em nome da pessoa não enxerga linha nenhuma, nem com permissão dada por engano.
ALTER TABLE codigo_da_senha ENABLE ROW LEVEL SECURITY;
CREATE POLICY fora_do_papel_de_acesso_grava_e_le_o_codigo ON codigo_da_senha
  USING (current_user <> 'compras_acesso') WITH CHECK (current_user <> 'compras_acesso');

-- Só o dono apaga, e só o que tem mais de um dia, que é a janela maior dos limites. A rotina do dia chama.
CREATE FUNCTION limpar_codigos_da_senha() RETURNS INTEGER
  LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  n INTEGER;
BEGIN
  DELETE FROM codigo_da_senha WHERE pedido_em < now() - INTERVAL '1 day';
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END
$c$;
REVOKE EXECUTE ON FUNCTION limpar_codigos_da_senha() FROM PUBLIC;
