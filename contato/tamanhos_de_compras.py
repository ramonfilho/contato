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
# As roupas que a lista esquecia (01/01/2027). Boné, gorro, touca, cinto e capuz ficam de fora: nenhuma das 2.423 compras publicadas deles lista dois tamanhos
_MAIS_ROUPA = (r"pijamas?|camisolas?|cuecas?|calcinhas?|sutias?|bustiers?|espartilhos?|roup(?:ao|oes)|saias?|vestidos?|ternos?|paletos?|blazers?|casacos?|sueter(?:es)?|japonas?|gandolas?|tunicas?"
               r"|togas?|becas?|boinas?|trajes?|vestimentas?|calc(?:ao|oes)|sapatilhas?|chuteiras?|regatas?|scrubs?|roupas? (?:de )?(?:intimas?|impermeave(?:l|is)|condutivas?|mergulh\w+|protecao)")
# A meia de vestir, e não a meia cana, a meia pérola nem a meia diária
_MEIA = (r"\bmeias?\b(?![ -](?:canas?|luas?|solas?|perolas?|bolas?|argolas?|canaletas?|saboneteiras?|manilhas?|mascaras?|diarias?|pens(?:ao|oes)|entradas?|folhas?|portas?|esquadrias?|calotas?|maratonas?"
         r"|horas?|bosu|lavagem|paredes?|resmas?|caixas?)\b)")
# A tinta de repor do pincel e da caneta varia na cor como eles
_TINTA = r"(?:\b(?:refil (?:de )?)?tintas? (?:(?:para|p/|de) ?)?)?"
# (a chave no arquivo, o que varia, o jeito do item no texto sem acento, o nome na frase da tela). Vale o primeiro que servir.
TIPOS = (("fralda_de_adulto", "tamanho", r"\bfraldas?\b.*\b(?:geriatric|adulto)", "fralda para adulto"), ("fralda_infantil", "tamanho", r"\bfraldas?\b", "fralda infantil"),
         ("roupa_de_aluno", "tamanho", rf"\b(?:{_ROUPA})\b.*\b(?:infant|bebe|crianca|juvenil|escolar|escolares|alunos?|estudant|creche)|\b(?:alunos?|estudantes?)\b.*\b(?:{_ROUPA})\b", ""),
         ("bota_de_borracha", "tamanho", r"\bgalochas?\b|\bbotas?\b[^.;]{0,60}\b(?:borracha|pvc)\b", "bota de borracha"),
         ("calcado", "tamanho", r"\b(?:botas?|botinas?|sapatos?|tenis|calcados?|coturnos?)\b", "calçado"),
         ("luva_de_borracha", "tamanho", r"\bluvas?\b[^.;]{0,40}\bborracha\b", "luva de borracha"), ("luva", "tamanho", r"\bluvas?\b", "luva"),
         ("camisa", "tamanho", r"\bcamis(?:a|as|eta|etas)\b|\bblus(?:a|as|ao)\b", "camisa e camiseta"), ("calca", "tamanho", r"\bcalcas?\b|\bbermudas?\b", "calça e bermuda"),
         ("jaleco", "tamanho", r"\bjalecos?\b", "jaleco"), ("colete", "tamanho", r"\bcoletes?\b", "colete"), ("roupa", "tamanho", rf"\b(?:{_ROUPA})\b", "roupa de trabalho"),
         ("outra_roupa", "tamanho", (r"\b(?:aventa(?:l|is)|capas?(?: de)? chuva|vestuarios?|maio|maios|meiao|meioes|sandalias?|chinelos?)\b"
          rf"|\b(?:{_MAIS_ROUPA})\b|{_MEIA}|\bguarda ?-? ?pos?\b"), ""),
         ("caneta_de_quadro", "cor", rf"{_TINTA}\b(?:canetas?|pince(?:l|is)|marcador(?:es)?)\b.*\bquadro\b", "caneta para quadro branco"),
         ("marca_texto", "cor", r"\bmarca(?:dor)?(?: de)?[ -]?texto\b|\bcanetas?\b.*\bfluoresc", "caneta marca texto"),
         ("pincel_atomico", "cor", rf"{_TINTA}\b(?:pince(?:l|is) atomicos?|marcador(?:es)? permanentes?)\b", "pincel atômico"),
         ("caneta", "cor", r"\bcanetas?\b.*\besferogra|^\W*canetas?\W*$", "caneta esferográfica"))
