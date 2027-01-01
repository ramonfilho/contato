"""A trava das unidades de medida da pesquisa de preços: o preço de uma compra só entra na conta de um item quando a passagem de uma unidade para a outra é segura (27/12/2026).

Para que serve: sem ela, a limpeza de caixa d'água comprada por metro cúbico entrou como se fosse por litro, e o litro saiu a R$ 105, contra R$ 0,10 do contrato.
Entrada: o texto e a unidade do item, o texto e a unidade da compra, e o que o modelo pequeno leu sobre quanto vem em uma unidade de cada um.
O que acontece, nesta ordem:
1- As duas são medidas de verdade (litro, quilo, metro, hora, mês): a conta sai da tabela deste arquivo, e nunca do modelo. Entre medidas de coisas diferentes, como litro e metro, não há conta.
2- Só uma é medida de verdade: a conta sai quando o texto do outro lado diz, uma vez só, quanto vem nele ("galão de 5 litros"). O item que não diz a medida dele ("22.500 serviços") não ganha
   conta: a compra volta com `por`, que é a medida dela, e quem escolhe a medida é a pessoa.
3- Nenhuma é: a caixa, o pacote e o kit só valem uma unidade quando os dois textos dizem a mesma embalagem. Senão, a conta só sai com os dois tamanhos escritos e na mesma medida.
   O pacote que guarda uma coisa só e diz o peso ("AÇÚCAR 5KG") é uma unidade. Quando o pedido não diz o tamanho dele, quem pergunta é bom_senso_dos_precos.pelo_tamanho.
O tamanho pode estar na descrição ou no campo da unidade ("Embalagem 400,00 G", "Fardo 64 RO"). O motivo só diz que o texto da compra não traz o tamanho quando ele não traz mesmo. Quando quem não
diz é o pedido, ou quando o texto diz mais de um tamanho, é isso que sai escrito.
Saída: {"cabem", "por", "nao", "porque"}. `cabem` é quantas unidades do item vêm em uma da compra, e `nao` diz que não há conta segura.
Quem usa: contato/juiz_dos_precos.py. Como se prova: tests/test_trava_das_unidades.py.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from contato import busca_de_precos as busca

OUTRA_EMBALAGEM = "a embalagem é outra, e o texto não diz quanto vem nela"
# o nome da medida: o que ela mede, e quantas vezes a menor cabe nela
_FIXAS = {"mililitro": ("volume", 1), "litro": ("volume", 1000), "metro cúbico": ("volume", 1_000_000), "miligrama": ("peso", .001), "grama": ("peso", 1), "quilo": ("peso", 1000),
          "tonelada": ("peso", 1_000_000), "milímetro": ("tamanho", 1), "centímetro": ("tamanho", 10), "metro": ("tamanho", 1000), "quilômetro": ("tamanho", 1_000_000), "metro quadrado": ("área", 1),
          "hectare": ("área", 10_000), "minuto": ("tempo", 1), "hora": ("tempo", 60), "diária": ("diária", 1), "mês": ("meses", 1), "bimestre": ("meses", 2), "trimestre": ("meses", 3),
          "semestre": ("meses", 6), "ano": ("meses", 12), "folha": ("folha", 1)}
CONTADAS = {"dúzia": 12, "cento": 100, "milheiro": 1000}       # contra a unidade, também são contas certas
_MAIS_NOMES = {"mililitro": "ml mililitro mililitros", "miligrama": "mg miligrama miligramas", "grama": "g gr grs grama gramas", "tonelada": "t ton tonelada toneladas",
               "milímetro": "mm milimetro milimetros", "centímetro": "cm centimetro centimetros", "hectare": "ha hectare hectares", "minuto": "min minuto minutos", "bimestre": "bimestre bimestral",
               "trimestre": "trimestre trimestral", "semestre": "semestre semestral", "ano": "ano anos anual", "folha": "folha folhas fl fls", "dúzia": "dz duzia duzias", "cento": "cento centos ct",
               "milheiro": "milheiro milheiros mil mlh"}
_DO_NOME = {s: nome for nome, siglas in _MAIS_NOMES.items() for s in siglas.split()}
JUNTA_VARIAS = frozenset(("caixa", "pacote", "conjunto", "fardo", "cartela", "par", "bloco", "resma", "saco"))      # a embalagem que costuma trazer mais de uma
SEM_MEDIDA = frozenset((None, "unidade", "outro", "outros", "outra", "outras", "na", "diversos", "verba", "global"))
MESES_DO_CONTRATO = frozenset((12, 24, 36, 48, 60))         # doze unidades de um serviço contínuo são os doze meses dele
# a embalagem que guarda uma coisa só, vendida a peso ou a volume. Abaixo de 100 g ou 100 ml ela guarda várias: o sachê de 5 g vem em pacote de 400
DE_UMA_COISA_SO, PESO_DE_PACOTE, FOLGA_DO_PACOTE = frozenset(("pacote", "saco", "emb", "embalagem", "pt")), 100, 0.15
_GUARDA = (r"(?:pct|pcte|pacotes?|pac|embalage(?:m|ns)|embalad[oa]s?|emb|latas?|sacos?|sacolas?|fardos?|caixas?|cx|galao|galoes|frascos?|baldes?|potes?|garrafas?|bombonas?|unidades?|"
           r"peso liquido|contendo|acondicionad[oa]s?)")
_NA_EMBALAGEM = re.compile(rf"\b{_GUARDA}\b[^\d.;|]{{0,30}}(?=\d)")
_AVULSAS = (r"(?:un|und|unid|unids|unidades?|pecas?|pcs|ro|rl|rolos?|comprimidos?|capsulas?|tiras|copos?|garrafas?|garrafinhas|frascos?|latas?|canetas?|lapis|agulhas?|seringas?|luvas?|mascaras?|envelopes|barras?|pilhas?|"
            r"lampadas?|fraldas?|sabonetes?|ampolas?|placas?|saches?|refis|bastoes|pares)")
_QUANTOS = r"(\d{1,3}(?:\.\d{3})+|\d+)"
_VARIAS = re.compile(rf"\b(?:pct|pcte|pacotes?|embalage(?:m|ns)|emb|fardos?|fd|caixas?|cx|cartelas?|blocos?|kits?|sacos?(?=\W{{0,3}}(?:com |contendo |de )?[\d.]+(?:,0+)?\s*un))\b\W{{0,3}}(?:(?:com|contendo|de|c)\b\W{{0,3}})?{_QUANTOS}(?:[.,]0+)?\s*(?:{_AVULSAS}\b|unidades|(?=\W*$|\s*[|)]|[.;-]\s))"
                     rf"|\b(?:com|contendo|c/?)\s*{_QUANTOS}\s*(?:{_AVULSAS}\b|unidades)")
_DENTRO_DE_OUTRA = re.compile(rf"\b0*(\d{{1,3}})\s*(?:pacotes|pcts?|embalagens|caixas|cartelas|sacos|mangas|tubos|unidades)\s*(?:com|de|c/?|contendo)\s*0*(\d{{1,3}})\s*{_AVULSAS}\b")
_NO_TOTAL = re.compile(rf"\btotalizando\W{{1,3}}{_QUANTOS}\s*{_AVULSAS}\b")
POR_EXTENSO = {"volume": (("litro", 1000), ("mililitro", 1)), "peso": (("quilo", 1000), ("grama", 1)), "tamanho": (("metro", 1000), ("centímetro", 10), ("milímetro", 1)), "folha": (("folha", 1),)}
_CONTAGEM = re.compile(r"\b(?:c/?|com|contendo|de)\s*(\d+)\b(?!\s*(?:mg|ml|cm|mm|kg|g|l|m|w|v|x)\b)|\b(\d+)\s*(?:un|und|unid|unidades|pecas|pcs|comprimidos|tiras|cores|pares)\b")


def nome(unidade: str | None) -> str | None:
    """O nome comum da unidade de uma fonte: "KILOGRAMA" é quilo, "M³" é metro cúbico, e "UND" é unidade."""
    limpo = busca.sem_acento(unidade or "").split("(")[0].strip(" .-/")
    primeira, junto = (limpo.split() or [""])[0].strip(".,-/"), limpo.replace(" ", "")
    if junto in ("m2", "m²", "metroquadrado", "metrosquadrados"):
        return "metro quadrado"
    if junto in ("m3", "m³", "metrocubico", "metroscubicos"):
        return "metro cúbico"
    return _DO_NOME.get(limpo) or _DO_NOME.get(primeira) or busca.unidade(unidade)


def medida_de(unidade: str | None) -> tuple[str, float]:
    """O que a unidade mede e quantas vezes a menor cabe nela: a de quilo é ("peso", 1000). A que não é medida volta ("", 1)."""
    return _FIXAS.get(nome(unidade) or "", ("", 1))


def quanto(quantas: float, unidade: str | None) -> str:
    """ "20 quilos", na unidade da compra."""
    return _por_extenso(quantas, nome(unidade))


def escrito(registro: Mapping[str, Any]) -> str:
    """Tudo o que o item ou a compra diz, com o campo da unidade, que também traz tamanho. A barra não deixa o número do fim da descrição colar na unidade."""
    return f"{registro.get('descricao') or registro.get('texto') or ''} | {registro.get('unidade') or ''}"


def tamanhos(registro: Mapping[str, Any], grupo: str) -> list[tuple[float, float]]:
    """Os tamanhos escritos de uma unidade, cada um com o menor e o maior valor. O campo da unidade vale antes da descrição. Nela, com mais de um número, vale o que vem junto do nome da embalagem:
    em "5,5 G DE GORDURA EM 100 G DO PRODUTO, EMBALAGEM CONTENDO 400 G", é 400 g."""
    achados = busca.faixas(registro.get("unidade") or "").get(grupo) or busca.faixas(escrito(registro)).get(grupo, frozenset())
    if len(achados) > 1:
        limpo = busca.sem_acento(busca.sem_numero_do_edital(escrito(registro)))
        achados = frozenset(t for m in _NA_EMBALAGEM.finditer(limpo) for t in busca.faixas(busca.no_comeco(limpo[m.end():])).get(grupo, ())) or achados
    return sorted(achados)


def _so_uma(registro: Mapping[str, Any], grupo: str) -> float | None:
    ditos = tamanhos(registro, grupo)
    return ditos[0][0] if len(ditos) == 1 and ditos[0][0] == ditos[0][1] else None


def quantas_vem(registro: Mapping[str, Any]) -> set[int]:
    """Quantas unidades vêm na embalagem: {64} em "FARDO CONTENDO 64 UNIDADES", em "Fardo 64 RO" e em "FARDO COM 16 PACOTES DE 4 ROLOS". O campo da unidade vale antes da descrição."""
    for t in (registro.get("unidade"), registro.get("descricao") or registro.get("texto")):
        limpo = busca.sem_acento(busca.sem_numero_do_edital(t or ""))
        if inteira := {int(a) * int(b) for a, b in _DENTRO_DE_OUTRA.findall(limpo)} | {int(n.replace(".", "")) for n in _NO_TOTAL.findall(limpo)}:
            return inteira
        if ditas := {int((a or b).replace(".", "")) for a, b in _VARIAS.findall(limpo)} - {0}:
            return ditas
    return set()


def do_pacote(registro: Mapping[str, Any]) -> tuple[str, float] | None:
    """O peso ou o volume da embalagem que guarda uma coisa só: ("peso", 5000) em "AÇÚCAR 5KG". None quando o texto não diz, diz mais de um ou diz que vêm várias dentro."""
    ditos = [(g, t) for g in ("peso", "volume") if (t := _so_uma(registro, g)) and t >= PESO_DE_PACOTE]
    return ditos[0] if len(ditos) == 1 and quantas_vem(registro) <= {1} else None


def contagens(texto: str) -> set[int]:
    return {int(a or b) for a, b in _CONTAGEM.findall(texto)}


def sem_conta(porque: str, por: str | None = None) -> dict[str, Any]:
    return {"cabem": None, "por": por, "nao": por is None, "porque": porque}


def _conta(cabem: float, porque: str) -> dict[str, Any]:
    return {"cabem": None if cabem == 1 else cabem, "por": None, "nao": False, "porque": "" if cabem == 1 else porque}


def numero(valor: float) -> str:
    texto = f"{valor:,.4f}".rstrip("0").rstrip(".")
    return texto.replace(",", " ").replace(".", ",").replace(" ", ".")


def _por_extenso(quantas: float, unidade: str | None) -> str:
    """ "5 litros", "1.000 metros quadrados" e "12 meses"."""
    um = unidade or "unidade"
    return f"{numero(quantas)} {um if quantas == 1 else 'meses' if um == 'mês' else ' '.join(p + 's' for p in um.split())}"


def da_medida(de: float, grupo: str, ate: float | None = None) -> str:
    """ "250 litros", "400 gramas" e, com as duas pontas, "250 a 300 litros"."""
    nomes = POR_EXTENSO.get(grupo, ((grupo, 1),))
    unidade, vezes = next(((n, v) for n, v in nomes if de >= v), nomes[-1])
    return _por_extenso(de / vezes, unidade) if ate in (None, de) else f"{numero(de / vezes)} a {_por_extenso(ate / vezes, unidade)}"


def embalagem(unidade: str | None) -> str:
    """O nome curto da unidade na frase: "embalagem 400,00 g" é embalagem."""
    return re.split(r"\s*[\d([]", nome(unidade) or "unidade")[0].strip(" -") or "unidade"


def _das_medidas(item: Mapping[str, Any], compra: Mapping[str, Any], do_item: str | None, da_compra: str | None) -> dict[str, Any]:
    """Ao menos uma das duas unidades é medida de verdade."""
    a, b = _FIXAS.get(do_item or ""), _FIXAS.get(da_compra or "")
    if a and b:
        if a[0] != b[0]:
            return sem_conta(f"a compra é por {da_compra}, e o pedido é por {do_item}")
        return _conta(b[1] / a[1], f"{_por_extenso(1, da_compra)} tem {_por_extenso(b[1] / a[1], do_item)}")
    grupo, tamanho = a or b or ("", 1)
    embalado, ditos = compra if a else item, []
    if grupo == "meses":
        if embalado.get("quantidade") in MESES_DO_CONTRATO:
            return _conta(1 / tamanho if a else tamanho, f"uma unidade do contrato é um mês, e {'o pedido' if a else 'a compra'} é por {do_item if a else da_compra}")
    elif ditos := tamanhos(embalado, grupo):
        if (varias := quantas_vem(embalado) - {1}) and nome(embalado["unidade"]) in ("caixa", "fardo", "conjunto"):
            return sem_conta(f"{'a compra' if a else 'o pedido'} é por {embalagem(embalado['unidade'])} com {numero(max(varias))}, e o texto não diz se o preço é o dela inteira")
        if (dito := _so_uma(embalado, grupo)) is not None:
            quantas = _por_extenso(dito / tamanho, do_item if a else da_compra)
            return _conta(dito / tamanho, f"uma unidade da compra tem {quantas}") if a else _conta(tamanho / dito, f"uma unidade do item tem {quantas}")
    if b and do_item in SEM_MEDIDA:
        return sem_conta("", por=da_compra)
    if ditos:
        falta = f"o texto {'da compra' if a else 'do pedido'} diz mais de um tamanho: {' e '.join(da_medida(de, grupo, ate) for de, ate in ditos[:3])}"
    else:
        falta = "o texto não diz a conta entre os dois" if a else f"o pedido não diz quanto vem em cada {embalagem(item['unidade'])}"
    return sem_conta(f"a compra é por {embalagem(compra['unidade'])}, o pedido é por {embalagem(item['unidade'])}, e {falta}")


def _dos_ditos(ditos: tuple[float, str, float, str]) -> dict[str, Any]:
    """Os dois tamanhos que o modelo leu, e que quem chama já conferiu nos textos. Folha contra folha tem conta, e unidade contra metro não tem."""
    minha, dela = (nome((m.split() or [""])[0]) for m in (ditos[1], ditos[3]))
    x, y = _FIXAS.get(minha or ""), _FIXAS.get(dela or "")
    if bool(x) != bool(y) or (x and y and x[0] != y[0]):
        return sem_conta(f"a compra é por {dela or 'unidade'}, e o pedido é por {minha or 'unidade'}")
    cabem = ditos[2] * (y[1] if y else 1) / (ditos[0] * (x[1] if x else 1))
    return _conta(cabem, f"uma unidade do item tem {numero(ditos[0])} {ditos[1]}, e uma da compra tem {numero(ditos[2])} {ditos[3]}".strip())


def _traz_do_item(item: Mapping[str, Any], compra: Mapping[str, Any]) -> int | None:
    """Quantas embalagens do pedido vêm na caixa da compra: 5, em "CAIXA COM 05 PACOTES DE 500 FOLHAS", num pedido por pacote."""
    do_item, da_compra = embalagem(item["unidade"]), embalagem(compra["unidade"])
    if do_item == da_compra or do_item not in JUNTA_VARIAS or da_compra not in JUNTA_VARIAS:
        return None
    nomes = "|".join(map(re.escape, busca.SIGLAS.get(do_item, do_item).split()))
    ditas = {int(n) for n in re.findall(rf"\b(?:com|contendo|c/?|de)\s*0*(\d{{1,3}})\s*(?:{nomes})\b", busca.sem_acento(compra["descricao"]))}
    return ditas.pop() if len(ditas) == 1 else None


def _uma_coisa_so(item: Mapping[str, Any], compra: Mapping[str, Any]) -> bool:
    """Uma das duas é um pacote, e o texto da compra diz o peso dele. O pacote de açúcar do pedido e a "unidade" de açúcar de 5 kg são a mesma embalagem, e o peso que o pedido diz precisa ser o dela."""
    unidades = {embalagem(r["unidade"]) for r in (item, compra)}
    if not unidades & DE_UMA_COISA_SO or not unidades <= DE_UMA_COISA_SO | SEM_MEDIDA or not (dela := do_pacote(compra)) or quantas_vem(item) - {1}:
        return False
    pedidos = tamanhos(item, dela[0])
    return not pedidos or busca.combinam(frozenset(pedidos), frozenset(((dela[1], dela[1]),)), FOLGA_DO_PACOTE)


def _outra_embalagem(item: Mapping[str, Any], compra: Mapping[str, Any]) -> str:
    """Por que não há conta entre as duas embalagens. O texto que diz o tamanho não ganha o motivo de que não diz."""
    da_compra, do_item, vem, peso = embalagem(compra["unidade"]), embalagem(item["unidade"]), sorted(quantas_vem(compra)), do_pacote(compra)
    embalada = da_compra in JUNTA_VARIAS | DE_UMA_COISA_SO
    if not vem and da_compra in ("caixa", "fardo", "conjunto"):       # o "200 ML" da caixa de copos é o de cada copo
        return f"a compra é por {da_compra}, e o texto não diz quantas unidades vêm {'nela' if da_compra == 'caixa' else 'nele'}"
    if not (vem or (embalada and peso)):
        return OUTRA_EMBALAGEM if embalada or da_compra == do_item else f"a compra é por {da_compra}, o pedido é por {do_item}, e o texto não diz se é a mesma embalagem"
    dito = f"com {' e com '.join(numero(n) for n in vem[:3])}" if vem else f"de {da_medida(peso[1], peso[0])}" if peso else ""
    return f"a compra é por {da_compra} {dito}, e o pedido é por {do_item}" + ("" if quantas_vem(item) else ", sem dizer quanto quer em cada uma" if do_item in SEM_MEDIDA else f", sem dizer quanto vem em cada {do_item}")


def encaixar(item: Mapping[str, Any], compra: Mapping[str, Any], ditos: tuple[float, str, float, str] | None = None, outra: bool = False, pelos_textos: bool = False) -> dict[str, Any]:
    """`ditos` é quanto vem em uma unidade do item, em que medida, quanto vem em uma da compra, e em que medida. `outra` é quando o modelo só disse que a embalagem é outra. Com `pelos_textos`, a caixa que
    diz quantas traz é dividida por elas, e quem confere depois se a unidade do pedido é a caixa é bom_senso_dos_precos."""
    do_item, da_compra = nome(item["unidade"]), nome(compra["unidade"])
    if do_item in _FIXAS or da_compra in _FIXAS:
        return _das_medidas(item, compra, do_item, da_compra)
    if do_item in CONTADAS or da_compra in CONTADAS:
        if any(u not in CONTADAS and u not in SEM_MEDIDA for u in (do_item, da_compra)):
            return sem_conta(f"a compra é por {embalagem(compra['unidade'])}, e o pedido é por {embalagem(item['unidade'])}")
        return _conta(CONTADAS.get(da_compra or "", 1) / CONTADAS.get(do_item or "", 1), f"a compra é por {da_compra or 'unidade'}, e o pedido é por {do_item or 'unidade'}")
    minhas, dela = quantas_vem(item), quantas_vem(compra)
    if pelos_textos and not dela and da_compra in JUNTA_VARIAS and (chama := re.search(r"[a-z]{4,}", busca.sem_acento(item["texto"]))):       # "CAIXA COM 2 CADEIRAS", num pedido de cadeira
        dela = {int(n) for n in re.findall(rf"\b(?:com|contendo|c/?)\s*(\d{{1,4}})\s*{chama[0][:-1]}\w*", busca.sem_acento(compra["descricao"]))}
    if len(dela) > 1 and da_compra in JUNTA_VARIAS:       # "EMBALAGEM CONTENDO 100 UNIDADES. CAIXA COM 2.500": o que se compra é a caixa
        chamam = "|".join(map(re.escape, busca.SIGLAS.get(da_compra, da_compra).split()))
        propria = re.findall(rf"\b(?:{chamam})\b\W{{0,3}}(?:(?:com|contendo|de|c)\b\W{{0,3}})?{_QUANTOS}", busca.sem_acento(compra["descricao"]))
        dela = dela.intersection(int(n.replace(".", "")) for n in propria) or dela
    if not minhas.isdisjoint(dela) and (item.get("quantidade") or 0) < busca.MIL:       # os dois textos dizem o fardo de 64, e a unidade do pedido é ele
        return _conta(1, "")
    if traz := _traz_do_item(item, compra):
        return _conta(float(traz), f"uma unidade da compra tem {_por_extenso(traz, embalagem(item['unidade']))}")
    if ditos:
        conta = _dos_ditos(ditos)
        if not conta["nao"]:
            return conta
        outra = True
    embaladas = {do_item, da_compra} <= SEM_MEDIDA | JUNTA_VARIAS | DE_UMA_COISA_SO
    if embaladas and minhas and dela and (item.get("quantidade") or 0) < busca.MIL:
        return sem_conta(f"a compra vem com {' ou com '.join(numero(n) for n in sorted(dela)[:3])}, e o pedido é com {' ou com '.join(numero(n) for n in sorted(minhas)[:3])}")
    if _uma_coisa_so(item, compra):
        return _conta(1, "")
    if dela - {1} and not minhas and do_item in SEM_MEDIDA and embalagem(compra["unidade"]) not in JUNTA_VARIAS | DE_UMA_COISA_SO:
        return sem_conta(f"o texto diz que vêm {numero(max(dela))}, e não diz se o preço é o de uma unidade ou o de todas")
    if pelos_textos and not minhas and len(dela) == 1 and do_item in SEM_MEDIDA and embalagem(compra["unidade"]) in JUNTA_VARIAS | DE_UMA_COISA_SO:       # a "Embalagem 100 UN" de luvas também
        return _conta(float(next(iter(dela))), f"uma unidade da compra tem {_por_extenso(next(iter(dela)), None)}")
    varias = [u for u in (do_item, da_compra) if u in JUNTA_VARIAS]
    if varias and do_item != da_compra:
        meu, seu = busca.sem_acento(item["texto"]), busca.sem_acento(compra["descricao"])
        # cada embalagem precisa estar escrita do outro lado: a resma não vale uma caixa só porque o item diz "caixa"
        diz = all(any(re.search(rf"\b{re.escape(s)}\b", outro) for s in busca.SIGLAS.get(u, u).split()) for u, outro in ((da_compra, meu), (do_item, seu)) if u in JUNTA_VARIAS)
        if not diz and contagens(meu).isdisjoint(contagens(seu)):
            return sem_conta(_outra_embalagem(item, compra))
    elif outra and not (dela and not minhas and do_item == da_compra):       # o que o pedido não diz não faz da caixa com 100 outra embalagem
        return sem_conta(_outra_embalagem(item, compra))
    return _conta(1, "")
