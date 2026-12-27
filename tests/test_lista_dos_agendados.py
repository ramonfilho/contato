"""A lista dos programas agendados sai da declaração da nuvem, e nenhum fica de fora (scripts/aws/lista_dos_agendados.py, Decisão 231, 24/12/2026).

Entrada: os .tf e os fluxos de verdade do repositório, e uma cópia deles com um programa novo.
O que se prova: todo relógio declarado está na lista, o programa novo entra sem ninguém mexer nela, e o relógio que o programa não sabe ler
reprova com o nome dele, em vez de sumir.
"""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
PROGRAMA = RAIZ / "scripts" / "aws" / "lista_dos_agendados.py"
_spec = importlib.util.spec_from_file_location("lista_dos_agendados", PROGRAMA)
lista_dos_agendados = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lista_dos_agendados)

FUNCAO_NOVA = """
resource "aws_lambda_function" "novo" {
  function_name = "${var.prefixo}-novo"
}
"""
RELOGIO_NOVO = """
resource "aws_scheduler_schedule" "novo" {
  name                         = "${var.prefixo}-novo"
  description                  = "Confere os prazos do dia. Disparo simulado: {}"
  schedule_expression          = "cron(15 7 * * ? *)"
  schedule_expression_timezone = "America/Sao_Paulo"

  target {
    arn      = aws_lambda_function.novo.arn
    role_arn = aws_iam_role.compras_relogio.arn
  }
}
"""
CHAVE = """
variable "chave" {
  default = false
}
"""
# Um arquivo de Terraform com o que costuma enganar um leitor: comentário com aspas, bloco comentado com chave e texto solto (heredoc).
ARQUIVO_DE_CONTAS = """
variable "n" {
  type    = number
  default = 7 # comentário com "aspas
}

variable "falso" { default = false }

/* bloco comentado
} */
locals {
  mapa = {
    a = "x"
    b = ["y", "z"]
  }
  conta = CONTA
  solto = <<-EOT
    "texto solto {
  EOT
}
"""


@pytest.fixture(scope="module")
def lista():
    return lista_dos_agendados.agendados(RAIZ)


@pytest.fixture
def copia(tmp_path):
    """Uma cópia da declaração, em que o teste põe um arquivo a mais."""
    for pasta, padrao in (("carga_mapa/terraform", "*.tf"), ("carga_mapa/fluxos", "*.tftpl"), (".github/workflows", "publica.yml")):
        (tmp_path / pasta).mkdir(parents=True)
        for arquivo in (RAIZ / pasta).glob(padrao):
            shutil.copy2(arquivo, tmp_path / pasta)

    def com(texto: str) -> dict:
        (tmp_path / "carga_mapa" / "terraform" / "novo.tf").write_text(texto, encoding="utf-8")
        return {item["nome"]: item for item in lista_dos_agendados.agendados(tmp_path)}
    return com


def test_todo_relogio_e_todo_fluxo_declarado_esta_na_lista(lista):
    """A conta é refeita aqui por outro caminho: o nome de cada bloco, direto no texto dos arquivos."""
    tudo = "\n".join(arquivo.read_text(encoding="utf-8") for arquivo in (RAIZ / "carga_mapa" / "terraform").glob("*.tf"))
    declarados = {f"{tipo}.{nome}" for tipo, nome in
                  re.findall(r'^resource "(aws_scheduler_schedule|awscc_mwaaserverless_workflow)" "(\w+)"', tudo, re.MULTILINE)}
    na_lista = {item["recurso"] for item in lista}
    assert len(declarados) >= 17
    assert declarados - na_lista == set(), "relógio declarado fora da conferência"
    assert na_lista - declarados == {"local.relogios_de_fora_do_terraform"}   # só o batimento, que nasceu fora do Terraform
    # o bloco com for_each vale por vários: os três toques e um fluxo por arquivo da pasta de fluxos
    assert sum(item["recurso"] == "aws_scheduler_schedule.compras_toque" for item in lista) == 3
    assert sum("chama" in item for item in lista) == len(list((RAIZ / "carga_mapa" / "fluxos").glob("*.tftpl")))


def test_nenhum_outro_lugar_da_nuvem_nem_do_github_tem_programa_com_horario():
    """O relógio declarado noutro lugar ficaria fora da lista: a pasta do vínculo com o GitHub e os workflows não têm nenhum."""
    for arquivo in (RAIZ / "infra").rglob("*.tf"):
        assert not re.search(r"^\s*schedule(_expression)?\s*=", arquivo.read_text(encoding="utf-8"), re.MULTILINE), arquivo
    for arquivo in (RAIZ / ".github" / "workflows").glob("*.yml"):
        assert not re.search(r"^\s+-? *(schedule|cron):", arquivo.read_text(encoding="utf-8"), re.MULTILINE), arquivo


