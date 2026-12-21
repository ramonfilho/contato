"""Mede o encaixe do texto livre no Catálogo Federal contra o gabarito e regrava o recorte do catálogo que o teste usa (20/12/2026).

Entrada: um banco Postgres com o catálogo federal inteiro carregado (os uns 350 mil itens) e as migrações do piloto de compras.
Processamento: roda contato.encaixe_no_catalogo.encaixar em cada texto de tests/encaixe_gabarito_apoio.GABARITO, confere o item e as quatro
alternativas contra o padrão do caso e mede o tempo de cada encaixe. Com --recorte, guarda todas as linhas do catálogo que as consultas do
encaixe devolveram, e o teste tests/test_encaixe_gabarito.py carrega só essas linhas.
Saída: uma linha por caso (certo no item, certo nas alternativas ou errado, com o item e as alternativas), os totais e o tempo.

O recorte basta para o teste dar o mesmo resultado do catálogo inteiro porque a ordem do encaixe só usa a própria linha (as palavras que ela
cobre, o nome do item e a nota do Postgres, que não pesa a raridade da palavra): toda linha que fica fora do recorte ficou atrás, no catálogo
inteiro, das linhas que entraram.

Uso, de dentro do repositório:
    PYTHONPATH=. python analises/gabarito_do_encaixe_no_catalogo.py postgresql://127.0.0.1:5499/catalogo [--recorte] [--detalhe]
"""
from __future__ import annotations

import argparse
import gzip
import json
import statistics
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from contato import db, encaixe_no_catalogo  # noqa: E402
from tests.encaixe_gabarito_apoio import GABARITO, LISTA_SEPARADA, confere  # noqa: E402

RECORTE = RAIZ / "tests" / "fixtures" / "catalogo_federal_recorte_do_gabarito.jsonl.gz"
COLUNAS = ("tipo", "codigo", "descricao", "grupo_codigo", "grupo_nome", "classe_codigo", "classe_nome", "pdm_codigo", "pdm_nome", "situacao",
           "incluido_em")


class _Cursor:
    def __init__(self, cursor, vistas: set):
        self._cursor, self._vistas = cursor, vistas

    def _anota(self, linhas):
        for linha in linhas:
            try:
                self._vistas.add((linha["tipo"], int(linha["codigo"])))
            except (KeyError, TypeError, ValueError, IndexError):
                pass
        return linhas

    def fetchall(self):
        return self._anota(self._cursor.fetchall())

    def fetchone(self):
        linha = self._cursor.fetchone()
        return self._anota([linha])[0] if linha is not None else None

    def __getattr__(self, nome):
        return getattr(self._cursor, nome)


class Gravador:
    """A conexão que anota cada linha do catálogo devolvida pelas consultas (tipo e código), para montar o recorte."""

    def __init__(self, con):
        self._con, self.vistas = con, set()

    def execute(self, *args, **kwargs):
        return _Cursor(self._con.execute(*args, **kwargs), self.vistas)

    def __getattr__(self, nome):
        return getattr(self._con, nome)


def _resumo(item: dict | None) -> str:
    return "-" if item is None else f"{item['tipo'][:4]} {item['codigo']} {item['descricao'][:70]}"


def medir(con, casos: list, detalhe: bool, mostrar: bool = True) -> tuple[int, int, list[float]]:
    """Acertos no item ou nas alternativas, acertos no item e o tempo de cada encaixe. Sem `mostrar`, só os totais (a lista separada)."""
    certos = certos_no_item = 0
    tempos: list[float] = []
    for texto, tipo, padrao in casos:
        t0 = time.perf_counter()
        encaixe = encaixe_no_catalogo.encaixar(con, texto)
        tempos.append((time.perf_counter() - t0) * 1000)
        certo, no_item = confere(encaixe, tipo, padrao)
        certos += certo
        certos_no_item += no_item
        if not mostrar:
            continue
        selo = "ITEM" if no_item else ("ALT " if certo else "ERRO")
        print(f"{selo} {tempos[-1]:6.1f} ms  {texto!r:52} -> {_resumo(encaixe['item'])}")
        if detalhe or not no_item:
            for alternativa in encaixe["alternativas"]:
                print(f"{'':66}alt {_resumo(alternativa)}")
    return certos, certos_no_item, tempos


def gravar_recorte(con, vistas: set) -> int:
    chaves = sorted(vistas)
    linhas = con.execute(
        f"SELECT {', '.join(COLUNAS)} FROM item_do_catalogo_federal "
        "WHERE (tipo, codigo) IN (SELECT * FROM unnest(%s::text[], %s::int[])) AND situacao = 'ativo' AND fora_do_arquivo_em IS NULL "
        "ORDER BY tipo, codigo",
        ([t for t, _ in chaves], [c for _, c in chaves]),
    ).fetchall()
    with gzip.open(RECORTE, "wt", encoding="utf-8", compresslevel=9) as saida:
        for linha in linhas:
            saida.write(json.dumps(dict(zip(COLUNAS, tuple(linha))), ensure_ascii=False) + "\n")
    return len(linhas)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("banco", help="URL do Postgres com o catálogo federal inteiro")
    parser.add_argument("--recorte", action="store_true", help=f"regrava {RECORTE.relative_to(RAIZ)}")
    parser.add_argument("--detalhe", action="store_true", help="mostra as alternativas também nos casos certos no item")
    parser.add_argument("--mostra-separada", action="store_true", help="mostra caso a caso a lista separada (só depois do ajuste)")
    args = parser.parse_args()
    con = db.abrir(args.banco)
    total = con.execute("SELECT count(*) AS n FROM item_do_catalogo_federal").fetchone()["n"]
    gravador = Gravador(con)
    certos, no_item, tempos = medir(gravador, GABARITO, args.detalhe)
    certos_s, no_item_s, tempos_s = medir(gravador, LISTA_SEPARADA, args.detalhe, args.mostra_separada)
    print(f"\n{len(GABARITO)} casos, catálogo com {total} itens")
    print(f"certos no item ou nas alternativas: {certos} de {len(GABARITO)}")
    print(f"certos já no item encaixado: {no_item} de {len(GABARITO)}")
    print(f"lista separada ({len(LISTA_SEPARADA)} casos): {certos_s} no item ou nas alternativas, {no_item_s} já no item encaixado")
    tempos += tempos_s
    print(f"tempo por encaixe: mediana {statistics.median(tempos):.1f} ms, máximo {max(tempos):.1f} ms")
    if args.recorte:
        print(f"recorte gravado: {gravar_recorte(con, gravador.vistas)} linhas em {RECORTE.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
