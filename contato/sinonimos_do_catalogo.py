"""A carga dos sinônimos dos nomes do Catálogo Federal na tabela sinonimo_do_catalogo (migração 0037 do banco do piloto, 21/12/2026).

Para que serve: o servidor escreve "soro fisiológico" e o catálogo escreve "CLORETO DE SÓDIO". O encaixe do pedido
(contato/encaixe_no_catalogo.py) procura nesta tabela um jeito de escrever que esteja inteiro no pedido e busca de novo pelo nome do
catálogo. A tabela vazia não muda o encaixe.

Entrada: arquivos JSONL, uma linha por nome do catálogo: {"codigo": "...", "nome": "...", "sinonimos": ["...", "..."]}, com "tipo"
("material" ou "servico") opcional. O nome é o do agrupamento do encaixe: o PDM no material e as duas primeiras partes da descrição
no serviço.
Processamento: confere cada nome contra os nomes dos itens ativos do catálogo, sem acento e sem caixa, e descarta o nome que não
existe, o sinônimo vazio, com mais de PALAVRAS_POR_SINONIMO palavras ou de TAMANHO_DO_SINONIMO letras, e o sinônimo igual ao nome. As
linhas da mesma origem (o nome do arquivo) são trocadas numa transação só, e por isso carregar o mesmo arquivo de novo dá o mesmo
resultado.
Saída: as contagens de cada arquivo (Carga).

Uso:
    python -m contato.sinonimos_do_catalogo carregar --banco URL saida/*.jsonl
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from contato import catalogo_federal, db
from contato.encaixe_no_catalogo import _NOME, ACENTOS

PALAVRAS_POR_SINONIMO = 6
TAMANHO_DO_SINONIMO = 120
TIPOS = ("material", "servico")


@dataclass(frozen=True)
class Carga:
    arquivo: str
    linhas: int
    nomes_achados: int
    nomes_desconhecidos: int
    sinonimos_gravados: int
    sinonimos_descartados: int


class ArquivoInvalido(ValueError):
    pass


def _chave(texto: str) -> str:
    """O nome sem acento, sem caixa, sem aspas e com um espaço só entre as palavras: a forma em que os dois lados se comparam."""
    return re.sub(r"\s+", " ", texto.lower().translate(ACENTOS).replace('"', " ")).strip()


def nomes_do_catalogo(con: db.Conexao) -> dict[str, list[tuple[str, str]]]:
    """Cada nome dos itens ativos do catálogo, pela chave, com o tipo e o nome como o catálogo escreve."""
    linhas = con.execute(
        f"SELECT DISTINCT tipo, {_NOME} AS nome FROM item_do_catalogo_federal WHERE situacao = 'ativo' AND fora_do_arquivo_em IS NULL"
    ).fetchall()
    nomes: dict[str, list[tuple[str, str]]] = {}
    for linha in linhas:
        if linha["nome"]:
            nomes.setdefault(_chave(linha["nome"]), []).append((linha["tipo"], linha["nome"]))
    return nomes


def _linhas_do_arquivo(caminho: Path) -> list[dict]:
    linhas = []
    for numero, texto in enumerate(caminho.read_text(encoding="utf-8").splitlines(), start=1):
        if not texto.strip():
            continue
        try:
            linha = json.loads(texto)
        except json.JSONDecodeError as erro:
            raise ArquivoInvalido(f"{caminho.name}, linha {numero}: JSON inválido ({erro.msg})") from erro
        if not isinstance(linha, dict) or not isinstance(linha.get("nome"), str) or not isinstance(linha.get("sinonimos"), list):
            raise ArquivoInvalido(f"{caminho.name}, linha {numero}: falta nome (texto) ou sinonimos (lista)")
        linhas.append(linha)
    return linhas


def carregar(con: db.Conexao, caminho: str | Path, nomes: dict[str, list[tuple[str, str]]] | None = None) -> Carga:
    """Troca as linhas da origem do arquivo pelas do arquivo, numa transação só. Veja a descrição do módulo."""
    caminho = Path(caminho)
    linhas = _linhas_do_arquivo(caminho)
    nomes = nomes if nomes is not None else nomes_do_catalogo(con)
    gravar: set[tuple[str, str, str]] = set()
    achados = desconhecidos = descartados = 0
    for linha in linhas:
        tipo = linha.get("tipo")
        alvos = [(t, n) for t, n in nomes.get(_chave(linha["nome"]), []) if tipo not in TIPOS or t == tipo]
        if not alvos:
            desconhecidos += 1
            continue
        achados += 1
        for sinonimo in linha["sinonimos"]:
            limpo = re.sub(r"\s+", " ", sinonimo).strip() if isinstance(sinonimo, str) else ""
            if (not limpo or len(limpo) > TAMANHO_DO_SINONIMO or len(limpo.split()) > PALAVRAS_POR_SINONIMO
                    or _chave(limpo) == _chave(linha["nome"])):
                descartados += 1
                continue
            for tipo_do_nome, nome in alvos:
                gravar.add((tipo_do_nome, nome, limpo.lower()))
    with db.escrever(con):
        con.execute("DELETE FROM sinonimo_do_catalogo WHERE origem = %s", (caminho.name,))
        with con.cursor() as cur:
            cur.executemany(
                "INSERT INTO sinonimo_do_catalogo (tipo, nome, sinonimo, origem) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                [(t, n, s, caminho.name) for t, n, s in sorted(gravar)],
            )
        gravados = con.execute("SELECT count(*) AS n FROM sinonimo_do_catalogo WHERE origem = %s", (caminho.name,)).fetchone()["n"]
    return Carga(caminho.name, len(linhas), achados, desconhecidos, int(gravados), descartados)


def main(argv: list[str] | None = None) -> int:
    pai = argparse.ArgumentParser(prog="python -m contato.sinonimos_do_catalogo")
    sub = pai.add_subparsers(dest="comando", required=True)
    c = sub.add_parser("carregar", help="carrega arquivos JSONL de sinônimos")
    c.add_argument("--banco", required=True, help="a URL do banco do piloto, com a migração 0037 aplicada")
    c.add_argument("arquivos", nargs="+")
    args = pai.parse_args(argv)
    con = catalogo_federal._abrir(args.banco)
    try:
        nomes = nomes_do_catalogo(con)
        for arquivo in args.arquivos:
            print(carregar(con, arquivo, nomes))
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
