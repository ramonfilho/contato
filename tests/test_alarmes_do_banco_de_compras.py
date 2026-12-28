"""Os alarmes dos bancos na nuvem (24/12/2026): todo banco tem os cinco, e o ensaio usa as medidas reais dos dois bancos.

Entrada: os limites escritos no Terraform e tests/fixtures/metricas_dos_bancos_2026-12.json.gz, com as cinco métricas de cada banco, minuto a
minuto: o contato-venda de 12 a 24/12/2026 e o compras-piloto de 18/12/2026, quando nasceu, a 24/12/2026. O que acontece: cada alarme passa por essas
medidas com a conta da AWS. Saída: os minutos em que ele ligaria. Nada toca no banco nem na nuvem.

As duas quedas reais são do contato-venda, da mesma classe do compras-piloto: 12/12/2026 às 14:56 e 23/12/2026 às 09:42 (eventos do RDS)."""
from __future__ import annotations

import datetime as dt
import gzip
import json
import re
import tomllib
from functools import cache

import pytest

from carga_mapa import permissoes
from contato.lambdas import compras_migracao
from tests.test_alarmes import TERRAFORM, alarmes, numero

RAIZ = TERRAFORM.parent.parent
MB = 1024 * 1024
METRICAS = ("CPUUtilization", "DatabaseConnections", "CPUCreditBalance", "FreeableMemory", "EBSByteBalance%")
# alarme: métrica, estatística, limite, períodos de 5 minutos, pontos ruins que bastam
ESPERADO = {
    "banco_compras_cpu_alta": ("CPUUtilization", "Average", 30, 4, 3),
    "banco_compras_conexoes_altas": ("DatabaseConnections", "Maximum", 30, 3, 2),
    "banco_compras_credito_de_cpu_baixo": ("CPUCreditBalance", "Minimum", 200, 1, 1),
    "banco_compras_memoria_baixa": ("FreeableMemory", "Maximum", 65 * MB, 1, 1),
    "banco_compras_credito_de_disco_baixo": ("EBSByteBalance%", "Minimum", 70, 1, 1),
}


# ---------- todo banco tem os cinco alarmes ----------

def bancos_sem_alarme(terraform: str, mapa: dict) -> set[tuple[str, str]]:
    """Os pares (banco, métrica) sem alarme. Conta o banco do Terraform e o banco RDS que só está no mapa (contato/bancos.toml)."""
    padroes = dict(re.findall(r'^variable "(\w+)" \{.*?\n  default\s*=\s*"([^"]*)"', terraform, re.MULTILINE | re.DOTALL))

    def nome(valor: str) -> str:
        return padroes.get(valor.removeprefix("var."), valor) if valor.startswith("var.") else valor.strip('"')

    instancias = {}
    for tipo, recurso, corpo in re.findall(r'^resource "(aws_db_instance|aws_rds_cluster_instance)" "(\w+)" \{(.+?)^\}', terraform,
                                           re.MULTILINE | re.DOTALL):
        achado = re.search(r"^\s*identifier\s*=\s*(\S+)", corpo, re.MULTILINE)
        instancias[f"{tipo}.{recurso}.identifier"] = nome(achado.group(1)) if achado else f"{tipo}.{recurso}"
    bancos = set(instancias.values()) | {b["nome"] for b in mapa["banco"] if "RDS" in b["onde"]}
    tem = set()
    for corpo in re.findall(r'^resource "aws_cloudwatch_metric_alarm" "\w+" \{(.+?)^\}', terraform, re.MULTILINE | re.DOTALL):
        alvo = re.search(r"DBInstanceIdentifier\s*=\s*(\S+)", corpo)
        if alvo and "alarm_actions       = [aws_sns_topic.alerta.arn]" in corpo:
            tem.add((instancias.get(alvo.group(1)) or nome(alvo.group(1)), re.search(r'metric_name\s*=\s*"([^"]+)"', corpo).group(1)))
    return {(banco, metrica) for banco in bancos for metrica in METRICAS} - tem


