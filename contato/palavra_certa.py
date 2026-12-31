"""A palavra com letra errada vira a que existe, antes de a busca e a IA lerem o pedido (28/12/2026).

Para que serve: quem digitava "posted de concreto" ficava sem compra parecida, porque a IA lia concreto usinado. Trocada a palavra antes, o pedido é "poste de concreto" para todos.
O que consome: os títulos das compras (compra_publicada_do_orgao), os itens do catálogo federal (nome_do_item_no_catalogo e item_do_catalogo_federal) e o texto dos documentos das
compras (texto_do_documento_da_compra). Quem usa: contato/tela_compras_parecidas.py e contato/parecidas_na_busca.py, pela operação compras_para_escolher.corrigir da função do banco.
Como se prova: tests/test_palavra_certa.py.

Entrada: o texto do pedido. Saída: o mesmo texto, com cada palavra errada trocada, e as trocas feitas.
A regra (Ramon, 28/12/2026):
1- A palavra que existe nos títulos ou nos itens nunca é trocada. O plural e o acento contam como a mesma palavra (contato/palavra_inteira.py).
2- A que não existe vira a mais próxima das que existem nos títulos e nos nomes dos itens: até 1 letra de diferença, e até 2 na palavra de 8 letras ou mais. Entre duas à mesma distância,
   vale a que aparece junto de outra palavra do pedido ("cadera de rodas" é cadeira, e não câmera), depois a que começa com a mesma letra, a em que só falta ou sobra letra, e a que está em
   mais títulos. Sem nenhuma por perto, ela fica como foi escrita.
3- Não se troca palavra com menos de 4 letras, nem com algarismo, nem o código de uma compra ou de um pedido.
"""
from __future__ import annotations

import functools
import json
import re
from typing import Any

from contato import db, nomes_da_coisa, palavra_inteira

_PALAVRA = re.compile(r"[^\W_]+")
# As descrições do catálogo federal têm erro de digitação ("impresora" em 5 itens, "tonner" em 3), e a palavra de verdade está em muitos itens ("kombi" em 172)
ITENS_COM_A_PALAVRA = 20
# Existe a que está, no singular ou no plural, num título, num documento de compra (é onde os itens dela estão), no nome de um item do catálogo ou em várias descrições dele
_EXISTEM = f"""
SELECT p.palavra FROM (SELECT palavra, formas, '\\m(' || array_to_string(formas, '|') || ')\\M' AS regra, to_tsquery('simple', array_to_string(formas, ' | ')) AS simples,
                              to_tsquery('portuguese', array_to_string(formas, ' | ')) AS radical
                       FROM (SELECT palavra, string_to_array(formas, ' ') AS formas FROM unnest(%s::text[], %s::text[]) AS u(palavra, formas)) f OFFSET 0) p
WHERE EXISTS (SELECT 1 FROM compra_publicada_do_orgao c WHERE c.formas_do_objeto && p.formas)
   OR EXISTS (SELECT 1 FROM texto_do_documento_da_compra t WHERE t.palavras @@ p.simples)
   OR EXISTS (SELECT 1 FROM nome_do_item_no_catalogo n WHERE n.busca @@ p.radical AND translate(lower(n.nome), %s, %s) ~ p.regra)
   OR EXISTS (SELECT 1 FROM item_do_catalogo_federal i WHERE i.busca @@ p.radical AND translate(lower(i.descricao), %s, %s) ~ p.regra OFFSET {ITENS_COM_A_PALAVRA - 1})"""
# `juntas` conta os títulos e os itens em que ela está com outra palavra do pedido
_AS_QUE_EXISTEM = """
SELECT palavra, count(DISTINCT titulo) AS titulos, count(DISTINCT item) AS itens, count(*) FILTER (WHERE outras) AS juntas
FROM (SELECT chave_origem AS titulo, NULL::int AS item, objeto AS texto, formas_do_objeto && %s AS outras FROM compra_publicada_do_orgao
      UNION ALL SELECT NULL, id, nome, busca @@ to_tsquery('portuguese', %s) FROM nome_do_item_no_catalogo) t,
     regexp_split_to_table(lower(texto), '[^[:alpha:]]+') AS palavra
WHERE length(palavra) BETWEEN %s AND %s GROUP BY palavra"""


