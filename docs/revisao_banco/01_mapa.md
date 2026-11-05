# Mapa factual do banco do sistema de contato (23/10/2026)

> Documento histórico de 23/10/2026, do tempo em que o banco era um arquivo SQLite por instância. Desde 05/11/2026 o banco
> é Postgres e o código fala só com ele (`docs/banco_de_dados.md`, seção 1).

Este arquivo só descreve o que existe. Não há opinião, nem proposta de corte ou fusão. A revisão vem depois.

**Fontes lidas:** `contato/migrations/0001_init.sql` (345 linhas), `0002_contato.sql` (56), `contato/db.py` (243), `contato/envio.py`, `contato/heartbeat.py`, `contato/guarda.py`, `contato/jobs/base.py`, `contato/jobs/vazio.py`, os 8 arquivos de `tests/`, `README.md`, `docs/arquitetura.md`, `docs/runbook.md`, `CHANGELOG.md`, os cinco documentos do escritório (desenho de contato 21/10, prospecção 19/10, engenharia 21/10, método de busca 21/10, roadmap 22/10) e o banco real `~/sistemas/venda/venda.db`.

## 1. Os números

- A 0001 cria **35 tabelas**. O `db.py` cria mais 2 (`schema_version`, `meta`). Total no banco real: **37**. A 0002 refaz uma delas (`pessoa`) e não cria nenhuma nova.
- Índices: 3 na 0001 (`idx_mensagem_estado`, `idx_fila_envio_proxima`, `idx_porta_orgao`) e 16 na 0002 (2 únicos: `idx_canal_pessoa_unico`, `idx_porta_unica`).
- Chaves estrangeiras declaradas: **uma só**, `orgao.ibge REFERENCES municipio(ibge)`. Todos os outros `_id` (pessoa_id, conta_id, mensagem_id, oportunidade_id) são inteiros soltos, sem REFERENCES. A conexão liga `PRAGMA foreign_keys=ON`, mas só essa chave é conferida.
- Uso hoje: o `venda.db` real (versão 2) tem linhas só em `schema_version` (2), `meta` (3), `runs` (4) e `heartbeat` (1). As outras 33 tabelas estão vazias.
- Código que escreve em tabela de negócio: só `envio.registrar` (em `mensagem` e `fila_envio`) e ele não tem chamador fora dos testes. Nenhum job de coleta, leitura ou envio existe ainda. O único job é `vazio`.
- **Os dois bancos têm as 35 tabelas.** O cabeçalho da 0001 diz "vale igual para venda.db e partido.db". O desenho de 19/10 (seção 5) punha `compra`, `oportunidade`, `proposta` etc. só no `prospeccao.db` e `orgao_partidario`, `forca_local`, `comissao` só no `partido.db`. O `partido.db` ainda não existe em disco (`~/sistemas/` tem só `venda`).
- Tabelas do desenho de 19/10 que **não** foram criadas: `lideranca`, `contato_partido` (seção 5.2) e `canal_lideranca` (13.6). O cabeçalho da 0001 diz que `pessoa`, `mensagem` e `canal_pessoa` as substituem.

## 2. Como ler cada ficha

- **Chave** é a PRIMARY KEY (e UNIQUE quando houver).
- **Pediu** é a seção do desenho que gerou a tabela. D19 = prospeccao_desenho 19/10, D21 = sistemas_contato_desenho 21/10, ENG = sistemas_engenharia 21/10, MET = busca_contatos_metodo 21/10.
- **Escreve / Lê** vem de grep em `contato/` e `scripts/` (código) e em `tests/` (testes). "Nenhum" quer dizer zero ocorrência de SQL contra a tabela fora dos testes.
- **Roadmap** é a tarefa de `roadmap_execucao_2026-10-22.md` que cita a tabela ou o dado dela. "Sem tarefa" quer dizer que o roadmap numerado não a cita.
- **Repete** é o mesmo dado em outra tabela.
- Todos os testes que tocam tabela de negócio estão em `tests/test_db.py` (cria o banco e confere que as 35 existem e insere em algumas). Por isso a linha "testes" só aparece quando for diferente disso.

## 3. Grupo A. Base de órgãos e compras (D19 seção 5.1)

