"""O que é obrigatório na página do pedido e o que ainda falta nela (02/01/2027).

Para que serve: a página do pedido, as 9 etapas do alto e o PDF perguntam aqui, e por isso dizem a mesma coisa. A etapa 1 só fica verde sem nada faltando, e a compra só sai dela quando a pessoa avança.
Entrada: as linhas de complemento_do_pedido de cada compra e quem responde pelo pedido. Saída: compra["falta_no_pedido"], a lista dos campos que faltam, e compra["pedido_andou"], se alguém já avançou.
Os tamanhos de cada item contam enquanto o pedido ainda muda, até alguém os confirmar. Dos preços em diante a página não os pergunta mais.
A compra que serve de modelo fica fora desta conta: quem escolhe seguir sem ela tem o pedido completo (Ramon, 02/01/2027).
Quem usa: contato/compra_em_andamento.py, contato/etapas_da_compra.py e contato/tela_do_complemento.py."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

# o campo e o nome dele na pergunta "Campos X e Y não preenchidos", na ordem da página
NOMES = {"responsavel": "Quem pede", "motivo": "Por que a secretaria precisa", "data": "Data", "endereco": "Endereço da entrega", "entrega": "Entrega", "tamanhos": "Tamanhos", "plano": "Plano anual", "verba": "Verba"}
DO_ASSUNTO = {"motivo": ("motivo", "data"), "entrega": ("endereco", "entrega"), "plano": ("plano",), "dotacao": ("verba",)}
QUEM_PEDE, QUEM_PEDE_FORA = "quem_pede", "fora"          # o campo da etapa pedido com a escolha, e o valor dela quando a pessoa não tem cadastro (contato/responsavel_do_pedido.py)
SEGUIU = "seguiu"          # no valor do assunto que a pessoa deixou sem preencher e seguiu mesmo assim


def falta_no_assunto(assunto: str, valor: Mapping[str, Any] | None, confirmado: bool) -> list[str]:
    """Os campos do assunto que ninguém preencheu. A sugestão do sistema só conta depois que a pessoa avança com ela."""
    campos, v = DO_ASSUNTO[assunto], valor or {}
    if not confirmado and not v.get(SEGUIU):
        return list(campos)
    cheio = {"motivo": not v.get("falta_o_porque"), "data": bool(v.get("data")), "endereco": bool(v.get("endereco")), "entrega": bool(v.get("partes") and v.get("prazo_dias")), "plano": confirmado, "verba": confirmado}
    return [c for c in campos if not cheio[c]]


def responsavel(compra: Mapping[str, Any]) -> dict[str, Any]:
    """Quem responde pelo pedido: a pessoa escolhida na página ou, sem escolha, quem o abriu."""
    return quem_responde((compra.get("campos") or {}).get("pedido") or {}, compra.get("pessoas") or {}, compra["processo"]["aberto_por"])


def quem_responde(campos: Mapping[str, Any], pessoas: Mapping[str, Mapping[str, Any]], aberto_por: int | None) -> dict[str, Any]:
    """{id, nome, cargo, matricula, portaria}. O cadastro vale mais do que o escrito na compra, que só completa o que falta nele. `cadastrada` falso é o responsável escrito à mão.
    `do_setor` é a compra que o setor de compras abriu e em que ninguém disse ainda quem pede: ele não é da secretaria, e o campo continua por preencher."""
    escolhida = campos.get(QUEM_PEDE)
    escritos = {c: campos.get(f"{QUEM_PEDE}_{c}") for c in ("nome", "cargo", "matricula")}
    if escolhida == QUEM_PEDE_FORA:
        return {**escritos, "cadastrada": False}
    if escolhida:
        p = pessoas.get(escolhida) or {}
        return {**p, "id": int(escolhida), **({} if p.get("apagada") else {c: p.get(c) or escritos[c] for c in escritos})}
    p = pessoas.get(str(aberto_por)) or {}
    return {**p, "id": aberto_por, **({"do_setor": True} if p.get("papel") == "central" else {})} if p else {}


def falta_no_responsavel(pessoa: Mapping[str, Any]) -> bool:
    """A conta apagada não volta à tela Usuários, e o cargo dela não segura ninguém."""
    return bool(pessoa.get("do_setor")) or not all(pessoa.get(c) for c in (("nome",) if pessoa.get("apagada") else ("nome", "cargo", "matricula")))


def falta(compra: Mapping[str, Any]) -> list[str]:
    """Tudo o que falta, com o responsável, na ordem da página. Vale na compra inteira, como compra_em_andamento.ler a devolve."""
    return (["responsavel"] if falta_no_responsavel(responsavel(compra)) else []) + list(compra.get("falta_no_pedido") or [])


def juntos(campos: list[str]) -> str:
    nomes = [NOMES[c] for c in campos]
    return " e ".join(x for x in (", ".join(nomes[:-1]), *nomes[-1:]) if x)


def pergunta(campos: list[str]) -> str:
    return f"Campos {juntos(campos)} não preenchidos, deseja seguir sem preencher?" if len(campos) > 1 else f"Campo {juntos(campos)} não preenchido, deseja seguir sem preencher?"


def seguiu_sem(campos: list[str], cabem: int = 3) -> str:
    """O que a etapa 1 diz depois que a pessoa seguiu com campo vazio. Vazio quando nada falta."""
    nomes, resto = [NOMES[c][0].lower() + NOMES[c][1:] for c in campos[:cabem]], len(campos) - cabem
    if resto > 0:
        nomes.append(f"mais {resto}")
    return "Seguiu sem preencher: " + " e ".join(x for x in (", ".join(nomes[:-1]), nomes[-1]) if x) if nomes else ""


def _sem_os_tamanhos(v: Any, compras: dict[int, dict[str, Any]], trocas: Mapping[int, Any]) -> set[int]:
    """As compras com tamanho por confirmar, entre as que ainda mudam. A divisão do item que não varia não conta (complemento_do_pedido._dividido_por_engano)."""
    from contato import complemento_do_pedido, tamanhos_de_compras, troca_do_item  # eles leem este arquivo
    mudam = [n for n, c in compras.items() if complemento_do_pedido.ainda_muda(c["processo"]["etapa"])]
    linhas = v.execute("SELECT c.processo_id, i.texto, i.descricao FROM (SELECT DISTINCT ON (processo_id, item_id) processo_id, item_id, confirmado FROM complemento_do_pedido "
                       f"WHERE processo_id = ANY(%s) AND assunto = 'variacao' AND {troca_do_item.SO_DEPOIS_DA_TROCA} ORDER BY processo_id, item_id, id DESC) c "
                       "JOIN item_do_pedido i ON i.id = c.item_id AND i.processo_id = c.processo_id WHERE NOT c.confirmado", (mudam, *troca_do_item.do_corte(trocas, "complemento"))).fetchall() if mudam else []
    return {l["processo_id"] for l in linhas if tamanhos_de_compras.varia(f"{l['texto']} {l['descricao'] or ''}")}


def anotar(v: Any, compras: dict[int, dict[str, Any]], trocas: Mapping[int, Any]) -> None:
    """Põe em cada compra o que falta no pedido e se alguém já avançou. A compra sem item não nasceu no Novo pedido, e não espera por esta página.
    Depois da troca do item só conta o que foi confirmado para o item novo (contato/troca_do_item.py)."""
    from contato import troca_do_item  # ele lê o complemento
    ditos: dict[int, dict[str, Any]] = {}
    for l in v.execute("SELECT DISTINCT ON (processo_id, assunto) processo_id, assunto, valor, confirmado, bool_or(confirmado OR valor->>'seguiu' IS NOT NULL) OVER (PARTITION BY processo_id, assunto) AS andou "
                       f"FROM complemento_do_pedido WHERE processo_id = ANY(%s) AND assunto = ANY(%s) AND {troca_do_item.SO_DEPOIS_DA_TROCA} ORDER BY processo_id, assunto, id DESC",
                       (list(compras), list(DO_ASSUNTO), *troca_do_item.do_corte(trocas, "complemento"))).fetchall():
        ditos.setdefault(l["processo_id"], {})[l["assunto"]] = dict(l)
    com_item = {l["processo_id"] for l in v.execute("SELECT DISTINCT processo_id FROM item_do_pedido WHERE processo_id = ANY(%s)", (list(compras),)).fetchall()}
    sem_os_tamanhos = _sem_os_tamanhos(v, compras, trocas)
    for numero, compra in compras.items():
        dela = ditos.get(numero, {})
        faltam = [c for a in DO_ASSUNTO for c in falta_no_assunto(a, dela.get(a, {}).get("valor"), bool(dela.get(a, {}).get("confirmado")))]
        compra["falta_no_pedido"] = [c for c in NOMES if c in faltam or c == "tamanhos" and numero in sem_os_tamanhos]
        compra["pedido_andou"] = numero not in com_item or all(dela.get(a, {}).get("andou") for a in DO_ASSUNTO)
