"""Quantas vezes o item que o sistema sugeriu no Novo pedido foi o que a pessoa escolheu (02/01/2027).

Para que serve: o teste com servidores de 04/01/2027. Nada novo é gravado: a sugestão e a escolha já estão no banco, e este arquivo liga as duas na hora de ler.
Entrada: o texto e o item de cada linha (item_do_pedido), a edição feita depois de abrir (troca_do_item) e a lista que o modelo deu para o mesmo texto na mesma prefeitura
(resposta_guardada_do_modelo, pela chave de contato/item_ja_escolhido.py). Processamento: cada linha volta a ser como era na abertura, e o item dela é procurado na lista, na ordem da tela.
Saída: uma linha por item, com `sugeridos` em ordem, `a_vista`, `escolhido`, `posicao` (1 é a primeira) e `como`, um dos textos abaixo. Quem lê só vê as compras que o acesso dele deixa.
O que não dá para saber: quando a IA não respondeu (coluna sem_ia), a lista do programa que apareceu não ficou guardada, e a linha sai como SEM_IA. A lista guardada depois de o pedido abrir
não conta, porque pode não ser a que a pessoa viu, e a linha sai como SEM_LISTA. Como se prova: tests/test_sugestao_e_escolha.py."""
from __future__ import annotations

import datetime as dt
from typing import Any

from contato import acesso_do_piloto, db, item_ja_escolhido, respostas_guardadas, troca_do_item
from contato.porta_do_cpf import texto_sem_cpf

PRIMEIRA, OUTRA_DA_LISTA, FORA_DA_LISTA = "aceitou a primeira", "escolheu outra da lista", "escolheu item fora da lista"
SEM_ITEM, CODIGO = "seguiu só com o texto dela", "digitou o código do item"
SEM_IA, SEM_LISTA = "a IA não respondeu", "sem lista guardada na hora do pedido"


def ler(con: db.Conexao, usuario_id: int) -> list[dict[str, Any]]:
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        return []
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        sem_ia = "sem_ia" if troca_do_item.no_banco(v) else "NULL AS sem_ia"
        pedidos = {l["id"]: {**l, "itens": []} for l in v.execute("SELECT id, referencia, criado_em FROM processo ORDER BY id").fetchall()}
        for l in v.execute(f"SELECT id, processo_id, tipo, codigo, texto, {sem_ia} FROM item_do_pedido ORDER BY id").fetchall():
            pedidos[l["processo_id"]]["itens"].append(dict(l))
        trocas = troca_do_item.ler_trocas(v, pedidos)
    linhas = [(p, i) for n, p in pedidos.items() for i in troca_do_item.itens_de_antes(p["itens"], trocas.get(n, []))]
    chaves = {i["texto"]: respostas_guardadas._na_tabela(item_ja_escolhido.ASSUNTO, item_ja_escolhido.chave(i["texto"]), usuario.prefeitura_id, None) for _, i in linhas}
    guardadas = {l["chave"]: l for l in con.execute("SELECT chave, COALESCE(resposta->'resposta', resposta) AS r, guardada_em FROM resposta_guardada_do_modelo WHERE chave = ANY(%s)",
                                                    (list(chaves.values()),)).fetchall()}
    return [_uma(p, i, guardadas.get(chaves[i["texto"]])) for p, i in linhas]


def _uma(pedido: dict[str, Any], item: dict[str, Any], guardada: dict[str, Any] | None) -> dict[str, Any]:
    r = guardada["r"] if guardada and guardada["guardada_em"] <= dt.datetime.fromisoformat(pedido["criado_em"]) + dt.timedelta(seconds=1) else {}
    sugeridos = [] if item.get("sem_ia") else list(dict.fromkeys([*r.get("itens", []), *r.get("medida", {}).get("itens", [])]))      # a ordem da lista na tela (tela_do_piloto._com_as_medidas)
    escolhido = f"{item['tipo']}:{item['codigo']}" if item["codigo"] is not None else None
    posicao = sugeridos.index(escolhido) + 1 if escolhido in sugeridos else None
    como = (SEM_ITEM if escolhido is None else CODIGO if item["texto"].strip().isdigit() else SEM_IA if item.get("sem_ia") else SEM_LISTA if not sugeridos
            else FORA_DA_LISTA if posicao is None else PRIMEIRA if posicao == 1 else OUTRA_DA_LISTA)
    return {"processo_id": pedido["id"], "referencia": pedido["referencia"], "item_id": item["id"], "texto": texto_sem_cpf(item["texto"]), "sugeridos": sugeridos,
            "a_vista": r.get("a_vista", []) if sugeridos else [], "escolhido": escolhido, "posicao": posicao, "como": como, "sem_ia": item.get("sem_ia")}
