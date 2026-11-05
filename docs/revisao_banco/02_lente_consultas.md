# Lente das consultas: as 15 perguntas do Ramon contra o esquema atual (23/10/2026)

> Documento histórico de 23/10/2026, do tempo em que o banco era um arquivo SQLite por instância. Desde 05/11/2026 o banco
> é Postgres e o código fala só com ele (`docs/banco_de_dados.md`, seção 1).

Esta é uma das três revisões independentes do banco. A lente é uma só: o Ramon vai fazer 15 perguntas ao banco, e cada uma foi escrita em SQL contra o esquema da 0001 mais a 0002 (37 tabelas, uma única chave estrangeira declarada). O mapa de fatos está em `01_mapa.md`. Nada de código ou migração foi alterado. Nenhum SQL abaixo foi executado, porque as 33 tabelas de negócio do `venda.db` estão vazias. Os JOINs foram contados lendo as colunas, e a sintaxe é de SQLite.

**Convenção de contagem:** JOIN é cada `JOIN` ou `LEFT JOIN` entre tabelas, subconsulta com `EXISTS` conta como um. UNION não conta como JOIN, mas entra na coluna "blocos".

## 1. Resumo das 15 perguntas

| # | Pergunta | JOINs | Blocos | Tabelas tocadas |
|---|---|---|---|---|
| 1 | Quem respondeu esta semana e por qual canal | 3 | 1 | resposta, mensagem, pessoa, orgao |
| 2 | Quantas cidades de Minas têm contato direto de secretário | 2 a 4 | 1 a 2 | pessoa, canal_pessoa, orgao, porta |
| 3 | Qual mensagem foi para quem e quando | 3 | 1 | mensagem, pessoa, canal_pessoa, orgao |
| 4 | Quanto custou cada rodada | 0 | 1 | runs |
| 4b | Quanto custou cada órgão (varredura) | 0 | 1 | varredura |
| 5 | Quais órgãos ainda não têm porta nenhuma | 1 a 3 | 1 | orgao, porta, pessoa, canal_pessoa |
| 6 | Funil de mensagens por canal e passo | 0 | 1 | mensagem |
| 7 | Cada conta contra o teto do dia | 1 | 1 | conta_envio, mensagem |
| 8 | Taxa de resposta por passo do roteiro | 1 | 1 | mensagem, resposta |
| 9 | Quem pediu para sair, em todas as fontes | 0 | 4 | pessoa, resposta, descadastro, nao_contatar |
| 10 | Oportunidades por etapa e por cidade | 3 | 1 | oportunidade, orgao, municipio, produto |
| 11 | Qual é a próxima porta a tentar em cada órgão | 0 | 1 | porta |
| 12 | Cobertura de portas das cidades da onda da semana | 3 | 1 | onda, municipio, orgao, porta |
| 13 | Quem está devendo cobrança hoje | 3 | 1 | mensagem, resposta, pessoa |
| 14 | Bloqueios dos últimos 30 dias por conta | 1 | 1 | bloqueio, conta_envio |
| 15 | Contratos de chatbot que vencem nos próximos 120 dias em Minas | 4 | 1 | situacao, orgao, municipio, compra |

Média de JOINs nas que têm junção: 2,2. O pior caso real é a pergunta 2 com a definição larga de "contato direto" (4 JOINs e UNION), porque o dado vive em duas tabelas que dizem a mesma coisa.

## 2. As 15 consultas

### 2.1 Quem respondeu esta semana e por qual canal (3 JOINs)

```sql
SELECT r.recebida_em, r.canal, r.classe, p.nome, p.cargo, o.razao
FROM resposta r
JOIN mensagem m ON m.id = r.mensagem_id
JOIN pessoa p   ON p.id = m.pessoa_id
LEFT JOIN orgao o ON o.cnpj = p.cnpj_orgao
WHERE date(r.recebida_em, 'localtime') >= date('now', 'localtime', 'weekday 0', '-6 days')
ORDER BY r.recebida_em DESC;
```

