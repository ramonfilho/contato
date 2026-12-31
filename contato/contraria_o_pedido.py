"""O item do Catálogo que contraria o que a pessoa escreveu, e as três opções da linha do Novo pedido (item 2.1, 31/12/2026).

Para que serve: "arroz branco" abria como arroz integral, e ventilador de 6 pás como um de 3. Ramon, 31/12/2026: "Se o item certo aparece nas três escolhas recomendadas, beleza. Se não reprovado total".
O que consome: o texto do pedido e os itens já em ordem, os que o modelo escolheu na frente (contato/escolha_do_item.py). Nenhuma pergunta ao modelo e nenhuma leitura do banco.
Quem usa: a escolha ao vivo, a escolha guardada (contato/item_ja_escolhido.py) e a sugestão da busca (contato/tela_do_piloto.py). Como se prova: tests/test_contraria_o_pedido.py.

Processamento: motivo compara o que os dois lados dizem da mesma coisa: serviço ou material, medida, quantidade de partes, código, tamanho, palavras que se excluem, material, cor e com ou sem. O que só
um lado diz nunca é contradição: o item que cala fica. as_tres põe na frente os três primeiros itens que não contrariam nada e que são produtos diferentes entre si.
Saída: a frase curta do motivo, ou vazio, e a lista inteira na ordem nova. Nenhum item some: o que contraria desce, e só volta às três quando não há outro para o lugar dele.
Falha: não há. Texto que não se entende não contraria."""
from __future__ import annotations

import functools
import math
import re
from collections.abc import Collection
from typing import Any

from contato.compras_por_item import SEM_ACENTO, medidas, palavras

A_VISTA = 3
REGRA = "três opções sem contradição, 31/12/2026"      # vai na chave da resposta guardada: mudou a regra, a escolha de antes não serve (contato/item_ja_escolhido.py)
_NADA = float("inf")

# ---------- as medidas

_UNIDADES = {forma: (familia, vezes) for familia, formas in {
    "comprimento": {"mm": 1, "milimetro": 1, "milimetros": 1, "cm": 10, "centimetro": 10, "centimetros": 10, "m": 1000, "mt": 1000, "mts": 1000, "metro": 1000, "metros": 1000,
                    "pol": 25.4, "polegada": 25.4, "polegadas": 25.4, '"': 25.4, "”": 25.4, "''": 25.4},
    "volume": {"ml": 1, "l": 1000, "lt": 1000, "lts": 1000, "litro": 1000, "litros": 1000}, "massa": {"mcg": .001, "mg": 1, "g": 1000, "gr": 1000, "kg": 1e6, "quilo": 1e6, "quilos": 1e6, "toneladas": 1e9},
    "voltagem": {"v": 1, "volt": 1, "volts": 1}, "potencia": {"w": 1, "watt": 1, "watts": 1, "kw": 1000}, "kva": {"kva": 1}, "cv": {"cv": 1, "hp": 1}, "btu": {"btu": 1, "btus": 1}, "psi": {"psi": 1},
    "por cento": {"%": 1}, "area": {"m2": 1, "m²": 1}}.items() for forma, vezes in formas.items()}
