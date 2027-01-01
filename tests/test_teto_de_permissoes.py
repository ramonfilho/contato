"""Os tetos de permissão da captação (infra/github/teto.tf e a pasta infra/github/tetos).

Entram os três arquivos de teto, com a conta e a região trocadas por valores de teste, e os arquivos do Terraform que
dão permissão ao papel do GitHub, ao usuário dos agentes e aos papéis da carga.
Os testes conferem o que dá para conferir sem a conta da AWS: cada teto é um JSON válido e cabe no limite de 6.144
caracteres da AWS, toda ação que as políticas de hoje usam cabe no teto de quem a usa (o teto não tira nada do que
já funciona), o teto da publicação nega usuário, chave e a escrita nos próprios tetos, os 9 papéis da carga levam o
teto dos serviços, e a publicação aplica a pasta infra/github com plano, trava e apply antes da carga.
O que estes testes não conferem: o plano contra a conta real, que pede o administrador.
"""
import json
import re
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
VINCULO = RAIZ / "infra" / "github"
CARGA = RAIZ / "carga_mapa" / "terraform"
LIMITE_DA_AWS = 6144
# Nomes entre aspas com dois-pontos que são chave de condição ou ação de confiança, e não ação de política.
# lambda:InvokeFunctionUrl é a ação da aws_lambda_permission do endereço da tela (compras_tela.tf), que vale na política da função e não no papel dela.
NAO_SAO_ACAO = {"iam:PolicyARN", "iam:PassedToService", "iam:PermissionsBoundary", "bedrock:InferenceProfileArn",
                "servicequotas:service", "s3:prefix", "lambda:InvokeFunctionUrl", "sts:AssumeRole", "sts:AssumeRoleWithWebIdentity",
                "kms:ViaService", "ecs:cluster"}


def teto(nome: str) -> dict:
    texto = (VINCULO / "tetos" / f"{nome}.json.tftpl").read_text(encoding="utf-8")
    texto = texto.replace("${conta}", "111122223333").replace("${rc}", "us-east-1:111122223333")
    return json.loads(texto.replace("${regiao}", "us-east-1"))


def lista(valor) -> list[str]:
    return [valor] if isinstance(valor, str) else list(valor)


def liberadas(documento: dict) -> list[str]:
    return [acao for bloco in documento["Statement"] if bloco["Effect"] == "Allow" for acao in lista(bloco["Action"])]


def negadas_em_tudo(documento: dict) -> list[str]:
    return [acao for bloco in documento["Statement"]
            if bloco["Effect"] == "Deny" and bloco.get("Resource") == "*" and "Condition" not in bloco
            for acao in lista(bloco["Action"])]


def acoes_do_terraform(*arquivos: Path) -> set[str]:
    achadas: set[str] = set()
    for arquivo in arquivos:
        achadas |= set(re.findall(r'"([a-z0-9-]+:[A-Za-z*]+)"', arquivo.read_text(encoding="utf-8")))
    return {acao for acao in achadas if not acao.startswith("aws:") and acao not in NAO_SAO_ACAO}


def cabe(acao: str, padroes: list[str]) -> bool:
    return any(fnmatchcase(acao, padrao) for padrao in padroes)


def negada_sem_condicao(documento: dict, acao: str, recurso: str) -> bool:
    """Algum bloco Deny sem condição pega a ação nesse recurso (pelo Resource, ou por ficar fora do NotResource)."""
    for bloco in documento["Statement"]:
        if bloco["Effect"] != "Deny" or "Condition" in bloco or not cabe(acao, lista(bloco["Action"])):
            continue
        if "Resource" in bloco and cabe(recurso, lista(bloco["Resource"])):
            return True
        if "NotResource" in bloco and not cabe(recurso, lista(bloco["NotResource"])):
            return True
    return False


def bloco_de_deny(documento: dict, chave: str, sufixo: str) -> dict:
    """O bloco Deny cuja condição (chave) ou cujo NotResource termina com o sufixo dado."""
    for bloco in documento["Statement"]:
        if bloco["Effect"] != "Deny":
            continue
        condicao = bloco.get("Condition", {}).get("ArnNotEquals", {}).get(chave, "")
        fora = bloco.get("NotResource", "")
        if (chave and condicao.endswith(sufixo)) or (not chave and isinstance(fora, str) and fora.endswith(sufixo)):
            return bloco
    raise AssertionError(f"nenhum bloco Deny com {chave or 'NotResource'} terminando em {sufixo}")


