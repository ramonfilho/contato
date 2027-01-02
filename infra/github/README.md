# O vínculo entre o GitHub e a AWS

Esta pasta é um Terraform à parte. Ela cria as três peças que deixam o GitHub publicar na AWS sem senha nem chave
guardada. Até a PR de 11/12/2026 ela só rodava no Mac, com login de administrador. Depois que o administrador
aplicar essa PR uma vez (seção "Os tetos", no fim), o workflow de publicação
(`.github/workflows/publica.yml`) passa a aplicar esta pasta a cada publicação, por baixo de um teto de permissão.

## O que ela cria

1. **O bucket do estado do Terraform**, `captacao-terraform-estado-<conta>`. Ele é privado, criptografado (AES256),
   tem versionamento, bloqueia acesso público, recusa pedido sem TLS e guarda cada versão antiga do estado por 90
   dias. Ele guarda dois estados: `carga_mapa/terraform.tfstate`, que é o da pasta `carga_mapa/terraform`, e
   `infra_github/terraform.tfstate`, que é o desta pasta.
2. **O provedor OIDC do GitHub** (`token.actions.githubusercontent.com`). Com ele a AWS confere o token que o GitHub
   emite para cada execução de workflow.
3. **O papel `github-publica-captacao`** e as três políticas dele. O papel só pode ser assumido pelo workflow do
   repositório `ramonfilho/contato` rodando na branch `main`. Workflow de outra branch, de PR ou de outro repositório
   é recusado pela AWS.

## O que o papel pode e o que não pode

| Política | O que dá |
|---|---|
| `estado-e-imagem` | Ler e gravar o objeto `carga_mapa/terraform.tfstate` e a trava dele, e mandar e ler imagem nos repositórios `carga-mapa-*` do ECR. |
| `leitura` | O que o `terraform plan` precisa ler. Nada aqui devolve linha de tabela nem conteúdo de log. O único segredo ao alcance é a variável de ambiente da função da migração (a URL do dono do banco), pela leitura das funções `carga-mapa-*`. |
| `escrita` | O que uma publicação muda, sempre em recurso com o nome `carga-mapa-*`: funções, definição de tarefa, fluxos e script no S3, regras de evento, política do tópico de alerta, relógio, alarme, grupos de log, job do Glue, fluxos do Airflow e papéis de IAM. |

Desde 08/12/2026 a política `escrita` tem duas permissões fora dessa regra geral. O papel chama uma função só, a
`carga-mapa-migracao`, que aplica a mudança de banco de dentro da rede privada com o usuário dono. E ele troca o
código da função `contato-venda-banco`, que fica fora do prefixo, sem poder chamá-la nem mudar a configuração dela.
Quem publica na branch principal roda, portanto, código com o usuário dono do banco, e é essa a decisão de pôr a
migração na publicação. Desde 18/12/2026 o papel chama também as duas funções do banco do piloto de compras e cria o
endereço da tela do piloto (seção "As funções do piloto de compras", no fim).

O papel não apaga recurso. As exceções são a revisão antiga da definição de tarefa do ECS, o objeto da trava do
estado e, desde 21/12/2026, o relógio `carga-mapa-*` (regra `ApagaRelogio`, `scheduler:DeleteSchedule`), que a trava
da publicação deixa apagar quando o endereço está declarado em `carga_mapa/terraform/apagamentos_declarados.toml`. Ele também não muda rede (grupo de segurança), configuração de bucket nem de repositório de imagem, e não
alcança o banco por fora da função da migração, o próprio papel, o provedor OIDC nem o estado desta pasta. Uma mudança dessas no
`carga_mapa/terraform` falha no apply do GitHub com acesso negado, e sai do Mac, com login.

Papel de IAM: o papel do GitHub só cria e muda papel com o nome `carga-mapa-*`, só anexa as duas políticas prontas
da AWS que a carga usa, e só entrega esses papéis aos cinco serviços da carga. Ele consegue escrever política em
linha nesses papéis, porque o Terraform da carga precisa disso. O teto de permissão que fecharia esse caminho
(permissions boundary) ainda não existe, e está na lista 2 do `O_QUE_EXISTE.md`.

## Como aplicar

A mudança entra por PR, como todo código, e depois do merge alguém aplica no Mac:

```
aws login --remote --profile ramon-admin
cd infra/github
terraform init -backend-config="bucket=captacao-terraform-estado-$(aws sts get-caller-identity --profile ramon-admin --query Account --output text)"
AWS_PROFILE=ramon-admin terraform plan
AWS_PROFILE=ramon-admin terraform apply
```

O ARN do papel (a saída `papel_arn`) fica na variável `AWS_PAPEL_PUBLICACAO` do repositório no GitHub, que não é
segredo:

```
gh variable set AWS_PAPEL_PUBLICACAO --repo ramonfilho/contato --body "<papel_arn>"
```

## Como nasceu (08/12/2026)