- **Onde trava:** `resposta.mensagem_id` aceita nulo. Resposta que chega sem casar com a mensagem (um e-mail novo da pessoa, um WhatsApp fora da conversa) some do INNER JOIN, e não há `pessoa_id` na `resposta` para o resgatar.
- **Onde trava 2:** a expressão da segunda-feira da semana (`'weekday 0', '-6 days'`) ele não escreve sozinho. O fuso também importa: `recebida_em` é texto ISO com fuso, e sem `'localtime'` uma resposta das 22h de sexta (-03:00) cai no sábado.

### 2.2 Quantas cidades de Minas já têm um contato direto de secretário (2 a 4 JOINs)

Definição estreita (só `canal_pessoa`):

```sql
SELECT COUNT(DISTINCT o.ibge) AS cidades
FROM pessoa p
JOIN canal_pessoa c ON c.pessoa_id = p.id
JOIN orgao o        ON o.cnpj = p.cnpj_orgao
WHERE p.uf = 'MG' AND p.papel_publico = 'secretario' AND p.saiu = 0
  AND c.plataforma IN ('email', 'whatsapp', 'telefone');
```

Definição larga (porta com pessoa também conta):

```sql
SELECT COUNT(DISTINCT ibge) FROM (
  SELECT o.ibge FROM pessoa p JOIN canal_pessoa c ON c.pessoa_id = p.id JOIN orgao o ON o.cnpj = p.cnpj_orgao
   WHERE p.uf = 'MG' AND p.papel_publico = 'secretario' AND p.saiu = 0
  UNION
  SELECT o.ibge FROM porta t JOIN pessoa p ON p.id = t.pessoa_id JOIN orgao o ON o.cnpj = t.orgao_id
   WHERE p.uf = 'MG' AND p.papel_publico = 'secretario' AND p.saiu = 0
);
```

- **Onde trava:** "cidade" não é uma coluna de pessoa. Para chegar nela o caminho é `pessoa` -> `orgao.ibge`, e `pessoa.cnpj_orgao` aceita nulo. Para o nome da cidade entra `municipio`, o terceiro JOIN.
- **Onde trava 2:** o mesmo fato (esta pessoa tem este endereço) mora em `canal_pessoa` e em `porta`. O Ramon não sabe qual das duas é a verdade, e a resposta muda conforme a escolha.
- **Onde trava 3:** "direto" não existe no esquema. É preciso decidir que `plataforma` conta, e os valores válidos só estão em comentário do SQL, sem CHECK.

### 2.3 Qual mensagem foi para quem e quando (3 JOINs)

```sql
SELECT m.enviada_em, m.passo, m.canal, m.estado, m.texto,
       p.nome, p.cargo, o.razao, c.endereco
FROM mensagem m
JOIN pessoa p            ON p.id = m.pessoa_id
LEFT JOIN canal_pessoa c ON c.id = m.canal_pessoa_id
LEFT JOIN orgao o        ON o.cnpj = p.cnpj_orgao
ORDER BY m.enviada_em DESC;
```

- **Onde trava:** o endereço de destino não está na `mensagem`. Ele só existe via `canal_pessoa`, e esta tem `eliminar_em` e uma regra de apagar. Mensagem enviada cujo canal foi eliminado perde o destino no histórico.
- **Onde trava 2:** a `mensagem` não diz por qual `porta` saiu. `porta.tentada_em` existe, mas nenhuma coluna liga mensagem a porta, então "qual porta do órgão foi usada" só se deduz por endereço igual.
- **Onde trava 3:** `mensagem.enviada_em` é nulo para fila e falha, e o `ORDER BY` espalha os nulos no fim ou no começo conforme o sentido.

### 2.4 Quanto custou cada rodada (0 JOINs)

```sql
SELECT job, inicio, fim, estado, itens, modelo, custo_usd,
       tokens_entrada, tokens_saida, tokens_cache_lidos
FROM runs
ORDER BY inicio DESC;
-- por job e por dia:
SELECT job, date(inicio, 'localtime') AS dia, SUM(custo_usd) AS usd, SUM(itens) AS itens
FROM runs GROUP BY job, dia;
```