@pytest.mark.parametrize("nome", ["publicacao", "servicos", "agentes"])
def test_cada_teto_e_json_valido_e_cabe_no_limite_da_aws(nome):
    documento = teto(nome)
    assert documento["Version"] == "2012-10-17"
    assert len(json.dumps(documento, separators=(",", ":"))) < LIMITE_DA_AWS - 200
    # O Sid é só um rótulo. O teto da publicação ficou sem ele em 18/12/2026, para caber o banco do piloto de compras.
    nomes = [bloco["Sid"] for bloco in documento["Statement"] if "Sid" in bloco]
    assert len(nomes) == len(set(nomes)) and all(re.fullmatch(r"[A-Za-z0-9]+", sid) for sid in nomes)


def test_o_teto_da_publicacao_nao_tira_nada_do_que_o_papel_ja_faz():
    padroes = liberadas(teto("publicacao"))
    fora = sorted(acao for acao in acoes_do_terraform(VINCULO / "main.tf") if not cabe(acao, padroes))
    assert fora == []


def test_o_teto_dos_agentes_nao_tira_nada_do_que_o_perfil_ja_faz():
    padroes = liberadas(teto("agentes"))
    fora = sorted(acao for acao in acoes_do_terraform(VINCULO / "agentes.tf") if not cabe(acao, padroes))
    assert fora == []


def test_o_teto_dos_servicos_nao_tira_nada_do_que_os_papeis_da_carga_ja_fazem():
    padroes = liberadas(teto("servicos"))
    condicoes = {"ses:FromAddress"}       # chave de condição, e não ação: diz de qual remetente a tela pode mandar
    fora = sorted(acao for acao in acoes_do_terraform(*sorted(CARGA.glob("*.tf"))) if not cabe(acao, padroes) and acao not in condicoes)
    assert fora == []


def test_o_teto_da_publicacao_veda_usuario_chave_e_os_proprios_tetos():
    documento = teto("publicacao")
    negadas = negadas_em_tudo(documento)
    for acao in ("iam:CreateUser", "iam:CreateAccessKey", "iam:CreateLoginProfile", "iam:DeleteRolePermissionsBoundary",
                 "iam:PutUserPermissionsBoundary", "iam:CreateOpenIDConnectProvider"):
        assert cabe(acao, negadas), acao
    # Os tetos ficam fora da lista de políticas que o papel escreve (o NotResource do bloco das políticas do projeto),
    # e por isso nenhuma escrita neles passa. Até 18/12/2026 um bloco a mais repetia esse veto só para captacao-teto-*.
    for nome in ("da-publicacao", "dos-servicos", "dos-agentes"):
        politica = f"arn:aws:iam::111122223333:policy/captacao-teto-{nome}"
        for acao in ("iam:CreatePolicyVersion", "iam:SetDefaultPolicyVersion", "iam:DeletePolicy",
                     "iam:DeletePolicyVersion"):
            assert negada_sem_condicao(documento, acao, politica), (acao, nome)
    # O próprio papel não troca o teto, não ganha política escrita dentro dele nem política de fora do projeto.
    proprio = "arn:aws:iam::111122223333:role/github-publica-captacao"
    for acao in ("iam:PutRolePermissionsBoundary", "iam:DeleteRolePermissionsBoundary", "iam:PutRolePolicy",
                 "iam:UpdateAssumeRolePolicy"):
        assert negada_sem_condicao(documento, acao, proprio), acao
    so_dele = [bloco for bloco in documento["Statement"] if bloco["Effect"] == "Deny" and bloco.get("Resource") == proprio
               and "iam:AttachRolePolicy" in lista(bloco["Action"])]
    assert so_dele and so_dele[0]["Condition"]["ArnNotLike"]["iam:PolicyARN"].endswith("policy/github-publica-captacao-*")
    # Faturamento, rede, segredo, apagar banco e decifrar não estão na lista do que o teto libera, e ficam vedados.
    for acao in ("billing:GetBillingData", "ce:GetCostAndUsage", "rds:DeleteDBInstance", "rds:DeleteDBSnapshot",
                 "rds:ModifyDBCluster", "rds:RebootDBInstance", "ec2:AuthorizeSecurityGroupIngress",
                 "secretsmanager:GetSecretValue", "kms:Decrypt", "organizations:LeaveOrganization"):
        assert not cabe(acao, liberadas(documento)), acao


