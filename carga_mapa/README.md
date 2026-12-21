# carga_mapa: a carga do mapa público na AWS

Esta pasta tem o código e a infraestrutura como código da carga do mapa público (tarefa 4 da captação). Ela foi escrita em 13/11/2026 em `sistema/carga_mapa/` do projeto empregabilidade e veio para este repositório no mesmo dia. O "pode criar" do Ramon saiu em 13/11/2026 ("5.3- Pode criar."), e no mesmo dia o `terraform apply` com o perfil `ramon-admin` criou tudo em us-east-1, menos os dois fluxos do Airflow sem servidor (seção "O que existe na AWS desde 13/11/2026").

A decisão de cada peça, as frases dele e o custo estão registrados no projeto empregabilidade, em `estrategia/escritorio_2026-10/captacao_tarefa4_escopo_2026-11-04.md`, no bloco "Decisão 3, o mix", no fim da Parte 3.

## Como funciona (entrada, o que acontece, saída)

**Entrada.** O relógio da AWS (EventBridge Scheduler) chama o laço do PNCP de 15 em 15 minutos, e o Airflow sem servidor (MWAA Serverless) dispara a varredura diária às 06:00 de Brasília e a mensal no dia 16. Na mensal, um contêiner só roda a Receita e, quando o comando dela termina (Glue incluído), o TSE, que liga cada prefeito e vereador ao CNPJ do órgão que a Receita grava.

**O que acontece.**
1. O laço (`laco.py`, função Lambda) lê só o fim da lista de compras do dia no PNCP, a partir do cursor guardado no S3. O PNCP não avisa nada (as 12 rotas da API são consulta), então o evento nasce aqui: cada compra nova que ainda aceita proposta vira o evento `compra.aberta` no barramento do EventBridge.
2. A varredura (`fontes.py`, contêiner no Fargate) roda os comandos que o repositório contato já tem (`contato.fontes.<fonte>` e `contato.jobs.carga_fontes`), uma UF por vez, nas 27 UFs. Na varredura mensal, o filtro da Receita sai do contêiner: `receita_nuvem.py` regrava os 20 zips em pedaços UTF-8 no S3, o job do Glue (`receita_spark.py`) filtra as 27 UFs numa passada só, e o filtrado desce para a mesma pasta que a carga lê.
3. A reserva diária (`laco.handler_reconciliacao`) relê o dia de ontem inteiro no PNCP e fecha o que o laço não viu. Desde 09/12/2026 ela lê em lotes de 10 páginas, guarda o cursor de cada dia em `estado/pncp_reserva_atualizacao_<modalidade>.json` e é chamada também aos 20 e aos 40 minutos de cada hora, das 6 às 11, para o dia que não cabe em 15 minutos fechar em mais de uma chamada.
4. O robô de histórico dos contratos (`laco.handler_historico`, a função `carga-mapa-historico-contratos`) lê só a lista de contratos, de 15 em 15 minutos, com 900 segundos e até 40 páginas por rodada. Enquanto ele está ligado (variável `historico_contratos_ligado`), o laço fica só com as compras. Desde 11/12/2026 ele está desligado, porque a carga dos 12 meses fechou em 10/12/2026, e o laço voltou a ler os contratos de cada dia que fecha.
5. O leitor de pregão, concorrência e inexigibilidade (`laco.handler_outras_modalidades`, a função `carga-mapa-leitor-pregao-concorrencia-inexigibilidade`) lê as modalidades 6, 7, 4, 5, 9, 12 (credenciamento) e 3 (concurso) uma vez por hora, com 900 segundos e até 60 pedidos ao Portal por rodada. Ele grava só o arquivo bruto e a tabela `publicacao`, e a dispensa (8) continua com o laço.
6. O leitor lento dos contratos antigos (`leitor_lento.py`, a função `carga-mapa-leitor-lento-contratos`) lê a lista de contratos de 01/01/2022 até a véspera da janela de 365 dias do laço, uma vez por hora, um dia por vez. Ele só pede quando o laço e o leitor de hora em hora estão parados (os dois gravam a vez em `estado/portal_em_uso/`, pelo `vez.py`), para na primeira recusa do Portal e continua na rodada seguinte de onde parou.
4. O dbt (`dbt/`) recalcula as tabelas derivadas depois da carga do dia.

