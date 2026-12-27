"""As empresas que receberam o pedido de preço de cada item, e quem não respondeu (27/12/2026).

Entrada: o que a pessoa anota na tela dos preços, a empresa e o dia em que o pedido foi mandado.
Processamento: a anotação vira linha nova em consulta_a_empresa, e nada é apagado. A empresa respondeu quando existe uma cotação dela no mesmo item (contato/pesquisa_de_precos.py),
e desfazer a cotação faz ela voltar a não ter respondido.
Saída: a pesquisa de preços inteira, com as empresas consultadas em cada item. O decreto municipal 826/2023 (art. 5º, § 2º, IV) pede essa relação no processo.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from collections.abc import Sequence
from typing import Any

from contato import acesso_do_piloto, compra_em_andamento, db, etapas_da_compra, pesquisa_de_precos
from contato.pesquisa_de_precos import PesquisaInvalida
from contato.porta_do_cpf import texto_sem_cpf as sem_cpf

NAO_MUDA_MAIS = "A pesquisa de preços não está com você agora. Nada foi gravado."


def _chave(nome: str) -> str:
    """O nome da empresa sem acento, sem pontuação e em minúsculas, para a resposta achar a consulta."""
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", sem_acento.lower()).strip()


def _do_item(linhas: Sequence[dict], cotacoes: Sequence[dict]) -> list[dict[str, Any]]:
    respostas = {_chave(c["empresa"]): c for c in cotacoes}
    vivas: dict[int, dict[str, Any]] = {}
    for l in linhas:
        if l["acao"] == "consultou":
            vivas[l["id"]] = {"id": l["id"], "empresa": l["empresa"], "cnpj": l["cnpj"], "pedido_em": l["dia"].isoformat(),
                              "respondeu_em": respostas.get(_chave(l["empresa"]), {}).get("dia")}
        else:
            vivas.pop(l["consulta_id"], None)
    ja = {_chave(e["empresa"]) for e in vivas.values()}
    # quem mandou o preço sem ter sido anotado antes também foi consultado: entra na relação, sem o dia do pedido
    return list(vivas.values()) + [{"id": None, "empresa": c["empresa"], "cnpj": None, "pedido_em": None, "respondeu_em": c["dia"]} for k, c in respostas.items() if k not in ja]


def pesquisa(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any] | None:
    """A pesquisa de preços como pesquisa_de_precos.ler devolve, com `consultadas` em cada item: [{id, empresa, cnpj, pedido_em, respondeu_em}]."""
    inteira = pesquisa_de_precos.ler(con, usuario_id, processo_id)
    if inteira is None:
        return None
    por_item: dict[int, list[dict]] = {}
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        for l in v.execute("SELECT id, item_id, acao, empresa, cnpj, dia, consulta_id FROM consulta_a_empresa WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall():
            por_item.setdefault(l["item_id"], []).append(dict(l))
    for item in inteira["itens"]:
        item["consultadas"] = _do_item(por_item.get(item["item_id"], ()), item["cotacoes"])
    return inteira


def anotar(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int, acao: str, empresa: str | None = None, cnpj: str | None = None, dia: str | None = None,
           consulta_id: int | None = None) -> dict[str, Any]:
    """Anota a empresa que recebeu o pedido, ou desfaz a anotação. A mesma empresa anotada duas vezes no mesmo item fica uma vez só."""
    usuario, compra = acesso_do_piloto.usuario_por_id(con, usuario_id), compra_em_andamento.ler(con, usuario_id, processo_id)
    if usuario is None or compra is None:
        raise PesquisaInvalida("Esta compra não foi encontrada.")
    ponto = etapas_da_compra.situar(compra)
    if ponto["etapa"] != "pesquisa-de-precos" or ponto["momento"] not in ("conferir", "corrigir") or not etapas_da_compra.e_a_vez_de({"id": usuario.id, "papel": usuario.papel}, compra, ponto):
        raise PesquisaInvalida(NAO_MUDA_MAIS)
    quando = None
    if acao == "consultou":
        empresa, cnpj = sem_cpf((empresa or "").strip())[:160], re.sub(r"\D", "", cnpj or "") or None
        if len(empresa) < 2:
            raise PesquisaInvalida("Escreva o nome da empresa.")
        if cnpj and len(cnpj) != 14:
            raise PesquisaInvalida("O CNPJ tem 14 números. Confira e escreva de novo.")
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
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        if a.execute("SELECT 1 FROM item_do_pedido WHERE id = %s AND processo_id = %s", (item_id, processo_id)).fetchone() is None:
            raise PesquisaInvalida("Este item não é desta compra.")
        linhas = [dict(l) for l in a.execute("SELECT id, acao, empresa, cnpj, dia, consulta_id FROM consulta_a_empresa WHERE processo_id = %s AND item_id = %s ORDER BY id", (processo_id, item_id)).fetchall()]
        vivas = _do_item(linhas, ())
        if acao == "consultou" and any(_chave(e["empresa"]) == _chave(empresa or "") for e in vivas):
            return {"feito": False}
        if acao == "desfez" and not any(e["id"] == consulta_id for e in vivas):
            return {"feito": False}
        a.execute("INSERT INTO consulta_a_empresa (processo_id, item_id, acao, empresa, cnpj, dia, consulta_id, usuario_id, feita_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                  (processo_id, item_id, acao, empresa, cnpj, quando, consulta_id, usuario_id, db.agora_iso()))
    return {"feito": True}
