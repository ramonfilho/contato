-- Migração do banco do piloto de compras (21/12/2026): a fila da leitura de antemão das compras de outros órgãos (Decisão 66, a metade
-- da noite).
-- AVISO DE NÚMERO: escrita como 0036, a seguinte à 0035 da main em 21/12/2026. O PR 234 (a metade da tela) também traz uma 0036: quem
-- entrar depois pega o próximo número livre, e nada no conteúdo depende do número.
-- Para que serve: a tela de compras parecidas mostra até 15 compras de outros órgãos (5 de Minas, 5 do resto do país e 5 federais). O
-- servidor não pode esperar o edital ser baixado na hora, então a rodada da noite (contato/leitor_da_noite.py, 00:30) lê antes o edital
-- das compras que podem aparecer: as parecidas com cada compra de Contagem, com cada linha do plano anual e com cada pedido do dia.
-- Entrada: o robô da noite (contato/leitura_de_antemao.py) pergunta ao banco da captação quais compras são parecidas com cada objeto e
-- grava aqui a resposta (operação leitura_de_antemao.guardar_busca). Depois de ler cada compra no portal, anota o resultado
-- (leitura_de_antemao.anotar).
-- O que acontece:
-- 1- objeto_buscado_de_antemao: uma linha por texto de objeto já buscado na captação. A chave é o md5 do objeto sem acento, em
--    minúscula e com um espaço só, então "SERVIÇOS DE ENGENHARIA" de 40 linhas do plano vira uma busca só. A busca é refeita quando
--    passa do prazo da configuração ([leitura_de_antemao].refaz_a_busca_dias).
-- 2- compra_de_fora_a_ler: uma linha por compra de outro órgão que a busca mostrou e que tem arquivo no portal federal. melhor_posicao
--    é o menor lugar dela na lista da tela entre todos os objetos (1 é a primeira da lista). de_pedido diz que um pedido do dia de um
--    servidor aponta para ela. A ordem de leitura sai dessas duas colunas: primeiro as de pedido, depois as de lugar 1 a 3, depois até 15.
--    O texto lido NÃO fica aqui: fica na tabela texto_da_compra_de_fora, que o PR 234 cria. Aqui fica só o andamento.
-- Saída: as duas tabelas. Nada é apagado. O PDF escaneado fica com a situação so_imagem e a contagem de páginas, que é a medida do
-- custo de uma leitura por OCR.
CREATE TABLE objeto_buscado_de_antemao (
  chave TEXT PRIMARY KEY CHECK (chave ~ '^[0-9a-f]{32}$'),            -- md5 do objeto sem acento, em minúscula e com um espaço só
  objeto TEXT NOT NULL CHECK (length(objeto) BETWEEN 3 AND 2000),
  origem TEXT NOT NULL CHECK (origem IN ('pedido', 'compra', 'linha_do_plano')),
  situacao TEXT NOT NULL CHECK (situacao IN ('buscado', 'sem_parecida', 'objeto_invalido', 'falhou')),
  motivo TEXT CHECK (length(motivo) <= 300),
  compras_na_lista INTEGER NOT NULL DEFAULT 0 CHECK (compras_na_lista BETWEEN 0 AND 60),   -- as que a tela mostraria para este objeto
  compras_para_ler INTEGER NOT NULL DEFAULT 0 CHECK (compras_para_ler BETWEEN 0 AND 60),   -- as que têm arquivo no portal federal
  buscas INTEGER NOT NULL DEFAULT 1 CHECK (buscas >= 1),
  buscado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE compra_de_fora_a_ler (
  chave_compra TEXT PRIMARY KEY CHECK (chave_compra ~ '^[0-9]{14}-1-[0-9]{6}/[0-9]{4}$'),   -- a chave do portal, como na captação
  melhor_posicao INTEGER NOT NULL CHECK (melhor_posicao BETWEEN 1 AND 60),
  de_pedido BOOLEAN NOT NULL DEFAULT false,
  situacao TEXT NOT NULL DEFAULT 'esperando'
    CHECK (situacao IN ('esperando', 'lida', 'sem_arquivo', 'so_imagem', 'sem_texto', 'falhou')),
  texto_do_navegador BOOLEAN NOT NULL DEFAULT false,   -- o navegador de um servidor já mandou o texto: a noite lê por último e grava por cima
  motivo TEXT CHECK (length(motivo) <= 300),
  tentativas INTEGER NOT NULL DEFAULT 0 CHECK (tentativas >= 0),
  entrou_em TIMESTAMPTZ NOT NULL DEFAULT now(),
  tentada_em TIMESTAMPTZ,
  tentar_depois_de TIMESTAMPTZ,                        -- só na que falhou: a próxima tentativa fica para outra noite
  arquivos_na_lista INTEGER CHECK (arquivos_na_lista >= 0),
  arquivos_escolhidos INTEGER CHECK (arquivos_escolhidos >= 0),
  arquivos_com_texto INTEGER CHECK (arquivos_com_texto >= 0),
  arquivos_de_imagem INTEGER CHECK (arquivos_de_imagem >= 0),
  paginas_de_imagem INTEGER CHECK (paginas_de_imagem >= 0),   -- as páginas dos PDFs escaneados: o que uma leitura por OCR teria de ler
  bytes_baixados BIGINT CHECK (bytes_baixados >= 0),
  pedidos_ao_portal INTEGER CHECK (pedidos_ao_portal >= 0),
  segundos REAL CHECK (segundos >= 0)
);
CREATE INDEX compra_de_fora_a_ler_ordem ON compra_de_fora_a_ler (situacao, de_pedido DESC, melhor_posicao, entrou_em);
