"""Quantos de cada tamanho, ou de cada cor, as compras públicas de verdade levaram (27/12/2026).

Entrada: contato/dados/tamanhos_de_compras_publicas.json, que scripts/tamanhos_das_compras_publicas.py tira dos itens das compras concluídas do Portal Nacional e do Tribunal de
Contas de Minas Gerais. Processamento: `tipo_do_item` diz de que tipo é o item do pedido (camisa, calçado, luva), e `sugerir` traz a divisão das compras reais desse tipo.
A compra da própria Prefeitura de Contagem vem na frente da média dos outros órgãos. Saída: (o que varia, as partes, a origem). O tipo sem compra que sirva de base volta sem
partes, e quem preenche é a pessoa. Nenhuma divisão é escrita à mão aqui, e um teste confere isso.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

ARQUIVO = Path(__file__).parent / "dados" / "tamanhos_de_compras_publicas.json"
_ROUPA = r"camis(?:a|as|eta|etas)|blus(?:a|as|ao)|calcas?|bermudas?|jalecos?|coletes?|jaquetas?|agasalhos?|molet(?:om|ons)|uniformes?|fardas?|fardamentos?|macac(?:ao|oes)|shorts?"
# (a chave no arquivo, o que varia, o jeito do item no texto sem acento, o nome na frase da tela). Vale o primeiro que servir.
TIPOS = (("fralda_de_adulto", "tamanho", r"\bfraldas?\b.*\b(?:geriatric|adulto)", "fralda para adulto"), ("fralda_infantil", "tamanho", r"\bfraldas?\b", "fralda infantil"),
         ("roupa_de_aluno", "tamanho", rf"\b(?:{_ROUPA})\b.*\b(?:infant|bebe|crianca|juvenil|escolar|escolares|alunos?|estudant|creche)|\b(?:alunos?|estudantes?)\b.*\b(?:{_ROUPA})\b", ""),
         ("bota_de_borracha", "tamanho", r"\bgalochas?\b|\bbotas?\b[^.;]{0,60}\b(?:borracha|pvc)\b", "bota de borracha"),
         ("calcado", "tamanho", r"\b(?:botas?|botinas?|sapatos?|tenis|calcados?|coturnos?)\b", "calçado"),
         ("luva_de_borracha", "tamanho", r"\bluvas?\b[^.;]{0,40}\bborracha\b", "luva de borracha"), ("luva", "tamanho", r"\bluvas?\b", "luva"),
         ("camisa", "tamanho", r"\bcamis(?:a|as|eta|etas)\b|\bblus(?:a|as|ao)\b", "camisa e camiseta"), ("calca", "tamanho", r"\bcalcas?\b|\bbermudas?\b", "calça e bermuda"),
         ("jaleco", "tamanho", r"\bjalecos?\b", "jaleco"), ("colete", "tamanho", r"\bcoletes?\b", "colete"), ("roupa", "tamanho", rf"\b(?:{_ROUPA})\b", "roupa de trabalho"),
         ("outra_roupa", "tamanho", r"\b(?:aventa(?:l|is)|capas? de chuva|vestuarios?|maio|maios|meiao|meioes|sandalias?|chinelos?)\b", ""),
         ("caneta_de_quadro", "cor", r"\b(?:canetas?|pince(?:l|is)|marcador(?:es)?)\b.*\bquadro\b", "caneta para quadro branco"),
         ("marca_texto", "cor", r"\bmarca(?:dor)?(?: de)?[ -]?texto\b|\bcanetas?\b.*\bfluoresc", "caneta marca texto"),
         ("pincel_atomico", "cor", r"\bpince(?:l|is) atomicos?\b|\bmarcador(?:es)? permanentes?\b", "pincel atômico"),
         ("caneta", "cor", r"\bcanetas?\b.*\besferogra|^\W*canetas?\W*$", "caneta esferográfica"))
_LETRA = r"pp|p|m|g|gg|xg|xxg|xgg|eg|egg|exg|g1|g2|g3"
TAMANHO = re.compile(rf"\b(?:tamanho|tam|numeracao|numero|n[ºo°]?)\b[.:º° ]*\s*[(\"'“]*({_LETRA}|[2-6]\d)\b(?!\s*(?:cm|mm|ml|anos|/|%|,\d))")
COR = re.compile(r"\b(pret|azu|vermelh|verde|amarel|ros|laranj|rox)(?:a|o|as|os|l|is|s)?\b")
CORES = {"pret": "Preta", "azu": "Azul", "vermelh": "Vermelha", "verde": "Verde", "amarel": "Amarela", "ros": "Rosa", "laranj": "Laranja", "rox": "Roxa"}
IGUAIS = {**dict.fromkeys(("xg", "eg", "exg", "g1"), "XG"), **dict.fromkeys(("xgg", "xxg", "egg", "g2", "g3"), "XXG")}      # cada órgão chama o extra grande de um jeito
COMECO = 40                                   # o item diz o que é no começo: "cadeira com acabamento uniforme" não é uniforme
SEM_COMPRA = "Nenhuma compra pública que serve de base diz quantos de cada {}. Escreva pela lista de quem vai usar."


def simples(texto: str) -> str:
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).lower().split())


def tipo_do_item(texto: str) -> tuple[str, str, str] | None:
    """(a chave, o que varia, o nome na frase) do item que costuma ter tamanho ou cor, ou nada. O texto já vem de `simples`."""
    return next(((chave, varia, nome) for chave, varia, jeito, nome in TIPOS if (m := re.search(jeito, texto)) and m.start() <= COMECO), None)


def parte_do_texto(texto: str, chave: str, varia: str) -> str | None:
    """O tamanho ou a cor que o texto do item diz, quando ele diz um só."""
    if varia == "cor":
        achadas = {CORES[m.group(1)] for m in COR.finditer(texto)}
    else:
        achadas = {IGUAIS.get(m.group(1), m.group(1).upper()) for m in TAMANHO.finditer(texto)}
        if chave.startswith("fralda"):
            achadas = {"XG" if a == "GG" else a for a in achadas}      # na fralda, o que vem depois do G ora é GG, ora é XG
    return achadas.pop() if len(achadas) == 1 else None


@lru_cache(maxsize=1)
def medidos() -> dict[str, dict]:
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))["tipos"]


def sugerir(texto: str) -> tuple[str, dict[str, float], str] | None:
    """(o que varia, a parte de cada um, a origem). As partes vazias são do tipo que varia e não tem compra que sirva de base."""
    texto = simples(texto)
    tipo = tipo_do_item(texto)
    if tipo is None or (TAMANHO if tipo[1] == "tamanho" else COR).search(texto):
        return None
    chave, varia, nome = tipo
    achado = medidos().get(chave)
    if achado is None:
        return varia, {}, SEM_COMPRA.format(varia)
    if achado["contratos"]:
        *antes, ultimo = achado["contratos"]
        quais = f"dos contratos {', '.join(antes)} e {ultimo}" if antes else f"do contrato {ultimo}"
        pecas = f"{achado['pecas']:,}".replace(",", ".")
        return varia, achado["partes"], f"A divisão é a {quais} da Prefeitura de Contagem, de {nome}, com {pecas} unidades ao todo. Acerte pela lista de quem vai usar."
    return varia, achado["partes"], (f"A divisão é a média de {achado['compras']} compras públicas de {nome}, de {achado['orgaos']} órgãos, entre {achado['de']} e {achado['ate']}. "
                                     f"Acerte pela lista de quem vai usar.")