O bucket não existia, então o primeiro apply rodou com o estado num arquivo local, e o estado foi movido para o
bucket logo depois (`terraform init -migrate-state`). No mesmo dia o estado do `carga_mapa/terraform` saiu de
`~/sistemas/carga_mapa/terraform.tfstate` para o bucket, com os mesmos 65 recursos e o mesmo plano antes e depois da
mudança.

## O sujeito do token (08/12/2026)

O repositório usa o sujeito imutável do GitHub. O `sub` do token vem como
`repo:<dono>@<número do dono>/<repositório>@<número do repositório>:ref:refs/heads/main`, em vez de vir só com os nomes.
O papel confere esse valor inteiro, e o começo dele fica na variável `sujeito`. Com o valor só de nomes, a primeira
publicação falhou em 08/12/2026 com "Not authorized to perform sts:AssumeRoleWithWebIdentity". Para conferir o começo
do sujeito: `gh api repos/<dono>/<repositório>/actions/oidc/customization/sub`.

## A leitura do perfil agentes (11/12/2026)

O arquivo `agentes.tf` põe uma política em linha, `agentes-leitura-da-carga`, no usuário `agentes-captacao`, que é o
perfil `agentes` da linha de comando. Ela só tem ação de leitura. O usuário nasceu fora deste Terraform em 06/11/2026,
então o arquivo só cita o nome dele, e a política antiga (`agentes-captacao-politica`) fica como está.

| Bloco | O que libera |
|---|---|
| `InscricaoDoAlerta` | Ler quantas inscrições do tópico `carga-mapa-alerta` estão confirmadas ou pendentes, e a lista delas. |
| `TarefaDoConteiner` | Ler a revisão da definição de tarefa da carga, a imagem para onde ela aponta e a tarefa que rodou ou parou. |
| `ImagensDaCarga` | Ler as etiquetas e as datas das imagens dos repositórios `carga-mapa-*`, sem baixar imagem. |
| `RegrasDeEvento` | Ler as regras que mandam o e-mail de alerta e o alvo de cada uma. |
| `JobDaReceita` | Ler o job da Receita no Glue e o resultado de cada execução. |
| `FluxosDaCarga` | Ler os fluxos diário e mensal do Airflow e o resultado de cada rodada. |
| `MetricasDosAlarmes` | Ler os números por trás dos alarmes, como erros e duração de cada função por hora. |
| `APropriaPolitica` | Ler o texto da política antiga do próprio usuário. |

Em 11/12/2026 as oito leituras foram testadas com o perfil `agentes`, uma a uma, e todas voltaram negadas. O usuário
não aplica a política sozinho, porque a política antiga dele nega toda ação de IAM com "User" no nome, e o papel do
GitHub não alcança usuário de IAM. A aplicação pede o administrador uma vez, com um comando só, no Terminal:

```
export AWS_PROFILE=ramon-admin && aws login --remote --profile ramon-admin && cd infra/github && terraform init -input=false -backend-config="bucket=captacao-terraform-estado-205138673153" && terraform apply -target=aws_iam_user_policy.agentes_leitura_da_carga
```

O plano mostra 1 recurso a criar e nenhum a mudar ou destruir, e o Terraform pede o "yes" antes de aplicar. Depois
disso o perfil `agentes` passa a ler essas peças sem login, porque a chave dele fica no Keychain e não vence.

## A chamada ao modelo de linguagem pelo perfil agentes (11/12/2026)

O arquivo `agentes.tf` ganhou uma política gerenciada (um documento de permissão com nome próprio na conta),
`agentes-modelo-de-linguagem`, anexada ao mesmo usuário `agentes-captacao`. Ela não é política em linha porque a
soma das políticas em linha de um usuário tem teto de 2.048 caracteres na AWS: a `agentes-leitura-da-carga` ocupa
1.595 e esta ocuparia 1.173. A primeira versão, em linha, foi aplicada pelo comando em 11/12/2026 às 20:12 e a
permissão não apareceu no perfil. Ela serve para medir, e depois rodar, a conferência por modelo de linguagem dos contratos que os
termos de busca acham.

| Bloco | O que libera |
|---|---|
| `ListaDosModelos` | Ler a lista dos modelos e dos perfis de inferência do Bedrock na região da conta, e se a conta já tem cada modelo liberado. |
| `ChamadaPeloPerfilDeInferencia` | Chamar os modelos da variável `modelos_do_agente` pelo perfil de inferência dos Estados Unidos (o endereço que começa com `us.`). |
| `ChamadaNoModeloSoPeloPerfil` | A mesma chamada, no modelo para onde o perfil entrega o pedido, só quando o pedido veio por um desses perfis. |
| `AssinaturaDoModeloSoPeloBedrock` | As três ações da loja da AWS (AWS Marketplace) que a primeira chamada a um modelo de terceiro exige, só quando o pedido chega à loja pelo Bedrock (12/12/2026, seção "A assinatura do modelo de linguagem na loja da AWS"). |
| `CotaDoBedrockLerEPedir` | Ler o valor aplicado de uma cota, o histórico de pedidos dela e pedir aumento, só quando o serviço da cota é o Bedrock (12/12/2026, seção "A cota do Bedrock: ler e pedir aumento"). |
| `CotaDeQualquerServicoSoLer` | As seis leituras do Service Quotas que não aceitam a condição do serviço: a lista de serviços, a lista de cotas de um serviço, os valores padrão, um pedido pelo identificador e o histórico geral de pedidos (12/12/2026, mesma seção). |

