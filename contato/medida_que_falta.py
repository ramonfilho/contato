"""A medida que falta no pedido, no Novo pedido (item 2.1, 28/12/2026).

Para que serve: "forno micro-ondas 32 litros" não diz a voltagem, e o modelo fica na dúvida entre o de 110 V e o de 220 V. Até 27/12/2026 a linha não dizia nada, porque só mostrava opção de outro tipo
ou de outro material (Decisão 319). Agora ela pergunta "Qual a voltagem?", com a sugestão já marcada. Quem não mexe fica com a sugestão, e nada segura o envio.
O que consome: os até três itens que o modelo escolheu (contato/escolha_do_item.py) e o Catálogo Federal. Quem usa: a linha do pedido (contato/tela_visual.py).
Como se prova: tests/test_medida_que_falta.py.

Entrada: o texto do pedido e os itens que o modelo escolheu, quando ele disse que está na dúvida.
Processamento: o Catálogo escreve o item como NOME, RÓTULO: VALOR, RÓTULO: VALOR. rotulo acha a primeira medida em que os escolhidos diferem e que o pedido não diz. do_catalogo procura, entre os itens de
mesmo nome, o mais parecido com a sugestão em cada medida. O irmão mantém tudo o que o pedido diz, e não pode ser mais diferente da sugestão do que os itens que o modelo escolheu.
Saída: o rótulo e os itens, um por medida, da menor para a maior. Vazio quando não falta medida nenhuma.
Falha: sem o banco, ficam as medidas dos itens que o modelo já leu."""
from __future__ import annotations

import re
from collections.abc import Collection
from typing import Any

from contato import db
from contato.compras_por_item import SEM_ACENTO, medidas, palavras

ARTIGO = {**dict.fromkeys(("tamanho", "diametro", "comprimento", "calibre", "peso", "volume"), "o"),
          **dict.fromkeys(("voltagem", "tensao", "capacidade", "quantidade", "largura", "altura", "espessura", "bitola", "gramatura", "concentracao", "dosagem"), "a")}
EM_PALAVRA_COMUM = {"tensao": "voltagem"}
QUE_FICAM = frozenset(["interno", "externo", "total"])      # "diâmetro interno". O resto do rótulo ("espessura tampo") é nome de peça, e sai
SOZINHOS = frozenset(["dosagem", "concentracao"])      # "dosagem mínima extrato etéreo" é da ração, e não é a dose do remédio
QUASE_IGUAL = .02
MAXIMO = 8
LIDOS_DO_MESMO_NOME = 1500
LETRAS_DE_TAMANHO = ("pp", "p", "m", "g", "gg", "xg", "xxg", "eg")
PALAVRAS_DE_TAMANHO = tuple(map(re.compile, (r"\bmini\b", r"\binfantil", r"\bpequen", r"\bmedi[oa]s?\b", r"\badulto", r"\bgrande", r"\bextra")))      # SOB MEDIDA e ÚNICO não são tamanho
_PARTE = re.compile(r",\s*(?=[^,:]{2,60}:)")
_MAIS_OU_MENOS = re.compile(r"(?i)^(?:cerca(?: de)?|aproximad\w+(?: de)?|n[º°o.]+)\s*(?=\d)")
_VOLTAGEM = re.compile(r"(?i)\b(?:bi-?volt|110|115|127|220|380|440)\b|\d ?(?:v|volts?)\b")
_FAMILIA = {**dict.fromkeys(("mm", "cm", "m", "mt", "mts", "metro", "metros", "pol", "polegada", "polegadas", '"', "”", "''"), "comprimento"),
            **dict.fromkeys(("ml", "l", "lt", "lts", "litro", "litros"), "volume"), **dict.fromkeys(("mcg", "mg", "g", "gr", "kg", "quilo", "quilos", "ui"), "massa"),
            **dict.fromkeys(("v", "volt", "volts"), "voltagem")}
_NUMERO_E_UNIDADE = re.compile(r"(\d+(?:[.,/]\d+)*)\s*(" + "|".join(sorted(map(re.escape, _FAMILIA), key=len, reverse=True)) + r")?(?![a-zà-ú])", re.IGNORECASE)
_UNIDADES_ESCRITAS = {"v": "V", "vca": "V", "l": "L", "w": "W", "kva": "kVA", "ui": "UI", "ui/ml": "UI/ml", "un": ""}


