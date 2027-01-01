"""A conta que acha, nas compras publicadas, o detalhe que separa os preços de cada item do Catálogo Federal (01/01/2027).

Para que serve: "pilha" não diz se é AA ou AAA, e as duas têm preços diferentes. Quem diz que detalhe separa o preço são as compras do mesmo item, com o texto e o valor. Nenhum modelo de IA entra.
Quem chama: scripts/detalhes_do_preco.py, fora da hora do pedido. Quem usa o resultado: contato/detalhe_do_preco.py, que faz a pergunta do Novo pedido.

Entrada: as linhas da base de preços (preco_de_compra_concluida) e as descrições do Catálogo Federal, que dizem quais rótulos cada nome tem (CAPACIDADE, TAMANHO, TIPO) e com que valores.
O que acontece:
1- A compra é do item quando o texto dela começa pelo nome dele no Catálogo. O nome mais comprido ganha: BOLA DE TÊNIS DE MESA, e não BOLA DE TÊNIS.
2- Do texto saem só seis coisas: medida, tamanho, tipo, número, cor e material (grupo). Aplicação e característica ficam de fora.
3- O que engana sai antes da conta: a unidade de venda é uma só por item, a mais comum, e a caixa de 100 não se compara com a avulsa. A compra repetida conta uma vez. O preço antigo é corrigido pelo IPCA.
4- A mesma medida em duas unidades, 6 pol e 15 cm, é um valor só (juntas). Para cada valor do detalhe, o preço do meio das compras que o dizem é comparado com o das que dizem outro valor. A compra que não diz nada do detalhe fica fora dos dois lados.
5- A diferença só vale quando aparece também nas compras pequenas e nas grandes, nas antigas e nas novas, e em cada fonte (CORTES). Assim a quantidade e o ano não passam por detalhe.
6- Por último entra a limpeza (LIMPEZA): a pergunta que saiu na leitura fica com "sai", e as respostas iguais são juntadas antes de refazer a conta.
Saída: por item, os dois detalhes que mais separam o preço, com os valores, quantas compras cada um tem e os preços do meio. Nenhum nome de órgão nem de empresa.
Como se prova: tests/test_conta_dos_detalhes.py."""
from __future__ import annotations

import datetime as dt
import functools
import json
import math
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from typing import Any, NamedTuple

from contato import busca_de_precos
from contato.compras_por_item import SEM_ACENTO, palavras
from contato.detalhe_do_preco import ARQUIVO, EM_PALAVRA, MUDA_O_PRECO, igualado
from contato.medida_que_falta import ARTIGO, LETRAS_DE_TAMANHO, partes

COMPRAS, ORGAOS = 20, 5        # o mínimo de cada lado da comparação: compras diferentes, e órgãos diferentes
NO_CORTE = 5                   # o mínimo de cada lado dentro de cada metade dos CORTES. Com menos, aquela metade não diz nada
FICA_DA_DIFERENCA = .5         # quanto da diferença tem de sobrar em cada metade
ACASO = 4                      # quantos desvios a diferença tem de estar longe do que o sorteio daria
COBREM = .5                    # as respostas mostradas têm de cobrir metade das compras que dizem o detalhe. FRUTA tem centenas de tipos, e a pergunta com oito não ajuda
RESPOSTAS = 8                  # quantos valores a pergunta mostra, os mais comprados
ITENS = 2                      # em quantos itens do Catálogo, no mínimo, cada resposta tem de estar
IGUAIS = .025                  # duas medidas que diferem até isto são a mesma: 5 pol e 13 cm, 8 pol e 20 cm
QUASE_O_MESMO = 1.25           # comprimentos que vão do menor ao maior em menos disto não se perguntam
ESPALHA, SOBEM = 1.5, .8       # comprimentos que vão do menor ao maior em menos de 1,5 vez só se perguntam quando o maior é o mais caro em 8 de cada 10 pares
LONGE = {"lado": 8, "comprimento": 50}      # quantas vezes a altura ou a largura, e o comprimento, podem ficar longe do meio. Mais que isso é erro de unidade
_CANO = re.compile(r"(?:tubo|cano|luva (?:conexao|eletroduto)|te\b|joelho|curva|registro|conexao|adaptador|cotovelo|bucha|valvula|niple|uniao|cap\b|plugue?|torneira|flange|mangueira|eletroduto|reducao|tampao)")
_LIGAM = frozenset(["de", "do", "da", "dos", "das", "para", "p", "a", "o", "em", "e", "tipo"])
_DE_MUITAS_COISAS = re.compile(r"(?:acessorios?|pecas?|componentes?|equipamentos?|utensilios?|materia(?:l|is) (?:especia|fisiot|pedag|para|p/|uso)|brindes?|brinquedos? em|produtos?|artigos?|outros|instrumentos? (?:musical|uso)|conjunto uso)\b")
COMECO = 120                   # o nome do item está no começo do texto
DE_MEDIDA = frozenset(ARTIGO) | {"dimensoes", "dimensao", "profundidade", "potencia", "corrente", "circunferencia", "area", "vazao", "amperagem", "volume"}
DE_TAMANHO, DE_TIPO, DE_NUMERO = frozenset(["tamanho", "formato"]), frozenset(["tipo", "modelo"]), frozenset(["numero", "numeracao"])
DE_COR, DE_MATERIAL = frozenset(["cor"]), frozenset(["material"])
_NAO_DIZ = re.compile(r"(?:nao(?!tecid)|sem(?!i)|outr|divers|variad|sortid|adefinir|aescolh|ccor|comcor|deacord|acord|conform|cores)")      # COR: DIVERSAS e MATERIAL: NÃO APLICÁVEL não dizem qual
_BASE = {"mm": (1, "mm"), "cm": (10, "mm"), "m": (1000, "mm"), "mt": (1000, "mm"), "mts": (1000, "mm"), "metro": (1000, "mm"), "metros": (1000, "mm"), "pol": (1, "pol"), "polegada": (1, "pol"), "polegadas": (1, "pol"), '"': (1, "pol"),
         "ml": (1, "ml"), "l": (1000, "ml"), "lt": (1000, "ml"), "lts": (1000, "ml"), "litro": (1000, "ml"), "litros": (1000, "ml"), "mg": (1, "mg"), "g": (1000, "mg"), "gr": (1000, "mg"),
         "kg": (1e6, "mg"), "v": (1, "v"), "volts": (1, "v"), "volt": (1, "v"), "vca": (1, "v"), "w": (1, "w"), "watts": (1, "w"), "kw": (1000, "w"), "btu": (1, "btu"), "btus": (1, "btu"), "btu/h": (1, "btu")}