A variável nasce com dois modelos: o Claude Haiku 4.5 e o Claude Sonnet 4.5. Nenhum outro modelo passa, e a política
não tem a chamada com resposta em pedaços nem a criação de recurso.

Em 11/12/2026 o perfil `agentes` teve negadas a lista dos modelos, a lista dos perfis de inferência e uma chamada
mínima ao Haiku 4.5. Como a lista foi negada, os dois identificadores não foram conferidos na conta: o do Haiku 4.5
apareceu na resposta da AWS à chamada negada, e o do Sonnet 4.5 veio da documentação pública. O Claude 3 Haiku
respondeu "This model version has reached the end of its life" e ficou fora. O que também não foi conferido: se a
conta já mandou o formulário de uso que a Anthropic pede no primeiro uso dos modelos dela no Bedrock.

A aplicação pede o administrador uma vez, com um comando só, no Terminal, de dentro da pasta do repositório:

```
export AWS_PROFILE=ramon-admin && aws login --remote --profile ramon-admin && cd infra/github && terraform init -input=false -backend-config="bucket=captacao-terraform-estado-205138673153" && terraform apply -target=aws_iam_user_policy_attachment.agentes_modelo_de_linguagem
```

O plano deve mostrar 2 recursos a criar (a política e o anexo dela ao usuário) e nenhum a mudar ou destruir, e o Terraform pede o "yes" antes de aplicar.
O primeiro passo do agente depois disso é a lista (`aws bedrock list-inference-profiles --profile agentes`), para
trocar na variável o identificador que não existir.

## Os tetos (11/12/2026)

Um teto de permissão (permissions boundary) é uma política que a AWS confere por cima de todas as outras: a
permissão só vale quando está na política E no teto. O arquivo `teto.tf` cria três tetos, com o texto na pasta
`tetos/`, e o administrador os aplica uma vez. Depois disso a publicação aplica esta pasta sozinha, e toda mudança de
permissão passa por PR, CI e publicação.

| Teto | Em quem fica | O que deixa | O que veda |
|---|---|---|---|
| `captacao-teto-da-publicacao` | O papel `github-publica-captacao` | Os serviços que a captação usa (funções, relógio, regras de evento, tópico de aviso, bucket, registro, alarme, contêiner, imagem, Glue, Airflow, chamada ao modelo de linguagem e papéis e políticas do projeto), em recurso com nome `carga-mapa-*`, `contato-*` ou `captacao-*`. | Criar ou mudar usuário, chave de acesso, senha, grupo e provedor de login. Faturamento, rede, segredo e todo banco (RDS) que não seja o `compras-piloto`, que nem entram na lista, e apagar qualquer banco. Mudar a própria confiança, tirar um teto ou escrever nos tetos. Escrever política em papel ou em usuário que não tenha teto. |
| `captacao-teto-dos-servicos` | Os 9 papéis `carga-mapa-*` (no `carga_mapa/terraform`) | O que uma peça da carga faz quando roda: registro, bucket, chamar função, ler parâmetro, rodar tarefa e job, publicar aviso, interface de rede da função, chamada ao modelo de linguagem e, desde 12/12/2026, o pedido e a parada do trabalho em lote do modelo (seção "O lote do modelo de linguagem"). | Qualquer escrita no IAM. Entregar a um serviço um papel de fora do projeto. |
| `captacao-teto-dos-agentes` | O usuário `agentes-captacao` | O que o perfil já fazia em 11/12/2026, mais a leitura das peças da carga, a chamada ao modelo de linguagem, o disparo da carga (tarefa, job e fluxo) e, desde 12/12/2026, a assinatura de modelo na loja da AWS, só quando o pedido chega pelo Bedrock, e a leitura e o pedido de aumento da cota do Bedrock no Service Quotas (o pedido preso ao Bedrock, e as leituras de qualquer serviço). | Usuário, chave, senha, faturamento e envio de e-mail, como a política antiga dele já vedava. Qualquer escrita no IAM. |

O que muda na prática:

1. Permissão nova para o perfil `agentes` é uma PR no `agentes.tf`. A publicação aplica, e a AWS corta o que passar
   do teto dos agentes.
2. Permissão nova para o próprio papel da publicação é uma PR no `main.tf` (a política `cercado` ou as outras três).
   A publicação aplica, e a AWS corta o que passar do teto da publicação.
3. Papel novo da carga nasce com `permissions_boundary = local.teto_dos_servicos`. Sem essa linha a AWS recusa a
   criação e a política dele.