def _repositorio() -> tuple[str, dict]:
    return ("\n".join(a.read_text(encoding="utf-8") for a in sorted(TERRAFORM.glob("*.tf"))),
            tomllib.loads((RAIZ / "contato" / "bancos.toml").read_text(encoding="utf-8")))


def test_todo_banco_do_repositorio_tem_os_cinco_alarmes():
    """Decisão 236 (24/12/2026): o compras-piloto nasceu sem alarme, e o próximo banco sem os cinco para aqui."""
    faltam = bancos_sem_alarme(*_repositorio())
    assert not faltam, f"banco sem alarme (copie os cinco de banco_compras_alarmes.tf, com limites medidos no banco novo): {sorted(faltam)}"


def test_o_banco_novo_sem_alarme_e_apontado():
    terraform, mapa = _repositorio()
    novo = terraform + '\nresource "aws_db_instance" "novo" {\n  identifier = "banco-novo"\n}\n'
    assert bancos_sem_alarme(novo, mapa) == {("banco-novo", m) for m in METRICAS}
    so_no_mapa = {"banco": [*mapa["banco"], {"nome": "de-fora", "onde": "AWS, RDS Postgres 16, us-east-1"}]}
    assert bancos_sem_alarme(terraform, so_no_mapa) == {("de-fora", m) for m in METRICAS}
    sem_memoria = terraform.replace('metric_name         = "FreeableMemory"', 'metric_name         = "Outra"')
    assert bancos_sem_alarme(sem_memoria, mapa) == {("compras-piloto", "FreeableMemory"), ("contato-venda", "FreeableMemory")}


# ---------- o ensaio com as medidas reais ----------

@cache
def _medidas() -> dict:
    return json.loads(gzip.decompress((RAIZ / "tests" / "fixtures" / "metricas_dos_bancos_2026-12.json.gz").read_bytes()))


