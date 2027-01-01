"""O bom senso da pesquisa de preços: nenhum valor absurdo vira preço, e quem decide isso é a conta, sem perguntar nada ao modelo (27/12/2026).

Para que serve: a ração saiu a R$ 67,39 o quilo, porque o preço do saco de 20 quilos estava escrito como preço do quilo. A lavagem de roupa saiu a R$ 703.453, porque o preço do contrato inteiro estava
escrito como preço de um serviço.
Entrada: o item, com a unidade e a quantidade, e as compras parecidas que a busca achou, com a nota da semelhança do texto. O que o modelo disse delas não entra na referência.
O que acontece, nesta ordem:
1- `referencia`: quanto os outros órgãos e a própria prefeitura pagaram pela mesma coisa, só pelo texto e pela unidade, e só pelas compras que têm uma leitura só.
2- `reler`: a compra por quilo que diz "saco de 20 kg" tem duas leituras, a da caixa com 100 e a do rolo de 100 metros também, e a compra de uma unidade só pode ser o contrato inteiro. Vale a leitura que combina com a referência. Quando nenhuma combina, ou
   quando não há referência e a dúvida é grande, a compra não entra na conta, com o motivo.
   Entre a caixa e a unidade, quem decide é o pedido: ele já diz "unidade", e o preço é o de uma. A caixa só entra na conta dividida por quantas vêm nela (`_por_unidade`).
   Entre o rolo e o metro, decide o que a prefeitura já pagou. Quando ela nunca comprou, o valor sai com o metro, que é o mais provável (`_do_rolo`).
   Nos dois casos a compra guarda a outra leitura, e a pessoa pode trocar na página. Nada espera por ela.
3- `longe`: o valor do item que fica muito longe da referência não vira preço. O item fica a cotar com as empresas, com o motivo em uma frase.
Saída: as compras relidas, e a frase do motivo ou "".
Os limites saíram da medida na base, com as compras de Contagem: estrategia/escritorio_2026-10/dados/precos_especificacao_2026-12-27.txt, no projeto empregabilidade.
Quem usa: contato/pesquisa_de_precos.py. Como se prova: tests/test_bom_senso_dos_precos.py.
"""
from __future__ import annotations

import math
import re
import statistics
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

from contato import busca_de_precos as busca
from contato import trava_das_unidades as trava

PARECIDA = 0.7              # a nota da compra que é a mesma coisa só pelo texto
BASTAM = 3                  # quantas compras dos outros órgãos fazem uma referência
COMBINA = 3.0               # até quantas vezes a leitura de uma compra pode ficar da referência
CONTADO = 100               # no item desta quantidade em diante, a compra de uma unidade só tem o preço do contrato inteiro: em 53% dos itens ela passou de 10 vezes o pago, e em 81% nos de mil ou mais
POUCAS_DE_SERVICO = 12      # no serviço contado, também a de 2 a 12, que são os meses do contrato: passou de 10 vezes o pago em 60%. No serviço de 2 a 99, só a de uma: 45%.
                            # No item de mil ou mais, a dúvida vai até a compra de 99 (a lavanderia de 22.500 serviços achou contratos de 24 meses, a R$ 596.660 cada um)