4. Mudança num arquivo da pasta `tetos/` para a publicação com acesso negado, de propósito. Subir um teto é decisão
   do administrador, com `terraform apply` no Mac.

Quem funde uma PR na branch principal passa a decidir, sozinho, qualquer permissão do papel e do perfil `agentes`
que caiba no teto. O teto é o que o administrador concede de uma vez.

O comando único do administrador, de dentro da sala desta PR, antes do merge:

```
export AWS_PROFILE=ramon-admin && (aws sts get-caller-identity > /dev/null 2>&1 || aws login --remote --profile ramon-admin) && cd ~/contato.worktrees/publicacao-aplica-vinculo-com-teto/infra/github && terraform init -input=false -backend-config="bucket=captacao-terraform-estado-205138673153" && terraform apply
```

O plano esperado tem 1 recurso a importar (o usuário `agentes-captacao`), 5 a criar (os três tetos, a política
`cercado` e o anexo dela ao papel), 2 a mudar (o teto no papel e o teto no usuário) e nenhum a destruir. O Terraform
pede o "yes" antes de aplicar. Plano diferente disso: responder "no" e devolver a saída à sessão.

Esse comando foi rodado em 11/12/2026 às 21:36.

## A assinatura do modelo de linguagem na loja da AWS (12/12/2026)

O primeiro uso de um modelo de terceiro no Bedrock aceita, em nome da conta, a oferta dele no AWS Marketplace (a loja
da AWS). A AWS exige de quem faz essa primeira chamada as ações `aws-marketplace:Subscribe` e
`aws-marketplace:ViewSubscriptions`, e a documentação do Bedrock pede também a `aws-marketplace:Unsubscribe`. Em
11/12/2026 às 21:38 a chamada mínima do perfil `agentes` ao Claude Haiku 4.5 voltou negada por falta delas, e os
tetos aplicados naquele dia não as listavam.

O teto dos agentes e a política `agentes-modelo-de-linguagem` ganharam as três ações, presas à condição
`aws:CalledViaLast = bedrock.amazonaws.com`: a ação só vale quando o pedido chega à loja pelo Bedrock. É a mesma
trava da política gerenciada `AmazonBedrockLimitedAccess`, da AWS, lida em 12/12/2026 em
https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AmazonBedrockLimitedAccess.html (a da AWS aceita
também o endereço `bedrock-mantle.amazonaws.com`, que a captação não usa e ficou de fora). O perfil não assina nada
direto na loja. A chamada continua presa aos modelos da variável `modelos_do_agente`, então modelo novo é uma PR
nessa variável, sem comando do administrador.

O teto da publicação e o teto dos serviços não mudaram. Subir o teto dos agentes é ato do administrador, e a
publicação é barrada de escrever nos tetos. Por isso o comando abaixo roda antes de esta PR ser publicada: publicada
antes dele, a publicação para com acesso negado na mudança do teto.

```
export AWS_PROFILE=ramon-admin && (aws sts get-caller-identity > /dev/null 2>&1 || aws login --remote --profile ramon-admin) && cd ~/contato.worktrees/publicacao-aplica-vinculo-com-teto/infra/github && terraform init -input=false -backend-config="bucket=captacao-terraform-estado-205138673153" && terraform apply && aws bedrock-runtime converse --region us-east-1 --model-id us.anthropic.claude-haiku-4-5-20251001-v1:0 --messages '[{"role":"user","content":[{"text":"Responda só: ok"}]}]' --inference-config maxTokens=5 --query 'output.message.content[0].text' --output text
```

O plano esperado tem 2 recursos a mudar (o teto `captacao-teto-dos-agentes` e a política
`agentes-modelo-de-linguagem`, cada um com uma versão nova), nenhum a criar e nenhum a destruir. O Terraform pede o
"yes". Plano diferente disso: responder "no" e devolver a saída à sessão. A última parte do comando é a primeira
chamada ao Claude Haiku 4.5, feita pelo administrador, que assina o modelo para a conta. A resposta esperada é "ok".
Se vier aviso de assinatura em andamento, a AWS pede até 15 minutos e só essa última parte roda de novo.

Esse comando foi rodado em 12/12/2026, perto das 08:40. A assinatura passou, e a chamada parou na cota (seção abaixo).

## A cota do Bedrock: ler e pedir aumento (12/12/2026)

Com a assinatura do modelo resolvida, a chamada mínima do perfil `agentes` ao Claude Haiku 4.5 voltou três vezes, às
08:42, às 08:46 e às 08:49 de 12/12/2026, com "ThrottlingException: Too many tokens per day". A causa provável é a
cota de tokens por dia dos modelos da Anthropic, que a AWS aplica em 0 em conta nova. A leitura da cota com o perfil
`agentes` (`aws service-quotas list-service-quotas`) voltou negada pelo teto dos agentes, que não listava o Service
Quotas (o serviço da AWS que guarda o valor aplicado de cada cota da conta e recebe o pedido de aumento).

