"""O crédito da conta da Anthropic que paga o sistema: quanto já foi gasto, os e-mails que avisam, e o que fazer quando ele acaba (27/12/2026).

Para que serve: a conta tem crédito pago antes, e existe outra conta com crédito. O Ramon precisa saber a tempo de rodar o comando da troca (COMANDO), que fica no Mac dele.
Entrada: o que cada chamada paga deixou na métrica da conta (carga_mapa/rodada.py, anotar_gasto_da_chave), a versão da chave no cofre e a configuração do crédito, um
parâmetro sem segredo com o nome da chave mais "_credito": {"credito_usd", "ja_gasto_usd", "desde", "versao_da_chave"}. Em ja_gasto_usd entra o que a métrica não viu: o gasto
antes da publicação e os testes fora da nuvem. Sem o parâmetro, vale PADRAO.
Processamento: ja_gasto_usd mais a métrica a partir de `desde`. Chave trocada à mão, sem configuração nova: a soma recomeça do zero na hora da troca.
Saída: um e-mail com US$ 100 gastos, um com US$ 150 e um quando sobram US$ 40, cada um uma vez por chave, e um por dia enquanto a chave não paga mais nada.
A "uma vez" é um nome no grupo de registros do redator: a AWS cria cada nome uma vez só, mesmo com dois documentos terminando no mesmo segundo.
Quem usa: contato/lambdas/redator.py, no fim de cada documento e na hora em que o crédito acaba, e contato/lambdas/confere_agendados.py, uma vez por dia.
Como se prova: tests/test_gasto_da_chave.py.
"""
from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable, Mapping
from typing import Any

from carga_mapa import rodada

PADRAO = {"credito_usd": 198.10, "ja_gasto_usd": 0.0, "desde": "2026-12-27T11:50:00-03:00", "versao_da_chave": 1}      # o saldo que o Ramon leu no console nessa hora
GASTOS_QUE_AVISAM_USD, SOBRA_QUE_AVISA_USD = (100.0, 150.0), 40.0
FUSO = dt.timezone(dt.timedelta(hours=-3))
VARIAVEL_DO_PARAMETRO, VARIAVEL_DO_GRUPO, SUFIXO = "CONTATO_PARAMETRO_DA_CHAVE_DO_MODELO", "CONTATO_GRUPO_DOS_AVISOS", "_credito"
COMANDO = "python3 ~/Desktop/empregabilidade/sistema/troca_chave_da_ia.py"
COMO_TROCAR = (f"Para passar para a outra conta, abra o Terminal e rode:\n{COMANDO}\n\nO comando pede a chave da outra conta, confere se ela funciona e só então troca. "
               "Os documentos que estiverem parados continuam sozinhos, da parte em que pararam.")


class AvisoNaoSaiu(RuntimeError):
    """O e-mail não saiu. Vira erro da função, e o alarme dela avisa no lugar."""


def motivo_da_chave(status: int | None, erro: Any) -> str:
    """Por que a chave não paga mais nada, ou "" quando a falha é outra. `erro` é o corpo da resposta: https://platform.claude.com/docs/en/api/errors."""
    dito = erro.get("error", erro) if isinstance(erro, Mapping) else {}
    dito = dito if isinstance(dito, Mapping) else {}
    texto, tipo = str(dito.get("message") or "").lower(), dito.get("type")
    if status == 402 or tipo == "billing_error" or "credit balance" in texto or "api usage limits" in texto or (dito.get("details") or {}).get("error_code") == "enforced_spend_limit_reached":
        return "o crédito acabou"
    return "a chave foi recusada" if status in (401, 403) or tipo in ("authentication_error", "permission_error") else ""


def _dolares(valor: float) -> str:
    return f"US$ {valor:.2f}".replace(".", ",")


def _credito(ssm: Any, parametro: str) -> dict[str, Any]:
    try:
        lido = json.loads(ssm.get_parameter(Name=parametro + SUFIXO, WithDecryption=False)["Parameter"]["Value"])
    except Exception as erro:
        if "ParameterNotFound" not in f"{type(erro).__name__} {erro}":
            raise
        lido = {}
    return {**PADRAO, **lido}


def _na_metrica(cloudwatch: Any, desde: dt.datetime, agora: dt.datetime) -> float:
    """O gasto da métrica. O período é o menor que a AWS ainda guarda, para a hora da troca não misturar as duas contas."""
    dias, soma, pagina = (agora - desde).days, 0.0, {}
    while True:
        r = cloudwatch.get_metric_data(StartTime=desde, EndTime=agora + dt.timedelta(minutes=1), MetricDataQueries=[
            {"Id": "gasto", "MetricStat": {"Metric": {"Namespace": rodada.ESPACO_DO_GASTO, "MetricName": rodada.GASTO, "Dimensions": [{"Name": "chave", "Value": rodada.CHAVE_DO_GASTO}]},
                                           "Period": 60 if dias < 14 else 300 if dias < 62 else 3600, "Stat": "Sum"}}], **pagina)
        soma += sum(v for serie in r["MetricDataResults"] for v in serie["Values"])
        if not r.get("NextToken"):
            return soma
        pagina = {"NextToken": r["NextToken"]}