METROS_DO_ROLO = 20         # a compra que diz "rolo com 100 metros", quando o item é de CONTADO unidades ou mais e não diz rolo nem metro: a unidade dele pode ser o metro
CUSTA_O_METRO = 0.5         # abaixo disto ninguém compra por metro, e a unidade é o rolo (a fita adesiva, o barbante, o fio dental)
CAIXA_PEQUENA = 6           # a embalagem de menos que isto não faz a pergunta: o par de pilhas custa duas vezes a pilha, e entre duas marcas a diferença é a mesma
METRO_APARECE = 0.25        # há preço de um metro nas compras quando as dele são ao menos esta parte das do rolo
SEPARADAS = 0.5             # a compra avulsa com o preço da caixa só é a caixa quando os dois grupos estão longe: o preço do meio de um é o do outro vezes ao menos esta parte do que vem nela. Na de 12, 6 vezes
POR_METRO, POR_UNIDADE = "por metro", "por unidade"
CONCORDA = 2.0              # mais da metade das compras usadas fica até esta distância do valor
LONGE_DOS_OUTROS = 8.0      # com estes limites a trava barrou 8 de 125 valores certos (até 3 vezes o pago), e 12 de 38 errados, em 210 itens de Contagem com o preço pago
LONGE_DAQUI = 10.0
LONGE_DA_MAIORIA = 10.0     # o valor a esta distância da maioria das compras lidas nunca sai como resolvido
_SERVICO = re.compile(r"\b(?:servic|locac|manutenc|prestac|contratac|aluguel)")
_EMBALA = frozenset(("volume", "peso", "folha"))
_ROLO = r"(?:rolos?|rl|bobinas?|carretel|carreteis)"
_METROS = r"(\d+(?:[.,]\d+)?)\s*(?:m|mts?|metros?)\b"
_DO_ROLO = re.compile(rf"\b{_ROLO}\W{{0,3}}(?:(?:c|com|contendo|de)\b\W{{0,3}})?{_METROS}|\b{_METROS}\W{{0,3}}(?:por |cada |o |em )?{_ROLO}\b")
_POR_UNIDADE_OU_METRO = trava.SEM_MEDIDA | {"metro"}
_DIZ_O_ROLO = re.compile(rf"\b(?:{_ROLO}|metros?|\d+\s*mts?|\d+\s*m)\b")
DUVIDA = "duvida"           # o veredito da compra que é do mesmo item e não tem uma leitura segura do preço
DO_CONTRATO = "O preço parece ser o do contrato inteiro, e não o de uma unidade."
DA_EMBALAGEM = "O texto não diz se o preço é o de uma unidade ou o da embalagem inteira."
DE_OUTRO_TAMANHO = "A embalagem desta compra é de outro tamanho."
PRECO_DA_CAIXA = "O preço parece ser o da embalagem inteira, e a compra não diz quantas unidades vêm nela."
SO_CONTRATOS = "As compras achadas têm o preço do contrato inteiro, e nenhuma diz o preço de uma unidade."


def _e_servico(item: Mapping[str, Any]) -> bool:
    return bool(_SERVICO.search(busca.sem_acento(f"{item['texto'][:120]} {item['unidade'] or ''}")))


def _do_contrato(item: Mapping[str, Any], compra: Mapping[str, Any]) -> bool | None:
    """True quando a compra de poucas unidades é quase sempre o contrato inteiro, False quando pode ser, e None quando não há dúvida."""
    pede, dela, servico = float(item["quantidade"] or 1), compra["quantidade"] or 1, _e_servico(item)
    if pede > 1 and dela <= 1:
        return servico or pede >= CONTADO
    if servico and pede >= CONTADO and (dela <= POUCAS_DE_SERVICO or dela in trava.MESES_DO_CONTRATO):
        return True
    return servico if pede >= busca.MIL and dela < busca.COMPRA_CONTADA else None


def _embalagens(compra: Mapping[str, Any]) -> list[float]:
    """Quantas unidades da compra vêm na embalagem que o texto dela diz: a compra por quilo de um "saco de 20 kg" pode ter o preço do saco."""
    grupo, tamanho = trava.medida_de(compra["unidade"])
    return sorted(m / tamanho for m in busca.medidas(compra["descricao"]).get(grupo, ()) if m >= 2 * tamanho) if grupo in _EMBALA else []


def _outras_leituras(item: Mapping[str, Any], compra: Mapping[str, Any]) -> list[float]:
    """Quantas unidades do item podem vir em uma da compra, fora a conta que já veio com ela. São duas as dúvidas:
    1- A compra é por quilo e o texto diz "saco de 20 kg": o preço pode ser o do saco. Na base, das 30 que dava para conferir, 23 eram.
    2- O item é por unidade, e a compra da caixa de 100 luvas foi dividida por 100: a unidade do item pode ser a caixa. Na base, em 72 de 83 era."""
    cabe = compra.get("cabem") or 1
    if grupo := trava.medida_de(compra["unidade"])[0]:
        return [cabe * n for n in _embalagens(compra)] if grupo in _EMBALA else []
    return [1.0] if cabe != 1 and trava.nome(item["unidade"]) in trava.SEM_MEDIDA else []


def _perto(valor: float, referencia: float) -> float:
    return abs(math.log(valor / referencia))