_LETRA = r"pp|p|m|g|gg|xg|xxg|xgg|eg|egg|exg|g1|g2|g3"
TAMANHO = re.compile(rf"\b(?:tamanho|tam|numeracao|numero|n[ºo°]?)\b[.:º° ]*\s*[(\"'“]*({_LETRA}|[2-6]\d)\b(?!\s*(?:cm|mm|ml|anos|/|%|,\d))")
COR = re.compile(r"\b(pret|azu|vermelh|verde|amarel|ros|laranj|rox)(?:a|o|as|os|l|is|s)?\b")
CORES = {"pret": "Preta", "azu": "Azul", "vermelh": "Vermelha", "verde": "Verde", "amarel": "Amarela", "ros": "Rosa", "laranj": "Laranja", "rox": "Roxa"}
IGUAIS = {**dict.fromkeys(("xg", "eg", "exg", "g1"), "XG"), **dict.fromkeys(("xgg", "xxg", "egg", "g2", "g3"), "XXG")}      # cada órgão chama o extra grande de um jeito
# O texto já diz o tamanho: "tamanho: médio", "tam. extra grande", "tamanho: adulto medio (m)", "tamanho: 37/38", "tamanho: 70 x 80 cm". A medida com unidade só vale depois dos dois pontos, porque
# "bordado no tamanho 10 cm x 8 cm" é do bordado. Dois tamanhos ou mais ("38 a 58", "P ao GG", "P, M e G") não são um tamanho dito, e a peça segue dividida
_LETRAS = r"(?:pp|p|m|g|gg|xg|xxg|xgg|xxl|xl|eg|egg|exg|g[1-4])"
_UM = rf"(?:(?:extra|super)[ -]?)*(?:pequen[oa]|medi[oa]|grande|{_LETRAS})\b|(?:extra|super)?(?:pequen[oa]|grande)\b"
_ABRE = r"\b(?:tamanhos?|tam)\b\.?(?: referencia)?\*? ?"
DITO = re.compile(rf"{_ABRE}[:-]? ?[(\"'“]*(?:tamanho |adulto |infantil |juvenil )*(?:{_UM}|unic[oa]\b|universal\b|regulave(?:l|is)\b|ajustave(?:l|is)\b|padrao\b|rn\b|recem[ -]nascido\b|nao aplicavel|n?\d{{1,2}}(?:[.,]5)?\b(?!\s*(?:x|/|[.,]\d|cm|mm|ml|anos|%)))"
                  rf"|{_ABRE}: ?(?:tamanho |dimens(?:ao|oes) (?:de )?|cerca de |aproximado |diametro )?(?:n[ro]?\.? ?)?(?:\d|[am]0{{0,2}}\d\b|infantil \(\d)")
_E = r" ?(?:a|ao|aos|ate|-|e|ou|,|;|/) ?(?:o )?"
VARIOS = re.compile(rf"{_ABRE}[:-]? ?[(\"'“]*(?:tamanho |adulto |infantil |do |de )*(?:(?:n[ro]?\.? ?)?\d+(?: ?(?:a|ao|ate|-|e|ou) ?(?:o )?|, )\d{{2,}}(?! ?(?:cm|mm|polegadas|ano)\b)\b"
                    rf"|(?:x|{_LETRAS}){_E}{_LETRAS}\b|(?:{_UM}){_E}(?:(?:pequen[oa]|medi[oa]|grande)\b|extra))")
