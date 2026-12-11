# O banco de dados dos sistemas de contato

Este documento explica o banco inteiro para quem nunca viu o código. Ele vale para os dois bancos, o da venda e o do partido, porque os dois têm o mesmo desenho. O esquema mora em `contato/migrations/0001_init.sql`, na `0002_pessoa_uf.sql`, na `0003_compra.sql`, na `0004_bloqueio_pausa_canal.sql` e na `0005_mensagem_produto.sql`, e o teste `tests/test_documentacao_banco.py` falha quando uma tabela ou uma coluna de lá não aparece aqui. O mesmo teste roda todo bloco SQL deste arquivo num banco novo, então os exemplos e as consultas abaixo funcionam de verdade.

Versão do esquema: **3**. A 1 é a revisão de 23/10/2026, consertada na tarde do mesmo dia e ajustada no fim da tarde depois das duas conferências. A 2 (16/11/2026) dá à pessoa a coluna `uf`, para o candidato da eleição geral de 2022 ficar ligado ao estado, e os oito papéis dessa eleição. A 3 (16/11/2026) cria a tabela `compra`, onde o laço do PNCP anota cada compra que lê. O que mudou em relação às 37 tabelas de antes, o conserto da tarde e o ajuste final estão em `docs/revisao_banco/03_o_que_mudou.md`, e a lista dos 41 achados das conferências, um por um, em `docs/revisao_banco/04_conferencia.md`, seção 7.

## 1. O desenho inteiro

### 1.1 Em 10 linhas

1- São dois bancos Postgres com o mesmo desenho e dado separado: `venda` (Bring Data vendendo para prefeituras) e `partido` (a DC-MG montando comissões municipais). Cada um é a URL do segredo `banco_url` da instância (no Mac, o item `venda.banco_url` do Keychain; na nuvem, o RDS PostgreSQL 16.15 `contato-venda` da AWS em us-east-1, na Virgínia, criado em 05/11/2026 por `scripts/aws/criar_banco_rds.sh`). O código fala só Postgres, pelo psycopg 3 (`contato/db.py`, sem camada de compatibilidade desde a fase 3 do porte, 05/11/2026). Histórico: até a v0.2.1 eram dois arquivos SQLite, `~/sistemas/venda/venda.db` e `~/sistemas/partido/partido.db`.
2- O desenho tem **20 tabelas**, **4 visões** e **3 gatilhos** (o que um gatilho é está no glossário). Antes eram 37 tabelas.
3- `municipio` e `orgao` guardam os lugares (a cidade e a prefeitura, a câmara, o SAAE). `pessoa` guarda quem trabalha num órgão ou, no partido, quem mora numa cidade.
4- `porta` guarda cada jeito de chegar em alguém: um e-mail, um telefone, um perfil de Instagram, um formulário. O dono de uma porta é um órgão (porta de equipe, como o atendimento) ou uma pessoa.
5- `oportunidade` guarda o andamento da negociação. Na venda é uma linha por órgão e produto, porque cada órgão pode comprar mais de um produto. No partido é uma linha por cidade (a comissão).
6- `conta_envio` guarda as nossas contas. `mensagem` guarda o que sai por uma porta, `resposta` guarda o que volta e `bloqueio` guarda quando uma plataforma travou uma conta nossa.
7- `nao_contatar` guarda o hash de quem pediu para sair, e o envio confere essa tabela antes de toda mensagem, nos dois bancos.
8- `varredura` guarda a busca de contatos da tarefa 6.3. `post_instagram`, `interacao_instagram` e `seguidores_dia` guardam o aquecimento do Instagram da tarefa 3.9: os posts, o que seguimos, curtimos, comentamos e respondemos, e a curva de seguidores por dia.
9- `runs` guarda uma linha por rodada de job, com custo e erro. `meta` e `schema_version` são do próprio banco. `compra` guardou cada compra que o laço do PNCP leu da versão 3 à 10, e a versão 11 (10/12/2026) a apaga, porque a `publicacao` guarda as mesmas compras.
10- As visões `destino`, `heartbeat`, `calendario_cidade` e `gargalo` são consultas prontas com nome de tabela, que não guardam dado nenhum.

### 1.2 O diagrama das ligações

Cada seta é uma chave estrangeira declarada no banco. O DBeaver mostra as mesmas ligações.

```mermaid
erDiagram
    municipio ||--o{ orgao : "fica em"
    municipio ||--o{ pessoa : "mora em (sem órgão)"
    municipio ||--o{ oportunidade : "comissão da cidade (partido)"
    orgao ||--o{ pessoa : "trabalha em"
    orgao ||--o{ porta : "porta de equipe"
    orgao ||--o{ oportunidade : "negociação (venda)"
    orgao ||--o{ varredura : "busca de contatos"
    pessoa ||--o{ porta : "porta pessoal"
    porta ||--o{ mensagem : "sai por"
    porta ||--o{ resposta : "volta de"
    mensagem ||--o{ resposta : "responde a"
    conta_envio ||--o{ mensagem : "envia"
    conta_envio ||--o{ resposta : "recebe"
    conta_envio ||--o{ bloqueio : "sofre"
    conta_envio ||--o{ post_instagram : "publica"
    conta_envio ||--o{ interacao_instagram : "segue, curte, comenta"
    conta_envio ||--o{ seguidores_dia : "leitura do dia"
    post_instagram ||--o{ interacao_instagram : "comentário recebido"
    interacao_instagram ||--o| interacao_instagram : "nossa resposta"
    resposta ||--o{ mensagem : "respondida por (passo resposta)"
    runs ||--o{ varredura : "rodada que fez"
    runs ||--o{ mensagem : "rodada que escreveu"
    runs ||--o{ interacao_instagram : "rodada que fez"
```

Ficam fora do diagrama as tabelas sem ligação: `nao_contatar` (só hash, de propósito), `meta` e `schema_version`. A resposta que chegou sem casar não tem seta: ela é apagada pelo gatilho `porta_apaga_resposta_solta` quando a porta do mesmo endereço é apagada (ficha de `resposta`). O mesmo gatilho apaga o rastro do aquecimento com um perfil de Instagram apagado, que também não tem seta (`interacao_instagram.perfil` é texto).

### 1.3 O caminho de uma mensagem, em entrada, processamento e saída

1- **Entra** a carga das fontes públicas (IBGE, Receita, TSE, diário oficial, PNCP). Ela grava `municipio`, `orgao`, `pessoa` e `porta`.
2- **Processa:** o `levantamento` (tarefa 3.6) põe as portas de cada órgão em ordem (`porta.ordem`). O job `mensagem` (4.7) escreve para a primeira porta `por_tentar` e grava uma linha em `mensagem` por `envio.registrar`, que confere `nao_contatar`, a linha legal, o estado da porta e da conta. O remetente chama `envio.marcar_enviando` antes de enviar e `envio.marcar_enviada` depois, e as duas conferem `nao_contatar` de novo, porque o pedido de sair pode chegar entre a fila e o envio. Um `enviando` com mais de 10 minutos (o processo morreu no meio) é conferido na plataforma por `envio.reconciliar` antes de qualquer repetição (3.7).
3- **Sai** a resposta lida da caixa (5.3), gravada em `resposta`. O `caixa_venda` (5.4) classifica, move `oportunidade.etapa` e, quando a pessoa pede para sair, grava o hash em `nao_contatar`.

## 2. Como ler as tabelas

1- **Datas e fuso, a regra única:** toda data e hora é texto ISO 8601 no fuso de Brasília, fixo em `-03:00`, qualquer que seja o fuso da máquina que grava (o Mac ou o servidor de São Paulo). Exemplo: `2026-11-30T09:12:00-03:00`. Data sem hora é `2026-11-30`. Quem grava é sempre `db.agora_iso()`, que não lê o fuso da máquina. Daí saem quatro coisas:
   - O dia de qualquer coluna é `substr(coluna, 1, 10)`, e é assim que as consultas agrupam por dia.
   - O "hoje" no SQL é `contato_hoje()`, a função da migração 0001 que devolve a data de Brasília (o `now()` do Postgres em Greenwich menos 3 horas), qualquer que seja o fuso do servidor. Nenhuma consulta usa o fuso da sessão, que mudaria de resposta num servidor configurado em outro fuso. Como as colunas são texto, a comparação leva `::text` (`contato_hoje()::text`) ou lê a coluna como data (`substr(coluna, 1, 10)::date`).
   - Como todo texto tem o mesmo `-03:00`, comparar e ordenar o texto dá a ordem certa no tempo. O banco garante isso: as colunas de data e hora que entram em conta (`criada_em`, `enviada_em`, `recebida_em`, `em`, `inicio` e as outras marcadas "data e hora" nas fichas) têm um `CHECK` que recusa hora sem `-03:00` (`2026-12-02T13:00:00+00:00` é recusado), e as colunas de data têm um `CHECK` que recusa o que não é uma data `AAAA-MM-DD` válida (`23/10/2026` e `2026-1-1` são recusados).
   - O Brasil não tem horário de verão desde 2019. Se voltar a ter, a regra muda num lugar só (`contato/db.py`, `FUSO`) e nas consultas deste documento.
2- **Tipos:** `TEXT` é texto, `INTEGER` é número inteiro, `REAL` (no Postgres, `DOUBLE PRECISION`) é número com casas decimais. Sim e não são `0` e `1`.
3- **Chave primária (PK):** a coluna que identifica a linha. `id INTEGER GENERATED BY DEFAULT AS IDENTITY` é um número que o Postgres dá sozinho (e aceita um `id` explícito, que os testes usam).
4- **Chave estrangeira (FK):** a coluna que aponta para a linha de outra tabela. O banco recusa um valor que não existe lá, e o Postgres confere isso em toda gravação, de qualquer ferramenta.
5- **Valores possíveis:** quando a coluna tem lista fechada, o banco tem um `CHECK` com a lista. Um erro de grafia (`secretaria` em vez de `secretario`) é recusado na gravação, em vez de sumir da consulta depois.
6- **Nos dois bancos:** toda tabela existe nos dois. Quando uma coluna só faz sentido num deles, a ficha diz "só no partido" ou "só na venda", e no outro banco ela fica nula.
7- **Quem escreve e quem lê:** o número entre parênteses é a tarefa do roadmap de 22/10 (`roadmap_execucao_2026-10-22.md`). Em 23/10 existem seis módulos que gravam ou leem o banco: o molde de job (`contato/jobs/base.py`, que grava `runs`), o registro e o envio de mensagem (`contato/envio.py`: `registrar`, `marcar_enviando`, `marcar_enviada`, `enviando_velhos`, `reconciliar`), quem pediu para sair (`contato/nao_contatar.py`: `gravar`, `barrada`, `apagar_pessoa`, `sair_sem_hash` e o comando `listar`, `procurar`, `pessoa` e `conferir`), o aquecimento do Instagram (`contato/instagram.py`: `registrar_interacao`, `gravar_seguidores`, `pode_deixar_de_seguir`, `comentarios_pendentes`), a oportunidade (`contato/oportunidade.py`: `criar`) e o batimento (`contato/heartbeat.py`, que lê a visão `heartbeat`). Os jobs do roadmap ainda vão ser escritos e chamam esses módulos.
8- **O que o banco impede e o que o código garante:** quando a ficha diz "o banco recusa", é um `CHECK`, um índice único ou um gatilho, e vale até para quem grava à mão pelo `psql`. Quando diz "o código garante", a regra precisa de uma conta que o banco não faz (o sha256, o catálogo de produtos, a lei eleitoral, o aquecimento), e só vale para quem grava pelos módulos do item 7.

## 3. As tabelas

### `municipio`

**O que guarda:** uma linha por cidade do Brasil que o sistema conhece, com o código do IBGE, e a posição da cidade no calendário de venda.

- **Chave:** `ibge` (PK). Nenhuma FK de saída.
- **Escreve:** a carga das fontes (2.4, fonte IBGE) grava a cidade. O `contato/calendario.py` (7.3) grava `nota` e `onda`, com a mesma função nos dois bancos, e a onda é gravada uma vez e não muda depois.
- **Lê:** o `fila` (6.0), o `visita_lista` (6.7), o `quem_quando` (7.3) e as visões `calendario_cidade` e `destino`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `ibge` | TEXT | Código da cidade no IBGE. Os dois primeiros dígitos são o estado (31 é Minas) | `3199901` | 7 dígitos |
| `nome` | TEXT | Nome da cidade | `Exemplópolis` | obrigatório |
| `uf` | TEXT | Sigla do estado | `MG` | 2 letras, obrigatório |
| `sg_ue_tse` | TEXT | Código da cidade no TSE, casado pelo nome sem acento | `41999` | texto livre |
| `populacao` | INTEGER | População do último dado do IBGE | `52340` | 0 ou mais (o banco recusa negativo) |
| `regiao_imediata` | TEXT | Região imediata do IBGE | `Exemplópolis` | texto livre |
| `dist_bh_km` | REAL | Distância de carro até Belo Horizonte, em km | `212.5` | 0 ou mais |
| `nota` | REAL | Nota do calendário, pela fórmula da versão 1 logo abaixo. Maior vem antes | `8.7` | de 0 a 10 (o banco recusa fora da faixa), nula até o calendário rodar |
| `onda` | INTEGER | Número da onda de venda da cidade. A onda 1 é a primeira semana, com 10 cidades | `1` | 1 ou mais, nula fora do calendário |
| `atualizado_em` | TEXT | Quando a linha foi gravada pela última vez | `2026-10-23T08:00:00-03:00` | data e hora |

**A fórmula da nota, versão 1 (23/10/2026).** O desenho de 21/10 (A.6.1) diz as três entradas e não diz a conta. Esta é a primeira versão, que o `calendario.py` (7.3) implementa e que ele pode trocar antes da onda 1. A onda já gravada não muda quando a fórmula muda.

`nota = 3 × porte + 3 × atividade + 4 × sem_chatbot`, arredondada a uma casa.

| Pedaço | O que é | Faixa | Por que esse peso |
|---|---|---|---|
| `porte` | `min(populacao, 100000) / 100000`, com a população estimada do IBGE de 2025 | 0 (cidade sem dado) a 1 (100 mil habitantes ou mais) | Cidade maior paga mais por ano (a tabela de preço da v2 tem três faixas de população) |
| `atividade` | `min(registros_pncp, 40) / 40`, onde `registros_pncp` é o número de compras publicadas no PNCP por todos os órgãos da cidade na janela de leitura | 0 (nenhuma compra) a 1 (40 ou mais). 40 é quase o percentil 90 das 853 cidades de Minas (41), e a mediana é 11, na janela de 01/09 a 17/10/2026 | Cidade que publica compra sabe comprar por dispensa, e responde |
| `sem_chatbot` | 1 quando o PNCP não mostra contrato de chatbot ou de atendimento vigente na cidade, 0 quando mostra | 0 ou 1 | Pesa mais porque a cidade que já tem contrato não compra o atendimento agora |

Exemplo com os números reais de Patrocínio (IBGE 3148103): população de 94.357 (estimativa de 2025) e 66 registros no PNCP entre 01/09 e 17/10/2026. O `porte` dá 94.357 / 100.000 = 0,94357, e 3 × 0,94357 = 2,83. A `atividade` dá min(66, 40) / 40 = 1, e 3 × 1 = 3. O contrato de chatbot de Patrocínio não foi conferido nesta revisão, então a conta sai nos dois casos: sem contrato, 2,83 + 3 + 4 = **9,8**. Com contrato, 2,83 + 3 + 0 = **5,8**.

Nos extremos: uma cidade sem população lida, sem compra no PNCP e com contrato de chatbot tem nota 0. Uma cidade de 100 mil habitantes ou mais, com 40 compras ou mais e sem chatbot tem nota 10. O empate se desfaz pela menor `dist_bh_km` (a visita é de carro) e depois pelo `ibge`.

```sql
INSERT INTO municipio (ibge, nome, uf, sg_ue_tse, populacao, regiao_imediata, dist_bh_km, nota, onda, atualizado_em)
VALUES ('3199901', 'Exemplópolis', 'MG', '41999', 52340, 'Exemplópolis', 212.5, 8.7, 1, '2026-10-23T08:00:00-03:00');
INSERT INTO municipio (ibge, nome, uf, populacao, nota, onda, atualizado_em)
VALUES ('3199902', 'Vila Modelo', 'MG', 18110, 6.2, 2, '2026-10-23T08:00:00-03:00');
```

### `orgao`

**O que guarda:** uma linha por órgão público com CNPJ (prefeitura, câmara, fundo, SAAE, consórcio), que é quem compra na venda.

- **Chave:** `cnpj` (PK). FK: `ibge` aponta para `municipio.ibge`.
- **Escreve:** a carga das fontes (2.4, Receita e Siconfi) e a `busca_individual` (5.6).
- **Lê:** os leitores 3.2 a 3.4 (para casar o nome do órgão), o `levantamento` (3.6), a `varredura` (6.3) e a visão `destino`.
- **O telefone e o e-mail do órgão não ficam aqui.** Eles são linhas de `porta` com o órgão como dono.
- **O site, o portal e o horário ficam aqui** porque são do órgão e não são um jeito de mandar mensagem: o leitor do portal (3.4) grava `site` quando um dos sete padrões de endereço abre, o leitor de transparência (3.5) grava `portal_url` e `portal_fornecedor`, e o `visita_lista` (6.7) põe `horario_atendimento` no dossiê da visita (5.1).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `cnpj` | TEXT | CNPJ do órgão, só os dígitos | `11111111000111` | 14 dígitos |
| `ibge` | TEXT | A cidade do órgão (FK para `municipio`) | `3199901` | obrigatório |
| `tipo` | TEXT | Que tipo de órgão é | `prefeitura` | `prefeitura`, `camara`, `fundo_saude`, `fundo_assistencia`, `saae`, `rpps`, `consorcio`, `autarquia`, `outro` |
| `razao` | TEXT | Razão social, como na Receita | `Prefeitura Municipal de Exemplópolis` | obrigatório |
| `codigo_unidade_pncp` | TEXT | Código da unidade no PNCP, quando o órgão publica por uma unidade diferente do CNPJ (o caso de Uberlândia) | `998877` | nulo na maioria |
| `site` | TEXT | O endereço do site do órgão que o leitor 3.4 achou e que abriu | `https://exemplopolis.mg.gov.br` | URL ou nulo |
| `portal_url` | TEXT | O endereço do portal de transparência do órgão (3.5) | `https://transparencia.exemplopolis.mg.gov.br` | URL ou nulo |
| `portal_fornecedor` | TEXT | A empresa que faz o portal de transparência, em minúsculas e sem espaço (3.5 mede quais são os maiores) | `fornecedor_exemplo` | texto livre ou nulo |
| `horario_atendimento` | TEXT | O horário de atendimento ao público, como o site publica (5.1) | `seg a sex, 8h às 17h` | texto livre ou nulo |
| `fonte` | TEXT | De onde veio a linha | `receita_2026-10` | `receita_2026-10`, `siconfi`, `pncp`, `portal` |
| `atualizado_em` | TEXT | Quando a linha foi gravada pela última vez | `2026-10-23T08:00:00-03:00` | data e hora |

```sql
INSERT INTO orgao (cnpj, ibge, tipo, razao, codigo_unidade_pncp, site, portal_url, portal_fornecedor, horario_atendimento, fonte, atualizado_em)
VALUES ('11111111000111', '3199901', 'prefeitura', 'Prefeitura Municipal de Exemplópolis', NULL, 'https://exemplopolis.mg.gov.br',
        'https://transparencia.exemplopolis.mg.gov.br', 'fornecedor_exemplo', 'seg a sex, 8h às 17h', 'receita_2026-10',
        '2026-10-23T08:00:00-03:00');
INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte, atualizado_em)
VALUES ('22222222000122', '3199901', 'camara', 'Câmara Municipal de Exemplópolis', 'receita_2026-10', '2026-10-23T08:00:00-03:00');
```