### 3.1 municipio
- **Colunas:** ibge, nome, uf, sg_ue_tse, cnpj_prefeitura, populacao, regiao_imediata, pncp_ativo_2026, dist_bh_km, atualizado_em. **Chave:** ibge.
- **Pediu:** D19 5.1 e 5.2 (a única tabela que existe nos dois bancos pelo D19). `uf` NOT NULL vem de D21 A.11.
- **Escreve:** nenhum. **Lê:** nenhum (testes: test_migracoes confere o índice `idx_municipio_uf`).
- **Roadmap:** 2.5 (cria o esquema). A carga real é a 2.4 (`contato/fontes/ibge.py`), mas a 2.4 grava em `fontes.db`, que **não é este banco** (ver seção 8).
- **Repete:** `nome` aparece também em `calendario_cidade.nome`. `ibge` reaparece como `orgao.ibge`, `compra.ibge`, `emenda.ibge`, `calendario_cidade.codigo_ibge`, `onda.codigo_ibge`, `forca_local.ibge`, `comissao.ibge`, `orgao_partidario.ibge`. `uf` repete em `orgao.uf` e `pessoa.uf`. `pncp_ativo_2026` é derivável de `compra`.

### 3.2 orgao
- **Colunas:** cnpj, ibge (FK para municipio), uf, tipo, razao, codigo_unidade_pncp, telefone, email, fonte_contato, erp_fornecedor, atualizado_em. **Chave:** cnpj.
- **Pediu:** D19 5.1. `uf` NOT NULL vem de D21 A.11. Método: fase 0 (5.297 órgãos da Receita).
- **Escreve:** nenhum. **Lê:** nenhum (a 0002 usa em um JOIN para herdar `uf` na refeita de `pessoa`).
- **Roadmap:** 2.5, 3.6 (o `levantamento` dispara quando um órgão ganha a primeira linha), 2.4 (carga, em `fontes.db`).
- **Repete:** `telefone` e `email` do órgão repetem o que `porta` (porta de equipe, pessoa_id nulo) e `canal_pessoa` guardam. `orgao_partidario.email_orgao` e `telefone_orgao` são o mesmo tipo de dado para órgão partidário. `erp_fornecedor` e `compra.fornecedor_nome` / `situacao.fornecedor_atual` cobrem "quem vende para o órgão".

### 3.3 produto
- **Colunas:** id, termos (JSON), termos_fora (JSON), preco_ano1_min, preco_ano1_max, cabe_dispensa. **Chave:** id (chatbot, transitolandia).
- **Pediu:** D19 5.1, usada pelos jobs busca_produto e classifica (seção 6). D21 A.12 tira a Transitolândia do roadmap.
- **Escreve:** nenhum. **Lê:** nenhum.
- **Roadmap:** sem tarefa numerada que a use como tabela. Aparece só como palavra em 2.3, 5.5 (produtos) e na etapa F.
- **Repete:** `produto_id` aparece em `compra`, `situacao`, `oportunidade`, `ata`. Os preços repetem o que está nos documentos do portfólio (fora do banco).

### 3.4 compra
- **Colunas:** controle_pncp, tipo (edital, contrato, ata, pca_item), cnpj_orgao, ibge, objeto, modalidade, amparo, modo_disputa, valor_estimado, valor_global, publicado_em, encerra_proposta_em, vigencia_fim, fornecedor_ni, fornecedor_nome, plataforma, link_origem, srp, adesao_permitida, produto_id, classe, classificado_por, lido_em. **Chave:** controle_pncp.
- **Pediu:** D19 5.1, jobs coleta_pncp, busca_produto, classifica e abertas (seção 6).
- **Escreve / Lê:** nenhum.
- **Roadmap:** nenhuma tarefa numerada cria o coletor do PNCP em tabela. A 3.1 lê o PNCP de `OFF/dados/sistemas/pncp_mg/` (arquivos), não desta tabela. A 3.3 lê editais do PNCP para achar assinatura e grava em pessoa.
- **Repete:** `tipo='ata'` repete `ata`. `vigencia_fim` repete `situacao.vigencia_fim` e `ata.vigencia_fim`. `fornecedor_nome` repete `situacao.fornecedor_atual`. `plataforma` (texto) repete `plataforma.nome`. `adesao_permitida` repete `ata.adesao_permitida`. `srp`, `adesao_permitida` existem na compra e na ata.

### 3.5 situacao
- **Colunas:** cnpj_orgao, produto_id, estado, prova, fornecedor_atual, vigencia_fim, nota, nota_detalhe (JSON), atualizado_em. **Chave:** (cnpj_orgao, produto_id).
- **Pediu:** D19 5.1, job situacao (seção 6, item 5).
- **Escreve / Lê:** nenhum (só test_db e test_instancia citam o nome).
- **Roadmap:** sem tarefa. A "nota por cidade" da 6.0 e da 7.3 vai para `calendario_cidade.nota` e `onda.nota`, não para esta.
- **Repete:** `nota` repete `calendario_cidade.nota`, `onda.nota`, `forca_local.nota`. `prova` aponta para `compra.controle_pncp`.

