"""Manda ao banco os preços das compras públicas: na primeira vez todos, e depois só os novos de cada dia (27/12/2026).

Para que serve: a pesquisa de preços procura na base preco_de_compra_concluida, e este é o programa que a enche e a mantém em dia. É o mesmo programa para as duas coisas: ele lembra o
que já mandou, linha por linha, e só manda o que é novo ou mudou.
Entrada: a pasta dos pacotes do Tribunal de Contas de Minas, que o Mac já baixa todo dia, a pasta dos arquivos mensais do Portal Nacional, que o governo refaz aos domingos, e o arquivo
de memória (um SQLite com o número de cada preço e o resumo da linha).
O que acontece: lê os preços das duas fontes, tira os que já foram iguais, junta em lotes de 25 mil e manda um por vez pela operação base_de_precos.gravar. O lote só entra na memória
depois que o banco confirma. Se um lote falha, o programa para, e rodar de novo continua dali. A gravação é pela chave, então o lote repetido não duplica nada.
Saída: {"lidos", "novos", "lotes", "parou"}. Com lotes mandados, a contagem das palavras (que dá o peso de cada uma na busca) é refeita no fim.

O dia a dia na nuvem é contato/jobs/chegada_dos_precos.py, que chama este programa. À mão, sempre com o ensaio numa cópia antes:
  python -m contato.envio_dos_precos --memoria M.db --tribunal PASTA --anos 2026 --portal PASTA --meses 2026-11 2026-12 --ensaio postgresql://127.0.0.1:5499/copia
  a primeira carga: --anos 2022 2023 2024 2025 2026 --meses 2023-10 2026-12        o dia a dia: --do-dia (este ano e o anterior, e os 3 últimos meses do Portal, baixados se mudaram)
  no ar: --funcao NOME_DA_FUNCAO --perfil PERFIL no lugar de --ensaio
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sqlite3
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from contato import precos_do_portal, precos_do_tribunal, precos_no_banco
from contato.precos_do_tribunal import Preco

MESES_DO_DIA = 3            # o Portal ainda recebe resultado de compra dos meses anteriores
TAMANHO_DO_PEDIDO = 5_500_000   # bytes: a função do banco recebe até 6 MB, e o lote que passa disso vai em dois
VEZES, PAUSA_S = 3, 5.0


class EnvioParou(RuntimeError):
    """O banco recusou um lote mais de uma vez."""


def _resumo(p: Preco) -> int:
    return int.from_bytes(hashlib.blake2b(repr(tuple(p[2:])).encode(), digest_size=8).digest(), signed=True)


class Memoria:
    """O que já foi mandado: o número do preço na base e o resumo da linha dele."""

    def __init__(self, caminho: str | Path) -> None:
        self.con = sqlite3.connect(caminho)
        self.con.execute("CREATE TABLE IF NOT EXISTS mandado (id INTEGER PRIMARY KEY, resumo INTEGER NOT NULL)")
        self.con.execute("CREATE TABLE IF NOT EXISTS fonte (nome TEXT PRIMARY KEY, marca TEXT NOT NULL)")

    def novos(self, precos: Iterable[Preco]) -> Iterator[tuple[int, int, Preco]]:
        vistos: set[int] = set()
        for p in precos:
            id_, resumo = precos_no_banco.numero_da_chave(p.fonte, p.chave), _resumo(p)
            # a mesma chave duas vezes no arquivo, com linhas diferentes (99 em 111 mil no ensaio): vale a primeira. Sem isso as duas se revezavam no banco a cada dia
            if id_ in vistos:
                continue
            vistos.add(id_)
            ja = self.con.execute("SELECT resumo FROM mandado WHERE id = ?", (id_,)).fetchone()
            if ja is None or ja[0] != resumo:
                yield id_, resumo, p

    def lembrar(self, lote: Iterable[tuple[int, int, Preco]]) -> None:
        with self.con:
            self.con.execute("PRAGMA user_version = 1")       # a contagem das palavras ficou velha, e continua devida mesmo que o programa caia antes dela
            self.con.executemany("INSERT INTO mandado (id, resumo) VALUES (?, ?) ON CONFLICT (id) DO UPDATE SET resumo = excluded.resumo", ((i, r) for i, r, _ in lote))

    def marcas(self) -> dict[str, str]:
        """De cada arquivo ou pacote que já entrou inteiro, a marca de quando entrou: o tamanho dele no Portal, ou a data do pacote do Tribunal."""
        return dict(self.con.execute("SELECT nome, marca FROM fonte"))

    def marcar(self, marcas: Mapping[str, str]) -> None:
        with self.con:
            self.con.executemany("INSERT INTO fonte (nome, marca) VALUES (?, ?) ON CONFLICT (nome) DO UPDATE SET marca = excluded.marca", marcas.items())

    def falta_contar(self) -> bool:
        return self.con.execute("PRAGMA user_version").fetchone()[0] == 1

    def contou(self) -> None:
        with self.con:
            self.con.execute("PRAGMA user_version = 0")


def _mandar(pedir: Callable[[str, dict], Any], lote: list[tuple[int, int, Preco]], espera: Callable[[float], None]) -> int:
    pacote = precos_no_banco.empacotar(p for _, _, p in lote)
    if len(pacote) > TAMANHO_DO_PEDIDO and len(lote) > 1:
        meio = len(lote) // 2
        return _mandar(pedir, lote[:meio], espera) + _mandar(pedir, lote[meio:], espera)
    for vez in range(1, VEZES + 1):
        try:
            pedir("base_de_precos.gravar", {"pacote": pacote})
            return 1
        except Exception as erro:  # noqa: BLE001 - rede, tempo esgotado ou recusa: a gravação é pela chave, e repetir não duplica
            if vez == VEZES:
                raise EnvioParou(f"{type(erro).__name__}: {erro}"[:300]) from erro
            espera(PAUSA_S * vez)
    raise AssertionError("sem saida")


def enviar(pedir: Callable[[str, dict], Any], memoria: Memoria, precos: Iterable[Preco], *, tamanho: int = precos_no_banco.LOTE, no_maximo: int | None = None,
           espera: Callable[[float], None] = time.sleep, avisar: Callable[[str], None] = lambda _: None) -> dict[str, Any]:
    """Manda os preços novos em lotes. `no_maximo` para depois de tantos lotes, para a primeira carga andar em pedaços."""
    conta = {"lidos": 0, "novos": 0, "lotes": 0, "parou": None}

    def contados() -> Iterator[Preco]:
        for p in precos:
            conta["lidos"] += 1
            yield p

    def fechar(lote: list) -> bool:
        comeco = time.monotonic()
        try:
            conta["lotes"] += _mandar(pedir, lote, espera)
        except EnvioParou as erro:
            conta["parou"] = str(erro)
            return False
        memoria.lembrar(lote)
        conta["novos"] += len(lote)
        avisar(f"lote {conta['lotes']}: {len(lote)} preços em {time.monotonic() - comeco:.1f} s")
        return no_maximo is None or conta["lotes"] < no_maximo
    lote: list[tuple[int, int, Preco]] = []
    segue = True
    for novo in memoria.novos(contados()):
        lote.append(novo)
        if len(lote) >= tamanho:
            segue, lote = fechar(lote), []
            if not segue:
                break
    if segue and lote:
        fechar(lote)
    if memoria.falta_contar():
        try:
            pedir("base_de_precos.contar_palavras", {})
            memoria.contou()
        except Exception as erro:  # noqa: BLE001 - os preços já estão gravados: a contagem se refaz na próxima
            conta["parou"] = conta["parou"] or f"a contagem das palavras falhou: {type(erro).__name__}"
    return conta


def das_fontes(tribunal: Path | None, anos: Iterable[int], portal: Path | None, meses: Iterable[str]) -> Iterator[Preco]:
    if tribunal:
        cidades = json.loads((Path(__file__).parent / "dados" / "cidades_de_minas.json").read_text(encoding="utf-8"))
        for ano in anos:
            yield from precos_do_tribunal.ler(tribunal, ano, cidades)
    for mes in meses if portal else ():
        yield from precos_do_portal.ler(portal, mes)


def pela_funcao(funcao: str, perfil: str | None = None) -> Callable[[str, dict], Any]:
    """Quem fala com o banco do ar: a função dele na nuvem, que é a única porta."""
    import boto3

    from carga_mapa import compra
    cliente = boto3.Session(profile_name=perfil, region_name="us-east-1").client("lambda")

    def pedir(op: str, argumentos: dict) -> Any:
        certo, resultado = compra.pedir(cliente, funcao, {"op": op, **argumentos})
        if not certo:
            raise EnvioParou(str(resultado))
        return resultado
    return pedir


def meses_do_dia(hoje: dt.date) -> tuple[str, str]:
    n = hoje.year * 12 + hoje.month - MESES_DO_DIA
    return f"{n // 12}-{n % 12 + 1:02d}", hoje.strftime("%Y-%m")


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(description="Manda ao banco os preços das compras públicas.")
    a.add_argument("--memoria", type=Path, required=True)
    a.add_argument("--tribunal", type=Path)
    a.add_argument("--anos", type=int, nargs="*", default=[])
    a.add_argument("--portal", type=Path)
    a.add_argument("--meses", nargs=2, metavar=("DE", "ATE"))
    a.add_argument("--do-dia", action="store_true")
    a.add_argument("--no-maximo", type=int)
    onde = a.add_mutually_exclusive_group(required=True)
    onde.add_argument("--ensaio", metavar="URL_DE_UMA_COPIA")
    onde.add_argument("--funcao")
    a.add_argument("--perfil")
    o = a.parse_args(argv)
    hoje = dt.date.today()
    anos, meses = o.anos, precos_do_portal.meses(*o.meses) if o.meses else []
    if o.do_dia:
        anos = [hoje.year - 1, hoje.year]
        meses = precos_do_portal.baixar(o.portal, *meses_do_dia(hoje)) if o.portal else []
    if o.ensaio:
        from contato import db
        if not re.search(r"@?(127\.0\.0\.1|localhost)\b", o.ensaio):
            a.error("o ensaio só grava numa cópia neste computador")
        con = db.abrir(o.ensaio)

        def pedir(op: str, argumentos: dict) -> Any:
            return precos_no_banco.gravar(con, argumentos["pacote"]) if op == "base_de_precos.gravar" else precos_no_banco.contar_palavras(con)
    else:
        pedir = pela_funcao(o.funcao, o.perfil)
    conta = enviar(pedir, Memoria(o.memoria), das_fontes(o.tribunal, anos, o.portal, meses), no_maximo=o.no_maximo, avisar=lambda t: print(t, flush=True))
    print(json.dumps(conta, ensure_ascii=False))
    return 1 if conta["parou"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