### `pessoa`

**O que guarda:** uma linha por pessoa que o sistema pode contatar, com o cargo público e a fonte pública de onde o nome saiu.

- **Sem CPF, sem título de eleitor, sem telefone pessoal, sem doação, nos dois bancos.** Nenhuma coluna desta tabela, nem de outra, guarda esses dados, e o teste `test_nenhuma_coluna_de_cpf_titulo_ou_doacao` confere.
- **Chave:** `id` (PK). FKs: `cnpj_orgao` aponta para `orgao.cnpj`, `ibge` aponta para `municipio.ibge`.
- **Regra:** a pessoa tem um lugar só, o órgão, a cidade ou o estado, e nunca nenhum (regra `pessoa_lugar_check`, da migração 0002). O secretário tem o órgão (a cidade sai do órgão). O candidato de 2024 sem órgão tem só a cidade, e o candidato da eleição geral de 2022 tem só o estado (`uf`, ou `BR` no presidente e no vice-presidente). Assim a cidade e o estado nunca ficam escritos em dois lugares.
- **Chave natural:** `fonte` mais `id_fonte` não se repetem (índice único parcial `idx_pessoa_fonte`, só nas linhas com `id_fonte`). A carga do TSE pode rodar de novo sem duplicar gente: o segundo INSERT do mesmo `SQ_CANDIDATO` é recusado. A pessoa sem `id_fonte` (o secretário lido no diário) não tem essa proteção, e o leitor procura pelo nome e pelo órgão antes de gravar.
- **Escreve:** a carga das fontes (2.4, TSE e SAPL), os leitores do diário oficial (3.2), do PNCP (3.3) e do portal (3.4), a `varredura` (6.3), o `quem_quando` do partido (7.3, coluna `liberado_em`) e o `guarda_partido` (8.1), que apaga no prazo.
- **Lê:** o job `mensagem` (4.7), o `levantamento` (3.6) e a visão `destino`.
- **Apagar uma pessoa** pelo caminho certo é `nao_contatar.apagar_pessoa(con, pessoa_id)`, numa transação só: grava o hash de cada endereço e da pessoa em `nao_contatar` (o registro de que ela saiu), e apaga a pessoa. A cascata leva as portas, as mensagens e as respostas dela, e o gatilho `porta_apaga_resposta_solta` leva a resposta solta e o rastro do Instagram com o perfil dela. O `DELETE FROM pessoa` cru também leva tudo isso, menos o "sair" solto ainda não tratado e o hash.
- **O critério de cada `papel_publico`** (desenho de 21/10, A.6). O leitor grava o papel pelo cargo que a fonte publica, e o papel decide quem a venda e o partido podem contatar:

