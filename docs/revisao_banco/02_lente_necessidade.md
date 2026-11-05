# Revisão do banco, lente da necessidade (23/10/2026)

> Documento histórico de 23/10/2026, do tempo em que o banco era um arquivo SQLite por instância. Desde 05/11/2026 o banco
> é Postgres e o código fala só com ele (`docs/banco_de_dados.md`, seção 1).

Esta é uma das três revisões independentes. A pergunta desta lente é uma só: cada tabela precisa existir como tabela? Os fatos vêm de `01_mapa.md`, conferidos no código (`contato/envio.py`, `contato/heartbeat.py`, `contato/jobs/base.py`, as duas migrações) e nos cinco documentos do escritório. Nenhum código nem migração foi alterado.

## 1. Resposta curta

O desenho de 37 tabelas está inchado, e a suspeita do Ramon se confirma. O menor conjunto que atende todos os jobs do roadmap tem **16 tabelas no fim do projeto** (mais 1, `compra`, só se um coletor do PNCP entrar no roadmap). No primeiro dia bastam **13**, porque `varredura` só é usada na tarefa 6.3 e `post_instagram` na 3.9.

Das 37 de hoje, 15 ficam, 1 nasce de uma fusão (`canal`), 1 espera um job que ainda não existe (`compra`) e 21 saem. As 21 saem por quatro motivos, e nenhuma por gosto:

| Motivo | Quantas | Quais |
|---|---|---|
| O mesmo dado já mora em outra tabela (fusão) | 9 | `canal_pessoa` e `porta` (viram `canal`), `fila_envio` (vai para `mensagem`), `descadastro` (vai para `nao_contatar`), `proposta` (vai para `oportunidade`), `contato` e `ligacao` (viram `mensagem` e `resposta`), `ata` (é `compra` com tipo ata), `onda` (vira 3 colunas de `orgao`) |
| Dá para calcular na hora (consulta, não tabela) | 5 | `heartbeat` (sai de `runs`), `gargalo`, `situacao`, `forca_local`, `calendario_cidade` (função mais um CSV congelado) |
| É configuração que cabe num arquivo | 5 | `produto`, `documento_empresa`, `plataforma`, `onda_estado`, `marca` (vai para `meta`) |
| Dado de fora que nenhum job lê | 2 | `emenda`, `orgao_partidario` |

Nenhuma das 33 tabelas de negócio tem uma linha hoje, e só `envio.registrar` escreve em duas delas, sem chamador fora dos testes. Por isso cortar agora custa uma migração e a edição de três arquivos de código, e cortar depois de existirem dados custa uma migração de dados.

## 2. O critério, aplicado igual a todas

Uma tabela se justifica quando guarda uma de duas coisas. A primeira é **uma coisa do mundo com vida própria**, que nasce, muda de estado e some (uma pessoa, um órgão, uma conta de envio). A segunda é **um evento que se conta** (uma mensagem enviada, um bloqueio, uma rodada de job). Ela não se justifica em quatro casos:

1. O mesmo dado cabe numa coluna de outra tabela.
2. O dado pode ser calculado na hora a partir de outra tabela.
3. É configuração que muda a mão, poucas vezes, e cabe num arquivo versionado.
4. Três tabelas guardam a mesma coisa com nomes diferentes.

Um teste simples decide os casos duvidosos: algum job do roadmap numerado grava ou lê essa tabela? Se nenhum grava, a tabela está desenhada para um job que ainda não tem tarefa, e ela deve nascer na migração da tarefa que a usa, nunca antes.

## 3. Veredito tabela por tabela

### 3.1 As que ficam (15)