- **Onde trava:** nada, é a pergunta mais limpa do banco.
- **O limite dela:** `runs` é por rodada. "Quanto custou esta mensagem" ou "quanto custou o contato com esta cidade" não tem resposta, porque `mensagem` não tem `run_id`. A única ponte é o horário (`mensagem.criada_em` dentro de `runs.inicio`/`fim`), que dá dois erros: rodadas que se sobrepõem e mensagem criada depois da rodada que a gerou.

### 2.4b Quanto custou cada órgão (0 JOINs)

```sql
SELECT orgao_id, COUNT(*) AS varreduras, SUM(achados) AS achados, SUM(custo_usd) AS usd
FROM varredura GROUP BY orgao_id ORDER BY usd DESC;
```

- **Onde trava:** `varredura.custo_usd` e `runs.custo_usd` medem a mesma despesa em dois lugares, sem ligação. Somar os dois conta duas vezes se a varredura roda dentro de uma rodada registrada. Não há como saber, porque `varredura` não tem `run_id`.

### 2.5 Quais órgãos ainda não têm porta nenhuma (1 a 3 JOINs)

```sql
SELECT o.cnpj, o.razao, o.tipo, o.ibge
FROM orgao o
WHERE o.uf = 'MG'
  AND NOT EXISTS (SELECT 1 FROM porta t WHERE t.orgao_id = o.cnpj);
```

Versão que também exclui órgãos cuja pessoa já tem canal (3 JOINs, dois deles em subconsulta):

```sql
SELECT o.cnpj, o.razao FROM orgao o
WHERE o.uf = 'MG'
  AND NOT EXISTS (SELECT 1 FROM porta t WHERE t.orgao_id = o.cnpj)
  AND NOT EXISTS (SELECT 1 FROM pessoa p JOIN canal_pessoa c ON c.pessoa_id = p.id WHERE p.cnpj_orgao = o.cnpj);
```

- **Onde trava:** a pergunta tem duas respostas, conforme "porta" seja só a tabela `porta` ou qualquer endereço achado. Ele vai ler um número e não saber qual das duas lê.
- **Onde trava 2:** porta em estado `desatualizada` ou `falhou` conta como porta? A consulta simples diz que sim.
- **Onde trava 3:** o nome da coluna muda. `porta.orgao_id` guarda um CNPJ, `pessoa.cnpj_orgao` guarda um CNPJ, `orgao.cnpj` é o CNPJ. Três nomes para a mesma chave, e o nome `orgao_id` sugere um número inteiro que não existe.

### 2.6 Funil de mensagens por canal e passo (0 JOINs)

```sql
SELECT canal, passo, estado, COUNT(*) AS n, SUM(conferida) AS conferidas
FROM mensagem GROUP BY canal, passo, estado ORDER BY canal, passo;
```

- **Onde trava:** nada. Mas "por cidade" ou "por órgão" soma 2 JOINs (pessoa, orgao), porque `mensagem` não tem órgão nem cidade.

### 2.7 Cada conta contra o teto do dia (1 JOIN)

```sql
SELECT a.id, a.canal, a.identificador, a.teto_dia, a.enviadas_hoje,
       COUNT(m.id) AS enviadas_pela_mensagem
FROM conta_envio a
LEFT JOIN mensagem m ON m.conta_id = a.id AND m.estado = 'enviada'
                    AND date(m.enviada_em, 'localtime') = date('now', 'localtime')
GROUP BY a.id;
```

- **Onde trava:** `enviadas_hoje` e a contagem de `mensagem` são o mesmo número em dois lugares. Se divergem, ele não sabe qual vale. `conta_envio.dia` diz de que dia é o contador, mas o contador só zera quando o guarda roda.

### 2.8 Taxa de resposta por passo do roteiro (1 JOIN)