**Saída.** O arquivo bruto de cada fonte fica no S3 com a data no caminho (`bruto/<fonte>/dt=AAAA-MM-DD/`), as linhas vão para o Postgres `contato-venda` que já existe, o evento `compra.aberta` fica no barramento para o alerta da tarefa 16, e cada rodada deixa uma linha de JSON no CloudWatch Logs, guardado por 14 dias.

## O que tem aqui

| Arquivo | O que faz |
|---|---|
| `pncp.py` | O cliente da API de consulta do PNCP: 50 itens por página, 3 segundos entre pedidos, nova tentativa em 429 e 5xx |
| `laco.py` | O laço com cursor, a reserva diária e as duas entradas da Lambda. `python3 -m carga_mapa.laco <pasta>` faz uma rodada local de leitura, sem AWS |
| `evento.py` | A regra da compra aberta (tem data de encerramento e ela não passou) e o evento `compra.aberta` |
| `armazem.py` | O arquivo bruto e o cursor: uma pasta no teste e o S3 na nuvem |
| `fontes.py` | O laço das 27 UFs em volta dos comandos do contato, o envio do bruto ao S3 e a chamada do dbt |
| `receita_spark.py` | O job do Glue (Spark 4.1.1): o filtro da Receita das 27 UFs numa passada, com os mesmos arquivos, byte a byte, que `contato.fontes.receita.preparar` grava. Desde 12/12/2026 o filtro tem o passo 0, a seleção pelo tipo jurídico (`--naturezas-municipais` e `--naturezas-consorcio`, com o padrão do filtro Python): o registro de consórcio público e o registro municipal com nome de água e esgoto, de previdência ou de consórcio entram no alvo mesmo fora da atividade 8411-6/00 |
| `receita_nuvem.py` | O lado do contêiner: zip para pedaços UTF-8 de 2 milhões de linhas no S3, a chamada do job, a espera e a descida do filtrado |
| `spark_local.py` | O Spark local do teste e da prova, com heap de 1 GB e o Java abaixo de 2 GB. Não vai para a nuvem |
| `terraform/` | Bucket, dois repositórios de imagem, barramento, regra, as duas Lambdas, relógio, alarme, cluster e tarefa do Fargate, o job do Glue da Receita (`glue.tf`), papéis e os dois fluxos do Airflow |
| `fluxos/` | Os dois fluxos do Airflow em YAML, que o Terraform preenche e manda para o S3 |
| `dbt/` | O projeto dbt: `cobertura_uf` (quanto do Brasil a carga cobriu) e `calendario_cidade` (a visão da migração 0001, portada) |
| `Dockerfile` | Uma receita e duas imagens arm64: `laco` (Lambda) e `fontes` (Fargate, com o pacote contato, o dbt e o `pdftotext` do poppler-utils, que o leitor do PNCP chama para ler o edital em PDF) |

Os testes ficam em `tests/test_carga_mapa.py` e `tests/test_receita_spark.py`, ao lado dos outros testes do repositório contato. A prova com dado real da Receita fica em `analises/receita_spark_prova.py` (Spark local) e em `analises/receita_glue_prova.py` (o job do Glue na AWS).

## Como testar no Mac, sem AWS

```
cd <raiz do clone do contato>
python3 -m pytest tests/test_carga_mapa.py tests/test_receita_spark.py -q
python3 -m carga_mapa.laco /tmp/rodada_pncp 30
```

O primeiro comando roda 37 testes sem rede (os 6 do Spark pedem o Java 17, `brew install openjdk@17`, e no Mac sem Java eles são pulados). O segundo lê o PNCP de verdade, guarda o bruto e o cursor na pasta e mostra quantos eventos sairiam, sem mandar nada a lugar nenhum.

O que foi conferido em 13/11/2026:
- Os 30 testes passaram, e o `ruff` não achou nada nos arquivos desta pasta.
- O `terraform validate` passou numa cópia fora do projeto, com os provedores aws 6.73.0 e awscc 1.110.0, sem credencial e sem tocar na conta.
- A rodada local das 12:34 leu as 24 páginas do dia em 69 segundos (1.163 dispensas do Brasil, 291 ainda abertas), e a rodada seguinte custou 1 pedido e não trouxe nada repetido.