def partes(descricao: str) -> tuple[str, dict[str, str]]:
    """(o nome, {rótulo: valor}) da descrição do Catálogo."""
    nome, *resto = _PARTE.split(descricao)
    return nome.strip(), {rotulo.strip().upper(): valor.strip(" ,.") for rotulo, _, valor in (p.partition(":") for p in resto)}


def _primeira(rotulo: str) -> str:
    return rotulo.split()[0].lower().translate(SEM_ACENTO)


def _limpo(valor: str) -> str:
    return " ".join(_MAIS_OU_MENOS.sub("", valor.strip()).lower().split())


def _numeros(valor: str) -> list[tuple[float, str]]:
    """[(o número na menor unidade da família, a família)]. 3 pol são 76,2 mm, e o número sem unidade não tem família."""
    vezes, saida = {"cm": 10, "m": 1000, "mt": 1000, "mts": 1000, "metro": 1000, "metros": 1000, "l": 1000, "lt": 1000, "lts": 1000, "litro": 1000, "litros": 1000, "g": 1000, "gr": 1000,
                    "kg": 1e6, "quilo": 1e6, "quilos": 1e6, "mcg": .001, "pol": 25.4, "polegada": 25.4, "polegadas": 25.4, '"': 25.4, "”": 25.4, "''": 25.4}, []
    for escrito, unidade in _NUMERO_E_UNIDADE.findall(valor.lower()):
        cima, _, baixo = escrito.partition("/")
        if "," in cima or re.fullmatch(r"\d{1,3}(\.\d{3})+", cima):
            cima = cima.replace(".", "").replace(",", ".")
        try:
            numero = float(cima) / (float(baixo.replace(",", ".")) if baixo else 1)
        except (ValueError, ZeroDivisionError):
            continue
        saida.append((round(numero * vezes.get(unidade, 1), 3), _FAMILIA.get(unidade, "")))
    return saida


def _do_valor(valor: str) -> list[tuple[float, str]]:
    """Os números de um valor do Catálogo. A unidade do fim vale para os de antes: "de 151 até 180 kg", "20 x 30 cm"."""
    limpo = _limpo(valor)
    ultima = re.search(r"([a-z\"”']+)\W*$", limpo)
    return _numeros(re.sub(r"(\d)(?=\s*(?:até|a|x|/|e|-)\s*\d)", rf"\1 {ultima[1]}", limpo) if ultima and ultima[1] in _FAMILIA else limpo)


def _igual(valor: str) -> tuple:
    """O que o valor é, para dizer se dois são o mesmo e para pôr em ordem: CERCA DE 6 MM é 6 MM, e 300 MM é 30 CM."""
    limpo = _limpo(valor)
    if numeros := _do_valor(valor):
        return 0, tuple(n for n, _ in numeros)
    sem = limpo.translate(SEM_ACENTO)
    ordem = LETRAS_DE_TAMANHO.index(sem) if sem in LETRAS_DE_TAMANHO else next((n for n, p in enumerate(PALAVRAS_DE_TAMANHO) if p.search(sem)), 99)
    return 1, (ordem,), " ".join(sorted(palavras(sem))) or sem


def _difere(a: str, b: str) -> bool:
    """Se os dois valores são medidas diferentes. 11,9 mm e 12 mm são a mesma, e MÍNIMO 5 é 5."""
    x, y = _igual(a), _igual(b)
    if x[0] or y[0]:
        return x != y
    return len(x[1]) != len(y[1]) or any(abs(m - n) > QUASE_IGUAL * max(m, n) for m, n in zip(x[1], y[1], strict=True))


def _e_medida(rotulo: str, valor: str) -> bool:
    if _primeira(rotulo) not in ARTIGO or (_primeira(rotulo) in SOZINHOS and len(rotulo.split()) > 1):
        return False
    return bool(re.search(r"\d", valor)) or (_primeira(rotulo) == "tamanho" and _igual(valor)[1] != (99,))