| Valor | Quem é, pela fonte | Venda | Partido |
|---|---|---|---|
| `prefeito` | O titular eleito da prefeitura (TSE 2024, situação eleito, ou a posse no diário oficial) | sempre | nunca |
| `vice` | O vice-prefeito eleito | sempre | nunca |
| `secretario` | O titular nomeado de uma secretaria municipal, ou quem responde por ela, com o ato no diário oficial | sempre | nunca |
| `chefe_gabinete` | O chefe de gabinete do prefeito ou da presidência da câmara | sempre | nunca |
| `diretor` | O dirigente de um órgão com CNPJ próprio (SAAE, RPPS, autarquia, fundo, consórcio) ou o diretor de departamento nomeado em cargo de confiança, que assina ou pede a compra | sempre | nunca |
| `controlador` | O controlador-geral ou o titular do controle interno, que fiscaliza a compra | sempre | nunca |
| `procurador` | O procurador-geral ou o procurador do município, que dá o parecer da compra | sempre | nunca |
| `servidor` | O servidor sem cargo de chefia que aparece como contato de um setor (pregoeiro, fiscal de contrato, atendente da ouvidoria). Ele não decide a compra, mas encaminha | sempre | nunca |
| `vereador` | O vereador eleito em 2024 e em exercício (TSE e SAPL) | primeiro, pela câmara | só 90 dias depois do fim da janela de venda da cidade (`pessoa.liberado_em`) |
| `nao_eleito` | O candidato de 2024 ou de 2022 com situação "não eleito" no TSE | nunca | sim |
| `suplente` | O candidato de 2024 ou de 2022 com situação "suplente" no TSE, e o 1º e o 2º suplente de senador, que saem "eleito" com a chapa. O suplente de vereador que assume a cadeira vira `vereador` | nunca | sim |
| `lideranca` | Quem lidera associação, sindicato ou movimento da cidade, sem cargo público | nunca | sim |
| `governador` | O governador eleito em 2022 (TSE, situação eleito no último turno) | nunca, o envio recusa desde 16/11/2026 (`envio.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `vice_governador` | O vice-governador eleito em 2022 | nunca, o envio recusa desde 16/11/2026 (`envio.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `senador` | O senador eleito em 2022 | nunca, o envio recusa desde 16/11/2026 (`envio.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `deputado_federal` | O deputado federal eleito em 2022 (por QP ou por média) | nunca, o envio recusa desde 16/11/2026 (`envio.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `deputado_estadual` | O deputado estadual eleito em 2022 | nunca, o envio recusa desde 16/11/2026 (`envio.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `deputado_distrital` | O deputado distrital eleito em 2022 (só no DF) | nunca, o envio recusa desde 16/11/2026 (`envio.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `presidente` | O candidato a presidente eleito em 2022 (uf `BR`) | nunca, o envio recusa desde 16/11/2026 (`envio.PAPEIS_FORA_DA_VENDA`), e a venda guarda desde a v0.5.4 | sim, depois do `liberado_em` |
| `vice_presidente` | O candidato a vice-presidente eleito em 2022 (uf `BR`) | nunca, o envio recusa desde 16/11/2026 (`envio.PAPEIS_FORA_DA_VENDA`), e a venda guarda desde a v0.5.4 | sim, depois do `liberado_em` |

  As colunas Venda e Partido dizem quem cada instância pode contatar, e não quem ela grava. Desde 16/11/2026 a carga do
  TSE grava no partido todo candidato que foi a voto, eleito ou não, das duas eleições (prefeito e vice incluídos, que
  o envio continua recusando no partido), e na venda só os eleitos que ocupam o cargo: prefeito, vice e vereador de
  2024, e presidente, vice-presidente, governador, vice, senador e deputado de 2022 (o presidente e o vice-presidente
  desde a v0.5.4). Os oito papéis da eleição geral estão na trava da venda, `envio.PAPEIS_FORA_DA_VENDA`, a única
  lista de cargos dela, e o `vice_governador` foi o último a entrar, ainda em 16/11/2026. A trava é por produto: nos
  sistemas de Câmara e de prefeitura ela recusa esses cargos, e nos outros produtos não recusa ninguém pelo cargo.
  Desde 17/11/2026 a mensagem guarda o produto (`mensagem.produto`, migração 0005), e a trava lê a lista
  `[trava_da_venda] produtos` do catálogo `instancias/produtos.toml` (`config.produtos_com_trava`). A trava vale na
  mensagem de um produto dessa lista e na mensagem sem produto (`envio.trava_vale_no_produto`). Enquanto a lista dos
  sistemas de Câmara e de prefeitura não é confirmada, ela tem os 13 produtos do catálogo, então a trava continua
  valendo em toda mensagem da venda. Para soltar um produto, o identificador dele sai da lista.

  O caso de dúvida (um "assessor especial" sem pasta, um diretor de escola) entra como `servidor` na venda e não entra no partido. A tabela é aplicada no código: `envio.registrar` recusa (erro `EnvioRecusado`) a mensagem que a coluna "nunca" proíbe, e no partido também a pessoa sem `liberado_em` ou com `liberado_em` no futuro (Lei 9.504, art. 57-E).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número da pessoa no banco | `1` | dado pelo Postgres |
| `cnpj_orgao` | TEXT | O órgão onde a pessoa trabalha (FK) | `11111111000111` | nulo quando a pessoa tem só cidade ou só estado |
| `ibge` | TEXT | A cidade, só quando a pessoa não tem órgão (FK) | `3199902` | nulo quando a pessoa tem órgão ou estado |
| `nome` | TEXT | Nome como a fonte publica (no TSE, o nome de urna) | `Ana Exemplo` | obrigatório |
| `cargo` | TEXT | O cargo como a fonte escreveu | `Secretária Municipal de Administração` | texto livre |
| `pasta` | TEXT | A secretaria ou o setor | `Administração` | texto livre |
| `papel_publico` | TEXT | O papel que decide se a pessoa é da venda ou do partido (desenho A.6) | `secretario` | `prefeito`, `vice`, `secretario`, `chefe_gabinete`, `diretor`, `controlador`, `procurador`, `servidor`, `vereador`, `nao_eleito`, `suplente`, `lideranca`, e os da eleição geral (0002): `presidente`, `vice_presidente`, `governador`, `vice_governador`, `senador`, `deputado_federal`, `deputado_estadual`, `deputado_distrital` |
| `fonte` | TEXT | A fonte pública do nome | `dom_amm` | `tse_2024`, `tse_2022`, `dom_amm`, `pncp`, `portal`, `sapl`, `varredura` e outras fontes novas |
| `id_fonte` | TEXT | O identificador público da pessoa na fonte, como o SQ_CANDIDATO do TSE | `130001234567` | nulo quando a fonte não tem, único dentro da mesma `fonte` |
| `url_fonte` | TEXT | O link da página ou do arquivo de onde o nome saiu | `https://www.diariomunicipal.com.br/amm-mg/exemplo` | URL |
| `data_ato` | TEXT | Data do ato que deu o cargo (nomeação, posse) | `2025-01-02` | data |
| `cargo_ate` | TEXT | Data em que a pessoa deixou o cargo (exoneração no diário). Nula enquanto ela está no cargo. Preenchida até hoje, o envio recusa e as consultas 2, 11, 11b e 13 deixam a pessoa de fora | `2026-09-30` | data ou nulo |
| `base_legal` | TEXT | A base da LGPD para guardar o nome | `legitimo_interesse_LIA_v1` | `legitimo_interesse_LIA_v1`, `consentimento` |
| `liberado_em` | TEXT | Só no partido: a data em que o `quem_quando` liberou a pessoa para contato | `2027-01-04` | data ou nulo |
| `eliminar_em` | TEXT | Só no partido: o prazo de guarda. Passada a data, o `guarda_partido` apaga a linha | `2027-04-04` | data ou nulo |
| `lido_em` | TEXT | Quando a fonte foi lida | `2026-10-23T08:10:00-03:00` | data e hora |
| `uf` | TEXT | O estado, só quando a pessoa não tem órgão nem cidade: o candidato da eleição geral de 2022 (migração 0002) | `MG` | nulo quando a pessoa tem órgão ou cidade, a sigla de uma das 27 UFs, ou `BR` no presidente e no vice-presidente |

```sql
INSERT INTO pessoa (id, cnpj_orgao, ibge, nome, cargo, pasta, papel_publico, fonte, id_fonte, url_fonte, data_ato,
                    cargo_ate, base_legal, liberado_em, eliminar_em, lido_em)
VALUES (1, '11111111000111', NULL, 'Ana Exemplo', 'Secretária Municipal de Administração', 'Administração', 'secretario',
        'dom_amm', NULL, 'https://www.diariomunicipal.com.br/amm-mg/exemplo', '2025-01-02',
        NULL, 'legitimo_interesse_LIA_v1', NULL, NULL, '2026-10-23T08:10:00-03:00');
INSERT INTO pessoa (id, cnpj_orgao, ibge, nome, papel_publico, fonte, id_fonte, base_legal, liberado_em, eliminar_em, lido_em)
VALUES (2, NULL, '3199902', 'Bruno Modelo', 'nao_eleito', 'tse_2024', '130001234567', 'consentimento',
        '2027-01-04', '2027-04-04', '2026-10-23T08:20:00-03:00');
```

### `porta`

**O que guarda:** cada jeito de chegar em alguém (um e-mail, um telefone, um perfil, um formulário), com a ordem em que as portas de um órgão são tentadas e o estado de cada uma.

- **Chave:** `id` (PK). FKs: `cnpj_orgao` aponta para `orgao.cnpj`, `pessoa_id` aponta para `pessoa.id`.
- **Regra:** uma porta tem um dono só. Porta de equipe (o atendimento, a ouvidoria, a licitação) tem o órgão como dono. Porta pessoal tem a pessoa como dono, e o órgão sai da pessoa.
- **Sem repetição:** o mesmo dono não tem o mesmo endereço duas vezes no mesmo canal (dois índices únicos), e a captura pode rodar de novo sem duplicar.
- **O endereço entra já normalizado** (`nao_contatar.normalizar_endereco`), e um `CHECK` recusa o resto. E-mail e perfil vão em minúsculas, sem espaço nem quebra de linha nas pontas e sem @ na frente. Telefone e WhatsApp vão só com os dígitos, com DDD, sem o 55 do país e com o nono dígito do celular (`31999990000`). `Atendimento@...`, `atendimento@... ` e `+55 31 99999-0000` são recusados. Assim duas portas não diferem só por caixa alta ou espaço, e o hash de `nao_contatar` e o gatilho da resposta solta comparam o mesmo texto.
- **O mesmo endereço com dois donos** (a porta de equipe e a porta pessoal com o mesmo e-mail) pode existir, e `envio.registrar` manda cada passo uma vez só para aquele endereço.
- **A ordem do Permaneo** (desenho A.1): canal de equipe antes do pessoal. Atendimento e ouvidoria, licitação, gabinete, secretário da pasta, chefe de gabinete, e-mail institucional da Receita, formulário do site. O `levantamento` (3.6) preenche `ordem` dentro do órgão dono (ou dentro da pessoa, quando ela não tem órgão).
- **Escreve:** a carga das fontes (2.4), os leitores (3.2 a 3.5), a `busca_individual` (5.6) e a `varredura` (6.3) criam portas. O `levantamento` (3.6) preenche `ordem`. Os remetentes marcam `tentada` e `falhou`. A `leitura` (5.3) marca `desatualizada` quando o e-mail volta.
- **Lê:** o job `mensagem` (4.7), a `cobranca_venda` (5.5), a medida de cobertura (F.1) e a visão `destino`.
- **O perfil lido** (7.4 e 9.4): quando a porta é um perfil de Instagram ou Facebook, o `instagram_perfil` grava `bio`, `link_externo` e `cidade_lida`. A 9.4 usa a bio e a cidade lida para decidir o casamento duvidoso de nome. Nas outras portas as três ficam nulas.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número da porta | `1` | dado pelo Postgres |
| `cnpj_orgao` | TEXT | O órgão dono, quando é porta de equipe (FK) | `11111111000111` | nulo na porta pessoal |
| `pessoa_id` | INTEGER | A pessoa dona, quando é porta pessoal (FK) | `1` | nulo na porta de equipe |
| `canal` | TEXT | O meio | `email` | `email`, `telefone`, `whatsapp`, `instagram`, `facebook`, `linkedin`, `formulario` |
| `endereco` | TEXT | O e-mail, o número, o perfil ou a URL do formulário, já normalizado | `atendimento@exemplopolis.mg.gov.br` | obrigatório. E-mail e perfil em minúsculas e sem @ na frente, número com 10 ou 11 dígitos (`31999990000`) |
| `setor` | TEXT | O setor da porta de equipe, que o `levantamento` usa para ordenar | `atendimento` | `atendimento`, `ouvidoria`, `licitacao`, `gabinete`, `institucional`, ou nulo na porta pessoal |
| `origem` | TEXT | De onde o endereço veio | `receita` | `receita`, `pncp`, `site_prefeitura`, `sapl`, `tse_2024`, `busca_instagram`, `varredura`, `indicacao_com_sim`, `a_propria_pessoa` e outras |
| `fonte_url` | TEXT | O link onde o endereço aparece | `https://exemplopolis.mg.gov.br/contato` | URL |
| `lido_em` | TEXT | Quando o endereço foi lido na fonte | `2026-10-23T08:00:00-03:00` | data e hora |
| `ordem` | INTEGER | A posição da porta na fila do dono. 1 é a primeira a tentar. Duas portas com a mesma ordem são desempatadas pelo `id` menor (consulta 11) | `1` | 1 ou mais, nula até o `levantamento` rodar |
| `estado` | TEXT | Onde a porta está | `por_tentar` | `por_tentar` (padrão), `tentada`, `falhou`, `respondeu`, `desatualizada` |
| `tentada_em` | TEXT | Quando a última mensagem saiu por esta porta | `2026-11-30T09:12:00-03:00` | data e hora |
| `falhou_motivo` | TEXT | Por que a porta falhou | `550 caixa inexistente` | texto livre |
| `bio` | TEXT | Só em perfil: a bio lida na página do perfil | `Vereador de Vila Modelo. Saúde e esporte.` | texto ou nulo |
| `link_externo` | TEXT | Só em perfil: o link que a bio mostra | `https://linktr.ee/bruno.modelo` | URL ou nulo |
| `cidade_lida` | TEXT | Só em perfil: a cidade que o perfil declara (na bio ou no campo de cidade) | `Vila Modelo` | texto ou nulo |

```sql
INSERT INTO porta (id, cnpj_orgao, pessoa_id, canal, endereco, setor, origem, fonte_url, lido_em, ordem, estado, tentada_em, falhou_motivo)
VALUES (1, '11111111000111', NULL, 'email', 'atendimento@exemplopolis.mg.gov.br', 'atendimento', 'receita',
        'https://exemplopolis.mg.gov.br/contato', '2026-10-23T08:00:00-03:00', 1, 'respondeu', '2026-11-30T09:12:00-03:00', NULL);
INSERT INTO porta (id, cnpj_orgao, pessoa_id, canal, endereco, setor, origem, lido_em, ordem, estado)
VALUES (2, NULL, 1, 'email', 'ana.exemplo@exemplopolis.mg.gov.br', NULL, 'dom_amm', '2026-10-23T08:10:00-03:00', 2, 'por_tentar');
INSERT INTO porta (id, cnpj_orgao, pessoa_id, canal, endereco, origem, lido_em, ordem, estado, bio, link_externo, cidade_lida)
VALUES (3, NULL, 2, 'instagram', 'bruno.modelo', 'tse_2024', '2026-10-23T08:20:00-03:00', 1, 'por_tentar',
        'Vereador de Vila Modelo. Saúde e esporte.', 'https://linktr.ee/bruno.modelo', 'Vila Modelo');
```

### `oportunidade`

**O que guarda:** o andamento de cada negociação. Na venda é uma linha por órgão e produto, porque cada órgão pode comprar mais de um produto (palavras dele de 23/10: "Oportunidade de venda é por órgão e produto. Cada órgão pode comprar mais de um produto."). No partido é uma linha por cidade, para a comissão municipal.

- **Chave:** `id` (PK). FKs: `cnpj_orgao` aponta para `orgao.cnpj`, `ibge` aponta para `municipio.ibge`.
- **Regra:** o alvo é o órgão com o produto (venda) **ou** a cidade sem produto (partido), nunca os dois. Há no máximo uma oportunidade por órgão e produto, e uma por cidade. O banco recusa a venda sem produto e o partido com produto.
- **O produto** é o identificador do catálogo `instancias/produtos.toml` (13 produtos, os da seção 3 do portfólio de prefeituras v2), lido em Python por `config.produtos()`. Desde 07/12/2026 o catálogo em uso tem 12: o `transitolandia` continua escrito no arquivo com `ativo = false`, e `config.produtos()` não o devolve, então `oportunidade.criar` e `envio.conferir_produto` o recusam como produto fora do catálogo. Onde este documento fala dos 13 produtos ou lista o `transitolandia` entre os valores, vale essa ressalva, e o produto volta quando a linha `ativo = false` sai do bloco dele. O banco confere só a forma (minúsculas, dígitos e `_`, 2 caracteres ou mais) e que a etapa é da família do alvo: as etapas da venda só com órgão, as do partido só com cidade (`fila`, `perdeu` e `fora` valem nos dois).
- **Quem grava passa por `oportunidade.criar`** (`contato/oportunidade.py`), que confere o que o SQL não alcança: a instância do banco (a venda grava órgão e produto, o partido só a cidade), o produto no catálogo (`atendimeto` é recusado), o tipo do órgão em `quem_compra` do produto (o `saae` não entra numa câmara) e o `no_roadmap = false` (o `transitolandia` não entra pela fila automática). O `INSERT` cru à mão não passa por essas quatro conferências.
- **A primeira mensagem continua oferecendo o portfólio inteiro** (0.8.8). A oportunidade nasce por produto quando o órgão mostra interesse num deles, ou pelo `fila` (6.0) para o produto que a prova do PNCP daquele órgão aponta.
- **A proposta mora aqui:** `controle_pncp`, `link`, `encerra_em` e `pacote` são as colunas da antiga tabela `proposta`, porque uma oportunidade (um órgão e um produto) tem uma proposta.
- **Escreve:** o `fila` (6.0) cria a linha em `fila`. O `caixa_venda` (5.4) e o `caixa_partido` (8.1) movem `etapa` e gravam `reuniao_pedida_em`. A gestora grava o que ele decidir (valor, visita).
- **Lê:** a visão `gargalo` (7.2), o `visita_lista` (6.7) e a contagem da quinta venda (10.3).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número da oportunidade | `1` | dado pelo Postgres |
| `cnpj_orgao` | TEXT | Só na venda: o órgão que compra (FK) | `11111111000111` | nulo no partido |
| `ibge` | TEXT | Só no partido: a cidade da comissão (FK) | `3199902` | nulo na venda |
| `produto` | TEXT | Só na venda: o produto, pelo identificador do catálogo `instancias/produtos.toml` | `atendimento` | `atendimento`, `ouvidoria`, `contribuinte`, `lembrete_consulta`, `saae`, `camara`, `rpps`, `transitolandia`, `central_voz`, `ata_legislativa`, `protocolo`, `plataforma_contribuinte`, `assistente_servidor`. Obrigatório na venda, nulo no partido |
| `etapa` | TEXT | Onde a negociação está | `reuniao` | venda: `fila` (padrão), `contato`, `interesse`, `pediu_orcamento`, `reuniao`, `cotacao_enviada`, `dispensa_aberta`, `proposta_enviada`, `ganhou`, `empenhado`, `perdeu`, `fora`. Partido: `sem_orgao`, `conversa`, `documentos`, `designada`, `anotada_sgip` |
| `caminho` | TEXT | Só na venda: o caminho da compra | `dispensa_sem_disputa` | `dispensa_sem_disputa`, `dispensa_com_disputa`, `adesao`, `pregao`, ou nulo |
| `valor` | REAL | Valor do primeiro ano, em reais | `48000` | 0 ou mais (o banco recusa negativo) |
| `prazo` | TEXT | Data limite do passo seguinte | `2026-12-10` | data |
| `humano` | TEXT | Quem segura o passo seguinte, quando não é o robô | `Ramon` | texto livre ou nulo |
| `motivo` | TEXT | Por que a etapa é esta (perdeu, fora, o que a pessoa disse) | `pediu reunião na quinta` | texto livre |
| `controle_pncp` | TEXT | Só na venda: número de controle do PNCP da dispensa ou do edital | `11111111000111-1-000123/2026` | texto |
| `link` | TEXT | Só na venda: onde a proposta é entregue | `https://compras.exemplo.gov.br/dispensa/123` | URL |
| `encerra_em` | TEXT | Só na venda: quando fecha o prazo de proposta | `2026-12-15T10:00:00-03:00` | data e hora |
| `pacote` | TEXT | Só na venda: a pasta com orçamento, declarações e certidões | `~/sistemas/venda/propostas/3199901` | caminho |
| `vigencia_fim` | TEXT | Fim do contrato (venda) ou da comissão (partido) | `2027-12-31` | data |
| `reuniao_pedida_em` | TEXT | Quando o órgão pediu reunião ou visita. É o que a visão `gargalo` conta | `2026-12-02T15:00:00-03:00` | data e hora |
| `visita_em` | TEXT | Quando ele visitou a prefeitura | `2026-12-03` | data |
| `visita_resultado` | TEXT | O que a visita deu | `pediu orçamento do atendimento` | texto livre |
| `criada_em` | TEXT | Quando a oportunidade nasceu | `2026-11-30T07:00:00-03:00` | data e hora, obrigatório |
| `atualizado_em` | TEXT | A última mudança | `2026-12-02T15:05:00-03:00` | data e hora |

```sql
INSERT INTO oportunidade (id, cnpj_orgao, ibge, produto, etapa, caminho, valor, prazo, humano, motivo, controle_pncp, link, encerra_em,
                          pacote, vigencia_fim, reuniao_pedida_em, visita_em, visita_resultado, criada_em, atualizado_em)
VALUES (1, '11111111000111', NULL, 'atendimento', 'reuniao', 'dispensa_sem_disputa', 48000, '2026-12-10', 'Ramon', 'pediu reunião na quinta',
        NULL, NULL, NULL, NULL, NULL, '2026-12-02T15:00:00-03:00', '2026-12-03', 'pediu orçamento do atendimento',
        '2026-11-30T07:00:00-03:00', '2026-12-02T15:05:00-03:00');
INSERT INTO oportunidade (id, cnpj_orgao, produto, etapa, reuniao_pedida_em, criada_em)
VALUES (3, '11111111000111', 'central_voz', 'interesse', '2026-12-02T15:00:00-03:00', '2026-12-02T15:05:00-03:00');
INSERT INTO oportunidade (id, cnpj_orgao, ibge, etapa, criada_em)
VALUES (2, NULL, '3199902', 'conversa', '2027-01-04T07:00:00-03:00');
```

### `conta_envio`

**O que guarda:** uma linha por conta nossa que envia ou lê (o e-mail de vendas, o Instagram, o chip do WhatsApp), com o estado e o teto de hoje.

- **Chave:** `id` (PK). `canal` mais `identificador` não se repetem, nem com diferença de caixa ou de espaço nas pontas (índice único `idx_conta_unica` sobre `lower(trim(identificador))`). Nenhuma FK de saída.
- **O envio confere a conta:** `envio.registrar` e `envio.marcar_enviando` recusam a conta que não está `ativa`, a conta de outro canal que não o da porta e a conta de Instagram antes de 14 dias de aquecimento contados de `aquecimento_inicio` (3.9).
- **O teto do dia ainda não tem código.** As regras que o `guarda_venda` (4.5 e 7.2) vai aplicar estão no roadmap: e-mail começa em 10 por dia e chega a 40 (5.2), Instagram começa em 10 e sobe 20% por semana até 40 (6.1), WhatsApp fica em 20 por chip depois de 10 dias de aquecimento (7.1), e o segundo bloqueio em 30 dias corta o teto pela metade ou a reserva assume.
- **O bloqueio no envio** (decisão 5 de 16/11/2026): o aviso explícito da Meta ou do provedor de e-mail de que a conta foi bloqueada (`envio.marcar_falha` com a classe `bloqueio`) passa para `pausada` toda conta `ativa` daquele canal, por `envio.pausar_canal`, com uma linha em `bloqueio` para cada uma, e o outro canal continua enviando. No WhatsApp, desde 17/11/2026, a pausa pega só o chip por onde a mensagem saiu (`mensagem.conta_id`), e o chip reserva continua. Sem o chip gravado na mensagem, a pausa pega o canal inteiro. A conferência de 30 em 30 minutos (`envio.conferir_bloqueios`, chamada pelo remetente) volta a conta para `ativa` quando a plataforma mostra a conta liberada, e deixa pausada na dúvida. A conta pausada à mão não é solta por ela. O pedido de código (classe `conta`) e o erro comum não mudam `estado`. A conta que não está `ativa` tira o canal da leitura da fila (`envio.prontas`).
- **O que saiu daqui:** quantas a conta enviou hoje é contado em `mensagem`, e os bloqueios são contados em `bloqueio`. Os intervalos entre envios moram no `.toml` da instância e no código do remetente.
- **Escreve:** a sessão no cadastro da conta (4.9 grava `aquecimento_inicio`) e o `guarda_venda` às 07:00 (4.5 e 7.2: `teto_dia` e `estado`).
- **Lê:** os remetentes (5.2, 6.1, 6.2, 7.1, 8.3) e o `aquece` (3.9).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número da conta | `1` | dado pelo Postgres |
| `canal` | TEXT | O meio da conta | `email` | `email`, `telefone`, `whatsapp`, `instagram`, `facebook`, `linkedin` |
| `identificador` | TEXT | O usuário, o e-mail ou o número. Nunca a senha | `vendas@exemplo.com.br` | obrigatório |
| `papel` | TEXT | O que a conta faz | `envia` | `envia` (padrão), `le`, `reserva` |
| `perfil_navegador` | TEXT | A pasta do perfil do Playwright, quando a conta roda no navegador | `~/.config/venda/playwright` | caminho ou nulo |
| `pessoa_dona` | TEXT | Só no partido: a pessoa do partido dona da conta | `Comissão provisória DC-MG` | texto ou nulo |
| `estado` | TEXT | Se a conta está enviando | `ativa` | `ativa` (padrão), `pausada`, `so_leitura`, `aposentada` |
| `teto_dia` | INTEGER | Quantos envios a conta pode fazer hoje, recalculado pelo guarda às 07:00 (aquecimento e bloqueio contam) | `40` | 0 ou mais |
| `aquecimento_inicio` | TEXT | A data em que a conta começou a aquecer. No Instagram, a mensagem só sai 14 dias depois | `2026-11-16` | data `AAAA-MM-DD` válida, ou nulo |

```sql
INSERT INTO conta_envio (id, canal, identificador, papel, perfil_navegador, pessoa_dona, estado, teto_dia, aquecimento_inicio)
VALUES (1, 'email', 'vendas@exemplo.com.br', 'envia', NULL, NULL, 'ativa', 40, '2026-11-16');
INSERT INTO conta_envio (id, canal, identificador, papel, perfil_navegador, estado, teto_dia, aquecimento_inicio)
VALUES (2, 'instagram', 'exemplo.oficial', 'envia', '~/.config/venda/playwright', 'pausada', 0, '2026-11-16');
```

### `mensagem`

**O que guarda:** uma linha por mensagem que sai por uma porta, desde a fila até a confirmação de envio, com as tentativas.

- **Chave:** `id` (PK) e `chave_envio` (única). FKs: `porta_id` aponta para `porta.id`, `conta_id` aponta para `conta_envio.id`, `resposta_id` aponta para `resposta.id` (obrigatório só no passo `resposta`, nulo nos outros) e `run_id` aponta para `runs.run_id`.
- **A chave de envio, calculada assim** (`contato/envio.py`, função `chave_envio`):
  1. O destino é o número da pessoa dona da porta (o texto `7`), ou `porta:<id>` quando a porta é de equipe (`porta:1`).
  2. Nos passos fixos (`primeira`, `cobranca_1`, `cobranca_2`) o texto é instância, destino, canal e passo, separados pelo caractere invisível 0x1F, e a chave é o sha256 desse texto em hexadecimal. A mesma pessoa não recebe a primeira mensagem duas vezes, nem por dois e-mails dela.
  3. No passo `resposta` entra um quinto pedaço, o número da resposta que esta mensagem responde (`resposta_id`). Cada mensagem que chega é respondida uma vez só, e a mesma conversa aceita quantas respostas o robô precisar: a segunda pergunta do secretário é outra `resposta`, com outro número, e dá outra chave.
  4. A segunda porta da mesma pessoa no mesmo canal (o segundo e-mail dela) só recebe o passo quando todas as mensagens anteriores daquele passo falharam de vez: estado `falhou` com `classe_erro = 'permanente'`, porta `falhou` ou `desatualizada`, ou resposta `devolvido` ou `sem_whatsapp` (os dois avisos que nenhuma pessoa escreveu). A falha passageira não entra, nem depois das 3 tentativas: ela vira linha BLOQUEIO para a gestora (engenharia 3.4). A chave dela leva um sexto pedaço, `porta:<id>`, e não colide com a primeira. O levantamento (3.6) fecha a porta por este mesmo critério (`envio.FALHOU_DE_VEZ`).
  5. O mesmo endereço com dois donos recebe cada passo uma vez só: antes de gravar, o registro procura o endereço em outras portas do mesmo canal, e recusa com `EnvioDuplicado`.
  6. Exemplo: a mensagem 1 abaixo sai pela porta de equipe 1, e o texto é `venda␟porta:1␟email␟primeira`. A chave se refaz em Python com `python3 -c "from contato import envio; print(envio.chave_envio('venda', 'porta:1', 'email', 'primeira'))"`, que imprime `cbbd0751...090b`. A resposta da mensagem 3 é `envio.chave_envio('venda', 'porta:1', 'email', 'resposta', 1)`.
- **O que `envio.registrar` recusa antes de gravar**, nos dois bancos: a porta barrada em `nao_contatar` (erro `NaoContatar`), a linha legal da ficha de `pessoa`, a porta `falhou` ou `desatualizada`, a pessoa com `cargo_ate` até hoje e a conta que não pode enviar (ficha de `conta_envio`), todas com o erro `EnvioRecusado`. `envio.recusa(con, porta_id)` faz as mesmas conferências sem gravar (menos a conta) e devolve o motivo, ou nulo, e o `levantamento.proxima_porta` (3.6) só abre a porta que passa nela. `envio.marcar_enviando` e `envio.marcar_enviada` conferem `nao_contatar` de novo dentro da transação, e `nao_contatar.gravar` cancela na hora as mensagens na fila que o hash novo barra (`estado = 'falhou'`, `erro = 'nao_contatar'`).
- **A fila mora aqui:** `agendada_para` é a próxima tentativa, e `tentativas`, `erro` e `classe_erro` contam as falhas. Não existe tabela de fila separada. O remetente lê a fila por `envio.prontas(con, canal)`, que devolve as mensagens em `fila` com `agendada_para` até agora, a mais antiga primeiro, e nada com a instância pausada ou no canal sem conta `ativa`.
- **A falha no envio** (engenharia 3.4, roadmap 3.8 e 4.2, decisões de 16/11/2026) é gravada por `envio.marcar_falha`, que só aceita mensagem em `enviando` e grava numa transação só. As esperas vêm do `.toml` da instância (`envio.politica`: `tentativas_max`, `espera_minutos` e `espera_minutos_resposta`).
  1. **Passageira** (rede caída, servidor fora do ar): `tentativas` sobe 1 e a mensagem volta para `fila`, com `agendada_para` igual à hora da falha mais a espera daquela posição. Nos passos fixos são a primeira vez mais 3 novas tentativas, com 5, 30 e 120 minutos. No passo `resposta` são 5 e 30 minutos. A falha seguinte à última espera leva a mensagem a `falhou` com `classe_erro = 'passageiro'` (a mensagem travada), manda um aviso a ramon@bring-data.com e deixa a porta como está. O aviso sai pelo tópico do SNS do alerta das cargas (`envio.avisar_por_sns`, com `aviso_topico` e `aviso_regiao` no `.toml`), que chega por e-mail. A travada fica parada até a causa sumir, e `envio.retomar_travada` a devolve para a fila com o ciclo inteiro de novo (`tentativas` volta a 0: a primeira vez mais 3, com 5, 30 e 120 minutos).
  2. **Permanente** (o erro 131026 do WhatsApp, o endereço inválido): a mensagem vai para `falhou` com `classe_erro = 'permanente'` na primeira vez, sem somar em `tentativas`, e a porta vai para `falhou` com o motivo em `falhou_motivo`. O levantamento abre a porta seguinte do órgão, que depois do WhatsApp é a de e-mail (item 6).
  3. **Bloqueio e erro de conta**: o bloqueio (o aviso explícito de conta bloqueada da Meta ou do provedor de e-mail) devolve a mensagem para `fila` sem gastar tentativa, com `erro` começando por `conta: ` e `classe_erro` nula, pausa o canal, como diz a ficha de `conta_envio`, e o aviso sai na hora, uma vez por pausa. O pedido de código (classe `conta`) é erro comum e não pausa: ele segue o ciclo da passageira do item 1 (espera do `.toml`, uma tentativa gasta a cada volta, `classe_erro = 'passageiro'` e a trava com aviso no limite), com `erro` começando por `conta: ` enquanto está na fila e um aviso de conta por canal na primeira vez. Erro comum nunca conta como bloqueio.
  4. **O 131049 da Meta** (a Meta segurou a mensagem e pede 24 horas): a porta de e-mail do órgão abre na hora, e a mensagem de WhatsApp volta para `fila` com `agendada_para` 24 horas depois, gastando uma tentativa, com `erro` começando por `espera_24h: `. Depois da última tentativa ela trava como a passageira.
  5. **O caminho barrado só volta se o outro não respondeu.** A mensagem com `erro` começando por `conta: ` ou `espera_24h: ` só sai se o dono da porta (o órgão, ou a pessoa sem órgão) ainda não respondeu por outro canal. Respondeu: `envio.marcar_enviando` fecha a mensagem em `falhou` com `erro = 'respondeu por outro canal'` e `classe_erro` nula, e recusa. Conta como resposta a porta em `respondeu` ou a resposta com classe fora de `devolvido` e `sem_whatsapp`.
  6. A primeira mensagem de WhatsApp que não chega (porta `falhou` pelo 131026, resposta `sem_whatsapp`, o 131049, ou parada pela conta) abre a porta de e-mail do órgão na hora, antes da ordem do levantamento. Sem porta de e-mail livre, vale a ordem.
  7. `envio.travadas` e `envio.paradas_por_conta` listam as duas situações, e `python -m contato.envio travadas --instancia venda` as imprime para o check de abertura do Escritório. O teste é `tests/test_fila.py`.
- **O enviando velho é conferido antes de repetir** (engenharia 3.3, tarefa 3.7): `envio.reconciliar` acha cada `enviando` com `enviando_em` mais de 10 minutos atrás e pergunta ao conferidor do canal (a pasta Enviados pelo IMAP no e-mail, a conversa aberta no navegador nos outros) se a mensagem saiu. Saiu: vira `enviada`, com `conferida = 1`, a `referencia` da plataforma e `enviada_em` igual ao `enviando_em`. Não saiu: volta para `fila`, com `enviando_em` nulo, `agendada_para` agora e `erro` começando por `reconciliacao:`, sem somar em `tentativas` (ou vai para `falhou` com `erro = 'nao_contatar'` se a pessoa pediu para sair). Sem conferidor do canal, com a plataforma fora do ar ou com uma resposta do conferidor fora do contrato (o texto vazio, `0`, `1`), a mensagem fica em `enviando` até a rodada seguinte, porque repetir sem conferir é o que a chave existe para evitar. A lista sai da mais antiga para a mais nova, com a sem hora primeiro (`NULLS FIRST`), e `reconciliar` roda fora de transação, porque a conferência usa rede. O teste é `tests/test_idempotencia.py`.
- **O destino não se repete aqui:** o canal, o endereço, a pessoa e o órgão saem da porta. A visão `destino` traz tudo numa linha.
- **O produto fica junto da mensagem** (migração 0005, 17/11/2026): `produto` guarda o identificador do catálogo `instancias/produtos.toml` do produto que a mensagem oferece, e é nulo na mensagem que oferece o portfólio inteiro, em toda mensagem do partido e nas linhas de antes da 0005. `envio.registrar` recebe o produto, recusa o que não está no catálogo e recusa qualquer produto no partido, e o banco confere só a forma, como em `oportunidade.produto`. O produto não entra na chave de envio. A trava da venda lê esta coluna em `envio.marcar_enviando`, na hora do envio, e a regra dela está na ficha de `pessoa` (os papéis da eleição geral).
- **Escreve:** `envio.registrar` (hoje, chamado pelos testes), o job `mensagem` (4.7), a `cobranca_venda` (5.5), o `caixa_venda` (5.4, passo `resposta` com `resposta_id`) e os remetentes, que mudam `estado`, e `envio.reconciliar`, que resolve o `enviando` velho.
- **Lê:** os remetentes, a `cobranca_venda` (5.5) e o `caixa_venda` (5.4).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número da mensagem | `1` | dado pelo Postgres |
| `chave_envio` | TEXT | A chave que impede a mesma mensagem duas vezes | `cbbd0751...090b` | 64 caracteres hexadecimais, única (o banco recusa outro tamanho) |
| `porta_id` | INTEGER | A porta por onde a mensagem sai (FK) | `1` | obrigatório |
| `conta_id` | INTEGER | A conta nossa que enviou (FK) | `1` | nula enquanto está na fila |
| `passo` | TEXT | O passo do roteiro | `primeira` | `primeira`, `cobranca_1`, `cobranca_2`, `resposta` |
| `resposta_id` | INTEGER | Só no passo `resposta`: a resposta que chegou e que esta mensagem responde (FK para `resposta.id`) | `1` | obrigatório no passo `resposta`, nulo nos outros |
| `run_id` | TEXT | A rodada do job que escreveu a mensagem (FK para `runs.run_id`), para somar o custo por mensagem | `a5270fbbf44f4f99a0e5c675a28dbbd7` | nulo na mensagem escrita à mão |
| `texto` | TEXT | O texto que sai | `Bom dia, aqui é da Bring Data...` | obrigatório |
| `gerado_por` | TEXT | Quem escreveu o texto | `modelo` | `modelo`, `molde`, `pessoa` |
| `checado_em` | TEXT | Quando o `checa_texto.py` aprovou o texto | `2026-11-30T08:50:00-03:00` | data e hora |
| `estado` | TEXT | Onde a mensagem está | `enviada` | `fila` (padrão), `enviando`, `enviada`, `falhou` |
| `agendada_para` | TEXT | A próxima tentativa de envio | `2026-11-30T09:10:00-03:00` | data e hora |
| `enviando_em` | TEXT | Quando o remetente começou a enviar. Um `enviando` com mais de 10 minutos é conferido na plataforma antes de repetir | `2026-11-30T09:11:58-03:00` | data e hora |
| `enviada_em` | TEXT | Quando a plataforma aceitou | `2026-11-30T09:12:00-03:00` | data e hora |
| `conferida` | INTEGER | 1 quando a bolha ou o tique foi visto na plataforma | `1` | `0` (padrão) ou `1` |
| `referencia` | TEXT | O id da plataforma (Message-ID, id da conversa) | `<a1b2@mail.exemplo.com.br>` | texto |
| `tentativas` | INTEGER | Quantas vezes o envio falhou e foi tentado de novo | `0` | 0 a 3 (o banco recusa 4 ou mais) |
| `erro` | TEXT | O último erro | `timeout no SMTP` | texto ou nulo |
| `classe_erro` | TEXT | Se o erro passa sozinho ou não | `passageiro` | `passageiro`, `permanente`, ou nulo |
| `criada_em` | TEXT | Quando a mensagem entrou na fila | `2026-11-30T08:45:00-03:00` | data e hora, obrigatório |
| `produto` | TEXT | O produto do catálogo que a mensagem oferece, lido pela trava da venda na hora do envio | `atendimento` | identificador de `instancias/produtos.toml` (minúsculas, dígitos e `_`, 2 caracteres ou mais), ou nulo na mensagem sem produto |

```sql
INSERT INTO mensagem (id, chave_envio, porta_id, conta_id, passo, texto, gerado_por, checado_em, estado, agendada_para,
                      enviando_em, enviada_em, conferida, referencia, tentativas, erro, classe_erro, criada_em)
VALUES (1, 'cbbd07511fdb41cf4b49d834df1833917ca387828e8bfa232b693635ace5090b', 1, 1, 'primeira',
        'Bom dia, aqui é da Bring Data. Quem cuida do atendimento ao cidadão na prefeitura?', 'modelo',
        '2026-11-30T08:50:00-03:00', 'enviada', '2026-11-30T09:10:00-03:00', '2026-11-30T09:11:58-03:00',
        '2026-11-30T09:12:00-03:00', 1, '<a1b2@mail.exemplo.com.br>', 0, NULL, NULL, '2026-11-30T08:45:00-03:00');
INSERT INTO mensagem (id, chave_envio, porta_id, passo, texto, gerado_por, estado, agendada_para, tentativas, erro, classe_erro, criada_em)
VALUES (2, 'e1539887a68090000441184ba54d28a30b858a1f4464a45a5d8dd1035c4447a2', 2, 'cobranca_1',
        'Ana, passando de novo sobre o atendimento da prefeitura.', 'modelo', 'falhou', '2026-12-04T09:40:00-03:00',
        1, 'timeout no SMTP', 'passageiro', '2026-12-04T08:45:00-03:00');
```

### `resposta`

**O que guarda:** uma linha por mensagem que chega nas nossas contas, com a classe que o caixa deu a ela.

- **Chave:** `id` (PK). FKs: `mensagem_id` aponta para `mensagem.id`, `porta_id` aponta para `porta.id`, `conta_id` aponta para `conta_envio.id`.
- **A porta da resposta casada** é a porta da mensagem ou outra porta da mesma pessoa (ela respondeu do outro e-mail dela). Uma porta de outro dono é recusada pelos gatilhos `resposta_porta_da_mensagem` e `resposta_porta_da_mensagem_update`, no INSERT e no UPDATE.
- **Quando casa:** a leitura liga a resposta à mensagem respondida (`mensagem_id`) e ao endereço de quem escreveu (`porta_id`). Uma prefeitura que escreve por conta própria chega sem `mensagem_id`, e uma pessoa desconhecida chega sem os dois, até alguém casar à mão.
- **O sim do partido** é uma resposta com `classe = 'sim'`. É a prova do consentimento, guardada com o texto.
- **O e-mail devolvido** (aviso 550) é uma resposta com `classe = 'devolvido'`, e a porta vira `desatualizada` na mesma rodada.
- **A mesma resposta não entra duas vezes:** `referencia` guarda o Message-ID do e-mail que chegou (ou o id da mensagem na plataforma) e é única. Se a marca de leitura da 5.3 falhar e o IMAP ler de novo, o segundo INSERT é recusado.
- **O remetente** é o endereço de quem escreveu, normalizado por `nao_contatar.normalizar_endereco`, a mesma função que normaliza `porta.endereco`: e-mail e perfil em minúsculas e sem @, número só com os dígitos, sem o 55 e com o nono dígito. Um `CHECK` recusa o remetente com maiúscula, espaço, espaço sem quebra (NBSP), quebra de linha ou @ na frente. A leitura grava sempre, e ele serve para casar à mão a resposta que chegou sem porta.
- **A resposta solta some com a pessoa** (8.1): quando uma porta é apagada, sozinha ou pela cascata da pessoa, o gatilho `porta_apaga_resposta_solta` apaga as respostas sem `porta_id` e sem `mensagem_id` cujo `remetente` é o endereço daquela porta. Como os dois lados estão normalizados pelo mesmo `CHECK`, o gatilho compara o texto direto. O "sair" ainda não tratado fica até o caixa gravar o hash, e o `apagar_pessoa` o leva junto porque grava o hash antes. A resposta solta de alguém que nunca virou pessoa no banco fica, e no partido o `guarda_partido` (8.1) a apaga 48 horas depois de chegar (consulta 18).
- **Escreve:** a `leitura` (5.3 por IMAP, 6.1 Instagram, 7.1 WhatsApp). O `caixa_venda` (5.4) e o `caixa_partido` (8.1) gravam `classe`, `classificado_por` e `tratada_em`.
- **Lê:** o caixa, a `cobranca_venda` (5.5) e a visão de taxa de resposta (consulta 8).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número da resposta | `1` | dado pelo Postgres |
| `mensagem_id` | INTEGER | A mensagem respondida, quando casou (FK) | `1` | nula quando não casou |
| `porta_id` | INTEGER | O endereço de quem escreveu, quando casou (FK) | `1` | nula quando não casou |
| `conta_id` | INTEGER | A conta nossa que recebeu (FK) | `1` | nula só em carga manual |
| `remetente` | TEXT | O endereço de quem escreveu, normalizado | `atendimento@exemplopolis.mg.gov.br` | texto sem maiúscula, sem espaço e sem @ na frente, gravado pela leitura |
| `referencia` | TEXT | O Message-ID do e-mail que chegou, ou o id da mensagem na plataforma | `<c3d4@exemplopolis.mg.gov.br>` | único, ou nulo |
| `texto` | TEXT | O texto que chegou | `Bom dia, podemos conversar na quinta?` | texto |
| `recebida_em` | TEXT | Quando chegou | `2026-12-02T14:58:00-03:00` | data e hora, obrigatório |
| `classe` | TEXT | O que a resposta quer dizer | `reuniao` | `interesse`, `pede_orcamento`, `reuniao`, `nao`, `fora`, `sair`, `sem_whatsapp`, `sim`, `devolvido`, ou nulo antes do caixa |
| `classificado_por` | TEXT | Quem deu a classe | `modelo` | `regra`, `modelo`, `pessoa` |
| `tratada_em` | TEXT | Quando o caixa terminou o que a resposta pedia | `2026-12-02T15:05:00-03:00` | data e hora ou nulo |

```sql
INSERT INTO resposta (id, mensagem_id, porta_id, conta_id, remetente, referencia, texto, recebida_em, classe, classificado_por, tratada_em)
VALUES (1, 1, 1, 1, 'atendimento@exemplopolis.mg.gov.br', '<c3d4@exemplopolis.mg.gov.br>', 'Bom dia, podemos conversar na quinta?',
        '2026-12-02T14:58:00-03:00', 'reuniao', 'modelo', '2026-12-02T15:05:00-03:00');
INSERT INTO mensagem (id, chave_envio, porta_id, conta_id, passo, resposta_id, texto, gerado_por, estado, criada_em)
VALUES (3, 'f72ee3ea6ab2b6d16bd049d8238c52d2ba2e30f26448682e9cd2247e09d6b6c2', 1, 1, 'resposta', 1,
        'Bom dia, quinta às 10h está ótimo.', 'modelo', 'fila', '2026-12-02T15:05:00-03:00');
```

A mensagem 3 é a resposta do robô à resposta 1. Ela mora em `mensagem`, com o passo `resposta` e o `resposta_id`, e entra aqui porque precisa da resposta já gravada.

### `bloqueio`

**O que guarda:** uma linha por vez que uma plataforma travou uma conta nossa, com o sinal que apareceu e a ação tomada.

- **Chave:** `id` (PK). FK: `conta_id` aponta para `conta_envio.id`.
- **A regra que depende dela:** o segundo bloqueio da mesma conta em 30 dias faz a reserva assumir (desenho, seção 11). A contagem sai desta tabela (consulta 14).
- **A fila grava aqui desde 16/11/2026:** `envio.pausar_canal` grava uma linha por conta pausada, com `acao = 'pausa_canal'` e `fim` nulo enquanto o bloqueio dura, e `envio.conferir_bloqueios` preenche `fim` quando a plataforma mostra a conta liberada (migração 0004, que pôs `pausa_canal` na lista de `acao`).
- **Escreve:** os remetentes, quando a página mostra o sinal (6.1, 7.1), a fila (`envio.pausar_canal` e `envio.conferir_bloqueios`) e o `guarda_venda` (7.2), que grava a ação.
- **Lê:** o `guarda_venda` (4.5 e 7.2).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número do bloqueio | `1` | dado pelo Postgres |
| `conta_id` | INTEGER | A conta travada (FK) | `2` | obrigatório |
| `sinal` | TEXT | O texto que a página mostrou | `Tente novamente mais tarde` | obrigatório |
| `inicio` | TEXT | Quando o sinal apareceu | `2026-12-05T10:31:00-03:00` | data e hora, obrigatório |
| `fim` | TEXT | Quando a pausa acaba. Na `pausa_canal`, nulo até a conferência soltar | `2026-12-07T10:31:00-03:00` | data e hora ou nulo |
| `acao` | TEXT | O que o sistema fez | `pausa_48h` | `pausa_48h`, `teto_metade`, `aposentada`, `reserva_assumiu`, `pausa_canal` |

```sql
INSERT INTO bloqueio (id, conta_id, sinal, inicio, fim, acao)
VALUES (1, 2, 'Tente novamente mais tarde', '2026-12-05T10:31:00-03:00', '2026-12-07T10:31:00-03:00', 'pausa_48h');
```

### `nao_contatar`

**O que guarda:** o hash de cada endereço e de cada pessoa que pediu para não ser contatada. O envio confere esta tabela antes de toda mensagem, nos dois bancos.

- **Chave:** `chave_hash` (PK). Nenhuma FK, de propósito: o hash fica depois que a pessoa é apagada, e é isso que impede uma carga nova de trazê-la de volta.
- **Dois tipos de chave** (`contato/nao_contatar.py`):
  - `endereco`: sha256 do endereço normalizado. E-mail e perfil em minúsculas, sem espaço nas pontas e sem @. Telefone e WhatsApp só com os dígitos, com DDD, sem o 55 e com o nono dígito: `+55 (31) 9999-0000`, `31 99999-0000` e `5531999990000` dão o mesmo hash, e o mesmo número bloqueia os dois canais.
  - `pessoa`: sha256 do nome sem acento, em minúsculas e com um espaço só entre as palavras, mais o código IBGE da cidade, separados pelo caractere 0x1F. É a chave do partido.
- **Quem confere:** `envio.registrar`, `envio.marcar_enviando` e `envio.marcar_enviada` recusam a mensagem (erro `NaoContatar`) quando o endereço da porta, o endereço de qualquer outra porta da mesma pessoa ou a chave da pessoa estão aqui. Assim o "sair" pedido por e-mail barra também o WhatsApp e o Instagram dela. `instagram.registrar_interacao` confere o perfil e a pessoa dona dele antes de seguir, curtir, comentar e responder.
- **Escreve:** o `caixa_venda` (5.4) e o `caixa_partido` (8.1) no "sair", e o `guarda_partido` (8.1) no "apagar" e nos 90 dias sem resposta.
- **Lê:** `contato/envio.py` (hoje), o `guarda_venda` (4.5) e o `roteiro_pessoa` do partido.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `chave_hash` | TEXT | O sha256 em hexadecimal | `fcdce05b...65bc` | 64 caracteres |
| `tipo` | TEXT | Se a chave é de um endereço ou de uma pessoa | `endereco` | `endereco`, `pessoa` |
| `canal` | TEXT | O canal do endereço, só para leitura humana | `email` | um canal de `porta` ou nulo |
| `motivo` | TEXT | Por que entrou | `pediu_sair` | `pediu_sair`, `pediu_apagar`, `sem_resposta_90d` |
| `origem` | TEXT | Onde o pedido apareceu | `resposta` | `resposta`, `formulario`, `manual` |
| `em` | TEXT | Quando entrou | `2026-12-03T08:01:00-03:00` | data e hora, obrigatório |

```sql
INSERT INTO nao_contatar (chave_hash, tipo, canal, motivo, origem, em)
VALUES ('fcdce05b5f4f738a9b027f93f6dca718034b6e384b9a9820be073ebbaaa065bc', 'endereco', 'email', 'pediu_sair', 'resposta',
        '2026-12-03T08:01:00-03:00');
INSERT INTO nao_contatar (chave_hash, tipo, motivo, origem, em)
VALUES ('1105e90e0459d4eb9cd3286ddb40e8b751f05de257dcf873380240873c668b95', 'pessoa', 'pediu_apagar', 'resposta',
        '2027-01-06T14:30:00-03:00');
```

O segundo hash é `nao_contatar.chave_pessoa('José da Silva', '3106200')`, a mesma pessoa do comando `pessoa` da consulta 9.

### `runs`

**O que guarda:** uma linha por rodada de job, com o estado, a versão, os tokens, o custo e o erro inteiro quando falha.

- **Chave:** `id` (PK) e `run_id` (único). Nenhuma FK de saída.
- **O batimento sai daqui:** a visão `heartbeat` calcula a última rodada boa, a última falha e as falhas seguidas destas linhas. Não existe tabela de batimento separada.
- **A instância não se repete aqui:** ela mora uma vez em `meta`.
- **Escreve:** `contato/jobs/base.py`, em toda rodada (hoje: grava `rodando` antes do corpo e `ok` ou `falhou` depois). O gateway de modelo (4.6) grava tokens e custo.
- **Lê:** a visão `heartbeat`, o `guarda_venda` (4.5) e a cobrança mensal por cliente (F.4).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número da rodada no banco, em ordem | `1` | dado pelo Postgres |
| `job` | TEXT | O nome do job | `varredura` | o nome do módulo em `contato/jobs/` |
| `run_id` | TEXT | O identificador único da rodada (uuid4) | `a5270fbbf44f4f99a0e5c675a28dbbd7` | 32 caracteres, único (o banco recusa outro tamanho) |
| `versao` | TEXT | A tag do pacote instalado | `v0.2.0` | `v` mais `contato.__version__` |
| `inicio` | TEXT | Quando a rodada começou | `2026-12-04T10:30:00-03:00` | data e hora, obrigatório |
| `fim` | TEXT | Quando terminou | `2026-12-04T10:33:10-03:00` | data e hora, nulo enquanto roda |
| `estado` | TEXT | Como terminou | `ok` | `rodando`, `ok`, `falhou`, `pausado` |
| `itens` | INTEGER | Quantos itens o job tratou | `3` | 0 ou mais |
| `modelo` | TEXT | O modelo chamado, quando houve | `claude-haiku-5-5` | texto ou nulo |
| `tokens_entrada` | INTEGER | Tokens de entrada | `1200` | 0 ou mais |
| `tokens_saida` | INTEGER | Tokens de saída | `150` | 0 ou mais |
| `tokens_cache_lidos` | INTEGER | Tokens lidos do cache | `800` | 0 ou mais |
| `tokens_cache_escritos` | INTEGER | Tokens escritos no cache | `0` | 0 ou mais |
| `lote` | INTEGER | 1 quando a chamada foi pelo lote (Batch API) | `0` | `0` ou `1` |
| `custo_usd` | REAL | O custo da rodada em dólares | `0.004` | 0 ou mais |
| `erro` | TEXT | O traceback inteiro quando falhou | `Traceback (most recent call last): ...` | texto ou nulo |

```sql
INSERT INTO runs (id, job, run_id, versao, inicio, fim, estado, itens, modelo, tokens_entrada, tokens_saida,
                  tokens_cache_lidos, tokens_cache_escritos, lote, custo_usd, erro)
VALUES (1, 'varredura', 'a5270fbbf44f4f99a0e5c675a28dbbd7', 'v0.2.0', '2026-12-04T10:30:00-03:00', '2026-12-04T10:33:10-03:00',
        'ok', 1, 'claude-haiku-5-5', 1200, 150, 800, 0, 0, 0.004, NULL);
INSERT INTO runs (id, job, run_id, versao, inicio, fim, estado)
VALUES (2, 'vazio', '74af17772fc5474e933d34fead7e07ec', 'v0.2.0', '2026-12-05T06:50:00-03:00', '2026-12-05T06:50:01-03:00', 'ok');
```

### `varredura`

**O que guarda:** uma linha por busca de contatos de um órgão (a varredura do Permaneo), com cada passo, quantas portas novas achou e quanto custou.

- **Chave:** `id` (PK). FKs: `cnpj_orgao` aponta para `orgao.cnpj`, `run_id` aponta para `runs.run_id`.
- **O custo não se soma duas vezes:** `custo_usd` daqui é a parte do custo da rodada que coube a este órgão. A soma das varreduras de uma rodada é o `runs.custo_usd` daquela rodada.
- **Escreve:** o job `varredura` (6.3). As portas que ele acha entram em `porta` com `origem = 'varredura'`.
- **Lê:** o próprio job (a regra dos 8 dias úteis desde a última varredura) e o custo por órgão (consulta 4b).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número da varredura | `1` | dado pelo Postgres |
| `cnpj_orgao` | TEXT | O órgão buscado (FK) | `11111111000111` | obrigatório |
| `run_id` | TEXT | A rodada do job que fez a busca (FK para `runs.run_id`) | `a5270fbbf44f4f99a0e5c675a28dbbd7` | nulo só em busca manual |
| `gatilho` | TEXT | O que disparou a busca | `email_devolvido` | `email_devolvido`, `sem_resposta`, `sem_decisor` |
| `iniciada_em` | TEXT | Quando começou | `2026-12-04T10:30:05-03:00` | data e hora, obrigatório |
| `terminada_em` | TEXT | Quando terminou | `2026-12-04T10:33:00-03:00` | data e hora |
| `passos` | TEXT | JSON com uma lista, um item por passo da busca. Cada item tem `passo` (o nome: `site`, `diario`, `pncp`, `google`, `instagram`, `facebook`, `formulario`), `url` (a página aberta) e `achou` (quantas portas novas saíram dali) | `[{"passo": "site", "url": "https://...", "achou": 1}]` | JSON |
| `achados` | INTEGER | Quantas portas novas a busca gravou | `2` | 0 ou mais |
| `custo_usd` | REAL | A parte do custo da rodada que coube a este órgão | `0.004` | 0 ou mais |

```sql
INSERT INTO varredura (id, cnpj_orgao, run_id, gatilho, iniciada_em, terminada_em, passos, achados, custo_usd)
VALUES (1, '11111111000111', 'a5270fbbf44f4f99a0e5c675a28dbbd7', 'email_devolvido', '2026-12-04T10:30:05-03:00',
        '2026-12-04T10:33:00-03:00', '[{"passo": "site", "url": "https://exemplopolis.mg.gov.br/contato", "achou": 2}]', 2, 0.004);
```

### `post_instagram`

**O que guarda:** uma linha por post agendado ou publicado no Instagram das nossas contas, no aquecimento da tarefa 3.9.

- **Chave:** `id` (PK). FK: `conta_id` aponta para `conta_envio.id`.
- **Por que não é `mensagem`:** o post não tem porta nem pessoa de destino.
- **Escreve e lê:** o job `aquece` (3.9 na venda, 8.1 no partido).
- **O resto do aquecimento** mora em `interacao_instagram` (o que seguimos, curtimos, comentamos, os comentários recebidos e as nossas respostas) e em `seguidores_dia` (a curva). `curtidas` e `comentarios` daqui são só a contagem da última leitura do post.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número do post | `1` | dado pelo Postgres |
| `conta_id` | INTEGER | A conta que publica (FK) | `2` | obrigatório |
| `imagem` | TEXT | O caminho do PNG de 1080 por 1350 | `telas/atendimento_01.png` | obrigatório |
| `legenda` | TEXT | O texto do post | `Quanto tempo o cidadão espera para ser atendido?` | texto |
| `hashtags` | TEXT | JSON com a lista de hashtags | `["#gestaopublica", "#prefeitura"]` | JSON |
| `agendado_para` | TEXT | Quando deve sair | `2026-11-18T10:00:00-03:00` | data e hora |
| `publicado_em` | TEXT | Quando saiu | `2026-11-18T10:00:40-03:00` | data e hora ou nulo |
| `url` | TEXT | O link do post publicado | `https://www.instagram.com/p/EXEMPLO1/` | URL ou nulo |
| `curtidas` | INTEGER | Curtidas na última leitura | `14` | 0 ou mais |
| `comentarios` | INTEGER | Comentários na última leitura | `2` | 0 ou mais |

```sql
INSERT INTO post_instagram (id, conta_id, imagem, legenda, hashtags, agendado_para, publicado_em, url, curtidas, comentarios)
VALUES (1, 2, 'telas/atendimento_01.png', 'Quanto tempo o cidadão espera para ser atendido?', '["#gestaopublica", "#prefeitura"]',
        '2026-11-18T10:00:00-03:00', '2026-11-18T10:00:40-03:00', 'https://www.instagram.com/p/EXEMPLO1/', 14, 2);
```

### `meta`

**O que guarda:** os valores soltos do banco, em pares chave e valor: a instância dona, a data de início do calendário e as marcas de leitura dos coletores.

- **Chave:** `chave` (PK). Criada pelo `contato/db.py` antes da migração.
- **As fontes que gravam marca hoje** são `pncp`, `dom_amm`, `imap` e `sapl`. Uma fonte nova usa o mesmo formato, `<fonte>.ultima_data`.
- **As chaves que existem:** `instancia` (`venda` ou `partido`, a guarda de instância lê), `criado_em`, `criado_por`, `calendario.inicio_onda_1` (a segunda-feira da onda 1, que a visão `calendario_cidade` lê, gravada pela migração com `2026-11-30` e trocada com `INSERT OR REPLACE` quando ele mudar a data), `<fonte>.ultima_data` e `<fonte>.ultima_pagina` (onde cada coletor parou, como `pncp.ultima_data`), `gargalo.avisado_em` (a última semana em que o guarda avisou do gargalo) e `<leitor>.tentativa.<cnpj>` (a fila dos leitores de pessoa, abaixo).
- **A fila dos leitores de pessoa:** quando o `pncp_assinatura` ou o `portal_prefeitura` tenta uma prefeitura e não acha pessoa, ele grava `<leitor>.tentativa.<cnpj>` com o dia e o motivo (`2026-11-18 sem_edital`, `2026-11-18 dns`). A rodada seguinte tenta primeiro as prefeituras sem essa marca, na ordem do CNPJ, e só depois as que têm, da tentativa mais antiga para a mais nova (`comum.fila`). Quando uma tentativa posterior dá pessoa, o motivo vira `ok` e a prefeitura sai do fim da fila. A linha é trocada e nunca apagada, porque o usuário da carga na nuvem não apaga linha. O site que bloqueia o leitor do portal tem outra marca, `portal_prefeitura.bloqueado.<cnpj>`, e fica fora da fila.
- **Escreve:** `contato/db.py` (as três primeiras, no primeiro acesso), o `calendario.py` (7.3), os coletores e o `guarda_venda` (7.2).
- **Lê:** `contato/guarda.py` (a dona do banco) e as visões `heartbeat` e `calendario_cidade`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `chave` | TEXT | O nome do valor | `calendario.inicio_onda_1` | as chaves listadas acima |
| `valor` | TEXT | O valor, sempre como texto | `2026-11-30` | obrigatório |

```sql
INSERT INTO meta (chave, valor) VALUES ('calendario.inicio_onda_1', '2026-11-30') ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor;
INSERT INTO meta (chave, valor) VALUES ('pncp.ultima_data', '2026-11-29');
```

### `schema_version`

**O que guarda:** uma linha por migração aplicada no banco, para o `db.py` saber o que falta aplicar.

- **Chave:** `versao` (PK). Criada pelo `contato/db.py` antes da migração.
- **Regra:** um banco com versão acima do número de migrações do código é recusado. É o caso de um banco do esquema antigo (versão 2), e o runbook diz como trocá-lo.
- **Escreve e lê:** só `contato/db.py`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `versao` | INTEGER | O número da migração | `1` | 1, 2, 3, 4, sem salto |
| `nome` | TEXT | O nome do arquivo sem número | `init` | obrigatório |
| `aplicada_em` | TEXT | Quando foi aplicada | `2026-10-23T16:00:00-03:00` | data e hora, obrigatório |
| `pacote` | TEXT | A versão do pacote que aplicou | `0.1.0` | texto |

```sql
SELECT versao, nome, aplicada_em, pacote FROM schema_version;
```

### `interacao_instagram`

**O que guarda:** uma linha por interação do aquecimento do Instagram: cada conta que seguimos ou deixamos de seguir, cada curtida e comentário que fizemos em post de outra conta, cada comentário que chegou num post nosso e a nossa resposta a ele.

- **Por que uma tabela de eventos:** as cinco listas da 3.9 (seguidas com data, curtidas, comentários nossos, comentários recebidos, respostas) têm a mesma forma (conta, outra conta, post, texto, hora), e uma tabela com `tipo` guarda as cinco sem cinco tabelas.
- **Chave:** `id` (PK). FKs: `conta_id` aponta para `conta_envio.id`, `post_id` para `post_instagram.id`, `pai_id` para a própria tabela (`interacao_instagram.id`), `run_id` para `runs.run_id`.
- **As regras que dependem dela:** "nunca deixa de seguir antes de 30 dias" lê a data do último `seguiu` daquele perfil (`instagram.pode_deixar_de_seguir`). "Responde em até 24 horas" lê o `comentario_recebido` sem `respondeu` filho (consulta 17). "De 10 a 20 curtidas e 1 comentário por dia" conta `curtiu` e `comentou` do dia.
- **Uma resposta por comentário:** o `respondeu` aponta para o comentário recebido em `pai_id`, e um índice único impede responder duas vezes. `referencia` (o id do comentário na plataforma) impede ler o mesmo comentário duas vezes.
- **Quem pediu para sair também vale aqui:** `instagram.registrar_interacao` confere em `nao_contatar` a chave do perfil e, quando o perfil é a porta de uma pessoa, todas as chaves dela (o hash da pessoa e os outros endereços) antes de `seguiu`, `curtiu`, `comentou` e `respondeu`, nos dois bancos.
- **As regras do aquecimento que o registro aplica** (erro `InteracaoRecusada`): a conta precisa ser de Instagram e não estar aposentada. Seguir de novo quem já seguimos é recusado, e por isso a contagem de seguidas não repete. Deixar de seguir só depois de 30 dias do último `seguiu`, e nunca um perfil que não seguimos. O `respondeu` aponta para um `comentario_recebido` da mesma conta. O banco recusa a mesma curtida no mesmo post duas vezes (índice único `idx_interacao_uma_curtida`) e a curtida ou o comentário sem `post_url`.
- **Apagar o perfil apaga o rastro:** quando a porta de Instagram é apagada (sozinha ou com a pessoa), o gatilho `porta_apaga_resposta_solta` apaga as linhas daqui com aquele `perfil`, e o `pai_id` leva as respostas em cascata.
- **Escreve:** o job `aquece` (3.9 na venda, 8.1 no partido), pelos modos `segue`, `interage` e `responde`.
- **Lê:** o próprio `aquece` e a medida do aceite da 3.9 (100 contas seguidas na primeira semana).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Número da interação | `1` | dado pelo Postgres |
| `conta_id` | INTEGER | A nossa conta (FK) | `2` | obrigatório |
| `tipo` | TEXT | O que aconteceu | `seguiu` | `seguiu`, `deixou_de_seguir`, `curtiu`, `comentou`, `comentario_recebido`, `respondeu` |
| `perfil` | TEXT | A outra conta, em minúsculas e sem @ | `prefeituraexemplopolis` | obrigatório |
| `post_id` | INTEGER | O nosso post, no comentário recebido e na resposta (FK) | `1` | nulo nos outros tipos |
| `post_url` | TEXT | O post da outra conta, na curtida e no nosso comentário | `https://www.instagram.com/p/EXEMPLO2/` | URL, obrigatória no `curtiu` e no `comentou`, nula nos outros |
| `texto` | TEXT | O comentário, nosso ou recebido | `Funciona para câmara também?` | texto ou nulo |
| `pai_id` | INTEGER | No `respondeu`: o comentário recebido que esta linha responde (FK para a própria tabela) | `3` | obrigatório no `respondeu`, nulo nos outros |
| `referencia` | TEXT | O id do comentário na plataforma | `17900000000000001` | único por conta, ou nulo |
| `run_id` | TEXT | A rodada do `aquece` que fez (FK) | `74af17772fc5474e933d34fead7e07ec` | nulo em ação manual |
| `em` | TEXT | Quando aconteceu | `2026-11-16T16:04:00-03:00` | data e hora, obrigatório |

```sql
INSERT INTO interacao_instagram (id, conta_id, tipo, perfil, post_id, post_url, texto, pai_id, referencia, run_id, em)
VALUES (1, 2, 'seguiu', 'prefeituraexemplopolis', NULL, NULL, NULL, NULL, NULL, NULL, '2026-11-16T16:04:00-03:00');
INSERT INTO interacao_instagram (id, conta_id, tipo, perfil, post_url, em)
VALUES (2, 2, 'curtiu', 'prefeituraexemplopolis', 'https://www.instagram.com/p/EXEMPLO2/', '2026-11-17T11:02:00-03:00');
INSERT INTO interacao_instagram (id, conta_id, tipo, perfil, post_id, texto, referencia, em)
VALUES (3, 2, 'comentario_recebido', 'joao.exemplo', 1, 'Funciona para câmara também?', '17900000000000001', '2026-11-18T12:30:00-03:00');
INSERT INTO interacao_instagram (id, conta_id, tipo, perfil, post_id, texto, pai_id, em)
VALUES (4, 2, 'respondeu', 'joao.exemplo', 1, 'Funciona, a câmara tem o atendimento próprio.', 3, '2026-11-18T14:00:00-03:00');
```

### `seguidores_dia`

**O que guarda:** uma leitura por conta e por dia do perfil das nossas contas no Instagram: seguidores, seguindo e posts. É a curva de crescimento que o aceite da 3.9 pede.

- **Por que uma tabela e não uma coluna:** a 3.9 pedia `conta_envio.seguidores_dia`, mas uma coluna guarda só o número de hoje, e a curva precisa de um número por dia.
- **Chave:** `conta_id` mais `dia` (PK). Ler de novo no mesmo dia troca a linha (`instagram.gravar_seguidores`). FK: `conta_id` aponta para `conta_envio.id`.
- **Escreve:** o `aquece` (3.9), uma vez por dia. **Lê:** a consulta 16 e o aceite da 3.9.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `conta_id` | INTEGER | A nossa conta (FK) | `2` | obrigatório |
| `dia` | TEXT | O dia da leitura, no fuso de Brasília | `2026-11-18` | data `AAAA-MM-DD` válida, obrigatório (o banco recusa `23/10/2026`) |
| `seguidores` | INTEGER | Quantos seguem a conta | `37` | 0 ou mais |
| `seguindo` | INTEGER | Quantas contas ela segue | `60` | 0 ou mais, ou nulo |
| `posts` | INTEGER | Quantos posts ela tem | `2` | 0 ou mais, ou nulo |
| `lido_em` | TEXT | A hora da leitura | `2026-11-18T16:30:00-03:00` | data e hora, obrigatório |

```sql
INSERT INTO seguidores_dia (conta_id, dia, seguidores, seguindo, posts, lido_em)
VALUES (2, '2026-11-17', 31, 40, 1, '2026-11-17T16:30:00-03:00');
INSERT INTO seguidores_dia (conta_id, dia, seguidores, seguindo, posts, lido_em)
VALUES (2, '2026-11-18', 37, 60, 2, '2026-11-18T16:30:00-03:00');
```

### `publicacao`

A tabela antiga `compra` (migração 0003), que guardou as compras do PNCP de 16/11 a 10/12/2026, foi apagada pela migração 0011. As mesmas compras ficam aqui, com a etapa `compra`, e a 0011 só apaga quando toda compra da tabela antiga está nesta tabela.

**O que guarda:** uma linha por compra, contrato ou ata de registro de preços (o contrato que fixa preço para compras futuras), de qualquer fonte e de qualquer assunto. Nasceu na migração 0006, em 08/12/2026, e o laço do PNCP grava nela cada compra por dispensa que lê, em paralelo com a tabela `compra`, quando a chave `CARGA_GRAVA_PUBLICACAO` da função está ligada.

- **Chave:** o par `fonte` e `chave_origem` (PK). Só o PNCP tem número de controle, e cada fonte nova entra com a chave dela. Ler a mesma publicação de novo troca os campos pelos novos e o `atualizado_em`, e o `lido_em` fica o da primeira leitura (`contato/publicacao.py`, `gravar`).
- **A etapa:** `compra` é a compra aberta ou encerrada, `contrato` é o contrato assinado e `ata` é a ata de registro de preços. Em 08/12/2026 só existe leitor de `compra`.
- **Colunas que nascem vazias na compra do PNCP:** `fornecedor_cnpj`, `fornecedor`, `assinada_em`, `vigencia_inicio`, `vigencia_fim`, `permite_adesao` e `documento_url`, porque a lista de compras do PNCP não traz esses campos. O leitor da lista de contratos (migração 0007, 08/12/2026) enche as de fornecedor, de assinatura e de vigência, e também `chave_compra`, `link_fonte` e `tipo`. O leitor da lista de atas ainda não existe.
- **Sem chave estrangeira, de propósito:** como na `compra`, a ligação com `orgao` e `municipio` é por valor, com `LEFT JOIN`.
- **Escreve:** o laço do PNCP, pela operação `publicacoes.gravar` da Lambda banco (`contato/lambdas/banco.py`). **Lê:** a contagem do registro de leitura (`contato/publicacao.py`, `contar_do_dia`).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | De onde a linha veio | `pncp` | obrigatório, em letras minúsculas, números e sublinhado |
| `chave_origem` | TEXT | A chave da publicação dentro da fonte (no PNCP, o número de controle) | `11111111000111-1-000123/2026` | obrigatório, único junto com a `fonte` |
| `etapa` | TEXT | O que a linha é | `compra` | `compra`, `contrato` ou `ata` |
| `cnpj_orgao` | TEXT | O CNPJ do órgão, como a fonte escreveu | `11111111000111` | texto, ou nulo |
| `orgao` | TEXT | O nome do órgão na fonte | `MUNICIPIO DE EXEMPLOPOLIS` | texto, ou nulo |
| `esfera` | TEXT | A esfera do órgão, como a fonte escreveu | `M` | no PNCP, `F` federal, `E` estadual, `M` municipal, `D` distrital ou `N` não se aplica, ou nulo |
| `poder` | TEXT | O poder do órgão, como a fonte escreveu | `E` | no PNCP, `E` executivo, `L` legislativo, `J` judiciário ou `N` não se aplica, ou nulo |
| `unidade_codigo` | TEXT | O código da unidade do órgão que publicou | `1` | texto, ou nulo |
| `unidade` | TEXT | O nome da unidade do órgão que publicou | `Prefeitura Municipal` | texto, ou nulo |
| `uf` | TEXT | A UF da unidade que publicou | `MG` | texto, ou nulo |
| `ibge` | TEXT | O código IBGE da cidade da unidade que publicou | `3106200` | texto, ou nulo |
| `municipio` | TEXT | O nome da cidade da unidade que publicou | `Exemplópolis` | texto, ou nulo |
| `processo` | TEXT | O número do processo no órgão | `45/2026` | texto, ou nulo |
| `modalidade` | INTEGER | O código da modalidade na fonte | `8` | no PNCP `8` é dispensa, ou nulo |
| `modalidade_nome` | TEXT | O nome da modalidade, como a fonte escreveu | `Dispensa` | texto, ou nulo |
| `modo_disputa` | TEXT | O modo de disputa, como a fonte escreveu | `Dispensa Com Disputa` | texto, ou nulo |
| `amparo_legal` | TEXT | A base legal da contratação, como a fonte escreveu | `Lei 14.133/2021, Art. 75, II` | texto, ou nulo |
| `registro_preco` | INTEGER | Se a contratação é registro de preços | `0` | `1` sim, `0` não, ou nulo |
| `permite_adesao` | INTEGER | Se outro órgão pode aderir à ata | `1` | `1` sim, `0` não, e nulo quando a fonte não diz |
| `objeto` | TEXT | O que o órgão contrata | `Contratação de sistema de atendimento ao cidadão` | texto, ou nulo |
| `valor_estimado` | DOUBLE PRECISION | O valor total estimado, em reais | `48000.0` | número de zero para cima, ou nulo |
| `valor_final` | DOUBLE PRECISION | O valor fechado, em reais: o homologado da compra, o do contrato ou o da ata | `41000.5` | número de zero para cima, ou nulo |
| `fornecedor_cnpj` | TEXT | O CNPJ de quem foi contratado | `22222222000122` | os 14 caracteres do CNPJ, ou nulo |
| `fornecedor` | TEXT | O nome de quem foi contratado | `EMPRESA EXEMPLO LTDA` | texto, só junto com o `fornecedor_cnpj`, ou nulo |
| `assinada_em` | TEXT | A data da assinatura do contrato ou da ata | `2026-12-15` | data, ou nulo |
| `vigencia_inicio` | TEXT | O primeiro dia da vigência | `2026-12-15` | data, ou nulo |
| `vigencia_fim` | TEXT | O último dia da vigência | `2027-12-14` | data, ou nulo |
| `situacao` | TEXT | A situação, como a fonte escreveu | `Divulgada no PNCP` | texto, ou nulo |
| `cancelada` | INTEGER | Se a fonte diz que a publicação foi revogada ou anulada | `0` | `1` sim, `0` não, obrigatório |
| `publicada_em` | TEXT | Quando a publicação entrou na fonte | `2026-12-08T10:12:31-03:00` | data e hora, ou nulo |
| `abre_em` | TEXT | Quando a compra começa a aceitar proposta | `2026-12-09T08:00:00-03:00` | data e hora, ou nulo |
| `encerra_em` | TEXT | Quando a compra para de aceitar proposta | `2026-12-12T08:00:00-03:00` | data e hora, ou nulo |
| `plataforma` | TEXT | O sistema que publicou a contratação na fonte | `Sistema de Compras Exemplo` | texto, ou nulo |
| `link_origem` | TEXT | O endereço da publicação no sistema onde o órgão publicou | `https://exemplopolis.mg.gov.br/compras/123` | texto, ou nulo |
| `documento_url` | TEXT | O endereço do PDF do edital, do contrato ou da ata, sem baixar o arquivo | `https://exemplopolis.mg.gov.br/compras/123/edital.pdf` | texto, ou nulo |
| `lido_em` | TEXT | A primeira gravação | `2026-12-08T10:15:04-03:00` | data e hora, obrigatório |
| `atualizado_em` | TEXT | A última gravação | `2026-12-08T10:15:04-03:00` | data e hora, obrigatório |
| `chave_compra` | TEXT | A chave, na mesma fonte, da compra que deu origem ao contrato ou à ata (migração 0007). Ela casa com a `chave_origem` da linha da compra | `12345678000199-1-000123/2026` | texto não vazio, ou nulo |
| `link_fonte` | TEXT | O endereço da publicação na própria fonte (migração 0007). No PNCP é a página do contrato no Portal | `https://pncp.gov.br/app/contratos/12345678000199/2026/45` | texto, ou nulo |
| `tipo` | TEXT | O tipo do instrumento como a fonte escreveu (migração 0007). No PNCP ele separa o contrato do empenho | `Contrato (termo inicial)` | texto, ou nulo |

```sql
INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, esfera, poder, unidade_codigo, unidade, uf, ibge,
                        municipio, processo, modalidade, modalidade_nome, modo_disputa, amparo_legal, registro_preco,
                        objeto, valor_estimado, situacao, cancelada, publicada_em, abre_em, encerra_em, plataforma,
                        link_origem, lido_em, atualizado_em)
VALUES ('pncp', '11111111000111-1-000123/2026', 'compra', '11111111000111', 'MUNICIPIO DE EXEMPLOPOLIS', 'M', 'E', '1',
        'Prefeitura Municipal', 'MG', '3106200', 'Exemplópolis', '45/2026', 8, 'Dispensa', 'Dispensa Com Disputa',
        'Lei 14.133/2021, Art. 75, II', 0, 'Contratação de sistema de atendimento ao cidadão', 48000.0,
        'Divulgada no PNCP', 0, '2026-12-08T10:12:31-03:00', '2026-12-09T08:00:00-03:00', '2026-12-12T08:00:00-03:00',
        'Sistema de Compras Exemplo', 'https://exemplopolis.mg.gov.br/compras/123', '2026-12-08T10:15:04-03:00',
        '2026-12-08T10:15:04-03:00');
```

### `progresso_da_leitura_por_data_e_fonte`

**O nome:** até 11/12/2026 a tabela se chamava `leitura_fonte`. O nome novo é escolha do Ramon, de 09/12/2026, e entrou na migração 0012. O nome antigo continua respondendo como visão (seção 4).

**O que guarda:** o registro de leitura. Cada linha é uma fonte, uma lista e um pedaço lido, com quantas publicações a fonte disse ter naquele pedaço, quantas o banco tinha na tabela `publicacao` na hora da leitura e quando a leitura aconteceu. No PNCP o pedaço é um dia da lista de compras de uma modalidade. Nasceu na migração 0006, em 08/12/2026.

- **Chave:** `fonte`, `lista` e `pedaco` (PK). Registrar o mesmo pedaço de novo troca os totais e o `lido_em`, e o `primeira_leitura_em` fica (`contato/publicacao.py`, `gravar_leituras`).
- **Quem conta:** o laço manda o `total_fonte`, e o banco conta o `total_gravado` na hora de gravar a linha, pelas publicações da mesma fonte, etapa e modalidade com `publicada_em` naquele dia. A compra que a migração 0010 copiou da tabela `compra` fica fora da conta enquanto nenhum leitor a regrava (ela está sem `situacao`, `modalidade_nome`, `esfera` e `poder`), porque com ela na conta o dia copiado parecia inteiro e a conferência do laço não o relia.
- **Para que serve:** o laço lê as linhas dos últimos 30 dias e relê do PNCP o dia sem linha ou com menos de 98% do total no banco (`carga_mapa/laco.py`, `reler_incompletos`).
- **Escreve:** o laço do PNCP, pela operação `leituras.gravar` da Lambda banco. **Lê:** o laço do PNCP, pela operação `leituras.ler`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | A fonte lida, com o mesmo nome da coluna `fonte` de `publicacao` | `pncp` | obrigatório |
| `lista` | TEXT | A lista lida dentro da fonte (no PNCP, a etapa e a modalidade) | `compra/8` | obrigatório |
| `pedaco` | TEXT | O pedaço lido da lista, que é o dia na fonte lida por data | `2026-12-08` | obrigatório, único junto com `fonte` e `lista` |
| `etapa` | TEXT | A etapa das publicações que a lista traz | `compra` | `compra`, `contrato` ou `ata` |
| `modalidade` | INTEGER | A modalidade da lista | `8` | número, e nulo quando a lista não separa por modalidade |
| `dia` | TEXT | O dia do pedaço | `2026-12-08` | data, e nulo na fonte lida cidade por cidade |
| `total_fonte` | INTEGER | Quantas publicações a fonte disse ter no pedaço | `2787` | zero para cima, e nulo quando a fonte não diz |
| `total_gravado` | INTEGER | Quantas o banco tinha em `publicacao` na hora da leitura, sem a compra copiada da tabela antiga que nenhum leitor regravou | `2787` | zero para cima, obrigatório |
| `primeira_leitura_em` | TEXT | A primeira vez que o pedaço entrou no registro | `2026-12-08T00:15:04-03:00` | data e hora, obrigatório |
| `lido_em` | TEXT | A leitura mais recente do pedaço | `2026-12-11T10:15:04-03:00` | data e hora, obrigatório |

```sql
INSERT INTO progresso_da_leitura_por_data_e_fonte (fonte, lista, pedaco, etapa, modalidade, dia, total_fonte, total_gravado,
                           primeira_leitura_em, lido_em)
VALUES ('pncp', 'compra/8', '2026-12-08', 'compra', 8, '2026-12-08', 2787, 2787,
        '2026-12-08T00:15:04-03:00', '2026-12-11T10:15:04-03:00');
```

### `contrato_potencial`

**O nome:** até 11/12/2026 a tabela se chamava `publicacao_produto`. O nome novo é escolha do Ramon, de 09/12/2026, e entrou na migração 0012. O nome antigo continua respondendo como visão (seção 4).

**O que guarda:** a marca de produto. Cada linha diz que o objeto de uma publicação cita um produto do catálogo (`instancias/produtos.toml`), com o termo de busca que casou e o tipo de evidência desse termo. A publicação que cita dois produtos tem duas linhas, e a que não cita nenhum não tem linha. Nasceu na migração 0008, em 08/12/2026.

- **Chave:** `fonte`, `chave_origem` e `produto` (PK). O par `fonte` e `chave_origem` aponta para a tabela `publicacao` (FK), e a marca some junto com a publicação apagada.
- **Quem calcula:** `contato/marca.py`, na função `casar`. Ela compara o objeto com os termos do catálogo sem acento, sem maiúscula e por palavra inteira. Só marca o termo com veredito `entra` ou `entra_com_condicao`. O termo com condição pede uma das palavras acompanhantes no objeto e nenhuma das que excluem.
- **Uma linha por produto:** quando dois termos do mesmo produto casam, fica o primeiro com evidência `especifico`, e sem ele o primeiro na ordem do catálogo.
- **A evidência:** é um campo do termo, e a marca copia. `especifico` é o produto contratado sozinho, `pacote` é o produto como módulo de um sistema maior, `sem_ia` é a versão comum sem inteligência artificial e `servico_de_gente` é o serviço feito por pessoas. A marca não tira órgão de lista nenhuma: a evidência só fica registrada, para a ordem de prioridade usar depois.
- **Escreve:** a gravação da publicação (`contato/publicacao.py`, `gravar_com_marca`), pela operação `publicacoes.gravar` da Lambda banco, na mesma transação e num ponto de retorno próprio: a marca que falha é desfeita sozinha, a publicação é gravada assim mesmo e o erro volta em `erro_marca`. Com a chave `CARGA_GRAVA_MARCA` do laço desligada, a publicação entra sem marca. Gravar a publicação de novo troca o termo, a evidência e a hora da marca. A marca que deixou de casar, e a que faltou, só mudam no recálculo (`contato/marca.py`, `recalcular`), que passa pelas publicações em lotes, apaga as marcas de cada lote e grava as de agora a partir do `objeto` guardado, com o usuário dono do banco (operação `recalcular_marcas` de `contato/lambdas/migracao.py`). **Lê:** nenhum programa ainda.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | A fonte da publicação marcada | `pncp` | obrigatório, o mesmo valor da linha de `publicacao` |
| `chave_origem` | TEXT | A chave da publicação marcada dentro da fonte | `11111111000111-2-000045/2026` | obrigatório, e junto com a `fonte` é uma linha de `publicacao` |
| `produto` | TEXT | O identificador do produto no catálogo | `ouvidoria` | obrigatório, em letras minúsculas, números e sublinhado, com 2 caracteres ou mais |
| `termo` | TEXT | O termo que casou com o objeto, como está escrito no catálogo | `ouvidoria` | obrigatório, texto não vazio |
| `evidencia` | TEXT | O tipo de evidência do termo que casou | `especifico` | `especifico`, `pacote`, `sem_ia` ou `servico_de_gente`. A lista fechada fica em `contato/marca.py`, e o banco confere só a grafia |
| `marcada_em` | TEXT | Quando a marca foi gravada ou recalculada | `2026-12-08T15:40:00-03:00` | data e hora, obrigatório |

```sql
INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, objeto, fornecedor_cnpj, fornecedor, assinada_em,
                        vigencia_inicio, vigencia_fim, cancelada, lido_em, atualizado_em)
VALUES ('pncp', '11111111000111-2-000045/2026', 'contrato', '11111111000111', 'MUNICIPIO DE EXEMPLOPOLIS',
        'Licença de uso de software de ouvidoria', '22222222000122', 'EMPRESA EXEMPLO LTDA', '2026-12-15',
        '2026-12-15', '2027-12-14', 0, '2026-12-08T15:40:00-03:00', '2026-12-08T15:40:00-03:00');

INSERT INTO contrato_potencial (fonte, chave_origem, produto, termo, evidencia, marcada_em)
VALUES ('pncp', '11111111000111-2-000045/2026', 'ouvidoria', 'ouvidoria', 'especifico', '2026-12-08T15:40:00-03:00');
```

### `conferencia_de_prorrogacao`

**O que guarda:** o que a releitura de um contrato na fonte achou. Cada linha é um contrato marcado com produto que estava perto do fim da vigência, ou já vencido, e foi relido no Portal Nacional junto com os aditivos dele. A linha guarda o fim de vigência que a página do contrato mostrava, o fim mais distante entre os aditivos, quantos termos o contrato tem e se algum é rescisão. Ela existe porque o contrato prorrogado não volta à lista por data de publicação que o leitor lê, e sem ela a situação do órgão erraria para "contrato vencido". Nasceu na migração 0009, em 09/12/2026.

- **Chave:** `fonte` e `chave_origem` (PK), uma linha por contrato. O par aponta para a tabela `publicacao` (FK), e a conferência some junto com a publicação apagada.
- **A publicação não muda:** a linha de `publicacao` continua com a data que a lista trouxe, porque o leitor regrava a linha inteira a cada leitura e apagaria a data nova. Quem junta as duas é a consulta da situação (`contato/situacao.py`), que usa a data mais distante entre `publicacao.vigencia_fim` e as duas datas desta tabela.
- **Quem entra na fila:** o contrato marcado com produto, sem cancelamento e sem rescisão já lida, com o fim da vigência até 120 dias à frente ou já passado há no máximo 12 meses (`contato/prorrogacao.py`, `a_conferir`). O contrato conferido volta à fila 7 dias depois, enquanto continuar perto do fim.
- **Escreve:** a operação `prorrogacoes.gravar` da Lambda banco (`contato/prorrogacao.py`, `gravar`), chamada por `carga_mapa/prorrogacao.py`, que lê o Portal. A segunda conferência do mesmo contrato troca a primeira. **Lê:** as operações `situacao_do_orgao.consultar`, `situacao_do_orgao.contar` e `prorrogacoes.a_conferir`.
- **Índices da mesma migração:** a 0009 também criou na tabela `publicacao` o índice `idx_publicacao_fim_da_vigencia`, na coluna `vigencia_fim`, e o índice `idx_publicacao_etapa_tipo`, nas colunas `etapa` e `tipo`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | A fonte do contrato conferido | `pncp` | obrigatório, o mesmo valor da linha de `publicacao` |
| `chave_origem` | TEXT | A chave do contrato conferido dentro da fonte | `11111111000111-2-000046/2025` | obrigatório, e junto com a `fonte` é uma linha de `publicacao` |
| `conferida_em` | TEXT | Quando o contrato foi relido na fonte pela última vez | `2026-12-09T09:10:00-03:00` | data e hora, obrigatório |
| `fim_da_vigencia_no_contrato` | TEXT | O fim da vigência que a página do contrato mostrava na releitura | `2026-12-31` | data, ou vazio quando a fonte não respondeu com data |
| `fim_da_vigencia_nos_aditivos` | TEXT | O fim de vigência mais distante entre os aditivos do contrato | `2027-12-31` | data, ou vazio quando nenhum aditivo traz data |
| `aditivos` | INTEGER | Quantos termos a fonte listou para o contrato (aditivo, apostilamento e rescisão) | `1` | número inteiro de zero para cima, e zero quando não vem |
| `rescindido` | INTEGER | Se a fonte lista um termo de rescisão do contrato | `0` | `0` (não) ou `1` (sim) |

```sql
INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, objeto, assinada_em, vigencia_inicio, vigencia_fim,
                        cancelada, lido_em, atualizado_em)
VALUES ('pncp', '11111111000111-2-000046/2025', 'contrato', '11111111000111', 'MUNICIPIO DE EXEMPLOPOLIS',
        'Licença de uso de software de ouvidoria', '2025-12-31', '2026-01-01', '2026-12-31', 0,
        '2026-12-08T15:40:00-03:00', '2026-12-08T15:40:00-03:00');

INSERT INTO conferencia_de_prorrogacao (fonte, chave_origem, conferida_em, fim_da_vigencia_no_contrato,
                                        fim_da_vigencia_nos_aditivos, aditivos, rescindido)
VALUES ('pncp', '11111111000111-2-000046/2025', '2026-12-09T09:10:00-03:00', '2026-12-31', '2027-12-31', 1, 0);
```

## 4. As visões

Uma visão é uma consulta guardada com nome de tabela. Ela aparece no DBeaver na pasta "Views", responde a `SELECT` como uma tabela e não guarda dado: toda leitura recalcula das tabelas. Ninguém grava numa visão, com a exceção das duas visões de nome antigo (`publicacao_produto` e `leitura_fonte`), que repassam a gravação para a tabela de nome novo.

### `destino`

**O que mostra:** cada porta numa linha, com o dono resolvido, o órgão, a cidade e a UF. É a visão que poupa os JOINs de toda pergunta de "quem" e "onde".

- **Lê de:** `porta`, `pessoa`, `orgao` e `municipio`.
- **Quem usa:** `contato/nao_contatar.py` (para achar o endereço e a pessoa de uma porta) e as consultas 2, 3, 5, 11, 12 e 13.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `porta_id` | INTEGER | `porta.id` | `2` | |
| `canal` | TEXT | `porta.canal` | `email` | os de `porta` |
| `endereco` | TEXT | `porta.endereco` | `ana.exemplo@exemplopolis.mg.gov.br` | |
| `setor` | TEXT | `porta.setor` | `atendimento` | os de `porta` |
| `origem` | TEXT | `porta.origem` | `dom_amm` | |
| `ordem` | INTEGER | `porta.ordem` | `2` | |
| `porta_estado` | TEXT | `porta.estado` | `por_tentar` | os de `porta` |
| `pessoa_id` | INTEGER | A pessoa dona, nula na porta de equipe | `1` | |
| `pessoa_nome` | TEXT | `pessoa.nome` | `Ana Exemplo` | |
| `cargo` | TEXT | `pessoa.cargo` | `Secretária Municipal de Administração` | |
| `papel_publico` | TEXT | `pessoa.papel_publico` | `secretario` | os de `pessoa` |
| `cargo_ate` | TEXT | `pessoa.cargo_ate`. Preenchida quer dizer que a pessoa saiu do cargo | `2026-09-30` | data ou nulo |
| `cnpj_orgao` | TEXT | O órgão da porta: o dono, ou o órgão da pessoa dona | `11111111000111` | |
| `orgao_razao` | TEXT | `orgao.razao` | `Prefeitura Municipal de Exemplópolis` | |
| `orgao_tipo` | TEXT | `orgao.tipo` | `prefeitura` | os de `orgao` |
| `ibge` | TEXT | A cidade: a do órgão, ou a da pessoa sem órgão | `3199901` | |
| `cidade` | TEXT | `municipio.nome` | `Exemplópolis` | |
| `uf` | TEXT | `municipio.uf`, ou `pessoa.uf` quando a pessoa não tem órgão nem cidade (o candidato da eleição geral de 2022) | `MG` | |

```sql
SELECT porta_id, canal, endereco, pessoa_nome, orgao_razao, cidade, uf FROM destino ORDER BY porta_id;
```

### `heartbeat`

**O que mostra:** o batimento de cada job: a última rodada boa, a última falha e quantas falhas seguidas desde a última boa (engenharia 3.7).

- **Lê de:** `runs` e `meta`.
- **Quem usa:** `contato/heartbeat.py` e o `guarda_venda` das 07:00 (4.5), que avisa falha dupla (`falhas_seguidas` 2 ou mais) e silêncio (job sem `ultima_ok` de ontem). O aceite da 4.5 passa apagando as linhas de ontem do job em `runs`.
- **Uma rodada que morreu no meio** fica `rodando` em `runs` e não conta como falha aqui. O guarda a acha por `estado = 'rodando'` com `inicio` antigo.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `job` | TEXT | O nome do job | `vazio` | |
| `instancia` | TEXT | A dona do banco, lida de `meta` | `venda` | `venda`, `partido` |
| `ultima_ok` | TEXT | O `fim` da última rodada `ok` | `2026-12-05T06:50:01-03:00` | nulo se nunca deu certo |
| `ultima_falha` | TEXT | O `fim` da última rodada `falhou` | `2026-12-04T06:50:02-03:00` | nulo se nunca falhou |
| `falhas_seguidas` | INTEGER | Rodadas `falhou` depois da última `ok` | `0` | 0 ou mais |

```sql
SELECT job, instancia, ultima_ok, ultima_falha, falhas_seguidas FROM heartbeat;
```

### `calendario_cidade`

**O que mostra:** para cada cidade com onda, a segunda-feira da semana de venda, o fim da janela de venda e a data em que o partido pode chegar aos vereadores dela (desenho A.6.1).

- **Lê de:** `municipio` (`nota` e `onda`) e `meta` (`calendario.inicio_onda_1`).
- **A segunda-feira:** a data de `calendario.inicio_onda_1` vira a segunda-feira daquela semana (`2026-12-01`, uma terça, dá `2026-11-30`). Sem a chave em `meta` a visão sai vazia, e por isso a migração grava `2026-11-30`, a data do roadmap.
- **A conta:** a semana de venda é a segunda da onda 1 mais 7 dias por onda. A janela vai até a sexta da oitava semana seguinte (60 dias depois da segunda). O partido libera 90 dias depois do fim da janela. Para a onda 1 de 30/11/2026: janela até 29/01/2027 e partido em 29/04/2027, as mesmas datas da tarefa 10.2.
- **Os dois bancos dão a mesma ordem** porque a `nota` e a `onda` saem da mesma função sobre os mesmos arquivos públicos, e nada passa da venda ao partido.
- **Quem usa:** o `fila` (6.0), o `visita_lista` (6.7) e o `quem_quando` (7.3).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `ibge` | TEXT | `municipio.ibge` | `3199901` | |
| `nome` | TEXT | `municipio.nome` | `Exemplópolis` | |
| `uf` | TEXT | `municipio.uf` | `MG` | |
| `nota` | REAL | `municipio.nota` | `8.7` | |
| `onda` | INTEGER | `municipio.onda` | `1` | |
| `semana_venda` | TEXT | A segunda-feira da semana de venda | `2026-11-30` | data |
| `fim_janela` | TEXT | O último dia da janela de venda | `2027-01-29` | data |
| `liberado_partido_em` | TEXT | Quando o partido pode chegar aos vereadores da cidade | `2027-04-29` | data |

```sql
SELECT ibge, nome, onda, semana_venda, fim_janela, liberado_partido_em FROM calendario_cidade ORDER BY onda, nota DESC;
```

### `gargalo`

**O que mostra:** quantos alvos (órgãos na venda, cidades no partido) pediram reunião ou visita em cada semana. Duas semanas seguidas acima de 10 escrevem a linha GARGALO (desenho A.5, tarefa 7.2). Um órgão que pediu reunião para dois produtos conta uma vez, porque a visita é uma.

- **Lê de:** `oportunidade` (`reuniao_pedida_em`).
- **Quem usa:** o `guarda_venda` (7.2). O teto (10) mora no código do guarda, e a última semana avisada mora em `meta` (`gargalo.avisado_em`).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `semana` | TEXT | A segunda-feira da semana | `2026-11-30` | data |
| `oportunidades_quentes` | INTEGER | Quantos órgãos ou cidades pediram reunião ou visita naquela semana, sem repetir o órgão | `1` | 0 ou mais |

```sql
SELECT semana, oportunidades_quentes FROM gargalo ORDER BY semana DESC;
```

### `publicacao_produto`

**O que mostra:** as mesmas linhas da tabela `contrato_potencial`, pelo nome que ela tinha até 11/12/2026. A visão nasceu na migração 0012, junto com a troca do nome, e sai numa migração seguinte.

- **Lê de:** `contrato_potencial`, coluna por coluna, sem filtro.
- **Grava em:** `contrato_potencial`. O Postgres repassa para a tabela o INSERT, o UPDATE e o DELETE feitos na visão.
- **Quem usa:** o pacote antigo da função do banco, no intervalo da publicação entre a migração e a troca do pacote, e o programa de fora do repositório que ainda lê pelo nome antigo. Código novo usa `contrato_potencial`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | `contrato_potencial.fonte` | `pncp` | os de `contrato_potencial` |
| `chave_origem` | TEXT | `contrato_potencial.chave_origem` | `11111111000111-2-000045/2026` | os de `contrato_potencial` |
| `produto` | TEXT | `contrato_potencial.produto` | `ouvidoria` | os de `contrato_potencial` |
| `termo` | TEXT | `contrato_potencial.termo` | `ouvidoria` | os de `contrato_potencial` |
| `evidencia` | TEXT | `contrato_potencial.evidencia` | `especifico` | os de `contrato_potencial` |
| `marcada_em` | TEXT | `contrato_potencial.marcada_em` | `2026-12-08T15:40:00-03:00` | os de `contrato_potencial` |

### `leitura_fonte`

**O que mostra:** as mesmas linhas da tabela `progresso_da_leitura_por_data_e_fonte`, pelo nome que ela tinha até 11/12/2026. A visão nasceu na migração 0012, junto com a troca do nome, e sai numa migração seguinte.

- **Lê de:** `progresso_da_leitura_por_data_e_fonte`, coluna por coluna, sem filtro.
- **Grava em:** `progresso_da_leitura_por_data_e_fonte`. O Postgres repassa para a tabela o INSERT, o UPDATE e o DELETE feitos na visão.
- **Quem usa:** o pacote antigo da função do banco, no intervalo da publicação entre a migração e a troca do pacote, e o programa de fora do repositório que ainda lê pelo nome antigo. Código novo usa `progresso_da_leitura_por_data_e_fonte`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | `progresso_da_leitura_por_data_e_fonte.fonte` | `pncp` | os de `progresso_da_leitura_por_data_e_fonte` |
| `lista` | TEXT | `progresso_da_leitura_por_data_e_fonte.lista` | `compra/8` | os de `progresso_da_leitura_por_data_e_fonte` |
| `pedaco` | TEXT | `progresso_da_leitura_por_data_e_fonte.pedaco` | `2026-12-08` | os de `progresso_da_leitura_por_data_e_fonte` |
| `etapa` | TEXT | `progresso_da_leitura_por_data_e_fonte.etapa` | `compra` | os de `progresso_da_leitura_por_data_e_fonte` |
| `modalidade` | INTEGER | `progresso_da_leitura_por_data_e_fonte.modalidade` | `8` | os de `progresso_da_leitura_por_data_e_fonte` |
| `dia` | TEXT | `progresso_da_leitura_por_data_e_fonte.dia` | `2026-12-08` | os de `progresso_da_leitura_por_data_e_fonte` |
| `total_fonte` | INTEGER | `progresso_da_leitura_por_data_e_fonte.total_fonte` | `2787` | os de `progresso_da_leitura_por_data_e_fonte` |
| `total_gravado` | INTEGER | `progresso_da_leitura_por_data_e_fonte.total_gravado` | `2787` | os de `progresso_da_leitura_por_data_e_fonte` |
| `primeira_leitura_em` | TEXT | `progresso_da_leitura_por_data_e_fonte.primeira_leitura_em` | `2026-12-08T10:15:00-03:00` | os de `progresso_da_leitura_por_data_e_fonte` |
| `lido_em` | TEXT | `progresso_da_leitura_por_data_e_fonte.lido_em` | `2026-12-08T10:45:00-03:00` | os de `progresso_da_leitura_por_data_e_fonte` |

## 5. Glossário

| Termo | O que quer dizer aqui |
|---|---|
| Instância | Cada um dos dois sistemas: `venda` (Bring Data) ou `partido` (DC-MG). Mesmo código, banco separado |
| Porta | Um jeito de chegar em alguém: um e-mail, um telefone, um perfil, um formulário. A palavra vem do desenho A.1 |
| Porta de equipe | Porta cujo dono é o órgão (atendimento, ouvidoria, licitação). Alguém responde no mesmo dia e transfere |
| Levantamento | O job da tarefa 3.6, que põe as portas de cada órgão na ordem do Permaneo |
| Permaneo | A busca de contatos feita à mão em 29/09 para a Permaneo, que virou a regra da ordem das portas e o job `varredura` |
| Varredura | A busca de contatos novos de um órgão, quando as portas acabam, o e-mail volta ou falta quem decide |
| Passo | O momento do roteiro: `primeira` mensagem, `cobranca_1`, `cobranca_2`, `resposta` |
| Onda | O grupo de 10 cidades da semana de venda. A onda 1 começa em 30/11/2026 |
| Gargalo | Mais de 10 oportunidades quentes por semana, duas semanas seguidas: o sinal de que falta gente |
| Chave de envio | O hash que impede a mesma mensagem duas vezes para o mesmo destino. No passo `resposta`, ele leva o número da resposta respondida (ficha de `mensagem`) |
| Hash | Uma impressão digital de um texto (sha256), que não deixa ler o texto de volta |
| PNCP | O Portal Nacional de Contratações Públicas, onde saem editais, dispensas e contratos |
| DOM da AMM | O diário oficial dos municípios mineiros, onde saem nomeações e exonerações |
| SAPL | O sistema das câmaras municipais, de onde saem vereadores e e-mails |
| Chave estrangeira (FK) | Uma coluna que aponta para a linha de outra tabela, conferida pelo banco |
| Visão (VIEW) | Uma consulta guardada com nome de tabela, que não guarda dado |
| CHECK | Uma regra do banco que recusa um valor fora da lista ou fora do formato, como a hora sem `-03:00` |
| SAAE | Serviço Autônomo de Água e Esgoto, a empresa de água da cidade, quando ela é do município (`orgao.tipo = 'saae'`) |
| RPPS | Regime Próprio de Previdência Social, o instituto que paga a aposentadoria dos servidores da cidade (`orgao.tipo = 'rpps'`) |
| Dispensa, adesão, pregão | Os caminhos de compra de `oportunidade.caminho`. Dispensa é a compra direta, sem licitação, de valor baixo (o roadmap usa o teto de R$ 65.492,11 por unidade gestora). Adesão é a prefeitura entrar numa ata de preços que outro órgão já fez. Pregão é a licitação em que as empresas disputam o preço |
| SGIP | O sistema do TSE de filiação partidária, de onde vem a lista de filiados da DC (desenho de 21/10, seção do partido) |
| LIA | Avaliação de legítimo interesse, o documento da LGPD que justifica guardar o nome de um agente público. `legitimo_interesse_LIA_v1` quer dizer a versão 1 desse documento |
| Playwright | O programa que abre um navegador e o controla por script. `perfil_navegador` é a pasta onde ele guarda o login de uma conta |
| Cache e lote (`runs`) | Cache é a parte fixa do pedido ao modelo, que ele relê por um preço menor. Lote é o pedido enviado em grupo, que sai mais barato e demora mais. As colunas `tokens_cache_*` e `lote` medem os dois |
| Nota (versão 1) | O número de 0 a 10 que ordena as cidades: `3 × porte + 3 × atividade + 4 × sem_chatbot`. A conta inteira, com o exemplo de Patrocínio, está na ficha de `municipio` |
| Produto | Um dos 13 produtos do catálogo `instancias/produtos.toml`. Na venda, a oportunidade é de um órgão e um produto |
| Fuso -03:00 | O fuso de Brasília, três horas atrás de Greenwich. Toda hora é gravada em `-03:00` (o banco recusa outro), e o hoje do SQL é `contato_hoje()` (seção 2, item 1) |
| PK (chave primária) | A coluna que identifica a linha, como `pessoa.id`. Duas linhas não têm a mesma |
| Índice único parcial | Um índice que proíbe repetição só nas linhas de um `WHERE`. `idx_pessoa_fonte` proíbe o mesmo `id_fonte` na mesma `fonte`, mas só quando `id_fonte` não é nulo |
| Gatilho (trigger) | Um comando que o banco roda sozinho quando uma linha muda. `porta_apaga_resposta_solta` roda depois de cada `DELETE` em `porta`. O banco tem 3 |
| Trava consultiva | O `pg_advisory_xact_lock` que `db.escrever` pede no começo de toda transação de escrita, para só um job da instância escrever por vez. Até 05/11/2026 esse papel era do WAL e do `BEGIN IMMEDIATE` do SQLite |
| SAVEPOINT | Dentro de outra transação, `db.escrever` abre um SAVEPOINT, que desfaz só a parte de dentro quando ela falha e deixa o COMMIT com a de fora |
| lock_timeout | Quanto um job espera a trava de outro antes de desistir: 30 segundos (`db.LOCK_TIMEOUT_MS`) |
| sha256 | A conta que gera o hash: 64 caracteres hexadecimais, sempre o mesmo para o mesmo texto. `printf '%s' 'x' \| shasum -a 256` faz a mesma conta no terminal |
| 0x1F | O caractere invisível que separa os pedaços da chave de envio e da chave da pessoa (`envio.SEPARADOR`). Ele não aparece em nome nem em e-mail, e por isso dois pedaços não se confundem |
| Idempotente | Que pode rodar duas vezes sem mudar o resultado. `nao_contatar.gravar` da mesma chave duas vezes deixa uma linha só |
| Aquecimento | Os 14 dias em que uma conta nova de Instagram posta, segue e curte antes da primeira mensagem (3.9). Mora em `post_instagram`, `interacao_instagram` e `seguidores_dia` |

## 6. As consultas

São as 15 perguntas da revisão (`docs/revisao_banco/02_lente_consultas.md`), mais a 4b e a 11b, escritas no esquema de hoje, e as 16 a 18 do conserto de 23/10 à tarde. Cada uma diz quantos JOINs pedia no esquema antigo e quantos pede agora. Todas rodam no DBeaver e no `psql` como estão. As que usam `contato_hoje()` respondem pelo dia de hoje no fuso de Brasília (a regra da seção 2, item 1).

**1. Quem respondeu esta semana, por qual canal, e de que órgão e cidade?** (antes 3 JOINs e a resposta sem mensagem sumia, agora 3 LEFT JOINs que não perdem linha)

```sql
SELECT r.recebida_em, COALESCE(d.canal, c.canal) AS canal, r.classe, d.pessoa_nome, d.cargo, d.orgao_razao, d.cidade
FROM resposta r
LEFT JOIN mensagem m ON m.id = r.mensagem_id
LEFT JOIN destino d ON d.porta_id = COALESCE(r.porta_id, m.porta_id)
LEFT JOIN conta_envio c ON c.id = r.conta_id
WHERE substr(r.recebida_em, 1, 10) >= date_trunc('week', contato_hoje())::date::text
ORDER BY r.recebida_em DESC;
```

A expressão `date_trunc('week', contato_hoje())::date` é a segunda-feira desta semana: `contato_hoje()` é a data de Brasília (seção 2), e o `date_trunc('week', ...)` do Postgres volta até a segunda-feira (ou fica nela, se já for segunda).

**2. Quantas cidades de Minas já têm um contato direto de secretário?** (antes 2 a 4 JOINs em duas tabelas que diziam a mesma coisa, agora nenhum)

```sql
SELECT COUNT(DISTINCT ibge) AS cidades
FROM destino
WHERE uf = 'MG' AND papel_publico = 'secretario' AND cargo_ate IS NULL
  AND canal IN ('email', 'whatsapp', 'telefone') AND porta_estado NOT IN ('falhou', 'desatualizada');
```

**3. Qual mensagem foi para quem, por qual endereço e quando?** (antes 3 JOINs sem saber a porta usada, agora 1)

```sql
SELECT COALESCE(m.enviada_em, m.criada_em) AS quando, m.passo, m.estado, d.canal, d.endereco,
       d.pessoa_nome, d.orgao_razao, d.cidade, m.texto
FROM mensagem m
JOIN destino d ON d.porta_id = m.porta_id
ORDER BY quando DESC;
```

**4. Quanto custou cada rodada, e cada job por dia?** (nenhum JOIN, antes e agora)

```sql
SELECT job, inicio, fim, estado, itens, modelo, custo_usd, tokens_entrada, tokens_saida, tokens_cache_lidos
FROM runs
ORDER BY id DESC;

SELECT job, substr(inicio, 1, 10) AS dia, COUNT(*) AS rodadas, SUM(itens) AS itens, ROUND(SUM(custo_usd)::numeric, 4) AS usd
FROM runs
GROUP BY job, dia
ORDER BY dia DESC, job;
```

**4b. Quanto custou buscar contato em cada órgão?** (antes sem ligação com a rodada, agora 1 JOIN para o nome)

```sql
SELECT v.cnpj_orgao, o.razao, COUNT(*) AS varreduras, SUM(v.achados) AS portas_achadas, ROUND(SUM(v.custo_usd)::numeric, 4) AS usd
FROM varredura v
JOIN orgao o ON o.cnpj = v.cnpj_orgao
GROUP BY v.cnpj_orgao, o.razao
ORDER BY usd DESC;
```

**5. Quais órgãos de Minas ainda não têm nenhuma porta viva?** (antes duas respostas possíveis, agora uma, e uma porta que falhou ou ficou desatualizada não conta)

```sql
SELECT o.cnpj, o.razao, o.tipo, mu.nome AS cidade
FROM orgao o
JOIN municipio mu ON mu.ibge = o.ibge
WHERE mu.uf = 'MG'
  AND NOT EXISTS (SELECT 1 FROM destino d WHERE d.cnpj_orgao = o.cnpj AND d.porta_estado NOT IN ('falhou', 'desatualizada'))
ORDER BY mu.nome, o.tipo;
```

**6. Como está o funil de mensagens por canal, passo e estado?** (antes nenhum JOIN, agora 1, porque o canal mora só na porta)

```sql
SELECT t.canal, m.passo, m.estado, COUNT(*) AS mensagens, SUM(m.conferida) AS conferidas
FROM mensagem m
JOIN porta t ON t.id = m.porta_id
GROUP BY t.canal, m.passo, m.estado
ORDER BY t.canal, m.passo;
```

**7. Quantas cada conta enviou hoje, contra o teto do dia?** (antes o mesmo número em dois lugares, agora um só)

```sql
SELECT c.id, c.canal, c.identificador, c.estado, c.teto_dia, COUNT(m.id) AS enviadas_hoje
FROM conta_envio c
LEFT JOIN mensagem m ON m.conta_id = c.id AND m.estado = 'enviada'
                    AND substr(m.enviada_em, 1, 10) = contato_hoje()::text
GROUP BY c.id
ORDER BY c.canal, c.id;
```

**8. Qual é a taxa de resposta por canal e por passo do roteiro?** (antes 1 JOIN, agora 2, e o e-mail devolvido e o aviso de número sem WhatsApp não contam como resposta, porque nenhum dos dois foi escrito por uma pessoa)

```sql
SELECT t.canal, m.passo,
       COUNT(DISTINCT m.id) AS entregues,
       COUNT(DISTINCT r.mensagem_id) AS com_resposta,
       ROUND(100.0 * COUNT(DISTINCT r.mensagem_id) / COUNT(DISTINCT m.id), 1) AS pct
FROM mensagem m
JOIN porta t ON t.id = m.porta_id
LEFT JOIN resposta r ON r.mensagem_id = m.id AND COALESCE(r.classe, '') NOT IN ('devolvido', 'sem_whatsapp')
WHERE m.estado = 'enviada' AND m.passo <> 'resposta'
  AND NOT EXISTS (SELECT 1 FROM resposta d WHERE d.mensagem_id = m.id AND d.classe IN ('devolvido', 'sem_whatsapp'))
GROUP BY t.canal, m.passo;
```

**A definição que vale:** a taxa é sobre as mensagens **entregues**, que são as `enviada` sem aviso de devolução nem de número sem WhatsApp. A mensagem que voltou não chegou em ninguém e sai do denominador. Com 3 enviadas, 1 devolvida e 1 respondida, são 2 entregues e a taxa é 1 de 2, 50%. Nos extremos, 0% é nenhuma entregue respondida e 100% é toda entregue respondida. A resposta casa com a última mensagem da conversa. Uma resposta à cobrança conta para a cobrança, e por isso a taxa por passo é uma aproximação.

**9. Quem pediu para sair, e algum pedido de "sair" ficou sem hash?** (antes quatro lugares e quatro blocos, agora uma tabela e uma conferência)

```sql
SELECT tipo, canal, motivo, origem, em FROM nao_contatar ORDER BY em DESC;

SELECT r.id, r.recebida_em, d.endereco, d.pessoa_nome
FROM resposta r
LEFT JOIN mensagem m ON m.id = r.mensagem_id
LEFT JOIN destino d ON d.porta_id = COALESCE(r.porta_id, m.porta_id)
WHERE r.classe = 'sair' AND r.tratada_em IS NULL;
```

A primeira lista os pedidos. A segunda deve voltar vazia: ela mostra o "sair" que o caixa ainda não tratou. O SQL não calcula o hash do endereço, e por isso não vê o "sair" já tratado que ficou sem hash. Essa conferência é o comando `conferir` logo abaixo (`nao_contatar.sair_sem_hash`), que sai com 1 e lista as respostas quando acha uma.

**O comando pronto para você.** O hash da chave é calculado em Python, e por isso a pergunta "este e-mail ou esta pessoa pediu para sair?" tem um comando em Python, que normaliza o endereço, calcula o hash e procura, abrindo o banco só para leitura. Roda da pasta do repositório (`/Users/ramonmoreira/Desktop/bring_data/contato`):

```bash
python3 -m contato.nao_contatar venda listar
python3 -m contato.nao_contatar venda procurar fulano@exemplo.com.br
python3 -m contato.nao_contatar venda procurar "+55 31 99999-0000" --canal whatsapp
python3 -m contato.nao_contatar partido pessoa "José da Silva" 3106200
python3 -m contato.nao_contatar venda conferir
```

Ele responde `BLOQUEADO desde <data>: <motivo>` ou `nao esta em nao_contatar`. **O código de saída segue o `grep`, e o 0 quer dizer BLOQUEADO, não envie.** O 1 quer dizer que o endereço ou a pessoa não estão na tabela, e o 2 é uso errado (o `--canal` só aceita os canais de `porta`). Um script que testa só o `$?` precisa parar no 0. O número é reconhecido sozinho, sem o `--canal`: `procurar "+55 31 99999-0000"` acha o mesmo hash que o WhatsApp. O `conferir` sai com 0 quando todo "sair" tem hash e com 1 quando falta algum. O `listar` mostra a data, o tipo, o canal, o motivo e a origem de cada pedido, sem nenhum endereço, porque o banco não guarda o endereço.

Sem o pacote, o hash também sai no terminal e entra na consulta:

```bash
printf '%s' 'fulano@exemplo.com.br' | shasum -a 256
# fcdce05b5f4f738a9b027f93f6dca718034b6e384b9a9820be073ebbaaa065bc
```

```sql
SELECT * FROM nao_contatar WHERE chave_hash = 'fcdce05b5f4f738a9b027f93f6dca718034b6e384b9a9820be073ebbaaa065bc';
```

O endereço vai em minúsculas e sem espaço nas pontas, e o telefone só com os dígitos, com DDD e sem o 55 (`31999990000`). Em Python é `nao_contatar.chave_endereco('Fulano@Exemplo.com.br')`, que já normaliza.

**10. Quantas oportunidades há em cada etapa, por cidade e produto, e quais são?** (antes 3 JOINs, um deles só para repetir um texto, agora 2, e o produto é a própria coluna)

```sql
SELECT op.etapa, mu.nome AS cidade, op.produto, COUNT(*) AS oportunidades
FROM oportunidade op
LEFT JOIN orgao o ON o.cnpj = op.cnpj_orgao
JOIN municipio mu ON mu.ibge = COALESCE(op.ibge, o.ibge)
GROUP BY op.etapa, mu.nome, op.produto
ORDER BY op.etapa, mu.nome, op.produto;

SELECT mu.nome AS cidade, mu.uf, o.razao, op.produto, op.etapa, op.caminho, op.valor, op.atualizado_em
FROM oportunidade op
LEFT JOIN orgao o ON o.cnpj = op.cnpj_orgao
JOIN municipio mu ON mu.ibge = COALESCE(op.ibge, o.ibge)
ORDER BY op.etapa, mu.nome, op.produto;
```

A primeira conta, a segunda lista cada uma.

No partido, `razao` e `produto` saem vazios, porque a oportunidade é da cidade.

**11. Qual é a próxima porta a tentar em cada órgão?** (antes uma função de janela, agora uma subconsulta simples)

```sql
SELECT d.cnpj_orgao, d.orgao_razao, d.porta_id, d.canal, d.endereco, d.setor, d.ordem
FROM destino d
WHERE d.porta_estado = 'por_tentar' AND d.cargo_ate IS NULL
  AND d.porta_id = (SELECT x.porta_id FROM destino x
                    WHERE x.cnpj_orgao = d.cnpj_orgao AND x.porta_estado = 'por_tentar' AND x.cargo_ate IS NULL
                    ORDER BY x.ordem IS NULL, x.ordem, x.porta_id LIMIT 1)
ORDER BY d.orgao_razao;
```

Sai uma linha por órgão, mesmo com duas portas na mesma `ordem` (vence o `id` menor) e com `ordem` nula (fica por último). A porta de quem saiu do cargo (`cargo_ate` preenchido) não entra.

**11b. Qual é a próxima porta a tentar em cada pessoa sem órgão?** (a consulta 11 só enxerga portas com órgão, e no partido a pessoa do TSE tem só a cidade)

```sql
SELECT d.ibge, d.cidade, d.pessoa_nome, d.porta_id, d.canal, d.endereco, d.ordem
FROM destino d
WHERE d.cnpj_orgao IS NULL AND d.pessoa_id IS NOT NULL AND d.porta_estado = 'por_tentar' AND d.cargo_ate IS NULL
  AND d.porta_id = (SELECT x.porta_id FROM destino x WHERE x.pessoa_id = d.pessoa_id AND x.porta_estado = 'por_tentar'
                    ORDER BY x.ordem IS NULL, x.ordem, x.porta_id LIMIT 1)
ORDER BY d.cidade, d.pessoa_nome;
```

**12. Qual é a cobertura de portas das cidades da onda desta semana?** (antes 3 JOINs e duas tabelas de calendário, agora 1)

```sql
SELECT c.ibge, c.nome, c.nota,
       COUNT(d.porta_id) AS portas,
       COUNT(*) FILTER (WHERE d.porta_estado = 'respondeu') AS responderam
FROM calendario_cidade c
LEFT JOIN destino d ON d.ibge = c.ibge
WHERE c.semana_venda = date_trunc('week', contato_hoje())::date::text
GROUP BY c.ibge, c.nome, c.nota
ORDER BY c.nota DESC;
```

**13. Quem está devendo a primeira cobrança hoje?** (antes 3 JOINs e cobrava quem respondeu por outro canal, agora a resposta por qualquer porta da pessoa conta)

```sql
SELECT d.pessoa_nome, d.orgao_razao, d.canal, d.endereco, m1.enviada_em AS primeira_em
FROM mensagem m1
JOIN destino d ON d.porta_id = m1.porta_id
WHERE m1.passo = 'primeira' AND m1.estado = 'enviada'
  AND (d.cargo_ate IS NULL OR d.cargo_ate > contato_hoje()::text)
  AND d.porta_estado NOT IN ('falhou', 'desatualizada')
  AND contato_hoje() - substr(m1.enviada_em, 1, 10)::date >= 4
  AND NOT EXISTS (
    SELECT 1 FROM resposta r
    LEFT JOIN mensagem mr ON mr.id = r.mensagem_id
    JOIN porta tr ON tr.id = COALESCE(r.porta_id, mr.porta_id)
    WHERE tr.id = m1.porta_id OR (d.pessoa_id IS NOT NULL AND tr.pessoa_id = d.pessoa_id))
  AND NOT EXISTS (SELECT 1 FROM mensagem m2 WHERE m2.porta_id = m1.porta_id AND m2.passo = 'cobranca_1');
```

A consulta conta dias corridos. A cadência real é de 4 dias úteis, e o job `cobranca_venda` (5.5) faz essa conta em Python. A ex-secretária (`cargo_ate` até hoje) e a porta que falhou ou ficou desatualizada não são cobradas.

**14. Quantos bloqueios cada conta levou nos últimos 30 dias?** (antes um resumo guardado que divergia, agora a contagem direta)

```sql
SELECT c.id, c.canal, c.identificador, c.estado, COUNT(b.id) AS bloqueios_30d
FROM conta_envio c
LEFT JOIN bloqueio b ON b.conta_id = c.id AND substr(b.inicio, 1, 10) >= (contato_hoje() - 30)::text
GROUP BY c.id
ORDER BY bloqueios_30d DESC;
```

**15. Quais contratos nossos vencem nos próximos 120 dias?** (antes a pergunta era sobre contratos de chatbot de concorrentes, em três tabelas que nenhum job enchia)

```sql
SELECT mu.nome AS cidade, o.razao, op.produto, op.etapa, op.valor, op.vigencia_fim
FROM oportunidade op
JOIN orgao o ON o.cnpj = op.cnpj_orgao
JOIN municipio mu ON mu.ibge = o.ibge
WHERE op.etapa IN ('ganhou', 'empenhado')
  AND op.vigencia_fim BETWEEN contato_hoje()::text AND (contato_hoje() + 120)::text
ORDER BY op.vigencia_fim;
```

Os contratos de concorrentes ficam nos arquivos do PNCP em `OFF/dados/sistemas/pncp_mg/`, fora do banco, porque nenhum job do roadmap grava compra em tabela. Se um coletor do PNCP entrar no roadmap, a tabela `compra` nasce na migração dele.

**16. Como cresce cada conta do Instagram, dia a dia?** (nova, para o aceite da 3.9)

```sql
SELECT identificador, dia, seguidores, seguindo, posts,
       seguidores - COALESCE(antes, seguidores) AS ganho,
       COALESCE(dia::date - dia_antes::date, 1) AS dias,
       ROUND((seguidores - COALESCE(antes, seguidores))::numeric / COALESCE(dia::date - dia_antes::date, 1), 1) AS ganho_por_dia
FROM (
  SELECT c.identificador, s.dia, s.seguidores, s.seguindo, s.posts,
         (SELECT a.seguidores FROM seguidores_dia a WHERE a.conta_id = s.conta_id AND a.dia < s.dia ORDER BY a.dia DESC LIMIT 1) AS antes,
         (SELECT a.dia FROM seguidores_dia a WHERE a.conta_id = s.conta_id AND a.dia < s.dia ORDER BY a.dia DESC LIMIT 1) AS dia_antes
  FROM seguidores_dia s
  JOIN conta_envio c ON c.id = s.conta_id
) AS leitura
ORDER BY identificador, dia;

SELECT conta_id, substr(em, 1, 10) AS dia, tipo, COUNT(*) AS quantas
FROM interacao_instagram
GROUP BY conta_id, dia, tipo
ORDER BY dia DESC, tipo;
```

A primeira é a curva. O `ganho` é a diferença para a leitura anterior, `dias` é quantos dias se passaram desde ela e `ganho_por_dia` divide um pelo outro. Com um dia de leitura faltando, um ganho de 9 em 2 dias aparece como 4,5 por dia, em vez de 9 num dia só. A segunda conta, por dia, quantas contas seguimos, quantas curtidas e comentários fizemos e quantos comentários chegaram.

**17. Qual comentário recebido está sem resposta há mais de 24 horas?** (nova, a regra do modo `responde` da 3.9)

```sql
SELECT r.id, r.perfil, r.texto, r.em
FROM interacao_instagram r
WHERE r.tipo = 'comentario_recebido'
  AND NOT EXISTS (SELECT 1 FROM interacao_instagram x WHERE x.pai_id = r.id)
  AND EXTRACT(EPOCH FROM (now() - r.em::timestamptz)) / 86400 > 1
ORDER BY r.em;
```

O `r.em::timestamptz` lê a hora com o `-03:00` do fim, o `now()` do Postgres também tem fuso, e a diferença em segundos dividida por 86400 sai em dias de verdade. O SQL não enxerga `nao_contatar` (o hash é calculado em Python), e por isso o comentário de quem já pediu para sair continuaria na lista. O modo `responde` do `aquece` lê `instagram.comentarios_pendentes`, que roda esta consulta e tira esses perfis.

**18. Quais respostas chegaram sem casar com ninguém?** (nova, a limpeza da 8.1)

```sql
SELECT r.id, r.recebida_em, c.canal, r.remetente, r.classe
FROM resposta r
LEFT JOIN conta_envio c ON c.id = r.conta_id
WHERE r.porta_id IS NULL AND r.mensagem_id IS NULL
ORDER BY r.recebida_em;
```

Na venda, a lista é o que falta casar à mão. No partido, o `guarda_partido` apaga as que têm mais de 48 horas, com `DELETE FROM resposta WHERE porta_id IS NULL AND mensagem_id IS NULL AND recebida_em::timestamptz < now() - interval '2 days'` (a hora gravada leva o fuso `-03:00`, então a conversão para `timestamptz` compara o instante certo). A que é de uma pessoa apagada já sumiu antes, pelo gatilho da ficha de `resposta`.

## 7. Como conectar

Os jobs escrevem enquanto você lê. Para não travar um job nem gravar por engano, abra o banco **só para leitura** em toda ferramenta: no `psql`, com `SET default_transaction_read_only = on` logo depois de entrar, e nas ferramentas visuais com a opção de conexão só leitura. A URL de conexão (`postgresql://usuario:***@endereco:5432/venda`, com a senha no lugar dos asteriscos) é o segredo `banco_url` da instância. No Mac ela fica no Keychain, no item `venda.banco_url` do serviço `contato`, e nunca em arquivo, em log nem em chat. Para pôr a URL numa variável de ambiente sem imprimir:

```bash
export CONTATO_VENDA_BANCO_URL="$(security find-generic-password -s contato -a venda.banco_url -w)"
```

### 7.1 psql na linha de comando

O `psql` vem com o `postgresql@16` do Homebrew (`brew install postgresql@16`), o mesmo que roda os testes.

```bash
psql "$CONTATO_VENDA_BANCO_URL"
```

Dentro dele, os comandos com barra são do próprio `psql`:

```text
SET default_transaction_read_only = on;   ninguém grava por engano nesta sessão
\x auto                 mostra a linha em pé quando ela não cabe na tela
\dt                     lista as tabelas
\dv                     lista as visões
\d porta                mostra as colunas, os CHECK e as chaves da porta
SELECT * FROM heartbeat;
\q
```

Para rodar uma consulta só, sem entrar:

```bash
psql "$CONTATO_VENDA_BANCO_URL" -c "SELECT job, ultima_ok, falhas_seguidas FROM heartbeat;"
```

Quem for **escrever** à mão pelo `psql` grava sem a trava consultiva dos jobs (`db.escrever`), então faz isso com a instância pausada (`python -m contato.db pausar venda "ajuste a mao"`). As chaves estrangeiras e os `CHECK` valem do mesmo jeito para quem grava à mão.

### 7.2 Python

Pelo pacote, com a guarda de instância e as migrações (é o que os jobs usam):

```python
from contato import config, db

con = db.conectar(config.carregar("venda"))
for linha in con.execute("SELECT job, ultima_ok, falhas_seguidas FROM heartbeat"):
    print(dict(zip(linha.keys(), linha)))
con.close()
```

Só para leitura, pelo pacote (é o que `python -m contato.nao_contatar` usa):

```python
from contato import config, db

cfg = config.carregar("venda")
con = db.conectar_leitura("venda", db.url_da_config(cfg))
print([tuple(linha) for linha in con.execute("SELECT cidade, COUNT(*) AS portas FROM destino GROUP BY cidade")])
con.close()
```

Com pandas, para levar a um relatório ou a uma planilha (o psycopg 3 já está no `requirements.txt`):

```python
import os

import pandas as pd
import psycopg

with psycopg.connect(os.environ["CONTATO_VENDA_BANCO_URL"]) as con:
    tabela = pd.read_sql_query("SELECT * FROM destino", con)
tabela.to_csv("destino.csv", index=False)
```

### 7.3 Ferramenta visual: DBeaver

O **DBeaver** (dbeaver.io) é gratuito e mostra o diagrama das ligações:

1- Nova conexão, tipo PostgreSQL, e nos campos o endereço, a porta, o banco (`venda`), o usuário e a senha que estão na URL. Na primeira vez ele baixa o driver sozinho.
2- Na mesma tela, marque a opção de conexão só leitura ("Read-only connection").
3- Abra a pasta "Schemas" da conexão, clique com o botão direito em `public` e escolha "View Diagram". As setas são as chaves estrangeiras da seção 1.2.
4- As visões ficam na pasta "Views", e o editor de SQL (botão "SQL") roda as consultas da seção 6.

Para o banco do partido, a URL é o segredo `partido.banco_url`, com o mesmo desenho. Até 05/11/2026 os dois bancos eram arquivos SQLite (`~/sistemas/venda/venda.db` e `~/sistemas/partido/partido.db`), abertos pelo `sqlite3 -readonly` e pelo DB Browser for SQLite, e as consultas desta seção 6 usavam `date('now', '-3 hours')` e `julianday`.

## 8. Como este documento se mantém certo

1- Toda tabela nova ou coluna nova entra numa migração nova (`contato/migrations/0002_<nome>.sql`), nunca editando a 0001 depois de existir dado. O conserto de 23/10 à tarde editou a 0001 direto porque o banco real ainda não tinha dado de negócio, e recriou o `venda.db` (runbook, banco do esquema antigo). Daqui em diante, com a primeira carga da 2.4, vale a migração nova.
2- A mesma mudança acrescenta a ficha ou a linha da coluna aqui. O teste `tests/test_documentacao_banco.py` falha se faltar, e falha também se um bloco SQL deste arquivo parar de rodar.
3- O roteiro do teste é este. Entra a migração aplicada num banco novo. O teste compara cada tabela, visão e coluna do banco com as seções `###` deste arquivo, confere que cada chave estrangeira (lida do `information_schema`) aparece na ficha da tabela, que cada linha de coluna tem o que é e o exemplo preenchidos, e depois roda cada bloco `sql` na ordem em que aparece e confere o resultado de algumas consultas (a taxa da consulta 8, o calendário e o batimento). Sai verde só quando tudo bate.
4- O que o teste não confere é a verdade de uma frase em português. Uma frase que promete uma regra do banco ("o banco recusa") precisa de um teste em `tests/test_ajuste_final.py` ou `tests/test_conserto_banco.py` que tente quebrar a regra.