O que foi conferido no filtro da Receita em Spark, também em 13/11/2026:
- Os 6 testes de `tests/test_receita_spark.py` gravam os 48 arquivos de 4 UFs com os mesmos bytes do filtro Python, em zips sintéticos com acento, aspas dobradas, `;` dentro de campo, linha quebrada, CRLF e CNPJ repetido em duas partes.
- A prova com dado real (`analises/receita_spark_prova.py`, mês 2026-10) montou uma amostra de 31.163 linhas, tirada em fluxo do começo dos Estabelecimentos 1 a 3 e das Empresas 1 e 2, sem ler a base inteira. Os 324 arquivos das 27 UFs saíram iguais byte a byte (387 estabelecimentos alvo, 141 empresas achadas), com o Spark local a 785 MB de pico de memória somando o Java e os trabalhadores Python.
- O `terraform validate` passou de novo com o `glue.tf`, numa cópia fora do projeto e sem credencial.
- A prova na nuvem (`analises/receita_glue_prova.py`, mês 2026-10, 13/11/2026) montou de novo a mesma amostra de 31.163 linhas e rodou o caminho do contêiner (`receita_nuvem.nuvem`) contra o job criado: 30 pedaços UTF-8 de até 1.500 linhas no S3, o job no Glue 6.0 com 2 trabalhadores G.1X e o filtrado baixado. Os 324 arquivos das 27 UFs saíram iguais byte a byte aos do filtro Python, com o mesmo resumo SHA-256, 387 estabelecimentos alvo e zero linhas de Empresas partidas. A execução cobrou 217 DPU-segundos (108 segundos de 2 DPU), US$ 0,019 a US$ 0,308 por DPU-hora, e a rodada inteira, da extração ao download, levou 249 segundos.
- A primeira execução na nuvem gravou o filtrado inteiro e saiu FAILED com `SystemExit: 0`, porque o Glue trata qualquer `sys.exit` como falha, até o de código zero. O script passou a chamar `sys.exit` só com erro, e `tests/test_receita_spark.py` trava a volta. Essa execução cobrou 264 DPU-segundos, US$ 0,023.

O que ainda **não** foi conferido: o YAML dos fluxos aceito pelo Airflow sem servidor, porque o serviço não abre no plano gratuito da conta (seção abaixo).

## O que existe na AWS desde 13/11/2026

O estado do Terraform fica, desde 08/12/2026, num bucket do S3 só dele (`captacao-terraform-estado-<conta>`, criado em
`infra/github`), e o bucket entra no init: `terraform init -backend-config="bucket=captacao-terraform-estado-<conta>"`.
Até essa data ele ficava no arquivo `~/sistemas/carga_mapa/terraform.tfstate` do Mac, que ficou lá como cópia parada.
A subida de cada mudança sai pelo GitHub, como diz a seção "A publicação pelo GitHub", no fim deste arquivo.