def test_o_teto_da_publicacao_so_cria_e_muda_o_banco_do_piloto():
    """18/12/2026, opção B do Ramon: a publicação cria e muda a instância compras-piloto, e nenhuma outra."""
    documento = teto("publicacao")
    escrita = [bloco for bloco in documento["Statement"] if bloco["Effect"] == "Allow"
               and any(acao.startswith("rds:") and not acao.startswith(("rds:Describe", "rds:List"))
                       for acao in lista(bloco["Action"]))]
    assert len(escrita) == 1
    assert sorted(escrita[0]["Action"]) == ["rds:AddTagsToResource", "rds:CreateDBInstance", "rds:ModifyDBInstance"]
    instancias = [recurso for recurso in lista(escrita[0]["Resource"]) if ":db:" in recurso]
    assert instancias == ["arn:aws:rds:us-east-1:111122223333:db:compras-piloto"]
    chave = [bloco for bloco in documento["Statement"]
             if bloco["Effect"] == "Allow" and any(acao.startswith("kms:") for acao in lista(bloco["Action"]))]
    assert len(chave) == 1 and sorted(chave[0]["Action"]) == ["kms:CreateGrant", "kms:DescribeKey"]
    assert chave[0]["Condition"] == {"StringEquals": {"kms:ViaService": "rds.us-east-1.amazonaws.com"}}


def test_politica_em_papel_e_em_usuario_so_passa_com_o_teto():
    documento = teto("publicacao")
    papel = bloco_de_deny(documento, "iam:PermissionsBoundary", "policy/captacao-teto-dos-servicos")
    assert {"iam:CreateRole", "iam:PutRolePolicy", "iam:AttachRolePolicy"} <= set(papel["Action"])
    usuario = bloco_de_deny(documento, "iam:PermissionsBoundary", "policy/captacao-teto-dos-agentes")
    assert {"iam:AttachUserPolicy", "iam:PutUserPolicy"} <= set(usuario["Action"])
    assert {"iam:AttachUserPolicy", "iam:PutUserPolicy"} <= set(bloco_de_deny(documento, "", "user/agentes-captacao")["Action"])


def test_o_teto_dos_servicos_e_o_dos_agentes_nao_escrevem_no_iam():
    for nome in ("servicos", "agentes"):
        escrita = [acao for acao in liberadas(teto(nome)) if acao.startswith("iam:")]
        assert sorted(escrita) == ["iam:Get*", "iam:List*", "iam:PassRole"], nome


def test_a_loja_da_aws_so_entra_no_teto_dos_agentes_e_so_pelo_bedrock():
    """A assinatura de modelo na loja da AWS (AWS Marketplace) fica só no teto dos agentes, presa ao pedido do Bedrock."""
    for nome in ("publicacao", "servicos"):
        assert not [acao for acao in liberadas(teto(nome)) if acao.startswith("aws-marketplace:")], nome
    blocos = [bloco for bloco in teto("agentes")["Statement"]
              if bloco["Effect"] == "Allow" and any(acao.startswith("aws-marketplace:") for acao in lista(bloco["Action"]))]
    assert len(blocos) == 1
    assert sorted(blocos[0]["Action"]) == ["aws-marketplace:Subscribe", "aws-marketplace:Unsubscribe",
                                           "aws-marketplace:ViewSubscriptions"]
    assert blocos[0]["Condition"] == {"StringEquals": {"aws:CalledViaLast": "bedrock.amazonaws.com"}}


