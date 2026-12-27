"""O gasto na chave da Anthropic que o sistema usa, somado desde a última troca dela, e o aviso por e-mail antes de o crédito acabar (27/12/2026).

Para que serve: a chave tem crédito pago antes (US$ 198,10 em 27/12/2026). Quando ele acaba, nenhum documento é escrito e a escolha das compras parecidas fica sem o modelo.
Entrada: o que cada chamada paga deixou na métrica da conta (carga_mapa/rodada.py, anotar_gasto_da_chave) e o dia em que o valor da chave foi gravado no cofre.
Processamento: soma o gasto desde 27/12/2026, ou desde a troca da chave, se ela for depois. O aviso sai com US$ 150 e de novo a cada US$ 10.
Saída: o e-mail no canal dos outros avisos, com quanto falta. Para trocar a chave basta gravar o valor novo no cofre: ninguém publica código, e a conta recomeça sozinha.
Quem usa: contato/lambdas/confere_agendados.py, uma vez por dia, e contato/lambdas/redator.py, no fim de cada documento. Como se prova: tests/test_gasto_da_chave.py.
O que a conta não vê: a chamada feita fora da nuvem, como um ensaio no Mac.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

from carga_mapa import rodada

CREDITO_USD, AVISA_COM_USD, DE_NOVO_A_CADA_USD = 198.10, 150.0, 10.0
CONTA_DESDE = dt.datetime(2026, 12, 27, tzinfo=dt.timezone(dt.timedelta(hours=-3)))
VARIAVEL_DO_PARAMETRO = "CONTATO_PARAMETRO_DA_CHAVE_DO_MODELO"


def _dolares(valor: float) -> str:
    return f"US$ {valor:.2f}".replace(".", ",")


def _valores(cloudwatch: Any, desde: dt.datetime, agora: dt.datetime) -> tuple[float, float | None]:
    """Quanto foi gasto, e com quanto saiu o último aviso (None quando ainda não saiu nenhum)."""
    achados: dict[str, list[float]] = {"gasto": [], "avisado": []}
    pagina: dict[str, Any] = {}
    while True:
        r = cloudwatch.get_metric_data(StartTime=desde, EndTime=agora + dt.timedelta(minutes=1), MetricDataQueries=[
            {"Id": id_, "MetricStat": {"Metric": {"Namespace": rodada.ESPACO_DO_GASTO, "MetricName": nome, "Dimensions": [{"Name": "chave", "Value": rodada.CHAVE_DO_GASTO}]},
                                       "Period": 3600, "Stat": conta}} for id_, nome, conta in (("gasto", rodada.GASTO, "Sum"), ("avisado", rodada.AVISO, "Maximum"))], **pagina)
        for serie in r["MetricDataResults"]:
            achados[serie["Id"]] += serie["Values"]
        if not r.get("NextToken"):
            return sum(achados["gasto"]), max(achados["avisado"], default=None)
        pagina = {"NextToken": r["NextToken"]}


def conferir(cliente: Callable[..., Any], topico: str, parametro: str, agora: dt.datetime) -> dict[str, Any]:
    """Soma e, quando é a hora, manda o e-mail. O valor da chave não é lido: do cofre só interessa o dia da troca (sem decifrar)."""
    trocada = cliente("ssm").get_parameter(Name=parametro, WithDecryption=False)["Parameter"]["LastModifiedDate"]
    desde = max(CONTA_DESDE, trocada)
    gasto, avisado = _valores(cliente("cloudwatch"), desde, agora)
    avisa = gasto >= AVISA_COM_USD and (avisado is None or gasto >= avisado + DE_NOVO_A_CADA_USD)
    if avisa:
        falta = _dolares(max(0.0, CREDITO_USD - gasto))
        cliente("sns", tentativas=1).publish(TopicArn=topico, Subject=f"Credito da IA: faltam {falta} dos {_dolares(CREDITO_USD)}", Message=(
            f"O sistema já gastou {_dolares(gasto)} na chave da Anthropic desde {desde.astimezone(CONTA_DESDE.tzinfo):%d/%m/%Y}. Faltam {falta} dos {_dolares(CREDITO_USD)} de crédito.\n\n"
            "Quando o crédito acabar, os documentos param de ser escritos, e as compras parecidas deixam de ser escolhidas pelo modelo.\n\n"
            f"Para usar a chave da outra conta, grave o valor dela no parâmetro {parametro} do cofre da AWS (Parameter Store). Não é preciso publicar nada: em até 10 minutos "
            "o sistema inteiro usa a chave nova, e a conta deste aviso recomeça sozinha."))
        rodada.anotar_gasto_da_chave(gasto, "aviso", rodada.AVISO)
    return {"gasto_usd": round(gasto, 4), "desde": desde.isoformat(timespec="seconds"), "falta_usd": round(CREDITO_USD - gasto, 4), "avisou": avisa}