- **Criado:** o bucket, os dois repositórios de imagem, o barramento com a regra e o log da `compra.aberta`, as duas Lambdas, o relógio de 15 minutos, o alarme, o cluster e a tarefa do Fargate, os papéis e os dois YAML dos fluxos no S3.
- **Criado às 17:58, depois do "pode" do Ramon para o Spark:** o job do Glue da Receita (`glue.tf`), com o papel, a política do papel, o grupo de log e o script no S3, 6 recursos, por `terraform apply` com `-target` nesses 6 e sem tocar nos outros. O job se chama `carga-mapa-receita` (saída `job_receita` do Terraform).
- **O contêiner chama o Glue desde 18:28:** a política do papel da tarefa ganhou a leitura e a escrita em `receita/` do bucket e o `glue:StartJobRun` e `glue:GetJobRun` só do job `carga-mapa-receita`, e a tarefa ganhou a variável `CARGA_GLUE_JOB` (revisão 5), por `terraform apply` com `-target` nesses 2 recursos (1 criado, 1 mudado, 1 destruído, que é a revisão velha da tarefa). A imagem 0.1.3 tinha sido construída às 17:28, antes de o `receita_nuvem.py` existir, então a imagem da varredura passou para 0.1.4, construída desta versão do código, e a tarefa foi para a revisão 6 por outro `apply` só nela.
- **A prova da cadeia (18:32):** o contêiner rodou no Fargate com `python -m carga_mapa.receita_nuvem --mes prova-2026-10-r3 --entrada-de prova-2026-10-r2 --pasta /tmp/prova --intervalo-s 10`, que manda o job ler os 30 pedaços UTF-8 da amostra de 31.163 linhas que já estavam no bucket, sem ler zip nenhum. O job saiu SUCCEEDED, o contêiner baixou os 325 arquivos (169.359 bytes) e saiu com código 0 em 141 segundos. Os 325 arquivos novos têm o mesmo nome, tamanho e ETag (o MD5 que o S3 calcula) da execução das 18:08, que tinha saído igual byte a byte ao filtro Python. O Glue cobrou 178 DPU-segundos (89 segundos de 2 DPU), US$ 0,015, e o Fargate uns US$ 0,002.
- **Não criado, por bloqueio:** os dois fluxos do Airflow sem servidor. O serviço respondeu `SubscriptionRequiredException`, porque a conta está no plano gratuito da AWS (créditos até 02/05/2027), e o plano pago é decisão do Ramon. Até lá, um `terraform apply` inteiro termina com erro nesses dois recursos, e a varredura diária só roda à mão, com `aws ecs run-task` na ordem do `fluxos/carga_diaria.yaml.tftpl`.
- **Usuário restrito do banco:** a tarefa do Fargate roda com `CONTATO_BANCO_RESTRITO=1`, que abre o banco sem bootstrap nem migração. As permissões de escrita do `contato_lambda` saem de `python -m carga_mapa.permissoes`, rodado uma vez com a URL do dono.
- **IBGE:** nenhuma tarefa baixa o IBGE nem o Siconfi desde 14/12/2026. As cidades (tabela `municipio`) e o CNPJ de cada prefeitura (tabela `orgao`) já estão no banco, e a variável `CONTATO_IBGE_ORIGEM` saiu da tarefa.

A prova de 13/11/2026:
- A primeira rodada do relógio (17:08) leu 25 páginas do dia, guardou o bruto em `bruto/pncp/publicacao/` e publicou 326 eventos `compra.aberta`, e as duas seguintes publicaram 46 e 8.
- A reserva leu o dia 12/11 inteiro em 653 segundos (86 páginas, 4.255 compras, 800 abertas), perto do limite de 900 segundos da Lambda.
- A varredura diária à mão (IBGE, as 7 tarefas do SAPL, o DOM da AMM e o dbt) levou o banco de 0 para 5.571 municípios, 11.023 pessoas (10.925 do SAPL e 98 do DOM) e 10.731 portas, e o dbt criou as duas visões em `derivado` (PASS=7).

## Mudança de 16/11/2026 (v0.5.1)

O fluxo mensal, criado em 16/11/2026, falharia na Receita em 16/12/2026 e no TSE todo mês. O Terraform desta versão muda
o seguinte, sem recurso novo na conta:
- **O código do link da Receita na tarefa.** A definição da tarefa ganha `CONTATO_RECEITA_COMPARTILHAMENTO`, com o valor
  da variável `receita_compartilhamento` (o código do link público de download do cadastro de CNPJ). Até a revisão 6 a
  tarefa não tinha essa variável, e o download da Receita parava no primeiro zip (`contato/fontes/receita.py`).
- **O TSE sem o DF (v0.5.1, trocado na v0.5.3).** O Distrito Federal não tem eleição municipal, e o zip nacional de
  2024 não tem o `consulta_cand_2024_DF.csv`, então a carga do DF parava com KeyError e a varredura saía com código 1.
  Na v0.5.1 o `fontes.py` pulava o DF no TSE. Desde a v0.5.3 a carga lê também a eleição geral de 2022, que tem
  candidato no DF, e o TSE roda nas 27 UFs (seção abaixo).
- **O TSE depois da Receita.** O fluxo mensal tem uma tarefa só, `receita_e_tse`, que roda os dois comandos em sequência
  no mesmo contêiner (detalhe no comentário de `fluxos/carga_mensal.yaml.tftpl`).
