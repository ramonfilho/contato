"""As empresas que receberam o pedido de preço de cada item, e quem não respondeu (27/12/2026).

Entrada: o que a pessoa anota na tela dos preços, a empresa e o dia em que o pedido foi mandado.
Processamento: a anotação vira linha nova em consulta_a_empresa, e nada é apagado. A empresa respondeu quando existe uma cotação dela no mesmo item (contato/pesquisa_de_precos.py),
e desfazer a cotação faz ela voltar a não ter respondido.
Saída: a pesquisa de preços inteira, com as empresas consultadas em cada item. O decreto municipal 826/2023 (art. 5º, § 2º, IV) pede essa relação no processo.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence
from typing import Any

from contato import acesso_do_piloto, db, pesquisa_de_precos
from contato.pesquisa_de_precos import PesquisaInvalida, chave_da_empresa
from contato.porta_do_cpf import texto_sem_cpf as sem_cpf

LISTAS_DO_ITEM = ("precos", "cotacoes", "quem_vendeu", "consultadas", "mudancas")      # o que só aparece com o item aberto


def _a_mesma(e: dict, empresa: str, cnpj: str | None = None) -> bool:
    return chave_da_empresa(e["empresa"]) == chave_da_empresa(empresa) or bool(cnpj and e["cnpj"] == cnpj)


def _do_item(linhas: Sequence[dict], cotacoes: Sequence[dict]) -> list[dict[str, Any]]:
    respostas = {chave_da_empresa(c["empresa"]): c for c in sorted(cotacoes, key=lambda c: (c["dia"], c["id"]))}      # a proposta mais nova é a que vale
    vivas: dict[int, dict[str, Any]] = {}
    for l in linhas:
        if l["acao"] == "consultou":
            vivas[l["id"]] = {"id": l["id"], "empresa": l["empresa"], "cnpj": l["cnpj"], "pedido_em": l["dia"].isoformat(),
                              "respondeu_em": respostas.get(chave_da_empresa(l["empresa"]), {}).get("dia")}
        else:
            vivas.pop(l["consulta_id"], None)
    ja = {chave_da_empresa(e["empresa"]) for e in vivas.values()}
    # quem mandou o preço sem ter sido anotado antes também foi consultado: entra na relação, sem o dia do pedido
    return list(vivas.values()) + [{"id": None, "empresa": c["empresa"], "cnpj": None, "pedido_em": None, "respondeu_em": c["dia"]} for k, c in respostas.items() if k not in ja]


def um_item(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int) -> dict[str, Any] | None:
    """O item que a pessoa acabou de abrir, com as listas de dentro dele, sem ler os preços dos outros. O item que mudou e ainda não foi pesquisado passa pela leitura inteira, que pesquisa."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        itens = [i for i in pesquisa_de_precos._itens(v, processo_id) if i["id"] == item_id]
        if not itens:
            return None
        item = pesquisa_de_precos._montar(v, processo_id, itens)[0]
        linhas = [dict(l) for l in v.execute("SELECT id, acao, empresa, cnpj, dia, consulta_id FROM consulta_a_empresa WHERE processo_id = %s AND item_id = %s ORDER BY id", (processo_id, item_id)).fetchall()]
    if item["falta"] == "sem_pesquisa":
        return next(i for i in pesquisa(con, usuario_id, processo_id, item_id)["itens"] if i["item_id"] == item_id)
    return {**item, "consultadas": _do_item(linhas, item["cotacoes"])}


def pesquisa(con: db.Conexao, usuario_id: int, processo_id: int, so_item: int | None = None, procura: bool = True) -> dict[str, Any] | None:
    """A pesquisa de preços como pesquisa_de_precos.ler devolve, com `consultadas` em cada item: [{id, empresa, cnpj, pedido_em, respondeu_em}].
    Com `so_item`, só esse item vem com as listas de dentro dele, e com 0 é o primeiro que falta resolver. Os outros vêm só com o que a lista da página mostra, porque
    50 itens com 60 preços cada um passam de 3 MB. Com `procura` falso, o item que ninguém pesquisou continua sem preço."""
    inteira = pesquisa_de_precos.ler(con, usuario_id, processo_id, procura)
    if inteira is None or inteira.get("sem_vez"):      # sem vaga para pesquisar (contato/vez_da_busca.py)
        return inteira
    por_item: dict[int, list[dict]] = {}
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        for l in v.execute("SELECT id, item_id, acao, empresa, cnpj, dia, consulta_id FROM consulta_a_empresa WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall():
            por_item.setdefault(l["item_id"], []).append(dict(l))
    for item in inteira["itens"]:
        item["consultadas"] = _do_item(por_item.get(item["item_id"], ()), item["cotacoes"])
    if so_item is not None:
        aberto = so_item or next((i["item_id"] for i in inteira["itens"] if i["falta"]), None)
        inteira["itens"] = [i if i["item_id"] == aberto else {k: v for k, v in i.items() if k not in LISTAS_DO_ITEM} for i in inteira["itens"]]
    return inteira


def anotar(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int, acao: str, empresa: str | None = None, cnpj: str | None = None, dia: str | None = None,
           consulta_id: int | None = None) -> dict[str, Any]:
    """Anota a empresa que recebeu o pedido, ou desfaz a anotação. A mesma empresa anotada duas vezes no mesmo item fica uma vez só."""
    quando = None
    if acao == "consultou":
        empresa, cnpj = sem_cpf((empresa or "").strip())[:160], re.sub(r"[^0-9A-Z]", "", (cnpj or "").upper()).removeprefix("CNPJ") or None
        if len(empresa) < 2:
            raise PesquisaInvalida("Escreva o nome da empresa.")
        if cnpj and not re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", cnpj):
            raise PesquisaInvalida("O CNPJ tem 14 números, ou 12 letras e números e mais 2 números. Confira o que foi escrito.")
        try:
            quando = dt.date.fromisoformat(str(dia))
        except ValueError as erro:
            raise PesquisaInvalida("Escreva o dia em que o pedido foi mandado.") from erro
        if quando > dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date():
            raise PesquisaInvalida("O dia do pedido não pode ser depois de hoje.")
        consulta_id = None
    elif acao == "desfez" and consulta_id:
        empresa = cnpj = None
    else:
        raise PesquisaInvalida("Ação que a lista das empresas não conhece.")
    with pesquisa_de_precos.na_vez(con, usuario_id, processo_id) as a:
        if a.execute("SELECT 1 FROM item_do_pedido WHERE id = %s AND processo_id = %s", (item_id, processo_id)).fetchone() is None:
            raise PesquisaInvalida("Este item não é desta compra.")
        linhas = [dict(l) for l in a.execute("SELECT id, acao, empresa, cnpj, dia, consulta_id FROM consulta_a_empresa WHERE processo_id = %s AND item_id = %s ORDER BY id", (processo_id, item_id)).fetchall()]
        vivas = _do_item(linhas, ())
        if acao == "consultou" and any(_a_mesma(e, empresa or "", cnpj) for e in vivas):
            return {"feito": False}
        if acao == "desfez" and not any(e["id"] == consulta_id for e in vivas):
            return {"feito": False}
        a.execute("INSERT INTO consulta_a_empresa (processo_id, item_id, acao, empresa, cnpj, dia, consulta_id, usuario_id, feita_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                  (processo_id, item_id, acao, empresa, cnpj, quando, consulta_id, usuario_id, db.agora_iso()))
    return {"feito": True}