| Tabela | Por que precisa existir | Ajuste que esta lente pede |
|---|---|---|
| `municipio` | Coisa do mundo (853 em Minas) que liga órgão, calendário e IBGE | Tirar `cnpj_prefeitura` (é o `orgao` de tipo prefeitura daquele `ibge`) e `pncp_ativo_2026` (sai do PNCP, não é fato do município) |
| `orgao` | Coisa do mundo (5.297 na Receita), dono do contrato | `telefone` e `email` saem para `canal` (ver 3.2). Entram `semana_visita`, `visita_em` e `visita_resultado` no lugar de `onda` |
| `pessoa` | Coisa do mundo, destino de toda mensagem | Nenhum. A coluna `saiu` precisa ser reexplicada (ver 6, pergunta 2) |
| `oportunidade` | Coisa com vida (a etapa anda de `fila` a `ganhou`), lida pelo `caixa_venda` e pelo gargalo | Absorve `proposta`: entram `controle_pncp`, `link`, `encerra_em`, `pacote` (pasta) |
| `conta_envio` | Coisa com vida (aquece, pausa, é aposentada) | Perde `enviadas_hoje`, `dia`, `bloqueada_ate`, `bloqueios_30d` (calculados) e `teto_dia`, `intervalo_min_s`, `intervalo_max_s` (vão para o `.toml` da instância, por canal) |
| `mensagem` | Evento que se conta, com a chave de idempotência | Absorve `fila_envio`: entram `tentativas` e `classe_erro`. `agendada_para` já serve de próxima tentativa |
| `resposta` | Evento que entra de fora e é classificado | Fica como está. Manter `canal` e `conta_id`, porque a resposta pode chegar sem `mensagem_id` (uma prefeitura que escreve por conta própria) |
| `bloqueio` | Evento que se conta (a regra é "segundo bloqueio em 30 dias") | Nenhum |
| `nao_contatar` | Quem pediu para sair, conferido antes de todo envio | Absorve `descadastro`. Uma tabela só, nos dois bancos |
| `comissao` | Funil próprio do partido, por município (`sem_orgao` a `anotada_sgip`) | Só no `partido.db`. Perde nada |
| `runs` | Evento que se conta (uma linha por rodada, com custo e versão) | Absorve o que o `heartbeat` guardava |
| `schema_version` | Exigida pelo `db.py` para migrar | Nenhum |
| `meta` | Guarda de instância, e agora o estado escalar dos jobs | Passa a receber as marcas dos coletores e o "avisado em" do gargalo, com chave `job.chave` |
| `varredura` | Evento que se conta, com custo por órgão (o aceite da 6.3 pede `custo_usd` por órgão, que `runs` não dá) e a data da última varredura (a regra dos "8 dias úteis") | Nascer só na migração da tarefa 6.3 |
| `post_instagram` | Evento com fila (agendado, publicado, URL), sem pessoa destino, então não cabe em `mensagem` | Nascer só na migração da tarefa 3.9. A 3.9 também pede `hashtags`, que falta |

### 3.2 A que nasce de fusão (1): `canal`

`canal_pessoa` e `porta` guardam o mesmo conjunto (`plataforma` ou `canal`, `endereco`, `origem`, `fonte_url`, `lido_em`) e a única diferença é que `porta` acrescenta a ordem e o estado de tentativa, e aceita dono que é órgão. O `levantamento` da 3.6 hoje copiaria de `canal_pessoa` para `porta`, ou seja, escreveria cada endereço duas vezes. `orgao.telefone` e `orgao.email` são o mesmo dado de novo, no caso "do órgão".

Proposta: uma tabela `canal` com `id`, `cnpj_orgao` (nulo quando é de uma pessoa sem órgão, como liderança do partido), `pessoa_id` (nulo quando é porta de equipe, como o atendimento), `plataforma`, `endereco`, `origem`, `fonte_url`, `lido_em`, `ordem`, `estado` (`por_tentar`, `tentada`, `falhou`, `respondeu`, `desatualizada`), `tentada_em`, `falhou_motivo` e `eliminar_em`. Uma regra `CHECK` exige pelo menos um dos dois donos. A chave única é a de `idx_porta_unica` ampliada com o dono. `mensagem.canal_pessoa_id` passa a apontar para `canal.id`.

Entrada, processamento, saída do `levantamento` depois da fusão: entram as linhas que os leitores gravaram em `canal`. O `levantamento` só preenche `ordem` e `estado` (hoje ele cria linhas novas em `porta`). Sai o mesmo resultado da 3.6, com um INSERT a menos por endereço e sem risco de os dois cadastros divergirem.

### 3.3 As 21 que saem, e para onde vai cada uma