- **Uma nova tentativa por tarefa.** Toda tarefa dos dois fluxos tem `retries: 1`, com o intervalo padrão do serviço
  (300 segundos). No fluxo mensal, que não espera o contêiner, a nova tentativa cobre só o pedido ao ECS que falha.
- **O fluxo acompanha o YAML.** O serviço guarda uma cópia do YAML quando cria ou atualiza o fluxo. A descrição do fluxo
  leva o resumo MD5 do YAML, e assim o Terraform atualiza o fluxo (mesmo ARN, versão nova) toda vez que o YAML muda.
- **A extração da Receita sai do bucket em 35 dias.** A regra de ciclo de vida do bucket apaga `receita/mes=<mês>/` 35
  dias depois da gravação (variável `dias_dos_pedacos_receita`): os pedaços UTF-8 da extração e o filtrado do Glue, que
  o contêiner baixa na mesma rodada e que também sobe para `bruto/receita/`.

## A eleição geral de 2022 na varredura (v0.5.3, 16/11/2026, nada aplicado)

A v0.5.3 muda três coisas desta pasta, e as três esperam o "pode criar" do Ramon:
- **O TSE nas 27 UFs.** O `fontes.py` roda o TSE em toda UF, o DF incluído, e o fluxo mensal chama o TSE sem `--ufs`.
  Na venda a carga grava os eleitos de 2024 e os de 2022 (governador, vice, senador e deputados), e o eleito de 2022
  fica ligado ao estado pela coluna `pessoa.uf`.
- **A imagem guardada no ECR.** A regra de ciclo de vida passa a guardar as 10 imagens com etiqueta mais novas. Ela
  conta só imagem com etiqueta, porque o buildx sobe cada versão como um índice com etiqueta e filhos sem etiqueta (a
  imagem da plataforma e o atestado), e o filho referenciado pelo índice não expira antes dele.
- **A ordem de subida.** Primeiro a migração 0002 no banco da venda, com o usuário dono, pelo Mac
  (`python -m contato.db migrar venda`), porque o contêiner abre o banco com `conectar_restrito` e não migra. Depois a
  imagem desta versão, e por último o `terraform apply` com a imagem nova, o YAML das 27 UFs e a regra do ECR. O YAML
  novo não sobe com a imagem 0.1.4, que para no DF com KeyError.

## O presidente na venda e a parte sem etiqueta no ECR (v0.5.4, 16/11/2026)

- **O BR na varredura do TSE.** A venda passa a guardar o presidente e o vice-presidente eleitos em 2022
  (`tse.PAPEIS_DA_VENDA`), ligados a `pessoa.uf = 'BR'`. O `fontes.py` roda o TSE nas 27 UFs e no BR (`UFS_TSE`) quando
  o comando não passa `--ufs`, e as outras fontes continuam nas 27. O fluxo mensal já chama o TSE sem `--ufs`, então
  o BR entra nele com a imagem 0.5.4.
- **A parte sem etiqueta sai em 1 dia.** A regra de ciclo de vida do ECR ganha a prioridade 2, que apaga a imagem sem
  etiqueta um dia depois do envio. A parte que um índice com etiqueta ainda cita não expira antes do índice (página de
  ciclo de vida do ECR, lida em 16/11/2026), então ela só leva as partes de uma versão que a regra 1 já expirou.
- **A imagem leva a versão do pacote.** A imagem da varredura desta versão é a `carga-mapa-fontes:0.5.4`, e a ordem de
  subida é a da seção acima: a migração 0002 no banco da venda, a imagem e o `terraform apply`.

## O download que recusa arquivo vazio (v0.5.5, 16/11/2026, nada aplicado)

- **Arquivo vazio ou zip que não abre tenta de novo.** O `contato/fontes/comum.py` confere cada arquivo baixado. Vazio
  ou `.zip` que não abre sai do disco e é baixado de novo, com esperas de 30, 60, 120 e 240 segundos, e depois da quinta
  tentativa o download para com `DownloadInvalido`. Na rodada da Receita de 16/11/2026 o Estabelecimentos6 e o 7
  chegaram com 0 bytes às 17:10, e às 17:18 o mesmo servidor mandou os dois inteiros.