def test_a_cota_so_entra_no_teto_dos_agentes_e_o_pedido_de_aumento_so_do_bedrock():
    """O Service Quotas (a cota de cada serviço na conta) fica só no teto dos agentes: o pedido de aumento preso ao
    serviço bedrock, e as leituras que não aceitam essa chave numa declaração só de leitura, sem condição."""
    for nome in ("publicacao", "servicos"):
        assert not [acao for acao in liberadas(teto(nome)) if acao.startswith("servicequotas:")], nome
    blocos = [bloco for bloco in teto("agentes")["Statement"]
              if bloco["Effect"] == "Allow" and any(acao.startswith("servicequotas:") for acao in lista(bloco["Action"]))]
    assert sorted(bloco["Sid"] for bloco in blocos) == ["CotaDeQualquerServicoSoLer", "CotaDoBedrockLerEPedir"]
    pede, le = (next(bloco for bloco in blocos if bloco["Sid"] == sid)
                for sid in ("CotaDoBedrockLerEPedir", "CotaDeQualquerServicoSoLer"))
    assert sorted(pede["Action"]) == ["servicequotas:GetServiceQuota",
                                      "servicequotas:ListRequestedServiceQuotaChangeHistoryByQuota",
                                      "servicequotas:RequestServiceQuotaIncrease"]
    assert pede["Condition"] == {"StringEquals": {"servicequotas:service": "bedrock"}}
    assert len(le["Action"]) == 6 and "Condition" not in le
    assert all(re.fullmatch(r"servicequotas:(List|Get)[A-Za-z]+", acao) for acao in le["Action"])
    assert not any("RequestServiceQuotaIncrease" in acao for acao in le["Action"])


def test_os_papeis_da_carga_e_o_papel_do_github_levam_o_teto():
    papeis = 0
    for arquivo in sorted(CARGA.glob("*.tf")):
        texto = arquivo.read_text(encoding="utf-8")
        for inicio in [m.start() for m in re.finditer(r'resource "aws_iam_role" "', texto)]:
            bloco = texto[inicio:texto.index("\n}\n", inicio)]
            assert "permissions_boundary = local.teto_dos_servicos" in bloco, f"{arquivo.name}: {bloco[:60]}"
            papeis += 1
    # 7 até 12/12/2026, mais os dois do lote do modelo de linguagem (carga_mapa/terraform/lote_modelo.tf)
    # e o da leitura diária pelo modelo da nuvem (carga_mapa/terraform/leitura_do_modelo.tf, 13/12/2026)
    # e os quatro do piloto de compras (carga_mapa/terraform/compras_funcoes.tf, 18/12/2026): o das funções e o do relógio,
    # mais o da tela (compras_tela.tf) e o da cópia noturna dos contratos (compras_copia.tf)
    # e o dos leitores do portal federal (compras_leitor.tf, terceiro pacote, 18/12/2026)
    # e o da recarga semanal do catálogo federal (compras_catalogo.tf, 19/12/2026)
    # e o da leitura de imagem dos documentos das compras, no Fargate (compras_leitura_de_imagem.tf, 19/12/2026)
    # e o do modelo aberto da busca por sentido (compras_sentido.tf, 22/12/2026, Decisão 118)
    # e o da entrega do edital de outro órgão ao redator (compras_edital_de_fora.tf, 23/12/2026)
    # e o da função que repassa o pedido ao diário do TCE-MG por São Paulo (compras_diario_de_minas.tf, 23/12/2026, Decisão 174)
    # e o da conferência diária dos programas agendados (confere_agendados.tf, 24/12/2026, Decisão 231)
    assert papeis == 22          # 27/12/2026: o do redator
    principal = (VINCULO / "main.tf").read_text(encoding="utf-8")
    assert 'permissions_boundary = aws_iam_policy.teto["publicacao"].arn' in principal
    assert 'permissions_boundary = aws_iam_policy.teto["agentes"].arn' in (VINCULO / "teto.tf").read_text(encoding="utf-8")


def test_a_publicacao_aplica_o_vinculo_com_plano_trava_e_apply_antes_da_carga():
    workflow = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    inicio = workflow.index("- name: terraform init do vínculo e das permissões (infra/github)")
    carga = workflow.index("- name: terraform init (estado no bucket do S3)")
    assert inicio < carga
    trecho = workflow[inicio:carga]
    plano = trecho.index("terraform plan -input=false")
    trava = trecho.index("python3 scripts/aws/trava_destruicao.py infra/github/plano.json")
    apply = trecho.index("terraform apply -input=false")
    assert plano < trava < apply and "plano.tfplan" in trecho[apply:apply + 120]
    assert trecho.count("working-directory: infra/github") == 3


