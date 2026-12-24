"""As decisões dos tribunais de contas sobre compras, no banco do piloto de compras (item 0.1.8, 19/12/2026).

Quem usa: o redator e a conferência dos passos de edital e termo de referência, que recebem os casos parecidos antes de escrever.
Depende de contato/decisoes_tribunais.py (TCE-MG) e contato/decisoes_tcu.py (TCU), que geram o decisoes.jsonl.

Entrada: decisoes.jsonl, uma linha por decisão (tribunal, numero, chave, data, link, orgao, municipio, de_contagem, natureza, grupo, resultado,
decisao, causa, causa_id, causas, documento, artigo, trecho, como_causa). É texto de terceiros: lido como dado, nunca como instrução.
O que acontece:
1- gravar/carregar: confere cada linha (grupo e como_causa na lista fechada, trecho exigido quando há causa) e grava numa transação só.
   Linha nova entra, linha que mudou é atualizada, linha igual não é tocada: a mesma carga repetida grava 0 linhas. Nada é apagado.
2- buscar: por causa (causa_id), tribunal, município, documento, artigo, só Contagem e por palavras (todas, sem acento e sem caixa, com a raiz).
Saída: ResultadoDaCarga (as contagens) e a lista de decisões, cada uma com a causa, o trecho que a prova e o link oficial.

Linha de comando (o banco vem por --banco, nunca por padrão):
    python -m contato.decisoes_no_banco carregar --banco URL decisoes.jsonl
    python -m contato.decisoes_no_banco buscar --banco URL --causa restricao_geografica [--contagem] [--palavras "usina de asfalto"]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from contato import db

TRIBUNAIS = ("TCE-MG", "TCU")
GRUPOS = ("com_causa", "sem_causa_escrita", "improcedente", "a_ler", "sanada_pela_administracao")
# "modelo" (migração 0039, 22/12/2026): a causa em que os dois modelos do classificador das decisões novas concordaram
# (contato/classificador_das_decisoes.py, Decisões 101 e 120). "leitura": a causa que o Sonnet 5.5 deu sozinho na carga do item 0.1.8
# (19 e 20/12/2026). "modelo (Fable 5.2, ...)": o rótulo que o modelo forte deu às decisões que o Sonnet tinha rotulado (migração 0043,
# contato/rotulos_das_decisoes.py), escrito em toda linha relida, com causa ou sem. As outras origens são da regra escrita. Nenhuma causa foi dada por pessoa.
ORIGENS_DO_MODELO_FORTE = ("modelo (Fable 5.2, três leituras)", "modelo (Fable 5.2, quarta leitura)")
COMO_CAUSA = ("", "regra", "regra (texto da tese)", "regra (frase confirmada sem classe)", "leitura", "modelo", *ORIGENS_DO_MODELO_FORTE)
CAMPOS_DO_ARQUIVO = ("tribunal", "numero", "chave", "data", "link", "orgao", "municipio", "de_contagem", "natureza", "grupo", "resultado",
                     "decisao", "causa", "causa_id", "causas", "documento", "artigo", "trecho", "como_causa")
_TEXTOS = ("orgao", "municipio", "natureza", "resultado", "causa", "causa_id", "documento", "artigo", "trecho")
ACENTOS = "áàâãäéèêëíìîïóòôõöúùûüçñ"
SEM_ACENTOS = "aaaaaeeeeiiiiooooouuuucn"
LIMITE_PADRAO = 20
LIMITE_MAXIMO = 100
ORIGENS_DE_MODELO = ("leitura", "modelo", *ORIGENS_DO_MODELO_FORTE)
PREFIXO_DE_TESTE = "TESTE-"        # a chave da decisão que a prova do par grava e apaga (contato/prova_do_par.py, migração 0047)
_SEM_TESTE = "left(chave, 6) <> 'TESTE-'"   # toda leitura das decisões tira as de teste
_DATA = re.compile(r"^\d{4}(-\d{2}-\d{2})?$")


class ArquivoInvalido(ValueError):
    """O arquivo das decisões não está no formato esperado."""


class BuscaInvalida(ValueError):
    """A busca pediu algo que não dá para procurar."""


@dataclass
class ResultadoDaCarga:
    arquivo: str
    lidas: int = 0
    novas: int = 0
    mudadas: int = 0
    iguais: int = 0
    por_grupo: dict[str, int] = field(default_factory=dict)

    def __str__(self) -> str:
        grupos = ", ".join(f"{k} {v}" for k, v in sorted(self.por_grupo.items()))
        return f"{self.arquivo}: {self.lidas} linhas lidas, {self.novas} novas, {self.mudadas} mudadas, {self.iguais} iguais ({grupos})"


def conferir_linha(linha: Any, rotulo: str) -> dict:
    """Confere uma linha e devolve só os campos dela. Fora do formato, ArquivoInvalido com o rótulo da linha."""
    if not isinstance(linha, dict) or not set(CAMPOS_DO_ARQUIVO) <= set(linha):
        raise ArquivoInvalido(f"{rotulo}: faltam campos entre {', '.join(CAMPOS_DO_ARQUIVO)}")
    if linha["tribunal"] not in TRIBUNAIS:
        raise ArquivoInvalido(f"{rotulo}: tribunal '{linha['tribunal']}' não é TCE-MG nem TCU")
    for campo in ("numero", "chave", "link", "decisao"):
        if not (isinstance(linha[campo], str) and linha[campo].strip()):
            raise ArquivoInvalido(f"{rotulo}: {campo} tem de ser texto não vazio")
    if not (isinstance(linha["data"], str) and _DATA.match(linha["data"])):
        raise ArquivoInvalido(f"{rotulo}: data tem de ser AAAA-MM-DD (ou só AAAA, quando a fonte traz só o ano)")
    for campo in _TEXTOS:
        if not isinstance(linha[campo], str):
            raise ArquivoInvalido(f"{rotulo}: {campo} tem de ser texto")
    if not isinstance(linha["de_contagem"], bool):
        raise ArquivoInvalido(f"{rotulo}: de_contagem tem de ser verdadeiro ou falso")
    if linha["grupo"] not in GRUPOS:
        raise ArquivoInvalido(f"{rotulo}: grupo '{linha['grupo']}' desconhecido")
    if linha["como_causa"] not in COMO_CAUSA:
        raise ArquivoInvalido(f"{rotulo}: como_causa '{linha['como_causa']}' desconhecido")
    if not (isinstance(linha["causas"], list) and all(isinstance(x, str) for x in linha["causas"])):
        raise ArquivoInvalido(f"{rotulo}: causas tem de ser uma lista de textos")
    if linha["grupo"] == "com_causa" and not (linha["causa"].strip() and linha["trecho"].strip() and linha["como_causa"]):
        raise ArquivoInvalido(f"{rotulo}: decisão com causa precisa de causa, trecho e como_causa")
    return {c: linha[c] for c in CAMPOS_DO_ARQUIVO}


def ler_arquivo(caminho: str | Path) -> list[dict]:
    linhas: list[dict] = []
    with open(caminho, encoding="utf-8") as arquivo:
        for numero, bruto in enumerate(arquivo, 1):
            if not bruto.strip():
                continue
            try:
                linha = json.loads(bruto)
            except ValueError:
                raise ArquivoInvalido(f"linha {numero}: não é JSON") from None
            linhas.append(conferir_linha(linha, f"linha {numero}"))
    if not linhas:
        raise ArquivoInvalido("o arquivo não tem linha nenhuma")
    return linhas


_UPSERT = (
    "INSERT INTO decisao_do_tribunal (tribunal, numero, chave, data, link, orgao, municipio, de_contagem, natureza, grupo, resultado, "
    "decisao, causa, causa_id, causas, documento, artigo, trecho, como_causa, carregado_em) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
    "ON CONFLICT (tribunal, numero, chave) DO UPDATE SET data = EXCLUDED.data, link = EXCLUDED.link, orgao = EXCLUDED.orgao, "
    "municipio = EXCLUDED.municipio, de_contagem = EXCLUDED.de_contagem, natureza = EXCLUDED.natureza, grupo = EXCLUDED.grupo, "
    "resultado = EXCLUDED.resultado, decisao = EXCLUDED.decisao, causa = EXCLUDED.causa, causa_id = EXCLUDED.causa_id, "
    "causas = EXCLUDED.causas, documento = EXCLUDED.documento, artigo = EXCLUDED.artigo, trecho = EXCLUDED.trecho, "
    "como_causa = EXCLUDED.como_causa, carregado_em = EXCLUDED.carregado_em "
    "WHERE (decisao_do_tribunal.data, decisao_do_tribunal.link, decisao_do_tribunal.orgao, decisao_do_tribunal.municipio, "
    "decisao_do_tribunal.de_contagem, decisao_do_tribunal.natureza, decisao_do_tribunal.grupo, decisao_do_tribunal.resultado, "
    "decisao_do_tribunal.decisao, decisao_do_tribunal.causa, decisao_do_tribunal.causa_id, decisao_do_tribunal.causas, "
    "decisao_do_tribunal.documento, decisao_do_tribunal.artigo, decisao_do_tribunal.trecho, decisao_do_tribunal.como_causa) "
    "IS DISTINCT FROM (EXCLUDED.data, EXCLUDED.link, EXCLUDED.orgao, EXCLUDED.municipio, EXCLUDED.de_contagem, EXCLUDED.natureza, "
    "EXCLUDED.grupo, EXCLUDED.resultado, EXCLUDED.decisao, EXCLUDED.causa, EXCLUDED.causa_id, EXCLUDED.causas, EXCLUDED.documento, "
    "EXCLUDED.artigo, EXCLUDED.trecho, EXCLUDED.como_causa) RETURNING (xmax = 0) AS nova"
)


def gravar(con: db.Conexao, linhas: list[dict], hoje: dt.date | None = None, rotulo: str = "lote") -> ResultadoDaCarga:
    """Grava as linhas (já conferidas) numa transação só. Repetir não duplica nem muda nada."""
    dia = hoje.isoformat() if hoje else db.agora_iso()[:10]
    resultado = ResultadoDaCarga(arquivo=rotulo, lidas=len(linhas), por_grupo=dict(Counter(x["grupo"] for x in linhas)))
    with db.escrever(con):
        for x in linhas:
            cursor = con.execute(_UPSERT, (x["tribunal"], x["numero"], x["chave"], x["data"], x["link"], x["orgao"], x["municipio"],
                                           x["de_contagem"], x["natureza"], x["grupo"], x["resultado"], x["decisao"], x["causa"],
                                           x["causa_id"], x["causas"], x["documento"], x["artigo"], x["trecho"], x["como_causa"], dia))
            achada = cursor.fetchone()
            if achada is None:
                resultado.iguais += 1
            elif achada["nova"]:
                resultado.novas += 1
            else:
                resultado.mudadas += 1
    return resultado


def carregar(con: db.Conexao, caminho: str | Path, hoje: dt.date | None = None) -> ResultadoDaCarga:
    return gravar(con, ler_arquivo(caminho), hoje, Path(caminho).name)


_COLUNAS = ("tribunal", "numero", "data", "link", "orgao", "municipio", "de_contagem", "natureza", "grupo", "resultado", "decisao",
            "causa", "causa_id", "causas", "documento", "artigo", "trecho", "como_causa")


def buscar(con: db.Conexao, *, causa: str | None = None, tribunal: str | None = None, municipio: str | None = None,
           documento: str | None = None, artigo: str | None = None, so_contagem: bool = False, palavras: str | None = None,
           so_rotuladas_por_modelo: bool = False, limite: int = LIMITE_PADRAO) -> list[dict]:
    """As decisões que casam com todos os filtros dados (causa_id, tribunal, município, documento, artigo, só Contagem, palavras, só com o rótulo dado por modelo)."""
    if not (causa or tribunal or municipio or documento or artigo or so_contagem or palavras or so_rotuladas_por_modelo):
        raise BuscaInvalida("dê pelo menos um filtro: causa, tribunal, município, documento, artigo, contagem ou palavras")
    if not isinstance(limite, int) or isinstance(limite, bool) or not 1 <= limite <= LIMITE_MAXIMO:
        raise BuscaInvalida(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO}")
    if tribunal and tribunal not in TRIBUNAIS:
        raise BuscaInvalida(f"tribunal tem de ser um destes: {', '.join(TRIBUNAIS)}")
    onde: list[str] = [_SEM_TESTE]
    valores: list[Any] = []
    if causa:
        onde.append("(causa_id = %s OR %s = ANY(causas))")
        valores += [causa, causa]
    if tribunal:
        onde.append("tribunal = %s")
        valores.append(tribunal)
    for campo, valor in (("municipio", municipio), ("documento", documento), ("artigo", artigo)):
        if valor:
            limpo = re.sub(r"[%_\\]", "", valor.lower()).translate(str.maketrans(ACENTOS, SEM_ACENTOS)).strip()
            if not re.search(r"\w", limpo):
                raise BuscaInvalida(f"{campo} da busca está vazio")
            onde.append(f"translate(lower({campo}), '{ACENTOS}', '{SEM_ACENTOS}') LIKE %s")
            valores.append("%" + limpo + "%")
    if so_contagem:
        onde.append("de_contagem")
    if so_rotuladas_por_modelo:
        onde.append("como_causa = ANY(%s)")
        valores.append(list(ORIGENS_DE_MODELO))
    rank = "0"
    valores_do_rank: list[Any] = []
    if palavras:
        if not re.search(r"\w", palavras):
            raise BuscaInvalida("as palavras da busca estão vazias")
        consulta = f"plainto_tsquery('portuguese'::regconfig, translate(lower(%s), '{ACENTOS}', '{SEM_ACENTOS}'))"
        onde.append(f"busca @@ {consulta}")
        valores.append(palavras)
        rank = f"ts_rank(busca, {consulta})"
        valores_do_rank.append(palavras)
    sql = (f"SELECT {', '.join(_COLUNAS)}, {rank} AS pontos FROM decisao_do_tribunal WHERE {' AND '.join(onde)} "
           "ORDER BY pontos DESC, de_contagem DESC, data DESC, tribunal, numero LIMIT %s")
    achadas = con.execute(sql, (*valores_do_rank, *valores, limite)).fetchall()
    return [{c: linha[c] for c in _COLUNAS} for linha in achadas]


_COLUNAS_DAS_CHAVES = ("tribunal", "numero", "chave", "data", "decisao", "resultado")


def chaves(con: db.Conexao) -> list[dict]:
    """Só leitura: a chave de cada decisão gravada (tribunal, numero, chave), com a data, a decisão e o resultado. É o que a atualização
    das decisões no leitor da noite (contato/atualizacao_da_noite.py) precisa para saber o que já está guardado, sem o texto inteiro."""
    linhas = con.execute(f"SELECT {', '.join(_COLUNAS_DAS_CHAVES)} FROM decisao_do_tribunal WHERE {_SEM_TESTE} "
                         "ORDER BY tribunal, numero, chave").fetchall()
    return [{c: x[c] for c in _COLUNAS_DAS_CHAVES} for x in linhas]


def ler_de_teste(con: db.Conexao) -> list[dict]:
    """Só leitura: as decisões gravadas pela prova do par (chave TESTE-), com todos os campos. Nenhuma outra leitura as devolve."""
    linhas = con.execute(f"SELECT {', '.join(CAMPOS_DO_ARQUIVO)} FROM decisao_do_tribunal WHERE left(chave, 6) = 'TESTE-' ORDER BY chave").fetchall()
    return [{c: x[c] for c in CAMPOS_DO_ARQUIVO} for x in linhas]


def apagar_de_teste(con: db.Conexao) -> list[str]:
    """Apaga só as decisões com chave TESTE-, pela função apagar_decisao_de_teste (migração 0047), e devolve as chaves apagadas."""
    return con.execute("SELECT apagar_decisao_de_teste() AS apagadas").fetchone()["apagadas"]


def estado(con: db.Conexao) -> dict:
    """Contagem do que está gravado, só leitura. Por tribunal: total, linhas por grupo, com causa dada por modelo (ORIGENS_DE_MODELO) e por
    regra (as outras origens), sem classe porque os dois modelos discordaram, aguardando classificação, as de Contagem (total e por grupo) e o dia da última carga que mudou alguma linha (carregado_em, AAAA-MM-DD)."""
    linhas = con.execute(
        "SELECT tribunal, grupo, (como_causa = ANY(%s)) AS por_modelo, (grupo = 'a_ler' AND resultado LIKE 'sem classe:%%') AS sem_classe, "
        "de_contagem, count(*) AS n, max(carregado_em) AS ultima "
        f"FROM decisao_do_tribunal WHERE {_SEM_TESTE} GROUP BY tribunal, grupo, por_modelo, sem_classe, de_contagem", (list(ORIGENS_DE_MODELO),)).fetchall()
    por_tribunal: dict[str, dict] = {}
    for x in linhas:
        t = por_tribunal.setdefault(x["tribunal"], {"total": 0, "por_grupo": {}, "com_causa_por_modelo": 0, "com_causa_por_regra": 0,
                                                    "sem_classe": 0, "aguardando": 0,
                                                    "de_contagem": {"total": 0, "por_grupo": {}}, "ultima_gravacao": ""})
        n = x["n"]
        t["total"] += n
        t["por_grupo"][x["grupo"]] = t["por_grupo"].get(x["grupo"], 0) + n
        if x["grupo"] == "com_causa":
            t["com_causa_por_modelo" if x["por_modelo"] else "com_causa_por_regra"] += n
        if x["grupo"] == "a_ler":
            t["sem_classe" if x["sem_classe"] else "aguardando"] += n
        if x["de_contagem"]:
            t["de_contagem"]["total"] += n
            t["de_contagem"]["por_grupo"][x["grupo"]] = t["de_contagem"]["por_grupo"].get(x["grupo"], 0) + n
        t["ultima_gravacao"] = max(t["ultima_gravacao"], x["ultima"])
    todas = {"total": sum(t["total"] for t in por_tribunal.values()),
             "ultima_gravacao": max((t["ultima_gravacao"] for t in por_tribunal.values()), default="")}
    return {"total": todas["total"], "ultima_gravacao": todas["ultima_gravacao"], "por_tribunal": dict(sorted(por_tribunal.items()))}


def _abrir(url: str) -> db.Conexao:
    pasta = db.PASTA_MIGRACOES.parent / "migracoes_compras"
    return db.conectar("compras", url, migrar_ao_abrir=False, pasta_migracoes=pasta)


def main(argv: list[str] | None = None) -> int:
    pai = argparse.ArgumentParser(prog="python -m contato.decisoes_no_banco")
    sub = pai.add_subparsers(dest="comando", required=True)
    c = sub.add_parser("carregar", help="carrega o decisoes.jsonl")
    c.add_argument("--banco", required=True, help="a URL do banco do piloto, com a migração decisao_do_tribunal aplicada")
    c.add_argument("arquivo")
    b = sub.add_parser("buscar", help="busca por causa, tribunal, município, documento, artigo e palavras")
    b.add_argument("--banco", required=True)
    b.add_argument("--causa")
    b.add_argument("--tribunal")
    b.add_argument("--municipio")
    b.add_argument("--documento")
    b.add_argument("--artigo")
    b.add_argument("--contagem", action="store_true", help="só as decisões em que Contagem aparece")
    b.add_argument("--palavras")
    b.add_argument("--limite", type=int, default=LIMITE_PADRAO)
    args = pai.parse_args(argv)
    con = _abrir(args.banco)
    try:
        if args.comando == "carregar":
            print(carregar(con, args.arquivo))
        else:
            for d in buscar(con, causa=args.causa, tribunal=args.tribunal, municipio=args.municipio, documento=args.documento,
                            artigo=args.artigo, so_contagem=args.contagem, palavras=args.palavras, limite=args.limite):
                print(f"{d['tribunal']} {d['numero']} ({d['data']}) [{d['grupo']}] {d['municipio']}\n{d['decisao']}\nCausa: {d['causa']}\n"
                      f"Trecho: {d['trecho']}\n{d['link']}\n")
    except (ArquivoInvalido, BuscaInvalida) as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 2
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
