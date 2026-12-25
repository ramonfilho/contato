"""O disparo à mão do leitor da noite (scripts/aws/dispara_leitor_da_noite.py, o workflow leitor-da-noite-manual.yml e a política
disparo-manual de infra/github/main.tf). O aws é um objeto de mentira que responde no formato real. Nenhum teste usa rede nem a AWS."""
import datetime as dt
import importlib.util
import json
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("dispara", RAIZ / "scripts" / "aws" / "dispara_leitor_da_noite.py")
dispara = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dispara)

FLUXO = (RAIZ / ".github" / "workflows" / "leitor-da-noite-manual.yml").read_text(encoding="utf-8")
MAIN_TF = (RAIZ / "infra" / "github" / "main.tf").read_text(encoding="utf-8")
DEFINICAO = "arn:aws:ecs:us-east-1:111122223333:task-definition/carga-mapa-compras-leitura-imagem:7"
REDE = {"Subnets": ["subnet-a", "subnet-b"], "SecurityGroups": ["sg-1"], "AssignPublicIp": "ENABLED"}
TAREFA = "arn:aws:ecs:us-east-1:111122223333:task/carga-mapa/abc"


def hora(h: int, m: int) -> dt.datetime:   # horário de Brasília (UTC-3 o ano todo desde 2019)
    return dt.datetime(2026, 12, 22, h, m, tzinfo=dispara.FUSO)


class AwsDeMentira:
    def __init__(self, rodando=None, estados=None, falha_na_subida=False):
        self.chamadas, self.rodando = [], rodando or []
        self.estados = list(estados or [{"lastStatus": "STOPPED", "stopCode": "EssentialContainerExited", "containers": [{"exitCode": 0}]}])
        self.falha_na_subida = falha_na_subida

    def __call__(self, args):
        self.chamadas.append(args)
        if args[:2] == ["scheduler", "get-schedule"]:
            return {"ScheduleExpression": "cron(30 0 * * ? *)", "Target": {"EcsParameters": {"TaskDefinitionArn": DEFINICAO, "LaunchType": "FARGATE",
                                                 "NetworkConfiguration": {"awsvpcConfiguration": REDE}}}}
        if args[:2] == ["ecs", "list-tasks"]:
            return {"taskArns": self.rodando}
        if args[:2] == ["ecs", "run-task"]:
            return {"tasks": [], "failures": [{"reason": "x"}]} if self.falha_na_subida else {"tasks": [{"taskArn": TAREFA}], "failures": []}
        if args[:2] == ["ecs", "describe-tasks"]:
            return {"tasks": [self.estados.pop(0) if len(self.estados) > 1 else self.estados[0]]}
        raise AssertionError(args)

    def subidas(self):
        return [c for c in self.chamadas if c[:2] == ["ecs", "run-task"]]


def roda(aws, agora):
    return dispara.disparar(aws, agora, "manual-1", dormir=lambda s: None)


@pytest.mark.parametrize("h,m,recusa", [
    (22, 29, False), (22, 30, True), (23, 59, True), (0, 0, True), (0, 14, True), (0, 15, True), (0, 30, True), (1, 29, True),
    (1, 30, True), (1, 31, False), (12, 0, False), (22, 0, False)])
def test_a_janela_de_recusa_vai_de_2_horas_antes_a_1_hora_depois_do_inicio_das_0030(h, m, recusa):
    assert dispara.na_janela_da_rodada(hora(h, m)) is recusa


def test_recusa_na_janela_sem_tocar_na_aws():
    aws = AwsDeMentira()
    with pytest.raises(dispara.Recusa, match="22:30 a 01:30"):
        roda(aws, hora(0, 40))
    assert aws.chamadas == []


def test_o_horario_de_brasilia_vale_mesmo_com_a_hora_em_utc():
    utc = dt.datetime(2026, 12, 22, 3, 40, tzinfo=dt.UTC)   # 00:40 em Brasília
    assert dispara.na_janela_da_rodada(utc) is True


def test_sobe_uma_tarefa_so_com_a_definicao_e_a_rede_do_agendamento():
    aws = AwsDeMentira()
    assert roda(aws, hora(12, 0)) == 0
    (sobe,) = aws.subidas()
    assert sobe[sobe.index("--task-definition") + 1] == DEFINICAO
    assert sobe[sobe.index("--count") + 1] == "1"
    assert sobe[sobe.index("--network-configuration") + 1] == \
        "awsvpcConfiguration={subnets=[subnet-a,subnet-b],securityGroups=[sg-1],assignPublicIp=ENABLED}"
    assert "--overrides" not in sobe   # nenhuma variável de ambiente é trocada: valem as da definição, as das 00:30


