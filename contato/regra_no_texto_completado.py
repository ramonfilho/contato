"""A regra escrita aplicada ao texto inteiro de 18 decisões do Tribunal de Contas de Minas já guardadas (item 0.1.8, 23/12/2026).

Por que existe: a ementa destas 18 estava cortada quando a regra (contato/decisoes_tribunais.py) deu o rótulo, e o separador já foi
consertado. A rodada da noite só grava decisão nova, então não as corrige. A carga completa trocaria também o rótulo que o modelo forte
deu a outras decisões (contato/rotulos_das_decisoes.py), então ela não serve para isto.
Quem usa: a função da migração do banco do piloto (contato/lambdas/compras_migracao.py), a cada publicação.

Entrada: contato/dados/decisoes_com_texto_completado.jsonl, 18 linhas com a chave da decisão, a natureza, a ementa inteira e o rótulo
guardado, que a regra deu ao texto cortado. A ementa está no arquivo porque o banco não a guarda.
O que acontece:
1- a trava: o conjunto de decisões recebido tem de ser igual a DEZOITO, escrito neste código. Decisão a mais, a menos, trocada ou
   repetida recusa tudo antes da primeira gravação.
2- a regra roda sobre a ementa inteira, pelo mesmo código da carga. A que a regra não rotula (a_ler) fica "aguardando classificação",
   a forma que o classificador das decisões novas já dá à decisão sem rótulo.
3- a linha só é trocada quando os dez campos do rótulo no banco ainda são os do rótulo guardado. A que recebeu outro rótulo depois, de
   modelo ou de correção, não é tocada. Rodar de novo não muda nada. Nenhuma linha nasce ou é apagada.
Saída: quantas foram conferidas, mudaram, já estavam certas, têm outro rótulo e não estão no banco.
"""
from __future__ import annotations

import datetime as dt
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from contato import classificador_das_decisoes as classificador
from contato import db
from contato import decisoes_tribunais as dtr
from contato.decisoes_no_banco import GRUPOS
from contato.rotulos_das_decisoes import CHAVE, ROTULO

ARQUIVO = Path(__file__).parent / "dados" / "decisoes_com_texto_completado.jsonl"
CAMPOS = (*CHAVE, "natureza", "ementa", "guardado")
DEZOITO = frozenset(("TCE-MG", numero, chave) for numero, chave in (
    ("Representação 1092214", "27716-e0621020"),
    ("Representação 1119829", "27727-f600d06d"),
    ("Representação 1148555", "27729-ee7b9df9"),
    ("Denúncia 1168126", "27751-18a02410"),
    ("Denúncia 1160157", "27828-7ce9e02c"),
    ("Denúncia 1148837", "27836-232213e7"),
    ("Denúncia 1164069", "28066-301e93cd"),
    ("Denúncia 1160712", "28086-9dcb9c47"),
    ("Denúncia 1144712", "28138-cf35124f"),
    ("Denúncia 1189145", "28191-0b508a96"),
    ("Denúncia 1104854", "28247-110d8bff"),
    ("Denúncia 1182234", "28259-342c09a0"),
    ("Denúncia 1148596", "28313-1b432776"),
    ("Denúncia 1181345", "28407-7fae380c"),
    ("Denúncia 1188067", "28505-e73d1125"),
    ("Denúncia 1101564", "28557-4452f52b"),
    ("Denúncia 1210577", "28706-45d31e8a"),
    ("Denúncia 1208025", "28850-f16467d1"),
))


class ForaDaLista(ValueError):
    """O que chegou não é exatamente o conjunto das 18 decisões, ou uma linha está fora do formato."""


def _chave(x: dict[str, Any]) -> tuple[str, str, str]:
    return x["tribunal"], x["numero"], x["chave"]


def _confere(linhas: Sequence[dict[str, Any]]) -> None:
    for n, x in enumerate(linhas, 1):
        if set(x) != set(CAMPOS) or set(x["guardado"]) != set(ROTULO) or not x["ementa"].strip():
            raise ForaDaLista(f"linha {n}: campos diferentes de {', '.join(CAMPOS)}, ou ementa vazia")
    chaves = [_chave(x) for x in linhas]
    if set(chaves) != DEZOITO or len(chaves) != len(DEZOITO):
        raise ForaDaLista(f"a operação só aceita as 18 decisões da lista: sobram {sorted(set(chaves) - DEZOITO)}, "
                          f"faltam {sorted(DEZOITO - set(chaves))}, recebidas {len(chaves)}")


def carregar(caminho: Path = ARQUIVO) -> list[dict[str, Any]]:
    linhas = [json.loads(t) for t in caminho.read_text(encoding="utf-8").split("\n") if t.strip()]
    _confere(linhas)
    return linhas


def decisao_pela_regra(x: dict[str, Any]) -> dict[str, Any]:
    """A decisão que a regra da carga monta com a ementa inteira, com o grupo a_ler quando a regra não a rotula."""
    bloco = {"processo": x["numero"].split()[-1], "campos": {"Natureza": x["natureza"]}, "ementa": x["ementa"]}
    d = dtr.monta_decisao(bloco, int(x["chave"].split("-")[0]), "")
    if d is None or d["ementa"] != x["ementa"]:
        raise ForaDaLista(f"{x['numero']}: a ementa do arquivo não é a que a regra lê")
    d["grupo"] = dtr.grupo_da_decisao(d)
    if d["grupo"] not in GRUPOS:
        raise ForaDaLista(f"{x['numero']}: a regra deu o grupo '{d['grupo']}', que o banco não guarda")
    return d


def rotulo_da_regra(x: dict[str, Any]) -> dict[str, Any]:
    """O rótulo que a regra da carga dá à ementa inteira, só com os campos do rótulo."""
    d = decisao_pela_regra(x)
    if classificador.precisa_do_modelo(d):
        d = classificador.aguardando(d)
    return {c: d[c] for c in ROTULO}


def gravar(con: db.Conexao, linhas: Sequence[dict[str, Any]], hoje: dt.date | None = None) -> dict[str, int]:
    """Troca o rótulo do texto cortado pelo do texto inteiro, só nas 18, tudo numa transação só."""
    _confere(linhas)
    novos = [(x, rotulo_da_regra(x)) for x in linhas]
    dia = hoje.isoformat() if hoje else db.agora_iso()[:10]
    onde = "tribunal = %s AND numero = %s AND chave = %s"
    troca = (f"UPDATE decisao_do_tribunal SET {', '.join(f'{c} = %s' for c in ROTULO)}, carregado_em = %s "
             f"WHERE {onde} AND {' AND '.join(f'{c} = %s' for c in ROTULO)}")
    contagem = {"conferidas": len(novos), "mudadas": 0, "ja_certas": 0, "com_outro_rotulo": 0, "fora_do_banco": 0}
    with db.escrever(con):
        for x, novo in novos:
            linha = con.execute(f"SELECT {', '.join(ROTULO)} FROM decisao_do_tribunal WHERE {onde}", _chave(x)).fetchone()  # noqa: S608
            atual = None if linha is None else {c: linha[c] for c in ROTULO}
            if atual is None:
                contagem["fora_do_banco"] += 1
            elif atual == novo:
                contagem["ja_certas"] += 1
            elif atual != x["guardado"]:
                contagem["com_outro_rotulo"] += 1
            else:
                contagem["mudadas"] += con.execute(troca, (*(novo[c] for c in ROTULO), dia, *_chave(x),
                                                           *(x["guardado"][c] for c in ROTULO))).rowcount
    return contagem
