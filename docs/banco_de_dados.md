# O banco de dados dos sistemas de contato

Este documento explica o banco inteiro para quem nunca viu o código. Ele vale para os dois bancos, o da venda e o do partido, porque os dois têm o mesmo desenho. O esquema mora nas migrações da pasta `contato/migrations/`, da `0001_init.sql` à `0019_contrato_do_tribunal_de_contas_de_minas.sql`, e o teste `tests/test_documentacao_banco.py` falha quando uma tabela ou uma coluna de lá não aparece aqui. O mesmo teste roda todo bloco SQL deste arquivo num banco novo, então os exemplos e as consultas abaixo funcionam de verdade.

Versão do esquema: **18**. A 14 (11/12/2026) troca cinco nomes de tabela pelos nomes em linguagem humana, e a 18 (12/12/2026) cria a `contrato_do_tribunal_de_contas_de_minas`, os contratos lidos do arquivo do Tribunal de Contas de Minas. A 1 é a revisão de 23/10/2026, consertada na tarde do mesmo dia e ajustada no fim da tarde depois das duas conferências. A 2 (16/11/2026) dá à pessoa a coluna `uf`, para o candidato da eleição geral de 2022 ficar ligado ao estado, e os oito papéis dessa eleição. A 6 (08/12/2026) cria a `publicacao` e a `progresso_da_leitura_por_data_e_fonte`, a 8 cria a `contrato_potencial`, a 11 e a 12 apagam as tabelas que ficaram sem uso, e a 13 (11/12/2026) leva a conferência de prorrogação para 5 colunas da `publicacao`. O que mudou em relação às 37 tabelas de antes, o conserto da tarde e o ajuste final estão em `docs/revisao_banco/03_o_que_mudou.md`, e a lista dos 41 achados das conferências, um por um, em `docs/revisao_banco/04_conferencia.md`, seção 7.

## 1. O desenho inteiro

### 1.1 Em 6 linhas

1- São dois bancos Postgres com o mesmo desenho e dado separado: `venda` (Bring Data vendendo para prefeituras) e `partido` (a DC-MG montando comissões municipais). Cada um é a URL do segredo `banco_url` da instância (no Mac, o item `venda.banco_url` do Keychain; na nuvem, o RDS PostgreSQL 16.15 `contato-venda` da AWS em us-east-1, na Virgínia, criado em 05/11/2026 por `scripts/aws/criar_banco_rds.sh`). O código fala só Postgres, pelo psycopg 3 (`contato/db.py`, sem camada de compatibilidade desde a fase 3 do porte, 05/11/2026). Histórico: até a v0.2.1 eram dois arquivos SQLite, `~/sistemas/venda/venda.db` e `~/sistemas/partido/partido.db`.
2- O desenho tem **13 tabelas** e **3 visões**. Desde a migração 0014, de 11/12/2026, cinco tabelas têm nome novo, e o nome antigo de cada uma responde como visão até a migração que as apaga (são mais 5 visões, no fim da seção 4). A migração 0015, de 12/12/2026, pôs na tabela `orgao` a coluna `nome_e_registro_da_receita_discordam`, a 0016, do mesmo dia, criou a tabela `cidades_que_compoem_cada_consorcio` (vazia), a 0017, do mesmo dia, pôs o valor `associacao_de_municipios` na lista fechada de `orgao.tipo`, e a 0018, do mesmo dia, pôs os dois valores do Portal Nacional (`contrato_de_rateio_no_portal` e `outro_contrato_no_portal`) na lista fechada de `cidades_que_compoem_cada_consorcio.de_onde_veio`. A 0019, do mesmo dia, criou a tabela `contrato_do_tribunal_de_contas_de_minas` (os contratos do arquivo do Tribunal de Contas de Minas). A 0021, do mesmo dia, criou a tabela `classificacao_do_contrato_potencial` (o que a leitura do objeto achou em cada contrato potencial). A 0022, de 13/12/2026, pôs nessa tabela as colunas `versao_do_criterio` e `origem`. Em 11/12/2026 a migração 0012 apagou as 10 tabelas vazias do envio de mensagens, da venda e do Instagram, com a visão `gargalo` e os 3 gatilhos, e cada sistema cria a própria tabela quando for desenhado. Antes eram 37 tabelas.
3- `municipio` e `orgao` guardam os lugares (a cidade e a prefeitura, a câmara, o SAAE). `pessoa` guarda quem trabalha num órgão ou, no partido, quem mora numa cidade.
4- `forma_de_contato` guarda cada jeito de chegar em alguém: um e-mail, um telefone, um perfil de Instagram, um formulário. O dono de uma porta é um órgão (porta de equipe, como o atendimento) ou uma pessoa.
5- `historico_de_execucao_dos_programas_com_custo_e_erro` guarda uma linha por rodada de job, com custo e erro. `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` e `schema_version` são do próprio banco. `publicacao` guarda cada compra, contrato e ata lidos das fontes, `progresso_da_leitura_por_data_e_fonte` guarda o registro de cada leitura, e `contrato_potencial` guarda a marca de produto de cada publicação.
6- As visões `destino`, `heartbeat` e `calendario_cidade` são consultas prontas com nome de tabela, que não guardam dado nenhum.

### 1.2 O diagrama das ligações

Cada seta é uma chave estrangeira declarada no banco. O DBeaver mostra as mesmas ligações.

```mermaid
erDiagram
    municipio ||--o{ orgao : "fica em"
    municipio ||--o{ pessoa : "mora em (sem órgão)"
    orgao ||--o{ pessoa : "trabalha em"
    orgao ||--o{ porta : "porta de equipe"
    pessoa ||--o{ porta : "porta pessoal"
```

Ficam fora do diagrama as tabelas sem ligação: `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` e `schema_version`.

### 1.3 O caminho do dado, em entrada, processamento e saída

1- **Entra** a carga das fontes públicas (IBGE, Receita, TSE, diário oficial, PNCP). Ela grava `municipio`, `orgao`, `pessoa`, `forma_de_contato` e `publicacao`.
2- **Processa:** o `levantamento` põe as portas de cada órgão em ordem (`forma_de_contato.ordem`), e a marca de produto grava em `contrato_potencial` a publicação que cita um produto do catálogo.
3- **Sai** a situação de cada órgão com cada produto, calculada na hora pela operação `situacao_do_orgao.consultar`. O envio de mensagens, a caixa de respostas, a negociação e o Instagram não têm tabela no banco: as 10 tabelas deles saíram vazias na migração 0012 (11/12/2026), e cada uma nasce de novo quando o sistema dela for desenhado.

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
7- **Quem escreve e quem lê:** o número entre parênteses é a tarefa do roadmap de 22/10 (`roadmap_execucao_2026-10-22.md`). Os módulos que gravam ou leem o banco hoje são o molde de job (`contato/jobs/base.py`, que grava `historico_de_execucao_dos_programas_com_custo_e_erro`), a carga das fontes e os leitores (`contato/fontes/` e `contato/jobs/`), a gravação da publicação e da marca de produto (`contato/publicacao.py` e `contato/marca.py`), a conferência de prorrogação (`contato/prorrogacao.py`), a consulta da situação (`contato/situacao.py`) e o batimento (`contato/heartbeat.py`, que lê a visão `heartbeat`). Os módulos do envio de mensagem, de quem pediu para sair, do Instagram e da oportunidade saíram em 11/12/2026, com as tabelas deles, e o job citado numa ficha com o número do roadmap e sem arquivo ainda não foi escrito.
8- **O que o banco impede e o que o código garante:** quando a ficha diz "o banco recusa", é um `CHECK`, um índice único ou um gatilho, e vale até para quem grava à mão pelo `psql`. Quando diz "o código garante", a regra precisa de uma conta que o banco não faz (o sha256, o catálogo de produtos, a lei eleitoral, o aquecimento), e só vale para quem grava pelos módulos do item 7.

## 3. As tabelas

### `municipio`

**O que guarda:** uma linha por cidade do Brasil que o sistema conhece, com o código do IBGE, e a posição da cidade no calendário de venda.

- **Chave:** `ibge` (PK). Nenhuma FK de saída.
- **Escreve:** até 14/12/2026 a carga das fontes (2.4, fonte IBGE) gravava a cidade. Nesse dia o download do IBGE foi apagado, e nenhum programa grava cidade nova nem atualiza nome, população e região. Nenhum programa grava `nota` e `onda` hoje.
- **Lê:** as visões `calendario_cidade` e `destino`.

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
- **Escreve:** a carga das fontes (2.4, Receita, que desde 14/12/2026 lê o CNPJ de cada prefeitura nesta própria tabela, no lugar do arquivo do Siconfi) e a `busca_individual` (5.6). Desde 12/12/2026 a operação `orgaos.incluir_os_vindos_de_contrato` da Lambda banco (`contato/orgao_vindo_do_contrato.py`) inclui o serviço de água e esgoto, a previdência municipal e o consórcio que têm publicação e faltam no cadastro, com o CNPJ, o nome e a cidade da publicação. Ela inclui só a linha que falta e nunca regrava a que existe.
- **Lê:** os leitores 3.2 a 3.4 (para casar o nome do órgão), o `levantamento` (3.6) e a visão `destino`.
- **O telefone e o e-mail do órgão não ficam aqui.** Eles são linhas de `forma_de_contato` com o órgão como dono.
- **O site, o portal e o horário ficam aqui** porque são do órgão e não são um jeito de mandar mensagem: o leitor do portal (3.4) grava `site` quando um dos sete padrões de endereço abre, o leitor de transparência (3.5) grava `portal_url` e `portal_fornecedor`, e o `visita_lista` (6.7) põe `horario_atendimento` no dossiê da visita (5.1).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `cnpj` | TEXT | CNPJ do órgão, só os dígitos | `11111111000111` | 14 dígitos |
| `ibge` | TEXT | A cidade do órgão (FK para `municipio`) | `3199901` | obrigatório |
| `tipo` | TEXT | Que tipo de órgão é | `prefeitura` | `prefeitura`, `camara`, `fundo_saude`, `fundo_assistencia`, `saae`, `rpps`, `consorcio`, `associacao_de_municipios` (desde a migração 0017, de 12/12/2026), `autarquia`, `outro` |
| `razao` | TEXT | Razão social, como na Receita | `Prefeitura Municipal de Exemplópolis` | obrigatório |
| `codigo_unidade_pncp` | TEXT | Código da unidade no PNCP, quando o órgão publica por uma unidade diferente do CNPJ (o caso de Uberlândia) | `998877` | nulo na maioria |
| `site` | TEXT | O endereço do site do órgão que o leitor 3.4 achou e que abriu | `https://exemplopolis.mg.gov.br` | URL ou nulo |
| `portal_url` | TEXT | O endereço do portal de transparência do órgão (3.5) | `https://transparencia.exemplopolis.mg.gov.br` | URL ou nulo |
| `portal_fornecedor` | TEXT | A empresa que faz o portal de transparência, em minúsculas e sem espaço (3.5 mede quais são os maiores) | `fornecedor_exemplo` | texto livre ou nulo |
| `horario_atendimento` | TEXT | O horário de atendimento ao público, como o site publica (5.1) | `seg a sex, 8h às 17h` | texto livre ou nulo |
| `fonte` | TEXT | De onde veio a linha | `receita_2026-10` | `receita_2026-10`, `siconfi`, `pncp`, `portal` |
| `atualizado_em` | TEXT | Quando a linha foi gravada pela última vez | `2026-10-23T08:00:00-03:00` | data e hora |
| `nome_e_registro_da_receita_discordam` | INTEGER | A anotação "nome e registro da Receita discordam": o nome do órgão diz um tipo (serviço de água e esgoto, previdência municipal ou consórcio) e o registro dele na Receita diz outro. Serve para separar esses órgãos depois. Entrou na migração 0015, de 12/12/2026, vazia em todas as linhas. A carga da Receita (`contato/fontes/receita.py`, função `nome_e_registro_discordam`) a preenche, desde o mesmo dia, para o órgão que entra pelo tipo jurídico, e deixa vazia a do órgão que entra pela atividade 8411-6/00 e a do que veio do contrato | `1` | `1` (discordam), `0` (concordam), nulo (ainda não comparado) |

```sql
INSERT INTO orgao (cnpj, ibge, tipo, razao, codigo_unidade_pncp, site, portal_url, portal_fornecedor, horario_atendimento, fonte, atualizado_em)
VALUES ('11111111000111', '3199901', 'prefeitura', 'Prefeitura Municipal de Exemplópolis', NULL, 'https://exemplopolis.mg.gov.br',
        'https://transparencia.exemplopolis.mg.gov.br', 'fornecedor_exemplo', 'seg a sex, 8h às 17h', 'receita_2026-10',
        '2026-10-23T08:00:00-03:00');
INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte, atualizado_em)
VALUES ('22222222000122', '3199901', 'camara', 'Câmara Municipal de Exemplópolis', 'receita_2026-10', '2026-10-23T08:00:00-03:00');
INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte, atualizado_em, nome_e_registro_da_receita_discordam)
VALUES ('12121212000112', '3199901', 'saae', 'Serviço Autônomo de Água e Esgoto de Exemplópolis', 'pncp', '2026-12-12T08:00:00-03:00', NULL);
```

### `cidades_que_compoem_cada_consorcio`

**O que guarda:** as cidades que compõem cada consórcio público. O consórcio é um órgão com CNPJ próprio formado por duas cidades ou mais, e a tabela `orgao` guarda dele uma cidade só, a da sede. Aqui fica uma linha por par consórcio e cidade, com de onde a ligação veio e a data do contrato mais recente entre os dois. Nasceu na migração 0016, em 12/12/2026, vazia, como o passo 4 do desenho de 11/12/2026. A decisão do Ramon de 11/12/2026 que a pede: "9- Mas o consórcio de cidades, que eu saiba, não é um alvo para um produto específico, e sim um alvo para vender todos os produtos que possam ser vendidos para 'cidades'".