def test_recusa_com_tarefa_do_leitor_rodando():
    aws = AwsDeMentira(rodando=[TAREFA])
    with pytest.raises(dispara.Recusa, match="já existe tarefa"):
        roda(aws, hora(12, 0))
    assert aws.subidas() == []


def test_saida_diferente_de_zero_do_conteiner_falha_o_disparo():
    aws = AwsDeMentira(estados=[{"lastStatus": "RUNNING"}, {"lastStatus": "STOPPED", "containers": [{"exitCode": 1}]}])
    assert roda(aws, hora(12, 0)) == 1


def test_falha_do_ecs_ao_subir_nao_acompanha_nada():
    aws = AwsDeMentira(falha_na_subida=True)
    with pytest.raises(RuntimeError, match="não subiu"):
        roda(aws, hora(12, 0))
    assert not [c for c in aws.chamadas if c[1] == "describe-tasks"]


def test_agendamento_sem_rede_recusa_sem_subir():
    class SemRede(AwsDeMentira):
        def __call__(self, args):
            if args[:2] == ["scheduler", "get-schedule"]:
                return {"ScheduleExpression": "cron(30 0 * * ? *)", "Target": {"EcsParameters": {}}}
            return super().__call__(args)
    aws = SemRede()
    with pytest.raises(dispara.Recusa):
        roda(aws, hora(12, 0))
    assert aws.subidas() == []


def test_o_workflow_so_dispara_a_mao_na_main_com_uma_execucao_por_vez():
    assert re.search(r"^on:\n  workflow_dispatch:\n(    .*\n)*\nconcurrency:", FLUXO, re.MULTILINE)
    assert "group: leitor-da-noite-manual" in FLUXO and "cancel-in-progress: false" in FLUXO
    assert "if: github.ref == 'refs/heads/main'" in FLUXO
    assert "push:" not in FLUXO and "schedule:" not in FLUXO and "pull_request" not in FLUXO
    assert "vars.AWS_PAPEL_PUBLICACAO" in FLUXO and "id-token: write" in FLUXO
    assert "scripts/aws/dispara_leitor_da_noite.py" in FLUXO


def test_a_politica_so_sobe_essa_definicao_e_so_entrega_os_dois_papeis_dela():
    bloco = MAIN_TF[MAIN_TF.index('"disparo-manual" = ['):]
    bloco = bloco[:bloco.index("# O banco do piloto de compras")]
    assert bloco.count('Action = "ecs:RunTask"') == 1 and bloco.count('Action = "iam:PassRole"') == 1
    assert 'task-definition/${var.prefixo}-compras-leitura-imagem:*"' in bloco
    assert 'role/${var.prefixo}-fontes-execucao"' in bloco and 'role/${var.prefixo}-compras-leitura-imagem"' in bloco
    assert "role/${var.prefixo}-*" not in bloco and 'Resource = "*"' not in bloco
    assert '"iam:PassedToService" = "ecs-tasks.amazonaws.com"' in bloco
    sobe = bloco[:bloco.index("EntregaSoOsPapeisDaTarefaDoLeitor")]
    assert 'Condition = { ArnEquals = { "ecs:cluster" = "arn:aws:ecs:${local.rc}:cluster/${var.prefixo}" } }' in sobe


def test_a_definicao_e_a_familia_do_script_sao_as_da_tarefa_da_noite():
    tf = (RAIZ / "carga_mapa" / "terraform" / "compras_leitura_de_imagem.tf").read_text(encoding="utf-8")
    assert '"${var.prefixo}-compras-leitura-imagem"' in tf
    assert dispara.AGENDAMENTO == dispara.FAMILIA == "carga-mapa-compras-leitura-imagem"
    assert 'command   = ["python", "-m", "contato.leitor_da_noite"]' in tf


