# O vínculo entre o GitHub e a AWS

Esta pasta é um Terraform à parte. Ela cria as três peças que deixam o GitHub publicar na AWS sem senha nem chave
guardada, e só roda no Mac, com login de administrador. O workflow de publicação
(`.github/workflows/publica.yml`) não aplica esta pasta e não alcança nada do que ela cria.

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
migração na publicação.

O papel não apaga recurso. As duas exceções são a revisão antiga da definição de tarefa do ECS e o objeto da trava
do estado. Ele também não muda rede (grupo de segurança), configuração de bucket nem de repositório de imagem, e não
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