def _nao_diz_o_rolo(item: Mapping[str, Any]) -> bool:
    """O item é de CONTADO unidades ou mais, a unidade não diz medida nenhuma e o texto não fala em rolo nem em metro: a unidade dele pode ser um dos dois."""
    return float(item["quantidade"] or 1) >= CONTADO and trava.nome(item["unidade"]) in trava.SEM_MEDIDA and not _e_servico(item) and not _DIZ_O_ROLO.search(busca.sem_acento(item["texto"]))


def falta_ver_as_antigas(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]]) -> bool:
    """No último ano alguém comprou a mesma coisa por metro ou por rolo, e o item não diz a medida. As compras mais antigas dizem se há dúvida. Sem elas, a mangueira de LED saía a R$ 769, o preço do rolo,
    contra R$ 13 pagos, porque o último ano sozinho já tinha três preços."""
    return _nao_diz_o_rolo(item) and any(l["nota"] >= PARECIDA and trava.nome(l["unidade"]) in ("metro", "rolo") for l in linhas)


class Duas(NamedTuple):
    """As duas medidas em que o preço do item pode estar: a pequena ("por metro") e a grande ("por rolo de 100 metros"), com o preço da grande e quantas pequenas vêm nela."""
    pequena: str
    grande: str
    preco: float
    cabem: float
    sugerida: str

    def de(self, valor: float) -> str | None:
        """A medida deste preço, ou None quando ele não combina com nenhuma das duas."""
        grande, pequena = _perto(valor, self.preco), _perto(valor, self.preco / self.cabem)
        return None if min(grande, pequena) > math.log(COMBINA) else self.grande if grande <= pequena else self.pequena


def _metros(compra: Mapping[str, Any]) -> float | None:
    """Os metros do rolo que o texto da compra diz."""
    return max((float((a or b).replace(",", ".")) for a, b in _DO_ROLO.findall(busca.sem_acento(compra["descricao"]))), default=None)


def _rolo(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]]) -> tuple[float, float, bool] | None:
    """(o preço do rolo inteiro, quantos metros ele tem, se outras compras têm o preço de um metro), quando a unidade do item pode ser o metro, ou None. A mangueira de LED, pedida em 100 unidades, saía a
    R$ 1.360,80, que é o rolo de 100 metros, e Contagem pagou R$ 13,84. São dois os casos: o preço de um metro aparece nas compras, ou a maior parte das que custam o rolo escreve que é o rolo. Na base, em
    58 itens em que isto entra, de 10.611 olhados, os valores certos (até 3 vezes o pago) foram de 12 para 37, e os errados de 15 para 12."""
    if not _nao_diz_o_rolo(item):
        return None
    parecidas = [(l["preco"], trava.nome(l["unidade"]), _DO_ROLO.findall(busca.sem_acento(l["descricao"]))) for l in linhas if l["nota"] >= PARECIDA and l["preco"] > 0]
    dizem = [(p, max(float((a or b).replace(",", ".")) for a, b in dela)) for p, unidade, dela in parecidas if dela and (unidade == "rolo" or unidade in trava.SEM_MEDIDA)]
    if not dizem:
        return None
    preco, metros = statistics.median(p for p, _ in dizem), statistics.median_low(m for _, m in dizem)
    if metros < METROS_DO_ROLO or preco / metros < CUSTA_O_METRO:
        return None
    de_um_metro = sum(unidade in _POR_UNIDADE_OU_METRO and _perto(p, preco / metros) <= math.log(COMBINA) for p, unidade, _ in parecidas)
    do_rolo = [bool(dela) for p, unidade, dela in parecidas if (unidade == "rolo" or unidade in trava.SEM_MEDIDA) and _perto(p, preco) <= math.log(COMBINA)]
    if de_um_metro >= max(BASTAM, METRO_APARECE * len(do_rolo)):
        return preco, metros, True
    return (preco, metros, False) if sum(do_rolo) >= max(BASTAM, len(do_rolo) / 2) else None


def _de_uma_leitura(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]]) -> list[tuple[Mapping[str, Any], float]]:
    """(a compra, o preço de uma unidade do item), só das que são a mesma coisa pelo texto e têm uma leitura só."""
    saida = []
    for l in linhas:
        # a que o programa leu e tirou (contato/leitura_das_compras.py) não diz quanto custa o item, por mais parecido que seja o texto
        if l.get("lido") == "sai" or l["nota"] < PARECIDA or l["preco"] <= 0 or _embalagens(l) or _do_contrato(item, l) or (l["quantidade"] or 1) <= 1 < float(item["quantidade"] or 1):
            continue
        conta = trava.encaixar(item, l)
        if not (conta["nao"] or conta["por"]):
            saida.append((l, l["preco"] / (conta["cabem"] or 1)))
    return saida