def situacao(cliente: Callable[..., Any], parametro: str, agora: dt.datetime) -> dict[str, Any]:
    """Quanto a conta em uso já gastou e quanto sobra. O valor da chave não é lido: do cofre só interessam a versão e a hora em que ela entrou."""
    chave, credito = cliente("ssm").get_parameter(Name=parametro, WithDecryption=False)["Parameter"], _credito(cliente("ssm"), parametro)
    desde, antes = dt.datetime.fromisoformat(credito["desde"]), float(credito["ja_gasto_usd"])
    if chave["Version"] != credito["versao_da_chave"]:
        desde, antes = chave["LastModifiedDate"], 0.0
    gasto = antes + _na_metrica(cliente("cloudwatch"), desde, agora)
    return {"credito_usd": float(credito["credito_usd"]), "gasto_usd": round(gasto, 4), "falta_usd": round(float(credito["credito_usd"]) - gasto, 4), "ja_gasto_usd": antes,
            "desde": desde.astimezone(FUSO).isoformat(timespec="seconds"), "versao_da_chave": chave["Version"]}


def _uma_vez(cliente: Callable[..., Any], topico: str, grupo: str, nome: str, assunto: str, texto: str) -> bool:
    """Manda o e-mail se ninguém mandou o de mesmo nome. O texto que não sai fica no registro da função, e o erro sobe."""
    try:
        cliente("logs", tentativas=1).create_log_stream(logGroupName=grupo, logStreamName=nome)
    except Exception as erro:
        if "ResourceAlreadyExists" in f"{type(erro).__name__} {erro}":
            return False
        raise
    try:
        cliente("sns", tentativas=1).publish(TopicArn=topico, Subject=assunto, Message=texto)
    except Exception as erro:
        print(json.dumps({"aviso_que_nao_saiu": assunto, "texto": texto, "erro": type(erro).__name__}, ensure_ascii=False), flush=True)
        raise AvisoNaoSaiu(assunto) from None
    return True


def conferir(cliente: Callable[..., Any], topico: str, parametro: str, grupo: str, agora: dt.datetime) -> dict[str, Any]:
    """Soma e, quando o gasto passa de uma das marcas, manda o e-mail dela."""
    s = situacao(cliente, parametro, agora)
    passou = [m for m in sorted({*GASTOS_QUE_AVISAM_USD, s["credito_usd"] - SOBRA_QUE_AVISA_USD}) if s["gasto_usd"] >= m]
    avisou = False
    if passou:
        gasto, sobra = _dolares(s["gasto_usd"]), _dolares(max(0.0, s["falta_usd"]))
        antes = f", já com {_dolares(s['ja_gasto_usd'])} gastos antes disso e nos testes fora da nuvem" if s["ja_gasto_usd"] else ""
        avisou = _uma_vez(cliente, topico, grupo, f"aviso/gasto-v{s['versao_da_chave']}-{passou[-1]:.0f}", f"Credito da IA: gastos {gasto}, sobram {sobra}", (
            f"A conta da Anthropic que paga o sistema de compras já gastou {gasto} dos {_dolares(s['credito_usd'])} de crédito. Sobram {sobra}.\n"
            f"A soma começou em {dt.datetime.fromisoformat(s['desde']):%d/%m/%Y, às %H:%M}{antes}.\n\n{COMO_TROCAR}"))
    return {**s, "avisou": avisou}


def avisar_sem_credito(cliente: Callable[..., Any], topico: str, parametro: str, grupo: str, agora: dt.datetime, motivo: str) -> bool:
    """O e-mail da hora em que a chave deixou de pagar: um por dia, enquanto a mesma chave estiver no cofre."""
    versao, hora = cliente("ssm").get_parameter(Name=parametro, WithDecryption=False)["Parameter"]["Version"], agora.astimezone(FUSO)
    return _uma_vez(cliente, topico, grupo, f"aviso/sem-credito-v{versao}-{hora:%Y-%m-%d}", "A conta da IA parou de pagar: rode o comando da troca", (
        f"Em {hora:%d/%m/%Y, às %H:%M}, a Anthropic recusou uma chamada do sistema de compras porque {motivo}.\n"
        f"Nada do que já estava escrito se perdeu. Os documentos em andamento esperam a chave nova.\n\n{COMO_TROCAR}"))


def avisar_documento_parado(cliente: Callable[..., Any], topico: str, parametro: str, grupo: str, agora: dt.datetime, documento_id: int, processo_id: int, voltas: int) -> bool:
    """A escrita de um documento falhou várias vezes seguidas: um e-mail por documento e por dia. O alarme da função diz que houve erro, e este diz em qual documento e quantas vezes."""
    hora = agora.astimezone(FUSO)
    if not voltas:          # o teto do dia (contato/lambdas/redator.py, TetoDoDia)
        return _uma_vez(cliente, topico, grupo, f"aviso/documento-no-teto-{documento_id}-{hora:%Y-%m-%d}", f"A escrita do documento {documento_id} parou no teto do dia", (
            f"Em {hora:%d/%m/%Y, às %H:%M}, o documento {documento_id} da compra {processo_id} chegou ao teto de chamadas ao modelo que gastam e voltam vazias ou com erro no mesmo dia.\n"
            "As partes prontas estão guardadas, e o sistema não chama mais o modelo para ele hoje. Amanhã a escrita continua da parte em que parou, com a página do documento aberta.\n"
            "O motivo de cada chamada está na tela Custo de IA."))
    return _uma_vez(cliente, topico, grupo, f"aviso/documento-parado-{documento_id}-{hora:%Y-%m-%d}", f"A escrita do documento {documento_id} parou {voltas} vezes seguidas", (
        f"Em {hora:%d/%m/%Y, às %H:%M}, o documento {documento_id} da compra {processo_id} chegou a {voltas} chamadas seguidas sem nenhuma parte nova.\n"
        "As partes prontas estão guardadas. A página chama de novo sozinha, com espera de até 16 minutos, e quem usa não precisa fazer nada.\n"
        "O motivo está no registro da função do redator, na última linha de erro deste documento."))