- **A extração confere os 20 zips antes de começar.** O `receita_nuvem.py` para com `ZipsRuins` e a lista dos ruins
  antes de apagar ou subir qualquer coisa no S3, então uma rodada com zip ruim não sobe pedaço nenhum.
- **O bruto da Receita sai em 35 dias.** A segunda regra de ciclo de vida do bucket apaga `bruto/receita/` no mesmo prazo
  de `receita/mes=`. O `terraform apply` e a imagem desta versão esperam o sim do Ramon.

## O alerta por e-mail (v0.5.6, 16/11/2026)

- **O que avisa.** O `terraform/alerta.tf` manda um e-mail para `email_alerta` (ramon@bring-data.com) em três casos: o
  contêiner do cluster que parou com código diferente de 0 ou não subiu (fluxo diário, fluxo mensal e rodada à mão), o
  job do Glue da Receita que terminou em FAILED, TIMEOUT ou ERROR, e a execução dos fluxos que falhou ou passou do
  tempo. Os eventos vêm dos próprios serviços, no barramento padrão da conta, e o SNS entrega o e-mail.
- **O teto do fluxo mensal.** O fluxo mensal não espera o contêiner, então o tempo dele é cuidado no comando: a Receita
  tem 6 horas e o TSE 1 hora (`teto_receita_horas` e `teto_tse_horas`). Passou do teto, o comando sai com 124 e vira e-mail.
- **A confirmação.** A inscrição do e-mail só vale depois do clique no link da mensagem "AWS Notification - Subscription
  Confirmation", que a AWS manda para o endereço logo depois do `apply`. Até o clique, nenhum alerta chega.
- **Custo zero.** Os eventos dos serviços da AWS não cobram, e o SNS dá 1 milhão de publicações e 1.000 e-mails por mês
  sem custo, no plano gratuito e no pago.

## O laço grava a compra no banco (v0.5.7, 16/11/2026)

- **Desde 10/12/2026 isto é histórico.** O laço deixou de gravar na tabela `compra` e de chamar `compras.gravar`, e
  a compra lida vai só para a tabela `publicacao`, pela operação `publicacoes.gravar`.
- **O que muda.** A cada 15 minutos o laço lê o PNCP, guarda o bruto, publica a `compra.aberta` das abertas e grava
  todas as compras lidas na tabela `compra`, pela operação `compras.gravar` da Lambda `contato-venda-banco`. A chamada
  passa pela API da AWS, então o laço fica fora da VPC, sem NAT e sem recurso novo.
- **Ordem de subida.** A migração 0003 no banco da venda, `python -m carga_mapa.permissoes` com a URL do dono, o zip
  novo na Lambda `contato-venda-banco` (`scripts/aws/montar_pacote_lambda.sh venda`), a imagem `carga-mapa-laco:0.5.7`
  e o `terraform apply` com `-target` na política do papel do laço e na Lambda do laço.
- **Custo.** As 96 rodadas do dia chamam a Lambda banco poucas vezes cada, dentro do plano gratuito da Lambda. A tabela
  cresce umas 4 mil linhas por dia (o PNCP publicou 4.255 compras em 12/11/2026), e o disco de 20 GB do RDS tinha
  18,27 GB livres em 16/11/2026, então o disco não muda.

## A tabela das publicações, o registro de leitura e a releitura do dia incompleto (sem tag, 08/12/2026, nada aplicado)

- **O que muda.** O laço grava cada compra lida também na tabela única `publicacao` e grava no registro `progresso_da_leitura_por_data_e_fonte`
  quantas compras o PNCP disse ter em cada dia e quantas o banco tem. Depois dos três dias abertos, ele confere os dias
  fechados dos últimos 30 dias e relê o dia sem linha no registro ou com menos de 98% do total no banco, em lotes de 10
  páginas e até 30 páginas por rodada. O dia que continua abaixo dois dias depois vira e-mail pelo tópico de alerta,
  uma vez por dia.
- **A chave.** Tudo isso fica atrás da variável `grava_publicacao` do Terraform (`CARGA_GRAVA_PUBLICACAO` na função),
  que nasce `false`. Com a chave desligada, a imagem desta versão lê como a da v0.5.7 mais os três dias abertos de
  08/12/2026.