| Tabela | Destino | Justificativa |
|---|---|---|
| `canal_pessoa` | `canal` | Fusão (3.2) |
| `porta` | `canal` | Fusão (3.2) |
| `fila_envio` | colunas `tentativas` e `classe_erro` em `mensagem` | `chave_envio` e `canal` são cópias, `ultimo_erro` repete `mensagem.erro`, `proxima_em` repete `agendada_para`. A tabela só existe porque a engenharia 3.4 descreveu a fila como peça à parte. A consulta "o que tenho para tentar agora" é `WHERE estado = 'fila' AND agendada_para <= agora`, e o índice `idx_mensagem_agendada` já existe |
| `descadastro` | `nao_contatar` | Mesmas colunas (`chave_hash`, `em`, motivo ou origem). O desenho de 19/10 criou a segunda para o partido sem lembrar da primeira |
| `proposta` | colunas em `oportunidade` | Uma oportunidade tem uma proposta. `valor` já está em `oportunidade`, `controle_pncp` e `encerra_em` repetem `compra`. A "quinta venda" da tarefa 10.3 vira `COUNT(*) WHERE etapa = 'empenhado'` |
| `contato` | `mensagem` mais `resposta` | É o `contatos` do sistema de candidaturas, trazido por inércia. Cada coluna dela (`canal`, `direcao`, `enviado_em`, `aprovado_por`, `resposta_classe`) existe em `mensagem` ou `resposta`. Nenhuma tarefa do roadmap a cita. `aprovado_por` morreu na A.5 (zero pessoas aprovando) |
| `ligacao` | `mensagem` com `canal = 'telefone'` | Uma ligação listada é uma mensagem com roteiro no `texto` e o resultado numa `resposta`. A tarefa 2.5 a cria, nenhuma outra a usa, e os jobs `rita_lista` e `rita_importa` não têm tarefa. Se a Rita voltar ao desenho, volta como canal |
| `ata` | `compra` com `tipo = 'ata'` | Mesmos campos (`objeto`, `fornecedor_ni`, `vigencia_fim`, `adesao_permitida`, `produto_id`). `compra.tipo` já lista `ata` |
| `onda` | `orgao.semana_visita`, `visita_em`, `visita_resultado` | A cidade e a semana saem do CSV do calendário. `nota` e `motivo` são calculados. Sobra o que a visita produziu, que é um fato do órgão. Se o Ramon quiser histórico de várias visitas à mesma prefeitura, volta como tabela `visita` |
| `calendario_cidade` | arquivo `contato/dados/calendario_mg.csv` mais a função de `contato/calendario.py` | É o exemplo de calendário que "sai de uma função". Só há uma cautela: o partido precisa dar a mesma ordem sem receber nada da venda. Se a função rodar toda semana sobre o PNCP vivo, a ordem pode mudar entre os dois bancos. Por isso a ordem se congela uma vez num CSV versionado (`ibge`, `ordem`), e semana de venda, fim da janela e `liberado_partido_em` saem por aritmética de data sobre a ordem |
| `gargalo` | consulta no `guarda_venda`, mais `meta` | "Oportunidades em quer reunião ou pediu visita por semana" é `COUNT` sobre `oportunidade` (acrescentar a ela uma data `reuniao_pedida_em`). O que precisa de memória é só "avisei na semana tal", que cabe em uma chave de `meta`. No partido a medida (fila a contatar acima de 60 dias de ritmo) é `COUNT` sobre `pessoa` com `liberado_em` e sem `mensagem` |
| `situacao` | consulta sobre `compra` | `estado`, `fornecedor_atual` e `vigencia_fim` são o resultado de olhar as compras do órgão para o produto. Guardar o resultado cria duas fontes de verdade. Sem `compra`, a tabela não tem como ser preenchida. Nenhuma tarefa a cita |
| `forca_local` | consulta | `orgao_dc_vigente` e `partidos_com_orgao` são contagens, `filiados_dc` é agregado e `nota` é cálculo. Nenhuma tarefa a cita |
| `heartbeat` | consulta sobre `runs` | Última rodada boa é `MAX(fim) WHERE estado = 'ok'`. Falhas seguidas é contar de trás para frente as linhas não `ok`. Silêncio é não existir linha do job no dia. `runs` ainda pega um caso que `heartbeat` não pega, o processo morto no meio (a linha fica `rodando`). O código a trocar são `heartbeat.py` e as duas chamadas de `jobs/base.py` |
| `produto` | `instancias/<nome>.toml` ou `produtos.toml` no repositório | Duas linhas, uma delas (Transitolândia) já fora do roadmap pela A.12. Termos de busca e preços mudam a mão e merecem revisão em pull request, que um arquivo dá e uma tabela não |
| `documento_empresa` | `documentos.toml` | Sete tipos, atualizados à mão quando a certidão vence. Nenhuma tarefa a cita |
| `plataforma` | `plataformas.toml` | Dez linhas de cadastro feito ou não. `compra.plataforma` e `proposta.plataforma` já guardam o nome em texto |
| `onda_estado` | lista `ufs_ativas` no `.toml` da instância | Máximo de 27 linhas, a ordem é decisão dele, e `horas_gastas` é anotação manual |
| `marca` | chaves de `meta` (`pncp.ultima_data`, `pncp.ultima_pagina`) | Três valores escalares por coletor |
| `emenda` | arquivo de dados em `OFF/dados/` | Dado externo que nenhum job lê. Se a nota de cidade passar a usar, entra uma coluna agregada em `municipio` |
| `orgao_partidario` | adiada, ou arquivo de dados | Dado externo (TSE) usado só para calcular `forca_local`, que também sai. Nenhuma tarefa a cita |