O teto dos agentes e a política `agentes-modelo-de-linguagem` ganharam duas declarações, as duas só com ações do
Service Quotas e sem nada que crie, mude ou apague recurso da captação:

| Bloco | O que libera |
|---|---|
| `CotaDoBedrockLerEPedir` | Ler o valor aplicado de uma cota (`GetServiceQuota`), o histórico de pedidos dela (`ListRequestedServiceQuotaChangeHistoryByQuota`) e pedir aumento (`RequestServiceQuotaIncrease`), só quando o serviço da cota é o Bedrock (condição `servicequotas:service = bedrock`). |
| `CotaDeQualquerServicoSoLer` | As seis leituras que não aceitam essa condição: `ListServices`, `ListServiceQuotas`, `ListAWSDefaultServiceQuotas`, `GetAWSDefaultServiceQuota`, `GetRequestedServiceQuotaChange` e `ListRequestedServiceQuotaChangeHistory`. Só leitura. |

A divisão vem da referência de ações do Service Quotas, lida em 12/12/2026 em
https://docs.aws.amazon.com/service-authorization/latest/reference/list_servicequotas.html: das nove ações, só
`GetServiceQuota`, `ListRequestedServiceQuotaChangeHistoryByQuota` e `RequestServiceQuotaIncrease` aceitam a chave de
condição `servicequotas:service`. Numa ação que não aceita a chave, a condição `StringEquals` nunca casa e a ação
fica negada, por isso as seis leituras vão sem condição. O pedido de aumento, a única ação de escrita, fica sempre
preso ao Bedrock. O perfil não abre chamado no suporte (`CreateSupportCase` ficou de fora) e não mexe no modelo de
cotas da organização. O `cloudwatch:*` que o teto já tinha não mudou.

Subir o teto dos agentes é ato do administrador, então o comando roda antes de esta PR ser publicada:

```
export AWS_PROFILE=ramon-admin && (aws sts get-caller-identity > /dev/null 2>&1 || aws login --remote --profile ramon-admin) && cd ~/contato.worktrees/publicacao-aplica-vinculo-com-teto/infra/github && terraform init -input=false -backend-config="bucket=captacao-terraform-estado-205138673153" && terraform apply && aws service-quotas list-service-quotas --region us-east-1 --service-code bedrock --query "Quotas[?contains(QuotaName, 'Haiku 4.5')].[QuotaName,Value,Adjustable,QuotaCode]" --output table
```

O plano esperado tem 2 recursos a mudar (o teto `captacao-teto-dos-agentes` e a política
`agentes-modelo-de-linguagem`, cada um com uma versão nova), nenhum a criar e nenhum a destruir. O Terraform pede o
"yes". Plano diferente disso: responder "no" e devolver a saída à sessão. A última parte lista as cotas do Haiku 4.5
na conta, com o nome, o valor aplicado, se a cota é ajustável e o código dela. Depois disso o perfil `agentes` lê a
mesma lista e pede o aumento sozinho, sem comando do administrador.

O que não foi conferido antes desse comando: o plano contra a conta real, que pede o administrador. O
`terraform validate` passou nas duas pastas, e `tests/test_teto_de_permissoes.py` confere que cada teto cabe no
limite de 6.144 caracteres da AWS e libera toda ação que as políticas de hoje usam.

## O papel da publicação cria fluxo do Airflow (12/12/2026)

Em 12/12/2026 as publicações das PRs 98 e 100 pararam no `terraform apply` do `carga_mapa/terraform`, ao criar o fluxo
`tcemg` (`awscc_mwaaserverless_workflow.fluxo`, em `fontes.tf`). O erro foi `not authorized to perform:
airflow-serverless:CreateWorkflow on resource: ...:workflow/*`. Um fluxo novo ainda não tem nome nem ARN quando nasce,
porque o serviço põe um sufixo sorteado no nome (o fluxo diário é `workflow/carga-mapa-diario-c7xdo5S9sh`), e por isso
a AWS confere a criação em `workflow/*`. A regra `FluxosDoAirflow` da política `escrita` só liberava
`workflow/carga-mapa-*`. Os fluxos `diario` e `mensal` nasceram pelo Terraform do Mac, antes de a publicação aplicar
a carga, e o papel só os atualiza.

A PR 102 deixou a criação do fluxo `tcemg` atrás da variável `fluxo_tce_mg_ligado`, desligada, e as publicações
voltaram a passar. Esta mudança abre a criação: a regra nova `CriaFluxoDoAirflow` libera
`airflow-serverless:CreateWorkflow` e `airflow-serverless:TagResource` em `workflow/*`, e a `FluxosDoAirflow` fica só
com a atualização e a etiqueta nos fluxos da carga. O papel continua sem apagar fluxo.

