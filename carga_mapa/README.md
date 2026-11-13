# carga_mapa: a carga do mapa público na AWS

Esta pasta tem o código e a infraestrutura como código da carga do mapa público (tarefa 4 da captação). Ela foi escrita em 13/11/2026 em `sistema/carga_mapa/` do projeto empregabilidade e veio para este repositório no mesmo dia. O "pode criar" do Ramon saiu em 13/11/2026 ("5.3- Pode criar."), e no mesmo dia o `terraform apply` com o perfil `ramon-admin` criou tudo em us-east-1, menos os dois fluxos do Airflow sem servidor (seção "O que existe na AWS desde 13/11/2026").

A decisão de cada peça, as frases dele e o custo estão registrados no projeto empregabilidade, em `estrategia/escritorio_2026-10/captacao_tarefa4_escopo_2026-11-04.md`, no bloco "Decisão 3, o mix", no fim da Parte 3.

## Como funciona (entrada, o que acontece, saída)

**Entrada.** O relógio da AWS (EventBridge Scheduler) chama o laço do PNCP de 15 em 15 minutos, e o Airflow sem servidor (MWAA Serverless) dispara a varredura diária às 06:00 de Brasília e a mensal no dia 16.

**O que acontece.**
1. O laço (`laco.py`, função Lambda) lê só o fim da lista de compras do dia no PNCP, a partir do cursor guardado no S3. O PNCP não avisa nada (as 12 rotas da API são consulta), então o evento nasce aqui: cada compra nova que ainda aceita proposta vira o evento `compra.aberta` no barramento do EventBridge.
2. A varredura (`fontes.py`, contêiner no Fargate) roda os comandos que o repositório contato já tem (`contato.fontes.<fonte>` e `contato.jobs.carga_fontes`), uma UF por vez, nas 27 UFs.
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
| `terraform/` | Bucket, dois repositórios de imagem, barramento, regra, as duas Lambdas, relógio, alarme, cluster e tarefa do Fargate, papéis e os dois fluxos do Airflow |
| `fluxos/` | Os dois fluxos do Airflow em YAML, que o Terraform preenche e manda para o S3 |
| `dbt/` | O projeto dbt: `cobertura_uf` (quanto do Brasil a carga cobriu) e `calendario_cidade` (a visão da migração 0001, portada) |
| `Dockerfile` | Uma receita e duas imagens arm64: `laco` (Lambda) e `fontes` (Fargate, com o pacote contato e o dbt) |

O teste fica em `tests/test_carga_mapa.py`, ao lado dos outros testes do repositório contato.

## Como testar no Mac, sem AWS

```
cd <raiz do clone do contato>
python3 -m pytest tests/test_carga_mapa.py -q
python3 -m carga_mapa.laco /tmp/rodada_pncp 30
```

O primeiro comando roda 30 testes sem rede. O segundo lê o PNCP de verdade, guarda o bruto e o cursor na pasta e mostra quantos eventos sairiam, sem mandar nada a lugar nenhum.

O que foi conferido em 13/11/2026:
- Os 30 testes passaram, e o `ruff` não achou nada nos arquivos desta pasta.
- O `terraform validate` passou numa cópia fora do projeto, com os provedores aws 6.73.0 e awscc 1.110.0, sem credencial e sem tocar na conta.
- A rodada local das 12:34 leu as 24 páginas do dia em 69 segundos (1.163 dispensas do Brasil, 291 ainda abertas), e a rodada seguinte custou 1 pedido e não trouxe nada repetido.

O que ainda **não** foi conferido: o YAML dos fluxos aceito pelo Airflow sem servidor, porque o serviço não abre no plano gratuito da conta (seção abaixo).

## O que existe na AWS desde 13/11/2026

O estado do Terraform fica em `~/sistemas/carga_mapa/terraform.tfstate`, fora do git e fora da sala, e entra no init: `terraform init -backend-config="path=$HOME/sistemas/carga_mapa/terraform.tfstate"`. A ordem foi a da primeira versão deste README: o `apply` sem imagem (26 recursos), as duas imagens arm64 no ECR e o `apply` com as imagens (mais 13).

- **Criado:** o bucket, os dois repositórios de imagem, o barramento com a regra e o log da `compra.aberta`, as duas Lambdas, o relógio de 15 minutos, o alarme, o cluster e a tarefa do Fargate, os papéis e os dois YAML dos fluxos no S3.
- **Não criado:** os dois fluxos do Airflow sem servidor. O serviço respondeu `SubscriptionRequiredException`, porque a conta está no plano gratuito da AWS (créditos até 02/05/2027), e o plano pago é decisão do Ramon. Até lá, um `terraform apply` inteiro termina com erro nesses dois recursos, e a varredura diária só roda à mão, com `aws ecs run-task` na ordem do `fluxos/carga_diaria.yaml.tftpl`.
- **Usuário restrito do banco:** a tarefa do Fargate roda com `CONTATO_BANCO_RESTRITO=1`, que abre o banco sem bootstrap nem migração. As permissões de escrita do `contato_lambda` saem de `python -m carga_mapa.permissoes`, rodado uma vez com a URL do dono.
- **IBGE:** a API de localidades do IBGE não responde de us-east-1, e a tarefa roda com `CONTATO_IBGE_ORIGEM=dtb`, que lê os municípios do zip da DTB no geoftp do IBGE.

A prova de 13/11/2026:
- A primeira rodada do relógio (17:08) leu 25 páginas do dia, guardou o bruto em `bruto/pncp/publicacao/` e publicou 326 eventos `compra.aberta`, e as duas seguintes publicaram 46 e 8.
- A reserva leu o dia 12/11 inteiro em 653 segundos (86 páginas, 4.255 compras, 800 abertas), perto do limite de 900 segundos da Lambda.
- A varredura diária à mão (IBGE, as 7 tarefas do SAPL, o DOM da AMM e o dbt) levou o banco de 0 para 5.571 municípios, 11.023 pessoas (10.925 do SAPL e 98 do DOM) e 10.731 portas, e o dbt criou as duas visões em `derivado` (PASS=7).

## Pendências desta pasta

- **Estado do Terraform e segredos fora do git.** O `.gitignore` da raiz deixa de fora a pasta `.terraform/`, o `terraform.tfstate` e os `*.tfvars`. A URL do banco fica só no parâmetro SecureString do SSM.
- **Receita em uma passada.** O filtro de hoje passa pelos 21 zips uma vez por UF. A passada única para as 27 UFs é mudança do repositório contato, e vem antes da primeira carga mensal.
- **SAPL por UF.** O `coletar` lê cada UF por até 500 segundos, e por isso o fluxo diário tem 7 tarefas de até 5 UFs. Em 13/11/2026 as 7 tarefas levaram de 77 segundos (Norte 1) a 4 minutos e 48 segundos (Sudeste).
- **Fluxos do Airflow.** Os dois fluxos esperam o plano pago da conta, decisão do Ramon. Sem eles, a varredura diária e a mensal não rodam sozinhas.
- **SAPL no arquivo bruto.** As 7 tarefas gravam o mesmo `sapl/resultado.json` no S3 do dia, e fica só o da última. Os CSV por UF e o banco não perdem nada.
- **Imagem no Fargate.** A tarefa do Sul falhou uma vez ao baixar a imagem do ECR (tempo esgotado na rede) e passou na segunda. O fluxo do Airflow precisa de nova tentativa em cada tarefa.