DE_CONTAR = frozenset(["un", "unidade", "unidades", "fl", "fls", "folha", "folhas"])      # LIVRO ATA, QUANTIDADE FOLHAS: 100, 100 UN e 100 FL são o mesmo
# a mesma medida em duas unidades: {unidade: as outras em que ela se escreve, e quantas vezes}. CV e HP são a potência do motor, e 2% é 20 mg/ml
_EM_COMUM: dict[str, tuple[tuple[str, float], ...]] = {
    "pol": (("mm", 25.4),), "micra": (("mm", .001),), "micron": (("mm", .001),), "watt": (("w", 1),), "cv": (("w", 735.5),), "hp": (("w", 745.7),), "kv": (("v", 1000),), "kva": (("va", 1000),),
    "ah": (("mah", 1000),), "a": (("ma", 1000),), "tb": (("mb", 1e6),), "gb": (("mb", 1000),), "mcg": (("mg", .001),), "mcg/ml": (("mg/ml", .001),), "mcg/g": (("mg/g", .001),), "%": (("mg/ml", 10), ("mg/g", 10)),
    "cm3": (("ml", 1),), "cc": (("ml", 1),), "m3": (("ml", 1e6),), "l/min": (("l/h", 60),)}
_FISICAS = frozenset(u for _, u in _BASE.values()) | frozenset(_EM_COMUM)      # 2 RODÍZIOS e 300 KG/H não emprestam a unidade ao número sozinho
# o que as compras separam e não faz sentido perguntar: a cor do forno de micro-ondas vem com o modelo (01/01/2027)
# e o modelo do cateter de hemodinâmica mistura o nome de um balão com o furo de outro
FORA = {"FORNO MICROONDAS": frozenset(["COR"]), "CATETER P/ HEMODINÂMICA": frozenset(["MODELO"])}
# as perguntas que duas leituras, feitas uma sem ver a outra, mandaram tirar, e as respostas que as duas disseram ser a mesma (01/01/2027). Vale para todos os códigos do item
LIMPEZA = ARQUIVO.with_name("limpeza_das_perguntas.json")
_UM_NUMERO = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,/]\d+)?"
_UNIDADE = r"[a-z\"%][a-z\"/]*\d?"
_MEDIDA = re.compile(rf"^(?:cerca(?: de)?|aproximad\w*(?: de)?|minim\w*(?: de)?|maxim\w*(?: de)?|ate|n[o.]*)?\s*((?:{_UM_NUMERO})(?:\s*(?:{_UNIDADE})?\s*(?:x|a|ate|e|-)\s*(?:{_UM_NUMERO}))*)\s*({_UNIDADE})?(?!\d)")
_FRACAO = re.compile(r"\b(\d+)\s+([1357])/(2|4|8|16)\b")       # 4 1/2 pol
_SOLTA = re.compile(rf"(?<![\w.,/])({_UM_NUMERO})\s*(mm|cm|m|mts?|metros?|pol|ml|lts?|l|litros?|mg|gr?|kg|v|volts?|w|watts|kw|btus?(?:/h)?)(?![a-z0-9/])")
_DIMENSOES = re.compile(r"\d\s*(?:mm|cm|m)?\s*x\s*\d")
# "pacote com 100", "cx c/ 50", "pct 10": o preço "da unidade" é o de um punhado dela
_PUNHADO = re.compile(r"\b(?:pacotes?|pcte?s?|pc?t|cx|caixas?|cartelas?|blister|kits?|embalagem|embalagens|emb|fardos?|resmas?|conjuntos?|jogos?|estojos?|duzias?|centos?|milheiros?|rolos?)\b\W*(?:com|c/|de|c)?\W*\d+|\bc/\s*\d+\s*(?:un|pc|pec|folh|fls)")
_EMBALAGENS = frozenset("caixa pacote embalagem fardo saco kit conjunto frasco galao galão lata balde rolo tubo ampola bloco cartela bobina resma estojo pote envelope bisnaga jogo cento centena duzia milheiro engradado display".split())
_CONTEUDO = re.compile(r"(\d[\d.,]*)\s*([a-z]*)")


class Compra(NamedTuple):
    orgao: int
    dia: dt.date
    quantidade: float
    preco: float                 # de uma unidade, já corrigido
    unidade: str
    do_tribunal: bool
    detalhes: dict[str, Any]     # {rótulo: a chave do valor}


class Nome(NamedTuple):
    """Um nome do Catálogo e o que os itens dele dizem."""
    nome: str
    rotulos: re.Pattern[str]                     # todos os rótulos do nome, para saber onde acaba o valor de cada um
    como_escrito: dict[str, str]                 # {rótulo sem acento e sem espaço: como o Catálogo o escreve}, só os que contam
    valores: dict[str, dict[str, str]]           # {rótulo: {valor sem acento e sem espaço: como o Catálogo o escreve}}, dos que são palavra
    unidades: dict[str, str]                     # {rótulo de medida: a unidade de quase todos}, para o valor escrito sem ela
    usadas: dict[str, frozenset[str]]            # {rótulo de medida: as unidades que o Catálogo usa nele}
    sempre: frozenset[str]                       # os rótulos que ao menos um em cada 20 itens usa
    sozinhos: dict[str, str]                     # {família da unidade, "cor" ou "material": o único rótulo que a usa}: "15 l" só pode ser a capacidade, e "madeira" pode ser o material do cabo