# O avental de medida única, com o comprimento e a largura, e a roupa de bicho, que diz o peso dele ou o número do modelo
MEDIDO = re.compile(r"\baplicacao: gat[oa]s? de \d|\baplicacao: (?:caes|gatos)\b.*\bmodelo: (?:modelo: )?(?:numero|no) \d|\bavental\b.*\bcomprimento: ?\d.*\blargura: ?\d|\bavental\b.*\blargura: ?\d.*\bcomprimento: ?\d")
# Sob medida não se divide: das 106 compras publicadas de roupa e calçado sob medida, 7 listam quantas peças de cada tamanho. Nas de roupa comum, a mesma conta dá 1.442 de
# 7.678 (01/01/2027)
SOB_MEDIDA = re.compile(r"\bsob ?medidas?\b")
COR_DITA = re.compile(r"\bcor(?: da)?(?: tinta| carga| escrita)?: ?(?:metalica )?(?:prat|dourad|ouro|branc|marrom|cinza|violeta|incolor)")
COMECO = 40                                   # o item diz o que é no começo: "cadeira com acabamento uniforme" não é uniforme
# O item é a primeira coisa que ele nomeia (01/01/2027). "Bolinha tênis de mesa" é bolinha, "graxa para calçado" é graxa e "tomate de tamanho uniforme" é tomate. Antes do nome da peça só cabe a abertura
# de um pedido, a embalagem ou o nome do conjunto. A lista saiu das 350 mil linhas do catálogo e dos itens das compras publicadas
ANTES_DA_PECA = frozenset(("compra comprar aquisicao adquirir fornecimento registro precos futura eventual contratacao precisamos preciso confeccao confec servico servicos prestacao "
                           "item lote par pares kit kits conjunto conjuntos jogo caixa caixas pacote pacotes unidade unidades novo nova novos novas com das dos uma uns umas "
                           "epi epis equipamento protecao individual seguranca uniforme uniformes vestuario roupa roupas fardamento farda calcado calcados bota profissional social esportivo esportiva "
                           "escolar completo completa componentes tipo camisa camisas camiseta camisetas calca calcas bermuda colete jaleco luva luvas latex nitrilica nitrilico caneta canetas pincel marcador").split())
# E a peça de mesmo nome que não se veste: a luva de cano, a camisa de cilindro, a bota de Unna, o bota-fora
OUTRA_COISA = re.compile(r"tenis (?:de )?(?:mesa|campo|praia)\b|saias? de para-?choque|boinas? (?:de )?(?:polimento|dupla)|sapatilhas? (?:de cabo|descartave|hospitalar|cirurgica|pro-?pe)|sapatilhas?,.{0,15}\baco\b"
                         r"|camisas? equipamento|coletes? (?:de )?imobiliza|(?:fardamento|vestuario especial) / acessorios?, tipo: (?!luva|capa|vest|agasalho|pelerine|quepe|polaina)"
                         r"|botas?[ -](?:de )?(?:unna|fora)\b|camisas?\b.{0,12}\b(?:cilindro|compressor|motor|bloco|rolo|endoscopi\w*|lampiao|pistao)\b"
                         r"|luvas?\b.{0,45}\b(?:eletroduto|reducao|correr|corr|sold|solda|soldavel|rosca|roscavel|engate|uniao|conexao|galvanizad[ao]|galv|zincad[ao]|emenda|bucha|esgoto|defofo|cpvc|ppr|"
                         r"tubo|canaleta|condulete|valvula|bitola|dn|trator)\b|luvas?(?:[ ,-]+(?:de|em|pvc|simples|lr|azul|marrom|branca|mista|ep))*[ ,-]+(?:\d+(?:[.,/]\d+)* ?(?:mm\b|pol\b|x\b|\"|'')|nome: luva pvc|\d+/\d+)")
SEM_COMPRA = "Nenhuma compra pública que serve de base diz quantos de cada {}. Escreva pela lista de quem vai usar."


def simples(texto: str) -> str:
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).lower().split())


def tipo_do_item(texto: str) -> tuple[str, str, str] | None:
    """(a chave, o que varia, o nome na frase) do item que costuma ter tamanho ou cor, ou nada. O texto já vem de `simples`."""
    return next(((chave, varia, nome) for chave, varia, jeito, nome in TIPOS if (m := re.search(jeito, texto)) and m.start() <= COMECO and _e_a_peca(texto, m.start())), None)


def _e_a_peca(texto: str, onde: int) -> bool:
    """A palavra que começa em `onde` é o próprio item, e não o uso, a parte ou a qualidade de outro."""
    return not OUTRA_COISA.match(texto, onde) and all(p in ANTES_DA_PECA for p in re.findall(r"[a-z]{3,}", texto[:onde]))


def _ja_dito(texto: str, varia: str) -> bool:
    """O texto já diz o tamanho ou a cor, ou a peça é feita sob medida. Quem lista vários tamanhos ainda precisa dizer quantos de cada."""
    if varia == "cor":
        return bool(COR.search(texto) or COR_DITA.search(texto))
    return not VARIOS.search(texto) and any(jeito.search(texto) for jeito in (TAMANHO, DITO, MEDIDO, SOB_MEDIDA))


def varia(texto: str) -> bool:
    """O item se divide em tamanhos ou cores. A tela tira do pedido de antes a sugestão do item que não se divide."""
    return sugerir(texto) is not None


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
    if tipo is None or _ja_dito(texto, tipo[1]):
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
