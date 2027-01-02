"""O item do plano anual que a resposta de "A compra está no plano anual de contratações?" mostra (01/01/2027, Decisão 390). Tudo aqui é programa, sem IA.

Para que serve: a pergunta chega respondida, com o número do item e a citação do plano, e a pessoa confirma.
Entrada: o número da demanda (DFD) que a pessoa digita, o mapa da demanda para o item (contato/dados/demandas_do_plano.json, feito por scripts/mapa_das_demandas.py) e as linhas da secretaria no banco.
O que acontece, nas palavras do Ramon de 01/01/2027:
1- "as que existirem no plano com 100% de certeza a gente mostra": a demanda digitada está entre as da secretaria. `da_secretaria` só aceita a linha da própria secretaria com o mesmo valor do PDF, e o plano
   renumerado não aponta para o item errado. Quem lê o número é contato/plano_anual.py (procurar_demanda);
2- "as que não existirem, a gente mostra os possíveis lugares": `possiveis` traz até três linhas da secretaria com a classe do item no Catálogo Federal ou com palavras do pedido. Nenhuma vem marcada;
3- "as que a gente não achar, a gente fala que não encontramos": `recado`.
Saída: o que a página mostra, e o valor gravado em complemento_do_pedido (assunto plano), com o item, a classe e o valor previsto. Este arquivo não abre banco.
Quem usa: contato/complemento_do_pedido.py e contato/tela_do_complemento.py. Como se prova: tests/test_demanda_no_plano.py.
"""
from __future__ import annotations

import functools
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from contato.plano_pdf import normalizar
from contato.regras_do_edital import reais

ARQUIVO = Path(__file__).parent / "dados" / "demandas_do_plano.json"
CAMPOS = ("ano", "numero", "classe", "valor")
QUANTOS_LUGARES = 3
NO_PLANO = "Esta compra está no plano anual de contratações."


@functools.lru_cache(maxsize=1)
def mapa() -> dict[str, dict[str, list[list[Any]]]]:
    """{o plano (idPcaPncp): {"630/2026": [[o número do item, o valor previsto], ...]}}."""
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))["planos"]


def _limpa(texto: Any) -> str:
    return " ".join(str(texto or "").split())


def _linha(l: Mapping[str, Any]) -> dict[str, Any]:
    return {"ano": l["ano"], "numero": l["numero"], "classe": _limpa(l["classe"]), "valor": l["valor"]}


