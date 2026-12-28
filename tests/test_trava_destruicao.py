"""A trava do workflow de publicação: o plano do Terraform que destrói recurso sem declaração não chega ao apply.

Os testes cobrem o programa scripts/aws/trava_destruicao.py, os arquivos de apagamentos declarados de cada pasta do
Terraform e a ordem dos passos do workflow, sem rede e sem a nuvem. Desde 21/12/2026 o apagamento declarado passa
sozinho (ordem do dono: "não pode pedir minha aprovação esse tipo de coisa. Faz ficar automático independente da minha
autorização."), e o recurso que guarda dado para sempre.
"""
import importlib.util
import json

import pytest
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


# ---------- apagamentos declarados (21/12/2026) ----------

DECLARACAO = (
    'apagamentos = [\n'
    '  { endereco = "aws_scheduler_schedule.relogio", pr = 229, data = "2026-12-21", motivo = "O relógio saiu." },\n'
    '  { endereco = "aws_s3_bucket.dados", pr = 229, data = "2026-12-21", motivo = "Declarado de propósito." },\n'
    ']\n'
)


def _pasta(tmp_path, declaracao=DECLARACAO, tf=""):
    """Uma pasta de Terraform de mentira, com o arquivo de declarados e um .tf, como carga_mapa/terraform."""
    if declaracao is not None:
        (tmp_path / trava.ARQUIVO_DECLARADOS).write_text(declaracao, encoding="utf-8")
    (tmp_path / "main.tf").write_text(tf, encoding="utf-8")
    return tmp_path


def test_apagamento_declarado_passa(tmp_path, capsys):
    pasta = _pasta(tmp_path)
    plano = _plano(("aws_scheduler_schedule.relogio", "aws_scheduler_schedule", ["delete"]))
    declarados = trava.le_declarados(pasta)
    assert trava.destruicoes(plano, declarados) == []
    assert trava.main([_grava(pasta, plano)]) == trava.PASSA
    saida = capsys.readouterr().out
    assert "apaga aws_scheduler_schedule.relogio (aws_scheduler_schedule), declarado em" in saida
    assert "pela PR 229 em 2026-12-21: O relógio saiu." in saida


def test_declaracao_sem_indice_cobre_count_e_for_each(tmp_path):
    declarados = trava.le_declarados(_pasta(tmp_path))
    plano = _plano(
        ("aws_scheduler_schedule.relogio[0]", "aws_scheduler_schedule", ["delete"]),
        ('aws_scheduler_schedule.relogio["a"]', "aws_scheduler_schedule", ["delete"]),
    )
    assert trava.destruicoes(plano, declarados) == []


def test_apagamento_nao_declarado_para_com_mensagem_para_o_agente(tmp_path, capsys):
    pasta = _pasta(tmp_path)
    plano = _plano(
        ("aws_scheduler_schedule.relogio", "aws_scheduler_schedule", ["delete"]),
        ("aws_scheduler_schedule.outro[0]", "aws_scheduler_schedule", ["delete"]),
    )
    assert trava.destruicoes(plano, trava.le_declarados(pasta)) == [
        {"endereco": "aws_scheduler_schedule.outro[0]", "tipo": "aws_scheduler_schedule", "acao": "apaga"},
    ]
    assert trava.main([_grava(pasta, plano)]) == trava.DESTROI
    erro = capsys.readouterr().err
    assert "o apply não roda" in erro
    assert (f"O endereço não está declarado. Se o apagamento é o que a PR quer, declare aws_scheduler_schedule.outro "
            f"em {pasta / trava.ARQUIVO_DECLARADOS}") in erro
    # A mensagem é para o agente que publica: nenhuma linha manda o dono fazer nada.
    for proibido in ("administrador", "Mac", "dono", "Ramon", "login"):
        assert proibido not in erro


def test_pasta_sem_arquivo_de_declarados_para_todo_apagamento(tmp_path):
    pasta = _pasta(tmp_path, declaracao=None)
    assert trava.le_declarados(pasta) == {}
    plano = _plano(("aws_scheduler_schedule.relogio", "aws_scheduler_schedule", ["delete"]))
    assert trava.main([_grava(pasta, plano)]) == trava.DESTROI