### 3.6 pessoa (refeita na 0002)
- **Colunas:** id, cnpj_orgao, uf (NOT NULL, CHECK length = 2), nome (NOT NULL), cargo, pasta, papel_publico, liberado_em, fonte, url_fonte, data_ato, base_legal, saiu (NOT NULL, padrão 0), saiu_em. **Chave:** id. Índices: idx_pessoa_orgao, idx_pessoa_uf.
- **Pediu:** D19 5.1 (e Passo 3 da 13.4 do partido). `papel_publico` e `liberado_em` vêm de D21 A.6. `uf` NOT NULL vem de D21 A.11 e roadmap 2.5. Sem CPF, sem título de eleitor, sem telefone pessoal.
- **Escreve / Lê:** nenhum fora dos testes (test_migracoes cobre a refeita, incluindo a volta atrás quando falta `uf`).
- **Roadmap:** 2.5, 3.2 (DOM da AMM grava secretários), 3.3 (assinatura do PNCP), 3.4 (portal da prefeitura), 7.3 (`quem_quando` marca `liberado_em`), 4.1, 4.4, 6.3, 8.3 e F.4 citam pessoas como destino de mensagem.
- **Repete:** `uf` repete `orgao.uf` e `municipio.uf`. `saiu`, `saiu_em` repetem o efeito de `descadastro` e `nao_contatar` (quem pediu para sair). `liberado_em` repete `calendario_cidade.liberado_partido_em` no nível da cidade. `pasta` e `cargo` ficam só aqui.

### 3.7 oportunidade
- **Colunas:** id, cnpj_orgao, produto_id, etapa, caminho, valor, prazo, humano, motivo, atualizado_em. **Chave:** id.
- **Pediu:** D19 5.1. D21 seção 8 (a resposta move a etapa).
- **Escreve / Lê:** nenhum.
- **Roadmap:** 5.4 (`caixa_venda` move `oportunidade.etapa`), 7.2 (`gargalo` mede oportunidades em "quer reunião" ou "pediu visita").
- **Repete:** `mensagem.oportunidade_id` aponta para ela. `contato.oportunidade_id` e `proposta.oportunidade_id` também. `etapa` repete parte do que `resposta.classe` registra (interesse, pede_orcamento).

### 3.8 contato (tabela de histórico de contato)
- **Colunas:** id, oportunidade_id, pessoa_id, canal, direcao (saida, entrada), arquivo, aprovado_por, enviado_em, resposta_classe, proximo_passo, quando. **Chave:** id.
- **Pediu:** D19 5.1 (herdada do `contatos` do sistema de candidaturas, D19 seção 3).
- **Escreve / Lê:** nenhum.
- **Roadmap:** nenhuma tarefa a usa. A palavra "contato" aparece em dezenas de tarefas, mas nenhuma cita `contato` como tabela.
- **Repete:** é a que mais se sobrepõe a outras. `canal`, `direcao`, `enviado_em`, `aprovado_por` repetem `mensagem.canal`, `mensagem.enviada_em` (e a aprovação que o D21 A.5 tira da operação). `resposta_classe` repete `resposta.classe`. `proximo_passo` e `quando` repetem `ligacao.proximo_passo` e `ligacao.quando`. `arquivo` repete o papel de `mensagem.texto`.

### 3.9 proposta
- **Colunas:** id, oportunidade_id, controle_pncp, plataforma, link, encerra_em, valor, pacote, estado. **Chave:** id.
- **Pediu:** D19 5.1, job pacote (seção 6, item 11) e seção 8.
- **Escreve / Lê:** nenhum.
- **Roadmap:** 3.1 gera proposta em PDF por cidade, mas lê arquivos do PNCP e não grava nesta tabela. Sem tarefa que a preencha.
- **Repete:** `controle_pncp` e `plataforma` repetem `compra`. `encerra_em` repete `compra.encerra_proposta_em`. `valor` repete `oportunidade.valor`.

### 3.10 descadastro
- **Colunas:** chave_hash, em, origem. **Chave:** chave_hash.
- **Pediu:** D19 5.1, job envio (conferido antes de todo envio). D21 seção 8 e 12.1.
- **Escreve / Lê:** nenhum.
- **Roadmap:** 4.5 (`guarda_venda` confere), 5.2 (hash conferido antes de todo envio), 5.4 (`caixa_venda` grava o hash de "sair").
- **Repete:** `nao_contatar` (mesma ideia: chave_hash, em, motivo). `pessoa.saiu` e `saiu_em`.

