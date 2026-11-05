# O que mudou no banco em 23/10/2026

> Documento histórico de 23/10/2026, do tempo em que o banco era um arquivo SQLite por instância. Desde 05/11/2026 o banco
> é Postgres e o código fala só com ele (`docs/banco_de_dados.md`, seção 1).

Este arquivo lista o que saiu das 37 tabelas de antes, para onde cada coisa foi e por quê. O desenho novo tem 17 tabelas e 4 visões (15 de manhã, mais `interacao_instagram` e `seguidores_dia` no conserto da tarde, seção 6), descritas em `docs/banco_de_dados.md`. As duas migrações antigas estão guardadas em `docs/revisao_banco/arquivo/`, e a nova é uma só, `contato/migrations/0001_init.sql`. Tudo está no branch `banco-revisao-2026-10-23`, sem commit.

## 1. O veredito e a medida

O desenho foi refeito, porque a documentação não cobria o banco e boa parte dele não servia a nenhum job.

1- A lente de documentação (`02_lente_documentacao.md`) deu nota **2 de 10**. Nenhuma tabela tinha descrição, valores possíveis nem exemplo fora do SQL.
2- Das 37 tabelas, **33 estavam vazias** no banco real (`~/sistemas/venda/venda.db`, versão 2, com 4 linhas em `runs` e 1 em `heartbeat`). Só 4 tinham código que grava: `mensagem`, `fila_envio`, `runs` e `heartbeat`.
3- **18 tabelas** não apareciam em nenhuma das 15 consultas da lente de consultas (`02_lente_consultas.md`).
4- O mesmo dado morava em mais de um lugar. O endereço estava em `canal_pessoa`, em `porta` e nas colunas `telefone` e `email` de `orgao`. O pedido de sair estava em `descadastro` e em `nao_contatar`. A fila repetia `mensagem`, o batimento repetia `runs`, a nota da cidade estava em 4 tabelas e o fim da vigência em 3.

## 2. Antes e depois, tabela por tabela