def test_recurso_de_dado_para_mesmo_declarado(tmp_path, capsys):
    pasta = _pasta(tmp_path)
    declarados = trava.le_declarados(pasta)
    assert "aws_s3_bucket.dados" in declarados
    for acoes in (["delete"], ["delete", "create"]):
        plano = _plano(("aws_s3_bucket.dados", "aws_s3_bucket", acoes))
        assert [d["endereco"] for d in trava.destruicoes(plano, declarados)] == ["aws_s3_bucket.dados"]
        assert trava.main([_grava(pasta, plano)]) == trava.DESTROI
        assert "É recurso que guarda dado, e a trava para sempre, declarado ou não." in capsys.readouterr().err


def test_todo_tipo_de_dado_que_o_repositorio_usa_esta_na_lista():
    usados = set()
    for tf in RAIZ.glob("**/*.tf"):
        if ".terraform" in tf.parts:
            continue
        usados |= {b.split(".")[0] for b in trava.blocos_resource(tf.parent)}
    # banco, balde, repositório de imagem e segredo (as senhas do banco no estado)
    for tipo in ("aws_db_instance", "aws_s3_bucket", "aws_ecr_repository", "random_password"):
        assert tipo in usados, f"{tipo} saiu do repositório: confira a lista TIPOS_DE_DADO"
        assert tipo in trava.TIPOS_DE_DADO
    for tipo in ("aws_db_snapshot", "aws_kms_key", "aws_secretsmanager_secret", "aws_dynamodb_table",
                 "aws_efs_file_system"):
        assert tipo in trava.TIPOS_DE_DADO
    # O que não guarda dado continua podendo ser declarado.
    for tipo in ("aws_scheduler_schedule", "aws_lambda_function", "aws_cloudwatch_metric_alarm", "aws_iam_role"):
        assert tipo not in trava.TIPOS_DE_DADO


def test_substituicao_continua_parando_mesmo_declarada_e_a_da_definicao_de_tarefa_passa(tmp_path):
    declarados = trava.le_declarados(_pasta(tmp_path))
    plano = _plano(("aws_scheduler_schedule.relogio", "aws_scheduler_schedule", ["delete", "create"]))
    assert [d["acao"] for d in trava.destruicoes(plano, declarados)] == ["substitui"]
    plano = _plano(("aws_ecs_task_definition.fontes[0]", "aws_ecs_task_definition", ["delete", "create"]))
    assert trava.destruicoes(plano, declarados) == []


def test_declaracao_fora_da_forma_para_a_publicacao(tmp_path, capsys):
    plano = _plano(("aws_scheduler_schedule.relogio", "aws_scheduler_schedule", ["delete"]))
    ruins = (
        "isto não é toml [",
        'apagamentos = [ { endereco = "aws_scheduler_schedule.relogio", pr = 229, data = "2026-12-21" } ]',
        'apagamentos = [ { endereco = "module.x.aws_y.z", pr = 229, data = "2026-12-21", motivo = "m" } ]',
        'apagamentos = [ { endereco = "aws_y.z[0]", pr = 229, data = "2026-12-21", motivo = "m" } ]',
        'apagamentos = [ { endereco = "aws_y.z", pr = "229", data = "2026-12-21", motivo = "m" } ]',
        'apagamentos = [ { endereco = "aws_y.z", pr = 229, data = "21/12/2026", motivo = "m" } ]',
        'apagamentos = [ { endereco = "aws_y.z", pr = 229, data = "2026-12-21", motivo = " " } ]',
        'outra = 1\napagamentos = []',
        'apagamentos = [ { endereco = "aws_y.z", pr = 229, data = "2026-12-21", motivo = "m" },'
        ' { endereco = "aws_y.z", pr = 230, data = "2026-12-22", motivo = "m" } ]',
    )
    for texto in ruins:
        pasta = _pasta(tmp_path, declaracao=texto)
        try:
            trava.le_declarados(pasta)
        except trava.DeclaracaoInvalida:
            pass
        else:
            raise AssertionError(f"a declaração deveria ser recusada: {texto}")
        assert trava.main([_grava(pasta, plano)]) == trava.DECLARACAO_INVALIDA
    assert "Conserte o arquivo e publique de novo." in capsys.readouterr().err