### 3.11 documento_empresa
- **Colunas:** tipo, validade, arquivo. **Chave:** tipo.
- **Pediu:** D19 5.1, job documentos (seção 6, item 12), seção 8.4.
- **Escreve / Lê:** nenhum. **Roadmap:** sem tarefa. **Repete:** não. (As certidões entram no `proposta.pacote` como pasta.)

### 3.12 plataforma
- **Colunas:** nome, nome_pncp, url, cadastro_feito, custo_fornecedor, observacao. **Chave:** nome.
- **Pediu:** D19 5.1 e 8.4 (cadastro uma vez em cada plataforma de licitação).
- **Escreve / Lê:** nenhum. **Roadmap:** sem tarefa. (Nas tarefas 3.7 e 0.6, "plataforma" é outra coisa: plataforma de envio e de mensagem.)
- **Repete:** `compra.plataforma` e `proposta.plataforma` guardam o mesmo nome em texto, sem FK. A palavra `plataforma` também é coluna de `canal_pessoa` (email, instagram...), com outro sentido.

### 3.13 ata
- **Colunas:** controle_pncp_ata, cnpj_gerenciador, objeto, fornecedor_ni, vigencia_inicio, vigencia_fim, adesao_permitida, produto_id. **Chave:** controle_pncp_ata.
- **Pediu:** D19 5.1, 4.2 (Transitolândia por adesão) e 8.3 (carona).
- **Escreve / Lê:** nenhum. **Roadmap:** só a menção a "ata" na 3.1 (caminho de compra). Sem tarefa que a preencha.
- **Repete:** `compra` com `tipo='ata'` (objeto, fornecedor_ni, vigencia_fim, adesao_permitida, produto_id, cnpj do órgão).

### 3.14 emenda
- **Colunas:** id, ibge, cnpj_beneficiario, autor, tipo, ano, valor, fonte. **Chave:** id.
- **Pediu:** D19 5.1 e 4.2. MET seção 4 (o que já está baixado).
- **Escreve / Lê:** nenhum. **Roadmap:** sem tarefa. **Repete:** não.

### 3.15 marca
- **Colunas:** fonte, ultima_data, ultima_pagina. **Chave:** fonte.
- **Pediu:** D19 5.1, job busca_produto (parar na marca do dia anterior).
- **Escreve / Lê:** nenhum. **Roadmap:** sem tarefa. (A palavra "marca" nas tarefas 0.5, 0.6, 1.1 é de marca visual.)
- **Repete:** a mesma ideia de "última leitura" aparece em `heartbeat.ultima_ok` e `canal_pessoa.lido_em`, mas com outro dado.

## 4. Grupo B. Contas, canais, mensagem e resposta (D21 seção 9)

### 4.1 conta_envio
- **Colunas:** id, canal (NOT NULL), identificador, papel, perfil_navegador, pessoa_dona, teto_dia, intervalo_min_s, intervalo_max_s, enviadas_hoje (padrão 0), dia, estado (padrão 'ativa'), bloqueada_ate, bloqueios_30d (padrão 0), aquecimento_inicio. **Chave:** id. Índice: idx_conta_envio_canal (canal, estado).
- **Pediu:** D21 seção 9 e 11. `aquecimento_inicio` vem de A.7. Teto e intervalos de A.10.
- **Escreve / Lê:** nenhum.
- **Roadmap:** 2.5 (cria), 3.9 (cita `conta_envio.seguidores_dia`, **coluna que não existe**), 4.9 (grava `aquecimento_inicio`), 7.2 (`guarda_venda` zera contadores e solta pausas).
- **Repete:** `bloqueada_ate` e `bloqueios_30d` são resumo de `bloqueio`. `enviadas_hoje` é contagem derivável de `mensagem` (estado enviada, por conta_id e dia).

### 4.2 canal_pessoa
- **Colunas:** id, pessoa_id (NOT NULL), plataforma (NOT NULL), endereco (NOT NULL), origem, fonte_url, lido_em, eliminar_em. **Chave:** id, mais UNIQUE (pessoa_id, plataforma, endereco).
- **Pediu:** D21 seção 9 (substitui `canal_lideranca` de D19 13.6). A.1 usa como entrada do `levantamento`.
- **Escreve / Lê:** nenhum.
- **Roadmap:** 2.5, 3.6 (o `levantamento` dispara quando um órgão ganha `canal_pessoa`), 6.3 (varredura), 7.4 (Instagram do TSE), 3.2 a 3.5 (leitores).
- **Repete:** `porta` guarda o mesmo conjunto (canal, endereco, origem, fonte_url, lido_em) com orgao_id, ordem e estado a mais. `mensagem.canal_pessoa_id` aponta para ela. `orgao.telefone/email` são o caso "do órgão" do mesmo dado.

