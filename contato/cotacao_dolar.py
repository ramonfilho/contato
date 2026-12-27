"""A cotação do dólar do relatório de custo de IA: a PTAX de venda do Banco Central do dia de cada chamada.

Entrada: os dias em que houve chamada de IA, as cotações já gravadas (tabela cotacao_dolar) e a função que consulta o Banco
Central (`buscar_ptax`, trocável em teste).
Processamento: dia com cotação gravada não é buscado de novo. Dia sem gravação é buscado no Banco Central. Fim de semana e
feriado não têm cotação, e então vale a última publicada antes dele (até 7 dias atrás), com a data dela guardada ao lado. Se a
consulta falhar, vale a última cotação já gravada que seja de data igual ou anterior, e nada é gravado. Sem nenhuma cotação, o
relatório usa o dólar fixo de reserva e diz isso.
Saída: por dia, a cotação, a data em que ela foi publicada e a origem, e as linhas novas para gravar. O dia de hoje útil sem
cotação publicada ainda (o Banco Central publica por volta das 13h) não é gravado, para o valor definitivo entrar depois.
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.parse
import urllib.request
from decimal import Decimal
from typing import Any, Callable

from contato import db

URL_PTAX = "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/CotacaoDolarDia(dataCotacao=@dataCotacao)"
RECUO_MAXIMO_EM_DIAS = 7
ESPERA_EM_SEGUNDOS = 6
CAMBIO_DE_RESERVA = Decimal("5.40")


def buscar_ptax(dia: dt.date) -> Decimal | None:
    """A PTAX de venda do último boletim do dia (o de fechamento), ou None se o Banco Central não publicou nada nesse dia.
    Falha de rede ou resposta fora do formato levanta erro, e quem chama trata como consulta falha."""
    consulta = urllib.parse.urlencode({"@dataCotacao": f"'{dia.strftime('%m-%d-%Y')}'", "$format": "json", "$select": "cotacaoVenda,dataHoraCotacao",
                                       "$orderby": "dataHoraCotacao desc", "$top": "1"})
    with urllib.request.urlopen(f"{URL_PTAX}?{consulta}", timeout=ESPERA_EM_SEGUNDOS) as r:  # noqa: S310 - endereço fixo em https
        dados = json.load(r)
    valores = dados["value"]
    if not valores:
        return None
    venda = Decimal(str(valores[0]["cotacaoVenda"]))
    if venda <= 0:
        raise ValueError("cotacao fora do formato")
    return venda


def _data(texto: str) -> dt.date:
    return dt.date.fromisoformat(texto)


def cotacoes_dos_dias(dias: list[str], gravadas: list[dict], hoje: dt.date, buscar: Callable[[dt.date], Decimal | None] = buscar_ptax
                      ) -> tuple[dict[str, dict[str, Any]], list[dict]]:
    """{dia: {"venda", "publicada", "origem"}} para cada dia pedido, e as linhas novas a gravar em cotacao_dolar.
    origem é "gravada", "banco_central", "ultima_gravada" (a consulta falhou) ou "reserva" (nada disponível)."""
    guardadas = {g["data_pedida"]: g for g in gravadas}
    resultado: dict[str, dict[str, Any]] = {}
    novas: list[dict] = []
    for dia in sorted(set(dias)):
        if dia in guardadas:
            g = guardadas[dia]
            resultado[dia] = {"venda": Decimal(str(g["venda"])), "publicada": g["data_publicada"], "origem": "gravada"}
            continue
        achada = None
        try:
            for recuo in range(RECUO_MAXIMO_EM_DIAS + 1):
                candidato = _data(dia) - dt.timedelta(days=recuo)
                venda = buscar(candidato)
                if venda is not None:
                    achada = (candidato.isoformat(), venda)
                    break
        except Exception:  # noqa: BLE001 - qualquer falha da consulta cai na última cotação gravada
            achada = None
            anteriores = [g for g in gravadas if g["data_publicada"] <= dia]
            if anteriores:
                g = max(anteriores, key=lambda g: g["data_publicada"])
                resultado[dia] = {"venda": Decimal(str(g["venda"])), "publicada": g["data_publicada"], "origem": "ultima_gravada"}
            else:
                resultado[dia] = {"venda": CAMBIO_DE_RESERVA, "publicada": None, "origem": "reserva"}
            continue
        if achada is None:  # sete dias sem publicação: o Banco Central não tem nada recente para esse dia
            resultado[dia] = {"venda": CAMBIO_DE_RESERVA, "publicada": None, "origem": "reserva"}
            continue
        publicada, venda = achada
        resultado[dia] = {"venda": venda, "publicada": publicada, "origem": "banco_central"}
        ainda_nao_publicada_hoje = _data(dia) == hoje and publicada != dia and hoje.weekday() < 5
        if not ainda_nao_publicada_hoje:
            novas.append({"data_pedida": dia, "data_publicada": publicada, "venda": str(venda)})
    return resultado, novas


def reais_das_linhas(linhas_por_dia: list[dict], cotacoes: dict[str, dict[str, Any]]) -> dict[tuple, Decimal]:
    """O custo em reais de cada linha do relatório: a soma, dia a dia, do custo em dólar vezes a cotação do dia."""
    saida: dict[tuple, Decimal] = {}
    for l in linhas_por_dia:
        chave = (l["passo"], l["documento"], l["tipo"], l["modelo"])
        saida[chave] = saida.get(chave, Decimal(0)) + Decimal(str(l["custo_usd"])) * cotacoes[l["dia"]]["venda"]
    return saida


def ler_gravadas(con: db.Conexao) -> list[dict]:
    """Todas as cotações gravadas (uma por dia pedido, no máximo uns 400 por ano), com a venda em texto."""
    return [{"data_pedida": l["data_pedida"], "data_publicada": l["data_publicada"], "venda": str(l["venda"])}
            for l in con.execute("SELECT data_pedida, data_publicada, venda FROM cotacao_dolar ORDER BY data_pedida").fetchall()]


def gravar(con: db.Conexao, linhas: list[dict]) -> int:
    """Grava as cotações novas. Dia que já tem cotação não é trocado (o valor publicado não muda). Devolve quantas entraram."""
    entraram = 0
    with db.escrever(con):
        for l in linhas:
            if set(l) != {"data_pedida", "data_publicada", "venda"}:
                raise ValueError("cotacao_dolar.gravar recebe so data_pedida, data_publicada e venda")
            entraram += con.execute(
                "INSERT INTO cotacao_dolar (data_pedida, data_publicada, venda) VALUES (%s, %s, %s) ON CONFLICT (data_pedida) DO NOTHING",
                (l["data_pedida"], l["data_publicada"], Decimal(str(l["venda"])))).rowcount
    return entraram