```sql
SELECT m.canal, m.passo,
       COUNT(DISTINCT m.id) AS enviadas,
       COUNT(DISTINCT r.mensagem_id) AS com_resposta,
       ROUND(100.0 * COUNT(DISTINCT r.mensagem_id) / COUNT(DISTINCT m.id), 1) AS pct
FROM mensagem m
LEFT JOIN resposta r ON r.mensagem_id = m.id
WHERE m.estado = 'enviada'
GROUP BY m.canal, m.passo;
```

- **Onde trava:** uma resposta à cobrança 2 pode ser vista como resposta à primeira, porque `resposta.mensagem_id` aponta para a última mensagem da conversa e não para o passo que a causou. A taxa por passo é uma aproximação.
- **Onde trava 2:** "respondeu" inclui `classe = 'sair'` e `classe = 'sem_whatsapp'`. Ele precisa decidir, e as classes só estão em comentário.

### 2.9 Quem pediu para sair, em todas as fontes (0 JOINs, 4 blocos)

```sql
SELECT 'pessoa' AS fonte, id AS ref, saiu_em AS quando FROM pessoa WHERE saiu = 1
UNION ALL SELECT 'resposta', mensagem_id, recebida_em FROM resposta WHERE classe = 'sair'
UNION ALL SELECT 'descadastro', chave_hash, em FROM descadastro
UNION ALL SELECT 'nao_contatar', chave_hash, em FROM nao_contatar;
```

- **Onde trava (o pior ponto de todos):** `descadastro` e `nao_contatar` guardam um hash. O SQLite não tem SHA-256. Ele não consegue perguntar "este e-mail está bloqueado?" em SQL, e não consegue ligar um hash a uma pessoa. A conferência só roda em Python, antes do envio. Qualquer relatório de "quem saiu" que dependa dessas duas tabelas lista hashes sem nome.
- **Onde trava 2:** são quatro lugares para uma só ideia. Um pedido de saída aprovado só em `resposta.classe` não aparece em `pessoa.saiu` até um job copiar.
- **Onde trava 3:** `descadastro` (venda) e `nao_contatar` (partido) existem nos dois bancos, e cada banco só enxerga a sua. A mesma pessoa em `venda.db` e `partido.db` precisa de dois bloqueios.

### 2.10 Oportunidades por etapa e por cidade (3 JOINs)

```sql
SELECT mu.nome, mu.uf, pr.id AS produto, op.etapa, op.caminho, op.valor, op.atualizado_em
FROM oportunidade op
JOIN orgao o      ON o.cnpj = op.cnpj_orgao
JOIN municipio mu ON mu.ibge = o.ibge
JOIN produto pr   ON pr.id = op.produto_id
ORDER BY op.etapa, mu.nome;
```

- **Onde trava:** o JOIN com `produto` só existe para repetir um texto (`chatbot`). `oportunidade.produto_id` já traz esse texto, então ele pode ser retirado, e o JOIN não ensina nada. Mas quem lê a consulta acha que é necessário.
- **Onde trava 2:** `oportunidade.etapa` e `contato.resposta_classe` e `resposta.classe` descrevem o mesmo andamento em três vocabulários. Para ver "o que aconteceu com esta oportunidade" são 3 tabelas.

### 2.11 Qual é a próxima porta a tentar em cada órgão (0 JOINs)

```sql
SELECT orgao_id, id, canal, endereco, ordem
FROM (SELECT t.*, ROW_NUMBER() OVER (PARTITION BY orgao_id ORDER BY ordem) AS n
      FROM porta t WHERE estado = 'por_tentar')
WHERE n = 1;
```

- **Onde trava:** a função de janela (`ROW_NUMBER() OVER`). Ele não escreve sozinho. Também não há como ver a porta de equipe (pessoa nula) e a pessoal na mesma linha sem olhar `pessoa_id`.

### 2.12 Cobertura de portas das cidades da onda da semana (3 JOINs)