def _compras_dela(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]], daqui: frozenset[int]) -> list[Mapping[str, Any]]:
    """As compras da prefeitura que dizem se ela paga este item por metro ou por rolo. Não servem:
    1- a de poucas unidades (2 rolos de cabo a R$ 120,00 não dizem o que são as 800 unidades de agora, que saíram a R$ 3,80);
    2- a que diz outra medida no texto (o cabo de 35 mm, quando o item é de 1,5 mm)."""
    pedidas, saida = busca.faixas(item["texto"]), []
    for l in linhas:
        if l["orgao_id"] not in daqui or l["nota"] < PARECIDA or l["preco"] <= 0 or l.get("veredito", "mesmo") not in ("mesmo", "outra_unidade") or trava.nome(l["unidade"]) not in trava.SEM_MEDIDA:
            continue
        ditas = busca.faixas(l["descricao"])
        if (l["quantidade"] or 1) >= CONTADO and not any(g in ditas and not busca.combinam(pedidas[g], ditas[g]) for g in pedidas):
            saida.append(l)
    return saida


def referencia(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]], daqui: frozenset[int] = frozenset()) -> dict[str, dict[str, float]]:
    """{"outros": {"valor", "quantas"}, "daqui": {...}}: o preço do meio de uma unidade do item nas compras que são a mesma coisa pelo texto. `daqui` são os órgãos da cidade da prefeitura."""
    achados: dict[str, list[float]] = {"outros": [], "daqui": []}
    if _rolo(item, linhas):         # a compra por unidade não diz se é o rolo ou o metro, e a dos outros não decide. Daqui serve o que se pagou
        achados["daqui"] = [l["preco"] for l in _compras_dela(item, linhas, daqui)]
    else:
        for l, valor in _de_uma_leitura(item, linhas):
            achados["daqui" if l["orgao_id"] in daqui else "outros"].append(valor)
    return {quem: {"valor": statistics.median(v), "quantas": len(v)} for quem, v in achados.items() if len(v) >= (1 if quem == "daqui" else BASTAM)}


def _base(ref: Mapping[str, Mapping[str, float]]) -> float | None:
    return (ref.get("outros") or ref.get("daqui") or {}).get("valor")


def _nome_da_caixa(compra: Mapping[str, Any]) -> str:
    """"por caixa com 100", "por cento" e, quando a unidade da compra não diz a embalagem, "por embalagem com 12"."""
    unidade = trava.nome(compra["unidade"])
    if unidade in trava.CONTADAS:
        return f"por {unidade}"
    return f"por {unidade if unidade in trava.JUNTA_VARIAS else 'embalagem'} com {trava.numero(compra['cabem'])}"


def _caixa(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]]) -> Duas | None:
    """O item é por unidade, e a compra da caixa de 100 foi dividida por 100. Alguma das compras precisa vir numa embalagem de verdade: a licença com 16 núcleos e a locação de 3 carros também dizem
    quantos vêm, e ninguém compra "por embalagem" delas. None também quando o texto do pedido já diz quantas vêm ("fardo contendo 64 unidades", "giz com 12 cores"): a unidade dele é a embalagem."""
    caixas = [l for l in linhas if l["veredito"] == "outra_unidade" and (l.get("cabem") or 1) > 1 and l["preco"] > 0 and _outras_leituras(item, l) == [1.0]]
    nomes = [_nome_da_caixa(l) for l in caixas if trava.nome(l["unidade"]) not in trava.SEM_MEDIDA]
    if not nomes or _e_servico(item) or trava.quantas_vem(item) - {1}:
        return None
    grande = max(dict.fromkeys(nomes), key=nomes.count)
    iguais = [l for l in caixas if _nome_da_caixa(l) == grande]
    if iguais[0]["cabem"] < CAIXA_PEQUENA or int(iguais[0]["cabem"]) in trava.contagens(busca.sem_acento(item["texto"])):
        return None
    return Duas(POR_UNIDADE, grande, statistics.median(l["preco"] for l in iguais), float(iguais[0]["cabem"]), POR_UNIDADE)