def _simples(texto: str) -> str:
    return texto.lower().translate(SEM_ACENTO).replace("²", "2").replace("³", "3").replace("”", '"').replace("º", "o").replace("°", "o")


def _colado(texto: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _simples(texto))


def _chave(rotulo: str, valor: str) -> str:
    """O valor que é palavra, sem acento e sem espaço. Vazio para a cor ou o material que não diz qual."""
    if grupo(rotulo) not in EM_PALAVRA:
        return _colado(valor)
    chave = _colado(igualado(valor))
    return "" if _NAO_DIZ.match(chave) else chave


@functools.lru_cache(maxsize=None)
def grupo(rotulo: str) -> str:
    """medida, tamanho, tipo, número, cor ou material. Vazio para o rótulo que não conta, como APLICAÇÃO."""
    primeira = (_simples(rotulo).split() or [""])[0]
    for nome, quais in (("medida", DE_MEDIDA - DE_TAMANHO), ("tamanho", DE_TAMANHO), ("tipo", DE_TIPO), ("numero", DE_NUMERO), ("cor", DE_COR), ("material", DE_MATERIAL)):
        if primeira in quais:
            return "" if "referencia" in _simples(rotulo) or "registro" in _simples(rotulo) else nome
    return ""


def _base(unidade: str) -> tuple[float, str]:
    """Quantas vezes a menor unidade da família cabe nesta. A que não é das comuns fica no singular: 25 peças, 25 peça."""
    return _BASE.get(unidade) or (1, "" if unidade in DE_CONTAR else unidade[:-1] if len(unidade) > 3 and unidade.endswith("s") else unidade)


def _numero(escrito: str) -> float | None:
    cima, _, baixo = escrito.partition("/")
    if "," in cima or re.fullmatch(r"\d{1,3}(\.\d{3})+", cima):
        cima = cima.replace(".", "").replace(",", ".")
    if baixo and not (baixo in ("2", "4", "8", "16", "32", "64") and cima.isdigit() and int(cima) < int(baixo)):      # 3/4 é fração de polegada, e 23/8 é o código de um grampo
        return None
    try:
        return float(cima) / (float(baixo.replace(",", ".")) if baixo else 1)
    except (ValueError, ZeroDivisionError):
        return None


def medida(valor: str, de_costume: str = "", do_rotulo: frozenset[str] = frozenset()) -> tuple[tuple[float, ...], str, str] | None:
    """O que a medida é, para "100 L", "100" e "100 litros" serem a mesma: (os números na menor unidade, a unidade, "x" ou "a" entre eles). None quando o valor não começa por número.
    `do_rotulo` são as unidades que o Catálogo usa neste rótulo. A palavra que vem depois do número e não é unidade não conta: "2,74 a seguir"."""
    limpo = _FRACAO.sub(lambda f: f"{int(f[1]) + int(f[2]) / int(f[3]):g}".replace(".", ","), _simples(valor).strip())
    achado = _MEDIDA.match(limpo)
    if not achado or re.match(r"\s?[/.\-]\s?\d|\s*[a-z]{1,2}\d", limpo[achado.end():]):      # 185 R14 e 175/70 são o código de um pneu, e não uma medida
        return None
    vezes, unidade = _base(achado[2] if achado[2] in _BASE or achado[2] in do_rotulo else de_costume)
    numeros = [_numero(n) for n in re.findall(_UM_NUMERO, achado[1])]
    if any(n is None for n in numeros):
        return None
    return tuple(round(n * vezes, 3) for n in numeros if n is not None), unidade, "" if len(numeros) < 2 else "x" if "x" in achado[1] else "a"


def do_catalogo(itens: Iterable[tuple[str, str]]) -> dict[tuple[str, ...], Nome]:
    """{as palavras do nome: Nome}, de (nome padrão, descrição) de cada item de material ativo."""
    por_nome: dict[str, list[dict[str, str]]] = defaultdict(list)
    for nome, descricao in itens:
        por_nome[nome].append(partes(descricao)[1])
    saida: dict[tuple[str, ...], Nome] = {}
    for nome, linhas in sorted(por_nome.items()):
        chave, todos = tuple(palavras(nome)), {r for l in linhas for r in l}
        if not chave or not any(grupo(r) for r in todos):
            continue
        valores: dict[str, dict[str, str]] = {}
        unidades, usadas, familias, como, vezes = {}, {}, defaultdict(set), {}, Counter(r for l in linhas for r in l)
        for rotulo in sorted(todos):
            ditos = [l[rotulo] for l in linhas if l.get(rotulo)]
            if not grupo(rotulo) or not ditos:
                continue
            medidas = [_MEDIDA.match(_simples(d).strip()) for d in ditos]
            em_numero = sum(m is not None for m in medidas) * 2 >= len(ditos)
            if grupo(rotulo) == "medida" and not em_numero:      # o rótulo de medida que o Catálogo preenche com palavra
                continue
            como[_colado(rotulo)] = rotulo
            costume = Counter(m[2] for m in medidas if m and m[2]).most_common(1)
            if grupo(rotulo) in EM_PALAVRA:
                if vezes[rotulo] * 20 >= len(linhas):
                    familias[grupo(rotulo)].add(rotulo)
            elif em_numero and grupo(rotulo) != "tipo":
                unidades[rotulo] = costume[0][0] if costume and costume[0][1] * 2 >= sum(m is not None for m in medidas) else ""      # BOTA, TAMANHO: 40, e um item só com 40 CM
                usadas[rotulo] = frozenset(m[2] for m in medidas if m and m[2])
                if vezes[rotulo] * 20 >= len(linhas):
                    familias[_base(unidades[rotulo])[1]].add(rotulo)
            escritos = Counter(ditos)
            valores[rotulo] = {k: d for d in sorted(escritos, key=lambda d: (escritos[d], d)) if (k := _chave(rotulo, d))}      # de dois jeitos de escrever o mesmo, fica o mais comum
        if como and chave not in saida:
            padrao = "|".join(r"\s*".join(map(re.escape, _simples(r).split())) for r in sorted(todos, key=len, reverse=True))
            saida[chave] = Nome(nome, re.compile(rf"(?:(?P<virgula>[,;]\s*)|(?<![a-z0-9]))(?P<rotulo>{padrao})(?P<pontos>\s*:)?(?![a-z0-9]*:)"), como, valores, unidades, usadas, frozenset(r for r in todos if r and vezes[r] * 20 >= len(linhas)),
                                {f: next(iter(r)) for f, r in familias.items() if f and len(r) == 1})
    return saida


