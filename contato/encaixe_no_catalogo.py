"""O encaixe do texto livre do pedido num item do Catálogo Federal (item 2.1 do fluxo, 20/12/2026).

Entrada: o texto que a secretaria escreveu, do jeito dela ("preciso de 20 resmas de papel sulfite a4").
Processamento: tira do texto as palavras que não dizem o item (artigos, "preciso", "comprar", "unidades") e busca no catálogo
(`catalogo_federal.buscar`, que exige todas as palavras e ordena pela nota do Postgres). Quando as palavras todas não achiam nada,
solta uma palavra por vez, depois fica com as duas primeiras e, por fim, com a primeira. A primeira etapa que acha algum item vale, e
dentro dela vence o ativo de maior nota. Item inativo no catálogo nunca é encaixado.
Saída: o item encaixado (código, tipo, descrição), até quatro alternativas na ordem da nota (para a tela de troca do item, que ainda não existe e
espera a Decisão 40 do Ramon) e as palavras usadas. Texto sem item possível devolve item vazio.
Tempo: no máximo 11 buscas por texto, e cada uma é uma consulta ao índice do catálogo (medida na PR: de 1 a 12 ms por busca em 347.430 itens).
"""
from __future__ import annotations

import re
from typing import Any

from contato import catalogo_federal, db

LIMITE_DE_PALAVRAS = 8
ALTERNATIVAS = 4
ACENTOS = str.maketrans(catalogo_federal.ACENTOS, catalogo_federal.SEM_ACENTOS)
PALAVRAS_SEM_ITEM = frozenset(
    "a o as os um uma uns umas de da do das dos em no na nos nas para por com sem e ou que ao aos pelo pela pelos pelas "
    "preciso precisamos precisa quero queremos necessito necessitamos solicito solicitamos pedir pedido comprar compra adquirir "
    "aquisicao favor ter ser seja sao mais menos cerca uns unidade unidades unid und un pecas peca".split())
_PALAVRA = re.compile(r"[a-z0-9]+")


def palavras_do_item(texto: str) -> list[str]:
    """As palavras do texto que dizem o item: sem acento, sem as de PALAVRAS_SEM_ITEM, sem repetir, no máximo LIMITE_DE_PALAVRAS."""
    vistas: list[str] = []
    for palavra in _PALAVRA.findall(texto.lower().translate(ACENTOS)):
        if palavra not in PALAVRAS_SEM_ITEM and palavra not in vistas:
            vistas.append(palavra)
    return vistas[:LIMITE_DE_PALAVRAS]


def _etapas(palavras: list[str]) -> list[list[list[str]]]:
    etapas = [[palavras]]
    if len(palavras) >= 3:
        etapas.append([palavras[:i] + palavras[i + 1:] for i in range(len(palavras))])
    if len(palavras) > 2:
        etapas.append([palavras[:2]])
    if len(palavras) > 1:
        etapas.append([palavras[:1]])
    return etapas


def encaixar(con: db.Conexao, texto: str) -> dict[str, Any]:
    """O item do catálogo em que o texto livre se encaixa, com as alternativas. Veja a descrição do módulo."""
    palavras = palavras_do_item(texto)
    for etapa in _etapas(palavras) if palavras else []:
        achados: dict[tuple[str, int], dict] = {}
        for consulta in etapa:
            for item in catalogo_federal.buscar(con, " ".join(consulta), None, ALTERNATIVAS + 1, com_nota=True):
                if item["situacao"] == "ativo" and item.get("fora_do_arquivo_em") is None:
                    chave = (item["tipo"], item["codigo"])
                    if chave not in achados or item["nota"] > achados[chave]["nota"]:
                        achados[chave] = item
        if achados:
            ordem = sorted(achados.values(), key=lambda i: (-i["nota"], i["tipo"], i["codigo"]))
            return {"texto": texto, "item": _enxuto(ordem[0]), "alternativas": [_enxuto(i) for i in ordem[1:ALTERNATIVAS + 1]],
                    "palavras": palavras}
    return {"texto": texto, "item": None, "alternativas": [], "palavras": palavras}


def _enxuto(item: dict) -> dict:
    return {"tipo": item["tipo"], "codigo": item["codigo"], "descricao": item["descricao"]}
