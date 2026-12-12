-- Migração 0021 (12/12/2026): a tabela classificacao_do_contrato_potencial, a anotação da leitura do objeto.
--
-- A tabela contrato_potencial (migração 0008) diz que o objeto de uma publicação cita um termo de busca de um produto
-- do catálogo. Em parte dos termos isso não basta, e o objeto precisa ser lido (o critério de 9 em 10 das decisões 968
-- e 972 do registro do Escritório). Esta tabela guarda o que a leitura achou: uma linha por publicação, produto e termo
-- lido, com um de quatro valores e a anotação de dúvida.
--   produto_nosso        o objeto é o produto
--   modulo               o produto vem como parte de um sistema maior (decisões 898 e 970)
--   servico_de_pessoas   o objeto é serviço feito por pessoas
--   fora                 o objeto não é o produto
-- em_duvida = 1 quer dizer que quem leu não teve certeza. A coluna classificacao guarda o palpite dele, e a linha é
-- regravada com a classificação final quando ela chegar (decisão 973). Enquanto a dúvida existir, o órgão continua na
-- lista alvo, e nenhuma leitura desta tabela tira órgão da lista por uma linha em dúvida.
-- A chave inclui o termo, porque o mesmo contrato pode ter sido lido por dois termos do mesmo produto, e a regra que
-- junta as duas leituras ainda não existe. A chave estrangeira aponta para a publicacao, e não para contrato_potencial,
-- porque o recálculo de contrato_potencial apaga e regrava as linhas dele, e a classificação não pode sumir junto. A
-- linha sai junto com a publicação apagada.
-- A tabela nasce vazia. Quem grava é a operação classificacoes.gravar da função do banco
-- (contato/classificacao_do_contrato.py), e a primeira carga são as respostas da passada grande dos agentes da
-- assinatura (5.445 contratos, 7.609 linhas). Nenhuma linha de outra tabela é copiada, apagada nem regravada. O caminho
-- de volta está em contato/migrations/volta/0021_classificacao_do_contrato_potencial.sql.

CREATE TABLE classificacao_do_contrato_potencial (
  fonte TEXT NOT NULL,                                   -- com chave_origem, a publicação lida (a chave de publicacao)
  chave_origem TEXT NOT NULL,                            -- a chave da publicação dentro da fonte
  produto TEXT NOT NULL CHECK (produto ~ '^[a-z0-9_]{2,}$'),  -- o identificador do produto no catálogo instancias/produtos.toml
  termo TEXT NOT NULL CHECK (termo <> ''),               -- o termo de busca pelo qual o contrato foi lido
  classificacao TEXT NOT NULL
    CHECK (classificacao IN ('produto_nosso', 'modulo', 'servico_de_pessoas', 'fora')),  -- o que a leitura achou
  em_duvida INTEGER NOT NULL CHECK (em_duvida IN (0, 1)),  -- 1 quando quem leu não teve certeza, até a classificação final
  motivo TEXT,                                           -- o motivo curto que quem leu escreveu
  classificada_por TEXT NOT NULL CHECK (classificada_por ~ '^[a-z][a-z0-9_-]*$'),  -- quem classificou (agente-haiku na passada grande)
  classificada_em TEXT NOT NULL CHECK (contato_hora_valida(classificada_em)),  -- quando a linha foi gravada pela última vez
  PRIMARY KEY (fonte, chave_origem, produto, termo),
  FOREIGN KEY (fonte, chave_origem) REFERENCES publicacao (fonte, chave_origem) ON DELETE CASCADE
);
