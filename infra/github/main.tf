# Entrada: a conta do login de administrador. Saída: o bucket do estado, o provedor OIDC do GitHub, o papel que o
# workflow .github/workflows/publica.yml assume e as três políticas dele.

data "aws_caller_identity" "conta" {}

locals {
  conta        = data.aws_caller_identity.conta.account_id
  rc           = "${var.regiao}:${local.conta}"
  balde_estado = "${var.nome_estado}-${local.conta}"
  dados        = "arn:aws:s3:::${var.prefixo}-${local.conta}"
  papeis       = "arn:aws:iam::${local.conta}:role/${var.prefixo}-*"
  funcoes      = "arn:aws:lambda:${local.rc}:function:${var.prefixo}-*"
  topicos      = "arn:aws:sns:${local.rc}:${var.prefixo}-*"
  jobs_glue    = "arn:aws:glue:${local.rc}:job/${var.prefixo}-*"
  # Os serviços que recebem um papel carga-mapa-* (laço, relógio, contêiner, Glue e Airflow sem servidor).
  servicos = [
    "lambda.amazonaws.com",
    "scheduler.amazonaws.com",
    "ecs-tasks.amazonaws.com",
    "glue.amazonaws.com",
    "airflow-serverless.amazonaws.com",
  ]
}

# ---------- o bucket do estado do Terraform ----------