| Tabela antiga | Para onde foi | Por quê |
|---|---|---|
| `schema_version` | Fica igual | O `db.py` precisa saber o que já foi aplicado |
| `meta` | Fica, com chaves novas: `calendario.inicio_onda_1`, `<fonte>.ultima_data` e `gargalo.avisado_em` | Guarda a dona do banco e os valores soltos que antes pediam uma tabela cada |
| `municipio` | Fica, com `nota` e `onda` | A cidade é a base da venda e do partido, e a onda é da cidade |
| `orgao` | Fica, sem `uf`, `telefone` e `email`, e com `ibge` obrigatório | A UF sai da cidade, e o telefone e o e-mail viraram linhas de `porta` |
| `pessoa` | Fica, com órgão ou cidade (nunca os dois), `id_fonte` e `cargo_ate` no lugar de `saiu` | A cidade não fica escrita em dois lugares, e a carga do TSE pode rodar de novo sem duplicar |
| `porta` | Fica, com o dono sendo o órgão ou a pessoa, e com `setor` | É o único lugar dos endereços. A ordem do Permaneo precisa saber o setor |
| `canal_pessoa` | Virou linha de `porta` com `pessoa_id` | Guardava os mesmos endereços que `porta` |
| `oportunidade` | Fica. Na venda é uma por órgão e produto (`cnpj_orgao` mais `produto`, índice único `idx_oportunidade_orgao`), e no partido uma por município (`ibge`, índice único `idx_oportunidade_cidade`) | O pedido dele de 23/10: cada órgão pode comprar mais de um produto. A comissão do partido é uma por cidade |
| `proposta` | Virou colunas de `oportunidade` (`controle_pncp`, `link`, `encerra_em`, `pacote`) | Uma oportunidade tem uma proposta |
| `comissao` | Virou `oportunidade` com `ibge` e as etapas do partido | A comissão municipal é a negociação do partido com uma cidade |
| `produto` | Saiu como tabela. O produto virou a coluna `oportunidade.produto`, e o catálogo de 13 produtos mora em `instancias/produtos.toml` (`config.produtos()`) | O banco confere só o formato (minúsculas, dígitos e `_`, 2 caracteres ou mais). `oportunidade.criar` confere o identificador no catálogo. A primeira mensagem continua oferecendo o portfólio inteiro (0.8.8) |
| `conta_envio` | Fica, sem `enviadas_hoje`, `dia`, `bloqueada_ate`, `bloqueios_30d` e os intervalos | O envio de hoje é contado em `mensagem`, os bloqueios em `bloqueio`, e os intervalos moram no `.toml` e no remetente |
| `mensagem` | Fica, com `porta_id` no lugar do canal e do destino repetidos, e com as colunas da fila | O destino sai da porta. A fila é o estado da própria mensagem |
| `fila_envio` | Virou colunas de `mensagem` (`agendada_para`, `tentativas`, `erro`, `classe_erro`) | Repetia a mensagem linha por linha |
| `contato` | Virou `mensagem` e `resposta` | Era o mesmo registro de ida e volta |
| `ligacao` | Virou `mensagem` e `resposta` pelo canal `telefone` | Uma ligação é uma ida pela porta de telefone e uma resposta |
| `resposta` | Fica, com `porta_id`, `conta_id` e a classe `sim` e `devolvido` | O sim do partido e o e-mail devolvido são respostas |
| `bloqueio` | Fica igual | A regra do segundo bloqueio em 30 dias conta daqui |
| `descadastro` | Virou `nao_contatar` | As duas faziam o mesmo trabalho, e o envio passa a conferir uma só, nos dois bancos |
| `nao_contatar` | Fica, com dois tipos de chave (`endereco` e `pessoa`) | O partido precisa segurar a pessoa mesmo quando ela volta sem endereço |
| `varredura` | Fica, com `run_id` ligado a `runs` | O custo por órgão soma com o custo da rodada |
| `post_instagram` | Fica, com `hashtags`, `curtidas` e `comentarios` | A tarefa 3.9 pede essas colunas |
| `runs` | Fica, sem `instancia` | A instância mora uma vez em `meta` |
| `heartbeat` | Virou a visão `heartbeat` | Repetia `runs`. Agora a rodada gravada é a rodada que o batimento enxerga |
| `calendario_cidade` | Virou a visão `calendario_cidade` | As datas saem de `municipio.onda` e de `meta`, por conta |
| `gargalo` | Virou a visão `gargalo`, com `gargalo.avisado_em` em `meta` | A contagem sai de `oportunidade.reuniao_pedida_em` |
| `onda` | Virou `municipio.onda` e `municipio.nota`, mais as colunas de visita de `oportunidade` | A onda é um atributo da cidade |
| `onda_estado` | Virou a lista `ufs` no `.toml` da instância | É configuração, sem histórico |
| `marca` | Virou as chaves `<fonte>.ultima_data` e `<fonte>.ultima_pagina` em `meta` | Um valor por fonte, sem linha nova |
| `documento_empresa` | Virou arquivo de configuração fora do banco | São os documentos da Bring Data para a proposta, que mudam à mão |
| `plataforma` | Virou arquivo de configuração fora do banco | É a lista de portais de compra, que muda à mão |
| `ata` | Saiu | Nenhum job do roadmap grava ata. Os dados do PNCP ficam em `OFF/dados/sistemas/pncp_mg/` |
| `compra` | Saiu | O mesmo motivo de `ata`. A consulta 15 passou a ser sobre os nossos contratos |
| `situacao` | Saiu | O mesmo motivo de `ata` |
| `emenda` | Virou arquivo de dado externo | É carga de referência do partido, sem job que grava nem consulta |
| `orgao_partidario` | Virou arquivo de dado externo | O mesmo motivo de `emenda` |
| `forca_local` | Virou consulta | É uma conta sobre `pessoa` e o resultado do TSE, que não precisa ficar guardada |

O banco agora barra o erro em vez de guardar: toda lista fechada tem `CHECK`, toda ligação tem chave estrangeira, e apagar uma pessoa apaga as portas, as mensagens e as respostas dela. Nenhuma tabela tem coluna de CPF, de título de eleitor ou de doação, nos dois bancos, e o teste `test_nenhuma_coluna_de_cpf_titulo_ou_doacao` confere.