def _como_escritos(texto: str) -> set[float]:
    """Os números do texto como foram escritos, sem olhar a unidade."""
    return {float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", texto))}


def _escrita(texto: str, rotulo: str, valores: Collection[str], outros: Collection[str]) -> bool:
    """Se o pedido já diz esta medida. valores são os que ela pode ter, e outros, as outras medidas da sugestão: o número que é de uma delas não responde por esta. Na dúvida, conta como dita."""
    qual, dito = _primeira(rotulo), f" {texto.lower()} "
    if qual in ("voltagem", "tensao"):
        return bool(_VOLTAGEM.search(dito))
    if not _como_escritos(dito).isdisjoint({n for v in valores for n in _como_escritos(v)}):      # "pneu 175/70", "brita 1": o número sem a unidade também diz a medida
        return True
    if qual == "quantidade":
        coisa = next(iter(palavras(" ".join(rotulo.split()[1:]))), "")
        return bool(coisa and re.search(rf"\d+\s*(?:\w+\s+)?{re.escape(coisa[:5])}", dito.translate(SEM_ACENTO)))
    dito = re.sub(r"\b[pcs]/", " ", dito)      # "p/" é para, e não o tamanho P
    familias = {f for v in valores for _, f in _do_valor(v) if f}
    if not familias:      # TAMANHO: 03, GRANDE ou G, e a unidade que não é das comuns: 18.000 BTU
        unidades = {u[:3] for v in valores for u in re.findall(r"\d\s*([a-z]{2,})", _limpo(v))}
        return any(re.search(rf"\d\s*{re.escape(u)}", dito) for u in unidades) or bool(re.search(r"\bn[º°o.]*\s*\d|\btam(?:anho)?\b|\b(?:pp|p|m|g|gg|xg|a[345]|of[ií]cio)\b|pequen|m[ée]di[oa]|grande|infantil|adulto|\bn[uú]mero", re.sub(r"\d\s*(?:m|g)\b", "", dito)))
    de_outra = {n for v in outros for n, _ in _do_valor(v)} - {n for v in valores for n, _ in _do_valor(v)}
    return any((f in familias or (not f and re.search(r"\d\s*x\s*\d", dito))) and n not in de_outra for n, f in _numeros(dito))


def rotulo(texto: str, itens: list[dict[str, Any]]) -> str:
    """O rótulo da medida em que os itens escolhidos diferem do primeiro e que o pedido não diz. Vazio quando não há. Os itens são a mesma coisa (contato/escolha_do_item.py, diferentes)."""
    if len(itens) < 2 or itens[0]["tipo"] != "material":
        return ""
    primeiro, *resto = [partes(i["descricao"])[1] for i in itens]
    for nome, valor in primeiro.items():
        valores = [outro[nome] for outro in resto if nome in outro]
        if (_e_medida(nome, valor) and any(_e_medida(nome, v) and _difere(v, valor) for v in valores)
                and not _escrita(texto, nome, [valor, *valores], [v for r, v in primeiro.items() if r != nome])):
            return nome
    return ""


def _outras(item: dict[str, Any], rotulo: str) -> set[str]:
    """As palavras dos valores do item, sem as da medida que falta."""
    return {p for r, v in partes(item["descricao"])[1].items() if r != rotulo for p in palavras(v) if not p[0].isdigit()}


def _perto(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 1.0


def uma_de_cada(texto: str, rotulo: str, escolhidos: list[dict[str, Any]], irmaos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Um item por medida, da menor para a maior: os que o modelo escolheu e, nas outras medidas, o irmão mais parecido com a sugestão. O irmão tem tudo o que o pedido diz e a sugestão tem, e é pelo
    menos tão parecido com ela quanto o mais diferente dos escolhidos. No empate fica o que mais órgãos compraram, e depois o de menor código. Vazio quando sobra uma medida só."""
    sugestao, por_medida = escolhidos[0], {}
    valor_de = lambda i: partes(i["descricao"])[1].get(rotulo, "")
    for item in escolhidos:
        if _e_medida(rotulo, valor_de(item)):
            por_medida.setdefault(_igual(valor_de(item)), item)
    dela, ditas = _outras(sugestao, rotulo), set(palavras(texto)) & set(palavras(sugestao["descricao"]))
    folga = min(_perto(dela, _outras(i, rotulo)) for i in por_medida.values())
    escritas = medidas(texto) & {n for r, v in partes(sugestao["descricao"])[1].items() if r != rotulo for n in medidas(v)}
    perto = [(_perto(dela, _outras(i, rotulo)), i) for i in irmaos if _e_medida(rotulo, valor_de(i)) and ditas <= set(palavras(i["descricao"])) and escritas <= medidas(i["descricao"])]
    for quanto, item in sorted(perto, key=lambda p: (-p[0], -p[1].get("orgaos", 0), p[1]["codigo"])):
        if quanto >= folga and all(_difere(valor_de(item), valor_de(outro)) for outro in por_medida.values()):
            por_medida[_igual(valor_de(item))] = item
    if len(por_medida) > MAXIMO:      # as escolhidas ficam, e depois as mais compradas
        ficam = [_igual(valor_de(i)) for i in escolhidos if _igual(valor_de(i)) in por_medida]
        ficam += sorted((m for m in por_medida if m not in ficam), key=lambda m: -por_medida[m].get("orgaos", 0))
        por_medida = {m: por_medida[m] for m in ficam[:MAXIMO]}
    return [por_medida[m] for m in sorted(por_medida)] if len(por_medida) > 1 else []


def do_catalogo(con: db.Conexao, texto: str, rotulo: str, codigos: list[int]) -> list[dict[str, Any]]:
    """uma_de_cada, com os irmãos que o Catálogo tem. codigos são os dos itens que o modelo escolheu, a sugestão primeiro."""
    achados = {l["codigo"]: dict(l) for l in con.execute(
        "SELECT tipo, codigo, descricao FROM item_do_catalogo_federal WHERE tipo = 'material' AND situacao = 'ativo' AND codigo = ANY(%s)", (codigos,)).fetchall()}
    escolhidos = [achados[c] for c in codigos if c in achados]
    if not escolhidos or escolhidos[0]["codigo"] != codigos[0] or not _e_medida(rotulo, partes(escolhidos[0]["descricao"])[1].get(rotulo, "")):
        return []
    return [{k: i[k] for k in ("tipo", "codigo", "descricao")} for i in uma_de_cada(texto, rotulo, escolhidos, do_mesmo_nome(con, codigos[0]))]


def do_mesmo_nome(con: db.Conexao, codigo: int) -> list[dict[str, Any]]:
    """Os itens ativos do Catálogo com o mesmo nome padrão do material, com quantos órgãos compraram cada um. A busca pelo nome usa o índice das palavras, porque o código do nome não tem índice."""
    return [dict(l) for l in con.execute(
        "SELECT c.tipo, c.codigo, c.descricao, coalesce(p.orgaos, 0) AS orgaos FROM item_do_catalogo_federal s "
        "JOIN item_do_catalogo_federal c ON c.busca @@ plainto_tsquery('portuguese', translate(lower(s.pdm_nome), 'áàâãäéèêëíìîïóòôõöúùûüçñ', 'aaaaaeeeeiiiiooooouuuucn')) "
        "AND c.pdm_codigo = s.pdm_codigo AND c.tipo = 'material' AND c.situacao = 'ativo' "
        "LEFT JOIN compra_do_item p ON p.do_catalogo AND NOT p.servico AND p.codigo = c.codigo WHERE s.tipo = 'material' AND s.codigo = %s ORDER BY c.codigo LIMIT %s",
        (codigo, LIDOS_DO_MESMO_NOME)).fetchall()]


def pergunta(rotulo: str) -> str:
    """Qual o tamanho? Qual a voltagem? Qual a quantidade de portas?"""
    qual, resto = _primeira(rotulo), rotulo.lower().split()[1:]
    nome = EM_PALAVRA_COMUM.get(qual, rotulo.lower().split()[0])
    if qual == "quantidade" and resto:
        nome += " " + " ".join(resto if resto[0] in ("de", "do", "da") else ["de", *resto])
    elif resto and resto[0] in QUE_FICAM:
        nome += " " + resto[0]
    return f"Qual {ARTIGO.get(qual, 'a')} {nome}?"


def _com_a_unidade(m: re.Match[str]) -> str:
    """"150kg" sai "150 kg", "32 l" sai "32 L", e a letra que não é unidade é parte do código: 14A."""
    espaco, letras = m[1], m[2]
    if letras in _FAMILIA or letras in _UNIDADES_ESCRITAS:
        return " " + _UNIDADES_ESCRITAS.get(letras, letras)
    return espaco + (letras.upper() if len(letras) == 1 else letras)


def valor(item: dict[str, Any], rotulo: str) -> str:
    """A medida do item como a pessoa escreve: 6 mm, 110 V, 32 L, 24, G."""
    dito = _limpo(partes(item["descricao"])[1].get(rotulo, ""))
    if _primeira(rotulo) in ("voltagem", "tensao") and re.search(r"1[12][057]\D+220", dito):
        return "bivolt"
    dito = re.sub(r"(?<=\d)(\s*)([a-z/]+)", _com_a_unidade, dito).strip()
    return dito.upper() if dito in LETRAS_DE_TAMANHO or re.fullmatch(r"(?i)[a-z]+\d+[a-z]*", dito) else dito
