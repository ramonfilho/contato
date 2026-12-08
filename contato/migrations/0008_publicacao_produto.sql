-- 0008_publicacao_produto.sql: a marca de produto de cada publicação (08/12/2026).
-- A tabela publicacao guarda toda compra, contrato e ata, de qualquer assunto. Esta tabela diz qual delas cita qual
-- produto do catálogo instancias/produtos.toml: uma linha por publicação e produto casado.
-- A marca é calculada, nunca escrita à mão. O contato/marca.py compara o objeto da publicação com os termos de busca
-- de cada produto, que são dado do catálogo, e grava a marca na mesma transação em que a publicação é gravada.
-- termo é o termo do catálogo que casou. evidencia é o tipo de evidência, que é um campo do termo e a marca copia: o
-- objeto é o produto (especifico), o produto vem dentro de um sistema maior (pacote), é a versão comum sem
-- inteligência artificial (sem_ia) ou é serviço feito por pessoas (servico_de_gente). A lista dos tipos fica no
-- código (contato/marca.py, EVIDENCIAS), e aqui a coluna só confere a forma, para um tipo novo não pedir migração.
-- A marca não tira órgão de lista nenhuma. Ela registra o que o objeto cita, e quem decide a prioridade é a consulta
-- do estado do órgão, que ainda não existe.
-- A chave estrangeira aponta para a própria publicacao, que é gravada antes da marca, e a marca sai junto quando a
-- publicação é apagada. A migração só acrescenta. Vale igual para o banco venda e o banco partido, e no partido a
-- tabela fica vazia, porque o catálogo de produtos é da venda.

CREATE TABLE publicacao_produto (
  fonte TEXT NOT NULL,                                -- com chave_origem, a publicação marcada (a chave de publicacao)
  chave_origem TEXT NOT NULL,                         -- a chave da publicação dentro da fonte
  produto TEXT NOT NULL CHECK (produto ~ '^[a-z0-9_]{2,}$'),  -- o identificador do produto no catálogo instancias/produtos.toml
  termo TEXT NOT NULL CHECK (termo <> ''),            -- o termo do catálogo que casou com o objeto
  evidencia TEXT NOT NULL CHECK (evidencia ~ '^[a-z][a-z0-9_]*$'),  -- o tipo de evidência copiado do termo (especifico, pacote, sem_ia ou servico_de_gente)
  marcada_em TEXT NOT NULL CHECK (contato_hora_valida(marcada_em)),  -- quando a marca foi calculada pela última vez
  PRIMARY KEY (fonte, chave_origem, produto),
  FOREIGN KEY (fonte, chave_origem) REFERENCES publicacao (fonte, chave_origem) ON DELETE CASCADE
);

-- A consulta do estado do órgão pergunta quais publicações citam um produto, e com que tipo de evidência.
CREATE INDEX idx_publicacao_produto_produto ON publicacao_produto (produto, evidencia);
