"""A trava do workflow de publicação: o plano do Terraform que destrói recurso não chega ao apply.

Os testes cobrem o programa scripts/aws/trava_destruicao.py e a ordem dos passos do workflow, sem rede e sem a nuvem.
"""
import importlib.util
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("trava_destruicao", RAIZ / "scripts" / "aws" / "trava_destruicao.py")
trava = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(trava)


def _plano(*mudancas):
    return {
        "format_version": "1.2",
        "resource_changes": [
            {"address": endereco, "type": tipo, "change": {"actions": list(acoes)}}
            for endereco, tipo, acoes in mudancas
        ],
    }


def _grava(tmp_path, conteudo):
    arquivo = tmp_path / "plano.json"
    arquivo.write_text(conteudo if isinstance(conteudo, str) else json.dumps(conteudo), encoding="utf-8")
    return str(arquivo)


# O plano da primeira publicação pelo GitHub, medido em 08/12/2026: 2 recursos criados e 3 mudados no lugar.
PRIMEIRA_PUBLICACAO = _plano(
    ("aws_cloudwatch_event_rule.leitura_incompleta", "aws_cloudwatch_event_rule", ["create"]),
    ("aws_cloudwatch_event_target.leitura_incompleta", "aws_cloudwatch_event_target", ["create"]),
    ("aws_lambda_function.laco[0]", "aws_lambda_function", ["update"]),
    ("aws_lambda_function.reserva[0]", "aws_lambda_function", ["update"]),
    ("aws_sns_topic_policy.alerta", "aws_sns_topic_policy", ["update"]),
    ("aws_s3_bucket.dados", "aws_s3_bucket", ["no-op"]),
    ("data.aws_iam_policy_document.alerta", "aws_iam_policy_document", ["read"]),
)


def test_plano_que_so_cria_e_muda_passa():
    assert trava.destruicoes(PRIMEIRA_PUBLICACAO) == []
    assert trava.resumo(PRIMEIRA_PUBLICACAO) == {"cria": 2, "muda": 3, "substitui": 0, "apaga": 0}


def test_plano_sem_mudanca_passa():
    assert trava.destruicoes({"format_version": "1.2"}) == []
    assert trava.destruicoes(_plano(("aws_s3_bucket.dados", "aws_s3_bucket", ["no-op"]))) == []


def test_apagar_recurso_reprova():
    plano = _plano(
        ("aws_lambda_function.laco[0]", "aws_lambda_function", ["update"]),
        ("aws_s3_bucket.dados", "aws_s3_bucket", ["delete"]),
    )
    assert trava.destruicoes(plano) == [
        {"endereco": "aws_s3_bucket.dados", "tipo": "aws_s3_bucket", "acao": "apaga"},
    ]


def test_substituir_recurso_reprova_nas_duas_ordens():
    for acoes in (["delete", "create"], ["create", "delete"]):
        plano = _plano(("aws_lambda_function.laco[0]", "aws_lambda_function", acoes))
        assert trava.destruicoes(plano) == [
            {"endereco": "aws_lambda_function.laco[0]", "tipo": "aws_lambda_function", "acao": "substitui"},
        ]
        assert trava.resumo(plano)["substitui"] == 1


def test_revisao_nova_da_definicao_de_tarefa_passa():
    plano = _plano(("aws_ecs_task_definition.fontes[0]", "aws_ecs_task_definition", ["delete", "create"]))
    assert trava.destruicoes(plano) == []


def test_apagar_a_definicao_de_tarefa_sem_criar_outra_reprova():
    plano = _plano(("aws_ecs_task_definition.fontes[0]", "aws_ecs_task_definition", ["delete"]))
    assert [d["acao"] for d in trava.destruicoes(plano)] == ["apaga"]


def test_main_passa_com_o_plano_limpo(tmp_path, capsys):
    assert trava.main([_grava(tmp_path, PRIMEIRA_PUBLICACAO)]) == trava.PASSA
    assert "cria 2, muda 3, substitui 0 e apaga 0" in capsys.readouterr().out


def test_main_reprova_e_lista_o_recurso(tmp_path, capsys):
    plano = _plano(("aws_s3_bucket.dados", "aws_s3_bucket", ["delete"]))
    assert trava.main([_grava(tmp_path, plano)]) == trava.DESTROI
    erro = capsys.readouterr().err
    assert "apaga aws_s3_bucket.dados (aws_s3_bucket)" in erro
    assert "o apply não roda" in erro


def test_main_recusa_o_que_nao_e_plano(tmp_path):
    assert trava.main([_grava(tmp_path, "isto não é JSON")]) == trava.NAO_E_PLANO
    assert trava.main([_grava(tmp_path, {"resource_changes": []})]) == trava.NAO_E_PLANO
    assert trava.main([_grava(tmp_path, {"format_version": "1.2", "resource_changes": "errado"})]) == trava.NAO_E_PLANO
    assert trava.main([str(tmp_path / "nao_existe.json")]) == trava.NAO_E_PLANO
    assert trava.main([]) == trava.NAO_E_PLANO


