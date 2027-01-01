"""A chegada das compras por item do Catálogo Federal ao banco do sistema de compras (27/12/2026).

    python -m contato.jobs.chegada_das_compras_por_item --funcao carga-mapa-compras-banco                   os três últimos meses e os que nunca entraram, desde PRIMEIRO_MES
    python -m contato.jobs.chegada_das_compras_por_item --funcao carga-mapa-compras-banco --de 2026-01      só de um mês em diante

Para que serve: a escolha do item do Novo pedido compara o que a pessoa escreveu com o que os órgãos do país já compraram (contato/compras_por_item.py), e o governo refaz o arquivo do mês todo domingo.
Quem chama: todo dia, a chegada dos preços (contato/jobs/chegada_dos_precos.py), no fim da rodada dela. Até 31/12/2026 ninguém chamava, e o endereço do arquivo estava errado: a resposta "não existe"
passava por mês ainda não publicado, e o programa acabava certo sem ler nada. Sem estas compras, "arroz branco tipo 1 pacote de 5 kg" virava arroz integral no Novo pedido.
Entrada: compra_item_AAAA_MM.csv.zip, no repositório de dados abertos do governo federal.
O que acontece: o tamanho do arquivo na origem é comparado com o que o banco guarda. O mês igual não é baixado. O que mudou é lido aqui e trocado inteiro no banco, numa transação.
No fim entram os nomes do dia a dia que vêm no pacote (contato/nomes_das_familias.py), quando o arquivo deles mudou.
Saída: uma linha de JSON por mês trocado, do mais novo para o mais velho. Quando o governo não tem nenhum dos meses pedidos, a rodada para com erro, porque o endereço mudou. A rodada para no primeiro erro com o código 1, e a seguinte continua dali, porque o mês que não entrou continua com o tamanho antigo."""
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
from contato import item_ja_escolhido, precos_do_portal
from contato.catalogo_federal_nuvem import pedir_ao_piloto

PRIMEIRO_MES = "2023-07"        # antes dele o Portal recebia poucas compras, e a medida do acerto foi feita com os meses daqui em diante
PAUSA_S = 3
REFEITOS = 3                    # o Portal ainda recebe compra dos meses anteriores
ITENS_POR_LEVA = 5000           # a função do banco tem 30 s, e gravar a descrição de 5 mil itens leva menos de 1 s no Mac
ITENS_POR_PERGUNTA = 15000      # a resposta da função do banco cabe em 6 MB


def meses(de: str, ate: str) -> list[str]:
    ano, mes = map(int, de.split("-"))
    lista = []
    while (atual := f"{ano:04d}-{mes:02d}") <= ate:
        lista.append(atual)
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return lista


def _abrir(mes: str, metodo: str) -> Any:
    pedido = urllib.request.Request(precos_do_portal._endereco(mes, f"compra_item_{mes.replace('-', '_')}.csv.zip"), method=metodo, headers={"User-Agent": "Mozilla/5.0 (leitura de dados abertos)"})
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


def os_nomes_do_pacote(pedir: Callable[[str, dict], Any]) -> int:
    """Leva ao banco os nomes do dia a dia que vêm no pacote (compras_por_item.gravar_os_nomes), um lote por chamada, e devolve quantas linhas entraram. Zero quando o pacote não mudou."""
    linhas = 0
    for _ in range(len(compras.LOTES_DAS_VARIEDADES) + 2):      # as famílias, as partes das variedades e a chamada que diz que acabou
        entraram = pedir("compras_por_item.nomes", {}).get("nomes", 0)
        if not entraram:
            break
        linhas += entraram
    return linhas


def rodada(pedir: Callable[[str, dict], Any], de: str | None, ate: str, parar_em: float = float("inf")) -> list[dict[str, Any]]:
    """Sem `de`, os três últimos meses, que o governo ainda refaz, e os que nunca entraram. Assim a primeira carga acontece sozinha, e o mês que faltou por qualquer motivo volta no dia seguinte.
    `parar_em`, no relógio de time.monotonic, é a hora de não começar outro mês: quem chama tem prazo, e a rodada seguinte continua dali."""
    def descricoes(chaves: list[compras.Chave]) -> dict[compras.Chave, str]:
        achadas = {}
        for i in range(0, len(chaves), ITENS_POR_PERGUNTA):
            achadas.update({(s, c): d for s, c, d in pedir("compras_por_item.descricoes", {"itens": chaves[i:i + ITENS_POR_PERGUNTA]})["itens"]})
        return achadas
    tem, contas, achou = pedir("compras_por_item.ja_lidos", {})["meses"], [], False
    todos = meses(de or PRIMEIRO_MES, ate)
    vai = todos if de else [m for m in todos if m not in tem or m in todos[-REFEITOS:]]
    for mes in reversed(vai):
        if time.monotonic() >= parar_em:
            break
        tamanho = tamanho_na_origem(mes)
        achou = achou or tamanho is not None
        time.sleep(PAUSA_S)
        if tamanho is None or tem.get(mes) == tamanho:
            continue
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "mes.zip"
            baixar(mes, arquivo)
            linhas = compras.ler_o_mes(arquivo, descricoes)
        dos_itens = [(s, c) for s, c, _, texto in linhas if texto is None]
        for i in range(0, len(dos_itens), ITENS_POR_LEVA):
            pedir("compras_por_item.itens", {"itens": dos_itens[i:i + ITENS_POR_LEVA]})
        pacote = base64.b64encode(gzip.compress(json.dumps(linhas, ensure_ascii=False).encode())).decode()
        contas.append({"mes": mes, "tamanho": tamanho, **pedir("compras_por_item.gravar", {"mes": mes, "tamanho": tamanho, "linhas": pacote})})
        print(json.dumps(contas[-1]), flush=True)
        time.sleep(PAUSA_S)
    else:
        if not achou:
            raise RuntimeError(f"o governo não tem nenhum arquivo de {vai[0]} a {vai[-1]}: o endereço mudou")
    nomes = os_nomes_do_pacote(pedir)
    if nomes:
        print(json.dumps({"nomes": nomes}), flush=True)
    if nomes or any(c["mes"] not in tem and c["mes"] not in todos[-REFEITOS:] for c in contas):      # a base estava incompleta, e o item escolhido sem ela ficaria guardado por 180 dias
        pedir("respostas_guardadas.esquecer", {"assunto": item_ja_escolhido.ASSUNTO})
    return contas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="As compras por item do Catálogo Federal")
    parser.add_argument("--funcao", required=True, help="a função do banco do sistema de compras")
    parser.add_argument("--de", help="o primeiro mês, AAAA-MM. Sem ele, os três últimos e os que nunca entraram")
    o = parser.parse_args(argv)
    rodada(pedir_ao_piloto(o.funcao), o.de, dt.date.today().strftime("%Y-%m"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