def de_quem_e(texto: str, nomes: dict[tuple[str, ...], Nome], mais_comprido: int = 8) -> tuple[str, ...] | None:
    """O nome do Catálogo pelo qual o texto começa, o mais comprido."""
    ditas = tuple(palavras(texto[:COMECO]))[:mais_comprido]
    return next((ditas[:n] for n in range(len(ditas), 0, -1) if ditas[:n] in nomes), None)


def _palavra_conhecida(rotulo: str, valor: str, conhecidos: dict[str, str]) -> str | None:
    """O valor do Catálogo pelo qual este começa, o mais comprido. O texto de outras linhas pode vir colado no fim."""
    colado = _chave(rotulo, valor[:120])
    return next((colado[:n] for n in range(len(colado), 0, -1) if colado[:n] in conhecidos), None)


def detalhes(texto: str, n: Nome, so_com_rotulo: bool = False) -> dict[str, Any]:
    """{rótulo: a chave do valor} do que a compra diz. Vale o rótulo escrito (CAPACIDADE 100 L). `so_com_rotulo` é para o texto livre que começa por um nome de uma palavra só: "caixa" também começa
    "caixa de cola com 6 potes de 23 g". Sem rótulo nenhum, vale a medida que só pode ser de um deles, e o valor do Catálogo que está no texto."""
    limpo = _simples(texto)
    achados = [m for m in n.rotulos.finditer(limpo) if m["pontos"] or m["virgula"]]
    saida: dict[str, Any] = {}
    for k, m in enumerate(achados):
        proximo = achados[k + 1].start() if k + 1 < len(achados) else len(limpo)
        rotulo, valor = n.como_escrito.get(_colado(m["rotulo"])), limpo[m.end():proximo].strip(" ,.;:")
        if not rotulo or not valor or rotulo in saida:
            continue
        chave = (medida(valor, n.unidades[rotulo], n.usadas[rotulo]) if rotulo in n.unidades else None) or _palavra_conhecida(rotulo, valor, n.valores.get(rotulo, {}))
        if chave:
            saida[rotulo] = chave
    if achados or so_com_rotulo:
        return saida
    if not _DIMENSOES.search(limpo):
        por_familia: dict[str, set[Any]] = defaultdict(set)
        for numero, unidade in _SOLTA.findall(limpo):
            if chave := medida(f"{numero} {unidade}"):
                por_familia[chave[1]].add(chave)
        saida.update({n.sozinhos[f]: next(iter(c)) for f, c in por_familia.items() if f in n.sozinhos and len(c) == 1})
    do_texto, da_cor, do_nome = re.findall(r"[a-z0-9]+", limpo), re.findall(r"[a-z0-9]+", igualado(texto)), _colado(igualado(n.nome))
    for rotulo, conhecidos in n.valores.items():
        qual = grupo(rotulo)
        if qual == "medida" or qual in EM_PALAVRA and n.sozinhos.get(qual) != rotulo:
            continue
        ditas = da_cor if qual in EM_PALAVRA else do_texto
        # de uma a quatro palavras seguidas do texto. A letra sozinha só conta depois da palavra tamanho ou número
        casam = {(k, k + q) for k in range(len(ditas)) for q in range(1, 5) if "".join(ditas[k:k + q]) in conhecidos and k + q <= len(ditas)
                 and (len("".join(ditas[k:k + q])) > 1 or k and re.match(r"tam|n[o]?$|numero", ditas[k - 1]))}
        inteiros = {"".join(ditas[a:b]) for a, b in casam if not any((c, d) != (a, b) and c <= a and b <= d for c, d in casam)}
        if qual in EM_PALAVRA:      # SACO PLÁSTICO: o plástico é do nome, e a compra não disse o material
            inteiros = {i for i in inteiros if i not in do_nome}
        if len(inteiros) == 1:
            valor = inteiros.pop()      # o 18 do texto livre é o mesmo 18 do texto com rótulo
            saida[rotulo] = (medida(conhecidos[valor], n.unidades[rotulo], n.usadas[rotulo]) if rotulo in n.unidades else None) or valor
    return saida


def unidade_de_venda(escrita: str | None, texto: str) -> str | None:
    """Em que a compra foi vendida: "unidade", "quilo" ou "100 un", para a caixa, o pacote e o fardo de 100. None quando a embalagem não diz quantas traz, ou quando a unidade é um punhado."""
    limpa = _simples(escrita or "").strip()
    achado = _CONTEUDO.search(limpa)
    numero = _numero(achado[1].rstrip(".,")) if achado else None
    if achado and numero and re.match(r"[a-z]", limpa):
        return None if numero == 1 and achado[2] in ("un", "") and limpa.split()[0] in _EMBALAGENS else f"{numero:g} {achado[2] or 'un'}"
    nome = busca_de_precos.unidade(re.sub(r"[\d.,]+", " ", limpa))
    if nome is None or _simples(nome).split()[0] in _EMBALAGENS or _simples(nome) in _EMBALAGENS:
        return None
    return None if nome in ("unidade", "par") and _PUNHADO.search(_simples(texto)) else nome


def sem_repetidas(compras: Iterable[tuple[str, Compra]]) -> list[Compra]:
    """Uma vez só a compra que aparece de novo: no mesmo órgão, com o mesmo texto e o mesmo preço, ou nas duas fontes, com o mesmo texto, o mesmo preço e a mesma quantidade."""
    ja: set[Any] = set()
    saida = []
    for texto, c in compras:
        colado = _colado(texto)[:80]
        chaves = {(c.orgao, colado, c.preco), ("", colado, c.preco, c.quantidade)}
        if ja.isdisjoint(chaves):
            saida.append(c)
        ja |= chaves
    return saida