def test_declaracao_com_o_bloco_ainda_presente_e_achada(tmp_path):
    tf = 'resource "aws_scheduler_schedule" "relogio" {\n  name = "x"\n}\n'
    pasta = _pasta(tmp_path, tf=tf)
    assert trava.declarados_com_bloco(pasta) == ["aws_scheduler_schedule.relogio"]
    pasta = _pasta(tmp_path, tf='resource "aws_scheduler_schedule" "outro" {}\n')
    assert trava.declarados_com_bloco(pasta) == []


def _pastas_do_terraform():
    return sorted({tf.parent for tf in RAIZ.glob("**/*.tf") if ".terraform" not in tf.parts})


def test_nenhum_endereco_declarado_ainda_tem_bloco_resource():
    """A declaração adiantada (o bloco ainda está no .tf) e a velha (um bloco novo voltou com o mesmo nome) liberariam
    um apagamento que ninguém pediu. A linha só entra na mesma PR que tira o bloco, e sai quando o nome voltar."""
    achados = {}
    for pasta in _pastas_do_terraform():
        presos = trava.declarados_com_bloco(pasta)
        if presos:
            achados[str(pasta.relative_to(RAIZ))] = presos
    assert achados == {}, (
        f"endereço declarado com o bloco resource ainda no terraform: {achados}. Tire a linha de "
        f"{trava.ARQUIVO_DECLARADOS} ou tire o bloco do .tf.")


def test_os_dois_relogios_do_leitor_proprio_estao_declarados_e_sem_bloco():
    pasta = RAIZ / "carga_mapa" / "terraform"
    declarados = trava.le_declarados(pasta)
    for endereco in ("aws_scheduler_schedule.compras_leitor_compras",
                     "aws_scheduler_schedule.compras_leitor_compras_continuacao"):
        assert declarados[endereco]["pr"] == 229
        assert endereco not in trava.blocos_resource(pasta)
    plano = _plano(
        ("aws_scheduler_schedule.compras_leitor_compras", "aws_scheduler_schedule", ["delete"]),
        ("aws_scheduler_schedule.compras_leitor_compras_continuacao", "aws_scheduler_schedule", ["delete"]),
        ("aws_lambda_function.compras_copia", "aws_lambda_function", ["update"]),
    )
    assert trava.destruicoes(plano, declarados) == []


def test_o_papel_da_publicacao_apaga_so_relogio_da_carga():
    """Sem scheduler:DeleteSchedule o apply que a trava libera falharia com acesso negado na AWS."""
    texto = (RAIZ / "infra" / "github" / "main.tf").read_text(encoding="utf-8")
    linhas = [li.strip() for li in texto.splitlines() if "scheduler:DeleteSchedule" in li and not li.strip().startswith("#")]
    assert len(linhas) == 1
    inicio = texto.index('Sid      = "ApagaRelogio"')
    bloco = texto[inicio:texto.index("\n      }", inicio)]
    assert 'Action = "scheduler:DeleteSchedule"' in bloco
    assert 'Resource = "arn:aws:scheduler:${local.rc}:schedule/default/${var.prefixo}-*"' in bloco


def test_declarado_de_tipo_que_o_papel_nao_apaga_para_antes_do_apply(tmp_path, capsys):
    declaracao = 'apagamentos = [ { endereco = "aws_lambda_function.velha", pr = 229, data = "2026-12-21", motivo = "m" } ]'
    pasta = _pasta(tmp_path, declaracao=declaracao)
    plano = _plano(("aws_lambda_function.velha", "aws_lambda_function", ["delete"]))
    assert trava.main([_grava(pasta, plano)]) == trava.DESTROI
    erro = capsys.readouterr().err
    assert "o papel da publicação não apaga aws_lambda_function" in erro
    assert "infra/github/main.tf" in erro