def test_o_botao_dos_decretos_troca_so_a_variavel_dos_decretos():
    """O campo decretos do workflow (item 0.1.7, 22/12/2026) sobe a tarefa com LEITOR_DA_NOITE_DECRETOS_AGORA=1 e nada mais."""
    aws = AwsDeMentira()
    assert dispara.disparar(aws, hora(12, 0), "manual-1", dormir=lambda s: None, decretos=True) == 0
    (sobe,) = aws.subidas()
    sobre = json.loads(sobe[sobe.index("--overrides") + 1])
    assert sobre == {"containerOverrides": [{"name": "leitura-de-imagem", "environment": [{"name": "LEITOR_DA_NOITE_DECRETOS_AGORA", "value": "1"}]}]}
    assert '"leitura-de-imagem"' in (RAIZ / "carga_mapa" / "terraform" / "compras_leitura_de_imagem.tf").read_text(encoding="utf-8")
    assert "decretos:" in FLUXO and "type: boolean" in FLUXO and "--decretos" in FLUXO


def test_saida_3_e_o_aviso_da_atualizacao_das_fontes_e_o_disparo_passa():
    aws = AwsDeMentira(estados=[{"lastStatus": "STOPPED", "containers": [{"exitCode": 3}]}])
    assert roda(aws, hora(12, 0)) == 0
    aws = AwsDeMentira(estados=[{"lastStatus": "STOPPED", "containers": [{"exitCode": 2}]}])
    assert roda(aws, hora(12, 0)) == 1


def test_a_linha_de_comando_le_o_campo_dos_decretos(monkeypatch):
    visto = {}

    def disparar(aws, agora, quem, decretos=False, **kw):
        visto.update(quem=quem, decretos=decretos)
        return 0

    monkeypatch.setattr(dispara, "disparar", disparar)
    assert dispara.main(["manual-9", "--decretos"]) == 0 and visto == {"quem": "manual-9", "decretos": True}
    assert dispara.main(["manual-10"]) == 0 and visto == {"quem": "manual-10", "decretos": False}


def prova(aws, agora, chaves=("27828-7ce9e02c", "INFORMATIVO-LC-16625-0"), **kw):
    return dispara.disparar(aws, agora, "manual-1", dormir=lambda s: None, prova=list(chaves), **kw)


def test_a_prova_do_par_troca_so_o_comando_do_conteiner():
    aws = AwsDeMentira()
    assert prova(aws, hora(12, 0)) == 0
    (sobe,) = aws.subidas()
    assert json.loads(sobe[sobe.index("--overrides") + 1]) == {"containerOverrides": [
        {"name": "leitura-de-imagem", "command": ["python", "-m", "contato.prova_do_par", "27828-7ce9e02c", "INFORMATIVO-LC-16625-0"]}]}
    assert (RAIZ / "contato" / "prova_do_par.py").exists()


def test_a_prova_recusa_com_qualquer_tarefa_no_cluster_e_nao_so_a_do_leitor():
    aws = AwsDeMentira(rodando=[TAREFA])
    with pytest.raises(dispara.Recusa, match="cluster carga-mapa"):
        prova(aws, hora(12, 0))
    assert aws.subidas() == []
    (lista,) = [c for c in aws.chamadas if c[1] == "list-tasks"]
    assert "--family" not in lista


def test_a_prova_roda_na_janela_da_noite_e_nunca_junto_dos_decretos():
    assert prova(AwsDeMentira(), hora(23, 0)) == 0   # ela não grava e não fala com o Portal: a janela é só da leitura inteira
    aws = AwsDeMentira()
    with pytest.raises(dispara.Recusa, match="sozinha"):
        prova(aws, hora(12, 0), decretos=True)
    assert aws.chamadas == []


def test_as_chaves_da_prova_vem_por_virgula_ou_espaco():
    assert dispara.chaves_da_prova("27828-7ce9e02c, 28066-301e93cd INFORMATIVO-LC-1-0") == ["27828-7ce9e02c", "28066-301e93cd", "INFORMATIVO-LC-1-0"]


@pytest.mark.parametrize("texto", ["", "  ", ",", "a a", " ".join(f"k{i}" for i in range(11)), "a;b", "$(id)", "--decretos"])
def test_lista_ruim_recusa_e_nunca_vira_a_leitura_inteira(texto, monkeypatch, capsys):
    monkeypatch.setattr(dispara, "disparar", lambda *a, **k: pytest.fail("disparou"))
    assert dispara.main(["manual-1", "--prova-do-par", texto]) == 1
    assert "recusado" in capsys.readouterr().err