```sql
SELECT w.codigo_ibge, mu.nome, w.nota,
       COUNT(DISTINCT t.id) AS portas,
       SUM(t.estado = 'respondeu') AS responderam
FROM onda w
JOIN municipio mu ON mu.ibge = w.codigo_ibge
LEFT JOIN orgao o ON o.ibge = w.codigo_ibge
LEFT JOIN porta t ON t.orgao_id = o.cnpj
WHERE w.semana = '2026-W43'
GROUP BY w.codigo_ibge;
```

- **Onde trava:** o formato de `onda.semana` (a semana ISO? a data da segunda?) só está implícito. A coluna chama `codigo_ibge` aqui e `ibge` em quase todo o resto.
- **Onde trava 2:** `calendario_cidade` tem `nome`, `nota` e `onda` para a mesma cidade, e a consulta acima prefere `municipio` e `onda`. Quem escolhe errado lê uma nota que o `calendario_cidade` calculou em outro dia.

### 2.13 Quem está devendo cobrança hoje (3 JOINs)

```sql
SELECT p.id, p.nome, m1.canal, m1.enviada_em AS primeira_em
FROM mensagem m1
JOIN pessoa p ON p.id = m1.pessoa_id
LEFT JOIN resposta r ON r.mensagem_id = m1.id
LEFT JOIN mensagem m2 ON m2.pessoa_id = m1.pessoa_id AND m2.passo = 'cobranca_1'
WHERE m1.passo = 'primeira' AND m1.estado = 'enviada'
  AND r.id IS NULL AND m2.id IS NULL AND p.saiu = 0
  AND julianday('now') - julianday(m1.enviada_em) >= 3;
```

- **Onde trava:** é a consulta mais difícil de acertar. Junção da mensagem com ela mesma, anti-junção com a resposta, e `julianday` sobre texto com fuso. Ele não escreve sozinho.
- **Onde trava 2:** "dias úteis" (a cadência real) não existe em SQL. A consulta acima conta dias corridos.
- **Onde trava 3:** a resposta pode ter chegado por outro canal (a pessoa respondeu no WhatsApp a um e-mail). Ela fica ligada à mensagem do WhatsApp, e a do e-mail continua "sem resposta". Esta consulta cobraria quem já respondeu.

### 2.14 Bloqueios dos últimos 30 dias por conta (1 JOIN)

```sql
SELECT a.id, a.canal, a.identificador, a.bloqueios_30d AS no_resumo,
       COUNT(b.id) AS na_tabela
FROM conta_envio a
LEFT JOIN bloqueio b ON b.conta_id = a.id AND date(b.inicio) >= date('now', '-30 days')
GROUP BY a.id;
```

- **Onde trava:** `bloqueios_30d` é um resumo guardado, e a contagem de `bloqueio` é o dado. Divergem assim que ninguém atualiza o resumo.

### 2.15 Contratos de chatbot que vencem nos próximos 120 dias em Minas (4 JOINs)

```sql
SELECT mu.nome, o.razao, s.estado, s.fornecedor_atual, s.vigencia_fim, c.link_origem, s.nota
FROM situacao s
JOIN orgao o      ON o.cnpj = s.cnpj_orgao
JOIN municipio mu ON mu.ibge = o.ibge
LEFT JOIN compra c ON c.controle_pncp = s.prova
WHERE s.produto_id = 'chatbot' AND o.uf = 'MG'
  AND date(s.vigencia_fim) BETWEEN date('now') AND date('now', '+120 days')
ORDER BY s.vigencia_fim;
```

- **Onde trava:** a vigência vive em `situacao`, `compra` e `ata`. Qual delas é a atual? A consulta usa `situacao`, mas o dado nasce em `compra`, e `situacao` é uma cópia calculada que só um job (que não existe) atualiza.
- **Onde trava 2:** `situacao.prova` é um texto que aponta para `compra.controle_pncp` sem chave estrangeira. Prova apagada deixa a ligação cega.

## 3. Quais tabelas aparecem em quase toda consulta