def test_as_contas_do_terraform_dao_o_que_a_nuvem_mostra(lista):
    """Os valores lidos na nuvem em 24/12/2026, um de cada tipo de conta: condição, texto com variável, for_each, jsonencode, ARN montado e fluxo."""
    por_nome = {item["nome"]: item for item in lista}
    laco, noite = por_nome["carga-mapa-laco-pncp"], por_nome["carga-mapa-reserva-pncp-noite"]
    assert (laco["horario"], laco["funcao"], laco["evento"], laco["ligado"]) == ("rate(15 minutes)", "carga-mapa-laco-pncp", {}, True)
    assert laco["descricao"] == "Chama o laco do PNCP de 15 em 15 minutos"
    assert (noite["horario"], noite["fuso"], noite["funcao"], noite["evento"]) == (
        "cron(20 16,18,20,22 * * ? *)", "America/Sao_Paulo", "carga-mapa-reserva-pncp", {"hoje": True})
    assert por_nome["carga-mapa-comparacao-tce-mg"]["funcao"] == "contato-venda-banco"
    assert por_nome["carga-mapa-comparacao-tce-mg"]["evento"] == {"op": "contratos.comparar_entre_fontes", "limite": 500}
    assert por_nome["carga-mapa-compras-toque-sentido"]["evento"] == {"op": "copias_do_sentido.acordar"}
    assert por_nome["carga-mapa-compras-leitura-imagem"]["conteiner"] == "carga-mapa-compras-leitura-imagem"
    diario, mensal, fechadas = (por_nome[f"carga-mapa-{n}"] for n in ("diario", "mensal", "fontes-fechadas"))
    assert (diario["horario"], diario["fuso"]) == ("cron(0 9 * * ? *)", "UTC")
    assert {"carga_fontes", "carga_pncp_assinatura", "carga-mapa-reserva-pncp"} <= set(diario["chama"])
    assert diario["sem_esperar"] == ["montagem_do_indice_de_fora"]
    assert (mensal["horario"], mensal["chama"], mensal["sem_esperar"]) == ("cron(0 9 16 * ? *)", *[["varredura_receita", "varredura_tse"]] * 2)
    assert (fechadas["horario"], fechadas["sem_esperar"]) == ("cron(0 0 * * ? *)", ["carga_fonte_fechada", "chegada_dos_precos"])


def test_o_programa_novo_entra_sozinho(copia, lista):
    com_o_novo = copia(FUNCAO_NOVA + RELOGIO_NOVO)
    assert set(com_o_novo) - {item["nome"] for item in lista} == {"carga-mapa-novo"}
    novo = com_o_novo["carga-mapa-novo"]
    assert (novo["funcao"], novo["horario"], novo["evento"], novo["ligado"]) == ("carga-mapa-novo", "cron(15 7 * * ? *)", {}, True)


def test_o_programa_desligado_na_declaracao_fica_marcado(copia):
    desligado = RELOGIO_NOVO.replace("  target {", '  state = var.chave ? "ENABLED" : "DISABLED"\n\n  target {')
    assert copia(FUNCAO_NOVA + CHAVE + desligado)["carga-mapa-novo"]["ligado"] is False
    sem_copia = RELOGIO_NOVO.replace("  description", "  count = var.chave ? 1 : 0\n  description")
    assert copia(FUNCAO_NOVA + CHAVE + sem_copia)["carga-mapa-novo"]["ligado"] is False


@pytest.mark.parametrize("horas, paradas", [
    ('"6-12"', [6, 12]), ("var.das_paradas", [22, 24]), ('""', None), ('"22-6"', "erro"), ('"0-24"', "erro"), ('"manhã"', "erro")])
def test_a_hora_parada_sai_da_variavel_de_ambiente_da_funcao(copia, horas, paradas):
    """A rodada da hora em que o programa para de propósito sai certa sem fazer nada, e a conferência precisa saber qual é."""
    ambiente = ('  function_name = "${var.prefixo}-novo"\n  environment {\n    variables = {\n      NOVO_BALDE         = aws_s3_bucket.dados.bucket\n'
                f"      NOVO_HORAS_PARADAS = {horas}\n    }}\n  }}\n")
    funcao = FUNCAO_NOVA.replace('  function_name = "${var.prefixo}-novo"\n', ambiente) + 'variable "das_paradas" {\n  default = "22-24"\n}\n'
    if paradas == "erro":
        with pytest.raises(lista_dos_agendados.NaoSeiLer, match=r"\.novo: não sei ler as horas paradas"):
            copia(funcao + RELOGIO_NOVO)
    else:
        assert copia(funcao + RELOGIO_NOVO)["carga-mapa-novo"].get("paradas") == paradas


