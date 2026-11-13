# carga_mapa: a carga do mapa público na AWS

Esta pasta tem o código e a infraestrutura como código da carga do mapa público (tarefa 4 da captação). Ela foi escrita em 13/11/2026 em `sistema/carga_mapa/` do projeto empregabilidade e veio para este repositório no mesmo dia. O "pode criar" do Ramon saiu em 13/11/2026 ("5.3- Pode criar."), mas **nada dela existe na AWS ainda**: o perfil `agentes` da CLI não pode criar papel IAM, repositório ECR, barramento do EventBridge, grupo de log, alarme nem ECS, e a sessão do `ramon-admin` venceu em 10/11/2026.

A decisão de cada peça, as frases dele e o custo estão registrados no projeto empregabilidade, em `estrategia/escritorio_2026-10/captacao_tarefa4_escopo_2026-11-04.md`, no bloco "Decisão 3, o mix", no fim da Parte 3.

## Como funciona (entrada, o que acontece, saída)

**Entrada.** O relógio da AWS (EventBridge Scheduler) chama o laço do PNCP de 15 em 15 minutos, e o Airflow sem servidor (MWAA Serverless) dispara a varredura diária às 06:00 de Brasília e a mensal no dia 16.

**O que acontece.**
1. O laço (`laco.py`, função Lambda) lê só o fim da lista de compras do dia no PNCP, a partir do cursor guardado no S3. O PNCP não avisa nada (as 12 rotas da API são consulta), então o evento nasce aqui: cada compra nova que ainda aceita proposta vira o evento `compra.aberta` no barramento do EventBridge.
2. A varredura (`fontes.py`, contêiner no Fargate) roda os comandos que o repositório contato já tem (`contato.fontes.<fonte>` e `contato.jobs.carga_fontes`), uma UF por vez, nas 27 UFs. Na varredura mensal, o filtro da Receita sai do contêiner: `receita_nuvem.py` regrava os 20 zips em pedaços UTF-8 no S3, o job do Glue (`receita_spark.py`) filtra as 27 UFs numa passada só, e o filtrado desce para a mesma pasta que a carga lê.
3. A reserva diária (`laco.handler_reconciliacao`) relê o dia de ontem inteiro no PNCP e fecha o que o laço não viu.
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
| `receita_spark.py` | O job do Glue (Spark 4.1.1): o filtro da Receita das 27 UFs numa passada, com os mesmos arquivos, byte a byte, que `contato.fontes.receita.preparar` grava |
| `receita_nuvem.py` | O lado do contêiner: zip para pedaços UTF-8 de 2 milhões de linhas no S3, a chamada do job, a espera e a descida do filtrado |
| `spark_local.py` | O Spark local do teste e da prova, com heap de 1 GB e o Java abaixo de 2 GB. Não vai para a nuvem |
| `terraform/` | Bucket, dois repositórios de imagem, barramento, regra, as duas Lambdas, relógio, alarme, cluster e tarefa do Fargate, o job do Glue da Receita (`glue.tf`), papéis e os dois fluxos do Airflow |
| `fluxos/` | Os dois fluxos do Airflow em YAML, que o Terraform preenche e manda para o S3 |
| `dbt/` | O projeto dbt: `cobertura_uf` (quanto do Brasil a carga cobriu) e `calendario_cidade` (a visão da migração 0001, portada) |
| `Dockerfile` | Uma receita e duas imagens arm64: `laco` (Lambda) e `fontes` (Fargate, com o pacote contato e o dbt) |

Os testes ficam em `tests/test_carga_mapa.py` e `tests/test_receita_spark.py`, ao lado dos outros testes do repositório contato. A prova com dado real da Receita fica em `analises/receita_spark_prova.py`.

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

O que **não** foi conferido, porque só existe com recurso criado: as imagens Docker, o YAML dos fluxos aceito pelo serviço, o dbt contra o banco e a duração de cada tarefa na nuvem.

## O que espera o "pode criar" dele

1. `terraform apply` com as duas variáveis de imagem vazias cria o que não depende de imagem: bucket, repositórios, barramento, regra, grupos de log, papéis e o job do Glue da Receita, com o script dele no bucket.
2. As duas imagens são construídas (comandos no topo do `Dockerfile`) e mandadas para o ECR.
3. `terraform apply -var imagem_laco_uri=... -var imagem_fontes_uri=...` cria as Lambdas, o relógio, o alarme, a tarefa do Fargate e os dois fluxos.

O laço minuto a minuto é uma variável: `-var intervalo_pncp_minutos=1`.

## Pendências desta pasta

- **Estado do Terraform e segredos fora do git.** O `.gitignore` da raiz deixa de fora a pasta `.terraform/`, o `terraform.tfstate` e os `*.tfvars`. A URL do banco fica só no parâmetro SecureString do SSM.
- **Permissão do dbt.** O usuário do banco de `/contato/venda/banco_url` é restrito, e o dbt precisa criar visões no esquema `derivado`. Quem dá essa permissão é o dono do banco, numa migração do repositório contato.
- **Receita no Glue.** A passada única das 27 UFs existe desde 13/11/2026 (`receita_spark.py`) e saiu igual ao filtro Python na amostra real. A duração e o custo na base inteira só se medem depois do apply, e o job começa com 2 trabalhadores G.1X, na classe STANDARD e com teto de 60 minutos (variáveis `glue_*`). Um registro de Empresas com quebra de linha dentro de aspas é o único caso em que as duas leituras podem diferir, e o job conta esses casos em `diagnostico_spark.json`.
- **SAPL por UF.** O `coletar` lê cada UF por até 500 segundos, e por isso o fluxo diário tem 7 tarefas de até 5 UFs. A duração real no Brasil inteiro ainda não foi medida.
