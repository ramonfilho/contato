"""A chegada das compras por item do Catálogo Federal ao banco do sistema de compras (27/12/2026).

    python -m contato.jobs.chegada_das_compras_por_item --funcao carga-mapa-compras-banco                   os três últimos meses, para a rodada de todo dia
    python -m contato.jobs.chegada_das_compras_por_item --funcao carga-mapa-compras-banco --de 2023-07      a primeira carga

Para que serve: a escolha do item do Novo pedido compara o que a pessoa escreveu com o que os órgãos do país já compraram (contato/compras_por_item.py), e o governo refaz o arquivo do mês todo domingo.
Entrada: compra_item_AAAA_MM.csv.zip, no repositório de dados abertos do governo federal.
O que acontece: o tamanho do arquivo na origem é comparado com o que o banco guarda. O mês igual não é baixado. O que mudou é lido aqui e trocado inteiro no banco, numa transação.
Saída: uma linha de JSON por mês trocado. A rodada para no primeiro erro com o código 1, e a seguinte continua dali, porque o mês que não entrou continua com o tamanho antigo."""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import json
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from contato import compras_por_item as compras
from contato.catalogo_federal_nuvem import pedir_ao_piloto

ORIGEM = "https://repositorio.dados.gov.br/seges/comprasgov/pncp"
PAUSA_S = 3
ITENS_POR_PERGUNTA = 15000      # a resposta da função do banco cabe em 6 MB


def meses(de: str, ate: str) -> list[str]:
    ano, mes = map(int, de.split("-"))
    lista = []
    while (atual := f"{ano:04d}-{mes:02d}") <= ate:
        lista.append(atual)
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return lista


def _abrir(mes: str, metodo: str) -> Any:
    pedido = urllib.request.Request(f"{ORIGEM}/compra_item_{mes.replace('-', '_')}.csv.zip", method=metodo, headers={"User-Agent": "Mozilla/5.0 (leitura de dados abertos)"})
    return urllib.request.urlopen(pedido, timeout=90)


def tamanho_na_origem(mes: str) -> int | None:
    """Os bytes do arquivo, ou None quando o governo ainda não publicou o mês."""
    try:
        with _abrir(mes, "HEAD") as r:
            return int(r.headers["Content-Length"])
    except urllib.error.HTTPError as erro:
        if erro.code == 404:
            return None
        raise


def baixar(mes: str, destino: Path) -> None:
    with _abrir(mes, "GET") as r, destino.open("wb") as f:
        while parte := r.read(1 << 20):
            f.write(parte)


def rodada(pedir: Callable[[str, dict], Any], de: str, ate: str) -> list[dict[str, Any]]:
    def descricoes(chaves: list[compras.Chave]) -> dict[compras.Chave, str]:
        achadas = {}
        for i in range(0, len(chaves), ITENS_POR_PERGUNTA):
            achadas.update({(s, c): d for s, c, d in pedir("compras_por_item.descricoes", {"itens": chaves[i:i + ITENS_POR_PERGUNTA]})["itens"]})
        return achadas
    tem, contas = pedir("compras_por_item.ja_lidos", {})["meses"], []
    for mes in meses(de, ate):
        tamanho = tamanho_na_origem(mes)
        time.sleep(PAUSA_S)
        if tamanho is None or tem.get(mes) == tamanho:
            continue
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "mes.zip"
            baixar(mes, arquivo)
            linhas = compras.ler_o_mes(arquivo, descricoes)
        pacote = base64.b64encode(gzip.compress(json.dumps(linhas, ensure_ascii=False).encode())).decode()
        contas.append({"mes": mes, "tamanho": tamanho, **pedir("compras_por_item.gravar", {"mes": mes, "tamanho": tamanho, "linhas": pacote})})
        print(json.dumps(contas[-1]), flush=True)
        time.sleep(PAUSA_S)
    return contas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="As compras por item do Catálogo Federal")
    parser.add_argument("--funcao", required=True, help="a função do banco do sistema de compras")
    parser.add_argument("--de", help="o primeiro mês, AAAA-MM. Sem ele, os três últimos")
    o = parser.parse_args(argv)
    hoje = dt.date.today()
    rodada(pedir_ao_piloto(o.funcao), o.de or (hoje.replace(day=1) - dt.timedelta(days=40)).strftime("%Y-%m"), hoje.strftime("%Y-%m"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