def _por_unidade(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]], duas: Duas) -> list[dict[str, Any]]:
    """As compras do item que o pedido diz ser por unidade. A da caixa que diz quantas vêm vale dividida por elas, e guarda também o preço da caixa, para a pessoa poder trocar. A compra avulsa vale como
    está, menos a que tem o preço da caixa sem dizer quantas vêm:
    1- quando alguém pagou por uma só, ela fica fora, porque o programa não sabe quantas vêm nela;
    2- quando todas as avulsas têm o preço da caixa, todos compraram a caixa (a luva), e ela se divide como as outras.
    Com os preços avulsos num grupo só, espalhado, não há caixa escondida: o pano de chão vai de R$ 2 a R$ 15."""
    avulsas = {l["id"]: l["preco"] for l, _ in _de_uma_leitura(item, linhas) if not l.get("cabem")}
    avulsas |= {l["id"]: l["preco"] for l in linhas if l["veredito"] == "mesmo" and not l.get("cabem") and not l.get("por") and l["preco"] > 0 and not _do_contrato(item, l)}
    da_caixa, de_uma = ([v for v in avulsas.values() if duas.de(v) == nome] for nome in (duas.grande, POR_UNIDADE))
    um_grupo_so = bool(da_caixa and de_uma) and statistics.median(da_caixa) < SEPARADAS * duas.cabem * statistics.median(de_uma)

    def leituras(l: Mapping[str, Any]) -> dict[str, float]:
        if tem := l.get("cabem"):
            return {POR_UNIDADE: tem, **({duas.grande: 1.0} if tem == duas.cabem else {})}
        if um_grupo_so or (l["preco"] < duas.preco and duas.de(l["preco"]) != duas.grande):
            return {POR_UNIDADE: 1.0}
        if duas.de(l["preco"]) != duas.grande:      # uma caneta não custa mais do que três caixas delas
            return {}
        return {duas.grande: 1.0} if de_uma else {POR_UNIDADE: duas.cabem, duas.grande: 1.0}

    def lida(l: Mapping[str, Any]) -> dict[str, Any]:
        if l["veredito"] not in ("mesmo", "outra_unidade") or l.get("por") or l["preco"] <= 0:
            return dict(l)
        if not (ditas := leituras(l)):
            return {**l, "veredito": DUVIDA, "cabem": None, "porque": PRECO_DA_CAIXA}
        return {**l, "veredito": "mesmo", "cabem": None, "leituras": ditas, "sugerida": POR_UNIDADE, "porque": "" if POR_UNIDADE in ditas else PRECO_DA_CAIXA}
    return [lida(l) for l in linhas]


def _do_rolo(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]]) -> Duas | None:
    """O metro e o rolo. O metro é o sugerido: dos 58 itens medidos com o preço pago, em 44 era ele, e em 3 era o rolo."""
    rolo = _rolo(item, linhas)
    return Duas(POR_METRO, f"por rolo de {trava.numero(rolo[1])} metros", rolo[0], rolo[1], POR_METRO) if rolo else None


def _leituras(duas: Duas, l: Mapping[str, Any]) -> dict[str, float]:
    """{medida: quantas dela vêm em uma da compra}, entre o metro e o rolo. O rolo de outro tamanho só serve ao metro, com o tamanho dele. Vazio quando o preço não combina com nenhuma."""
    unidade, preco = trava.nome(l["unidade"]), l["preco"]

    def inteira(tem: float) -> dict[str, float]:
        return {duas.pequena: tem, **({duas.grande: 1.0} if tem == duas.cabem else {})}
    if unidade == "metro":
        return {} if duas.de(preco) == duas.grande else {POR_METRO: 1.0}
    if trava.medida_de(unidade)[0]:
        return {}
    tem, um = _metros(l), duas.preco / duas.cabem
    if tem and unidade == "rolo":
        return inteira(tem)
    if tem:
        do_rolo, do_metro = _perto(preco / tem, um), _perto(preco, um)
        return {} if min(do_rolo, do_metro) > math.log(COMBINA) else inteira(tem) if do_rolo <= do_metro else {POR_METRO: 1.0}
    qual = duas.de(preco)
    if qual == duas.grande:
        return inteira(duas.cabem)
    return {POR_METRO: 1.0} if unidade != "rolo" and qual else {}