def test_o_relogio_que_depende_de_uma_imagem_nova_entra_ligado(copia, tmp_path):
    """Os relógios dos leitores só existem com a imagem no ar, e quem passa o endereço dela é a publicação."""
    imagem = 'variable "imagem_nova_uri" {\n  default = ""\n}\n'
    relogio = RELOGIO_NOVO.replace("  description", '  count = var.imagem_nova_uri != "" ? 1 : 0\n  description')
    assert copia(FUNCAO_NOVA + imagem + relogio)["carga-mapa-novo"]["ligado"] is False
    publica = tmp_path / ".github" / "workflows" / "publica.yml"
    publica.write_text(publica.read_text(encoding="utf-8") + '            -var "imagem_nova_uri=${{ x }}"\n', encoding="utf-8")
    assert copia(FUNCAO_NOVA + imagem + relogio)["carga-mapa-novo"]["ligado"] is True


@pytest.mark.parametrize("de, para, motivo", [
    ('command: ["python", "-m", "carga_mapa.fontes", "dbt"]', "command:\n              - python", "o comando ou a função em outra forma"),
    ("schedule: cron(0 ${hora_utc} * * ? *)", "schedule: '@daily'", "não achei o horário"),
    ("schedule: cron(", "schedule: %{ if x }cron(", "que este programa não sabe ler"),
])
def test_o_fluxo_escrito_de_outro_jeito_reprova(copia, tmp_path, de, para, motivo):
    fluxo = tmp_path / "carga_mapa" / "fluxos" / "carga_diaria.yaml.tftpl"
    texto = fluxo.read_text(encoding="utf-8")
    assert de in texto
    fluxo.write_text(texto.replace(de, para), encoding="utf-8")
    with pytest.raises(lista_dos_agendados.NaoSeiLer, match=motivo):
        copia("")


@pytest.mark.parametrize("de, para, motivo", [
    ("aws_lambda_function.novo.arn", "aws_sqs_queue.fila.arn", "não sabe achar a rodada desse tipo de alvo"),
    ('"cron(15 7 * * ? *)"', 'formatlist("x")', "não conheço a função formatlist"),
    ('"cron(15 7 * * ? *)"', "local.que_nao_existe", "local.que_nao_existe não existe"),
    ('"aws_scheduler_schedule" "novo"', '"aws_cloudwatch_event_rule" "novo"', "não conhece esse tipo de relógio"),
])
def test_o_relogio_que_ninguem_sabe_ler_reprova_com_o_nome_dele(copia, de, para, motivo):
    with pytest.raises(lista_dos_agendados.NaoSeiLer, match=rf"\.novo: .*{motivo}"):
        copia(FUNCAO_NOVA + RELOGIO_NOVO.replace(de, para))


def test_dois_relogios_com_o_mesmo_nome_reprovam(copia):
    with pytest.raises(lista_dos_agendados.NaoSeiLer, match="nome repetido"):
        copia(FUNCAO_NOVA + RELOGIO_NOVO.replace("-novo", "-laco-pncp"))


@pytest.mark.parametrize("conta, valor", [
    ('"a-${var.n}-${local.mapa.b[1]}"', "a-7-z"),
    ('var.n == 7 && !var.falso ? "sim" : local.nao_existe', "sim"),
    ("var.n + 1 * 2 - 3", 6),
    ('{ for k, v in local.mapa : "${k}!" => v if k != "a" }', {"b!": ["y", "z"]}),
    ("[for v in local.mapa.b : upper(v)]", ["Y", "Z"]),
    ('jsonencode({ op = "x", "com espaço" : [1, true, null] })', '{"op": "x", "com espaço": [1, true, null]}'),
    ('merge({ a = 1 }, { b = "${var.falso ? "x" : "y"}" })', {"a": 1, "b": "y"}),
    ("data.aws_caller_identity.conta.account_id", "data.aws_caller_identity.conta.account_id"),
    ('"$${fica} \\"aspas\\""', '${fica} "aspas"'),
])
def test_o_leitor_do_terraform_faz_as_contas(tmp_path, conta, valor):
    (tmp_path / "x.tf").write_text(ARQUIVO_DE_CONTAS.replace("CONTA", conta), encoding="utf-8")
    nuvem = lista_dos_agendados.Declaracao(tmp_path)
    assert nuvem.conta(nuvem.locais["conta"]) == valor
    assert set(nuvem.locais) == {"mapa", "conta", "solto"} and set(nuvem.variaveis) == {"n", "falso"}


def test_o_programa_solto_escreve_a_mesma_lista_em_json(lista):
    saida = subprocess.run([sys.executable, str(PROGRAMA)], capture_output=True, check=True, timeout=60).stdout
    assert json.loads(saida.decode("utf-8")) == lista