def test_toda_acao_de_apagar_da_lista_esta_na_politica_do_papel_e_nenhum_tipo_de_dado_entra():
    texto = (RAIZ / "infra" / "github" / "main.tf").read_text(encoding="utf-8")
    linhas = [li for li in texto.splitlines() if not li.strip().startswith("#")]
    for tipo, acao in trava.APAGAVEIS_PELO_PAPEL.items():
        assert any(f'"{acao}"' in li for li in linhas), f"{acao} ({tipo}) não está na política de infra/github/main.tf"
    assert set(trava.APAGAVEIS_PELO_PAPEL).isdisjoint(trava.TIPOS_DE_DADO)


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
    # Desde 21/12/2026 entra o relógio carga-mapa-*, o apagamento que a trava libera quando está declarado.
    # Desde 23/12/2026 entra UMA função, a do teste de São Paulo, que o próprio teste cria e apaga (Decisão 129).
    # Desde 28/12/2026 entra tirar o limite de cópias de uma função (DeleteFunctionConcurrency), que não apaga a função.
    apagam = [linha.strip() for linha in texto.splitlines()
              if ("Delete" in linha or "Deregister" in linha) and not linha.strip().startswith("#")]
    assert len(apagam) == 7
    assert sum("lambda:DeleteFunctionConcurrency" in linha for linha in apagam) == 1
    funcoes = [linha for linha in apagam if '"lambda:DeleteFunction"' in linha]
    assert len(funcoes) == 1
    assert "sa-east-1:${local.conta}:function:${var.prefixo}-teste-diario-tce-mg\"" in texto.split(funcoes[0])[1].splitlines()[1]
    assert sum("scheduler:DeleteSchedule" in linha for linha in apagam) == 1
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


TIPOS_APERTADOS_EM_21_12 = (
    "aws_cloudwatch_log_group", "aws_s3_bucket_policy", "aws_s3_bucket_public_access_block", "aws_s3_bucket_versioning",
    "aws_s3_bucket_server_side_encryption_configuration", "aws_lambda_function_url", "aws_iam_user",
    "aws_iam_openid_connect_provider", "aws_cloudwatch_event_bus",
)


@pytest.mark.parametrize("tipo", TIPOS_APERTADOS_EM_21_12)
def test_tipo_apertado_em_21_12_para_mesmo_declarado(tmp_path, capsys, tipo):
    endereco = f"{tipo}.velho"
    declaracao = f'apagamentos = [ {{ endereco = "{endereco}", pr = 229, data = "2026-12-21", motivo = "m" }} ]'
    pasta = _pasta(tmp_path, declaracao=declaracao)
    assert tipo in trava.TIPOS_DE_DADO
    plano = _plano((endereco, tipo, ["delete"]))
    assert [d["endereco"] for d in trava.destruicoes(plano, trava.le_declarados(pasta))] == [endereco]
    assert trava.main([_grava(pasta, plano)]) == trava.DESTROI
    assert "É recurso que guarda dado, e a trava para sempre, declarado ou não." in capsys.readouterr().err


def test_assinatura_de_sns_declarada_nao_passa_sozinha_porque_recriar_pede_clique_no_email(tmp_path, capsys):
    """Recriar assinatura de e-mail exige o clique de quem recebe: nada que o apply faz pode depender disso."""
    endereco = "aws_sns_topic_subscription.alerta_email"
    declaracao = f'apagamentos = [ {{ endereco = "{endereco}", pr = 229, data = "2026-12-21", motivo = "m" }} ]'
    pasta = _pasta(tmp_path, declaracao=declaracao)
    assert "aws_sns_topic_subscription" not in trava.APAGAVEIS_PELO_PAPEL
    plano = _plano((endereco, "aws_sns_topic_subscription", ["delete"]))
    assert trava.main([_grava(pasta, plano)]) == trava.DESTROI