_NUMERO = r"(?<!\d)(?<!\d[.,])\d{1,9}(?:[.,]\d{1,6}){0,3}(?:/\d{1,4})?"
_UMA = "|".join(sorted(map(re.escape, _UNIDADES), key=len, reverse=True))
_MEDIDA = re.compile(rf"({_NUMERO})\s*({_UMA})(?![a-z0-9])(\s*/\s*[a-z]+\d?)?")
_LIGADOS = re.compile(rf"({_NUMERO})(\s*(?:x|a|ate|e|ou|/|-)\s*{_NUMERO}\s*({_UMA})(?![a-z0-9/]))")
_FAIXA = re.compile(rf"({_NUMERO})\s*({_UMA})?\s*(?:a|ate|-)\s*({_NUMERO})\s*({_UMA})(?![a-z0-9/])")
_NO_MINIMO = re.compile(r"(?:\bmin\w*\.?|pelo menos|a partir de|acima de|superior a|maior que|mais de)(?: de)?[\s:]*$")
_NO_MAXIMO = re.compile(r"(?:\bmax\w*\.?|\bate|abaixo de|inferior a|menor que)(?: de)?[\s:]*$")
_DEPOIS_MINIMO, _DEPOIS_MAXIMO = re.compile(r"^[\s(,]*(?:no )?min(?:imo|ima|\b)"), re.compile(r"^[\s(,]*(?:no )?max(?:imo|ima|\b)")
_DIMENSOES = {"altura": "alt", "largura": "larg", "comprimento": "compr", "diametro": "diam", "espessura": "espess", "profundidade": "profund"}
_ATE_QUANTO = {"comprimento": 5, "massa": 50}      # a espessura de 2 mm não responde pela placa de 200 mm
FOLGA = .05      # 3/8 de polegada são 9,5 mm, e o vergalhão é o de 10

# ---------- as palavras que se excluem

# (só vale quando o pedido tem esta palavra, {o que é: as formas}, se basta o item dizer outra para contrariar, mesmo dizendo também a pedida)
_GRUPOS = tuple((so_em, {nome: re.compile(rf"\b(?:{formas})\b") for nome, formas in grupo.items()}, basta) for so_em, grupo, basta in (
    ("arroz", {"branco": "branc[oa]|polido|agulhinha", "integral": "integral", "parboilizado": "parbolizado|parboilizado", "arboreo": "arboreo|arborio", "basmati": "basmati", "jasmim": "jasmim",
               "vermelho": "vermelho", "preto": "preto|negro", "carnaroli": "carnaroli", "selvagem": "selvagem", "cateto": "cateto"}, True),
    ("", {"integral": "integral", "desnatado": "desnatado", "semidesnatado": "semi ?-?desnatado"}, False),
    ("acucar", {"cristal": "cristal", "refinado": "refinado", "mascavo": "mascavo", "demerara": "demerara", "confeiteiro": "confeiteiro"}, False),
    ("gasolina", {"comum": "comum", "aditivada": "aditivada"}, False),
    ("", {"simples": "folha simples|simples", "dupla": "folha dupla|dupl[ao]", "tripla": "tripl[ao]"}, False),
    ("", {"retornavel": "retornave(?:l|is)", "descartavel": "descartave(?:l|is)|uso unico", "reutilizavel": "reutilizave(?:l|is)|permanente"}, False),
    ("", {"adulto": "adult[oa]s?", "infantil": "infanti(?:l|s)|pediatric[oa]|neonatal"}, False),
    ("", {"manual": "manua(?:l|is)", "eletrico": "(?<!energia )eletric[oa]s?", "hidraulico": "hidraulic[oa]s?", "pneumatico": "pneumatic[oa]s?"}, False),
    ("", {"injetavel": "injetave(?:l|is)", "comprimido": "comprimidos?", "capsula": "capsulas?", "oral": "gotas|suspensao oral|solucao oral|xarope", "pomada": "pomada", "creme": "creme", "gel": "gel",
          "locao": "locao", "spray": "spray|aerossol", "colirio": "colirio|oftalmic[oa]"}, False),
    ("", {"horizontal": "horizonta(?:l|is)", "vertical": "vertica(?:l|is)"}, False), ("", {"masculino": "masculin[oa]", "feminino": "feminin[oa]"}, False),
    ("", {"dianteiro": "dianteir[oa]s?", "traseiro": "traseir[oa]s?"}, False), ("", {"direito": "direit[oa]", "esquerdo": "esquerd[oa]"}, False),
    ("", {"fatiado": "fatiad[oa]", "ralado": "ralad[oa]", "moido": "moid[oa]", "em grao": "em graos?"}, False),
    ("ventilador", {"coluna": "coluna|pedestal", "mesa": "mesa", "parede": "parede", "teto": "teto"}, False)))