As ações vêm do esquema do recurso `AWS::MWAAServerless::Workflow` (o bloco `handlers.create.permissions`), lido em
12/12/2026 no arquivo `aws-mwaaserverless-workflow.json` do pacote público de esquemas do CloudFormation
(https://schema.cloudformation.us-east-1.amazonaws.com/CloudformationSchema.zip):

| Ação da criação | Onde o papel já tem |
|---|---|
| `airflow-serverless:CreateWorkflow` e `airflow-serverless:TagResource` | Na regra nova `CriaFluxoDoAirflow`, em `workflow/*` |
| `airflow-serverless:GetWorkflow` | Na política `leitura` (`airflow-serverless:Get*`) |
| `s3:GetObject` e `s3:GetObjectVersion` | Na política `leitura` (`s3:GetObject*` em `fluxos/*` do bucket de dados) |
| `logs:CreateLogGroup` e `logs:DescribeLogGroups` | Na `escrita` (grupo com `carga-mapa` no nome, como `/aws/mwaa-serverless/carga-mapa`) e na `leitura` |
| `iam:GetRole` e `iam:PassRole` | Na `cercado` (`iam:Get*`) e na `escrita` (papel `carga-mapa-*` entregue a `airflow-serverless.amazonaws.com`) |
| `iam:CreateServiceLinkedRole` | Fica de fora. Ela só serve quando o serviço ainda não tem o papel dele na conta, e os fluxos `diario` e `mensal` já existem |
| `kms:CreateGrant` e `kms:GenerateDataKey` | Ficam de fora. O fluxo não tem chave própria (a `encryption_configuration` dos fluxos de hoje está vazia) |

O teto da publicação já libera `airflow-serverless:*` e não veda nada do Airflow, então este bloco não muda teto.

## O lote do modelo de linguagem: o teto dos serviços (12/12/2026)

A passada mensal que classifica os contratos novos roda pelo lote do Bedrock (o trabalho em lote), porque a chamada sob
demanda ao Claude Haiku 4.5 tem cota 0 de tokens por dia na conta. O `carga_mapa/terraform/lote_modelo.tf`, que chega
com a PR 101, declara o papel que o Bedrock assume (`carga-mapa-lote-modelo-bedrock`), as pastas `modelo/entrada/` e
`modelo/saida/` do bucket de dados e a função `carga-mapa-lote-modelo`, que pede o trabalho. Os dois papéis novos levam
o teto dos serviços, como todo papel da carga.

O pedido do trabalho (`bedrock:CreateModelInvocationJob`) e a parada dele (`bedrock:StopModelInvocationJob`) não
estavam na lista do teto dos serviços, que só tinha `bedrock:InvokeModel*`, `bedrock:Get*` e `bedrock:List*`. Sem
elas a AWS corta as duas ações da função, mesmo com a política dela. O teto dos serviços ganhou as duas, e nada mais:
a leitura (`GetModelInvocationJob`) e a lista (`ListModelInvocationJobs`) já cabiam no `Get*` e no `List*`, e a entrega
do papel ao Bedrock (`iam:PassRole`) já cabia no teto, presa aos papéis `carga-mapa-*` e `contato-*`. O teto dos
agentes e o da publicação não mudaram, e o perfil `agentes` continua sem pedir trabalho em lote. A mudança veio da PR
101, igual, para as duas permissões do dia saírem num comando só.

## O comando do administrador para as duas permissões (12/12/2026)

As duas mudanças desta PR mexem em permissão: a política `escrita` é do próprio papel da publicação, e o teto dos
serviços só muda com o administrador. Por isso o administrador aplica as duas antes do merge, de dentro da sala desta
PR, como no comando dos tetos de 11/12/2026. A sala é a branch principal de agora mais as duas mudanças. O merge não
pode vir antes: ele dispara a publicação, que aplicaria a política `escrita` sozinha e pararia com acesso negado no
teto, como o `.github/workflows/publica.yml` avisa no passo do vínculo, e toda publicação seguinte pararia no mesmo
passo.

```
export AWS_PROFILE=ramon-admin && (aws sts get-caller-identity > /dev/null 2>&1 || aws login --remote --profile ramon-admin) && cd ~/contato.worktrees/publicacao-cria-fluxo-airflow/infra/github && terraform init -input=false -backend-config="bucket=captacao-terraform-estado-205138673153" && terraform apply -target='aws_iam_policy.github["escrita"]' -target='aws_iam_policy.teto["servicos"]'
```

O plano esperado tem 2 recursos a mudar, nenhum a criar e nenhum a destruir (`Plan: 0 to add, 2 to change, 0 to
destroy.`): a política `github-publica-captacao-escrita`, com uma versão nova que traz o bloco `CriaFluxoDoAirflow`, e
o teto `captacao-teto-dos-servicos`, com uma versão nova que acrescenta as duas ações do lote. O Terraform avisa que o
`-target` está em uso e pede o "yes", e o fim esperado é `Apply complete! Resources: 0 added, 2 changed, 0 destroyed.`
Plano diferente disso: responder "no" e devolver a saída à sessão. O `-target` deixa de fora qualquer outra diferença
da pasta.

Onde conferir cada uma no console, na aba de permissões de cada política:

- A política `escrita`: https://us-east-1.console.aws.amazon.com/iam/home?region=us-east-1#/policies/details/arn%3Aaws%3Aiam%3A%3A205138673153%3Apolicy%2Fgithub-publica-captacao-escrita?section=permissions
- O teto dos serviços: https://us-east-1.console.aws.amazon.com/iam/home?region=us-east-1#/policies/details/arn%3Aaws%3Aiam%3A%3A205138673153%3Apolicy%2Fcaptacao-teto-dos-servicos?section=permissions

Depois do apply, esta PR entra na branch principal antes de qualquer outra publicação. A publicação aplica esta pasta a
partir da branch principal: sem o merge, ela voltaria a política `escrita` para a versão antiga e pararia ao tentar
voltar o teto. Com esta PR na branch principal, a PR 101 publica o lote do modelo, e uma PR que troca o padrão de
`fluxo_tce_mg_ligado` para `true` cria o fluxo `tcemg`, a carga do dia 20.

O que não foi conferido antes desse comando: o plano contra a conta real, que pede o administrador. O
`terraform validate` passou, e `tests/test_teto_de_permissoes.py` confere a regra nova, o teto dos serviços com as
duas ações do lote e que cada teto cabe no limite de 6.144 caracteres.

## O envio do arquivo de uma fonte fechada pelo perfil agentes (16/12/2026)

Fonte fechada é a que só abre pelo navegador. O Mac baixa o que mudou no site e o manda ao S3 com o perfil `agentes`
(`contato/envio_de_fonte_fechada.py`). A política gerenciada nova `agentes-envio-de-fonte-fechada`, no fim do
`agentes.tf`, escreve essa permissão no código: listar, gravar e reler só o que está em `bruto/<fonte>/` do bucket de
dados, para cada fonte da variável `fontes_fechadas`. Apagar fica de fora, porque o envio nunca apaga.

Ela não dá nada que o perfil ainda não tivesse. A política antiga dele (`agentes-captacao-politica`, de fora deste
Terraform) já grava em qualquer bucket, e o teto dos agentes já libera o S3. O que muda é o envio continuar funcionando
no dia em que a antiga for apertada. Nenhuma chave nova entra no Mac.

Nenhum comando do administrador é preciso. O papel da publicação já cria política com o nome `agentes-*` e a anexa ao
usuário `agentes-captacao`, e o plano esperado desta pasta na publicação é de 2 recursos a criar (a política e o anexo),
nenhum a mudar e nenhum a destruir. O plano contra a conta real não foi rodado antes do merge, porque ele pede a
credencial da publicação. O `terraform validate` passou, e `tests/test_fonte_fechada.py` confere que a permissão cobre
as mesmas fontes do registro e só a pasta delas.

Duas coisas das seções de 12/12/2026 mudaram de estado. A variável `fluxo_tce_mg_ligado` agora se chama
`fluxo_fontes_fechadas_ligado`, porque a carga da nuvem serve qualquer fonte fechada. E a permissão de criar fluxo do
Airflow (`CriaFluxoDoAirflow`) está aplicada: em 15/12/2026 a publicação do commit 4fa52f7 comparou a conta com esta
pasta e o plano respondeu "No changes". Ligar a carga das 21:00 é uma PR que troca o padrão da variável para `true`,
depois da prova descrita em `docs/runbook.md`, na seção "A fonte fechada".

## O banco do piloto de compras (18/12/2026)

O Ramon escolheu, em 18/12/2026, a opção B para o banco do piloto: "pacote do banco, opção B de bola." A publicação
passa a criar e mudar uma instância RDS só, a `compras-piloto` (`carga_mapa/terraform/banco_compras_piloto.tf`), pela
política `banco-do-piloto` e por três entradas no teto da publicação: a leitura da descrição das instâncias, a criação e
a mudança da `compras-piloto`, e o uso da chave padrão do RDS só pelo próprio RDS (o disco cifrado). Apagar banco ou
cópia, ler segredo, decifrar com a chave e mexer em grupo de segurança continuam fora.

Para caber no limite da AWS (6.144 caracteres sem espaço, e o teste pede menos de 5.944), o teto da publicação perdeu
os rótulos `Sid` de cada bloco e o bloco que repetia o veto aos tetos (`captacao-teto-*`), porque o bloco das políticas
do projeto já veda a escrita em toda política fora de `github-publica-captacao-*`, `agentes-*`, `carga-mapa-*` e
`contato-*`. A leitura do RDS entrou na lista do primeiro bloco. O texto renderizado passou de 5.803 para 5.826
caracteres, e `tests/test_teto_de_permissoes.py` confere o veto aos três tetos pelo recurso, sem depender do rótulo.

O teto só sobe pela mão do administrador. O `terraform apply` desta pasta roda no Mac, com o perfil `ramon-admin`, a
partir do ramo `banco-compras-piloto-2026-12-18`, e o merge da PR vem logo depois, sem outra publicação no meio: uma
publicação da linha principal nesse intervalo tentaria voltar o teto (acesso negado) e tirar a política nova (a trava
de destruição para antes).

## As funções do piloto de compras (18/12/2026)

O piloto de compras de Contagem tem as funções `carga-mapa-compras-*`, declaradas em `carga_mapa/terraform/compras_funcoes.tf`
(a migração do banco `compras-piloto` e a função do banco do piloto), e vai ter a função da tela, com endereço próprio. A
política `escrita` ganhou duas regras:

| Regra | Ação | Recurso |
|---|---|---|
| `ChamaAsFuncoesDoBancoDoPiloto` | `lambda:InvokeFunction` | `carga-mapa-compras-migracao` e `carga-mapa-compras-banco` |
| `EnderecoDaTelaDoPiloto` | `lambda:CreateFunctionUrlConfig` e `lambda:UpdateFunctionUrlConfig` | `carga-mapa-compras-tela` |

O resto do que o piloto cria já cabia nas regras de antes, sempre em nome `carga-mapa-*`: a função, o papel com o teto dos
serviços, o grupo de log, o relógio, o alarme e a permissão pública do endereço (`lambda:AddPermission`, na regra
`GatilhoDeFuncao` da política `cercado`). O papel continua sem apagar o endereço (`lambda:DeleteFunctionUrlConfig` ficou de
fora).

Nenhum teto muda. O teto da publicação libera `lambda:*` e só veda a chamada, a mudança de função e a permissão de função
fora de `carga-mapa-*` e `contato-*`. Por isso esta mudança não pede o administrador: a publicação aplica a política
`escrita` no passo do vínculo, antes do plano da carga, e o plano esperado desta pasta é
`Plan: 0 to add, 1 to change, 0 to destroy.` A política `escrita` passou de 3.466 para 3.931 caracteres sem espaço (o
limite da AWS é 6.144), e o teto da publicação continua em 5.826.

O repasse do site até a tela: o endereço da Lambda abre sem login da AWS (autorização `NONE`), e a função do Cloudflare
Pages que atende `/prefeituras/compras/` manda junto um cabeçalho com um segredo. A tela recusa com 403 o pedido sem o
segredo certo, antes de chamar o banco. O segredo nasce uma vez, fora do repositório, e fica no segredo do repositório no
GitHub (que a publicação passa ao Terraform como variável sensível) e no segredo do projeto do Cloudflare Pages. Assim
nenhuma ação de segredo da AWS entra nas políticas.

O que não foi conferido: o plano contra a conta real, que pede a credencial da publicação, e a primeira vez em que a
publicação reescreve a própria política (as mudanças da `escrita` de 12/12/2026 e da `banco-do-piloto` de 18/12/2026
foram aplicadas pelo administrador, porque mexiam num teto). O `terraform validate` passou, e
`tests/test_teto_de_permissoes.py` confere as duas regras e que as cinco ações do piloto cabem no teto de hoje.

## O limite de cópias de uma função (28/12/2026)

A função do banco do piloto passa a ter até 15 cópias (`reserved_concurrent_executions`, em `carga_mapa/terraform/compras_funcoes.tf`). A regra `FuncoesDaCarga` da política `escrita`
ganhou `lambda:PutFunctionConcurrency`, que põe o limite, e `lambda:DeleteFunctionConcurrency`, que o tira quando o pacote volta atrás. Nenhuma das duas apaga função.

Nenhum comando do administrador é preciso. O teto da publicação já libera `lambda:*` nas funções `carga-mapa-*`, e a publicação muda a própria política no passo do vínculo, antes da
carga. Isso já aconteceu duas vezes na mesma publicação em 22/12/2026: a permissão de apagar relógio foi usada 23 segundos depois de dada (publicação 51044590344), e a de criar
filtro de log, 30 segundos depois (publicação 51190865963). A AWS não promete prazo, e por isso o workflow ganhou um passo entre os dois: ele pergunta pelo limite de uma função que não
existe até a resposta deixar de ser acesso negado. Sem a permissão em 3 minutos, a publicação para antes do apply da carga, com nenhuma função trocada.

## O e-mail da senha esquecida (27/12/2026)

O teto dos serviços ganhou uma regra só: mandar e-mail pelo remetente do domínio `acesso.bring-data.com`. O teto não sobe por `terraform apply` desta vez. Quem o sobe é o comando do
administrador, que também cria o remetente no SES e os seis registros na Cloudflare: `python3 scripts/aws/liga_o_email_da_senha.py --aplicar`. Sem `--aplicar` ele só ensaia, e com `--volta` ele desfaz.
O teto é a última coisa que muda, depois de a AWS confirmar o domínio. Se o comando parar antes disso, as outras publicações seguem normais, e rodar de novo continua dali.

O comando roda antes de o lote que leva este pacote entrar na linha principal, porque entrar já publica, e sem outra publicação no meio. Antes dele, a publicação deste pacote para com acesso negado. Depois que ele termina, para a de um lote sem este pacote.