def _meio(compras: list[Compra]) -> float:
    return busca_de_precos.da_moeda(busca_de_precos.meio([c.preco for c in compras]) or 0.0) or .0001


def _vezes(com: list[Compra], sem: list[Compra]) -> float:
    """Quantas vezes o preço do meio de um lado é o do outro, com sinal: 1,5 e 1/1,5."""
    return _meio(com) / _meio(sem)


CORTES: tuple[Callable[[Compra], Any], ...] = (lambda c: c.quantidade, lambda c: c.dia, lambda c: c.do_tribunal)


def _aguenta(com: list[Compra], sem: list[Compra]) -> bool:
    """A diferença continua, do mesmo lado e com pelo menos metade do tamanho, nas compras pequenas e nas grandes, nas antigas e nas novas, e nas duas fontes."""
    inteira = _vezes(com, sem)
    for corte in CORTES:
        ordem = sorted(corte(c) for c in [*com, *sem])
        do_meio = ordem[len(ordem) // 2]
        for lado in (True, False):
            a, b = ([c for c in x if (corte(c) < do_meio) is lado] for x in (com, sem))
            if len(a) < NO_CORTE or len(b) < NO_CORTE:
                continue
            vezes = _vezes(a, b)
            if inteira >= 1 and vezes < 1 + (inteira - 1) * FICA_DA_DIFERENCA or inteira < 1 and 1 / vezes < 1 + (1 / inteira - 1) * FICA_DA_DIFERENCA:
                return False
    return True


def _basta(compras: list[Compra]) -> bool:
    return len(compras) >= COMPRAS and len({c.orgao for c in compras}) >= ORGAOS


def _nao_e_acaso(com: list[Compra], sem: list[Compra]) -> bool:
    """A conta de Mann-Whitney, com um preço por órgão de cada lado: um órgão que compra muito não faz diferença sozinho. Com ACASO em 4, sorteando os detalhes entre as compras quase nenhum passa."""
    lados = []
    for compras in (com, sem):
        de_cada: dict[int, list[float]] = defaultdict(list)
        for c in compras:
            de_cada[c.orgao].append(c.preco)
        lados.append([busca_de_precos.meio(p) or 0.0 for p in de_cada.values()])
    a, b = lados
    ordem = sorted([*a, *b])
    lugar = sum((bisect_left(ordem, p) + bisect_right(ordem, p) + 1) / 2 for p in a)
    return abs(lugar - len(a) * (len(a) + len(b) + 1) / 2) >= ACASO * math.sqrt(len(a) * len(b) * (len(a) + len(b) + 1) / 12)


def _tamanho(valor: Any) -> dict[str, tuple[float, ...]]:
    """{unidade: os números nela}: 6 pol são 152,4 mm. Vazio para o que não é medida e para o número sem unidade."""
    if not isinstance(valor, tuple) or not valor[1]:
        return {}
    return {valor[1]: valor[0]} | {comum: tuple(n * vezes for n in valor[0]) for comum, vezes in _EM_COMUM.get(valor[1], ())}


def _mesma(a: Any, b: Any) -> float | None:
    """Quanto as duas diferem, quando são a mesma medida: 6 pol e 15 cm, ou 2,1 m e 2,128 m. None quando não são."""
    if not isinstance(a, tuple) or not isinstance(b, tuple) or a[2] != b[2] or len(a[0]) != len(b[0]):
        return None
    de_a, de_b = _tamanho(a), _tamanho(b)
    for unidade in sorted(de_a.keys() & de_b.keys()):
        longe = max(abs(m - n) / (max(m, n) or 1) for m, n in zip(de_a[unidade], de_b[unidade], strict=True))
        if longe <= IGUAIS:
            return longe
    return None


def _escrito(valor: Any) -> tuple[float, ...]:
    """Os números como a pessoa os escreve: 15, e não 150, em 15 cm."""
    return tuple(round(n / _escala(valor)[0], 3) for n in valor[0])


def _outro_preco(a: list[Compra], b: list[Compra]) -> bool:
    return _basta(a) and _basta(b) and _nao_e_acaso(a, b)


def juntas(dizem: dict[Any, list[Compra]], de_medida: bool, cano: bool = False) -> dict[Any, list[Compra]]:
    """Os valores que são a mesma medida ficam num só, o que mais compras dizem. No `cano`, polegada e milímetro não se juntam quando os preços são outros (_outro_preco): 25 mm é a bitola de 3/4, e não a de 1 pol.
    O número sem unidade é o da medida que o tem em milímetros (160 é 16 cm) ou, quando só uma o tem, o da que se escreve com ele (6 é 6 pol, se não há 6 mm). O que não se sabe de qual é não diz a medida, e sai."""
    saida: dict[Any, list[Compra]] = {}
    for valor in sorted(dizem, key=lambda v: (-len(dizem[v]), str(v))):
        perto = [(longe, str(v), v) for v in saida if (longe := _mesma(valor, v)) is not None and (not cano or valor[1] == v[1] or not _outro_preco(dizem[valor], saida[v]))]
        fica = min(perto)[2] if perto else valor
        saida[fica] = [*saida.get(fica, []), *dizem[valor]]
    medidas = [v for v in saida if isinstance(v, tuple) and v[1] in _FISICAS]
    sem_unidade = [v for v in saida if isinstance(v, tuple) and not v[1]]
    if not de_medida or sum(len(saida[v]) for v in medidas) < sum(len(saida[v]) for v in sem_unidade):
        return saida
    for valor in sem_unidade:
        iguais = [v for v in medidas if v[2] == valor[2] and len(saida[v]) >= COMPRAS]
        em_mm = [v for v in iguais if v[1] == "mm" and v[0] == valor[0] and _escrito(v) != valor[0]]
        com_ele = [v for v in iguais if _escrito(v) == valor[0]]
        compras = saida.pop(valor)
        if em_mm and not com_ele:
            saida[em_mm[0]] = [*saida[em_mm[0]], *compras]
        elif len(com_ele) == 1 and not em_mm and not _outro_preco(compras, saida[com_ele[0]]):
            saida[com_ele[0]] = [*saida[com_ele[0]], *compras]
    return saida


_NADA = re.compile(r"(?:adefinir|nao(?:aplic|inform|const|especif|defin)|variad[oa]|divers|sortid|outr[oa]s|aescolh|conforme(?!idade)|deacordo|qualquer|semespecif)")
_ACABA_NO_MEIO = re.compile(r"(?:[-/,:;(+]|\b(?:de|da|do|das|dos|com|c/|p/|para|em|ou|por|sem|no|na|ao)|\S+ \S+ (?:a|e|o)|[a-z]{3} (?!hd|sp|gb|tb|mb|kg|ml|mm|cm|cv|hp|kv|gg|pp|xg)(?:[b-df-hj-np-tv-z]{2}|m))$")
LETRAS_DO_CATALOGO = 49      # o Catálogo corta o valor na letra 50, e às vezes ela é um espaço


def diz_algo(dito: str) -> bool:
    """Falso para a resposta que não diz nada: a definir, diversos, variado."""
    return bool(_colado(dito)) and not _NADA.match(_colado(dito))


def inteira(dito: str) -> bool:
    """Falso para a resposta cortada no meio (20 a/) e para a que é a ficha de um produto, com três coisas ou mais (carta/ofício/a4). Ninguém responde com ela."""
    if len(dito) >= LETRAS_DO_CATALOGO or _ACABA_NO_MEIO.search(dito.lower()) or ":" in dito or " . " in dito or dito.count("(") != dito.count(")"):
        return False
    return len(re.split(r"[,;/+]", re.sub(r"\d[.,/]\d|\b[pc]/", "", dito.lower()))) < 3


def _o_que_e(dito: str) -> str:
    """O que a resposta em palavra é, para GIRATÓRIA e GIRATÓRIO, DE SOBREPOR e SOBREPOR, BIVOLT e 110/220 V serem a mesma. COM e SEM ficam."""
    limpo = re.sub(r"\boleo diesel\b", "diesel", re.sub(r"\bc/", "com ", igualado(dito)))
    if re.search(r"\bbivolt\b|^(?:110|115|127)\s*(?:v\s*)?(?:/|a|e|ou)\s*220\s*v?$", limpo):
        return "bivolt"
    return " ".join(re.sub(r"o$", "a", p.removesuffix("s")) if len(p) > 3 else p for p in re.findall(r"[a-z0-9]+", limpo) if p not in _LIGAM)


def _por_palavra(dizem: dict[Any, list[Compra]], escrito: dict[Any, str], rotulo: str) -> dict[Any, list[Compra]]:
    """As respostas em palavra que são a mesma ficam numa só, a que mais compras dizem. Na quantidade, 2 e 2 RODÍZIOS também são a mesma."""
    conta = _simples(rotulo).startswith("quantidade")
    saida: dict[Any, list[Compra]] = {}
    de: dict[str, Any] = {}
    for valor in sorted(dizem, key=lambda v: (-len(dizem[v]), str(v))):
        if isinstance(valor, tuple):
            fica = de.setdefault(f"{valor[0]}{valor[2]}", valor) if conta and valor[1] not in _FISICAS else valor
        else:
            fica = de.setdefault(_o_que_e(escrito[valor]), valor)
        saida[fica] = [*saida.get(fica, []), *dizem[valor]]
    return saida


def no_catalogo(itens: Iterable[tuple[str, str]], nomes: dict[tuple[str, ...], Nome]) -> dict[tuple[str, ...], dict[str, Counter]]:
    """{as palavras do nome: {rótulo: {valor: quantos itens do Catálogo o dizem}}}."""
    saida: dict[tuple[str, ...], dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for nome, descricao in itens:
        if (chave := tuple(palavras(nome))) in nomes:
            for rotulo, valor in detalhes(descricao, nomes[chave]).items():
                saida[chave][rotulo][valor] += 1
    return {chave: dict(r) for chave, r in saida.items()}


def _respostas(dizem: dict[Any, list[Compra]], n: Nome | None, rotulo: str, itens: Counter) -> tuple[dict[Any, list[Compra]], int]:
    """(as compras de cada valor que serve de resposta, quantas compras dizem alguma coisa). O valor que um item só do Catálogo diz não serve: a diferença de preço é a daquele produto, e não a do
    detalhe. Foi o que fez a pergunta do fertilizante e a da lanterna (conferência de 01/01/2027)."""
    escrito = {v: por_extenso(v, n.valores.get(rotulo) if n else None) for v in dizem}
    dizem = {v: cs for v, cs in dizem.items() if diz_algo(escrito[v])}
    todas = sum(map(len, dizem.values()))
    juntadas = _por_palavra(juntas(dizem, grupo(rotulo) == "medida", bool(n and _CANO.match(_simples(n.nome)))), escrito, rotulo)
    if grupo(rotulo) == "medida":
        juntadas = _sem_o_absurdo(juntadas, rotulo)
    if n:
        dela = {id(c): v for v, cs in juntadas.items() for c in cs}
        quantos: Counter = Counter()
        for v, cs in dizem.items():
            if (fica := dela.get(id(cs[0]))) is not None:
                quantos[fica] += itens[v]
        do_nome = set(_o_que_e(n.nome).split())      # SAPATO SEGURANÇA, TIPO: SAPATO DE SEGURANÇA não diz o tipo
        juntadas = {v: cs for v, cs in juntadas.items() if quantos[v] >= ITENS and (isinstance(v, tuple) or not do_nome.issuperset(_o_que_e(escrito[v]).split()))}
    return {v: cs for v, cs in juntadas.items() if inteira(escrito[v])}, todas


def _sem_o_absurdo(dizem: dict[Any, list[Compra]], rotulo: str) -> dict[Any, list[Compra]]:
    """Sai o comprimento que só pode ser erro de unidade, como a mesa de 740 m de altura, e o número sozinho, quando as outras respostas têm unidade."""
    medidos = {v: t[0] for v in dizem if (t := _tamanho(v).get("mm")) and len(t) == 1 and t[0]}
    com_unidade = sum(len(cs) for v, cs in dizem.items() if isinstance(v, tuple) and v[1])
    if com_unidade * 2 > sum(map(len, dizem.values())):
        dizem = {v: cs for v, cs in dizem.items() if isinstance(v, tuple) or not v.isdigit()}
    if not medidos:
        return dizem
    do_meio = busca_de_precos.meio([m for v, m in medidos.items() for _ in dizem[v]]) or 1
    longe = LONGE["comprimento" if _simples(rotulo).startswith("comprimento") else "lado"]
    return {v: cs for v, cs in dizem.items() if v not in medidos or 1 / longe <= medidos[v] / do_meio <= longe}


def _nao_se_pergunta(n: Nome) -> set[str]:
    """Os rótulos que não fazem sentido neste nome. A cor do aparelho elétrico e a do veículo vêm com o modelo: o forno de micro-ondas. E o nome que é de muitas coisas diferentes, como ACESSÓRIO e PEÇA,
    só tem o tipo para perguntar: o material de uma é o de outra coisa."""
    rotulos = set(n.como_escrito.values())
    sai = {r for r in rotulos if grupo(r) not in ("tipo", "numero")} if _DE_MUITAS_COISAS.match(_simples(n.nome)) else set()
    eletrico = any(_simples(r).split()[0] in ("voltagem", "potencia", "tensao") for r in n.sempre)
    return sai | ({"COR"} if eletrico and not _simples(n.nome).startswith(("lampada", "luminaria", "fita", "cabo", "fio")) else set())


def _tamanho_separa(respostas: list[tuple[Any, int, float]]) -> bool:
    """Falso quando as respostas são comprimentos quase iguais (18, 19, 22 e 25 cm no mouse pad) e o maior não é o mais caro: o preço muda por outra coisa. Falso também quando mal se distinguem (de 30 a
    33 cm no livro ata): ninguém compra por isso."""
    lados = [(_tamanho(v).get("mm"), p) for v, _, p in respostas]
    if all(m is not None and len(m) == 1 for m, _ in lados) and max(m[0] for m, _ in lados) < QUASE_O_MESMO * min(m[0] for m, _ in lados):
        return False
    if any(m is None or len(m) != 1 for m, _ in lados) or max(m[0] for m, _ in lados) >= ESPALHA * min(m[0] for m, _ in lados):
        return True
    pares = [(a, b) for k, a in enumerate(lados) for b in lados[k + 1:]]
    return sum((a[0] < b[0]) == (a[1] < b[1]) for a, b in pares) >= SOBEM * len(pares)


@functools.lru_cache(maxsize=1)
def limpeza() -> dict[str, dict[str, dict[str, Any]]]:
    """{nome: {rótulo: {"sai": o motivo} ou {"juntas": [[as respostas que são a mesma]]}}}, de LIMPEZA."""
    saida: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for regra in json.loads(LIMPEZA.read_text(encoding="utf-8")):
        saida[regra["nome"]][regra["rotulo"]] = regra
    return dict(saida)


def limpo(detalhe: dict[str, Any], dizem: dict[Any, list[Compra]], todas: int, regra: dict[str, Any], conhecidos: dict[str, str] | None = None) -> dict[str, Any]:
    """O detalhe depois da limpeza. Com "sai", ele fica no arquivo com os números que tinha, para o segundo detalhe não tomar o lugar dele, e a página não o pergunta.
    Com "juntas", as respostas iguais ficam na que mais compras dizem, e a conta é refeita só com as respostas que já apareciam. As que sumiram vão em "tambem": quem já as escreveu já disse o detalhe.
    Se a diferença some, fica abaixo de MUDA_O_PRECO, ou sobra uma resposta só, ele também sai."""
    if "sai" in regra:
        return {**detalhe, "sai": True}
    mostradas = {por_extenso(v, conhecidos): v for v, *_ in detalhe["respostas"]}
    juntadas, sumiram = dict(dizem), set()
    for iguais in regra["juntas"]:
        valores = [mostradas[dito] for dito in iguais if dito in mostradas]
        if len(valores) < 2:
            continue
        fica = min(valores, key=lambda v: (-len(dizem[v]), str(v)))
        juntadas[fica] = [c for v in valores for c in juntadas.pop(v)]
        sumiram.update(v for v in valores if v != fica)
    _, refeito = _do_detalhe(juntadas, todas, [v for v in mostradas.values() if v not in sumiram])
    if not refeito or refeito["diferenca"] < (MUDA_O_PRECO or 0):
        return {**detalhe, "sai": True}
    return {**detalhe, **refeito, "tambem": [v for v in mostradas.values() if v in sumiram]} if sumiram else detalhe


def do_item(compras: list[Compra], fora: frozenset[str] = frozenset(), n: Nome | None = None, itens: dict[str, Counter] | None = None, regras: dict[str, dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Os dois detalhes que mais separam o preço entre as compras de um item, ou None. `fora` são os rótulos que não se perguntam neste item (FORA), e `itens`, quantos itens do Catálogo
    dizem cada valor (no_catalogo). `regras` é a limpeza deste item (limpeza), que vem depois de escolhidos os dois: ela não põe outro detalhe no lugar do que sai.
    Quanto um valor separa é a diferença dele vezes quantas compras o dizem: a seringa de 200 ml custa 190 vezes a comum e é 1 compra em 100, e sem o peso ela decidiria a conta. O detalhe que mais
    separa é o de maior soma, e a diferença dele é a do valor que mais pesa nela.
    Saída: {"rotulo", "unidade", "diferenca", "valor", "com", "sem" (os preços do meio), "compras_com", "compras_sem", "respostas": [(valor, compras, preço do meio)], "segundo": o mesmo do segundo, ou None}."""
    vendas = Counter(c.unidade for c in compras)
    if not vendas:
        return None
    unidade = min(vendas, key=lambda u: (-vendas[u], u))
    daqui, achados, lidos = [c for c in compras if c.unidade == unidade], [], {}
    for rotulo in sorted({r for c in daqui for r in c.detalhes} - fora - (_nao_se_pergunta(n) if n else set())):
        dizem: dict[Any, list[Compra]] = defaultdict(list)
        for c in daqui:
            if rotulo in c.detalhes:
                dizem[c.detalhes[rotulo]].append(c)
        lidos[rotulo] = _respostas(dizem, n, rotulo, (itens or {}).get(rotulo, Counter()))
        peso, detalhe = _do_detalhe(*lidos[rotulo])
        if detalhe:
            achados.append((peso, {"rotulo": rotulo, "unidade": unidade, **detalhe}))
    achados.sort(key=lambda a: -a[0])      # no empate, fica a ordem do alfabeto
    dois = [limpo(d, *lidos[r], regras[r], n.valores.get(r) if n else None) if regras and (r := d["rotulo"]) in regras else d for _, d in achados[:2]]
    return {**dois[0], "segundo": dois[1] if len(dois) > 1 else None} if dois else None


def _do_detalhe(dizem: dict[Any, list[Compra]], todas: int, so: list[Any] | None = None) -> tuple[float, dict[str, Any] | None]:
    """Quanto um detalhe separa o preço, e a conta dele. `todas` são as compras que dizem o detalhe, também com um valor que não serve de resposta. Com `so`, só estes valores podem ser resposta."""
    bastam = {v: cs for v, cs in dizem.items() if _basta(cs) and (so is None or v in so)}
    ficam = sorted(bastam, key=lambda v: (-len(bastam[v]), str(v)))[:RESPOSTAS]
    if len(ficam) < 2 or sum(len(bastam[v]) for v in ficam) < COBREM * todas:
        return 0.0, None
    respostas = [(v, len(bastam[v]), _meio(bastam[v])) for v in sorted(ficam, key=_ordem)]
    if not _tamanho_separa(respostas):
        return 0.0, None
    pesos = {}
    for valor in ficam:
        com, sem = bastam[valor], [c for v, cs in dizem.items() if v != valor for c in cs]
        if _nao_e_acaso(com, sem) and _aguenta(com, sem):
            pesos[valor] = len(com) * abs(math.log(_vezes(com, sem)))
    if sum(pesos.values()) <= 0:
        return 0.0, None
    valor = max(pesos, key=lambda v: (pesos[v], str(v)))
    com, sem = bastam[valor], [c for v, cs in dizem.items() if v != valor for c in cs]
    vezes = _vezes(com, sem)
    return sum(pesos.values()), {"diferenca": round(max(vezes, 1 / vezes) - 1, 3), "valor": valor, "com": _meio(com), "sem": _meio(sem),
                                 "compras_com": len(com), "compras_sem": len(sem), "respostas": respostas}


def _ordem(valor: Any) -> tuple:
    """Da menor para a maior medida, também entre pol e cm, e o tamanho em letra do PP ao EG."""
    if isinstance(valor, tuple):
        return 0, _tamanho(valor).get("mm", valor[0]), valor[1]
    return (1, (LETRAS_DE_TAMANHO.index(valor),), valor) if valor in LETRAS_DE_TAMANHO else (2, (), valor)


_EM_GENTE = {"v": "V", "w": "W", "btu": "BTU", "ah": "Ah", "mah": "mAh", "a": "A", "hz": "Hz", "g/m2": "g/m²", "m2": "m²", "m3": "m³", "un": "", "kva": "kVA", "va": "VA", "ui": "UI", "peca": "peça"}
_MAIORES = {"mm": ((1000, "m"), (10, "cm")), "ml": ((1000, "L"),), "mg": ((1e6, "kg"), (1000, "g"))}
_FRACOES = {.125: "1/8", .25: "1/4", .375: "3/8", .5: "1/2", .625: "5/8", .75: "3/4", .875: "7/8"}


def _com_virgula(numero: float) -> str:
    return f"{numero:,.3f}".rstrip("0").rstrip(".").replace(",", "_").replace(".", ",").replace("_", ".")


def _em_polegada(numero: float) -> str:
    inteiro, resto = divmod(numero, 1)
    return " ".join(p for p in (f"{inteiro:g}" if inteiro else "", _FRACOES[resto]) if p) if resto in _FRACOES else _com_virgula(numero)


def _escala(valor: Any) -> tuple[float, str]:
    """Quantas vezes a menor unidade cabe na que a pessoa escreve, e qual é ela: 150 mm são 15 cm."""
    numeros, unidade, _ = valor
    return next(((d, u) for d, u in _MAIORES.get(unidade, ()) if min(numeros) >= d), (1, _EM_GENTE.get(unidade, unidade)))


def por_extenso(valor: Any, conhecidos: dict[str, str] | None = None) -> str:
    """O valor como a pessoa o escreve: 100 L, 20 x 30 cm, 75 g/m², 1/2 pol, AAA, A4, futebol de campo."""
    if not isinstance(valor, tuple):
        dito = re.sub(r"(?i)^tipo\s+(?=\S{3})", "", (conhecidos or {}).get(valor, valor)).strip()
        dito = re.sub(r"(?i)^(bivolt) v$", r"\1", re.sub(r"(?i)^pvc\s*-\s*cloreto de polivinila", "PVC", dito))
        sigla = re.fullmatch(r"(?i)\w{1,2}|(\w)\1\1|[^\W\daeiouáéíóú]{3}|[a-z]{0,3}\d+[a-z]{0,3}", dito)
        return dito.upper() if sigla else dito.lower()
    numeros, unidade, entre = valor
    divide, escrita = _escala(valor)
    if escrita.isalpha() and len(escrita) > 3 and max(numeros) > 1:
        escrita += "s"
    return f"{f' {entre} '.join(_em_polegada(n) if unidade == 'pol' else _com_virgula(n / divide) for n in numeros)} {escrita}".strip()