### 4.3 mensagem
- **Colunas:** id, chave_envio (NOT NULL UNIQUE), oportunidade_id, pessoa_id (NOT NULL), canal_pessoa_id, conta_id, canal (NOT NULL), passo (NOT NULL), texto, gerado_por, checado_em, estado (padrão 'fila'), agendada_para, enviando_em, enviada_em, conferida, referencia, erro, criada_em (NOT NULL), eliminar_em. **Chave:** id e chave_envio. Índices: idx_mensagem_estado, idx_mensagem_pessoa, idx_mensagem_agendada.
- **Pediu:** D21 seção 9. ENG 3.3 (chave_envio, estado enviando) e 3.4. `eliminar_em` vem de D21 seção 9 (só no partido).
- **Escreve:** `contato/envio.py:56` (`registrar`, INSERT no estado 'fila'). **Lê:** nenhum no código. Testes: test_db.py (duas mensagens iguais dão `EnvioDuplicado`). `envio.registrar` não tem chamador fora dos testes.
- **Roadmap:** 2.5, 3.7 (chave e estados `enviando`/`enviada`), 4.7 (job `mensagem`), 5.2, 6.1, 6.2, 7.1 (remetentes), 5.5 (cobrança).
- **Repete:** `chave_envio` também está em `fila_envio.chave_envio`. `erro` repete `fila_envio.ultimo_erro`. `estado`/`enviando_em` convivem com `fila_envio.proxima_em`. `contato` (tabela 3.8) guarda `canal`, `enviado_em`, `arquivo`.

### 4.4 fila_envio
- **Colunas:** id, chave_envio (NOT NULL UNIQUE), mensagem_id (NOT NULL), canal (NOT NULL), tentativas (padrão 0), proxima_em, ultimo_erro, classe_erro, criada_em (NOT NULL). **Chave:** id e chave_envio. Índice: idx_fila_envio_proxima.
- **Pediu:** ENG 3.4 (5, 30 e 120 minutos, 3 tentativas).
- **Escreve:** `contato/envio.py:75` (INSERT junto com a mensagem, na mesma transação). **Lê:** nenhum.
- **Roadmap:** 3.8 (diz "cria a tabela `fila_envio` (migração 0003)", mas ela **já existe na 0001**), 4.2 (fecha a fila).
- **Repete:** `chave_envio` e `canal` repetem `mensagem`. `ultimo_erro` repete `mensagem.erro`.

### 4.5 resposta
- **Colunas:** id, mensagem_id, canal, conta_id, texto, recebida_em, classe, classificado_por, tratada_em, eliminar_em. **Chave:** id. Índice: idx_resposta_mensagem.
- **Pediu:** D21 seção 8 e 9.
- **Escreve / Lê:** nenhum. **Roadmap:** 5.3 (leitura IMAP grava), 5.4 (classifica), 6.1, 7.1.
- **Repete:** `canal` e `conta_id` repetem o da `mensagem` ligada. `classe` repete `contato.resposta_classe`. A lista de classes difere (D21: reuniao e sem_whatsapp existem em `resposta.classe`, não em `contato.resposta_classe`).

### 4.6 bloqueio
- **Colunas:** id, conta_id, canal, sinal, inicio, fim, acao. **Chave:** id. Índice: idx_bloqueio_conta.
- **Pediu:** D21 seção 9 e 11 (administração de bloqueio).
- **Escreve / Lê:** nenhum. **Roadmap:** 2.5, 3.9, 6.1, 7.2, 7.4.
- **Repete:** `conta_envio.bloqueada_ate`, `bloqueios_30d`. `canal` repete `conta_envio.canal`.

### 4.7 ligacao
- **Colunas:** id, pessoa_id, quem, listada_em, resultado, proximo_passo, quando. **Chave:** id. Índice: idx_ligacao_pessoa.
- **Pediu:** D21 seção 9 e 10 (jobs rita_lista e rita_importa). A.5 tira pessoas do envio, mas a ligação ficou.
- **Escreve / Lê:** nenhum. **Roadmap:** só a 2.5 (cria). Sem tarefa que a use.
- **Repete:** `proximo_passo` e `quando` repetem `contato.proximo_passo` e `contato.quando`.

