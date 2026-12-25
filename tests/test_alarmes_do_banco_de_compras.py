"""Os quatro alarmes do banco compras-piloto (24/12/2026): existem, avisam, e ligam com o valor que têm de pegar.

O ensaio não toca no banco nem na nuvem: lê o limite de cada alarme no Terraform e passa por ele uma sequência de períodos de 5 minutos, com a conta
da AWS (tantos pontos ruins em tantos períodos). As sequências normais são as piores que o banco mediu de 18 a 24/12/2026."""
from __future__ import annotations

import re

import pytest

from tests.test_alarmes import TERRAFORM, alarmes, numero

MB = 1024 * 1024
# alarme: métrica, estatística, limite, períodos, pontos ruins que bastam
ESPERADO = {
    "banco_compras_cpu_alta": ("CPUUtilization", "Average", 30, 4, 3),
    "banco_compras_conexoes_altas": ("DatabaseConnections", "Maximum", 9, 3, 2),
    "banco_compras_credito_de_cpu_baixo": ("CPUCreditBalance", "Minimum", 200, 1, 1),
    "banco_compras_memoria_baixa": ("FreeableMemory", "Maximum", 65 * MB, 2, 2),
}


def liga(corpo: str, medidas: list[float]) -> bool:
    """O alarme entra em ALARM em algum momento da sequência, um valor por período."""
    limite, janela = numero(corpo, "threshold"), numero(corpo, "evaluation_periods")
    pontos = numero(corpo, "datapoints_to_alarm") if "datapoints_to_alarm" in corpo else janela
    operador = re.search(r'comparison_operator\s*=\s*"(\w+)"', corpo).group(1)
    ruim = {"GreaterThanOrEqualToThreshold": lambda v: v >= limite, "LessThanThreshold": lambda v: v < limite}[operador]
    return any(sum(map(ruim, medidas[max(0, i - janela + 1):i + 1])) >= pontos for i in range(len(medidas)))


@pytest.mark.parametrize("nome", ESPERADO)
def test_o_alarme_existe_olha_o_banco_do_piloto_e_avisa_no_mesmo_topico(nome):
    corpo = alarmes()[nome]
    metrica, estatistica, limite, janela, pontos = ESPERADO[nome]
    assert f'metric_name         = "{metrica}"' in corpo and f'statistic           = "{estatistica}"' in corpo
    assert 'namespace           = "AWS/RDS"' in corpo and 'treat_missing_data  = "notBreaching"' in corpo
    assert [numero(corpo, "period"), numero(corpo, "threshold"), numero(corpo, "evaluation_periods")] == [300, limite, janela]
    assert janela == 1 or numero(corpo, "datapoints_to_alarm") == pontos
    assert "DBInstanceIdentifier = aws_db_instance.compras_piloto.identifier" in corpo
    assert "alarm_actions       = [aws_sns_topic.alerta.arn]" in corpo and "ok_actions          = [aws_sns_topic.alerta.arn]" in corpo
    assert 'alarm_name          = "${var.prefixo}-banco-compras-' in corpo  # o tópico e o papel da publicação só aceitam este começo


@pytest.mark.parametrize(("nome", "medidas"), [
    ("banco_compras_cpu_alta", [5, 31, 32, 30]),
    ("banco_compras_cpu_alta", [40, 12, 40, 40]),
    ("banco_compras_conexoes_altas", [1, 10, 10, 7]),  # medido em 21/12/2026 às 19:00, a hora das 25 recusas
    ("banco_compras_conexoes_altas", [5, 9, 6, 9]),
    ("banco_compras_credito_de_cpu_baixo", [288, 240, 199]),
    ("banco_compras_memoria_baixa", [90 * MB, 64 * MB, 58 * MB]),  # 58 MB é o que o contato-venda tinha ao reiniciar
])
def test_o_alarme_liga_com_o_valor_ruim(nome, medidas):
    assert liga(alarmes()[nome], medidas)


@pytest.mark.parametrize(("nome", "medidas"), [
    ("banco_compras_cpu_alta", [4, 31, 87, 5, 4]),  # 19/12
    ("banco_compras_cpu_alta", [5, 55, 37, 6]),  # 22/12
    ("banco_compras_cpu_alta", [18, 28, 28, 21]),  # 23/12
    ("banco_compras_conexoes_altas", [5, 6, 7, 7, 6, 5]),  # o previsto com o pacote 404 e 3 pessoas
    ("banco_compras_conexoes_altas", [5, 10, 5, 5]),  # um pico só
    ("banco_compras_credito_de_cpu_baixo", [288, 280, 288]),  # 22/12
    ("banco_compras_memoria_baixa", [82 * MB, 76 * MB, 75 * MB, 76 * MB]),
])
def test_o_alarme_nao_liga_com_o_pior_da_semana_normal(nome, medidas):
    assert not liga(alarmes()[nome], medidas)


def test_o_papel_da_publicacao_pode_criar_os_alarmes():
    politica = (TERRAFORM.parent.parent / "infra" / "github" / "main.tf").read_text(encoding="utf-8")
    regra = re.search(r'Sid\s*=\s*"Alarme",.+?\n\s+\}', politica, re.DOTALL).group(0)
    assert '"cloudwatch:PutMetricAlarm"' in regra and ":alarm:${var.prefixo}-*" in regra
