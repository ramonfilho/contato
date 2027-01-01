"""A troca do item depois que o pedido abre, até a aprovação do estudo técnico, e o cancelamento do pedido depois dela (Decisão 1410, 01/01/2027).

Para que serve: "Tem que ter a opção de trocar item depois que o pedido abre. Isso fica aberto até a aprovação do Estudo Técnico." (Ramon). Depois dela, a pessoa cancela o pedido e faz outro.
Entrada: o pedido aberto e as linhas dele como a pessoa as deixou, com o texto, a quantidade, a unidade e o item do Catálogo Federal.
Processamento: a linha que mudou é trocada no mesmo lugar, e a tabela troca_do_item (migração 0077) guarda o que era, o que ficou e o corte: a última linha, nas outras tabelas, que era do item de antes.
O que dependia dele é feito de novo: o modelo, o estudo técnico, a ficha da compra, o envio que esperava aprovação, e o motivo, os tamanhos, o plano anual e a verba. Os preços já se refazem sozinhos, porque
cada pesquisa guarda o item como ele estava (contato/pesquisa_de_precos.py). Nada é apagado: quem lê só conta o que veio depois do corte. O que a pessoa tinha escrito volta como sugestão (`devolver_o_escrito`).
Saída: {"trocou": quantas linhas}. O pedido cancelado fica no campo `cancelado` de campo_da_compra."""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any

from contato import estudo_dispensado, etapas_da_compra, forma_da_compra

CANCELADO = "cancelado"                              # o campo de campo_da_compra, na etapa pedido
JA_CANCELADO = "Este pedido foi cancelado, e nada muda mais nele"
DA_PESSOA = "Escrito por quem fez o pedido."         # a origem do que ela escreveu ou mudou (complemento_do_pedido._gravar_o_conferido)
DE_ANTES = "Estava no pedido antes da troca do item. Confira."
CAMPOS = ("tipo", "codigo", "descricao", "texto", "quantidade", "unidade")
TABELAS = {"complemento": "complemento_do_pedido", "modelo": "escolha_da_compra_parecida", "documento": "documento_do_processo", "andamento": "andamento_da_compra"}


def passou_do_estudo(compra: Mapping[str, Any]) -> bool:
    """O estudo técnico já foi aprovado, ou a compra que segue sem ele já saiu da etapa dele. Não reabre, mesmo que a compra volte depois."""
    return compra["processo"]["etapa"] not in estudo_dispensado.ATE_O_ESTUDO or any(m["para_etapa"] not in estudo_dispensado.ATE_O_ESTUDO for m in compra["movimentos"])


def pode_trocar(quem: Mapping[str, Any], compra: dict[str, Any]) -> bool:
    return not compra.get("cancelada") and not passou_do_estudo(compra) and etapas_da_compra.SECRETARIA in etapas_da_compra.faz_a_parte_de(dict(quem), compra)


def pode_cancelar(quem: Mapping[str, Any], compra: dict[str, Any]) -> bool:
    """Quem faz a parte da secretaria, depois do estudo aprovado e antes do Pronto para publicar."""
    return (not compra.get("cancelada") and passou_do_estudo(compra) and etapas_da_compra.situar(compra)["etapa"] != "pronto"
            and etapas_da_compra.SECRETARIA in etapas_da_compra.faz_a_parte_de(dict(quem), compra))


def ler_trocas(v: Any, processos: Iterable[int]) -> dict[int, list[dict[str, Any]]]:
    """{compra: as trocas dela, da mais velha para a mais nova}. Nos minutos da publicação o código novo encontra o banco sem a migração 0077, e nenhuma compra tem troca."""
    if not v.execute("SELECT to_regclass('troca_do_item') IS NOT NULL").fetchone()[0]:
        return {}
    saida: dict[int, list[dict[str, Any]]] = {}
    for l in v.execute("SELECT id, processo_id, mudou, refaz, corte, usuario_id, feita_em FROM troca_do_item WHERE processo_id = ANY(%s) ORDER BY id", (list(processos),)).fetchall():
        saida.setdefault(l["processo_id"], []).append(dict(l))
    return saida


def corte(v: Any, processo_id: int, qual: str) -> int:
    """A última linha daquela tabela que era do item de antes, ou zero no pedido sem troca."""
    trocas = ler_trocas(v, [processo_id]).get(processo_id)
    return int(trocas[-1]["corte"][qual]) if trocas else 0