## 3. O código que mudou junto

1- `contato/envio.py`: `registrar` recebe `porta_id` e grava só em `mensagem`. A chave de envio usa a pessoa dona da porta (ou `porta:<id>` na porta de equipe), e o registro recusa com `NaoContatar` quando o endereço ou a pessoa estão em `nao_contatar`.
2- `contato/nao_contatar.py` é novo. Ele normaliza o endereço e o nome, calcula as duas chaves e confere a porta.
3- `contato/heartbeat.py` só lê a visão. A função `registrar` saiu.
4- `contato/jobs/base.py` grava `runs` sem `instancia` e não grava mais batimento. Um banco do esquema antigo sai como RECUSADO (código 3).
5- `contato/db.py` recusa um banco com versão acima do número de migrações do código, com a mensagem que aponta para `docs/runbook.md`.
6- Os testes: `tests/test_db.py`, `tests/test_migracoes.py`, `tests/test_instancia.py`, mais `tests/test_nao_contatar.py` e `tests/test_documentacao_banco.py`, que são novos.

## 4. O banco real e a rodada das 06:50

O job `com.bringdata.venda-batimento` roda todo dia às 06:50 a partir de `/Users/ramonmoreira/Desktop/contato`, que agora está no branch novo. O `venda.db` antigo (versão 2) seria recusado. Por isso ele foi movido para `~/sistemas/backup/venda/venda_esquema_antigo_2026-10-23.db`, junto com os arquivos `-wal` e `-shm`, e o banco foi recriado do zero com a migração nova. As 4 linhas antigas de `runs` eram rodadas de teste da rodada vazia.

Para voltar ao `main`, o caminho é o inverso: devolver esse backup para `~/sistemas/venda/venda.db` antes da rodada seguinte.

## 5. As tarefas do roadmap que citam uma tabela que mudou

O roadmap é `estrategia/escritorio_2026-10/roadmap_execucao_2026-10-22.md`, no projeto empregabilidade. Cada linha diz o que a tarefa cita e como fica no desenho novo.