Contagem sobre as 16 consultas acima (15 mais a 4b):

| Tabela | Aparece em | Papel |
|---|---|---|
| `orgao` | 8 (2.1, 2.2, 2.3, 2.5, 2.10, 2.12, 2.15, e 2.6 por cidade) | ponte obrigatória entre pessoa, porta, situação e município |
| `pessoa` | 7 | quem, e a ponte de `mensagem` para `orgao` |
| `mensagem` | 6 | o centro do histórico |
| `municipio` | 4 | só quando a pergunta fala de cidade ou nome |
| `porta` | 4 | cobertura e próxima tentativa |
| `resposta` | 3 | resposta e funil |
| `conta_envio` | 3 | teto e bloqueio |
| `canal_pessoa` | 3 | endereço |
| `runs` | 1 | custo |

**O ponto central:** a `orgao` é o lugar por onde toda pergunta de cidade passa, e `mensagem` e `resposta` não a conhecem. Para saber a cidade de uma mensagem são sempre `mensagem` -> `pessoa` -> `orgao` -> `municipio`, três JOINs de caminho fixo. Uma coluna de órgão (ou de cidade) na `mensagem` os reduziria a um. Essa decisão é da revisão de desenho, e aqui só se mede o custo.

## 4. Tabelas que não aparecem em nenhuma das 15 perguntas

Dezoito das 37:

- `contato`, `proposta`, `ligacao`, `post_instagram`, `documento_empresa`, `plataforma`: nenhuma pergunta natural do Ramon precisa delas. `contato` foi a primeira pergunta de quem lê o banco ("o que é esta tabela?") e responde à pergunta 3 pior que `mensagem`.
- `ata`, `emenda`, `marca`, `onda_estado`: sem pergunta de relatório. São entradas de jobs.
- `orgao_partidario`, `forca_local`, `comissao`: pertencem ao partido. As perguntas de partido são as mesmas 15 contra outro banco (que ainda não existe), então elas só aparecem lá.
- `produto`: só em 2.10 como JOIN dispensável.
- `fila_envio`, `heartbeat`, `gargalo`, `schema_version`, `meta`: ele pergunta "o que falhou?" e "o job rodou?", e isso se responde em `mensagem.estado` e `runs.estado`. São tabelas de máquina, para o guarda ler, não para o Ramon.


## 5. Onde o Ramon travaria para escrever sozinho

1- **Os caminhos de JOIN não são óbvios.** Só há uma chave estrangeira declarada. Nenhuma ferramenta de banco mostra que `mensagem.pessoa_id` leva a `pessoa.id`. Ele depende do nome da coluna e da documentação, e a documentação de colunas não existe (mapa, seção 9).
2- **O mesmo dado tem nomes diferentes por tabela.** Chave do órgão: `orgao.cnpj`, `pessoa.cnpj_orgao`, `porta.orgao_id`, `varredura.orgao_id`, `compra.cnpj_orgao`. Cidade: `ibge`, `codigo_ibge`. Tipo do meio de contato: `canal` em `porta`, `mensagem` e `bloqueio`, e `plataforma` em `canal_pessoa`, e `plataforma` também é o portal de licitação em `compra`. Data de envio: `enviada_em` em `mensagem`, `enviado_em` em `contato`. Sem uma tabela de nomes, ele acerta uma de três vezes.
3- **Valores válidos só em comentário.** `estado`, `etapa`, `classe`, `papel_publico` e `plataforma` não têm CHECK nem tabela de domínio. Um erro de grafia (`secretaria` por `secretario`) devolve zero linha e nenhum aviso. A única forma de descobrir é `SELECT DISTINCT`.
4- **Datas em texto com fuso.** Agrupar por dia sem `'localtime'` desloca registros de noite para o dia seguinte. Comparar texto ISO com offsets diferentes ordena errado. As consultas 2.1, 2.7 e 2.13 dependem disso.
5- **Hash que o SQL não calcula.** `descadastro`, `nao_contatar` e `mensagem.chave_envio` são SHA-256. A pergunta 2.9 não tem resposta completa em SQL.
6- **O mesmo fato em dois lugares.** Endereço (`canal_pessoa` e `porta`), vigência (`compra`, `situacao`, `ata`), nota (quatro tabelas), saída (quatro tabelas), custo (`runs` e `varredura`), contador (`enviadas_hoje`, `bloqueios_30d`). Em cada caso o Ramon escolhe uma e não sabe se é a certa.
7- **Falta uma ponte de ida e volta.** Faltam `mensagem.porta_id`, `mensagem` com órgão, `varredura.run_id`, `mensagem.run_id`, `resposta.pessoa_id`. Sem elas, 2.3, 2.4, 2.4b e 2.13 são aproximações.
8- **Dois bancos, esquema único.** `venda.db` e `partido.db` carregam as 35 tabelas. Uma pergunta que cruza os dois (a mesma cidade nos dois) não cabe em uma consulta. Cada banco responde só pela metade.
9- **Banco vazio.** Com 33 tabelas sem linha, nada do que está acima foi testado em dado real. Os pontos 2.1 e 2.13 provavelmente mostram problemas só quando houver milhares de linhas.

