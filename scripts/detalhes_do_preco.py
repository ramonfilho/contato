"""Roda a conta dos detalhes que separam preço (contato/conta_dos_detalhes.py) e grava o que a pergunta do Novo pedido lê (01/01/2027).

    python -m scripts.detalhes_do_preco --banco postgresql://127.0.0.1:5499/COPIA_DOS_PRECOS

Entrada: um banco com preco_de_compra_concluida e item_do_catalogo_federal. Ele é só lido. São uns 10 milhões de linhas: use uma cópia, e nunca o banco do ar no horário de trabalho.
Entra também contato/dados/limpeza_das_perguntas.json: as perguntas que saem e as respostas que são a mesma.
Saída: contato/dados/detalhes_do_preco.json, um item por linha, e na tela quantos itens ganham a pergunta. Leva uns 4 minutos no Mac, com 4 processos."""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import json
import pickle
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import psycopg

from contato import busca_de_precos
from contato import conta_dos_detalhes as conta
from contato.compras_por_item import palavras
from contato.detalhe_do_preco import ARQUIVO, MUDA_O_PRECO, que_falta

PROCESSOS = 4
GRUPOS = 16           # os itens vão em grupos, para nenhum processo segurar todas as compras na memória


def _descricoes(banco: str) -> list:
    with psycopg.connect(banco) as con:
        return con.execute("SELECT pdm_nome, descricao FROM item_do_catalogo_federal WHERE tipo = 'material' AND situacao = 'ativo' AND pdm_nome <> ''").fetchall()


def _nomes(banco: str) -> dict:
    return conta.do_catalogo(_descricoes(banco))


@functools.lru_cache(maxsize=1)
def _catalogo(banco: str) -> tuple[dict, dict]:
    """Os nomes e quantos itens dizem cada valor. Cada processo lê uma vez."""
    linhas = _descricoes(banco)
    nomes = conta.do_catalogo(linhas)
    return nomes, conta.no_catalogo(linhas, nomes)


def _perguntariam(banco: str, itens: list[dict]) -> dict[str, set[str]]:
    """{nome: os rótulos que se perguntam}, dos nomes com ao menos um item ativo que não diz o detalhe na descrição. Nos outros, todo item do Catálogo já o diz, e a pergunta nunca aparece."""
    rotulos = {tuple(palavras(i["nome"])): i for i in itens}
    saida = defaultdict(set)
    for nome, descricao in _descricoes(banco):
        if (i := rotulos.get(tuple(palavras(nome)))) and (falta := que_falta(descricao, i)):
            saida[i["nome"]].add(falta["rotulo"])
    return dict(saida)


@functools.lru_cache(maxsize=None)
def _correcao(mes: dt.date, hoje: dt.date) -> float:
    return busca_de_precos.correcao(mes, hoje)["vezes"]


def ler(banco: str, de: int, ate: int, hoje: dt.date, pasta: str) -> tuple[int, int]:
    """Uma faixa de compras: as que são de um item do Catálogo e dizem algum detalhe ficam num arquivo por grupo de itens."""
    nomes, grupos, lidas, ficam = _nomes(banco), defaultdict(list), 0, 0
    ordem = {chave: k for k, chave in enumerate(sorted(nomes))}
    with psycopg.connect(banco) as con, con.cursor(name="faixa") as cur:
        cur.itersize = 20_000
        cur.execute("SELECT id, orgao_id, dia, quantidade, preco::float8, unidade, descricao FROM preco_de_compra_concluida WHERE id >= %s AND id < %s", (de, ate))
        for id_, orgao, dia, quantidade, preco, unidade, texto in cur:
            lidas += 1
            chave = conta.de_quem_e(texto, nomes)
            venda = conta.unidade_de_venda(unidade, texto) if chave else None
            ditos = conta.detalhes(texto, nomes[chave], so_com_rotulo=id_ > 0 and len(chave) == 1) if venda else {}
            if ditos:
                ficam += 1
                compra = conta.Compra(orgao, dia, quantidade or 1.0, round(preco * _correcao(dia.replace(day=1), hoje), 4), venda, id_ > 0, ditos)
                grupos[ordem[chave] % GRUPOS].append((chave, texto[:140], compra))
    for g, linhas in grupos.items():
        with (Path(pasta) / f"{g}_{de}.pkl").open("wb") as f:
            pickle.dump(linhas, f)
    return lidas, ficam