| Tarefa | O que ela cita | Como fica |
|---|---|---|
| 1.5 | `heartbeat` como tabela da 0001 | Feita, e o batimento agora é a visão `heartbeat` |
| 1.8 | O `vazio` "só grava `heartbeat`" | O `vazio` grava `runs`, e a visão mostra o batimento |
| 2.4 | `~/sistemas/venda/fontes.db` | Não criar `fontes.db`. A carga grava direto no banco de cada instância (`municipio`, `orgao`, `pessoa`, `porta`) |
| 2.5 | A migração 0002 com `canal_pessoa`, `ligacao` e `onda` | Já está na 0001 nova, sem essas três. O aceite vira "`pessoa` recusa linha sem cidade e sem órgão" |
| 3.1 | A tabela `proposta` | As colunas de proposta em `oportunidade`, uma linha por órgão e produto (conserto da tarde), com o identificador do produto vindo de `instancias/produtos.toml`. A tabela de preço por cidade vai para arquivo de configuração |
| 3.2 | "a exoneração apaga o nome" | A exoneração grava `pessoa.cargo_ate` |
| 3.3 e 3.4 | `pessoa` e `porta` | Mesmos nomes. A pessoa tem `cnpj_orgao` e não tem `uf`. O site lido fica em `orgao.site` (conserto da tarde) |
| 3.5 | O fornecedor de cada portal | `orgao.portal_fornecedor` e `orgao.portal_url` (conserto da tarde) |
| 3.6 | "primeira linha de `orgao` ou de `canal_pessoa`" | Ler "primeira linha de `orgao` ou de `porta`". O `levantamento` preenche `porta.ordem` |
| 3.7 | `mensagem.chave_envio` | Feita, com a chave pela pessoa dona da porta, e no passo `resposta` a chave leva o `resposta_id` (conserto da tarde) |
| 3.8 | "cria a tabela `fila_envio` (migração 0003)" | Não precisa de migração. A fila são as colunas `agendada_para`, `tentativas`, `erro` e `classe_erro` de `mensagem` |
| 3.9 | `post_instagram`, a curva de seguidores e as 20 contas seguidas | Tudo já está na 0001 depois do conserto da tarde: `post_instagram`, `interacao_instagram` (seguiu, deixou de seguir, curtiu, comentou, comentário recebido, respondeu) e `seguidores_dia`, gravadas por `contato/instagram.py`. Não há migração 0002 |
| 4.4 | Contar `pessoa`, `mensagem` e `resposta` | Mesmos nomes |
| 4.5 | `heartbeat.py` em que "todo job grava", "zera contadores" e `descadastro` | O job não grava batimento, a visão calcula. Não há contador para zerar (o guarda recalcula `teto_dia`). Ler `nao_contatar` no lugar de `descadastro`. O aceite vira "apagar as linhas de ontem do job em `runs`" |
| 4.7 | `mensagem` e `porta` | Mesmos nomes. O job chama `envio.registrar(con, porta_id=..., passo=..., texto=...)` |
| 4.9 | `conta_envio` | Mesmo nome, sem os contadores |
| 5.2 | Hash conferido em `descadastro` | É `nao_contatar`, e o `envio.registrar` já confere |
| 5.3 | `resposta`, `porta` `desatualizada` e "a própria marca" | Mesmos nomes. O e-mail devolvido entra com `classe = 'devolvido'`, e a marca de leitura fica em `meta` (`imap.ultima_data`) |
| 5.4 | `oportunidade.etapa` e o hash em `descadastro` | `oportunidade.etapa` fica. O hash vai para `nao_contatar` com `nao_contatar.gravar` |
| 5.1 | O horário de atendimento no dossiê | `orgao.horario_atendimento` (conserto da tarde) |
| 5.4 | A resposta do robô | Uma `mensagem` de passo `resposta` com `resposta_id`, e a etapa da `oportunidade` do produto da conversa (conserto da tarde) |
| 5.5 | "outra prova ou outro produto" | Não há tabela `produto`. O produto vem do catálogo `instancias/produtos.toml`, e a escolha da prova fica no molde de texto |
| 6.0, 6.7, 7.1 e 10.2 | A tabela `onda` | É `municipio.onda`, lida pela visão `calendario_cidade` |
| 6.3 | `canal_pessoa` com origem "varredura" | Só `porta`, com `origem = 'varredura'`, e a busca grava `varredura` com o `run_id` |
| 6.4 | `fontes.db` no servidor e o `rsync` | Sem `fontes.db`. O que vai para o Mac é o próprio `venda.db`, copiado com `.backup` |
| 7.2 | A tabela `gargalo` | É a visão `gargalo`, e a última semana avisada fica em `meta` |
| 7.3 | "gravando `calendario_cidade`" | O `calendario.py` grava `municipio.nota` e `municipio.onda`. A visão calcula as datas, e a data de início fica em `meta` (`calendario.inicio_onda_1`) |
| 7.4 | Grava em `canal_pessoa` | Grava em `porta`, com `pessoa_id` e `canal = 'instagram'`, e a bio, o link externo e a cidade lida em `porta.bio`, `porta.link_externo` e `porta.cidade_lida` (conserto da tarde) |
| 9.4 | A bio e a cidade para o casamento | `porta.bio` e `porta.cidade_lida` |
| 8.1 | `eliminar_em` em `mensagem` e `resposta`, `nao_contatar` | O prazo fica em `pessoa.eliminar_em`. Apagar a pessoa apaga em cascata as portas, as mensagens e as respostas dela, e o hash fica em `nao_contatar`. A resposta que chegou sem casar com a porta sai pelo gatilho `porta_apaga_resposta_solta`, e a que nunca casou com ninguém sai em 48 horas pela consulta 18 (conserto da tarde) |
| 10.1 | O `gargalo` | É a visão |
| 10.3 | A quinta venda pela proposta empenhada | Contar `oportunidade` com `etapa = 'empenhado'` |
| F.1 | A cobertura de `porta` | Mesmo nome. A consulta 12 do documento mede |
| F.4 | O custo em `runs` | Mesmo nome, sem `instancia`, porque cada cliente tem o seu banco |