## 6. As 8 conclusões principais

1- **As 15 perguntas se respondem com 0 a 4 JOINs, em média 2,2 nas que juntam tabelas, e 12 das 16 consultas tocam só 1 a 4 tabelas.** O esquema não é inviável para consulta. A dor está na descoberta, não no número de tabelas.
2- **O banco se resume a um miolo de 8 tabelas que sustentam quase toda pergunta:** `orgao`, `pessoa`, `mensagem`, `porta`, `resposta`, `canal_pessoa`, `conta_envio`, `runs` (mais `municipio` quando a pergunta é de cidade). As outras 28 não aparecem em consulta natural, ou aparecem uma vez.
3- **18 das 37 tabelas não respondem nenhuma das 15 perguntas.** Entre elas `contato`, `proposta`, `ligacao`, `ata`, `emenda`, `marca`, `post_instagram` e as três do partido. Isso é o argumento mais forte da lente para a suspeita de "37 tabelas é poluído".
4- **A cidade de uma mensagem custa sempre 3 JOINs** (`mensagem` -> `pessoa` -> `orgao` -> `municipio`), porque `mensagem` e `resposta` não carregam órgão. Toda pergunta de "por cidade" paga essa viagem, e `pessoa.cnpj_orgao` aceita nulo, o que dá linhas perdidas.
5- **Há duas fontes para o mesmo endereço (`canal_pessoa` e `porta`), e a pergunta 2 e a pergunta 5 mudam de resposta conforme a escolhida.** É o ponto onde o desenho mais atrapalha a consulta.
6- **Falta ligação entre fatos que o Ramon vai perguntar:** `mensagem` -> `porta` (qual porta foi usada), `mensagem`/`varredura` -> `runs` (quanto custou), `resposta` -> `pessoa` (resposta sem mensagem casada). Hoje essas perguntas só têm resposta aproximada.
7- **A pergunta de "quem saiu" não fecha em SQL.** Os bloqueios são hashes SHA-256 que o SQLite não calcula, e a informação está em quatro lugares (`pessoa.saiu`, `resposta.classe`, `descadastro`, `nao_contatar`).
8- **Ele travaria sozinho em cinco pontos práticos:** (a) só uma chave estrangeira declarada e nenhum dicionário, (b) nomes diferentes para a mesma coluna (`cnpj`, `cnpj_orgao`, `orgao_id`, `ibge`, `codigo_ibge`, `canal`, `plataforma`), (c) valores válidos só em comentário, (d) datas em texto com fuso, (e) consultas com junção da tabela com ela mesma ou função de janela (2.11 e 2.13). A documentação existente (mapa, seção 9) não cobre nenhum dos cinco, e por isso, pelo critério dele, o desenho não está "coberto por documentação" e cai na regra "caso contrário, redesenhar".