### 4.8 porta
- **Colunas:** id, orgao_id (NOT NULL), pessoa_id, canal (NOT NULL), endereco (NOT NULL), origem, fonte_url, lido_em, ordem (NOT NULL), estado (padrão 'por_tentar'), tentada_em, falhou_motivo. **Chave:** id, mais UNIQUE (orgao_id, canal, endereco). Índices: idx_porta_orgao, idx_porta_estado.
- **Pediu:** D21 A.1, com a atualização de 22/10 (roteiro 3.6).
- **Escreve / Lê:** nenhum.
- **Roadmap:** 2.5, 3.3, 3.4, 3.6 (cria e preenche pelo `levantamento`), 4.2, 4.7, 5.3, 5.5, 5.6, 6.0, 6.2, 6.3, 6.4, F.1 e F.4 (cobertura medida).
- **Repete:** `canal_pessoa` (ver 4.2). `orgao.telefone/email`. `varredura.passos` (JSON) descreve as tentativas de achar portas. `mensagem` registra a tentativa de cada porta.

### 4.9 varredura
- **Colunas:** id, orgao_id (NOT NULL), gatilho, iniciada_em, terminada_em, passos (JSON), achados (padrão 0), custo_usd (padrão 0). **Chave:** id.
- **Pediu:** D21 A.2 (varredura Permaneo vira job) e A.14.
- **Escreve / Lê:** nenhum. **Roadmap:** 3.6 (gatilho), 6.3 (cria o job), 6.4, 10.4.
- **Repete:** `custo_usd` repete `runs.custo_usd` (por rodada, não por órgão). `achados` é contagem derivável de `porta` e `canal_pessoa`.

### 4.10 gargalo
- **Colunas:** id, sistema (NOT NULL), medida (NOT NULL), valor, teto, medido_em, avisado_em. **Chave:** id.
- **Pediu:** D21 A.5 (medidas lidas pelo guarda às 07:00).
- **Escreve / Lê:** nenhum. **Roadmap:** 7.2 (cria dentro do `guarda_venda`), 10.1. **Repete:** `sistema` é o nome da instância, que também está em `meta.instancia`, `runs.instancia` e `heartbeat.instancia`.

### 4.11 calendario_cidade
- **Colunas:** codigo_ibge, nome, nota, onda, semana_venda, fim_janela, liberado_partido_em. **Chave:** codigo_ibge.
- **Pediu:** D21 A.6.1.
- **Escreve / Lê:** nenhum. **Roadmap:** 7.3 (`contato/calendario.py` grava).
- **Repete:** `codigo_ibge` e `nome` repetem `municipio`. `nota` e `onda` repetem `onda.nota` e a semana. `liberado_partido_em` repete `pessoa.liberado_em` no nível da cidade.

### 4.12 post_instagram
- **Colunas:** id, conta_id, imagem, legenda, agendado_para, publicado_em, url. **Chave:** id.
- **Pediu:** D21 A.7.
- **Escreve / Lê:** nenhum. **Roadmap:** 3.9 (cria o job `aquece`), que diz que a tabela leva também `hashtags`, **coluna que não existe**.
- **Repete:** não.

### 4.13 onda
- **Colunas:** semana, codigo_ibge (PK composta), nota, motivo, visita_em, resultado. **Chave:** (semana, codigo_ibge). Índice: idx_onda_ibge.
- **Pediu:** D21 A.10.
- **Escreve / Lê:** nenhum. **Roadmap:** 2.5, 6.0 (abre a onda), 6.7 (`visita_lista`), 7.3, 10.1, 10.2.
- **Repete:** `nota` repete `calendario_cidade.nota`. `codigo_ibge` repete `municipio.ibge`. `calendario_cidade.onda` repete o número da onda.

### 4.14 onda_estado
- **Colunas:** uf, ordem, aberta_em, horas_gastas. **Chave:** uf.
- **Pediu:** D21 A.11 (Minas primeiro, ondas de estados depois).
- **Escreve / Lê:** nenhum. **Roadmap:** sem tarefa numerada (10.3 descreve o gatilho dos 3 estados, sem citar a tabela). **Repete:** `uf` como em `municipio`.

## 5. Grupo C. Partido (D19 5.2 e 13.6)

### 5.1 nao_contatar
- **Colunas:** chave_hash, em, canal, motivo. **Chave:** chave_hash.
- **Pediu:** D19 13.6. D21 seção 9 (hash em até 48 horas de todo "sair").
- **Escreve / Lê:** nenhum. **Roadmap:** 8.1, 10.2. **Repete:** `descadastro` (3.10).