def _da_prefeitura(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]], duas: Duas, daqui: frozenset[int]) -> str | None:
    """Entre o rolo e o metro, a medida que a prefeitura já pagou por este item, quando todas as compras dela dizem a mesma. A que comprou dos dois jeitos (a mangueira corrugada, a R$ 119,00 e a R$ 2,30) não diz qual é o de
    agora, e quem responde é a pessoa."""
    dela = {duas.de(l["preco"]) for l in _compras_dela(item, linhas, daqui) if not l.get("cabem")}
    return dela.pop() if len(dela) == 1 else None


def _na_medida(l: Mapping[str, Any], duas: Duas, qual: str | None) -> dict[str, Any]:
    """A compra lida pela medida que a prefeitura já pagou (`qual`) ou, sem ela, com as duas leituras, para a pessoa escolher."""
    if l["veredito"] not in ("mesmo", "outra_unidade") or l.get("por") not in (None, "", "metro"):
        return dict(l)
    leituras = _leituras(duas, l)
    if not leituras or (qual and qual not in leituras):
        return {**l, "veredito": DUVIDA, "cabem": None, "por": None, "porque": DE_OUTRO_TAMANHO if leituras else DA_EMBALAGEM}
    if qual:
        return {**l, "por": None, "medida": qual, **como_se_le(leituras[qual], qual)}
    return {**l, "por": None, "veredito": "mesmo", "cabem": None, "porque": "", "leituras": leituras, "sugerida": duas.sugerida, "o_pedido_nao_diz": f"se o preço é {duas.pequena} ou {duas.grande}"}


def como_se_le(cabem: float, medida: str) -> dict[str, Any]:
    """O que a leitura escreve na compra: a conta da embalagem, ou nada quando o preço já é o da medida."""
    if cabem == 1:
        return {"veredito": "mesmo", "cabem": None, "porque": ""}
    return {"veredito": "outra_unidade", "cabem": cabem, "porque": f"o preço é o da embalagem inteira, que tem {trava.quanto(cabem, medida.removeprefix('por '))}"}


def reler(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]], ref: Mapping[str, Mapping[str, float]], daqui: frozenset[int] = frozenset()) -> list[dict[str, Any]]:
    """As compras com a leitura certa do preço. A que não tem leitura segura sai da conta, com o motivo. A que tem duas sai com as duas em `leituras`, e a mais
    provável em `sugerida`."""
    if rolo := _do_rolo(item, linhas):
        qual = _da_prefeitura(item, linhas, rolo, daqui)
        return [_na_medida(l, rolo, qual) for l in linhas]
    if caixa := _caixa(item, linhas):
        return _por_unidade(item, linhas, caixa)
    base, saida = _base(ref), []
    for l in linhas:
        contrato, outras = _do_contrato(item, l), _outras_leituras(item, l)
        if l["veredito"] not in ("mesmo", "outra_unidade") or l.get("por") or (contrato is None and not outras):
            saida.append(dict(l))
            continue
        cabe = l.get("cabem") or 1
        melhor = min((cabe, *outras), key=lambda n: _perto(l["preco"] / n, base)) if base else cabe
        if _perto(l["preco"] / melhor, base) > math.log(COMBINA) if base else (contrato or outras):       # nenhuma leitura combina com o que os outros pagaram, ou não há com o que conferir
            saida.append({**l, "veredito": DUVIDA, "cabem": None, "porque": DO_CONTRATO if contrato or not outras else DA_EMBALAGEM})
        elif melhor == cabe:
            saida.append(dict(l))
        else:
            saida.append({**l, **como_se_le(melhor, l["unidade"]), **({"porque": f"o preço é o da embalagem inteira, que tem {trava.quanto(melhor / cabe, l['unidade'])}"} if melhor != 1 else {})})
    return saida