- **Ordem de subida.** Primeiro a imagem nova do laço com a chave desligada (`terraform apply` com `-target` na Lambda
  do laço), que já leva os três dias abertos e o teto de 10 minutos. Depois a migração 0006 no banco da venda, com o
  usuário dono, `python -m carga_mapa.permissoes` com a URL do dono, o zip novo na Lambda `contato-venda-banco`
  (`scripts/aws/montar_pacote_lambda.sh venda`), e por último o `terraform apply` com `-var grava_publicacao=true` e
  `-target` na Lambda do laço, na regra `leitura_incompleta`, no alvo dela e na política do tópico de alerta.
- **A lista de contratos (08/12/2026).** A leitura de contratos fica atrás da variável `grava_contratos` do Terraform
  (`CARGA_GRAVA_CONTRATOS` na função), ligada desde 08/12/2026, e só vale com a `CARGA_GRAVA_PUBLICACAO` ligada.
  Desligar é uma PR que volta o padrão para `false` em `terraform/variables.tf`. A imagem
  do laço sobe com esse código pela publicação do GitHub. A ordem que a gravação pede é: a migração 0007
  no banco da venda, o zip novo na Lambda `contato-venda-banco` e, por último, a chave. A migração vem antes do zip porque a função do banco nova grava as três colunas da 0007 em toda
  publicação. O laço precisa do teto de 10 minutos: com 120 segundos ele não pede página de contrato, porque guarda
  150 segundos para um pedido inteiro.
- **O portão.** A migração 0006 desta versão é o arquivo `0006_publicacao.sql`. O arquivo `0006_contrato_publicado.sql`,
  do ramo local de 02/12/2026, não está na linha principal e não sobe junto.
- **A primeira carga.** A tabela `publicacao` nasce vazia, então os 28 dias fechados da janela entram na releitura, do
  mais novo para o mais velho. A conta de 28 dias com até 56 páginas, a 30 páginas por rodada, dá umas 53 rodadas, perto
  de 13 horas, e mais que isso quando o Portal está lento, porque a rodada para de pedir página quando faltam 2
  minutos. A releitura grava também a tabela `compra`, e é ela que fecha os dias de 30/11, 01/12, 04/12 e 07/12/2026.
- **Custo.** A função do laço passa de 2 para 10 minutos de teto, com 256 MB. A rodada sem dia incompleto continua
  terminando em segundos. As 53 rodadas longas da primeira carga gastam umas 8 mil GB-segundo, e o plano gratuito da
  Lambda dá 400 mil por mês. O evento `leitura.incompleta` sai no máximo uma vez por dia para cada dia incompleto.

## Pendências desta pasta