### 5.2 orgao_partidario
- **Colunas:** id, partido, ibge, tipo, vigencia_inicio, vigencia_fim, situacao, email_orgao, telefone_orgao. **Chave:** id.
- **Pediu:** D19 5.2.
- **Escreve / Lê:** nenhum. **Roadmap:** sem tarefa (8.2 cita "órgãos partidários do TSE" no método, sem a tabela). **Repete:** `forca_local.orgao_dc_vigente` e `partidos_com_orgao` são contagens derivadas dela. `comissao.vigencia_fim` repete `vigencia_fim`.

### 5.3 forca_local
- **Colunas:** ibge, filiados_dc, orgao_dc_vigente, partidos_com_orgao, nota, atualizado_em. **Chave:** ibge.
- **Pediu:** D19 5.2, job partido_nota (seção 6, item 13).
- **Escreve / Lê:** nenhum. **Roadmap:** sem tarefa. **Repete:** `nota` (ver 3.5). `ibge` como `municipio`.

### 5.4 comissao
- **Colunas:** ibge, etapa, vigencia_fim, observacao. **Chave:** ibge.
- **Pediu:** D19 5.2.
- **Escreve / Lê:** nenhum. **Roadmap:** sem tarefa. **Repete:** `etapa` tem papel parecido com `oportunidade.etapa`, para o partido.

## 6. Grupo D. Controle do próprio sistema

### 6.1 runs
- **Colunas:** id, instancia, job, run_id (UNIQUE), versao, inicio, fim, estado, itens, modelo, tokens_entrada, tokens_saida, tokens_cache_lidos, tokens_cache_escritos, lote, custo_usd, erro. **Chave:** id e run_id. Índice: idx_runs_job.
- **Pediu:** ENG 3.5, D21 A.9 (cache e lote).
- **Escreve:** `contato/jobs/base.py:65, 74, 82` (INSERT 'rodando', UPDATE 'falhou' ou 'ok'). **Lê:** nenhum no código. Testes: test_rodada, test_instancia, test_db.
- **Roadmap:** 1.5, 1.7 (`versao`), 4.3, 4.6 (grava tokens e custo), F.4.
- **Repete:** `instancia` repete `meta.instancia` e `heartbeat.instancia`. `job` repete `heartbeat.job`. `estado` e a data de `fim` repetem `heartbeat.ultima_ok`/`ultima_falha`.

### 6.2 heartbeat
- **Colunas:** job, instancia, ultima_ok, ultima_falha, falhas_seguidas. **Chave:** (job, instancia).
- **Pediu:** ENG 3.7.
- **Escreve:** `contato/heartbeat.py:21 e 27` (chamado por `jobs/base.py:77 e 85`). **Lê:** `contato/heartbeat.py:35` (`ler` e `do_dia`), sem chamador fora dos testes. O `guarda_venda` que leria às 07:00 não existe.
- **Roadmap:** 1.5, 1.8, 4.5.
- **Repete:** `runs` (ver 6.1).

### 6.3 schema_version
- **Colunas:** versao, nome, aplicada_em, pacote. **Chave:** versao. Criada pelo BOOTSTRAP do `db.py`.
- **Pediu:** ENG 3.2.
- **Escreve:** `contato/db.py:208`. **Lê:** `contato/db.py:164` (`versao_atual`).
- **Roadmap:** 1.5. **Repete:** `pacote` repete `runs.versao` (versão do pacote, em cada rodada).

### 6.4 meta
- **Colunas:** chave, valor. **Chave:** chave. Criada pelo BOOTSTRAP do `db.py`. Linhas reais: instancia = venda, criado_em, criado_por = contato 0.0.1.
- **Pediu:** D21 seção 4 e ENG 3.1 (guarda de instância).
- **Escreve:** `contato/db.py:130-132`. **Lê:** `contato/guarda.py:67`.
- **Roadmap:** nenhuma tarefa a cita pelo nome. **Repete:** `instancia` repete `runs.instancia` e `heartbeat.instancia`.

## 7. Dados que aparecem em mais de uma tabela (visão cruzada)