def test_a_linha_de_comando_leva_as_chaves_da_prova(monkeypatch):
    visto = {}
    monkeypatch.setattr(dispara, "disparar", lambda aws, agora, quem, **kw: visto.update(quem=quem, **kw) or 0)
    assert dispara.main(["manual-9", "--prova-do-par", "a-1,b-2"]) == 0
    assert visto == {"quem": "manual-9", "decretos": False, "prova": ["a-1", "b-2"]}


def test_o_workflow_so_faz_a_prova_quando_o_campo_vem_preenchido():
    assert re.search(r'prova_do_par:\n(        .*\n)*        type: string\n        default: ""', FLUXO)
    assert "PROVA_DO_PAR: ${{ inputs.prova_do_par }}" in FLUXO and 'if [ -n "$PROVA_DO_PAR" ]; then' in FLUXO
    roteiro = FLUXO[FLUXO.index("        run: |"):]
    assert "${{ inputs." not in roteiro   # o texto do campo só chega ao shell por variável


def test_as_duas_opcoes_da_prova_chegam_ao_comando_do_conteiner(monkeypatch):
    visto = []
    monkeypatch.setattr(dispara, "disparar", lambda aws, agora, quem, **kw: visto.append(kw["prova"]) or 0)
    assert dispara.main(["m", "--prova-do-par", "a-1,b-2", "--grava"]) == 0 and dispara.main(["m", "--simula-recusa"]) == 0
    assert visto == [["--grava", "a-1", "b-2"], ["--simula-recusa"]]


@pytest.mark.parametrize("argumentos", [["--grava"], ["--simula-recusa", "--grava"], ["--simula-recusa", "--prova-do-par", "a-1"],
                                        ["--simula-recusa", "--decretos"]])
def test_opcao_da_prova_mal_combinada_nunca_vira_a_leitura_inteira(argumentos, monkeypatch, capsys):
    aws = AwsDeMentira()
    monkeypatch.setattr(dispara, "aws_de_verdade", aws)
    assert dispara.main(["m", *argumentos]) == 1 and "recusado" in capsys.readouterr().err and aws.subidas() == []


@pytest.mark.parametrize("codigo,fim", [(3, 0), (0, 1), (1, 1)])
def test_a_recusa_simulada_so_passa_com_o_codigo_do_aviso(codigo, fim):
    aws = AwsDeMentira(estados=[{"lastStatus": "STOPPED", "containers": [{"exitCode": codigo}]}])
    assert prova(aws, hora(12, 0), chaves=["--simula-recusa"]) == fim


@pytest.mark.parametrize("campos,chamada", [
    ({}, 'manual-1'), ({"DECRETOS": "true"}, 'manual-1 --decretos'), ({"PROVA_DO_PAR": "a-1"}, 'prova-do-par-1 --prova-do-par a-1'),
    ({"PROVA_DO_PAR": "a-1", "COM_GRAVACAO": "true"}, 'prova-do-par-1 --prova-do-par a-1 --grava'),
    ({"SIMULA_RECUSA": "true"}, 'simula-recusa-1 --simula-recusa'), ({"COM_GRAVACAO": "true"}, None),
    ({"SIMULA_RECUSA": "true", "PROVA_DO_PAR": "a-1"}, None), ({"SIMULA_RECUSA": "true", "DECRETOS": "true"}, None),
    ({"SEM_TERMO_ANTES_DE": "2026-12-26T10:00:00-03:00"}, 'manual-1 --sem-termo-antes-de 2026-12-26T10:00:00-03:00'),
    ({"SEM_TERMO_ANTES_DE": "2026-12-26T10:00:00-03:00", "DECRETOS": "true"}, 'manual-1 --decretos --sem-termo-antes-de 2026-12-26T10:00:00-03:00'),
    ({"SEM_TERMO_ANTES_DE": "2026-12-26T10:00:00-03:00", "PROVA_DO_PAR": "a-1"}, None),
    ({"SEM_TERMO_ANTES_DE": "2026-12-26T10:00:00-03:00", "SIMULA_RECUSA": "true"}, None),
    ({"SEM_TERMO_ANTES_DE": "2026-12-26T10:00:00-03:00", "COM_GRAVACAO": "true"}, None)])