def da_secretaria(linhas: Iterable[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """{"630/2026": as linhas desta demanda} só com as linhas recebidas, que são as da secretaria no banco. A demanda com um item fora delas, ou com outro valor, não entra: ela não é certeza."""
    por_item = {(l["id_pca"], l["numero"]): l for l in linhas}
    saem: dict[str, list[dict[str, Any]]] = {}
    for plano in sorted({p for p, _ in por_item}):
        for demanda, itens in mapa().get(plano, {}).items():
            dela = [l for numero, valor in itens if (l := por_item.get((plano, numero))) and l["valor"] is not None and abs(float(l["valor"]) - valor) < 0.01]
            if dela and len(dela) == len(itens):
                saem[demanda] = [_linha(l) for l in dela]
    return saem


def possiveis(itens: Sequence[Mapping[str, Any]], linhas: Sequence[Mapping[str, Any]], parecidas: Callable[[str, list[str]], list[float]]) -> list[dict[str, Any]]:
    """As linhas da secretaria que podem ser a da compra, da mais próxima à menos: a da classe ou do grupo do item no Catálogo Federal e, depois, a que tem palavra do pedido. `parecidas` é
    complemento_do_pedido.semelhancas. Linha sem nada em comum com o pedido não entra."""
    nomes = {normalizar(_limpa(i.get(c))) for i in itens for c in ("classe_nome", "grupo_nome")} - {""}
    pedido = ". ".join(_limpa(i.get(c)) for i in itens for c in ("texto", "descricao", "classe_nome") if i.get(c))
    notas = [(normalizar(_limpa(l["classe"])) in nomes, igual, l) for l, igual in zip(linhas, parecidas(pedido, [_limpa(l["classe"]) for l in linhas]), strict=True)]
    return [_linha(l) for classe, igual, l in sorted(notas, key=lambda n: (-n[0], -n[1], n[2]["numero"])) if classe or igual > 0][:QUANTOS_LUGARES]


def qual(linha: Mapping[str, Any]) -> str:
    """O item como o formulário o manda: 2027/106."""
    return f"{linha['ano']}/{linha['numero']}"


def valor_de(linhas: Sequence[Mapping[str, Any]], demanda: str | None = None) -> dict[str, Any]:
    """O que o campo guarda quando a compra está no plano. Sem linha, só o sim."""
    return {"no_plano": True, **({"linhas": [{c: l[c] for c in CAMPOS} for l in linhas]} if linhas else {}), **({"demanda": demanda} if linhas and demanda else {})}


def _juntos(ditos: Sequence[str]) -> str:
    return " e ".join(x for x in (", ".join(ditos[:-1]), *ditos[-1:]) if x)


def _onde(linhas: Sequence[Mapping[str, Any]]) -> str:
    return f"de {linhas[0]['ano']}, {'no item' if len(linhas) == 1 else 'nos itens'} {_juntos([str(l['numero']) for l in linhas])}"


def citacao(l: Mapping[str, Any]) -> str:
    """O texto do plano e o valor previsto."""
    return f"“{_limpa(l['classe'])}”. Valor previsto: {reais(float(l['valor'])) if l.get('valor') is not None else 'o plano não diz'}."


def pergunta_da_tela(linhas: Sequence[Mapping[str, Any]]) -> str:
    return f"Está no plano anual {_onde(linhas)}?" if linhas else "A compra está no plano anual de contratações?"


def recado(plano: Mapping[str, Any]) -> str:
    """O que a página diz da busca. `plano` é o que complemento_do_pedido.ler devolve em "plano"."""
    if plano.get("linhas"):
        return ""
    s, ano = plano.get("situacao"), plano.get("ano_do_plano")
    escrita = str(plano.get("escrita") or "")
    comprida = escrita if s == "sem_numero" and re.fullmatch(r"\d{6,}\s*/\s*\d{4}", escrita) else ""          # nenhum plano tem número com seis algarismos, e o formato está certo
    dito = (f"Não encontramos a demanda {comprida or plano['demanda']} no plano da sua secretaria. Confira o número." if comprida or s in ("nao_achada", "de_outro_ano") and not plano.get("dela")
            else f"A demanda {plano['demanda']} é do plano de {plano['ano_da_demanda']}, e esta compra é de {plano['ano']}. Confira se é ela." if s == "de_outro_ano"
            else f"Escreva só o número da demanda, como 630/{plano['ano']}." if s == "sem_numero" else "")
    if ano and ano != plano["ano"]:
        dito = f"{dito} O plano de {plano['ano']} ainda não está no sistema, e o que vale aqui é o de {ano}.".strip()
    if plano.get("possiveis"):
        return " ".join(x for x in (dito, "" if plano.get("dela") else f"Estes itens do plano de {ano} da sua secretaria podem ser o desta compra:") if x)
    if not ano:
        return "O plano anual ainda não está no sistema."
    return dito if s else " ".join(x for x in (f"Não encontramos esta compra no plano de {ano} da sua secretaria. Ela pode estar lá com outro nome, e com o número da demanda o sistema acha o item.", dito) if x)


def frase(valor: Mapping[str, Any]) -> str:
    """A frase dos documentos. A resposta sem item diz só que a compra está no plano."""
    linhas = valor.get("linhas") or []
    if not linhas:
        return NO_PLANO
    ditas = _juntos([f"“{_limpa(l['classe'])}”" + (f", com valor previsto de {reais(float(l['valor']))}" if l.get("valor") is not None else "") for l in linhas])
    demanda = f" (demanda {valor['demanda']})" if valor.get("demanda") else ""
    return f"Esta compra está no plano anual de contratações {_onde(linhas)}{demanda}: {ditas}."