- **Estado do Terraform e segredos fora do git.** O `.gitignore` da raiz deixa de fora a pasta `.terraform/`, o `terraform.tfstate` e os `*.tfvars`. A URL do banco fica só no parâmetro SecureString do SSM.
- **Receita no Glue.** A passada única das 27 UFs existe desde 13/11/2026 (`receita_spark.py`) e saiu igual ao filtro Python na amostra real. O job existe desde 13/11/2026 e saiu igual ao filtro Python também na nuvem, na mesma amostra. A duração e o custo na base inteira (uns 7 GB) só se medem na primeira varredura mensal, e o job começa com 2 trabalhadores G.1X, na classe STANDARD e com teto de 60 minutos (variáveis `glue_*`). Um registro de Empresas com quebra de linha dentro de aspas é o único caso em que as duas leituras podem diferir, e o job conta esses casos em `diagnostico_spark.json`. O contêiner da varredura chama o job desde 13/11/2026 às 18:28 (seção acima), e o fluxo mensal existe desde 16/11/2026.
- **SAPL por UF.** O `coletar` lê cada UF por até 500 segundos, e por isso o fluxo diário tem 7 tarefas de até 5 UFs. Em 13/11/2026 as 7 tarefas levaram de 77 segundos (Norte 1) a 4 minutos e 48 segundos (Sudeste).
- **Leitores de pessoa no fluxo diário.** Desde 17/11/2026 o fluxo diário roda, depois do `dom_amm`, a `carga_pncp_assinatura` (`--max-orgaos 300`) e a `carga_portal_prefeitura` (`--max-orgaos 600`), as duas com `--instancia venda --uf MG`. Na prova do mesmo dia, o leitor do PNCP gastou 893 segundos na consulta das compras de 45 dias e 4,44 segundos por prefeitura, e o do portal 1,83 segundo por prefeitura. Três pontos ficam abertos. Da nuvem, 22 de 100 portais responderam 403, e o site que bloqueia fica marcado em `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` e não é tentado de novo. A prefeitura que não deu pessoa e a que não abriu voltam todo dia na frente da fila e gastam o teto. E a tarefa não tem a chave `anthropic`, então a página e o edital que a regra não lê ficam sem leitura. Em 17/11/2026 a `carga_portal_prefeitura` saiu do fluxo diário, para as prefeituras ainda não tentadas ficarem guardadas para a prova das regiões (a mesma leitura saindo da Virgínia e de São Paulo). O job continua na imagem e roda à mão, e o fluxo ficou com 12 tarefas.
- **Fluxos do Airflow.** Os dois fluxos esperam o plano pago da conta, decisão do Ramon. Sem eles, a varredura diária e a mensal não rodam sozinhas.
- **SAPL no arquivo bruto.** As 7 tarefas gravam o mesmo `sapl/resultado.json` no S3 do dia, e fica só o da última. Os CSV por UF e o banco não perdem nada.
- **Imagem no Fargate.** A tarefa do Sul falhou uma vez ao baixar a imagem do ECR (tempo esgotado na rede) e passou na segunda. Desde a v0.5.1 toda tarefa dos dois fluxos tem uma nova tentativa.
- **A próxima imagem da varredura.** A 0.5.4 leva a eleição geral de 2022 e o TSE nas 27 UFs e no BR, e sobe na ordem da seção da v0.5.3. Até ela subir, a imagem 0.1.4 e o fluxo mensal com as 26 UFs continuam como estão.

## A publicação pelo GitHub (08/12/2026)

Desde 08/12/2026 a subida não depende mais do Mac. O workflow `.github/workflows/publica.yml` roda a cada mudança que
entra na main (fora a que só mexe em documento ou em teste) e faz, nesta ordem: a etiqueta da publicação (a versão do
pacote mais 7 caracteres do commit, como `0.5.10-47a80c7`), a imagem do laço para arm64 no ECR, o `terraform plan`
desta pasta com o estado no S3, a trava (`scripts/aws/trava_destruicao.py`, que reprova o plano que apaga ou substitui
recurso, fora o apagamento declarado em `terraform/apagamentos_declarados.toml` desde 21/12/2026, e nunca deixa passar
recurso que guarda dado) e o `terraform apply` do mesmo plano. A credencial é temporária, trocada pelo token do GitHub (OIDC), e o
papel `github-publica-captacao` só aceita este repositório na branch main. O papel, o provedor OIDC e o bucket do
estado ficam em `infra/github`, que só roda no Mac, com login de administrador.

O que mudou em relação à ordem de subida das versões anteriores:

1. **Sem `-target`.** O workflow aplica a pasta inteira, então a função da reserva passa a andar na mesma imagem do
   laço. Ela estava na 0.1.0, porque as subidas com `-target` só trocavam o laço.
2. **A imagem das fontes não muda.** O workflow passa ao plano a imagem que a definição de tarefa já usa. A imagem nova
   das fontes ainda sai do Mac.
3. **A migração e o pacote das funções banco e porta continuam fora.** O workflow monta o zip e guarda como artefato,
   sem trocar o código de nenhuma função. A migração ainda roda do Mac, com o usuário dono.
4. **A chave `grava_publicacao` só muda por PR**, no padrão do `terraform/variables.tf`. O workflow não passa o valor.
5. **Mudança de rede, de bucket ou de repositório de imagem** falha no apply do GitHub com acesso negado, porque o
   papel só lê essas peças. Ela sai do Mac, com login, depois de ampliar o `infra/github`.

Para rodar o plano no Mac, com login: `terraform init -backend-config="bucket=captacao-terraform-estado-<conta>"` e
`terraform plan` com as duas variáveis de imagem (`imagem_laco_uri` e `imagem_fontes_uri`) iguais às que estão no ar.