def test_o_roteiro_do_workflow_chama_o_programa_certo(campos, chamada, tmp_path):
    import os
    import subprocess
    import textwrap
    roteiro = textwrap.dedent(FLUXO[FLUXO.index("        run: |") + len("        run: |\n"):]).replace("${{ github.run_id }}", "1")
    (tmp_path / "python3").write_text('#!/bin/sh\nshift\necho "CHAMOU $*"\n')
    (tmp_path / "python3").chmod(0o755)
    vazios = {"DECRETOS": "false", "PROVA_DO_PAR": "", "COM_GRAVACAO": "false", "SIMULA_RECUSA": "false", "SEM_TERMO_ANTES_DE": ""}
    r = subprocess.run(["bash", "-e", "-c", roteiro], capture_output=True, text=True, check=False,
                       env={**vazios, **campos, "PATH": f"{tmp_path}:{os.environ['PATH']}"})
    assert (r.returncode, "CHAMOU" in r.stdout) == ((0, True) if chamada else (1, False))
    assert chamada is None or r.stdout == f"CHAMOU {chamada}\n"


# ---------- a lista de arquivos das compras sem termo, pedida de novo (24/12/2026) ----------

INSTANTE = "2026-12-24T10:00:00-03:00"


def test_o_campo_das_compras_sem_termo_troca_so_a_variavel_dele_e_ela_e_a_que_o_leitor_le():
    from contato import leitor_da_noite
    for decretos, antes in ((False, []), (True, [{"name": "LEITOR_DA_NOITE_DECRETOS_AGORA", "value": "1"}])):
        aws = AwsDeMentira()
        assert dispara.disparar(aws, hora(12, 0), "manual-1", dormir=lambda s: None, decretos=decretos, sem_termo=INSTANTE) == 0
        (sobe,) = aws.subidas()
        assert json.loads(sobe[sobe.index("--overrides") + 1]) == {"containerOverrides": [{"name": "leitura-de-imagem", "environment": [
            *antes, {"name": leitor_da_noite.CHAVE_SEM_TERMO, "value": INSTANTE}]}]}
    assert re.search(r'sem_termo_antes_de:\n(        .*\n)*        type: string\n        default: ""', FLUXO)
    assert "SEM_TERMO_ANTES_DE: ${{ inputs.sem_termo_antes_de }}" in FLUXO


def test_as_listas_sem_termo_nao_vao_junto_da_prova_nem_na_janela_da_noite():
    aws = AwsDeMentira()
    with pytest.raises(dispara.Recusa, match="sozinha"):
        prova(aws, hora(12, 0), sem_termo=INSTANTE)
    with pytest.raises(dispara.Recusa, match="22:30 a 01:30"):
        dispara.disparar(aws, hora(23, 0), "manual-1", dormir=lambda s: None, sem_termo=INSTANTE)
    assert aws.chamadas == []


def test_a_linha_de_comando_leva_o_instante(monkeypatch):
    visto = {}
    monkeypatch.setattr(dispara, "disparar", lambda aws, agora, quem, **kw: visto.update(quem=quem, **kw) or 0)
    assert dispara.main(["manual-9", "--sem-termo-antes-de", INSTANTE]) == 0
    assert visto == {"quem": "manual-9", "decretos": False, "sem_termo": INSTANTE}


@pytest.mark.parametrize("argumentos", [["--sem-termo-antes-de"], ["--sem-termo-antes-de", ""], ["--sem-termo-antes-de", "ontem"], ["--sem-termo-antes-de", "2026-12-26"],
                                        ["--sem-termo-antes-de", "2026-12-24T10:00:00"], ["--sem-termo-antes-de", INSTANTE, "--prova-do-par", "a-1"],
                                        ["--sem-termo-antes-de", "2999-01-01T00:00:00-03:00"],   # a hora que não chegou pediria as listas todas a cada disparo
                                        ["--simula-recusa", "--sem-termo-antes-de", INSTANTE]])
def test_o_instante_ruim_ou_mal_combinado_recusa_sem_subir_tarefa(argumentos, monkeypatch, capsys):
    # sem o fuso, a hora seria lida como a de Londres, e a leitura pegaria 3 horas a mais ou a menos
    aws = AwsDeMentira()
    monkeypatch.setattr(dispara, "aws_de_verdade", aws)
    assert dispara.main(["m", *argumentos]) == 1 and "recusado" in capsys.readouterr().err and aws.subidas() == []