@functools.lru_cache(maxsize=1)
def _do_pacote() -> frozenset[str]:
    """As palavras que Contagem já comprou, que vêm no pacote (contato/dados/nomes_da_coisa.jsonl). Com elas no pedido, a página não vai ao banco."""
    linhas = map(json.loads, filter(str.strip, nomes_da_coisa.PRONTOS.read_text(encoding="utf-8").splitlines())) if nomes_da_coisa.PRONTOS.exists() else ()
    return frozenset(forma for x in linhas if "palavra" in x for forma in palavra_inteira.formas_escritas(x["palavra"]))


def _teto(palavra: str) -> int:
    return 2 if len(palavra) >= palavra_inteira.DUAS_LETRAS_A_PARTIR_DE else 1


def em_duvida(texto: str) -> list[str]:
    """As palavras do texto que podem estar erradas, em minúscula e sem acento: as que o pacote não traz. Sem nenhuma, não há o que perguntar ao banco."""
    if palavra_inteira.codigo(texto):
        return []
    todas = dict.fromkeys(palavra_inteira.sem_acento(p) for p in _PALAVRA.findall(texto))
    de_sempre = palavra_inteira.PEQUENAS | palavra_inteira.DA_COMPRA | _do_pacote()
    return [p for p in todas if len(p) >= palavra_inteira.MINIMO_DO_ERRO and re.fullmatch("[a-z]+", p) and p not in de_sempre]


def _a_mais_proxima(errada: str, que_existem: list[dict[str, Any]]) -> str | None:
    """A palavra mais próxima da errada, com o acento que tem. Entre o singular e o plural à mesma distância, o singular."""
    teto, perto = _teto(errada), []
    for linha in que_existem:
        sem = palavra_inteira.sem_acento(linha["palavra"])
        distancia = palavra_inteira.letras_trocadas(errada, sem, teto) if abs(len(sem) - len(errada)) <= teto and len(set(sem) ^ set(errada)) <= 2 * teto else teto + 1
        if distancia <= teto and len(sem) >= palavra_inteira.MINIMO_DO_ERRO:
            perto.append((distancia, sem[0] != errada[0], sem, linha))
    if not perto:
        return None
    da_familia = lambda sem, campo: sum(x[campo] for _, _, outra, x in perto if palavra_inteira.mesma(sem, outra))  # noqa: E731
    trocou = lambda sem: len(sem) == len(errada) and sorted(sem) != sorted(errada)  # noqa: E731
    escolhida = min(perto, key=lambda p: (p[0], not da_familia(p[2], "juntas"), p[1], trocou(p[2]), -da_familia(p[2], "titulos"), -da_familia(p[2], "itens"), len(p[2]), p[2]))[2]
    return max((x for _, _, sem, x in perto if sem == escolhida), key=lambda x: (x["titulos"], x["itens"], x["palavra"]))["palavra"]


def _com_a_mesma_caixa(certa: str, escrita: str) -> str:
    return certa.upper() if escrita.isupper() else certa.capitalize() if escrita[0].isupper() else certa


def corrigir(con: db.Conexao, texto: str) -> dict[str, Any]:
    """{"texto": o pedido corrigido, "trocas": {errada: certa}}. Sem troca, o texto volta como chegou."""
    duvidas = em_duvida(texto)
    if duvidas:
        existem = {l["palavra"] for l in con.execute(_EXISTEM, (duvidas, [" ".join(palavra_inteira.formas_escritas(p)) for p in duvidas], *palavra_inteira.ACENTOS * 2)).fetchall()}
        duvidas = [p for p in duvidas if p not in existem]
    if not duvidas:
        return {"texto": texto, "trocas": {}}
    outras = sorted({f for p in map(palavra_inteira.sem_acento, palavra_inteira.que_contam(texto)) if p not in duvidas and p.isalpha() for f in palavra_inteira.formas_escritas(p)})
    que_existem = con.execute(_AS_QUE_EXISTEM, (outras, " | ".join(outras), min(len(p) - _teto(p) for p in duvidas), max(len(p) + _teto(p) for p in duvidas))).fetchall()
    trocas = {p: certa for p in duvidas if (certa := _a_mais_proxima(p, que_existem))}
    certo = _PALAVRA.sub(lambda m: _com_a_mesma_caixa(trocas[sem], m[0]) if (sem := palavra_inteira.sem_acento(m[0])) in trocas else m[0], texto)
    return {"texto": certo, "trocas": trocas}