_MATERIAIS = {nome: re.compile(rf"\b(?:{formas})\b") for nome, formas in {
    "plastico": "plastic[oa]s?", "polipropileno": "polipropileno|pp", "polietileno": "polietileno|pead|pebd", "pvc": "pvc|cloreto de polivinila", "acrilico": "acrilic[oa]", "vidro": "vidro", "papel": "papel|papelao",
    "madeira": "madeira|mdf|mdp|compensado|pinus|eucalipto", "aluminio": "aluminio", "aco": "aco|ferro|metal|metalic[oa]|inox|inoxidavel|galvanizad[oa]", "cobre": "cobre", "latao": "latao|bronze",
    "concreto": "concreto|cimento", "fibra de vidro": "fibras?(?: de)? vidro", "latex": "latex", "nitrila": "nitrila|nitrilic[oa]", "vinil": "vinil|vinilic[oa]", "ceramica": "ceramica|louca|porcelana",
    "algodao": "algodao", "couro": "couro"}.items()}
_DE_PLASTICO = frozenset(["plastico", "polietileno", "pvc", "acrilico"])      # polipropileno fica fora: "Polipropileno é o transparente. [...] Não é a mesma coisa" (Ramon, 31/12/2026)
_CORES = {nome: re.compile(rf"\b(?:{formas})\b") for nome, formas in {
    "branco": "branc[oa]s?", "preto": "pret[oa]s?|negr[oa]s?", "azul": "azu(?:l|is)", "vermelho": "vermelh[oa]s?", "verde": "verdes?", "amarelo": "amarel[oa]s?", "cinza": "cinzas?|grafite", "marrom": "marrom|marrons",
    "rosa": "rosas?", "laranja": "laranjas?", "bege": "beges?", "roxo": "rox[oa]s?|lilas", "transparente": "transparentes?|incolor|cristal"}.items()}
_TAMANHOS = {nome: re.compile(rf"\b(?:{formas})\b") for nome, formas in {"P": "p|pequen[oa]s?", "M": "m|medi[oa]s?", "G": "g|grandes?", "GG": "gg|xg|xxg|eg|extra ?-?grandes?"}.items()}
_PARTES = {"pa": "pas?", "torneira": "torneiras?", "porta": "portas?", "furo": "furos?", "corda": "cordas?", "velocidade": "velocidades?", "lugar": "lugares|lugar", "cadeira": "cadeiras?", "gaveta": "gavetas?",
           "boca": "bocas?|queimadores?", "canal": "canais|canal", "prateleira": "prateleiras?", "rodizio": "rodizios?|rodinhas?", "unidade": "unidades?|unds?", "folha": "folhas?", "via": "vias?", "pino": "pinos?",
           "degrau": "degraus?", "passageiro": "passageiros?"}