## 4. O conjunto mínimo

### 4.1 No primeiro dia (13 tabelas, nos dois bancos)

`municipio`, `orgao`, `pessoa`, `canal`, `conta_envio`, `bloqueio`, `mensagem`, `resposta`, `oportunidade`, `nao_contatar`, `runs`, `schema_version`, `meta`.

O `partido.db` troca `oportunidade` por `comissao`, porque o partido não vende nem negocia. A tarefa 8.1 é quem cria essa diferença.

### 4.2 O que entra depois, na migração da tarefa que usa

| Tabela | Entra na tarefa | Banco |
|---|---|---|
| `post_instagram` | 3.9 | venda |
| `varredura` | 6.3 | os dois |
| `compra` | só se um coletor do PNCP entrar no roadmap | venda |

Hoje a 3.1, a 3.3, a 6.0 e a 7.3 leem o PNCP em arquivos de `OFF/dados/sistemas/pncp_mg/` e nenhuma grava `compra`. Se isso não mudar, `compra` nunca nasce, e a atividade do PNCP por cidade entra no CSV do calendário. Se mudar, nasce com `ata` e `situacao` já resolvidas como acima.

### 4.3 O mapa de dependência, por job

| Job ou tarefa | Tabelas que grava | Tabelas que lê |
|---|---|---|
| Cargas 2.4, 3.2 a 3.5 | `municipio`, `orgao`, `pessoa`, `canal` | |
| `levantamento` 3.6 | `canal` (ordem e estado) | `canal`, `orgao` |
| `mensagem` 4.7 | `mensagem` | `canal`, `pessoa`, `oportunidade`, `nao_contatar` |
| Envio 5.2, 6.1, 6.2, 7.1 | `mensagem` (estado, tentativas), `bloqueio` | `mensagem`, `conta_envio`, `nao_contatar` |
| Leitura 5.3 e `caixa_venda` 5.4 | `resposta`, `oportunidade`, `nao_contatar`, `canal` (desatualizada) | `mensagem` |
| `cobranca_venda` 5.5 | `mensagem` | `mensagem`, `resposta`, `canal` |
| `guarda_venda` 4.5 e 7.2 | `conta_envio`, `meta` | `runs`, `oportunidade`, `bloqueio` |
| `fila` 6.0 e `visita_lista` 6.7 | `orgao` (colunas de visita) | CSV do calendário, `municipio` |
| `quem_quando` 7.3 | `pessoa.liberado_em` | CSV do calendário, `pessoa` |
| `varredura` 6.3 | `varredura`, `canal`, `pessoa` | `canal`, `orgao` |