# ---------- o workflow e o Terraform que a trava protege ----------

WORKFLOW = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")


def test_workflow_roda_a_trava_entre_o_plano_e_o_apply():
    plano = WORKFLOW.index("terraform plan -input=false")
    json_do_plano = WORKFLOW.index("terraform show -json plano.tfplan")
    trava_no_workflow = WORKFLOW.index("python3 scripts/aws/trava_destruicao.py")
    apply = WORKFLOW.index("terraform apply -input=false")
    assert plano < json_do_plano < trava_no_workflow < apply
    # O apply usa o plano que a trava leu, e nunca planeja de novo por conta própria.
    assert "plano.tfplan" in WORKFLOW[apply:apply + 120]
    assert "-auto-approve" not in WORKFLOW
    assert not any("-target" in li for li in WORKFLOW.splitlines() if "terraform " in li and not li.lstrip().startswith("#"))


def test_workflow_so_publica_da_main_e_sem_chave_guardada():
    assert "branches: [main]" in WORKFLOW
    assert "github.ref == 'refs/heads/main'" in WORKFLOW
    assert "id-token: write" in WORKFLOW
    assert "role-to-assume: ${{ vars.AWS_PAPEL_PUBLICACAO }}" in WORKFLOW
    for proibido in ("aws-access-key-id", "aws-secret-access-key", "secrets.AWS"):
        assert proibido not in WORKFLOW


def test_workflow_nao_liga_a_chave_da_gravacao():
    # A chave grava_publicacao só muda no variables.tf, por PR. O workflow nunca passa o valor dela. Ela está ligada
    # desde 08/12/2026, depois da migração 0006 no banco da nuvem.
    assert "grava_publicacao" not in WORKFLOW
    variaveis = (RAIZ / "carga_mapa" / "terraform" / "variables.tf").read_text(encoding="utf-8")
    bloco = variaveis[variaveis.index('variable "grava_publicacao"'):]
    bloco = bloco[:bloco.index("\n}\n")]
    assert "default     = true" in bloco
    # A chave grava_contratos segue a mesma regra, e está ligada desde 08/12/2026, com a migração 0007.
    assert "grava_contratos" not in WORKFLOW
    bloco = variaveis[variaveis.index('variable "grava_contratos"'):]
    bloco = bloco[:bloco.index("\n}\n")]
    assert "default     = true" in bloco


def test_bucket_de_dados_e_bucket_do_estado_recusam_destruicao():
    for arquivo, recurso in (
        (RAIZ / "carga_mapa" / "terraform" / "main.tf", 'resource "aws_s3_bucket" "dados"'),
        (RAIZ / "infra" / "github" / "main.tf", 'resource "aws_s3_bucket" "estado"'),
    ):
        texto = arquivo.read_text(encoding="utf-8")
        bloco = texto[texto.index(recurso):]
        bloco = bloco[:bloco.index("\n}\n")]
        assert "prevent_destroy = true" in bloco, f"{recurso} sem prevent_destroy em {arquivo.name}"


def test_papel_do_github_so_aceita_o_repositorio_na_main_e_nao_apaga():
    texto = (RAIZ / "infra" / "github" / "main.tf").read_text(encoding="utf-8")
    assert 'values   = ["${var.sujeito}:ref:refs/heads/${var.ramo}"]' in texto
    variaveis = (RAIZ / "infra" / "github" / "variables.tf").read_text(encoding="utf-8")
    assert 'default     = "ramonfilho/contato"' in variaveis
    assert 'default     = "main"' in variaveis
    # Das ações que apagam, o papel só tem a revisão antiga da definição de tarefa, a trava do estado da carga e,
    # desde que a publicação aplica a pasta infra/github, a trava do estado dela e a versão antiga de uma política.
    apagam = [linha.strip() for linha in texto.splitlines()
              if ("Delete" in linha or "Deregister" in linha) and not linha.strip().startswith("#")]
    assert len(apagam) == 4
    assert sum("s3:DeleteObject" in linha for linha in apagam) == 2
    assert sum("iam:DeletePolicyVersion" in linha for linha in apagam) == 1
    assert any("ecs:DeregisterTaskDefinition" in linha for linha in apagam)
    assert any("s3:DeleteObject" in linha and "TravaDoEstado" in linha for linha in apagam)


def test_papel_confere_o_sujeito_imutavel_do_github():
    """O token do GitHub deste repositório traz o número do dono e o do repositório ao lado dos nomes. Com o sujeito
    só de nomes, a primeira publicação falhou em 08/12/2026 sem conseguir assumir o papel."""
    import re
    from pathlib import Path

    pasta = Path(__file__).resolve().parents[1] / "infra" / "github"
    variaveis = (pasta / "variables.tf").read_text(encoding="utf-8")
    principal = (pasta / "main.tf").read_text(encoding="utf-8")
    assert re.search(r'default\s*=\s*"repo:[^"@/]+@\d+/[^"@/]+@\d+"', variaveis)
    assert "${var.sujeito}:ref:refs/heads/" in principal
    assert "repo:${var.repositorio}" not in principal