def _em_gente(detalhe: dict, nome: conta.Nome) -> dict:
    """O detalhe com os valores como a pessoa os escreve."""
    def dito(valor: object) -> str:
        return conta.por_extenso(valor, nome.valores.get(detalhe["rotulo"]))
    return {**detalhe, "valor": dito(detalhe["valor"]), "respostas": [[dito(v), q, p] for v, q, p in detalhe["respostas"]], **({"tambem": [dito(v) for v in detalhe["tambem"]]} if "tambem" in detalhe else {})}


def contar(banco: str, grupo: int, pasta: str) -> tuple[int, list[dict]]:
    """(quantos itens têm compras que bastam, o detalhe de cada um que tem)."""
    (nomes, itens), por_item = _catalogo(banco), defaultdict(list)
    for arquivo in sorted(Path(pasta).glob(f"{grupo}_*.pkl")):
        with arquivo.open("rb") as f:
            for chave, texto, compra in pickle.load(f):
                por_item[chave].append((texto, compra))
    saida, bastam = [], 0
    for chave, linhas in por_item.items():
        compras = conta.sem_repetidas(linhas)
        bastam += len(compras) >= 2 * conta.COMPRAS
        nome = nomes[chave].nome.strip('" ')
        if achado := conta.do_item(compras, conta.FORA.get(nome, frozenset()), nomes[chave], itens.get(chave, {}), conta.limpeza().get(nome)):
            segundo = achado.pop("segundo")
            saida.append({"nome": nome, **_em_gente(achado, nomes[chave]), "segundo": segundo and _em_gente(segundo, nomes[chave])})
    return bastam, saida


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--banco", required=True)
    p.add_argument("--saida", type=Path, default=ARQUIVO)
    p.add_argument("--pasta", help="onde ficam as compras já lidas. Com ela, a segunda rodada não lê o banco de novo")
    a = p.parse_args()
    hoje = dt.date.today()
    with psycopg.connect(a.banco) as con:
        faixas = [l[0] for l in con.execute("SELECT percentile_disc(array(SELECT k / 16.0 FROM generate_series(0, 16) k)) WITHIN GROUP (ORDER BY id) FROM "
                                            "(SELECT id FROM preco_de_compra_concluida TABLESAMPLE SYSTEM (1)) a").fetchall()][0]
    faixas = [-(2 ** 62), *faixas[1:-1], 2 ** 62]
    with tempfile.TemporaryDirectory() as nova, ProcessPoolExecutor(PROCESSOS) as fila:
        pasta = a.pasta or nova
        if not any(Path(pasta).glob("*.pkl")):
            Path(pasta).mkdir(parents=True, exist_ok=True)
            lidas = list(fila.map(ler, *zip(*((a.banco, de, ate, hoje, pasta) for de, ate in zip(faixas, faixas[1:], strict=False)), strict=True)))
            print(f"{sum(l for l, _ in lidas)} compras lidas, {sum(f for _, f in lidas)} com detalhe de um item do Catálogo")
        partes_lidas = list(fila.map(contar, *zip(*((a.banco, g, pasta) for g in range(GRUPOS)), strict=True)))
    itens = [i for _, parte in partes_lidas for i in parte]
    itens.sort(key=lambda i: i["nome"])
    a.saida.write_text("[\n" + ",\n".join(json.dumps(i, ensure_ascii=False) for i in itens) + "\n]\n", encoding="utf-8")
    print(f"{sum(b for b, _ in partes_lidas)} itens com compras que bastam, {len(itens)} com um detalhe que separa o preço")
    perguntam, primeiro, corte = _perguntariam(a.banco, itens), {i["nome"]: i["rotulo"] for i in itens}, MUDA_O_PRECO or 0
    ganham = Counter(g for rotulos in perguntam.values() for g in {conta.grupo(r) for r in rotulos})
    print(f"a partir de {corte:.0%}: {sum(i['diferenca'] >= corte for i in itens)} itens com o detalhe, e {len(perguntam)} com a pergunta, {sum(primeiro[n] not in r for n, r in perguntam.items())} só pelo segundo detalhe")
    print("o que se pergunta, e o item que pergunta um detalhe ou o outro, conforme o código, conta nos dois:", ", ".join(f"{g}: {q}" for g, q in ganham.most_common()))


if __name__ == "__main__":
    main()