def test_a_publicacao_cria_fluxo_do_airflow_em_workflow_estrela_e_so_muda_os_fluxos_da_carga():
    # 12/12/2026: o serviço confere a criação em workflow/*, porque o fluxo novo ainda não tem nome nem ARN, e a
    # criação do fluxo tcemg voltou negada quando a regra só tinha workflow/carga-mapa-*.
    texto = (VINCULO / "main.tf").read_text(encoding="utf-8")
    cria = re.search(r'Sid\s*=\s*"CriaFluxoDoAirflow"(.*?)\n\s*\}', texto, re.DOTALL).group(1)
    assert re.search(r'Action\s*=\s*\["airflow-serverless:CreateWorkflow", "airflow-serverless:TagResource"\]', cria)
    assert 'Resource = "arn:aws:airflow-serverless:${local.rc}:workflow/*"' in cria
    muda = re.search(r'Sid\s*=\s*"FluxosDoAirflow"(.*?)\n\s*\}', texto, re.DOTALL).group(1)
    assert "UpdateWorkflow" in muda and "CreateWorkflow" not in muda
    assert 'workflow/${var.prefixo}-*' in muda
    assert "DeleteWorkflow" not in texto  # o papel não apaga fluxo
    assert cabe("airflow-serverless:CreateWorkflow", liberadas(teto("publicacao")))  # cabe no teto de hoje


def test_o_teto_dos_servicos_pede_e_para_o_lote_do_modelo_e_nada_mais_do_bedrock():
    # 12/12/2026: o lote do modelo de linguagem (PR 101) pede e para o trabalho em lote, e o teto ganhou só essas duas.
    bedrock = sorted(acao for acao in liberadas(teto("servicos")) if acao.startswith("bedrock:"))
    assert bedrock == ["bedrock:CreateModelInvocationJob", "bedrock:Get*", "bedrock:InvokeModel*", "bedrock:List*",
                       "bedrock:StopModelInvocationJob"]


def test_a_publicacao_chama_as_funcoes_do_banco_do_piloto_e_cria_o_endereco_da_tela_sem_mudar_o_teto():
    # 18/12/2026: o piloto de compras. O papel chama só a migração e o banco do piloto, e cria e muda o endereço só da
    # função da tela. As quatro ações já cabem no teto de hoje nesses nomes, e por isso nenhum teto muda. Desde 24/12/2026 ele
    # chama também a cópia noturna, com o toque que acorda as cópias das funções trocadas (contato/copias_do_sentido.py).
    texto = (VINCULO / "main.tf").read_text(encoding="utf-8")
    chama = re.search(r'Sid\s*=\s*"ChamaAsFuncoesDoBancoDoPiloto"(.*?)\n\s*\}', texto, re.DOTALL).group(1)
    assert re.search(r'Action\s*=\s*"lambda:InvokeFunction"', chama)
    assert re.findall(r'function:\$\{var\.prefixo\}-([a-z-]+)"', chama) == ["compras-migracao", "compras-banco", "compras-copia"]
    endereco = re.search(r'Sid\s*=\s*"EnderecoDaTelaDoPiloto"(.*?)\n\s*\}', texto, re.DOTALL).group(1)
    assert re.search(r'Action\s*=\s*\["lambda:CreateFunctionUrlConfig", "lambda:UpdateFunctionUrlConfig"\]', endereco)
    assert re.findall(r'function:\$\{var\.prefixo\}-([a-z-]+)"', endereco) == ["compras-tela"]
    assert "DeleteFunctionUrlConfig" not in texto  # o papel não apaga o endereço
    # A chamada de função continua presa a nomes exatos: nenhuma regra chama função por curinga.
    for bloco in re.findall(r'Action\s*=\s*"lambda:InvokeFunction",\s*Resource\s*=\s*(\[.*?\]|"[^"]*")', texto, re.DOTALL):
        assert "*" not in bloco, bloco
    documento = teto("publicacao")
    funcao = "arn:aws:lambda:us-east-1:111122223333:function:"
    for acao, nome in (("lambda:InvokeFunction", "carga-mapa-compras-migracao"),
                       ("lambda:InvokeFunction", "carga-mapa-compras-banco"),
                       ("lambda:InvokeFunction", "carga-mapa-compras-copia"),
                       ("lambda:CreateFunctionUrlConfig", "carga-mapa-compras-tela"),
                       ("lambda:UpdateFunctionUrlConfig", "carga-mapa-compras-tela"),
                       ("lambda:AddPermission", "carga-mapa-compras-tela")):
        assert cabe(acao, liberadas(documento)) and not negada_sem_condicao(documento, acao, funcao + nome), (acao, nome)
    # Fora do projeto o teto continua negando a chamada, a permissão e a mudança do endereço.
    for acao in ("lambda:InvokeFunction", "lambda:AddPermission", "lambda:UpdateFunctionUrlConfig"):
        assert negada_sem_condicao(documento, acao, funcao + "outra-funcao"), acao