def liga(alarme: str, banco: str, desde: str, ate: str) -> list[str]:
    """Os momentos ("dia hora:minuto") em que o alarme passa a ALARM entre as duas datas, com as medidas daquele banco.

    É a conta da AWS: avalia a cada minuto, com períodos de 5 minutos que deslizam. Ela busca 2 períodos a mais do que o alarme pede, usa os mais
    novos que têm medida, e só trata o que falta como normal quando não acha o bastante."""
    corpo = alarmes()[alarme]
    metrica = re.search(r'metric_name\s*=\s*"([^"]+)"', corpo).group(1)
    serie = _medidas()[banco][metrica]
    junta = {"Average": lambda v: sum(v) / len(v), "Maximum": max, "Minimum": min}[re.search(r'statistic\s*=\s*"(\w+)"', corpo).group(1)]
    limite = numero(corpo, "threshold") / (MB if metrica == "FreeableMemory" else 1)
    acima = "GreaterThanOrEqualToThreshold" in corpo
    assert acima or '"LessThanThreshold"' in corpo
    pede = numero(corpo, "evaluation_periods")
    bastam = numero(corpo, "datapoints_to_alarm") if "datapoints_to_alarm" in corpo else pede
    inicio = dt.datetime.fromisoformat(serie["inicio"])
    valores = serie["por_minuto"]

    def minuto(texto: str) -> int:
        quando = dt.datetime.strptime(f"2026-12-{texto}", "%Y-%m-%d %H:%M").replace(tzinfo=inicio.tzinfo)
        return int((quando - inicio).total_seconds() // 60)

    primeiro, ultimo = max(0, minuto(desde)), min(len(valores), minuto(ate))
    ligado, achados = False, []
    for fim in range(primeiro + 1, ultimo + 1):
        pontos = []
        for k in range(pede + 2):
            janela = [v for v in valores[max(primeiro, fim - 5 * (k + 1)):max(primeiro, fim - 5 * k)] if v is not None]
            if janela:
                pontos.append(junta(janela))
        ruins = sum((p >= limite) if acima else (p < limite) for p in pontos[:pede])
        if ruins >= bastam and not ligado:
            achados.append((inicio + dt.timedelta(minutes=fim)).strftime("%d %H:%M"))
        ligado = ruins >= bastam
    return achados


QUEDA_DE_12 = ("contato-venda", "12 00:00", "12 14:56")
QUEDA_DE_23 = ("contato-venda", "22 21:00", "23 09:42")
CAPTACAO_DEPOIS = ("contato-venda", "12 15:00", "24 21:15")
SEMANA_DO_PILOTO = ("compras-piloto", "18 11:10", "24 21:15")


def test_a_conta_do_ensaio_repete_o_que_a_aws_fez():
    """O histórico dos alarmes na AWS: CPU em 16/12 às 13:24, 21/12 às 19:18 e 23/12 às 08:09, e crédito em 22/12 às 16:42, um minuto depois da
    conta. O crédito de 12/12 às 15:01 só entrou no histórico às 16:26, quando o alarme foi criado."""
    assert liga("banco_cpu_alta", *CAPTACAO_DEPOIS) == ["16 13:23", "21 19:17", "23 08:08"]
    assert liga("banco_credito_de_cpu_baixo", *CAPTACAO_DEPOIS) == ["12 15:01", "22 16:41"]


@pytest.mark.parametrize(("alarme", "primeiro"), [
    ("banco_compras_memoria_baixa", "12 13:57"),
    ("banco_compras_cpu_alta", "12 12:41"),
    ("banco_memoria_baixa", "12 13:57"),
    ("banco_conexoes_altas", "12 13:43"),
    ("banco_cpu_alta", "12 12:41"),
])
def test_o_alarme_liga_antes_da_queda_de_12_12(alarme, primeiro):
    ligou = [quando for quando in liga(alarme, *QUEDA_DE_12) if quando >= "12 12:00"]  # a madrugada e a manhã já tinham a memória baixa
    assert ligou and ligou[0] == primeiro


def test_na_queda_de_23_12_liga_a_cpu_e_a_memoria_nao():
    assert liga("banco_compras_cpu_alta", *QUEDA_DE_23) == ["23 08:09"]
    assert liga("banco_conexoes_altas", *QUEDA_DE_23) == ["23 08:01", "23 09:19"]
    assert liga("banco_compras_memoria_baixa", *QUEDA_DE_23) == []


def test_o_alarme_de_conexoes_do_piloto_cala_com_as_copias_cheias_e_liga_quando_o_limite_delas_falha(monkeypatch):
    """O limite era 9, com o teto em 10, e desde 27/12/2026 é 30, com o teto em 40 e até 15 cópias da função. As medidas de dezembro têm o teto velho: nelas
    o banco nunca passou de 16, e nas duas quedas quem avisa primeiro é o processador. Em 23/12 ele liga 8 minutos depois do alarme velho, e 93 antes da queda.
    As horas com 15 e com 30 conexões são montadas aqui, porque nenhuma medida real chegou lá ainda."""
    assert liga("banco_compras_conexoes_altas", *QUEDA_DE_12) == liga("banco_compras_conexoes_altas", *QUEDA_DE_23) == []
    copias = numero((TERRAFORM / "compras_funcoes.tf").read_text(encoding="utf-8"), "reserved_concurrent_executions")
    assert copias == 15 < numero(alarmes()["banco_compras_conexoes_altas"], "threshold") <= 2 * copias < compras_migracao.TETO_DE_CONEXOES
    for abertas, ligou in ((copias + 1, []), (2 * copias, ["27 08:06"])):       # a cópia cheia com a migração do dono, e o dobro, que o limite não deixa durar
        serie = {"inicio": "2026-12-27T08:00:00-03:00", "por_minuto": [abertas] * 60}
        monkeypatch.setitem(_medidas(), "montada", {"DatabaseConnections": serie})
        assert liga("banco_compras_conexoes_altas", "montada", "27 08:00", "27 09:00") == ligou


def test_as_conexoes_da_captacao_ligam_antes_da_queda_de_23_12_e_em_nenhum_outro_dia():
    """O limite era 12, e o usuário das funções tem teto de 10 desde 13/12: nas duas semanas o banco não passou de 11, e o alarme ficou calado."""
    assert liga("banco_conexoes_altas", *QUEDA_DE_23) == ["23 08:01", "23 09:19"]
    assert liga("banco_conexoes_altas", *CAPTACAO_DEPOIS) == ["23 08:01", "23 09:19"]
    assert numero(alarmes()["banco_conexoes_altas"], "threshold") < permissoes.TETO_DE_CONEXOES  # limite acima do teto não liga
    assert numero(alarmes()["banco_compras_conexoes_altas"], "threshold") < compras_migracao.TETO_DE_CONEXOES


def test_o_credito_de_disco_liga_uma_hora_antes_de_zerar_nas_duas_quedas_e_em_nenhum_outro_dia():
    """Ele zerou em 12/12 às 14:45 e em 23/12 às 09:10. Uma hora é o tempo de alguém parar a consulta pesada."""
    for alarme in ("banco_credito_de_disco_baixo", "banco_compras_credito_de_disco_baixo"):
        assert liga(alarme, *QUEDA_DE_12) == ["12 12:36"]
        assert liga(alarme, *QUEDA_DE_23) == ["23 08:11"]
        assert liga(alarme, *CAPTACAO_DEPOIS) == ["23 08:11"]
        assert liga(alarme, *SEMANA_DO_PILOTO) == []


def test_o_credito_so_liga_quando_o_saldo_recomeca_do_zero():
    """Nas duas quedas o saldo de crédito não foi o aviso: em 12/12 ele estava em 261. O caso real que liga é o banco que nasce com zero."""
    for alarme in ("banco_compras_credito_de_cpu_baixo", "banco_credito_de_cpu_baixo"):
        assert liga(alarme, *QUEDA_DE_12) == []
        assert liga(alarme, *SEMANA_DO_PILOTO) == ["18 11:11"]


def test_a_semana_do_piloto_nao_liga_nenhum():
    assert liga("banco_compras_cpu_alta", *SEMANA_DO_PILOTO) == []
    assert liga("banco_compras_memoria_baixa", *SEMANA_DO_PILOTO) == []
    assert liga("banco_memoria_baixa", *CAPTACAO_DEPOIS) == []
    assert liga("banco_compras_conexoes_altas", *SEMANA_DO_PILOTO) == []        # os dias de recusa, 21 a 23/12, tiveram até 12, e hoje eles cabem


# ---------- a forma de cada alarme ----------

@pytest.mark.parametrize("nome", ESPERADO)
def test_o_alarme_olha_o_banco_do_piloto_e_avisa_no_mesmo_topico(nome):
    corpo = alarmes()[nome]
    metrica, estatistica, limite, janela, pontos = ESPERADO[nome]
    assert f'metric_name         = "{metrica}"' in corpo and f'statistic           = "{estatistica}"' in corpo
    assert 'namespace           = "AWS/RDS"' in corpo and 'treat_missing_data  = "notBreaching"' in corpo
    assert [numero(corpo, "period"), numero(corpo, "threshold"), numero(corpo, "evaluation_periods")] == [300, limite, janela]
    assert janela == 1 or numero(corpo, "datapoints_to_alarm") == pontos
    assert "DBInstanceIdentifier = aws_db_instance.compras_piloto.identifier" in corpo
    assert "alarm_actions       = [aws_sns_topic.alerta.arn]" in corpo and "ok_actions          = [aws_sns_topic.alerta.arn]" in corpo
    assert 'alarm_name          = "${var.prefixo}-banco-compras-' in corpo  # o tópico e o papel da publicação só aceitam este começo


def test_o_papel_da_publicacao_pode_criar_os_alarmes():
    politica = (RAIZ / "infra" / "github" / "main.tf").read_text(encoding="utf-8")
    regra = re.search(r'Sid\s*=\s*"Alarme",.+?\n\s+\}', politica, re.DOTALL).group(0)
    assert '"cloudwatch:PutMetricAlarm"' in regra and ":alarm:${var.prefixo}-*" in regra