- **Chave:** `cnpj_do_consorcio` e `ibge_da_cidade` (PK). FK: `cnpj_do_consorcio` aponta para `orgao.cnpj`, e `ibge_da_cidade` aponta para `municipio.ibge`. O banco recusa o consórcio que não está em `orgao` e a cidade que não está em `municipio`, e o índice `cidades_que_compoem_cada_consorcio_por_cidade` serve à pergunta pela cidade.
- **De onde vem a ligação:** duas fontes. A primeira é o leitor dos contratos do TCE-MG (`contato/fontes/tce_mg_consorcios.py`), que lê, nos arquivos anuais já baixados no Mac, o contrato de cada cidade de Minas cujo contratado é um consórcio (pelo CNPJ da lista ou pelo nome). A segunda é o Portal Nacional, pela tabela `publicacao` desta base: a cidade (`publicacao.ibge`, esfera M) que publicou contrato ou empenho com o consórcio como fornecedor (`publicacao.fornecedor_cnpj`) compõe o consórcio, e essa fonte traz cidade de qualquer estado. Nas duas, o contrato cujo objeto fala em rateio é o contrato de rateio da lei 11.107/2005, que só a cidade consorciada assina, e vale mais do que outro contrato: o rateio de uma fonte vence o outro contrato da outra, e um rateio nunca é trocado por outro rateio.
- **Escreve:** a operação `consorcios.gravar_cidades` da Lambda banco (`contato/cidades_do_consorcio.py`, `gravar`) recebe os pares do TCE-MG, e a operação `consorcios.gravar_cidades_pelo_portal` (`gravar_pelo_portal`) tira os pares de uma fatia de `publicada_em` da tabela `publicacao`, cada uma numa transação. O job `contato/jobs/carga_cidades_dos_consorcios.py` roda a segunda em fatias de 15 dias sobre os últimos 12 meses, como o último comando da carga mensal da Receita. O par novo entra, e o par que já existe só muda para o rateio e para a data mais recente. Nenhuma linha sai por essas operações, e o banco não confere o tipo do órgão: o código só grava o par cujo CNPJ está em `orgao` com tipo `consorcio`. **Lê:** as operações `consorcios.cidades_de_um_consorcio`, `consorcios.de_uma_cidade` e `consorcios.contar_cidades_conhecidas`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `cnpj_do_consorcio` | TEXT | O CNPJ do consórcio, só os dígitos (FK para `orgao`, que o tem com tipo `consorcio`) | `77777777000177` | 14 dígitos, obrigatório |
| `ibge_da_cidade` | TEXT | A cidade que compõe o consórcio (FK para `municipio`) | `3199902` | 7 dígitos, obrigatório, único junto com `cnpj_do_consorcio` |
| `de_onde_veio` | TEXT | De onde a ligação entre a cidade e o consórcio veio | `contrato_de_rateio_no_tce_mg` | `contrato_de_rateio_no_tce_mg` ou `contrato_de_rateio_no_portal` (a cidade paga rateio ao consórcio, pelo TCE-MG ou pelo Portal Nacional), `outro_contrato_no_tce_mg` ou `outro_contrato_no_portal` (a cidade tem outro contrato com ele). Os dois valores do Portal entraram na lista pela migração 0018, de 12/12/2026. O banco recusa outro valor |
| `contrato_mais_recente_em` | TEXT | A data de assinatura do contrato mais recente entre a cidade e o consórcio, que diz se a ligação ainda vale (no Portal, o dia da publicação quando a assinatura falta) | `2026-03-01` | data, ou nula quando o TCE-MG não trouxe a data |
| `lido_em` | TEXT | Quando o par foi gravado ou confirmado pela última vez | `2026-12-12T09:00:00-03:00` | data e hora, obrigatório |

```sql
INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte, atualizado_em)
VALUES ('77777777000177', '3199901', 'consorcio', 'Consórcio Intermunicipal de Saúde de Exemplópolis', 'receita_2026-10',
        '2026-10-23T08:00:00-03:00');
INSERT INTO cidades_que_compoem_cada_consorcio (cnpj_do_consorcio, ibge_da_cidade, de_onde_veio, contrato_mais_recente_em, lido_em)
VALUES ('77777777000177', '3199901', 'contrato_de_rateio_no_tce_mg', '2026-03-01', '2026-12-12T09:00:00-03:00'),
       ('77777777000177', '3199902', 'outro_contrato_no_tce_mg', NULL, '2026-12-12T09:00:00-03:00');
-- O consórcio de fora de Minas só tem cidade conhecida pelo Portal Nacional (publicacao.fornecedor_cnpj).
INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte, atualizado_em)
VALUES ('78787878000178', '3199902', 'consorcio', 'Consórcio Intermunicipal de Resíduos de Vila Modelo', 'receita_2026-10',
        '2026-10-23T08:00:00-03:00');
INSERT INTO cidades_que_compoem_cada_consorcio (cnpj_do_consorcio, ibge_da_cidade, de_onde_veio, contrato_mais_recente_em, lido_em)
VALUES ('78787878000178', '3199902', 'contrato_de_rateio_no_portal', '2026-02-01', '2026-12-12T09:00:00-03:00'),
       ('78787878000178', '3199901', 'outro_contrato_no_portal', '2026-04-03', '2026-12-12T09:00:00-03:00');
```

### `pessoa`

**O que guarda:** uma linha por pessoa que o sistema pode contatar, com o cargo público e a fonte pública de onde o nome saiu.