| Dado | Onde aparece |
|---|---|
| Endereço de contato (canal, endereco, origem, fonte_url, lido_em) | `canal_pessoa`, `porta`, em parte `orgao` (telefone, email) e `orgao_partidario` (email_orgao, telefone_orgao) |
| Pedido de sair, chave_hash | `descadastro`, `nao_contatar`, mais `pessoa.saiu` e `saiu_em`, mais `resposta.classe = 'sair'` |
| Histórico de contato (canal, quando, resultado) | `contato`, `mensagem`, `resposta`, `ligacao` |
| Próximo passo e quando | `contato`, `ligacao`, `oportunidade.etapa` |
| Nota por cidade ou órgão | `situacao.nota`, `forca_local.nota`, `calendario_cidade.nota`, `onda.nota` |
| Vigência de contrato | `compra.vigencia_fim`, `situacao.vigencia_fim`, `ata.vigencia_fim` |
| Ata | `ata` e `compra.tipo = 'ata'` |
| Fornecedor atual | `compra.fornecedor_nome`, `situacao.fornecedor_atual`, `ata.fornecedor_ni`, `orgao.erp_fornecedor` |
| Plataforma de licitação | `plataforma.nome`, `compra.plataforma`, `proposta.plataforma` (texto, sem FK) |
| Chave da mensagem | `mensagem.chave_envio` e `fila_envio.chave_envio` |
| Erro de envio | `mensagem.erro`, `fila_envio.ultimo_erro` |
| Estado de bloqueio da conta | `conta_envio.bloqueada_ate` e `bloqueios_30d`, `bloqueio` |
| Enviadas hoje | `conta_envio.enviadas_hoje` e as linhas de `mensagem` |
| UF e IBGE | `municipio`, `orgao`, `pessoa`, `compra`, `emenda`, `calendario_cidade`, `onda`, `onda_estado`, `forca_local`, `comissao`, `orgao_partidario` |
| Instância | `meta`, `runs`, `heartbeat`, `gargalo.sistema` |
| Rodada e batimento | `runs` (estado, fim) e `heartbeat` (ultima_ok, ultima_falha) |
| Liberação do partido | `pessoa.liberado_em` e `calendario_cidade.liberado_partido_em` |

## 8. Divergências factuais entre o banco e o roadmap

1- **Terceiro banco.** A tarefa 2.4 grava a carga das fontes em `~/sistemas/venda/fontes.db`, um arquivo que não está nas migrações. Nenhuma ficha acima o descreve.
2- **Migração 0003.** A 3.8 diz que cria `fila_envio` na migração 0003. A tabela já está na 0001 e `envio.py` já escreve nela.
3- **Nome e conteúdo da 0001.** A 1.5 pede `migrations/0001_inicial.sql` com poucas tabelas (`runs` e vizinhas). O arquivo real é `0001_init.sql` e traz 35 tabelas.
4- **Colunas citadas e ausentes.** A 3.9 cita `conta_envio.seguidores_dia` e `post_instagram.hashtags`. Nenhuma das duas existe.
5- **Tabelas sem tarefa no roadmap numerado (1 a 10).** `produto`, `compra`, `situacao`, `contato`, `proposta`, `documento_empresa`, `plataforma`, `ata`, `emenda`, `marca`, `ligacao`, `onda_estado`, `orgao_partidario`, `forca_local`, `comissao`, e `meta`. Os jobs de D19 que as usariam (coleta_pncp, busca_produto, classifica, situacao, abertas, pacote, documentos, partido_nota) não têm tarefa no roadmap.
6- **Esquema igual nos dois bancos.** O D19 separava as tabelas por banco. A 0001 as cria todas nos dois.

## 9. Documentação do banco que existe hoje

Além dos comentários do SQL:

1- `contato/migrations/0001_init.sql`: cabeçalho de 13 linhas com as seções do desenho que pediram cada bloco, e um comentário de uma linha por coluna na maioria das tabelas. `0002_contato.sql`: cabeçalho explicando a refeita de `pessoa` e os índices.
2- `contato/db.py`: docstring de módulo (regras de WAL, trava, migração, tabela meta) e docstrings das funções.
3- `docs/arquitetura.md` (52 linhas): diz que o desenho está fora do repositório e lista a peça "Banco em WAL" com "35 tabelas do desenho mais schema_version e meta". Não descreve nenhuma tabela.
4- `docs/runbook.md` (119 linhas): comandos de migração, `database is locked`, backup e restauração. Não descreve esquema.
5- `README.md` e `CHANGELOG.md`: citam a 0001 e a 0002 em uma linha cada.
6- Fora do repositório: D21 seção 9 (SQL das tabelas novas) e D19 seção 5.1 e 5.2 (SQL das tabelas de base). O D19 está desatualizado em relação ao banco (tem `lideranca`, `contato_partido`, `canal_lideranca`, que não existem, e `uf` ausente).

**Não existe:** dicionário de dados por coluna, diagrama de relações, descrição de quem escreve e lê cada tabela, nem documento que diga como consultar o banco. O `tests/test_db.py` tem a lista `TABELAS_DO_DESENHO` (o único inventário em código).