Todas essas tarefas foram corrigidas no texto do roadmap em 23/10 à tarde e levam a marca "(ajustado em 23/10 pelo banco novo)". A cópia de antes do ajuste é `roadmap_execucao_2026-10-22_antes_banco.md`, na mesma pasta. As tarefas 4.4, 4.9, F.1 e F.4 citam nomes que não mudaram e ficaram como estavam.

## 6. Conserto de 23/10 a tarde

A revisão da manhã deixou buracos que a conferência (`04_conferencia.md`) e o Ramon apontaram. O pedido dele: "Oportunidade de venda e por orgao e produto. Cada orgao pode comprar mais de um produto." O conserto editou a própria `0001_init.sql`, porque o banco real é refeito do zero e uma migração só continua mais simples de ler.

1- **`oportunidade` por órgão e produto.** A coluna nova `produto` guarda o identificador do catálogo `instancias/produtos.toml` (13 produtos, da seção 3 do portfólio v2, lidos por `config.produtos()`). O índice único passou a ser (`cnpj_orgao`, `produto`), e uma CHECK obriga os dois juntos: na venda os dois vêm preenchidos, no partido os dois ficam nulos e vale uma linha por cidade. A visão `gargalo` conta órgão distinto, para dois produtos do mesmo órgão em reunião contarem uma visita.
2- **A chave de envio aceita várias respostas.** A conta está escrita na docstring de `contato/envio.py` e na ficha de `mensagem`: sha256 de instância, destino, canal e passo, com o separador 0x1F, e no passo `resposta` entra também o `resposta_id`. A coluna nova `mensagem.resposta_id` aponta para a resposta respondida, e uma CHECK exige que ela exista só no passo `resposta`. A mesma resposta respondida duas vezes continua barrada pela UNIQUE.
3- **Instagram.** Duas tabelas novas. `interacao_instagram` guarda uma linha por evento (seguiu, deixou de seguir, curtiu, comentou, comentário recebido, respondeu), e `seguidores_dia` guarda uma leitura por conta e por dia. O desenho é o mínimo porque os cinco registros pedidos têm a mesma forma (nossa conta, a outra conta, o post, o texto, a hora), e uma tabela de eventos com `tipo` cobre todos. A curva precisa de uma linha por dia, que uma coluna em `conta_envio` não guarda. O `contato/instagram.py` grava as duas e confere `nao_contatar` antes de toda ação nossa.
4- **Bio, link e cidade lida (7.4 e 9.4)** viraram colunas de `porta`: `bio`, `link_externo` e `cidade_lida`.
5- **Lacunas médias.** `orgao.site` (3.4), `orgao.portal_url` e `orgao.portal_fornecedor` (3.5), `orgao.horario_atendimento` (5.1), e `resposta.referencia` com o Message-ID, única quando preenchida (5.3).
6- **Resposta órfã (8.1).** A resposta ganhou `remetente`, o endereço normalizado de quem escreveu. O gatilho `porta_apaga_resposta_solta` apaga, junto com a porta, a resposta que chegou sem `porta_id` e sem `mensagem_id` mas com o mesmo remetente, e ele dispara também no apagamento em cascata da pessoa. A resposta de quem nunca esteve no banco sai em 48 horas no partido (consulta 18).
7- **Regras escritas no documento.** A fórmula da nota versão 1 (`3 × porte + 3 × atividade + 4 × sem_chatbot`, com o exemplo de Patrocínio), o critério de cada um dos 12 valores de `papel_publico`, uma regra só de fuso (sempre -03:00, `db.FUSO`, e `date('now','-3 hours')` no SQL) e o comando `python3 -m contato.nao_contatar <instancia> listar|procurar|pessoa` para saber quem pediu para sair.
8- **Outras lacunas.** `mensagem.run_id` liga a mensagem à rodada que a gravou. A consulta 8 tira os devolvidos, os sem WhatsApp e as respostas. O formato JSON de `varredura.passos` e a lista das chaves de `meta` ficaram escritos. Entraram as consultas 16 (curva e interações por dia), 17 (comentário sem resposta há mais de 24 horas) e 18 (resposta órfã).
9- **Testes.** `tests/test_conserto_banco.py` é novo e cobre cada item acima. `tests/test_db.py` e `tests/test_migracoes.py` acompanharam as duas tabelas novas e o produto.
10- **O banco real** foi copiado para `~/sistemas/backup/venda/venda_antes_conserto_2026-10-23.db` (com `-wal` e `-shm`) e recriado no esquema novo, e o job `vazio` rodou uma vez para conferir.

