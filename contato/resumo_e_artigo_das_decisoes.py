"""O resumo e o artigo consertados nas decisões do Tribunal de Contas de Minas já guardadas (item 0.1.8, 23/12/2026).

Por que existe: a regra escrita (contato/decisoes_tribunais.py) tinha dois defeitos. Ela punha "multa" no resumo da decisão sempre que a
palavra aparecia na ementa, mesmo sem multa aplicada (afastada, só ameaçada, prescrita ou com o agente falecido), e não reconhecia o artigo escrito por extenso ("artigo 67 da Lei n. 14.133/2021"). O código já foi
consertado, mas a rodada da noite só grava decisão nova, e a carga completa trocaria também os rótulos do modelo forte.
Quem usa: a função da migração do banco do piloto (contato/lambdas/compras_migracao.py), a cada publicação.

Entrada: contato/dados/resumo_e_artigo_das_decisoes.jsonl, com a chave da decisão, os dez campos do rótulo guardado e, em "novo", só o
resumo (campo decisao), o artigo ou os dois. O arquivo saiu da regra antiga e da nova rodadas nas ementas da carga de 20/12/2026, porque o
banco não guarda a ementa.
O que acontece:
1- a trava: o arquivo só pode mudar os dois campos. Decisão rotulada por modelo só entra se for uma das 5 escritas neste código
   (RESUMOS_DO_MODELO), só no resumo, e com os outros nove campos iguais aos do arquivo dos rótulos do modelo forte. Fora disso, recusa tudo
   antes da primeira gravação.
2- a linha só é trocada quando os dez campos do rótulo no banco ainda são os do rótulo guardado. A que recebeu outro rótulo depois não é
   tocada. Rodar de novo não muda nada. Nenhuma linha nasce ou é apagada, e o grupo e a causa não mudam.
Saída: quantas foram conferidas, mudaram, já estavam certas, têm outro rótulo e não estão no banco.
"""
from __future__ import annotations

import datetime as dt
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from contato import db, rotulos_das_decisoes
from contato.decisoes_no_banco import ORIGENS_DE_MODELO
from contato.rotulos_das_decisoes import CHAVE, ROTULO

ARQUIVO = Path(__file__).parent / "dados" / "resumo_e_artigo_das_decisoes.jsonl"
CAMPOS_TROCADOS = {"decisao", "artigo"}
# O resumo destas veio da regra escrita, e não da leitura do modelo. Ele dizia "multa", e a ementa a afasta. O rótulo provado não muda.
RESUMOS_DO_MODELO = frozenset(("TCE-MG", numero, chave) for numero, chave in (
    ("Representação 1119870", "27634-18ffa4b4"),
    ("Tomada De Contas Especial 1120136", "27953-067151a3"),
    ("Denúncia 1120145", "28008-255c3cfd"),
    ("Denúncia 1114474", "28090-25833cff"),
    ("Representação 1098389", "28110-8d14cee2"),
))


class ForaDaTrava(ValueError):
    """O arquivo tenta mudar outro campo, uma decisão rotulada por modelo, ou está fora do formato."""


def _chave(x: dict[str, Any]) -> tuple[str, str, str]:
    return x["tribunal"], x["numero"], x["chave"]


def _confere(linhas: Sequence[dict[str, Any]]) -> None:
    do_modelo = {_chave(x): {c: x[c] for c in ROTULO} for x in rotulos_das_decisoes.carregar()}
    for n, x in enumerate(linhas, 1):
        if set(x) != {*CHAVE, "guardado", "novo"} or set(x["guardado"]) != set(ROTULO):
            raise ForaDaTrava(f"linha {n}: campos fora do formato")
        if not x["novo"] or not set(x["novo"]) <= CAMPOS_TROCADOS or any(x["guardado"][c] == v for c, v in x["novo"].items()):
            raise ForaDaTrava(f"linha {n}: só o resumo e o artigo podem mudar, e cada um para um valor diferente")
        if _chave(x) in RESUMOS_DO_MODELO:
            if set(x["novo"]) != {"decisao"} or {**x["guardado"], **x["novo"]} != do_modelo.get(_chave(x)):
                raise ForaDaTrava(f"linha {n}: em {x['numero']} só o resumo pode mudar, para o do arquivo dos rótulos")
        elif x["guardado"]["como_causa"] in ORIGENS_DE_MODELO or _chave(x) in do_modelo:
            raise ForaDaTrava(f"linha {n}: o rótulo de {x['numero']} é de modelo")
    if len({_chave(x) for x in linhas}) != len(linhas):
        raise ForaDaTrava("decisão repetida no arquivo")


def carregar(caminho: Path = ARQUIVO) -> list[dict[str, Any]]:
    linhas = [json.loads(t) for t in caminho.read_text(encoding="utf-8").split("\n") if t.strip()]
    _confere(linhas)
    return linhas


def gravar(con: db.Conexao, linhas: Sequence[dict[str, Any]], hoje: dt.date | None = None) -> dict[str, int]:
    """Troca o resumo e o artigo das decisões do arquivo, tudo numa transação só."""
    _confere(linhas)
    dia = hoje.isoformat() if hoje else db.agora_iso()[:10]
    contagem = {"conferidas": len(linhas), "mudadas": 0, "ja_certas": 0, "com_outro_rotulo": 0, "fora_do_banco": 0}
    onde = "tribunal = %s AND numero = %s AND chave = %s"
    with db.escrever(con):
        for x in linhas:
            linha = con.execute(f"SELECT {', '.join(ROTULO)} FROM decisao_do_tribunal WHERE {onde} FOR UPDATE", _chave(x)).fetchone()  # noqa: S608
            atual = None if linha is None else {c: linha[c] for c in ROTULO}
            novo = {**x["guardado"], **x["novo"]}
            if atual is None:
                contagem["fora_do_banco"] += 1
            elif atual == novo:
                contagem["ja_certas"] += 1
            elif atual != x["guardado"]:
                contagem["com_outro_rotulo"] += 1
            else:
                contagem["mudadas"] += con.execute(
                    f"UPDATE decisao_do_tribunal SET decisao = %s, artigo = %s, carregado_em = %s WHERE {onde}",  # noqa: S608
                    (novo["decisao"], novo["artigo"], dia, *_chave(x))).rowcount
    return contagem