Cada tabela do conjunto mínimo aparece pelo menos uma vez como "grava" e nenhuma é só lida. É o teste de que nenhuma sobrou.

## 5. O que muda no que já existe

| Item | Mudança |
|---|---|
| `contato/envio.py` | `registrar` passa a inserir só em `mensagem` (com `tentativas = 0`). Some o segundo INSERT |
| `contato/heartbeat.py` e `jobs/base.py` | `registrar` some, `ler` e `do_dia` viram consultas sobre `runs`. O aceite da 4.5 continua (apagar a linha de ontem faz chegar o aviso de silêncio) |
| `tests/test_db.py` | A lista `TABELAS_DO_DESENHO` passa de 35 para 15 mais as duas do `db.py` |
| Roadmap 2.5 | O texto lista `porta` e `canal_pessoa` separadas e `onda`. Passa a listar `canal` e as colunas de visita |
| Roadmap 3.6 | "Grava as portas" vira "preenche ordem e estado em `canal`" |
| Roadmap 3.8 | Já estava errado (diz migração 0003 para `fila_envio`, que está na 0001). Passa a dizer "acrescenta `tentativas` e `classe_erro` a `mensagem`" |
| Roadmap 7.2 e 7.3 | Sem tabela `gargalo` e sem tabela `calendario_cidade`. O aceite continua o mesmo |
| Como aplicar | O `venda.db` real tem zero linhas de negócio. Duas formas servem: uma migração 0003 que apaga as tabelas vazias e cria `canal`, ou reescrever 0001 e 0002 como uma única e recriar os dois bancos. A segunda deixa o histórico mais limpo e custa só enquanto não houver dado |

## 6. Perguntas que ficam para o Ramon, e para as outras lentes

1. **Uma oportunidade é por órgão ou por órgão e produto?** Com "o escopo inteiro prometido de cara", a venda é de um portfólio. Se for por órgão, `oportunidade.produto_id` sai, e é provável que `produto` nunca precise existir nem como arquivo.
2. **O que `pessoa.saiu` quer dizer?** No mapa ela repete o efeito de `nao_contatar` (pediu para sair). Na tarefa 3.2 a exoneração "apaga o nome", que é outra coisa (a pessoa deixou o cargo). Recomendo tirar `saiu` e `saiu_em` de quem pediu para sair (o `nao_contatar` decide) e, se o fim de cargo importar, uma coluna `cargo_ate`.
3. **O `partido.db` carrega tabelas de venda hoje.** A 0001 cria `oportunidade`, `post_instagram` e (se vier) `compra` nos dois bancos. Recomendo uma pasta `migrations/comum/` e uma por instância. É decisão de organização, que as outras lentes podem tratar melhor.
4. **O `fontes.db` da tarefa 2.4 é um terceiro banco.** Ele não está nas migrações nem em ficha nenhuma. Os arquivos brutos já estão em `OFF/dados/`. Recomendo que os leitores leiam esses arquivos e gravem direto em `municipio`, `orgao`, `pessoa` e `canal` de cada instância, filtrando por papel (isso também impede que a venda carregue os 61.448 não eleitos do partido). Se o Ramon quiser mesmo um banco de staging, ele precisa de documentação própria.
5. Fora desta lente e deixados às outras duas: chaves estrangeiras (hoje só há uma), colunas de cada tabela que fica, índices e a documentação do desenho.

## 7. O que esta revisão não provou

1. A conta de 13 tabelas no primeiro dia supõe o roadmap atual. A tarefa 6.0 ("fila") e a 6.7 ("visita_lista") não têm código nem teste lidos aqui.
2. A cautela do CSV congelado do calendário vale se a ordem usar PNCP vivo. Se a ordem sair só da população do IBGE, a função pura basta sem CSV.
3. Não medi quantas linhas `canal` terá. A estimativa é de milhares, o que é pequeno para SQLite e não pesou na decisão.
4. Fusão de `mensagem` e `resposta` foi considerada e rejeitada. `resposta` chega sem `mensagem_id` e carrega a classe, e juntar as duas deixaria colunas que só uma das metades usa.