## 7. Ajuste final de 23/10, no fim da tarde

Duas conferências rodaram depois do conserto, uma com testes adversários e outra lendo o documento e o roadmap. Acharam 41 pontos, e a lista inteira, com o que foi feito em cada um, está em `04_conferencia.md`, seção 7. O ajuste editou de novo a `0001_init.sql` (o banco real ainda não tem dado de negócio) e recriou o `venda.db`.

1- **O envio confere tudo antes e durante.** `envio.registrar` passou a recusar a linha legal da Lei 9.504, art. 57-E (no partido, os oito papéis de agente público, a porta de equipe e quem não tem `liberado_em` vencido, e na venda o `nao_eleito`, o `suplente` e a `lideranca`), a porta `falhou` ou `desatualizada`, a pessoa com `cargo_ate` até hoje, a conta que não está ativa, a conta de outro canal e a DM de Instagram antes de 14 dias de aquecimento. As funções novas `marcar_enviando` e `marcar_enviada` conferem `nao_contatar` de novo, e `nao_contatar.gravar` cancela a fila que o hash novo barra.
2- **A chave de envio** ganhou duas regras: o mesmo endereço com dois donos recebe cada passo uma vez, e a segunda porta da pessoa passa quando a primeira falhou de vez (com o sexto pedaço `porta:<id>` na chave).
3- **`nao_contatar` vale para a pessoa inteira.** Uma porta está barrada quando o endereço dela, o de outra porta da mesma pessoa ou a chave da pessoa estão na tabela. O telefone tem uma forma só (sem o 55, com o nono dígito), e o comando reconhece o número sem `--canal`. Entraram `apagar_pessoa` (hash e apagamento numa transação) e `sair_sem_hash` (o comando `conferir`).
4- **O banco recusa mais.** O endereço da porta e o remetente da resposta entram já normalizados (CHECK), a hora sem `-03:00` e a data torta são recusadas, `pessoa` não repete `fonte` e `id_fonte`, `conta_envio` não repete com diferença de caixa, `chave_envio` tem 64 caracteres, `run_id` tem 32, `tentativas` vai de 0 a 3, `populacao` e `valor` não são negativos, `nota` fica entre 0 e 10, e a etapa da oportunidade é da família do alvo.
5- **Gatilhos.** São 3: `porta_apaga_resposta_solta` passou a guardar o "sair" ainda não tratado e a apagar o rastro do Instagram do perfil apagado, e os dois `resposta_porta_da_mensagem` recusam a resposta casada por uma porta de outro dono.
6- **Instagram.** `registrar_interacao` aplica as regras da 3.9 (sem seguir duas vezes, sem deixar de seguir antes de 30 dias nem quem não seguimos, resposta só a comentário recebido, só conta de Instagram), um índice único barra a mesma curtida duas vezes, e `comentarios_pendentes` tira da consulta 17 quem pediu para sair. A consulta 16 divide o ganho pelos dias entre leituras.
7- **Oportunidade.** `contato/oportunidade.py` (`criar`) confere a instância, o catálogo, o `quem_compra` e o `no_roadmap`.
8- **`db.escrever` aninha** com SAVEPOINT, e `registrar` e `gravar` rodam dentro de um bloco de fora.
9- **Consultas.** A 8 usa as entregues como denominador, a 10 conta, a 11 e a 11b dão uma porta por dono e deixam de fora quem saiu do cargo, a 13 também, e a visão `calendario_cidade` usa a segunda da semana da data em `meta`, gravada pela migração com 30/11/2026.
10- **Testes.** `tests/test_ajuste_final.py` tem um teste por furo, e `tests/test_documentacao_banco.py` passou a conferir as chaves estrangeiras de cada ficha, a explicação e o exemplo de cada coluna e o resultado de três consultas. O lint do `ruff check .` com as regras padrão da versão 0.16.7 sai limpo, além do conjunto mínimo da CI.