def _lado(linha: Mapping[str, Any]) -> dict[str, Any]:
    return {**{c: linha[c] for c in CAMPOS}, "quantidade": f"{Decimal(str(linha['quantidade'])).normalize():f}", "unidade": linha["unidade"] or "unidade"}


def trocar_item(con: Any, usuario_id: int, processo_id: int, *, itens: Any, visto: int = 0) -> dict[str, Any]:
    """`itens` traz todas as linhas do pedido, com o item_id de cada uma, no formato de pedido.abrir. `visto` é a última troca que a página mostrava: se outra pessoa trocou depois, nada é gravado."""
    from psycopg.types.json import Jsonb

    from contato import acesso_do_piloto, compra_em_andamento, db, processo_da_compra
    recusa = compra_em_andamento.CompraInvalida
    if not isinstance(itens, list) or not all(isinstance(i, dict) and type(i.get("item_id")) is int for i in itens):
        raise recusa("cada linha da troca traz o numero do item do pedido")
    linhas = processo_da_compra.conferir_itens(con, usuario_id, [{k: x for k, x in i.items() if k != "item_id"} for i in itens])
    usuario, cadastro = acesso_do_piloto.usuario_por_id(con, usuario_id), compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        if compra.get("cancelada"):
            raise recusa(JA_CANCELADO)
        if passou_do_estudo(compra):
            raise recusa("O estudo técnico já passou, e o item não muda mais. Para comprar outro, cancele este pedido e faça outro")
        if not pode_trocar({"id": usuario.id, "papel": usuario.papel}, compra):
            raise recusa(compra_em_andamento.SO_QUEM_FAZ)
        if compra["trocas"] and compra["trocas"][-1]["id"] > visto:
            raise recusa("Outra pessoa trocou um item deste pedido enquanto você escrevia. Abra a troca de novo e confira")
        antes = {l["id"]: _lado(l) for l in a.execute("SELECT id, tipo, codigo, descricao, texto, quantidade, unidade FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall()}
        if sorted(i["item_id"] for i in itens) != sorted(antes):
            raise recusa("A troca precisa de todas as linhas do pedido, e de nenhuma a mais")
        depois = {i["item_id"]: {**_lado(dict(zip(("tipo", "codigo", "descricao", "quantidade", "texto", "unidade"), l, strict=True))), **({"sem_ia": i["sem_ia"]} if i.get("sem_ia") else {})}
                  for i, l in zip(itens, linhas, strict=True)}
        mudou = [{"item_id": n, "antes": antes[n], "depois": depois[n]} for n in antes if any(antes[n][c] != depois[n][c] for c in CAMPOS if c != "descricao")]
        if not mudou:
            return {"trocou": 0}
        agora, ponto = db.agora_iso(), etapas_da_compra.situar(compra)
        refaz = [nome for nome, havia in (("modelo", compra["modelo"] is not None), ("estudo", "estudo_tecnico" in compra["documentos"]),
                                          ("aprovacao", ponto["etapa"] == estudo_dispensado.ETAPA and ponto["momento"] in ("aprovar", "justificativa")),
                                          ("dados", a.execute("SELECT 1 FROM complemento_do_pedido WHERE processo_id = %s AND confirmado LIMIT 1", (processo_id,)).fetchone() is not None)) if havia]
        cortes = {nome: a.execute(f"SELECT COALESCE(max(id), 0) AS n FROM {tabela} WHERE processo_id = %s", (processo_id,)).fetchone()["n"] for nome, tabela in TABELAS.items()}
        titulo = processo_da_compra._titulo_do_pedido([(l["tipo"], l["codigo"], l["descricao"], Decimal(l["quantidade"]), l["texto"], l["unidade"]) for l in ({**antes, **depois}[n] for n in antes)])
        a.execute("INSERT INTO troca_do_item (processo_id, mudou, refaz, corte, titulo, usuario_id, feita_em) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                  (processo_id, Jsonb(mudou), Jsonb(refaz), Jsonb(cortes), titulo, usuario_id, agora))
        do_estudo = a.execute("SELECT valor FROM campo_da_compra WHERE processo_id = %s AND campo = %s ORDER BY id DESC LIMIT 1", (processo_id, estudo_dispensado.POR_QUE)).fetchone()
        for etapa, campo, tem in ((forma_da_compra.ETAPA, forma_da_compra.DO_SISTEMA, compra["forma"].get("do_sistema")), (estudo_dispensado.ETAPA, estudo_dispensado.CAMINHO, compra["sem_estudo"].get(estudo_dispensado.CAMINHO)),
                                  (estudo_dispensado.ETAPA, estudo_dispensado.CAMPO, estudo_dispensado.chave(compra)), (estudo_dispensado.ETAPA, estudo_dispensado.POR_QUE, do_estudo and do_estudo["valor"])):
            if tem:          # o que foi dito do item de antes e mora em campo_da_compra
                compra_em_andamento._gravar_campo(a, usuario_id, processo_id, etapa, campo, None, agora)
        if compra["processo"]["etapa"] != "pedido":
            processo_da_compra._mover_em(a, usuario_id, processo_id, "devolucao", "pedido", "O item do pedido foi trocado.")
    return {"trocou": len(mudou)}


def devolver_o_escrito(a: Any, usuario_id: int, processo_id: int, gravadas: Sequence[Mapping[str, Any]], e_servico: Mapping[str, bool], gravar: Any) -> None:
    """Depois da troca o pedido ganha sugestões novas, e por cima delas volta, para a pessoa confirmar de novo, o que ela já tinha confirmado e ainda serve: a entrega, a verba, os tamanhos da linha que não
    mudou e o motivo que ela escreveu. O motivo que cita o item de antes aparece só na origem."""
    trocas = ler_trocas(a, [processo_id]).get(processo_id)
    if not trocas:
        return
    sugeridas = {(g["assunto"], g["item_id"]): g for g in gravadas}
    for g in a.execute("SELECT DISTINCT ON (assunto, item_id) id, assunto, item_id, valor, origem FROM complemento_do_pedido WHERE processo_id = %s AND confirmado AND id <= %s ORDER BY assunto, item_id, id DESC",
                       (processo_id, trocas[-1]["corte"]["complemento"])).fetchall():
        mudou = [m for t in trocas if t["corte"]["complemento"] >= g["id"] for m in t["mudou"]]
        nova, valor, origem, opcoes = sugeridas.get((g["assunto"], g["item_id"])), g["valor"], DE_ANTES, []
        if g["assunto"] == "motivo":
            if g["origem"] != DA_PESSOA or nova is None:
                continue
            if any(m["antes"]["texto"].casefold()[:60] in str(valor.get("motivo") or "").casefold() for m in mudou):
                origem = f'Antes da troca do item, o motivo era: “{valor["motivo"][:400]}”'
                valor = {**nova["valor"], **{k: valor[k] for k in ("data", "prioridade", "vinculo") if k in valor}}
        elif g["assunto"] == "entrega":
            valor = {**{k: x for k, x in valor.items() if k != "servico"}, **e_servico}
        elif g["assunto"] == "dotacao":
            opcoes = [o for o in ([nova["valor"], *nova["opcoes"]] if nova else []) if o.get("codigo") and o != valor]
        elif g["assunto"] != "variacao" or g["item_id"] in {m["item_id"] for m in mudou}:          # o plano anual é do item, e a pessoa responde de novo
            continue
        gravar(a, usuario_id, processo_id, g["assunto"], g["item_id"], json.loads(json.dumps(valor)), opcoes, origem, pelo_modelo=g["assunto"] == "dotacao")


def cancelar(con: Any, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """O pedido cancelado não volta. Ele continua na lista, com quem o cancelou e quando."""
    from contato import acesso_do_piloto, compra_em_andamento, db
    usuario, cadastro = acesso_do_piloto.usuario_por_id(con, usuario_id), compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        if compra.get("cancelada"):
            return {"feito": False}
        if not pode_cancelar({"id": usuario.id, "papel": usuario.papel}, compra):
            raise compra_em_andamento.CompraInvalida(compra_em_andamento.SO_QUEM_FAZ if passou_do_estudo(compra) else "Até a aprovação do estudo técnico o item pode ser trocado, e o pedido não precisa ser cancelado")
        compra_em_andamento._gravar_campo(a, usuario_id, processo_id, "pedido", CANCELADO, "sim", db.agora_iso())
    return {"feito": True}