_POR_EXTENSO = {p: str(n) for n, p in enumerate(("dois", "tres", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze"), 2)} | {"duas": "2"}
_PEQUENO = re.compile(r"\b(?:nasal|oftalmic[oa]|colirio|otologic[oa]|gotas)\b")      # ninguém compra colírio de meio litro
_VOLUME_DE_FRASCO_GRANDE = 200
_COM_OU_SEM = re.compile(r"\b(com|sem|nao|isent[oa] de|livre de) ([a-z]{3,})")
_CODIGO = re.compile(r"(?<![a-z0-9])([a-z]{1,3})-?(\d{1,4})(?![a-z0-9])")
_NAO_E_CODIGO = frozenset(["n", "no", "x", "de", "da", "do", "com", "por", "ate", "c", "min", "max", "nr", "nbr", "art", "un", *(u for u in _UNIDADES if u.isalpha())])
_ROTULO_E_NUMERO = re.compile(r"\b(aro|calibre|octanagem|iad)\b[^\d,]{0,12}(\d+(?:[.,]\d+)?)")
_FINALIDADE = re.compile(r"\s(?:para|pra|pro|pros|pras|p/)\s")

# ---------- serviço ou material

_ACAO = re.compile(r"\b(?:servicos?|prestacao|contratacao|manutencao|manut|conserto|consertar|reparo|reforma|reformar|instalacao|instalar|locacao|aluguel|alugar|limpeza|higienizacao|lavagem|dedetizacao|pintura de|"
                   r"transporte|frete|confeccao|impressao|divulgacao|publicacao|hospedagem|curso|treinamento|oficina de|consultoria|assessoria|diarias?|horas? de|seguro|exames?|recauchutagem|vulcanizar)\b")
_COMECO = re.compile(r"^(?:(?:eu )?(?:preciso|precisamos|quero|queremos|necessito|solicito)(?: de| da| do)? |(?:um|uma|a|o|os|as) )*")


def _simples(texto: str) -> str:
    dito = f" {' '.join(texto.lower().translate(SEM_ACENTO).split())} "
    dito = re.sub(r"\bc/ ?", "com ", re.sub(r"\bs/ ?", "sem ", dito))
    dito = re.sub(r"\b(" + "|".join(_POR_EXTENSO) + r")\b(?= [a-z])", lambda m: _POR_EXTENSO[m[1]], dito)
    return re.sub(r"(\d) \([a-z ]+\)", r"\1", dito)      # 8 (oito) cadeiras


def _numero(escrito: str) -> float:
    cima, _, baixo = escrito.partition("/")
    if "," in cima or re.fullmatch(r"\d{1,3}(\.\d{3})+", cima):
        cima = cima.replace(".", "").replace(",", ".")
    try:
        return float(cima) / (float(baixo.replace(",", ".")) if baixo else 1)
    except (ValueError, ZeroDivisionError):
        return math.nan


def _medidas(dito: str) -> list[tuple[str, float, float, str]]:
    """[(a família, do menor, ao maior, a dimensão que está escrita junto dela)]. "mín 400 ml" vai de 400 ao infinito, "350 a 400 ml" de 350 a 400, e "até 25%" do zero a 25."""
    achadas: list[tuple[str, float, float, str]] = []

    def por(familia: str, de: float, ate: float, inicio: int, fim: int) -> None:
        if math.isnan(de) or math.isnan(ate):
            return
        depois = re.match(r"\s*de ([a-z]+)", dito[fim:])      # "40 cm de diâmetro" vem depois, e "altura máxima 2,85 m" vem antes
        junto = " ".join([*re.findall(r"[a-z]+", dito[max(0, inicio - 28):inicio])[-3:], depois[1] if depois else ""])
        achadas.append((familia, de, ate, next((d for d, raiz in _DIMENSOES.items() if re.search(rf"\b{raiz}", junto)), "")))

    faixas = []
    for m in _FAIXA.finditer(dito):
        familia, vezes = _UNIDADES[m[4]]
        do_menor = _UNIDADES[m[2]] if m[2] else (familia, vezes)
        de, ate = _numero(m[1]) * do_menor[1], _numero(m[3]) * vezes
        if do_menor[0] == familia and de < ate:
            por(familia, de, ate, m.start(), m.end())
            faixas.append((m.start(), m.end()))
    if not faixas:
        for _ in range(3):      # 20 x 30 x 5 cm: a unidade do fim vale para os de antes
            dito = _LIGADOS.sub(lambda m: f"{m[1]}{m[3]}{m[2]}", dito)
    for m in _MEDIDA.finditer(dito):
        if any(i < m.end() and m.start() < f for i, f in faixas):
            continue
        familia, vezes = _UNIDADES[m[2]]
        por_quanto = re.sub(r"\s", "", m[3] or "")
        if por_quanto and familia != "btu":      # 50 mg/ml e 75 g/m2 só se comparam com a mesma conta
            familia, vezes = m[2] + por_quanto, 1
        valor, antes, depois = _numero(m[1]) * vezes, dito[:m.start()], dito[m.end():]
        if _NO_MINIMO.search(antes) or _DEPOIS_MINIMO.search(depois):
            por(familia, valor, _NADA, m.start(), m.end())
        elif _NO_MAXIMO.search(antes) or _DEPOIS_MAXIMO.search(depois):
            por(familia, 0.0, valor, m.start(), m.end())
        else:
            por(familia, valor, valor, m.start(), m.end())
    return achadas


def _perto(a: float, b: float) -> bool:
    return a == b or abs(a - b) <= FOLGA * max(abs(a), abs(b))


def _cabe(pedida: tuple[str, float, float, str], do_item: tuple[str, float, float, str]) -> bool:
    (_, de, ate, _), (_, i_de, i_ate, _) = pedida, do_item
    if ate == _NADA:      # no mínimo 400: o de 350 a 400 não garante
        return i_ate == _NADA or i_de >= de or (i_de in (0, i_ate) and (i_ate >= de or _perto(i_ate, de)))
    if de == 0:      # até 300 PSI: o de até 1200 é outro
        return i_ate <= ate or _perto(i_ate, ate)
    return i_de <= ate * (1 + FOLGA) and de * (1 - FOLGA) <= i_ate


def _outra_medida(pedido: str, item: str) -> bool:
    ditas, dele = _medidas(pedido), _medidas(item)
    for p in ditas:
        mesmas = [i for i in dele if i[0] == p[0]]
        if not mesmas or any(_cabe(p, i) for i in mesmas):
            continue
        for i in mesmas:
            if any(_cabe(outra, i) for outra in ditas if outra[0] == i[0]) or (p[3] and i[3] and p[3] != i[3]):
                continue      # esta responde por outra medida do pedido, ou é de outra dimensão
            valores = [x for x in (*p[1:3], *i[1:3]) if 0 < x < _NADA]
            if max(valores) <= min(valores) * _ATE_QUANTO.get(p[0], _NADA):
                return True
    return False


def _ligadas_em(dito: str) -> set[str]:
    """Em que voltagens a coisa liga: {"110"}, {"220"} ou as duas. 127 V é a mesma tomada de 110."""
    if re.search(r"\bbi-?volt\b", dito):
        return {"110", "220"}
    achadas = re.findall(r"\b(1[012][057]|220|380|440)(?=(?:\s*[/ae]\s*(?:220|380))?\s*(?:v|volts?)\b)", dito)
    achadas += re.findall(r"\b(?:voltagem|tensao[a-z ]*): ?(1[012][057]|220|380|440)\b", dito)
    if par := re.search(r"\b(1[012][057])\s*[/ae]\s*(220)\b", dito):
        achadas += par.groups()
    return {"110" if v[0] == "1" else v for v in achadas}


def _partes(dito: str) -> dict[str, set[float]]:
    achadas: dict[str, set[float]] = {}
    for nome, formas in _PARTES.items():
        numeros = re.findall(rf"\b(\d{{1,4}}) ?(?:{formas})\b", dito) + re.findall(rf"\b(?:quantidade|capacidade) (?:de )?(?:{formas})\b[^,\d]*(\d{{1,4}})\b", dito)
        if numeros:
            achadas[nome] = {float(n) for n in numeros}
    return achadas


def _outra_quantidade(pedido: str, item: str) -> str:
    dele, ditas = _partes(item), _partes(pedido)
    if curto := re.search(r"\b(\d{1,2}) ?p\b", pedido):      # ventilador 6p, carro 4p
        for nome in ("pa", "porta"):
            if nome in dele:
                ditas.setdefault(nome, {float(curto[1])})
    return next((nome for nome, numeros in ditas.items() if nome in dele and numeros.isdisjoint(dele[nome])), "")


def _ditos(grupo: dict[str, re.Pattern[str]], dito: str) -> set[str]:
    return {nome for nome, formas in grupo.items() if formas.search(dito)}


def _sem_os_negados(dito: str) -> str:
    return re.sub(r"\b(?:sem|nao|isent[oa] de|livre de) [a-z]+", " ", dito)


def _do_rotulo(item: str, rotulo: str) -> str:
    return " ; ".join(re.findall(rf"[,;]\s*{rotulo}[^:,]*:([^:]*?)(?=,[^,:]*:|$)", item))


def _outra_palavra(pedido: str, item: str) -> str:
    dito, do_item = _sem_os_negados(pedido), _sem_os_negados(item)
    for so_em, grupo, basta in _GRUPOS:
        if so_em and not re.search(rf"\b{so_em}", pedido):
            continue
        ditas, dele = _ditos(grupo, dito), _ditos(grupo, do_item)
        if ditas and dele - ditas and (basta or ditas.isdisjoint(dele)):
            return min(dele - ditas)
    ditas, dele = _ditos(_CORES, dito), _ditos(_CORES, _do_rotulo(item, "cor"))
    if ditas and dele and ditas.isdisjoint(dele):
        return min(dele)
    ditas, dele = _ditos(_MATERIAIS, dito), _ditos(_MATERIAIS, _do_rotulo(item, "material"))
    plasticos = all(not _DE_PLASTICO.isdisjoint(lado) for lado in (ditas, dele)) and "plastico" in ditas | dele
    if ditas and dele and not plasticos and ditas.isdisjoint(dele | _ditos(_MATERIAIS, do_item)):
        return min(dele)
    return ""


def _outro_tamanho(texto: str, pedido: str, item: str) -> bool:
    escrito = [*re.findall(r"\btam(?:anho)?\.? ?(?:adulto |infantil )?([a-z]+(?: grande)?)", pedido), *re.findall(r"(?<![\w/])(?:P|M|G|GG|XG)(?![\w/])", texto)]
    ditos, dele = (_ditos(_TAMANHOS, re.sub(r"extra ?-?grande", "gg", t.lower())) for t in (" ".join(escrito), _do_rotulo(item, "tamanho")))
    return bool(ditos and dele and ditos.isdisjoint(dele))


def _com_ou_sem(pedido: str, item: str) -> str:
    """A pessoa escreveu sem gás e o item é com gás, ou o contrário."""
    def lados(dito: str) -> tuple[set[str], set[str]]:
        achados: tuple[set[str], set[str]] = (set(), set())
        for como, palavra in _COM_OU_SEM.findall(dito):
            achados[como != "com"].update(palavras(palavra))
        return achados
    (com, sem), (i_com, i_sem) = lados(pedido), lados(item)
    return min(com.intersection(i_sem - i_com) | sem.intersection(i_com - i_sem), default="")


def _outro_codigo(pedido: str, item: str) -> str:
    """CA-60 no lugar de CA-50, A3 no lugar de A1 e aro 24 no lugar de aro 25."""
    def codigos(dito: str) -> dict[str, set[str]]:
        saida: dict[str, set[str]] = {}
        for letras, numero in [*_CODIGO.findall(dito), *_ROTULO_E_NUMERO.findall(dito)]:
            if letras not in _NAO_E_CODIGO:
                saida.setdefault(letras, set()).add(numero.lstrip("0"))
        return saida
    ditos, dele = codigos(pedido), codigos(item)
    return next((letras for letras, numeros in ditos.items() if letras in dele and numeros.isdisjoint(dele[letras])), "")


def pede(texto: str, itens: Collection[dict[str, Any]] = ()) -> str:
    """"servico" quando o pedido começa por uma ação. "material" quando não há ação nenhuma nele, a primeira palavra é o nome de um material dos itens e nenhum serviço a tem. Vazio quando não se sabe:
    "gerador com instalação, diária" e "buffet de frios"."""
    dito = _COMECO.sub("", _simples(texto).strip())
    if acao := _ACAO.search(dito):
        return "servico" if acao.start() == 0 else ""
    coisa = next(iter(palavras(dito)), "")
    com_ela = {i["tipo"] for i in itens if coisa in palavras(i["descricao"].partition(",")[0] if i["tipo"] == "material" else i["descricao"])}
    return "material" if com_ela == {"material"} else ""


@functools.lru_cache(4096)
def _motivo(texto: str, tipo: str, descricao: str, tipo_pedido: str) -> str:
    if tipo_pedido and tipo != tipo_pedido:
        return "é serviço" if tipo == "servico" else "é material"
    pedido, item = _simples(texto), _simples(re.sub(r"\s+([,.])", r"\1", descricao))
    coisa = _FINALIDADE.split(pedido)[0]      # em "alça de ferro para galão de plástico", o plástico é do galão
    pedidas, dele = _ligadas_em(pedido), _ligadas_em(item)
    if pedidas and dele and not pedidas <= dele:
        return "outra voltagem"
    if _outra_medida(re.sub(r"\d+ ?(?:v|volts?)\b", " ", pedido), re.sub(r"\b[\d/ ]+ ?(?:v|volts?)\b", " ", item)):
        return "outra medida"
    if any(f == "volume" and _VOLUME_DE_FRASCO_GRANDE <= de for f, de, _, _ in _medidas(pedido)) and _PEQUENO.search(item) and not _PEQUENO.search(pedido):
        return "é de frasco pequeno"
    if parte := _outra_quantidade(pedido, item):
        return f"outra quantidade de {parte}"
    if codigo := _outro_codigo(pedido, item):
        return f"outro {codigo}"
    if _outro_tamanho(texto, pedido, item):
        return "outro tamanho"
    if palavra := _outra_palavra(coisa, item) or _com_ou_sem(coisa, item):
        return f"diz {palavra}"
    return ""


def motivo(texto: str, item: dict[str, Any], tipo_pedido: str = "") -> str:
    """O que no item contraria o pedido, em poucas palavras, ou vazio. tipo_pedido é o que a pessoa quer, serviço ou material, e vazio quando não se sabe."""
    return _motivo(" ".join(texto.split()), item["tipo"], item["descricao"], tipo_pedido)


# ---------- as três opções

def _o_que_e(item: dict[str, Any]) -> tuple:
    """O mesmo produto com dois códigos tem as mesmas palavras e os mesmos números, em qualquer ordem."""
    return item["tipo"], frozenset(p for p in palavras(re.sub(r"[^,:]{2,60}:", " ", item["descricao"])) if not p[0].isdigit()), frozenset(medidas(item["descricao"]))


def as_tres(texto: str, itens: list[dict[str, Any]], tipo_pedido: str = "") -> list[dict[str, Any]]:
    """Os itens na ordem em que a linha os mostra. Os três primeiros são as opções à vista: o melhor que não contraria o pedido e outros dois, que também não contrariam e não são o mesmo produto com
    outro código. Faltando algum, entra o que contraria e, por último, o repetido. Rodar de novo na lista que saiu daqui dá a mesma lista.
    tipo_pedido vem de quem já sabe se é serviço ou material. Sem ele, pede responde pelo texto."""
    tipo_pedido = tipo_pedido or pede(texto, itens)
    vistos: set[tuple] = set()
    bons, contrarios, repetidos = [], [], []
    for item in itens:
        if motivo(texto, item, tipo_pedido):
            contrarios.append(item)
        elif (qual := _o_que_e(item)) in vistos:
            repetidos.append(item)
        else:
            vistos.add(qual)
            bons.append(item)
    frente = [*bons, *contrarios, *repetidos][:A_VISTA]
    return [*frente, *(i for i in itens if not any(i is f for f in frente))]