resource "aws_s3_bucket" "estado" {
  bucket = local.balde_estado

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "estado" {
  bucket = aws_s3_bucket.estado.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "estado" {
  bucket = aws_s3_bucket.estado.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "estado" {
  bucket                  = aws_s3_bucket.estado.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# O bucket recusa pedido sem TLS.
data "aws_iam_policy_document" "estado_so_tls" {
  statement {
    sid       = "SoComTLS"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.estado.arn, "${aws_s3_bucket.estado.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "estado" {
  bucket     = aws_s3_bucket.estado.id
  policy     = data.aws_iam_policy_document.estado_so_tls.json
  depends_on = [aws_s3_bucket_public_access_block.estado]
}

# Cada apply grava uma versão nova do estado. A versão antiga fica var.dias_das_versoes_antigas dias, para voltar atrás.
resource "aws_s3_bucket_lifecycle_configuration" "estado" {
  bucket     = aws_s3_bucket.estado.id
  depends_on = [aws_s3_bucket_versioning.estado]

  rule {
    id     = "apaga-a-versao-antiga-do-estado"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days = var.dias_das_versoes_antigas
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

# ---------- o vínculo com o GitHub (OIDC) ----------

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

# Só o workflow do repositório var.repositorio, rodando na branch var.ramo, troca o token do GitHub por credencial.
data "aws_iam_policy_document" "confianca" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${var.sujeito}:ref:refs/heads/${var.ramo}"]
    }
  }
}

resource "aws_iam_role" "github" {
  name                 = var.nome_papel
  description          = "Publicacao da captacao pelo GitHub Actions (OIDC), so da branch ${var.ramo} de ${var.repositorio}"
  assume_role_policy   = data.aws_iam_policy_document.confianca.json
  max_session_duration = 3600
  # O teto (teto.tf): nem a política que o próprio papel escrever por PR passa dele.
  permissions_boundary = aws_iam_policy.teto["publicacao"].arn
}

# ---------- as permissões do papel ----------
# A regra das três políticas: o papel lê o que o terraform plan precisa ler, escreve só no que uma publicação muda
# (recurso com o nome carga-mapa-*), e não apaga nada, fora a revisão antiga da definição de tarefa, a trava do
# estado, desde 21/12/2026, o relógio carga-mapa-* que a trava libera quando o apagamento está declarado,
# e, desde 23/12/2026, a função do teste de São Paulo, que o próprio teste cria (regra TesteDeSaoPaulo). Rede (grupo de segurança), configuração de bucket e de repositório de imagem ficam só de leitura: mudança
# nelas falha no apply com acesso negado, até um administrador ampliar esta pasta.

locals {
  politicas = {
    # O estado do carga_mapa/terraform (só o objeto dele e a trava) e as imagens do ECR.
    "estado-e-imagem" = [
      { Sid = "ListaOEstado", Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.estado.arn },
      {
        Sid      = "LeEGravaOEstado", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"],
        Resource = "${aws_s3_bucket.estado.arn}/${var.chave_estado}"
      },
      {
        Sid      = "TravaDoEstado", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
        Resource = "${aws_s3_bucket.estado.arn}/${var.chave_estado}.tflock"
      },
      { Sid = "EntraNoRegistroDeImagens", Effect = "Allow", Action = "ecr:GetAuthorizationToken", Resource = "*" },
      {
        Sid = "MandaELeAImagem", Effect = "Allow",
        Action = [
          "ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart",
          "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer",
          "ecr:DescribeImages", "ecr:DescribeRepositories", "ecr:ListTagsForResource", "ecr:GetLifecyclePolicy",
          "ecr:GetRepositoryPolicy",
        ],
        Resource = "arn:aws:ecr:${local.rc}:repository/${var.prefixo}-*"
      },
    ]

    # O que o terraform plan lê. Nada aqui devolve dado de tabela nem conteúdo de log. O único segredo ao alcance é a
    # variável de ambiente da função da migração (a URL do dono do banco), pelo lambda:Get* das funções da carga.
    "leitura" = [
      {
        Sid = "DescreveSemDado", Effect = "Allow",
        Action = [
          "ec2:Describe*", "ecs:Describe*", "ecs:List*", "logs:Describe*", "logs:List*", "cloudwatch:Describe*",
          "cloudwatch:List*", "events:Describe*", "events:List*", "scheduler:Get*", "scheduler:List*",
          "airflow-serverless:Get*", "airflow-serverless:List*", "sns:GetSubscriptionAttributes",
          "cloudformation:GetResource", "cloudformation:GetResourceRequestStatus", "cloudformation:ListResources",
        ],
        Resource = "*"
      },
      {
        Sid = "PapeisDaCarga", Effect = "Allow",
        Action = [
          "iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies",
          "iam:ListInstanceProfilesForRole", "iam:ListRoleTags",
        ],
        Resource = local.papeis
      },
      { Sid = "FuncoesDaCarga", Effect = "Allow", Action = ["lambda:Get*", "lambda:List*"], Resource = local.funcoes },
      { Sid = "TopicoDeAlerta", Effect = "Allow", Action = ["sns:Get*", "sns:List*"], Resource = local.topicos },
      { Sid = "JobDoGlue", Effect = "Allow", Action = ["glue:GetJob", "glue:GetTags"], Resource = local.jobs_glue },
      { Sid = "BaldeDeDados", Effect = "Allow", Action = ["s3:Get*", "s3:ListBucket"], Resource = local.dados },
      {
        Sid      = "FluxosEScript", Effect = "Allow", Action = "s3:GetObject*",
        Resource = ["${local.dados}/fluxos/*", "${local.dados}/glue/*"]
      },
    ]

    # O que uma publicação muda. Nenhuma ação apaga recurso, fora a revisão antiga da definição de tarefa e o relógio
    # da carga (regra ApagaRelogio).
    "escrita" = [
      {
        Sid = "FuncoesDaCarga", Effect = "Allow",
        Action = [
          "lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration", "lambda:CreateFunction",
          "lambda:PutFunctionEventInvokeConfig", "lambda:UpdateFunctionEventInvokeConfig", "lambda:TagResource",
          "lambda:PutFunctionConcurrency",    # o limite de cópias da função do banco do piloto (compras_funcoes.tf, 27/12/2026)
          "lambda:DeleteFunctionConcurrency", # tira o limite, e a função continua: sem ela a volta do pacote parava no meio do apply
        ],
        Resource = local.funcoes
      },
      # A migração do banco (decisão de 08/12/2026): o workflow chama a função da rede privada, que abre o banco com
      # o usuário dono. É a única função que o papel chama. A URL do dono fica na variável de ambiente dela, então o
      # lambda:Get* da política de leitura mostra essa URL a este papel, que já roda código com ela ao publicar.
      {
        Sid      = "ChamaAMigracao", Effect = "Allow", Action = "lambda:InvokeFunction",
        Resource = "arn:aws:lambda:${local.rc}:function:${var.prefixo}-migracao"
      },
      # O piloto de compras (18/12/2026, carga_mapa/terraform/compras_funcoes.tf): o workflow chama a migração do banco
      # compras-piloto (com o dono) e a função do banco do piloto (a prova de uma gravação e uma leitura, com o usuário
      # restrito). Desde 24/12/2026 ele chama também a cópia noturna, só com o toque que acorda as cópias das funções que a
      # publicação acabou de trocar (contato/copias_do_sentido.py). Só essas três. O papel já troca o código delas pela regra
      # FuncoesDaCarga, então chamar não dá a ele nada que a troca do código não desse.
      {
        Sid = "ChamaAsFuncoesDoBancoDoPiloto", Effect = "Allow", Action = "lambda:InvokeFunction",
        Resource = [
          "arn:aws:lambda:${local.rc}:function:${var.prefixo}-compras-migracao",
          "arn:aws:lambda:${local.rc}:function:${var.prefixo}-compras-banco",
          "arn:aws:lambda:${local.rc}:function:${var.prefixo}-compras-copia",
        ]
      },
      # O endereço da tela do piloto (passo 5): a função carga-mapa-compras-tela ganha o endereço próprio da Lambda
      # (function URL), e o site repassa para ele o caminho /prefeituras/compras/. Só essa função, e sem apagar o
      # endereço. A permissão pública do endereço sai pela regra GatilhoDeFuncao da política cercado (lambda:AddPermission).
      {
        Sid      = "EnderecoDaTelaDoPiloto", Effect = "Allow",
        Action   = ["lambda:CreateFunctionUrlConfig", "lambda:UpdateFunctionUrlConfig"],
        Resource = "arn:aws:lambda:${local.rc}:function:${var.prefixo}-compras-tela"
      },
      # A função do banco do contato fica fora do prefixo e fora do Terraform. O papel só troca o código dela e lê o
      # estado da troca. Ele não chama a função nem muda a configuração dela.
      {
        Sid      = "PacoteDaFuncaoDoBanco", Effect = "Allow",
        Action   = ["lambda:UpdateFunctionCode", "lambda:GetFunctionConfiguration"],
        Resource = "arn:aws:lambda:${local.rc}:function:contato-venda-banco"
      },
      {
        Sid    = "DefinicaoDeTarefa", Effect = "Allow",
        Action = ["ecs:RegisterTaskDefinition", "ecs:DeregisterTaskDefinition", "ecs:TagResource"], Resource = "*"
      },
      {
        Sid      = "FluxosEScript", Effect = "Allow", Action = ["s3:PutObject", "s3:PutObjectTagging"],
        Resource = ["${local.dados}/fluxos/*", "${local.dados}/glue/*"]
      },
      {
        Sid      = "RegrasDeEvento", Effect = "Allow", Action = ["events:PutRule", "events:PutTargets", "events:TagResource"],
        Resource = "arn:aws:events:${local.rc}:rule/${var.prefixo}*"
      },
      { Sid = "TopicoDeAlerta", Effect = "Allow", Action = ["sns:SetTopicAttributes", "sns:TagResource"], Resource = local.topicos },
      {
        Sid      = "Relogio", Effect = "Allow", Action = ["scheduler:UpdateSchedule", "scheduler:CreateSchedule"],
        Resource = "arn:aws:scheduler:${local.rc}:schedule/default/${var.prefixo}-*"
      },
      # Apagar relógio da carga (21/12/2026). A trava (scripts/aws/trava_destruicao.py) libera o apagamento declarado em
      # carga_mapa/terraform/apagamentos_declarados.toml, e sem esta ação o apply liberado parava com acesso negado. Só
      # relógio com o nome carga-mapa-*, o mesmo recorte da regra Relogio. O teto da publicação já deixa.
      {
        Sid      = "ApagaRelogio", Effect = "Allow", Action = "scheduler:DeleteSchedule",
        Resource = "arn:aws:scheduler:${local.rc}:schedule/default/${var.prefixo}-*"
      },
      {
        Sid      = "Alarme", Effect = "Allow", Action = ["cloudwatch:PutMetricAlarm", "cloudwatch:TagResource"],
        Resource = "arn:aws:cloudwatch:${local.rc}:alarm:${var.prefixo}-*"
      },
      # O filtro que conta linhas do registro de uma função da carga (22/12/2026, Decisão 122): o alarme da conexão
      # recusada do banco do piloto lê o registro da função, porque ela devolve a falha como resposta. O teto já deixa.
      {
        Sid      = "GruposDeLog", Effect = "Allow",
        Action   = ["logs:CreateLogGroup", "logs:PutRetentionPolicy", "logs:TagResource", "logs:PutMetricFilter"],
        Resource = "arn:aws:logs:${local.rc}:log-group:*${var.prefixo}*"
      },
      { Sid = "JobDoGlue", Effect = "Allow", Action = ["glue:UpdateJob", "glue:TagResource"], Resource = local.jobs_glue },
      {
        Sid      = "FluxosDoAirflow", Effect = "Allow",
        Action   = ["airflow-serverless:UpdateWorkflow", "airflow-serverless:TagResource"],
        Resource = "arn:aws:airflow-serverless:${local.rc}:workflow/${var.prefixo}-*"
      },
      # O fluxo novo ainda não tem nome nem ARN quando nasce (o serviço põe um sufixo sorteado), e o serviço confere a
      # criação em workflow/*. Em 12/12/2026 a criação do fluxo tcemg voltou negada com a regra acima, que só tinha
      # workflow/carga-mapa-*. As outras ações do recurso (AWS::MWAAServerless::Workflow) já estão nas políticas.
      {
        Sid      = "CriaFluxoDoAirflow", Effect = "Allow",
        Action   = ["airflow-serverless:CreateWorkflow", "airflow-serverless:TagResource"],
        Resource = "arn:aws:airflow-serverless:${local.rc}:workflow/*"
      },
      # O provedor awscc fala com o Airflow sem servidor pelo Cloud Control, que não aceita restrição por recurso.
      { Sid = "CloudControl", Effect = "Allow", Action = ["cloudformation:UpdateResource", "cloudformation:CreateResource"], Resource = "*" },
      # Papel de IAM: só cria e muda papel com o nome carga-mapa-*, e nunca apaga.
      {
        Sid      = "PapeisDaCarga", Effect = "Allow",
        Action   = ["iam:CreateRole", "iam:PutRolePolicy", "iam:UpdateAssumeRolePolicy", "iam:UpdateRole", "iam:TagRole"],
        Resource = local.papeis
      },
      # Das políticas prontas da AWS, só as duas que o carga_mapa/terraform usa podem ser anexadas.
      {
        Sid = "SoAsDuasPoliticasDaAWS", Effect = "Allow", Action = "iam:AttachRolePolicy", Resource = local.papeis,
        Condition = {
          ArnEquals = {
            "iam:PolicyARN" = [
              "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy",
              "arn:aws:iam::aws:policy/service-role/AWSGlueServiceRole",
            ]
          }
        }
      },
      {
        Sid       = "EntregaOsPapeisAosServicos", Effect = "Allow", Action = "iam:PassRole", Resource = local.papeis,
        Condition = { StringEquals = { "iam:PassedToService" = local.servicos } }
      },
    ]

    # O que a publicação precisa para aplicar esta pasta (o estado dela, a leitura do IAM, a política do próprio
    # papel e a do usuário dos agentes) e para criar peça nova da carga sem o administrador: gatilho de função,
    # bucket, tópico de aviso, repositório de imagem e job. Tudo em recurso com o nome do projeto, e tudo por baixo
    # do teto da publicação (teto.tf). Das ações que apagam, entram só a trava do estado desta pasta e a versão antiga
    # de uma política (a AWS guarda no máximo 5 versões). Tirar política de papel ou de usuário é destruição no plano,
    # e a trava para a publicação antes.
    "cercado" = [
      {
        Sid      = "EstadoDoVinculo", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"],
        Resource = "${aws_s3_bucket.estado.arn}/${var.chave_estado_vinculo}"
      },
      {
        Sid      = "TravaDoEstadoDoVinculo", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
        Resource = "${aws_s3_bucket.estado.arn}/${var.chave_estado_vinculo}.tflock"
      },
      { Sid = "ConfiguracaoDoBaldeDoEstado", Effect = "Allow", Action = "s3:Get*", Resource = aws_s3_bucket.estado.arn },
      { Sid = "LeituraDoIAM", Effect = "Allow", Action = ["iam:Get*", "iam:List*"], Resource = "*" },
      {
        Sid    = "PoliticasDoPapelEDosAgentes", Effect = "Allow",
        Action = ["iam:CreatePolicy", "iam:CreatePolicyVersion", "iam:DeletePolicyVersion", "iam:TagPolicy"],
        Resource = [
          "arn:aws:iam::${local.conta}:policy/${var.nome_papel}-*",
          "arn:aws:iam::${local.conta}:policy/agentes-*",
        ]
      },
      {
        Sid       = "AnexaAoProprioPapel", Effect = "Allow", Action = "iam:AttachRolePolicy", Resource = aws_iam_role.github.arn,
        Condition = { ArnLike = { "iam:PolicyARN" = "arn:aws:iam::${local.conta}:policy/${var.nome_papel}-*" } }
      },
      {
        Sid      = "PoliticasDoUsuarioDosAgentes", Effect = "Allow",
        Action   = ["iam:AttachUserPolicy", "iam:PutUserPolicy"],
        Resource = "arn:aws:iam::${local.conta}:user/${var.usuario_agentes}"
      },
      {
        Sid    = "TetoDosPapeisDaCarga", Effect = "Allow",
        Action = "iam:PutRolePermissionsBoundary", Resource = local.papeis
      },
      { Sid = "GatilhoDeFuncao", Effect = "Allow", Action = ["lambda:AddPermission", "lambda:RemovePermission"], Resource = local.funcoes },
      {
        Sid = "BaldeNovo", Effect = "Allow",
        Action = [
          "s3:CreateBucket", "s3:PutBucket*", "s3:GetBucket*", "s3:ListBucket", "s3:PutEncryptionConfiguration",
          "s3:GetEncryptionConfiguration", "s3:PutLifecycleConfiguration", "s3:GetLifecycleConfiguration",
          "s3:GetAccelerateConfiguration", "s3:GetReplicationConfiguration",
        ],
        Resource = "arn:aws:s3:::${var.prefixo}-*"
      },
      {
        Sid      = "TopicoNovo", Effect = "Allow",
        Action   = ["sns:CreateTopic", "sns:Subscribe", "sns:Unsubscribe", "sns:SetSubscriptionAttributes"],
        Resource = local.topicos
      },
      {
        Sid = "RepositorioDeImagem", Effect = "Allow",
        Action = [
          "ecr:CreateRepository", "ecr:PutLifecyclePolicy", "ecr:SetRepositoryPolicy", "ecr:TagResource",
          "ecr:PutImageTagMutability", "ecr:PutImageScanningConfiguration",
        ],
        Resource = "arn:aws:ecr:${local.rc}:repository/${var.prefixo}-*"
      },
      { Sid = "JobNovoDoGlue", Effect = "Allow", Action = "glue:CreateJob", Resource = local.jobs_glue },
    ]

    # O disparo à mão do leitor da noite (21/12/2026, .github/workflows/leitor-da-noite-manual.yml): subir UMA tarefa da definição
    # carga-mapa-compras-leitura-imagem (qualquer revisão) e entregar a ela só os dois papéis dela, o de execução da carga e o da tarefa,
    # e só ao ECS. Nada mais: não registra definição nem muda o relógio por esta política. Aplicada pela própria publicação.
    "disparo-manual" = [
      {
        Sid       = "SobeATarefaDoLeitorDaNoite", Effect = "Allow", Action = "ecs:RunTask",
        Resource  = "arn:aws:ecs:${local.rc}:task-definition/${var.prefixo}-compras-leitura-imagem:*"
        Condition = { ArnEquals = { "ecs:cluster" = "arn:aws:ecs:${local.rc}:cluster/${var.prefixo}" } }
      },
      {
        Sid = "EntregaSoOsPapeisDaTarefaDoLeitor", Effect = "Allow", Action = "iam:PassRole",
        Resource = [
          "arn:aws:iam::${local.conta}:role/${var.prefixo}-fontes-execucao",
          "arn:aws:iam::${local.conta}:role/${var.prefixo}-compras-leitura-imagem",
        ]
        Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
      },
      # O teste à mão do diário do TCE-MG a partir de São Paulo (23/12/2026, .github/workflows/teste-sao-paulo.yml). Só esta função, que
      # nasce e é apagada na mesma rodada. É a única função que este papel apaga. O papel que ela recebe passa pela regra
      # EntregaOsPapeisAosServicos, e o teto da publicação aceita carga-mapa-* em sa-east-1 desde a PR 288.
      {
        Sid      = "TesteDeSaoPaulo", Effect = "Allow",
        Action   = ["lambda:CreateFunction", "lambda:GetFunction", "lambda:InvokeFunction", "lambda:DeleteFunction"],
        Resource = "arn:aws:lambda:sa-east-1:${local.conta}:function:${var.prefixo}-teste-diario-tce-mg"
      },
      # A função que repassa o pedido ao diário do TCE-MG a partir de São Paulo (23/12/2026, Decisão 174,
      # carga_mapa/terraform/compras_diario_de_minas.tf): a publicação lê, cria e troca o código dela. Não chama e não apaga.
      # Só esta função: o que o Terraform lê dela (GetFunction, GetFunctionCodeSigningConfig e ListVersionsByFunction) aceita o nome.
      {
        Sid      = "LeFuncaoEmSaoPaulo", Effect = "Allow", Action = ["lambda:Get*", "lambda:List*"],
        Resource = "arn:aws:lambda:sa-east-1:${local.conta}:function:${var.prefixo}-compras-diario-de-minas"
      },
      {
        Sid = "PublicaFuncaoEmSaoPaulo", Effect = "Allow",
        Action = [
          "lambda:CreateFunction", "lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration", "lambda:TagResource",
        ],
        Resource = "arn:aws:lambda:sa-east-1:${local.conta}:function:${var.prefixo}-compras-diario-de-minas"
      },
    ]

    # O banco do piloto de compras de Contagem (18/12/2026, opção B do Ramon: a publicação cria e muda o banco). Entra
    # o aws_db_instance compras-piloto do carga_mapa/terraform: a publicação lê a descrição das instâncias, cria e muda
    # só a compras-piloto, e usa a chave padrão do RDS só pelo próprio RDS (disco cifrado). Fora daqui ficam apagar
    # banco ou cópia, ler segredo, decifrar com a chave e mexer em grupo de segurança: o banco usa o grupo que já existe
    # (contato-venda-db). As mesmas ações estão no teto da publicação (tetos/publicacao.json.tftpl).
    "banco-do-piloto" = [
      { Sid = "LeituraDoRDS", Effect = "Allow", Action = ["rds:Describe*", "rds:ListTagsForResource"], Resource = "*" },
      {
        Sid    = "CriaEMudaOBancoDoPiloto", Effect = "Allow",
        Action = ["rds:CreateDBInstance", "rds:ModifyDBInstance", "rds:AddTagsToResource"],
        Resource = [
          "arn:aws:rds:${local.rc}:db:compras-piloto",
          "arn:aws:rds:${local.rc}:subgrp:default",
          "arn:aws:rds:${local.rc}:pg:default.postgres16",
          "arn:aws:rds:${local.rc}:og:default:postgres-16",
        ]
      },
      {
        Sid       = "ChaveDoDiscoViaRDS", Effect = "Allow", Action = ["kms:DescribeKey", "kms:CreateGrant"],
        Resource  = "arn:aws:kms:${local.rc}:key/*",
        Condition = { StringEquals = { "kms:ViaService" = "rds.${var.regiao}.amazonaws.com" } }
      },
    ]
  }
}

resource "aws_iam_policy" "github" {
  for_each    = local.politicas
  name        = "${var.nome_papel}-${each.key}"
  description = "Papel ${var.nome_papel}: ${each.key}"
  policy      = jsonencode({ Version = "2012-10-17", Statement = each.value })
}

resource "aws_iam_role_policy_attachment" "github" {
  for_each   = aws_iam_policy.github
  role       = aws_iam_role.github.name
  policy_arn = each.value.arn
}