def test_a_publicacao_espera_a_permissao_nova_valer_antes_de_trocar_qualquer_funcao(tmp_path):
    """28/12/2026: o limite de cópias da função do banco do piloto. A permissão entra no passo do vínculo e é usada no apply da carga, na mesma publicação. Entre os dois, a
    publicação pergunta se a permissão já vale, e sem ela para antes de mexer na carga. Nenhum teto muda."""
    import os
    import subprocess

    workflow = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    passo = workflow.index("- name: a permissão nova já vale (nenhuma função foi trocada até aqui)")
    assert workflow.index("- name: apply do vínculo e das permissões") < passo < workflow.index("- name: terraform init (estado no bucket do S3)")
    programa = workflow[workflow.index("run: |", passo) + 6:workflow.index("- name: terraform init (estado no bucket do S3)")]
    recuo = re.search(r"\n( +)for ", programa).group(1)
    programa = programa.replace("\n" + recuo, "\n")
    (tmp_path / "sleep").write_text("#!/bin/bash\n")
    for negadas, saida, perguntas in ((0, 0, 1), (4, 0, 5), (99, 1, 36)):
        (tmp_path / "vezes").write_text("")
        (tmp_path / "aws").write_text(f"""#!/bin/bash
echo "$*" >> {tmp_path}/vezes
if [ "$(wc -l < {tmp_path}/vezes)" -le {negadas} ]; then echo "An error occurred (AccessDeniedException) when calling the PutFunctionConcurrency operation" >&2; exit 254; fi
echo "An error occurred (ResourceNotFoundException) when calling the PutFunctionConcurrency operation: Function not found" >&2; exit 254
""")
        for nome in ("aws", "sleep"):
            (tmp_path / nome).chmod(0o755)
        r = subprocess.run(["bash", "-eo", "pipefail", "-c", programa], env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "PREFIXO": "carga-mapa"}, capture_output=True, text=True, timeout=60)
        feitas = (tmp_path / "vezes").read_text().splitlines()
        assert (r.returncode, len(feitas)) == (saida, perguntas) and set(feitas) == {
            "lambda put-function-concurrency --function-name carga-mapa-so-para-perguntar --reserved-concurrent-executions 1"}, (negadas, r.stdout, r.stderr)
        assert ("::error::" in r.stdout) is (saida == 1)
    # a função da pergunta não existe na carga, e a política e o teto deixam limitar e tirar o limite só dentro do projeto
    carga = "".join(arquivo.read_text(encoding="utf-8") for arquivo in (RAIZ / "carga_mapa" / "terraform").glob("*.tf"))
    assert "so-para-perguntar" not in carga and re.search(r"reserved_concurrent_executions\s*=\s*15", carga)
    documento, funcao = teto("publicacao"), "arn:aws:lambda:us-east-1:111122223333:function:"
    for acao in ("lambda:PutFunctionConcurrency", "lambda:DeleteFunctionConcurrency"):
        assert f'"{acao}"' in (VINCULO / "main.tf").read_text(encoding="utf-8") and cabe(acao, liberadas(documento))
        assert not negada_sem_condicao(documento, acao, funcao + "carga-mapa-compras-banco")
    assert negada_sem_condicao(documento, "lambda:PutFunctionConcurrency", funcao + "de-outro-projeto")