def pelo_tamanho(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]]) -> dict[Any, str]:
    """{compra: "pacote de 5 quilos"}, quando o item é um pacote de uma coisa só, o pedido não diz o tamanho dele e as compras que servem são de mais de um. O açúcar em pacote saía com o de 1 e o de 5 quilos
    na mesma conta. Vazio quando não há o que perguntar."""
    embala = trava.embalagem(item["unidade"])
    if embala not in trava.DE_UMA_COISA_SO or trava.quantas_vem(item) or any(trava.tamanhos(item, g) for g in ("peso", "volume")):
        return {}
    ditos = {l["id"]: d for l in linhas if l["vale"] is not None and l["veredito"] == "mesmo" and (d := trava.do_pacote(l))}
    return {n: f"{'saco' if embala == 'saco' else 'pacote'} de {trava.da_medida(t, g)}" for n, (g, t) in ditos.items()} if len(set(ditos.values())) > 1 else {}


def longe(valor: float | None, ref: Mapping[str, Mapping[str, float]], e_por_isso: str = ", e por isso não vira preço") -> str:
    """Por que o valor não vira preço, em uma frase, ou "". Com `e_por_isso` vazio a frase é só o aviso da distância."""
    for quem, limite, nome in (("daqui", LONGE_DAQUI, "o que a prefeitura já pagou"), ("outros", LONGE_DOS_OUTROS, "o que outros órgãos pagaram")):
        if valor and (dela := ref.get(quem)) and _perto(valor, dela["valor"]) > math.log(limite):
            vezes = max(valor / dela["valor"], dela["valor"] / valor)
            conta = f"é {vezes:.0f} vezes {nome}" if valor > dela["valor"] else f"é {vezes:.0f} vezes menor que {nome}"
            return f"O valor achado, {busca.reais(valor)}, {conta} ({busca.reais(dela['valor'])}){e_por_isso}."
    return ""


def discordam(valem: Sequence[float]) -> bool:
    """A metade das compras, ou mais, fica longe do valor do meio delas."""
    valor = busca.meio(valem) or 0.0
    return len(valem) > 1 and 2 * sum(_perto(v, valor) <= math.log(CONCORDA) for v in valem) <= len(valem)


def da_maioria(valor: float, lidas: Sequence[float]) -> float | None:
    """O preço do meio das compras lidas, quando o valor está LONGE_DA_MAIORIA vezes ou mais acima ou abaixo da maioria delas. None quando não está."""
    distantes = sum(_perto(valor, v) >= math.log(LONGE_DA_MAIORIA) - 1e-9 for v in lidas if v > 0)
    return busca.meio(lidas) if valor > 0 and 2 * distantes > len(lidas) else None


def a_cotar(precos: Sequence[Mapping[str, Any]], da_pessoa: bool = False, com_medida: bool = False) -> str:
    """Por que o item fica a cotar com as empresas, em uma frase, ou "". `precos` são as compras do item como ficam guardadas, com a referência em cada uma. `da_pessoa` é quando ela disse qual é o tipo
    ou a medida: a referência mistura todos (a cadeira de rodas simples e a motorizada), e não serve para barrar a escolha dela. `com_medida` é quando o valor já é o da medida mais provável: as compras dela que não concordam dão um valor
    incerto, com o menor e o maior, e ele não some."""
    valem = sorted(p["vale"] for p in precos if p["usa"])
    if not valem:
        return SO_CONTRATOS if any(DO_CONTRATO in (p.get("motivo") or "") for p in precos) else ""
    valor = busca.meio(valem) or 0.0
    if discordam(valem) and not com_medida:
        return f"As compras achadas vão de {busca.reais(valem[0])} a {busca.reais(valem[-1])}, longe demais uma da outra, e por isso o valor do meio delas não vira preço."
    return "" if da_pessoa else longe(valor, next((p["referencia"] for p in precos if p.get("referencia")), {}))


def sem_modelo(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]], daqui: frozenset[int] = frozenset()) -> list[dict[str, Any]]:
    """As compras parecidas pelo texto, já relidas e com a referência, para o preço provisório, que sai antes de o modelo responder. A que não tem leitura segura não entra. Na dúvida de medida só entram
    as que são a mesma coisa pelo texto, porque ninguém conferiu as outras."""
    ref = referencia(item, linhas, daqui)
    lidas = [{**l, "referencia": ref} for l in reler(item, [{**l, "veredito": "mesmo"} for l in linhas], ref, daqui) if l["veredito"] != DUVIDA]
    return [l for l in lidas if l["nota"] >= PARECIDA] if busca.pela_medida(lidas) else lidas
