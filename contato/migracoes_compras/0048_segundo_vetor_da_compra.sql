-- Migração 0048 (24/12/2026, número provisório: a fila renumera na publicação): o segundo vetor de sentido de cada compra, feito do objeto sem o texto
-- que o portal e o edital repetem em quase toda compra (contato/objeto_da_compra.py, sem_texto_padrao).
--
-- Por que: o vetor do objeto inteiro (migração 0038) carrega a etiqueta do portal, "REGISTRO DE PREÇOS PARA FUTURA E EVENTUAL AQUISIÇÃO DE" e o resto do
-- texto padrão, e compras de assuntos diferentes ficam com notas quase iguais. A busca compara o pedido com os dois vetores e fica com a melhor nota.
-- Tabela nova não precisa: é o mesmo objeto da mesma compra, gravado pelo mesmo programa na mesma noite.
--
-- vetor_sem_padrao: 768 números de 4 bytes, como a coluna vetor, do mesmo modelo e do mesmo tamanho. Vazio: a cópia noturna ainda não calculou, e a
--   compra vale pelo primeiro vetor.
-- regra_sem_padrao: a versão da regra que tirou o texto padrão (vetor_de_sentido.REGRA_SEM_PADRAO). Quando ela muda, a noite seguinte refaz.
-- O hash_do_texto que já existe serve aos dois, porque os dois saem do mesmo objeto.
-- A migração só acrescenta colunas vazias: nenhuma linha muda, e o código de antes dela continua funcionando.

ALTER TABLE vetor_de_sentido_da_compra
  ADD COLUMN vetor_sem_padrao BYTEA CHECK (octet_length(vetor_sem_padrao) = 4 * dimensoes),
  ADD COLUMN regra_sem_padrao TEXT,
  ADD CONSTRAINT vetor_sem_padrao_com_a_regra CHECK ((vetor_sem_padrao IS NULL) = (regra_sem_padrao IS NULL));
