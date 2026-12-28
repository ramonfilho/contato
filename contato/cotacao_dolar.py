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
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

from contato import db

URL_PTAX = ("https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
            "CotacaoDolarPeriodo(dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)")
RECUO_MAXIMO_EM_DIAS = 7
ESPERA_EM_SEGUNDOS = 6
ESPERA_DA_PAGINA_S = 0.6        # medido em 27/12/2026, do Mac: 0,16 a 0,20 s para o mês inteiro. Passou disso, a página abre com a última cotação gravada
CAMBIO_DE_RESERVA = Decimal("5.40")
_fila = ThreadPoolExecutor(1, thread_name_prefix="ptax")
_em_curso: dict[tuple[dt.date, dt.date], Future] = {}       # o pedido que passou da espera: a resposta dele vale na próxima abertura


def buscar_periodo(de: dt.date, ate: dt.date) -> dict[str, Decimal]:
    """{dia: a PTAX de venda do último boletim, o de fechamento} de cada dia publicado entre os dois, num pedido só. O dia sem boletim fica de fora.
    Falha de rede ou resposta fora do formato levanta erro, e quem chama trata como consulta falha."""
    consulta = urllib.parse.urlencode({"@dataInicial": f"'{de.strftime('%m-%d-%Y')}'", "@dataFinalCotacao": f"'{ate.strftime('%m-%d-%Y')}'", "$format": "json",
                                       "$select": "cotacaoVenda,dataHoraCotacao", "$orderby": "dataHoraCotacao asc", "$top": "1000"}, quote_via=urllib.parse.quote)      # o + no lugar do espaço dá erro 400 lá
    with urllib.request.urlopen(f"{URL_PTAX}?{consulta}", timeout=ESPERA_EM_SEGUNDOS) as r:  # noqa: S310 - endereço fixo em https
        dados = json.load(r)
    publicadas = {_data(str(v["dataHoraCotacao"])[:10]).isoformat(): Decimal(str(v["cotacaoVenda"])) for v in dados["value"]}       # em ordem de hora: fica o último do dia
    if any(venda <= 0 for venda in publicadas.values()):
        raise ValueError("cotacao fora do formato")
    return publicadas


def _data(texto: str) -> dt.date:
    return dt.date.fromisoformat(texto)


def _sem_prender_a_pagina(buscar: Callable[[dt.date, dt.date], dict[str, Decimal]], de: dt.date, ate: dt.date) -> dict[str, Decimal]:
    pedido = _em_curso.pop((de, ate), None) or _fila.submit(buscar, de, ate)
    try:
        return pedido.result(ESPERA_DA_PAGINA_S)
    except TimeoutError:
        if not pedido.done():
            _em_curso[(de, ate)] = pedido
        raise


def cotacoes_dos_dias(dias: list[str], gravadas: list[dict], hoje: dt.date, buscar: Callable[[dt.date, dt.date], dict[str, Decimal]] = buscar_periodo
                      ) -> tuple[dict[str, dict[str, Any]], list[dict]]:
    """{dia: {"venda", "publicada", "origem"}} para cada dia pedido, e as linhas novas a gravar em cotacao_dolar. Os dias que faltam vão num pedido só.
    origem é "gravada", "banco_central", "ultima_gravada" (a consulta falhou ou demorou) ou "reserva" (nada disponível)."""
    guardadas = {g["data_pedida"]: g for g in gravadas}
    resultado: dict[str, dict[str, Any]] = {}
    novas: list[dict] = []
    faltam, publicadas = sorted(set(dias) - set(guardadas)), None
    if faltam:
        try:
            publicadas = _sem_prender_a_pagina(buscar, _data(faltam[0]) - dt.timedelta(days=RECUO_MAXIMO_EM_DIAS), _data(faltam[-1]))
        except Exception:  # noqa: BLE001 - qualquer falha da consulta cai na última cotação gravada
            publicadas = None
    for dia in sorted(set(dias)):
        if dia in guardadas:
            g = guardadas[dia]
            resultado[dia] = {"venda": Decimal(str(g["venda"])), "publicada": g["data_publicada"], "origem": "gravada"}
            continue
        if publicadas is None:
            anteriores = [g for g in gravadas if g["data_publicada"] <= dia]
            g = max(anteriores, key=lambda g: g["data_publicada"], default=None)
            resultado[dia] = ({"venda": Decimal(str(g["venda"])), "publicada": g["data_publicada"], "origem": "ultima_gravada"} if g
                              else {"venda": CAMBIO_DE_RESERVA, "publicada": None, "origem": "reserva"})
            continue
        recuos = ((_data(dia) - dt.timedelta(days=recuo)).isoformat() for recuo in range(RECUO_MAXIMO_EM_DIAS + 1))
        publicada = next((d for d in recuos if d in publicadas), None)
        if publicada is None:  # sete dias sem publicação: o Banco Central não tem nada recente para esse dia
            resultado[dia] = {"venda": CAMBIO_DE_RESERVA, "publicada": None, "origem": "reserva"}
            continue
        resultado[dia] = {"venda": publicadas[publicada], "publicada": publicada, "origem": "banco_central"}
        ainda_nao_publicada_hoje = _data(dia) == hoje and publicada != dia and hoje.weekday() < 5
        if not ainda_nao_publicada_hoje:
            novas.append({"data_pedida": dia, "data_publicada": publicada, "venda": str(publicadas[publicada])})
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
