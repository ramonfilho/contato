"""O nome da compra com o que a pessoa escreveu, e a tela em que ela parou (Ramon, 02/01/2027: quem passou para a segunda tela tem a compra salva, com a fase 1 completa).

Entra: as compras que contato/compra_em_andamento.py lê para a lista e para a página da compra. Processa: lê os dois primeiros itens de cada pedido e se o Complete o pedido já foi
confirmado. Sai: em cada compra, processo["nome"] e compra["completado"], que as telas mostram (contato/tela_da_compra.py).

O nome é lido na hora, e por isso vale também para a compra aberta antes. O `titulo` gravado, com o nome do Catálogo Federal, não muda: é ele que os documentos levam."""
from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from contato import avisos_da_compra, etapas_da_compra
from contato.porta_do_cpf import texto_sem_cpf

if TYPE_CHECKING:
    from contato import db

CONFERIR = "Falta conferir este pedido."
NO_NOME = 2                          # quantos itens o nome diz. Os outros viram "e mais 3"
LETRAS_DO_ITEM = 120
# os pontos em que a parte é de quem pede e nenhum documento espera resposta: sem o Complete o pedido confirmado, é para ele que a pessoa volta. Na emergência, o momento "completar" já leva até ele
ANTES_DE_SEGUIR = ("escolher", "justificar", "escrever", etapas_da_compra.DA_ENGENHARIA)


def _um_item(item: Mapping[str, Any]) -> str:
    """"100 bolas", "papel (500 pacotes)" ou, quando é uma unidade só, o texto sozinho. O CPF que ela tenha escrito não sai."""
    from contato import complemento_do_pedido  # só aqui: a tela usa este arquivo sem pagar a carga do banco
    texto = " ".join(texto_sem_cpf(item["texto"]).split())
    if len(texto) > LETRAS_DO_ITEM:
        texto = texto[:LETRAS_DO_ITEM].rsplit(" ", 1)[0].rstrip(",.") + "…"
    quantos = complemento_do_pedido.quantos(item["quantidade"], item["unidade"])
    if (item["unidade"] or "unidade") != "unidade":
        return f"{texto} ({quantos})"
    numero = quantos.split(" ", 1)[0]
    return texto if numero == "1" else f"{numero} {texto}"


def nome_da_compra(primeiros: list[Mapping[str, Any]], quantos: int) -> str:
    """Com até dois itens, os dois. Com mais, os dois primeiros e quantos faltam dizer."""
    ditos, resto = [_um_item(i) for i in primeiros[:NO_NOME]], quantos - NO_NOME
    nome = f"{', '.join(ditos)} e mais {resto}" if resto > 0 else " e ".join(ditos)
    return nome[:1].upper() + nome[1:]


def anotar(v: db.Conexao, compras: dict[int, dict[str, Any]]) -> None:
    """Põe em cada compra o nome e se o Complete o pedido já foi confirmado. A compra sem item, que não nasceu no Novo pedido, fica com o título dela."""
    itens: dict[int, list[dict[str, Any]]] = {}
    for l in v.execute("SELECT processo_id, texto, quantidade, unidade, quantos FROM (SELECT id, processo_id, texto, quantidade, unidade, count(*) OVER (PARTITION BY processo_id) AS quantos, "
                       "row_number() OVER (PARTITION BY processo_id ORDER BY id) AS n FROM item_do_pedido WHERE processo_id = ANY(%s)) i WHERE n <= %s ORDER BY processo_id, n", (list(compras), NO_NOME)).fetchall():
        itens.setdefault(l["processo_id"], []).append(dict(l))
    confirmados = {l["processo_id"] for l in v.execute(
        "SELECT processo_id FROM (SELECT DISTINCT ON (processo_id) processo_id, confirmado FROM complemento_do_pedido WHERE processo_id = ANY(%s) AND assunto = 'motivo' "
        "ORDER BY processo_id, id DESC) m WHERE confirmado", (list(compras),)).fetchall()}
    for numero, compra in compras.items():
        dela = itens.get(numero)
        compra["processo"]["nome"] = nome_da_compra(dela, dela[0]["quantos"]) if dela else compra["processo"]["titulo"]
        compra["completado"] = numero in confirmados or not dela


def nome(compra: Mapping[str, Any]) -> str:
    return compra["processo"].get("nome") or compra["processo"]["titulo"]      # sem o nome só a leitura que chegou da função de antes, no minuto entre a troca das duas


def na_lista(compra: Mapping[str, Any], quem: dict[str, Any], *, prazo: str | None, desde: str) -> dict[str, Any]:
    """A compra como a lista Compras a mostra: a lista inteira (compra_em_andamento.listar) e a compra de um painel aberto (tela_da_compra.py) saem da mesma conta."""
    p, situacao = compra["processo"], etapas_da_compra.situar(compra)
    grupo = "prontas" if situacao["momento"] == "pronto" else "minhas" if etapas_da_compra.e_a_vez_de(quem, compra, situacao) else "outras"
    return {**{k: p[k] for k in ("id", "referencia", "criado_em", "secretaria", "secretaria_slug")}, "titulo": nome(compra), "no_catalogo": p["titulo"],
            "completar": falta_completar(compra, situacao), "situacao": situacao, "desde": desde, "vez_desde": avisos_da_compra.vez_desde(compra), "prazo": prazo,
            "aprovadores": [a["nome"] for a in etapas_da_compra.quem_aprova(compra, situacao["etapa"])] if situacao["vez"] == etapas_da_compra.APROVADOR else [],
            "grupo": grupo, "de_quem_le": p["aberto_por"] == quem["id"]}


def o_que_falta(compra: Mapping[str, Any], situacao: Mapping[str, Any]) -> str:
    return CONFERIR if falta_completar(compra, situacao) else situacao["falta"]


def falta_completar(compra: Mapping[str, Any], situacao: Mapping[str, Any]) -> bool:
    """A pessoa abriu o pedido e ainda não confirmou o Complete o pedido, que é onde ela continua."""
    return compra.get("completado") is False and situacao["momento"] in ANTES_DE_SEGUIR and situacao["numero"] <= etapas_da_compra.ORDEM["pesquisa-de-precos"]