- **Sem CPF, sem título de eleitor, sem telefone pessoal, sem doação, nos dois bancos.** Nenhuma coluna desta tabela, nem de outra, guarda esses dados, e o teste `test_nenhuma_coluna_de_cpf_titulo_ou_doacao` confere.
- **Chave:** `id` (PK). FKs: `cnpj_orgao` aponta para `orgao.cnpj`, `ibge` aponta para `municipio.ibge`.
- **Regra:** a pessoa tem um lugar só, o órgão, a cidade ou o estado, e nunca nenhum (regra `pessoa_lugar_check`, da migração 0002). O secretário tem o órgão (a cidade sai do órgão). O candidato de 2024 sem órgão tem só a cidade, e o candidato da eleição geral de 2022 tem só o estado (`uf`, ou `BR` no presidente e no vice-presidente). Assim a cidade e o estado nunca ficam escritos em dois lugares.
- **Chave natural:** `fonte` mais `id_fonte` não se repetem (índice único parcial `idx_pessoa_fonte`, só nas linhas com `id_fonte`). A carga do TSE pode rodar de novo sem duplicar gente: o segundo INSERT do mesmo `SQ_CANDIDATO` é recusado. A pessoa sem `id_fonte` (o secretário lido no diário) não tem essa proteção, e o leitor procura pelo nome e pelo órgão antes de gravar.
- **Escreve:** a carga das fontes (2.4, TSE e SAPL) e os leitores do diário oficial (3.2), do PNCP (3.3) e do portal (3.4). Nenhum programa grava `liberado_em` nem apaga pessoa hoje.
- **Lê:** o `levantamento` (3.6) e a visão `destino`.
- **Apagar uma pessoa** apaga as portas dela pela cascata da chave estrangeira. O registro de quem pediu para sair saiu do banco na migração 0012 e volta quando o envio for desenhado.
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
| `governador` | O governador eleito em 2022 (TSE, situação eleito no último turno) | nunca, pela trava da venda de 16/11/2026 (`papeis.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `vice_governador` | O vice-governador eleito em 2022 | nunca, pela trava da venda de 16/11/2026 (`papeis.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `senador` | O senador eleito em 2022 | nunca, pela trava da venda de 16/11/2026 (`papeis.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `deputado_federal` | O deputado federal eleito em 2022 (por QP ou por média) | nunca, pela trava da venda de 16/11/2026 (`papeis.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `deputado_estadual` | O deputado estadual eleito em 2022 | nunca, pela trava da venda de 16/11/2026 (`papeis.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `deputado_distrital` | O deputado distrital eleito em 2022 (só no DF) | nunca, pela trava da venda de 16/11/2026 (`papeis.PAPEIS_FORA_DA_VENDA`) | sim, depois do `liberado_em` |
| `presidente` | O candidato a presidente eleito em 2022 (uf `BR`) | nunca, pela trava da venda de 16/11/2026 (`papeis.PAPEIS_FORA_DA_VENDA`), e a venda guarda desde a v0.5.4 | sim, depois do `liberado_em` |
| `vice_presidente` | O candidato a vice-presidente eleito em 2022 (uf `BR`) | nunca, pela trava da venda de 16/11/2026 (`papeis.PAPEIS_FORA_DA_VENDA`), e a venda guarda desde a v0.5.4 | sim, depois do `liberado_em` |

  As colunas Venda e Partido dizem quem cada instância pode contatar, e não quem ela grava. Desde 16/11/2026 a carga do
  TSE grava no partido todo candidato que foi a voto, eleito ou não, das duas eleições (prefeito e vice incluídos, que
  a lista `papeis.PAPEIS_NUNCA_NO_PARTIDO` deixa fora do contato do partido), e na venda só os eleitos que ocupam o cargo: prefeito, vice e vereador de
  2024, e presidente, vice-presidente, governador, vice, senador e deputado de 2022 (o presidente e o vice-presidente
  desde a v0.5.4). Os oito papéis da eleição geral estão na trava da venda, `papeis.PAPEIS_FORA_DA_VENDA` (`contato/papeis.py`), a única
  lista de cargos dela, e o `vice_governador` foi o último a entrar, ainda em 16/11/2026. A trava é por produto: nos
  sistemas de Câmara e de prefeitura ela recusa esses cargos, e nos outros produtos não recusa ninguém pelo cargo.
  A trava lê a lista `[trava_da_venda] produtos` do catálogo `instancias/produtos.toml`
  (`config.produtos_com_trava`). Enquanto a lista dos
  sistemas de Câmara e de prefeitura não é confirmada, ela tem os 13 produtos do catálogo, então a trava continua
  valendo em toda mensagem da venda. Para soltar um produto, o identificador dele sai da lista.

  O caso de dúvida (um "assessor especial" sem pasta, um diretor de escola) entra como `servidor` na venda e não entra no partido. As três listas de cargos moram em `contato/papeis.py`, e o sistema de envio que for desenhado lê as listas de lá. No partido também fica fora a pessoa sem `liberado_em` ou com `liberado_em` no futuro (Lei 9.504, art. 57-E).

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
| `liberado_em` | TEXT | Só no partido: a data a partir da qual o partido pode contatar a pessoa | `2027-01-04` | data ou nulo |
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

### `forma_de_contato`

**O nome:** até 11/12/2026 a tabela se chamava `porta`. O nome novo é escolha do Ramon, de 11/12/2026, e entrou na migração 0014. O nome antigo continua respondendo como visão (seção 4).

**O que guarda:** cada jeito de chegar em alguém (um e-mail, um telefone, um perfil, um formulário), com a ordem em que as portas de um órgão são tentadas e o estado de cada uma.

- **Chave:** `id` (PK). FKs: `cnpj_orgao` aponta para `orgao.cnpj`, `pessoa_id` aponta para `pessoa.id`.
- **Regra:** uma porta tem um dono só. Porta de equipe (o atendimento, a ouvidoria, a licitação) tem o órgão como dono. Porta pessoal tem a pessoa como dono, e o órgão sai da pessoa.
- **Sem repetição:** o mesmo dono não tem o mesmo endereço duas vezes no mesmo canal (dois índices únicos), e a captura pode rodar de novo sem duplicar.
- **O endereço entra já normalizado**, e um `CHECK` recusa o resto. E-mail e perfil vão em minúsculas, sem espaço nem quebra de linha nas pontas e sem @ na frente. Telefone e WhatsApp vão só com os dígitos, com DDD, sem o 55 do país e com o nono dígito do celular (`31999990000`). `Atendimento@...`, `atendimento@... ` e `+55 31 99999-0000` são recusados. Assim duas portas não diferem só por caixa alta ou espaço.
- **O mesmo endereço com dois donos** (a porta de equipe e a porta pessoal com o mesmo e-mail) pode existir.
- **A ordem do Permaneo** (desenho A.1): canal de equipe antes do pessoal. Atendimento e ouvidoria, licitação, gabinete, secretário da pasta, chefe de gabinete, e-mail institucional da Receita, formulário do site. O `levantamento` (3.6) preenche `ordem` dentro do órgão dono (ou dentro da pessoa, quando ela não tem órgão).
- **Escreve:** a carga das fontes (2.4), os leitores (3.2 a 3.5) e a `busca_individual` (5.6) criam portas. O `levantamento` (3.6) preenche `ordem`. Nenhum programa marca `tentada`, `falhou` ou `desatualizada` hoje.
- **Lê:** a medida de cobertura (F.1) e a visão `destino`.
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
INSERT INTO forma_de_contato (id, cnpj_orgao, pessoa_id, canal, endereco, setor, origem, fonte_url, lido_em, ordem, estado, tentada_em, falhou_motivo)
VALUES (1, '11111111000111', NULL, 'email', 'atendimento@exemplopolis.mg.gov.br', 'atendimento', 'receita',
        'https://exemplopolis.mg.gov.br/contato', '2026-10-23T08:00:00-03:00', 1, 'respondeu', '2026-11-30T09:12:00-03:00', NULL);
INSERT INTO forma_de_contato (id, cnpj_orgao, pessoa_id, canal, endereco, setor, origem, lido_em, ordem, estado)
VALUES (2, NULL, 1, 'email', 'ana.exemplo@exemplopolis.mg.gov.br', NULL, 'dom_amm', '2026-10-23T08:10:00-03:00', 2, 'por_tentar');
INSERT INTO forma_de_contato (id, cnpj_orgao, pessoa_id, canal, endereco, origem, lido_em, ordem, estado, bio, link_externo, cidade_lida)
VALUES (3, NULL, 2, 'instagram', 'bruno.modelo', 'tse_2024', '2026-10-23T08:20:00-03:00', 1, 'por_tentar',
        'Vereador de Vila Modelo. Saúde e esporte.', 'https://linktr.ee/bruno.modelo', 'Vila Modelo');
```

### `historico_de_execucao_dos_programas_com_custo_e_erro`

**O nome:** até 11/12/2026 a tabela se chamava `runs`. O nome novo é escolha do Ramon, de 11/12/2026, e entrou na migração 0014. O nome antigo continua respondendo como visão (seção 4).

**O que guarda:** uma linha por rodada de job, com o estado, a versão, os tokens, o custo e o erro inteiro quando falha.

- **Chave:** `id` (PK) e `run_id` (único). Nenhuma FK de saída.
- **O batimento sai daqui:** a visão `heartbeat` calcula a última rodada boa, a última falha e as falhas seguidas destas linhas. Não existe tabela de batimento separada.
- **A instância não se repete aqui:** ela mora uma vez em `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`.
- **Escreve:** `contato/jobs/base.py`, em toda rodada (hoje: grava `rodando` antes do corpo e `ok` ou `falhou` depois). O gateway de modelo (4.6) grava tokens e custo.
- **Lê:** a visão `heartbeat` e a cobrança mensal por cliente (F.4).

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
INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (id, job, run_id, versao, inicio, fim, estado, itens, modelo, tokens_entrada, tokens_saida,
                  tokens_cache_lidos, tokens_cache_escritos, lote, custo_usd, erro)
VALUES (1, 'varredura', 'a5270fbbf44f4f99a0e5c675a28dbbd7', 'v0.2.0', '2026-12-04T10:30:00-03:00', '2026-12-04T10:33:10-03:00',
        'ok', 1, 'claude-haiku-5-5', 1200, 150, 800, 0, 0, 0.004, NULL);
INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (id, job, run_id, versao, inicio, fim, estado)
VALUES (2, 'vazio', '74af17772fc5474e933d34fead7e07ec', 'v0.2.0', '2026-12-05T06:50:00-03:00', '2026-12-05T06:50:01-03:00', 'ok');
```

### `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`

**O nome:** até 11/12/2026 a tabela se chamava `meta`. O nome novo é escolha do Ramon, de 11/12/2026, e entrou na migração 0014. O nome antigo continua respondendo como visão (seção 4).

**O que guarda:** os valores soltos do banco, em pares chave e valor: a instância dona, a data de início do calendário e as marcas de leitura dos coletores.

- **Chave:** `chave` (PK). Criada pelo `contato/db.py` antes da migração.
- **As fontes que gravam marca hoje** são `pncp`, `dom_amm`, `imap` e `sapl`. Uma fonte nova usa o mesmo formato, `<fonte>.ultima_data`.
- **As chaves que existem:** `instancia` (`venda` ou `partido`, a guarda de instância lê), `criado_em`, `criado_por`, `calendario.inicio_onda_1` (a segunda-feira da onda 1, que a visão `calendario_cidade` lê, gravada pela migração com `2026-11-30` e trocada com `INSERT OR REPLACE` quando ele mudar a data), `<fonte>.ultima_data` e `<fonte>.ultima_pagina` (onde cada coletor parou, como `pncp.ultima_data`), `gargalo.avisado_em` (a última semana em que o guarda avisou do gargalo) e `<leitor>.tentativa.<cnpj>` (a fila dos leitores de pessoa, abaixo).
- **A fila dos leitores de pessoa:** quando o `pncp_assinatura` ou o `portal_prefeitura` tenta uma prefeitura e não acha pessoa, ele grava `<leitor>.tentativa.<cnpj>` com o dia e o motivo (`2026-11-18 sem_edital`, `2026-11-18 dns`). A rodada seguinte tenta primeiro as prefeituras sem essa marca, na ordem do CNPJ, e só depois as que têm, da tentativa mais antiga para a mais nova (`comum.fila`). Quando uma tentativa posterior dá pessoa, o motivo vira `ok` e a prefeitura sai do fim da fila. A linha é trocada e nunca apagada, porque o usuário da carga na nuvem não apaga linha. O site que bloqueia o leitor do portal tem outra marca, `portal_prefeitura.bloqueado.<cnpj>`, e fica fora da fila.
- **A busca dos termos refeita:** desde 13/12/2026 a função da migração guarda `catalogo_de_termos.buscado` (a impressão sha256 do catálogo de termos cuja busca já terminou), `catalogo_de_termos.retrato_buscado` (um JSON com os termos desse catálogo e tudo o que decide a busca, que é o que deixa descobrir quais termos mudaram) e, enquanto uma busca está pela metade, `catalogo_de_termos.busca_em_curso` (um JSON com a impressão do catálogo dessa busca, o caminho e o ponto de parada: no caminho `curto`, a página da tabela, o número da transação em que a busca começou e os retratos dos catálogos que ela já começou a aplicar, e no caminho `inteiro`, a chave da última publicação lida). Quem grava as três é `contato/marca.py`, na função `refazer_se_o_catalogo_mudou`. Enquanto o banco não guarda nenhuma das três, a função parte do retrato inicial do pacote (`contato/dados/retrato_inicial_do_catalogo.json`), que só vale no banco cujas chaves `instancia` e `criado_em` são as escritas no arquivo.
- **Escreve:** `contato/db.py` (as três primeiras, no primeiro acesso), os coletores e `contato/marca.py` (as duas da busca refeita).
- **Lê:** `contato/guarda.py` (a dona do banco) e as visões `heartbeat` e `calendario_cidade`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `chave` | TEXT | O nome do valor | `calendario.inicio_onda_1` | as chaves listadas acima |
| `valor` | TEXT | O valor, sempre como texto | `2026-11-30` | obrigatório |

```sql
INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES ('calendario.inicio_onda_1', '2026-11-30') ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor;
INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES ('pncp.ultima_data', '2026-11-29');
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

### `publicacao`

As compras do PNCP lidas de 16/11 a 10/12/2026 ficam aqui, com a etapa `compra`. A tabela separada que as guardava foi apagada pela migração 0011, que só apagou depois de conferir que toda compra dela estava nesta tabela.

**O que guarda:** uma linha por compra, contrato ou ata de registro de preços (o contrato que fixa preço para compras futuras), de qualquer fonte e de qualquer assunto. Nasceu na migração 0006, em 08/12/2026, e o laço do PNCP grava nela cada compra por dispensa que lê, quando a chave `CARGA_GRAVA_PUBLICACAO` da função está ligada.

- **Chave:** o par `fonte` e `chave_origem` (PK). Só o PNCP tem número de controle, e cada fonte nova entra com a chave dela. Ler a mesma publicação de novo troca os campos pelos novos e o `atualizado_em`, e o `lido_em` fica o da primeira leitura (`contato/publicacao.py`, `gravar`).
- **A etapa:** `compra` é a compra aberta ou encerrada, `contrato` é o contrato assinado e `ata` é a ata de registro de preços. Em 08/12/2026 só existe leitor de `compra`.
- **Colunas que nascem vazias na compra do PNCP:** `fornecedor_cnpj`, `fornecedor`, `assinada_em`, `vigencia_inicio`, `vigencia_fim`, `permite_adesao` e `documento_url`, porque a lista de compras do PNCP não traz esses campos. O leitor da lista de contratos (migração 0007, 08/12/2026) enche as de fornecedor, de assinatura e de vigência, e também `chave_compra`, `link_fonte` e `tipo`. O leitor da lista de atas ainda não existe.
- **Sem chave estrangeira, de propósito:** a ligação com `orgao` e `municipio` é por valor, com `LEFT JOIN`.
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
| `publicada_em` | TEXT | Quando a publicação ficou pública: no Portal, a hora em que entrou na fonte, e na fonte que só diz o dia (o arquivo de tribunal, com o dia da publicação no diário do órgão), o dia com a hora 00:00, que é só o formato da coluna | `2026-12-08T10:12:31-03:00` | data e hora, ou nulo |
| `abre_em` | TEXT | Quando a compra começa a aceitar proposta | `2026-12-09T08:00:00-03:00` | data e hora, ou nulo |
| `encerra_em` | TEXT | Quando a compra para de aceitar proposta | `2026-12-12T08:00:00-03:00` | data e hora, ou nulo |
| `plataforma` | TEXT | O sistema que publicou a contratação na fonte | `Sistema de Compras Exemplo` | texto, ou nulo |
| `link_origem` | TEXT | O endereço da publicação no sistema onde o órgão publicou | `https://exemplopolis.mg.gov.br/compras/123` | texto, ou nulo |
| `documento_url` | TEXT | O endereço do PDF do edital, do contrato ou da ata, sem baixar o arquivo | `https://exemplopolis.mg.gov.br/compras/123/edital.pdf` | texto, ou nulo |
| `lido_em` | TEXT | A primeira gravação | `2026-12-08T10:15:04-03:00` | data e hora, obrigatório |
| `atualizado_em` | TEXT | A última gravação | `2026-12-08T10:15:04-03:00` | data e hora, obrigatório |
| `chave_compra` | TEXT | A chave, na mesma fonte, da compra que deu origem ao contrato ou à ata (migração 0007). Ela casa com a `chave_origem` da linha da compra | `12345678000199-1-000123/2026` | texto não vazio, ou nulo |
| `link_fonte` | TEXT | O endereço da publicação na própria fonte (migração 0007). No PNCP é a página do contrato no Portal | `https://pncp.gov.br/app/contratos/12345678000199/2026/45` | texto, ou nulo |
| `tipo` | TEXT | O tipo do instrumento como a fonte escreveu (migração 0007). No PNCP ele separa o contrato do empenho. Desde 16/12/2026 o contrato que a fonte só cita em aditivo entra com `aditivo sem o contrato original` | `Contrato (termo inicial)` | texto, ou nulo |
| `conferida_em` | TEXT | Quando o contrato foi relido na fonte pela última vez | `2026-12-09T09:10:00-03:00` | data e hora, ou vazio no contrato nunca relido |
| `fim_da_vigencia_no_contrato` | TEXT | O fim da vigência que a página do contrato mostrava na releitura | `2026-12-31` | data, ou vazio quando a fonte não respondeu com data |
| `fim_da_vigencia_nos_aditivos` | TEXT | O fim de vigência mais distante entre os aditivos do contrato | `2027-12-31` | data, ou vazio quando nenhum aditivo traz data |
| `aditivos` | INTEGER | Quantos termos a fonte listou para o contrato (aditivo, apostilamento e rescisão) | `1` | número inteiro de zero para cima, ou vazio no contrato nunca relido |
| `rescindido` | INTEGER | Se a fonte lista um termo de rescisão do contrato | `0` | `0` (não) ou `1` (sim), ou vazio no contrato nunca relido |
| `rescindido_em` | TEXT | A data da rescisão do contrato, escrita pela ligação dos termos (`termo_do_contrato`) | `2026-09-15` | data, ou vazio no contrato sem termo de rescisão com data |
| `numero_da_compra` | TEXT | O número da compra no órgão, como o portal escreve (migração 0030, 20/12/2026). O piloto de compras usa na busca por número | `90015/2026` | texto, ou vazio na linha que não é compra ou lida antes da migração |
| `atualizada_no_portal_em` | TEXT | A hora da última atualização da compra no portal (migração 0030). O piloto de compras usa para reler os documentos só da compra que mudou | `2026-12-09T09:10:00-03:00` | data e hora, ou vazio na linha que não é compra ou lida antes da migração |
| `ano_do_exercicio` | INTEGER | O ano do exercício em que a fonte entregou o contrato (migração 0025). Só a fonte que entrega por ano preenche | `2026` | ano entre 2000 e 2100, ou vazio na fonte que não traz |
| `chave_do_orgao_na_fonte` | TEXT | A chave que a fonte dá ao órgão no cadastro dela (migração 0025). No arquivo do Tribunal de Contas de Minas é o `numero_sequencial_do_orgao` | `4321` | texto não vazio, ou vazio na fonte que não traz |
| `natureza_do_objeto` | TEXT | A natureza do objeto nas palavras da fonte (migração 0025) | `2 - COMPRAS E SERVIÇOS` | texto, ou vazio na fonte que não traz |
| `veiculo_de_publicacao` | TEXT | Onde o órgão publicou o contrato, nas palavras da fonte (migração 0025) | `DIÁRIO OFICIAL DO MUNICÍPIO` | texto, ou vazio na fonte que não traz |
| `valor_empenhado` | DOUBLE PRECISION | Quanto o órgão reservou para pagar o contrato (migração 0025) | `60000.0` | número de zero para cima, ou vazio na fonte que não traz |
| `valor_pago` | DOUBLE PRECISION | Quanto o órgão já pagou do contrato (migração 0025) | `20000.0` | número de zero para cima, ou vazio na fonte que não traz |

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

**As colunas que só uma fonte publica, desde a migração 0025 (15/12/2026).** Seis colunas guardam, na linha do contrato, o que só uma fonte traz: `ano_do_exercicio`, `chave_do_orgao_na_fonte`, `natureza_do_objeto`, `veiculo_de_publicacao`, `valor_empenhado` e `valor_pago`. O nome de cada uma serve a qualquer fonte, e por isso não leva tribunal nem estado. Palavras do Ramon, 15/12/2026: "5.4- Ganham lugar." Hoje quem as preenche é o leitor do Tribunal de Contas de Minas (`contato/tce_mg.py`, `_PARA_A_TABELA_COMUM`), com o valor da coluna de mesmo sentido da tabela `contrato_do_tribunal_de_contas_de_minas`, e na linha do Portal elas ficam vazias. Nenhuma consulta do sistema lê essas colunas ainda. A data de publicação do arquivo do tribunal continua só na tabela do arquivo.

**Os termos de qualquer fonte desde a migração 0024 (15/12/2026).** O aditivo e a rescisão que o leitor de uma fonte entrega ficam na tabela `termo_do_contrato`, com a fonte na linha. A cada gravação de termo ou de contrato, a ligação (`contato/termo_do_contrato.py`, `ligar`) refaz quatro colunas daqui com os termos de todos os anos: `fim_da_vigencia_nos_aditivos` (a maior data nova de fim, sem teto), `aditivos` (quantos aditivos), `rescindido` e `rescindido_em` (a primeira data de rescisão). O contrato que nenhum termo cita fica como está, e por isso a conferência de prorrogação do Portal, que escreve as mesmas colunas pela releitura, continua valendo para a fonte dela.

**O contrato que só veio em aditivo desde 16/12/2026.** Palavras do Ramon, 16/12/2026: "Então precisa contar. Precisamos ter aditivos contando como contratos ativos." A operação `termos_do_contrato.gravar_contratos_sem_o_original` da Lambda banco (`contato/termo_do_contrato.py`, a operação 48) grava uma linha aqui para cada contrato que a fonte só cita nos termos, com a mesma chave que o original teria e `aditivo sem o contrato original` na coluna `tipo`. Ela só grava quando a maior data nova de fim dos aditivos já gravados em `termo_do_contrato` é de hoje em diante e nenhuma rescisão encerrou o contrato, e nunca toca no contrato que já tem o original. Quando o original chega depois com a mesma chave, a linha passa a ser a dele. Quando ele chega com outra chave, a linha do aditivo fica com `cancelada` igual a 1, sem ser apagada, e a consulta da situação (`contato/situacao.py`) deixa essa linha fora da conta. Nenhuma migração nova foi precisa.

**A conferência de prorrogação mora aqui desde a migração 0013 (11/12/2026).** Cinco colunas da tabela guardam o que a releitura de um contrato na fonte achou: `conferida_em`, `fim_da_vigencia_no_contrato`, `fim_da_vigencia_nos_aditivos`, `aditivos` e `rescindido`. Antes elas ficavam numa tabela separada, com a mesma chave, apagada pela mesma migração. Quem grava é a operação `prorrogacoes.gravar` da Lambda banco (`contato/prorrogacao.py`), chamada uma vez por dia por `carga_mapa/prorrogacao.py`, e a segunda conferência do mesmo contrato troca a primeira. O leitor da lista (`publicacoes.gravar`) atualiza só as colunas dele e não toca nestas 5. Quem lê são a fila do que reler (`prorrogacoes.a_conferir`) e a consulta da situação (`contato/situacao.py`), que usa a data mais distante entre `vigencia_fim` e as duas datas da conferência.

```sql
INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, objeto, assinada_em, vigencia_inicio, vigencia_fim,
                        cancelada, lido_em, atualizado_em)
VALUES ('pncp', '11111111000111-2-000046/2025', 'contrato', '11111111000111', 'MUNICIPIO DE EXEMPLOPOLIS',
        'Licença de uso de software de ouvidoria', '2025-12-31', '2026-01-01', '2026-12-31', 0,
        '2026-12-08T15:40:00-03:00', '2026-12-08T15:40:00-03:00');

UPDATE publicacao
SET conferida_em = '2026-12-09T09:10:00-03:00', fim_da_vigencia_no_contrato = '2026-12-31',
    fim_da_vigencia_nos_aditivos = '2027-12-31', aditivos = 1, rescindido = 0
WHERE fonte = 'pncp' AND chave_origem = '11111111000111-2-000046/2025';
```

**Contrato de outra fonte desde 15/12/2026.** Palavras do Ramon, 12/12/2026: "Se é contrato, tem que ficar na mesma tabela dos outros contratos, diferenciando por fonte." O leitor do arquivo de um tribunal grava cada contrato também aqui, com a fonte dele na coluna `fonte` (hoje `tce_mg`, o Tribunal de Contas de Minas) e a chave do contrato naquela fonte em `chave_origem`. A linha do Portal e a linha do tribunal do mesmo contrato ficam as duas, e a tabela `comparacao_do_contrato_com_outra_fonte` liga uma à outra. O contrato de tribunal chega com as colunas que o arquivo tem (órgão, CNPJ do órgão achado na tabela `orgao`, cidade, objeto, valor, fornecedor, assinatura, vigência, tipo do instrumento, aditivos e rescisão), e as colunas sem par no arquivo ficam vazias (`esfera`, `poder`, `modalidade`, `processo`). A data de publicação no diário do órgão, que o arquivo traz só com o dia, entra na `publicada_em` como veio, com a hora 00:00 que o formato da coluna pede (`db.dia_em_coluna_de_hora`, em `contato/db.py`, que serve a qualquer fonte que só diz o dia), e a data futura, a antiga e a vazia não são mexidas. Desde a entrega seguinte, do mesmo dia, ele recebe a marca de produto como toda publicação, sem lista de fontes (`contato/marca.py`): o contrato cujo objeto casa com um termo do catálogo ganha linha em `contrato_potencial`, entra na fila da leitura pelo modelo e aparece na situação do órgão. A consulta da situação (`contato/situacao.py`) lê a coluna `rescindido_em` como a data em que o contrato rescindido acabou e lê `comparacao_do_contrato_com_outra_fonte` nos dois sentidos, pela chave primária e pelo índice `idx_comparacao_do_contrato_pela_outra_fonte`: entre as cópias ligadas vale a maior data de fim, e o par conta como um contrato só. Nenhuma migração nova foi precisa para isso. A contagem por fonte sai pela operação `contratos.contar_por_fonte` da Lambda banco.

```sql
SELECT fonte, etapa, COUNT(*) FROM publicacao GROUP BY fonte, etapa ORDER BY fonte, etapa;
```

### `progresso_da_leitura_por_data_e_fonte`

**O nome:** até 11/12/2026 a tabela se chamava `leitura_fonte`. O nome novo é escolha do Ramon, de 09/12/2026, e entrou na migração 0014. O nome antigo continua respondendo como visão (seção 4).

**O que guarda:** o registro de leitura. Cada linha é uma fonte, uma lista e um pedaço lido, com quantas publicações a fonte disse ter naquele pedaço, quantas o banco tinha na tabela `publicacao` na hora da leitura e quando a leitura aconteceu. No PNCP o pedaço é um dia da lista de compras de uma modalidade. Nasceu na migração 0006, em 08/12/2026.

- **Chave:** `fonte`, `lista` e `pedaco` (PK). Registrar o mesmo pedaço de novo troca os totais e o `lido_em`, e o `primeira_leitura_em` fica (`contato/publicacao.py`, `gravar_leituras`).
- **Quem conta:** o laço manda o `total_fonte`, e o banco conta o `total_gravado` na hora de gravar a linha, pelas publicações da mesma fonte, etapa e modalidade com `publicada_em` naquele dia. A compra que a migração 0010 copiou da tabela antiga de compras fica fora da conta enquanto nenhum leitor a regrava (ela está sem `situacao`, `modalidade_nome`, `esfera` e `poder`), porque com ela na conta o dia copiado parecia inteiro e a conferência do laço não o relia.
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

**O nome:** até 11/12/2026 a tabela se chamava `publicacao_produto`. O nome novo é escolha do Ramon, de 09/12/2026, e entrou na migração 0014. O nome antigo continua respondendo como visão (seção 4).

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

### `classificacao_do_contrato_potencial`

**O que guarda:** o que a leitura do objeto achou em cada contrato potencial. Cada linha diz, para uma publicação, um produto e o termo pelo qual ela foi lida, se o objeto é o produto (`produto_nosso`), o produto como parte de um sistema maior (`modulo`), serviço feito por pessoas (`servico_de_pessoas`) ou outra coisa (`fora`), e se quem leu ficou em dúvida. Nasceu na migração 0021, em 12/12/2026, e a primeira carga são as respostas da passada grande dos agentes da assinatura (5.445 contratos, 7.609 linhas).

- **Chave:** `fonte`, `chave_origem`, `produto` e `termo` (PK). O par `fonte` e `chave_origem` aponta para a tabela `publicacao` (FK), e a classificação some junto com a publicação apagada. A chave estrangeira não aponta para `contrato_potencial`, porque o recálculo dela apaga e regrava as linhas.
- **A dúvida:** `em_duvida` igual a 1 quer dizer que quem leu não teve certeza, e `classificacao` guarda o palpite. A classificação final regrava a mesma linha com `em_duvida` igual a 0 (decisão 973 do registro do Escritório). Enquanto a dúvida existir, o contrato não conta como "tem" e o órgão continua na lista alvo. O contrato em dúvida que já venceu conta como contrato vencido, e o que acaba em até 120 dias conta como vence, os dois com a anotação de dúvida (frase do Ramon de 13/12/2026, em `contato/situacao.py`).
- **O par sem linha:** o par de contrato e produto de `contrato_potencial` que ainda não tem linha aqui é o contrato ainda não lido. Desde 13/12/2026 a consulta da situação trata esse contrato como dúvida, com a origem `objeto_ainda_nao_lido` no campo `origem_da_duvida` (a dúvida de quem leu sai com a origem `leitura_em_duvida`), porque o termo de busca é só a rede e nenhum termo decide sozinho que o órgão tem o produto (decisões 986 e 987 do registro do Escritório). Com a tabela vazia, nenhum contrato conta como "tem". A compra aberta sem linha aqui vale como "comprando agora", e a compra com linha recebe o tratamento do contrato com a mesma resposta (dúvida com a origem `leitura_em_duvida`, critério de prioridade baixa ou fora).
- **Escreve:** a operação `classificacoes.gravar` da Lambda banco (`contato/classificacao_do_contrato.py`, `gravar`), até 500 itens por pedido, numa transação, com teto de 10 segundos por comando. O item que já existe é regravado, e o item sem publicação fica de fora e é contado. A carga da leitura grande (`carregar_passada_grande`, no mesmo arquivo) grava as 7.609 respostas que vão no pacote (`contato/dados/classificacao_da_passada_grande_2026-12-12.jsonl`, 72 em dúvida), em lotes de 500, um por vez, sem regravar a linha que já existe. Ela roda na nuvem pela operação `carregar_classificacao` da função da migração (`contato/lambdas/migracao.py`), que o workflow da publicação chama depois da migração. **Lê:** a consulta da situação de cada órgão (`contato/situacao.py`), pelo mesmo termo que achou o contrato.
- **A leitura diária pelo modelo da nuvem (13/12/2026):** a operação `classificacoes.sem_resposta` da Lambda banco lê os pares de `contrato_potencial` que ainda não têm linha aqui com a versão vigente do critério (o contrato e a compra em andamento), uma página de até 500 por pedido, e a operação `classificacoes.gravar_do_modelo` grava as respostas do modelo com a `origem` igual a `modelo_da_nuvem` e a `classificada_por` igual a `modelo-da-nuvem-haiku-4-5`. A resposta que o modelo não decidiu entra com `em_duvida` igual a 1, `classificacao` igual a `fora` e o motivo começando por "o modelo da nuvem não decidiu". Essa gravação nunca regrava a linha que já tem a mesma `versao_do_criterio`. A linha com a `origem` igual a `pessoa_com_modelo_forte` (a resposta de uma pessoa com o modelo forte dela) nunca volta para a fila e nunca é regravada pelo modelo, com qualquer versão do critério. Quem chama as duas é a função `carga-mapa-leitura-do-modelo` (`carga_mapa/leitura_do_modelo.py`), um pedido por vez.
- **A dúvida que a pessoa resolve (13/12/2026):** a operação `classificacoes.duvidas_abertas` da Lambda banco (`contato/duvidas_da_classificacao.py`, `abertas`) lê as linhas com `em_duvida` igual a 1, junta o órgão e o objeto de `publicacao` e devolve páginas de até 500 no formato do lote que a pessoa relê com o modelo dela, com a versão e o texto do critério. Ela só lê. A operação `classificacoes.resolver_duvidas` (`resolver`, no mesmo arquivo) recebe até 500 respostas da pessoa (id `produto|termo|chave`, modelo, categoria, motivo e `versao_do_criterio`) e grava pela mesma gravação de `classificacoes.gravar`, com `origem` igual a `pessoa_com_modelo_forte`, `classificada_por` com o nome do modelo dela e `em_duvida` igual a 0, ou 1 quando ela também não decide. Só o par que já tem linha é gravado, e nenhuma linha é apagada. Como a chave é uma linha por contrato, produto e termo, a resposta da pessoa troca a do modelo na linha: a operação devolve a linha como estava antes, e a rodada da nuvem (`carga_mapa/duvidas.py`) guarda isso no recibo do arquivo, no bucket. A tabela não tem histórico próprio.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | A fonte da publicação lida | `pncp` | obrigatório, o mesmo valor da linha de `publicacao` |
| `chave_origem` | TEXT | A chave da publicação lida dentro da fonte | `11111111000111-2-000321/2026` | obrigatório, e junto com a `fonte` é uma linha de `publicacao` |
| `produto` | TEXT | O identificador do produto no catálogo | `rpps` | obrigatório, em letras minúsculas, números e sublinhado, com 2 caracteres ou mais |
| `termo` | TEXT | O termo de busca pelo qual o contrato foi lido | `gestão previdenciária` | obrigatório, texto não vazio |
| `classificacao` | TEXT | O que a leitura do objeto achou | `modulo` | `produto_nosso`, `modulo`, `servico_de_pessoas` ou `fora` |
| `em_duvida` | INTEGER | Se quem leu ficou em dúvida | `0` | `1` em dúvida até a classificação final, `0` sem dúvida |
| `motivo` | TEXT | O motivo curto que quem leu escreveu | `sistema de gestão inteiro conta como módulo` | texto, ou nulo |
| `classificada_por` | TEXT | Quem classificou | `agente-haiku` | obrigatório, em letras minúsculas, números, hífen e sublinhado |
| `classificada_em` | TEXT | Quando a linha foi gravada pela última vez | `2026-12-12T16:30:00-03:00` | data e hora, obrigatório |
| `versao_do_criterio` | TEXT | A versão do texto do critério que valia na leitura (a constante `VERSAO` de `contato/criterio_da_classificacao.py`, migração 0022) | `2026-12-13` | obrigatório, uma data com ponto e número opcionais, e a gravação só aceita versão que está no arquivo do critério |
| `origem` | TEXT | De onde a resposta veio (migração 0022) | `passada_grande` | obrigatório, em letras minúsculas, números e sublinhado. A carga da leitura grande usa `passada_grande`, `passada_grande_com_a_decisao_982` e `releitura_das_duvidas`, e a leva grande de 13/12/2026 entra com as mesmas origens |

```sql
INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, objeto, lido_em, atualizado_em)
VALUES ('pncp', '11111111000111-2-000321/2026', 'contrato', '11111111000111', 'INSTITUTO DE PREVIDENCIA DE EXEMPLOPOLIS',
        'Licença de sistema de gestão previdenciária com módulo de atendimento', '2026-12-08T15:40:00-03:00',
        '2026-12-08T15:40:00-03:00');

INSERT INTO classificacao_do_contrato_potencial (fonte, chave_origem, produto, termo, classificacao, em_duvida, motivo,
                                                 classificada_por, classificada_em, versao_do_criterio, origem)
VALUES ('pncp', '11111111000111-2-000321/2026', 'rpps', 'gestão previdenciária', 'modulo', 0,
        'sistema de gestão inteiro conta como módulo', 'agente-haiku', '2026-12-12T16:30:00-03:00', '2026-12-13',
        'passada_grande');
```

### `contrato_do_tribunal_de_contas_de_minas`

**O que guarda:** cada contrato que as 853 cidades de Minas declararam ao Tribunal de Contas de Minas (TCE-MG) e que o Tribunal publica em dadosabertos.tce.mg.gov.br, um pacote por ano. É a segunda fonte de contratos da base, ao lado do Portal Nacional (`publicacao`, fonte `pncp`). Nasceu na migração 0019, em 12/12/2026, com o nome na regra do Ramon de 09/12/2026 ("O nome da tabela tem que dizer, em linguagem humana e natural, do que se trata."). Todo contrato do arquivo entra, de qualquer assunto (Ramon, 10/12/2026: "É captar tudo e filtrar pelo que temos interesse. Vamos precisar dos outros contratos mais para frente."), e a comparação com o Portal fica escrita na própria linha.

- **Chave:** `numero_sequencial_no_tribunal` (PK), o `seq_contrato` do SICOM, único no estado. Carregar o mesmo arquivo de novo atualiza a linha e não cria outra. Não há chave estrangeira: o CNPJ do órgão vem da tabela `orgao` por valor (cidade e tipo), e o Tribunal não publica o CNPJ.
- **De onde vem cada coluna:** o programa `contato/tce_mg.py` lê, do zip de cada cidade, o `contratos.csv` (o contrato), o `termoContrato.csv` (os aditivos: a contagem e o maior novo término), o `resContrato.csv` (a rescisão), o `contContrato.csv` (o fornecedor, só quando o documento é CNPJ) e, do pacote de órgãos do mesmo ano, o `orgao.csv` (o nome e o tipo do órgão). O signatário, o representante e o `orgaoResp.csv` nunca são lidos, porque são dado de pessoa.
- **Escreve:** a operação `contratos_do_tribunal.gravar` da Lambda banco, chamada pela carga no Mac (`python -m contato.tce_mg carregar`), em lotes de 200, Desde 15/12/2026 nenhum programa escreve as quatro colunas da comparação, que ficam como o registro da rodada de 12 e 13/12/2026: o resultado novo vai para a tabela `comparacao_do_contrato_com_outra_fonte`. **Lê:** a operação `contratos_do_tribunal.levar_para_a_tabela_comum`, que leva o contrato para a `publicacao` e copia o resultado antigo para a tabela da comparação quando o contrato ainda não tem linha lá.
- **A comparação:** procura na `publicacao` o contrato do mesmo CNPJ de órgão e do mesmo fornecedor (a matriz e a filial valem como o mesmo) assinado com até 31 dias de diferença, e casa pelo valor (até 1% de diferença, régua `mesmo_valor`) ou pelo objeto (pelo menos 5 palavras em comum e 80% das palavras do texto mais curto, régua `mesmo_objeto`). Quando um dos lados veio sem fornecedor, o valor e o objeto têm de bater juntos. O contrato de órgão que não está no mapa (`orgao`) chega sem CNPJ e, desde 15/12/2026, é procurado pela cidade e pelo fornecedor, com réguas mais apertadas (`casar_sem_cnpj`, em `contato/comparacao_entre_fontes.py`).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `numero_sequencial_no_tribunal` | TEXT | O número do contrato no SICOM (`seq_contrato`), a chave | `3979694` | obrigatório, só dígitos, único |
| `ano_do_exercicio` | INTEGER | O ano do pacote em que o contrato veio | `2026` | obrigatório, entre 2000 e 2100 |
| `codigo_ibge_da_cidade` | TEXT | A cidade, pelo código IBGE de 7 dígitos (`cod_municipio`) | `3144409` | obrigatório, 7 dígitos |
| `numero_sequencial_do_orgao` | TEXT | A chave do órgão no SICOM (`seq_orgao`) | `1332` | obrigatório, texto não vazio |
| `codigo_do_orgao_na_cidade` | TEXT | O número do órgão dentro da cidade (`cod_orgao`) | `01` | texto ou nulo |
| `nome_do_orgao` | TEXT | O nome do órgão no arquivo de órgãos do ano | `PREFEITURA MUNICIPAL DE NATÉRCIA` | texto ou nulo |
| `tipo_do_orgao_no_tribunal` | TEXT | O tipo como o Tribunal escreve | `02 - PREFEITURA MUNICIPAL` | texto ou nulo |
| `tipo_do_orgao` | TEXT | O tipo no vocabulário da tabela `orgao` | `prefeitura` | `prefeitura`, `camara` ou `outro` |
| `cnpj_do_orgao` | TEXT | O CNPJ do órgão, achado na tabela `orgao` pela cidade e pelo tipo | `18188243000111` | 14 caracteres, ou nulo quando o órgão não está no mapa |
| `numero_do_contrato` | TEXT | O número que o órgão deu ao contrato | `22` | texto ou nulo |
| `ano_do_contrato` | INTEGER | O ano do número do contrato | `2026` | inteiro ou nulo |
| `origem_do_contrato` | TEXT | Se veio de licitação, dispensa ou inexigibilidade (`dsc_decorrentelicitacao`) | `3 - DISPENSA OU INEXIGIBILIDADE` | texto ou nulo |
| `tipo_do_processo` | TEXT | O tipo do processo de compra (`dsc_tipo_processo`) | `2 - INEXIGIBILIDADE` | texto ou nulo |
| `natureza_do_objeto` | TEXT | Obra, compra e serviço (`dsc_naturezaobjeto`) | `2 - COMPRAS E SERVIÇOS` | texto ou nulo |
| `objeto` | TEXT | O objeto do contrato, como o órgão escreveu | `CONTRATACAO DE EMPRESA PARA APRESENTACAO DA DUPLA...` | obrigatório |
| `tipo_do_instrumento` | TEXT | O tipo do instrumento (`tipo_instrumento`) | `CONTRATO` | texto ou nulo (vazio na maioria das linhas) |
| `assinado_em` | TEXT | A data da assinatura | `2026-02-06` | data ou nulo |
| `vigencia_inicio` | TEXT | O começo da vigência | `2026-02-06` | data ou nulo |
| `vigencia_fim` | TEXT | O fim da vigência no contrato | `2026-12-31` | data ou nulo |
| `fim_da_vigencia_pelos_aditivos` | TEXT | O maior novo término entre os aditivos | `2027-06-30` | data ou nulo |
| `quantidade_de_aditivos` | INTEGER | Quantas linhas de aditivo o contrato tem | `1` | obrigatório, 0 ou mais |
| `rescindido_em` | TEXT | A data da rescisão, quando há | `2026-09-15` | data ou nulo |
| `publicado_em` | TEXT | A data de publicação declarada | `2026-03-09` | data ou nulo |
| `veiculo_de_publicacao` | TEXT | Onde o órgão publicou | `EXTRATO DE PUBLICACAO DE CONTRATO` | texto ou nulo |
| `valor_do_contrato` | REAL | O valor do contrato, em reais | `100000` | número sem sinal ou nulo |
| `valor_empenhado` | REAL | O valor empenhado declarado | `0` | número sem sinal ou nulo |
| `valor_pago` | REAL | O valor pago declarado | `0` | número sem sinal ou nulo |
| `cnpj_do_fornecedor` | TEXT | O CNPJ do contratado, só quando o documento é CNPJ | `44420116000155` | 14 caracteres ou nulo |
| `nome_do_fornecedor` | TEXT | O nome do contratado, só quando ele tem CNPJ | `FUTURE PRODUCOES ARTISTICAS LTDA` | texto ou nulo |
| `unidade_codigo` | TEXT | O código da unidade (secretaria) que assinou o contrato (`cod_unidade`), com 5 dígitos como o cadastro de unidades escreve (migração 0027, 18/12/2026) | `02005` | texto ou nulo (nulo nas linhas gravadas antes da 0027, até a próxima carga) |
| `unidade` | TEXT | O nome da unidade, no cadastro de unidades do mesmo órgão (`orgaoUnidade.csv`, `dsc_unidade`) | `SECRETARIA MUNICIPAL DE SAUDE` | texto, ou nulo quando o código não está no cadastro |
| `data_do_arquivo` | TEXT | O dia do download (a pasta `dt=`) que escreveu a linha pela última vez. Desde 16/12/2026 a carga da nuvem não regrava o contrato que veio igual, e a linha dele fica com a data antiga | `2026-12-11` | obrigatório, data |
| `publicacao_do_portal_que_corresponde` | TEXT | A `chave_origem` da `publicacao` (fonte `pncp`) que a comparação casou | `18188243000111-2-000022/2026` | texto ou nulo |
| `resultado_da_comparacao_com_o_portal` | TEXT | O que a comparação achou | `portal_nao_tem` | `portal_tem`, `portal_nao_tem`, `orgao_sem_cnpj`, ou nulo no contrato ainda não comparado |
| `regra_que_casou` | TEXT | A régua que casou, quando casou | `mesmo_valor` | `mesmo_valor`, `mesmo_objeto` ou nulo |
| `comparado_em` | TEXT | Quando a comparação rodou | `2026-12-12T10:00:00-03:00` | data e hora ou nulo |
| `lido_em` | TEXT | A primeira gravação da linha | `2026-12-12T09:50:00-03:00` | data e hora, obrigatório |
| `atualizado_em` | TEXT | A última gravação da linha | `2026-12-12T09:50:00-03:00` | data e hora, obrigatório |

```sql
INSERT INTO contrato_do_tribunal_de_contas_de_minas (numero_sequencial_no_tribunal, ano_do_exercicio, codigo_ibge_da_cidade,
  numero_sequencial_do_orgao, codigo_do_orgao_na_cidade, nome_do_orgao, tipo_do_orgao_no_tribunal, tipo_do_orgao, cnpj_do_orgao,
  numero_do_contrato, ano_do_contrato, origem_do_contrato, natureza_do_objeto, objeto, assinado_em, vigencia_inicio, vigencia_fim,
  quantidade_de_aditivos, publicado_em, valor_do_contrato, cnpj_do_fornecedor, nome_do_fornecedor, data_do_arquivo,
  resultado_da_comparacao_com_o_portal, comparado_em, lido_em, atualizado_em)
VALUES ('3979694', 2026, '3144409', '1332', '01', 'PREFEITURA MUNICIPAL DE NATÉRCIA', '02 - PREFEITURA MUNICIPAL', 'prefeitura',
  '18188243000111', '22', 2026, '3 - DISPENSA OU INEXIGIBILIDADE', '2 - COMPRAS E SERVIÇOS',
  'CONTRATACAO DE EMPRESA PARA APRESENTACAO DA DUPLA DOUGLAS E VINICIUS', '2026-02-06', '2026-02-06', '2026-12-31', 0,
  '2026-03-09', 100000, '44420116000155', 'FUTURE PRODUCOES ARTISTICAS LTDA', '2026-12-11', 'portal_nao_tem',
  '2026-12-12T10:00:00-03:00', '2026-12-12T09:50:00-03:00', '2026-12-12T09:50:00-03:00');

-- Quantos contratos do Tribunal o Portal tem e não tem, por cidade.
SELECT codigo_ibge_da_cidade, resultado_da_comparacao_com_o_portal, COUNT(*) AS contratos
FROM contrato_do_tribunal_de_contas_de_minas
GROUP BY 1, 2
ORDER BY 1, 2;
```

### `comparacao_do_contrato_com_outra_fonte`

**O que guarda:** o resultado de comparar o contrato de uma fonte com os contratos de outra fonte, uma linha por contrato comparado e por fonte procurada. Quando a outra fonte tem o mesmo contrato, a linha traz a chave dele lá, e é isso que liga as duas linhas da `publicacao`. Nasceu na migração 0023, em 15/12/2026, com a decisão do Ramon: "Quando duas fontes trazem o mesmo contrato, as duas linhas ficam e são ligadas uma à outra." É o lugar das três colunas da comparação com o Portal que nasceram na tabela do arquivo do Tribunal de Contas de Minas (o resultado, a linha correspondente e a regra que casou), agora sem nome de fonte na coluna.

- **Chave:** `fonte`, `chave_origem` e `outra_fonte` (PK). Comparar de novo o mesmo contrato com a mesma fonte troca a linha. O contrato sem linha aqui ainda não foi comparado com aquela fonte.
- **Sem chave estrangeira, de propósito:** a ligação com a `publicacao` é por valor, nos dois lados, e a comparação pode ser gravada antes de o contrato chegar à tabela comum.
- **Escreve:** a peça única da comparação (`contato/comparacao_entre_fontes.py`), pela operação `contratos.comparar_entre_fontes` da Lambda banco, uma transação por fatia. A operação `contratos_do_tribunal.levar_para_a_tabela_comum` copia o resultado da rodada de 12 e 13/12/2026 só para o contrato que ainda não tem linha aqui. **Lê:** a fila do modelo (`contato/classificacao_do_contrato.py`, que segura o contrato de fonte da lista `PARES` até ele ter a linha dele aqui, em todos os pares da fonte), a conferência de vencimento (`contato/situacao.py`) e a contagem `contratos.contar_por_fonte` (`contato/contrato_entre_fontes.py`).

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | A fonte do contrato comparado, como na coluna `fonte` da `publicacao` | `tce_mg` | obrigatório, em letras minúsculas, números e sublinhado |
| `chave_origem` | TEXT | A chave do contrato comparado dentro da fonte dele | `4026477` | obrigatório |
| `outra_fonte` | TEXT | A fonte onde o mesmo contrato foi procurado | `pncp` | obrigatório, diferente da `fonte` |
| `resultado` | TEXT | O que a comparação achou | `tem` | `tem` (a outra fonte tem o mesmo contrato), `nao_tem` (foi procurado e não foi achado) ou `orgao_sem_cnpj` (o órgão não tem CNPJ, o contrato também veio sem a cidade, o fornecedor ou a data, e por isso não foi procurado) |
| `chave_origem_na_outra_fonte` | TEXT | A chave do mesmo contrato na outra fonte: a ligação entre as duas linhas | `11111111000111-2-000046/2025` | texto, só com o resultado `tem`, ou nulo |
| `regra_que_casou` | TEXT | A régua que achou o mesmo contrato | `mesmo_valor` | `mesmo_valor`, `mesmo_objeto`, ou nulo |
| `comparado_em` | TEXT | Quando a comparação rodou | `2026-12-15T10:00:00-03:00` | data e hora, obrigatório |

```sql
-- As duas linhas do mesmo contrato, lado a lado.
SELECT a.fonte, a.chave_origem, a.vigencia_fim, b.fonte AS outra_fonte, b.chave_origem AS chave_na_outra, b.vigencia_fim AS fim_na_outra
  FROM comparacao_do_contrato_com_outra_fonte c
  JOIN publicacao a ON a.fonte = c.fonte AND a.chave_origem = c.chave_origem
  JOIN publicacao b ON b.fonte = c.outra_fonte AND b.chave_origem = c.chave_origem_na_outra_fonte
 WHERE c.resultado = 'tem' LIMIT 20;
```

### `termo_do_contrato`

**O que guarda:** o aditivo e a rescisão de contrato de qualquer fonte, uma linha por termo, com a fonte na linha. Nasceu na migração 0024, em 15/12/2026, com a decisão do Ramon do mesmo dia: "O aditivo de qualquer fonte mora num lugar só, também com a fonte na linha." A rescisão entrou no mesmo lugar ("5- Entra."), com o contrato rescindido valendo como encerrado na data da rescisão.

- **Chave:** `fonte`, `tipo` e `chave_origem` (PK). Gravar de novo o mesmo termo troca a linha.
- **Sem chave estrangeira, de propósito:** o termo liga ao contrato por valor (`fonte` e `chave_origem_do_contrato` contra `fonte` e `chave_origem` da `publicacao`), e entra antes de o contrato chegar. O termo sem contrato fica guardado e é ligado quando o contrato chega.
- **A ligação:** a cada gravação, `contato/termo_do_contrato.py` (`ligar`) refaz na `publicacao` o fim pelos aditivos, a contagem de aditivos, se foi rescindido e a data da rescisão, com os termos de todos os anos. A data que vale entre vários aditivos é a maior (`DATA_QUE_VALE_ENTRE_OS_ADITIVOS`), e a data fica como veio, sem teto.
- **Escreve:** o leitor de cada fonte, pela operação `termos_do_contrato.gravar` da Lambda banco (hoje o leitor de tribunal, `contato/tce_mg.py`). **Lê:** as contagens `termos_do_contrato.contar` e `contratos_do_tribunal.contar_termos`, e, desde 16/12/2026, a operação `termos_do_contrato.gravar_contratos_sem_o_original`, que decide pelos termos já gravados se o contrato que só veio em aditivo conta.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | A fonte que entregou o termo, como na coluna `fonte` da `publicacao` | `tce_mg` | obrigatório |
| `tipo` | TEXT | O que o termo é | `aditivo` | `aditivo` ou `rescisao` |
| `chave_origem` | TEXT | A chave do termo dentro da fonte | `8152452` | obrigatório |
| `chave_origem_do_contrato` | TEXT | A chave do contrato dentro da fonte, a `chave_origem` dele na `publicacao` | `4026477` | obrigatório, com ou sem linha na `publicacao` |
| `numero` | TEXT | O número que o órgão deu ao termo | `1` | texto ou nulo |
| `tipo_na_fonte` | TEXT | O tipo do termo nas palavras da fonte | `7 - ALTERAÇÃO DE PRAZO DE VIGENCIA` | texto ou nulo |
| `alteracao_de_valor` | TEXT | O que o termo fez com o valor, nas palavras da fonte | `1 - ACRESCIMO DE VALOR` | texto ou nulo |
| `valor` | DOUBLE PRECISION | O valor do termo | `10239.43` | número sem sinal ou nulo |
| `assinado_em` | TEXT | A data da assinatura do termo | `2026-10-09` | data ou nulo |
| `novo_fim_da_vigencia` | TEXT | A data nova de fim que o aditivo dá ao contrato, como veio da fonte | `2027-12-31` | data, só no aditivo, ou nulo no aditivo que não muda o prazo |
| `rescindido_em` | TEXT | A data da rescisão | `2026-09-15` | data, só na rescisão, ou nulo |
| `ano_do_arquivo` | INTEGER | O ano do arquivo em que a fonte entregou o termo | `2026` | de 2000 a 2100, ou nulo na fonte que não entrega por ano |
| `lido_em` | TEXT | Quando o termo foi gravado pela primeira vez | `2026-12-15T10:00:00-03:00` | data e hora, obrigatório |
| `atualizado_em` | TEXT | Quando o termo foi gravado pela última vez | `2026-12-15T10:00:00-03:00` | data e hora, obrigatório |

```sql
-- Os termos de um contrato, de todos os anos, ao lado do que a ligação escreveu na publicacao.
SELECT t.tipo, t.chave_origem, t.ano_do_arquivo, t.novo_fim_da_vigencia, t.rescindido_em,
       p.fim_da_vigencia_nos_aditivos, p.aditivos, p.rescindido, p.rescindido_em AS rescisao_no_contrato
  FROM termo_do_contrato t
  LEFT JOIN publicacao p ON p.fonte = t.fonte AND p.chave_origem = t.chave_origem_do_contrato
 WHERE t.fonte = 'tce_mg' AND t.chave_origem_do_contrato = '4026477';
```

### `palavras_da_publicacao`

**O que guarda:** as palavras do objeto de cada publicação, já normalizadas, para a busca de compra e contrato parecidos (`contato/compra_parecida_na_captacao.py`, operação `compras_parecidas.buscar` da Lambda banco) achar as candidatas sem refazer a normalização do objeto e sem ler a linha larga da `publicacao`. Nasceu na migração 0029, em 20/12/2026, com o critério do Ramon do mesmo dia: "uma busca deve levar até 2 segundos. Preferencialmente menos de 1 segundo." Nas 3,4 milhões de linhas de teste, os 9 casos do gabarito da busca de fora levaram de 26 a 352 ms com ela, contra 53 a 3.014 ms lendo a `publicacao` pelo índice da 0028.

- **Chave:** `fonte` e `chave_origem` (PK), as mesmas da `publicacao`. Uma linha por publicação.
- **Só a linha que a busca pode devolver tem vetor:** a publicação não cancelada de município (`esfera` M), federal (F) ou do Tribunal de Contas de Minas leva `data` e `vetor`. As outras ficam só com a chave, para o gatilho e o preenchimento da migração nunca brigarem pela mesma linha.
- **Gravada na ordem da data:** o preenchimento da migração grava da data mais antiga para a mais nova, e a publicação nova entra no fim. A busca lê as candidatas da mais nova para a mais velha, e com as datas vizinhas lado a lado no disco essa leitura anda em sequência.
- **O sinal de pronta:** o comentário da tabela. A migração grava `preenchida e conferida pela migração 0029` depois de conferir que toda linha da `publicacao` tem a sua linha aqui, e o texto final (`PALAVRAS_PRONTAS`) depois dos dois índices. Com outro comentário, ou sem a tabela, a busca lê a `publicacao` pelo índice da 0028, com o mesmo resultado, e devolve `palavras_guardadas` falso.
- **Escreve:** só os três gatilhos da `publicacao` (inserir e apagar, mudar o objeto, a data, o cancelamento, a esfera ou a chave, e esvaziar), com os direitos do dono do banco. O reenvio sem mudança não chama o gatilho. Ninguém grava aqui direto. **Lê:** a busca de compra parecida, com o usuário restrito (`carga_mapa/permissoes.py`, lista `LEITURA`).
- **Índices:** o GIN do `vetor` e o da `data` (decrescente, com a `chave_origem`), os dois só nas linhas com vetor.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | A fonte da publicação, como na `publicacao` | `pncp` | obrigatório |
| `chave_origem` | TEXT | A chave da publicação dentro da fonte, como na `publicacao` | `18715508000131-1-000052/2026` | obrigatório |
| `data` | TEXT | A data da busca: a da publicação, ou a da assinatura quando não há publicação | `2026-06-01T10:00:00-03:00` | data, ou nulo na linha que a busca não devolve |
| `vetor` | TSVECTOR | As palavras do objeto no radical do dicionário português, sem as posições: `strip(to_tsvector('portuguese', normaliza_busca(objeto)))` | `'limpez' 'piscin'` | vetor, ou nulo na linha que a busca não devolve |

```sql
-- As publicações mais novas que têm limpeza e piscina no objeto, pela tabela das palavras, com o objeto ao lado.
SELECT p.fonte, p.chave_origem, s.data, p.objeto
  FROM palavras_da_publicacao s
  JOIN publicacao p ON p.fonte = s.fonte AND p.chave_origem = s.chave_origem
 WHERE s.vetor @@ to_tsquery('portuguese', 'limpeza & piscina')
 ORDER BY s.data DESC LIMIT 20;
```

### `indice_da_busca_controle`

**O que guarda:** uma linha, com o lado em uso do índice próprio da busca de compra parecida (`contato/indice_da_busca.py`, migração 0033, de 23/12/2026). A base fica no lado 1 ou 2, e o que mudou depois da montagem no 3 ou 4. O número no fim do nome das outras tabelas é o lado. Tudo se monta de novo a partir da `publicacao`.

- **Escreve:** só o job `contato/jobs/indice_da_busca.py`, na carga diária. Com `base` vazia a busca usa o caminho da migração 0029.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | Sempre 1 | `1` | 1 |
| `base` | INTEGER | O lado da base em uso | `1` | 1, 2 ou nulo (não montada) |
| `novidade` | INTEGER | O lado das novidades em uso | `3` | 3, 4 ou nulo (nenhuma) |
| `base_montada_em` | TEXT | Quando a base foi montada | `2026-12-23T06:25:00-03:00` | hora ou nulo |
| `novidade_em` | TEXT | A última rodada | `2026-12-24T06:03:00-03:00` | hora ou nulo |

### `indice_da_busca_fila`

**O que guarda:** as publicações que mudaram desde a última rodada do índice da busca.

- **Escreve:** os gatilhos da `publicacao`, com os direitos do dono do banco. O job tira a linha que ele leu.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | A fonte da publicação | `pncp` | obrigatório |
| `chave_origem` | TEXT | A chave da publicação na fonte | `18715508000131-1-000052/2026` | obrigatório |
| `vez` | BIGINT | O número da anotação, que troca a cada mudança | `812` | obrigatório |

### `indice_da_busca_palavra`

**O que guarda:** para cada palavra e bloco de dias, as posições das publicações que têm a palavra. São quatro tabelas, uma por lado.

- **Escreve:** só o job, no lado parado.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `palavra` | TEXT | A lista e a palavra: `r` escolhe a candidata, `s` e `f` dão a nota | `rpiscin` | obrigatório |
| `bloco` | INTEGER | O bloco de dias, do mais novo para o mais velho | `0` | 0 em diante |
| `n` | INTEGER | Quantas posições | `311` | negativo quando a lista é a mesma do radical |
| `posicoes` | BYTEA | As posições: 4 bytes cada, ou um bit por publicação do bloco | `\x05000000` | bytes |

### `indice_da_busca_bloco`

**O que guarda:** os dados de cada bloco de dias, com um valor por posição nas colunas de bytes. São quatro tabelas, uma por lado.

- **Escreve:** só o job, no lado parado.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `bloco` | INTEGER | O número do bloco | `0` | 0 em diante |
| `n` | INTEGER | Quantas publicações tem | `65210` | 1 em diante |
| `dias` | INTEGER[] | Os dias do bloco, do mais novo para o mais velho | `{20261222,20261221}` | AAAAMMDD |
| `inicios` | INTEGER[] | A primeira posição de cada dia | `{0,8179}` | posições |
| `tipo` | BYTEA | 1 byte por posição: o grupo vezes 2, mais 1 no contrato e mais 8 na que a base já tinha | `\x03` | bytes |
| `momento` | BYTEA | 8 bytes por posição: a data e a hora como número | `\x00` | bytes |
| `chave` | BYTEA | 8 bytes por posição: o resumo da fonte e da chave | `\x00` | bytes |

### `indice_da_busca_posicao`

**O que guarda:** qual publicação está em cada posição. São quatro tabelas, uma por lado.

- **Escreve:** só o job, no lado parado.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `bloco` | INTEGER | O número do bloco | `0` | 0 em diante |
| `pos` | INTEGER | A posição no bloco | `5` | 0 em diante |
| `compra` | BIGINT | O resumo da compra, igual em todos os contratos dela | `2854433907103729698` | obrigatório |
| `fonte` | TEXT | A fonte da publicação | `pncp` | obrigatório |
| `chave_origem` | TEXT | A chave da publicação na fonte | `18715508000131-1-000052/2026` | obrigatório |

### `indice_da_busca_compra`

**O que guarda:** onde estão as publicações de cada compra, com umas 80 publicações por linha. São quatro tabelas, uma por lado.

- **Escreve:** só o job, no lado parado.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `primeira` | BIGINT | O menor resumo de compra da linha | `-2666376668001902650` | obrigatório |
| `onde` | BYTEA | 22 bytes por publicação: a compra, o momento, o bloco e a posição | `\x00` | bytes |

### `indice_da_busca_raridade`

**O que guarda:** quantas publicações têm cada palavra. São quatro tabelas, uma por lado, e a das novidades conta só a publicação que a base não tinha.

- **Escreve:** só o job, no lado parado.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `palavra` | TEXT | O radical da palavra | `piscin` | obrigatório |
| `df` | INTEGER | Quantas publicações têm a palavra | `5120` | 1 em diante |

### `indice_da_busca_trocada`

**O que guarda:** as posições da base que a novidade substituiu ou que saíram da busca. São duas tabelas, dos lados 3 e 4.

- **Escreve:** só o job, no lado parado.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `bloco` | INTEGER | O número do bloco da base | `0` | 0 em diante |
| `mapa` | BYTEA | Um bit por posição do bloco | `\x01` | bytes |

## 4. As visões

Uma visão é uma consulta guardada com nome de tabela. Ela aparece no DBeaver na pasta "Views", responde a `SELECT` como uma tabela e não guarda dado: toda leitura recalcula das tabelas. Ninguém grava numa visão, com a exceção das cinco visões de nome antigo, no fim desta seção, que repassam a gravação para a tabela de nome novo.

### `destino`

**O que mostra:** cada porta numa linha, com o dono resolvido, o órgão, a cidade e a UF. É a visão que poupa os JOINs de toda pergunta de "quem" e "onde".

- **Lê de:** `forma_de_contato`, `pessoa`, `orgao` e `municipio`.
- **Quem usa:** as consultas da seção 6.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `porta_id` | INTEGER | `forma_de_contato.id` | `2` | |
| `canal` | TEXT | `forma_de_contato.canal` | `email` | os de `forma_de_contato` |
| `endereco` | TEXT | `forma_de_contato.endereco` | `ana.exemplo@exemplopolis.mg.gov.br` | |
| `setor` | TEXT | `forma_de_contato.setor` | `atendimento` | os de `forma_de_contato` |
| `origem` | TEXT | `forma_de_contato.origem` | `dom_amm` | |
| `ordem` | INTEGER | `forma_de_contato.ordem` | `2` | |
| `porta_estado` | TEXT | `forma_de_contato.estado` | `por_tentar` | os de `forma_de_contato` |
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

- **Lê de:** `historico_de_execucao_dos_programas_com_custo_e_erro` e `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`.
- **Quem usa:** `contato/heartbeat.py`.
- **Uma rodada que morreu no meio** fica `rodando` em `historico_de_execucao_dos_programas_com_custo_e_erro` e não conta como falha aqui. O guarda a acha por `estado = 'rodando'` com `inicio` antigo.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `job` | TEXT | O nome do job | `vazio` | |
| `instancia` | TEXT | A dona do banco, lida de `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` | `venda` | `venda`, `partido` |
| `ultima_ok` | TEXT | O `fim` da última rodada `ok` | `2026-12-05T06:50:01-03:00` | nulo se nunca deu certo |
| `ultima_falha` | TEXT | O `fim` da última rodada `falhou` | `2026-12-04T06:50:02-03:00` | nulo se nunca falhou |
| `falhas_seguidas` | INTEGER | Rodadas `falhou` depois da última `ok` | `0` | 0 ou mais |

```sql
SELECT job, instancia, ultima_ok, ultima_falha, falhas_seguidas FROM heartbeat;
```

### `calendario_cidade`

**O que mostra:** para cada cidade com onda, a segunda-feira da semana de venda, o fim da janela de venda e a data em que o partido pode chegar aos vereadores dela (desenho A.6.1).

- **Lê de:** `municipio` (`nota` e `onda`) e `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` (`calendario.inicio_onda_1`).
- **A segunda-feira:** a data de `calendario.inicio_onda_1` vira a segunda-feira daquela semana (`2026-12-01`, uma terça, dá `2026-11-30`). Sem a chave em `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` a visão sai vazia, e por isso a migração grava `2026-11-30`, a data do roadmap.
- **A conta:** a semana de venda é a segunda da onda 1 mais 7 dias por onda. A janela vai até a sexta da oitava semana seguinte (60 dias depois da segunda). O partido libera 90 dias depois do fim da janela. Para a onda 1 de 30/11/2026: janela até 29/01/2027 e partido em 29/04/2027, as mesmas datas da tarefa 10.2.
- **Os dois bancos dão a mesma ordem** porque a `nota` e a `onda` saem da mesma função sobre os mesmos arquivos públicos, e nada passa da venda ao partido.
- **Quem usa:** nenhum programa hoje.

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

### Os cinco nomes antigos, como visão

As cinco fichas abaixo são dos nomes que as tabelas tinham até 11/12/2026. Cada uma mostra as mesmas linhas e as mesmas colunas da tabela de nome novo. As cinco visões nasceram na migração 0014, junto com a troca dos nomes, e saem numa migração seguinte. Antes de apagá-las, a versão instalada no Mac precisa ser a desta mudança ou mais nova, porque o `db.py` antigo cria a tabela `meta` quando não acha nada com esse nome.

### `publicacao_produto`

**O que mostra:** as mesmas linhas da tabela `contrato_potencial`, pelo nome que ela tinha até 11/12/2026.

- **Lê de:** `contrato_potencial`, coluna por coluna, sem filtro.
- **Grava em:** `contrato_potencial`. O Postgres repassa para a tabela o INSERT, o UPDATE e o DELETE feitos na visão, e a visão recebeu na migração as mesmas permissões que a tabela já tinha.
- **Quem usa:** o pacote antigo da função do banco, no intervalo da publicação entre a migração e a troca do pacote, a versão instalada no Mac até a etiqueta seguinte, e o programa de fora do repositório que ainda usa o nome antigo. Código novo usa `contrato_potencial`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `fonte` | TEXT | `contrato_potencial.fonte` | `pncp` | os de `contrato_potencial` |
| `chave_origem` | TEXT | `contrato_potencial.chave_origem` | `11111111000111-2-000045/2026` | os de `contrato_potencial` |
| `produto` | TEXT | `contrato_potencial.produto` | `ouvidoria` | os de `contrato_potencial` |
| `termo` | TEXT | `contrato_potencial.termo` | `ouvidoria` | os de `contrato_potencial` |
| `evidencia` | TEXT | `contrato_potencial.evidencia` | `especifico` | os de `contrato_potencial` |
| `marcada_em` | TEXT | `contrato_potencial.marcada_em` | `2026-12-08T15:40:00-03:00` | os de `contrato_potencial` |

### `leitura_fonte`

**O que mostra:** as mesmas linhas da tabela `progresso_da_leitura_por_data_e_fonte`, pelo nome que ela tinha até 11/12/2026.

- **Lê de:** `progresso_da_leitura_por_data_e_fonte`, coluna por coluna, sem filtro.
- **Grava em:** `progresso_da_leitura_por_data_e_fonte`. O Postgres repassa para a tabela o INSERT, o UPDATE e o DELETE feitos na visão, e a visão recebeu na migração as mesmas permissões que a tabela já tinha.
- **Quem usa:** o pacote antigo da função do banco, no intervalo da publicação entre a migração e a troca do pacote, a versão instalada no Mac até a etiqueta seguinte, e o programa de fora do repositório que ainda usa o nome antigo. Código novo usa `progresso_da_leitura_por_data_e_fonte`.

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
| `primeira_leitura_em` | TEXT | `progresso_da_leitura_por_data_e_fonte.primeira_leitura_em` | `2026-12-08T00:15:04-03:00` | os de `progresso_da_leitura_por_data_e_fonte` |
| `lido_em` | TEXT | `progresso_da_leitura_por_data_e_fonte.lido_em` | `2026-12-11T10:15:04-03:00` | os de `progresso_da_leitura_por_data_e_fonte` |

### `porta`

**O que mostra:** as mesmas linhas da tabela `forma_de_contato`, pelo nome que ela tinha até 11/12/2026.

- **Lê de:** `forma_de_contato`, coluna por coluna, sem filtro.
- **Grava em:** `forma_de_contato`. O Postgres repassa para a tabela o INSERT, o UPDATE e o DELETE feitos na visão, e a visão recebeu na migração as mesmas permissões que a tabela já tinha.
- **Quem usa:** o pacote antigo da função do banco, no intervalo da publicação entre a migração e a troca do pacote, a versão instalada no Mac até a etiqueta seguinte, e o programa de fora do repositório que ainda usa o nome antigo. Código novo usa `forma_de_contato`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | `forma_de_contato.id` | `1` | os de `forma_de_contato` |
| `cnpj_orgao` | TEXT | `forma_de_contato.cnpj_orgao` | `11111111000111` | os de `forma_de_contato` |
| `pessoa_id` | INTEGER | `forma_de_contato.pessoa_id` | `1` | os de `forma_de_contato` |
| `canal` | TEXT | `forma_de_contato.canal` | `email` | os de `forma_de_contato` |
| `endereco` | TEXT | `forma_de_contato.endereco` | `atendimento@exemplopolis.mg.gov.br` | os de `forma_de_contato` |
| `setor` | TEXT | `forma_de_contato.setor` | `atendimento` | os de `forma_de_contato` |
| `origem` | TEXT | `forma_de_contato.origem` | `receita` | os de `forma_de_contato` |
| `fonte_url` | TEXT | `forma_de_contato.fonte_url` | `https://exemplopolis.mg.gov.br/contato` | os de `forma_de_contato` |
| `lido_em` | TEXT | `forma_de_contato.lido_em` | `2026-10-23T08:00:00-03:00` | os de `forma_de_contato` |
| `ordem` | INTEGER | `forma_de_contato.ordem` | `1` | os de `forma_de_contato` |
| `estado` | TEXT | `forma_de_contato.estado` | `por_tentar` | os de `forma_de_contato` |
| `tentada_em` | TEXT | `forma_de_contato.tentada_em` | `2026-11-30T09:12:00-03:00` | os de `forma_de_contato` |
| `falhou_motivo` | TEXT | `forma_de_contato.falhou_motivo` | `550 caixa inexistente` | os de `forma_de_contato` |
| `bio` | TEXT | `forma_de_contato.bio` | `Vereador de Vila Modelo. Saúde e esporte.` | os de `forma_de_contato` |
| `link_externo` | TEXT | `forma_de_contato.link_externo` | `https://linktr.ee/bruno.modelo` | os de `forma_de_contato` |
| `cidade_lida` | TEXT | `forma_de_contato.cidade_lida` | `Vila Modelo` | os de `forma_de_contato` |

### `runs`

**O que mostra:** as mesmas linhas da tabela `historico_de_execucao_dos_programas_com_custo_e_erro`, pelo nome que ela tinha até 11/12/2026.

- **Lê de:** `historico_de_execucao_dos_programas_com_custo_e_erro`, coluna por coluna, sem filtro.
- **Grava em:** `historico_de_execucao_dos_programas_com_custo_e_erro`. O Postgres repassa para a tabela o INSERT, o UPDATE e o DELETE feitos na visão, e a visão recebeu na migração as mesmas permissões que a tabela já tinha.
- **Quem usa:** o pacote antigo da função do banco, no intervalo da publicação entre a migração e a troca do pacote, a versão instalada no Mac até a etiqueta seguinte, e o programa de fora do repositório que ainda usa o nome antigo. Código novo usa `historico_de_execucao_dos_programas_com_custo_e_erro`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `id` | INTEGER | `historico_de_execucao_dos_programas_com_custo_e_erro.id` | `1` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `job` | TEXT | `historico_de_execucao_dos_programas_com_custo_e_erro.job` | `varredura` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `run_id` | TEXT | `historico_de_execucao_dos_programas_com_custo_e_erro.run_id` | `a5270fbbf44f4f99a0e5c675a28dbbd7` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `versao` | TEXT | `historico_de_execucao_dos_programas_com_custo_e_erro.versao` | `v0.2.0` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `inicio` | TEXT | `historico_de_execucao_dos_programas_com_custo_e_erro.inicio` | `2026-12-04T10:30:00-03:00` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `fim` | TEXT | `historico_de_execucao_dos_programas_com_custo_e_erro.fim` | `2026-12-04T10:33:10-03:00` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `estado` | TEXT | `historico_de_execucao_dos_programas_com_custo_e_erro.estado` | `ok` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `itens` | INTEGER | `historico_de_execucao_dos_programas_com_custo_e_erro.itens` | `3` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `modelo` | TEXT | `historico_de_execucao_dos_programas_com_custo_e_erro.modelo` | `claude-haiku-5-5` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `tokens_entrada` | INTEGER | `historico_de_execucao_dos_programas_com_custo_e_erro.tokens_entrada` | `1200` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `tokens_saida` | INTEGER | `historico_de_execucao_dos_programas_com_custo_e_erro.tokens_saida` | `150` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `tokens_cache_lidos` | INTEGER | `historico_de_execucao_dos_programas_com_custo_e_erro.tokens_cache_lidos` | `800` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `tokens_cache_escritos` | INTEGER | `historico_de_execucao_dos_programas_com_custo_e_erro.tokens_cache_escritos` | `0` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `lote` | INTEGER | `historico_de_execucao_dos_programas_com_custo_e_erro.lote` | `0` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `custo_usd` | REAL | `historico_de_execucao_dos_programas_com_custo_e_erro.custo_usd` | `0.004` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |
| `erro` | TEXT | `historico_de_execucao_dos_programas_com_custo_e_erro.erro` | `Traceback (most recent call last): ...` | os de `historico_de_execucao_dos_programas_com_custo_e_erro` |

### `meta`

**O que mostra:** as mesmas linhas da tabela `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`, pelo nome que ela tinha até 11/12/2026.

- **Lê de:** `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`, coluna por coluna, sem filtro.
- **Grava em:** `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`. O Postgres repassa para a tabela o INSERT, o UPDATE e o DELETE feitos na visão, e a visão recebeu na migração as mesmas permissões que a tabela já tinha.
- **Quem usa:** o pacote antigo da função do banco, no intervalo da publicação entre a migração e a troca do pacote, a versão instalada no Mac até a etiqueta seguinte, e o programa de fora do repositório que ainda usa o nome antigo. Código novo usa `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`.

| Coluna | Tipo | O que é | Exemplo | Valores possíveis |
|---|---|---|---|---|
| `chave` | TEXT | `identidade_do_banco_e_ponto_de_parada_de_cada_fonte.chave` | `calendario.inicio_onda_1` | os de `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` |
| `valor` | TEXT | `identidade_do_banco_e_ponto_de_parada_de_cada_fonte.valor` | `2026-11-30` | os de `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` |

## 5. Glossário

| Termo | O que quer dizer aqui |
|---|---|
| Instância | Cada um dos dois sistemas: `venda` (Bring Data) ou `partido` (DC-MG). Mesmo código, banco separado |
| Porta | Um jeito de chegar em alguém: um e-mail, um telefone, um perfil, um formulário. A palavra vem do desenho A.1 |
| Porta de equipe | Porta cujo dono é o órgão (atendimento, ouvidoria, licitação). Alguém responde no mesmo dia e transfere |
| Levantamento | O job da tarefa 3.6, que põe as portas de cada órgão na ordem do Permaneo |
| Permaneo | A busca de contatos feita à mão em 29/09 para a Permaneo, que virou a regra da ordem das portas |
| Varredura | A busca de contatos novos de um órgão, quando as portas acabam, o e-mail volta ou falta quem decide |
| Onda | O grupo de 10 cidades da semana de venda. A onda 1 começa em 30/11/2026 |
| Hash | Uma impressão digital de um texto (sha256), que não deixa ler o texto de volta |
| PNCP | O Portal Nacional de Contratações Públicas, onde saem editais, dispensas e contratos |
| DOM da AMM | O diário oficial dos municípios mineiros, onde saem nomeações e exonerações |
| SAPL | O sistema das câmaras municipais, de onde saem vereadores e e-mails |
| Chave estrangeira (FK) | Uma coluna que aponta para a linha de outra tabela, conferida pelo banco |
| Visão (VIEW) | Uma consulta guardada com nome de tabela, que não guarda dado |
| CHECK | Uma regra do banco que recusa um valor fora da lista ou fora do formato, como a hora sem `-03:00` |
| SAAE | Serviço Autônomo de Água e Esgoto, a empresa de água da cidade, quando ela é do município (`orgao.tipo = 'saae'`) |
| RPPS | Regime Próprio de Previdência Social, o instituto que paga a aposentadoria dos servidores da cidade (`orgao.tipo = 'rpps'`) |
| SGIP | O sistema do TSE de filiação partidária, de onde vem a lista de filiados da DC (desenho de 21/10, seção do partido) |
| LIA | Avaliação de legítimo interesse, o documento da LGPD que justifica guardar o nome de um agente público. `legitimo_interesse_LIA_v1` quer dizer a versão 1 desse documento |
| Playwright | O programa que abre um navegador e o controla por script. `perfil_navegador` é a pasta onde ele guarda o login de uma conta |
| Cache e lote (`historico_de_execucao_dos_programas_com_custo_e_erro`) | Cache é a parte fixa do pedido ao modelo, que ele relê por um preço menor. Lote é o pedido enviado em grupo, que sai mais barato e demora mais. As colunas `tokens_cache_*` e `lote` medem os dois |
| Nota (versão 1) | O número de 0 a 10 que ordena as cidades: `3 × porte + 3 × atividade + 4 × sem_chatbot`. A conta inteira, com o exemplo de Patrocínio, está na ficha de `municipio` |
| Produto | Um dos 13 produtos do catálogo `instancias/produtos.toml`. Na venda, a oportunidade é de um órgão e um produto |
| Fuso -03:00 | O fuso de Brasília, três horas atrás de Greenwich. Toda hora é gravada em `-03:00` (o banco recusa outro), e o hoje do SQL é `contato_hoje()` (seção 2, item 1) |
| PK (chave primária) | A coluna que identifica a linha, como `pessoa.id`. Duas linhas não têm a mesma |
| Índice único parcial | Um índice que proíbe repetição só nas linhas de um `WHERE`. `idx_pessoa_fonte` proíbe o mesmo `id_fonte` na mesma `fonte`, mas só quando `id_fonte` não é nulo |
| Trava consultiva | O `pg_advisory_xact_lock` que `db.escrever` pede no começo de toda transação de escrita, para só um job da instância escrever por vez. Até 05/11/2026 esse papel era do WAL e do `BEGIN IMMEDIATE` do SQLite |
| SAVEPOINT | Dentro de outra transação, `db.escrever` abre um SAVEPOINT, que desfaz só a parte de dentro quando ela falha e deixa o COMMIT com a de fora |
| lock_timeout | Quanto um job espera a trava de outro antes de desistir: 30 segundos (`db.LOCK_TIMEOUT_MS`) |
| sha256 | A conta que gera o hash: 64 caracteres hexadecimais, sempre o mesmo para o mesmo texto. `printf '%s' 'x' \| shasum -a 256` faz a mesma conta no terminal |
| 0x1F | O caractere invisível que separa os pedaços da chave da pessoa. Ele não aparece em nome nem em e-mail, e por isso dois pedaços não se confundem |


## 6. As consultas

São as 15 perguntas da revisão (`docs/revisao_banco/02_lente_consultas.md`), mais a 4b e a 11b, escritas no esquema de hoje, e as 16 a 18 do conserto de 23/10 à tarde. Cada uma diz quantos JOINs pedia no esquema antigo e quantos pede agora. Todas rodam no DBeaver e no `psql` como estão. As que usam `contato_hoje()` respondem pelo dia de hoje no fuso de Brasília (a regra da seção 2, item 1).

**1. Quantas cidades de Minas já têm um contato direto de secretário?** (antes 2 a 4 JOINs em duas tabelas que diziam a mesma coisa, agora nenhum)

```sql
SELECT COUNT(DISTINCT ibge) AS cidades
FROM destino
WHERE uf = 'MG' AND papel_publico = 'secretario' AND cargo_ate IS NULL
  AND canal IN ('email', 'whatsapp', 'telefone') AND porta_estado NOT IN ('falhou', 'desatualizada');
```

**2. Quais órgãos de Minas ainda não têm nenhuma porta viva?** (antes duas respostas possíveis, agora uma, e uma porta que falhou ou ficou desatualizada não conta)

```sql
SELECT o.cnpj, o.razao, o.tipo, mu.nome AS cidade
FROM orgao o
JOIN municipio mu ON mu.ibge = o.ibge
WHERE mu.uf = 'MG'
  AND NOT EXISTS (SELECT 1 FROM destino d WHERE d.cnpj_orgao = o.cnpj AND d.porta_estado NOT IN ('falhou', 'desatualizada'))
ORDER BY mu.nome, o.tipo;
```

**3. Qual é a próxima porta a tentar em cada órgão?** (antes uma função de janela, agora uma subconsulta simples)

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

**4. Qual é a cobertura de portas das cidades da onda desta semana?** (antes 3 JOINs e duas tabelas de calendário, agora 1)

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

Só para leitura, pelo pacote:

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

### 7.4 Os usuários do banco, o teto de conexões e os alarmes

O banco da venda na nuvem é a instância `contato-venda` do RDS (PostgreSQL 16, 1 GB de memória, até 79 conexões ao mesmo tempo). Ele tem três papéis, lidos do catálogo `pg_roles` em 13/12/2026 pela operação `consulta.ler` da função do banco:

1- `contato_admin` é o dono. Entra com senha, cria e muda tabela, e é o usuário da função da migração, que a publicação chama. Não tem teto de conexões, para a migração e o conserto entrarem mesmo com o banco cheio.
2- `contato_lambda` é o usuário restrito. Entra com senha e só lê, insere e atualiza nas tabelas da carga. É o usuário da função `contato-venda-banco`, do contêiner das cargas diária e mensal e do dbt. Desde a mudança de 13/12/2026 ele tem teto de 10 conexões, posto pelo dono na operação `migrar` (`carga_mapa/permissoes.py`, `TETO_DE_CONEXOES`). O teto passa a valer na publicação que rodar essa operação, e até lá o papel segue sem teto. A nona conexão é recusada pelo Postgres com "too many connections for role", e a chamada que a pediu volta com erro.
3- `contato_consulta` não entra com senha. É o papel só de leitura para o qual a `consulta.ler` troca dentro da transação, e por isso não abre conexão própria.

Por que 8: de 29/11 a 13/12/2026 a rotina agendada usou até 4 conexões (3 do contêiner do fluxo diário das 06:00 e 1 da função), e a conta chega a 7 se o leitor de 15 minutos, o robô de histórico, o leitor de pregão e o relógio da comparação do Tribunal se cruzarem com o fluxo diário. Em 12/12/2026, entre 13:25 e 14:55, a carga feita à mão em oito cadeias de 500 linhas abriu 16 conexões, a memória livre caiu a 58 MB e o banco reiniciou às 14:56. Cada chamada simultânea acorda uma cópia da função, cada cópia abre uma conexão, e a cópia parada segura a conexão por alguns minutos. Por isso a carga feita à mão roda um lote por vez (`contato/um_lote_por_vez.py`).

Os quatro alarmes do banco ficam em `carga_mapa/terraform/banco_alarmes.tf` e mandam e-mail pelo tópico `carga-mapa-alerta`, ao ligar e ao voltar ao normal:

1- `carga-mapa-banco-cpu-alta`: CPU média de 25% ou mais em 3 de 4 períodos de 5 minutos.
2- `carga-mapa-banco-conexoes-altas`: 12 conexões ou mais em 2 de 3 períodos de 5 minutos.
3- `carga-mapa-banco-credito-de-cpu-baixo`: saldo de crédito de CPU abaixo de 100 (o máximo é 288).
4- `carga-mapa-banco-memoria-baixa` (13/12/2026): memória livre abaixo de 50 MB por 10 minutos seguidos. Depois do reinício de 12/12/2026 a memória livre fica entre 119 e 153 MB. Antes dele o banco já vivia abaixo de 80 MB (273 dos 288 períodos de 5 minutos de 10/12/2026, com mínimo de 39 MB), e 80 MB tocaria quase todo dia nesse nível, por isso o limite ficou em 50 MB.

## 8. Como este documento se mantém certo

1- Toda tabela nova ou coluna nova entra numa migração nova (`contato/migrations/0002_<nome>.sql`), nunca editando a 0001 depois de existir dado. O conserto de 23/10 à tarde editou a 0001 direto porque o banco real ainda não tinha dado de negócio, e recriou o `venda.db` (runbook, banco do esquema antigo). Daqui em diante, com a primeira carga da 2.4, vale a migração nova.
2- A mesma mudança acrescenta a ficha ou a linha da coluna aqui. O teste `tests/test_documentacao_banco.py` falha se faltar, e falha também se um bloco SQL deste arquivo parar de rodar.
3- O roteiro do teste é este. Entra a migração aplicada num banco novo. O teste compara cada tabela, visão e coluna do banco com as seções `###` deste arquivo, confere que cada chave estrangeira (lida do `information_schema`) aparece na ficha da tabela, que cada linha de coluna tem o que é e o exemplo preenchidos, e depois roda cada bloco `sql` na ordem em que aparece e confere o resultado de algumas consultas (a taxa da consulta 8, o calendário e o batimento). Sai verde só quando tudo bate.
4- O que o teste não confere é a verdade de uma frase em português. Uma frase que promete uma regra do banco ("o banco recusa") precisa de um teste em `tests/test_ajuste_final.py` ou `tests/test_conserto_banco.py` que tente quebrar a regra.
