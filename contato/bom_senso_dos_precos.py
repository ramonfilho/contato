"""O bom senso da pesquisa de preços: nenhum valor absurdo vira preço, e quem decide isso é a conta, sem perguntar nada ao modelo (27/12/2026).

Para que serve: a ração saiu a R$ 67,39 o quilo, porque o preço do saco de 20 quilos estava escrito como preço do quilo. A lavagem de roupa saiu a R$ 703.453, porque o preço do contrato inteiro estava
escrito como preço de um serviço.
Entrada: o item, com a unidade e a quantidade, e as compras parecidas que a busca achou, com a nota da semelhança do texto. O que o modelo disse delas não entra na referência.
O que acontece, nesta ordem:
1- `referencia`: quanto os outros órgãos e a própria prefeitura pagaram pela mesma coisa, só pelo texto e pela unidade, e só pelas compras que têm uma leitura só.
2- `reler`: a compra por quilo que diz "saco de 20 kg" tem duas leituras, a da caixa com 100 também, e a compra de uma unidade só pode ser o contrato inteiro. Vale a leitura que combina com a referência. Quando nenhuma combina, ou
   quando não há referência e a dúvida é grande, a compra não entra na conta, com o motivo.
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
from typing import Any

from contato import busca_de_precos as busca
from contato import trava_das_unidades as trava

PARECIDA = 0.7              # a nota da compra que é a mesma coisa só pelo texto
BASTAM = 3                  # quantas compras dos outros órgãos fazem uma referência
COMBINA = 3.0               # até quantas vezes a leitura de uma compra pode ficar da referência
CONTADO = 100               # no item desta quantidade em diante, a compra de uma unidade só tem o preço do contrato inteiro: em 53% dos itens ela passou de 10 vezes o pago, e em 81% nos de mil ou mais
POUCAS_DE_SERVICO = 12      # no serviço contado, também a de 2 a 12, que são os meses do contrato: passou de 10 vezes o pago em 60%. No serviço de 2 a 99, só a de uma: 45%.
                            # No item de mil ou mais, a dúvida vai até a compra de 99 (a lavanderia de 22.500 serviços achou contratos de 24 meses, a R$ 596.660 cada um)
CONCORDA = 2.0              # mais da metade das compras usadas fica até esta distância do valor
LONGE_DOS_OUTROS = 8.0      # com estes limites a trava barrou 8 de 125 valores certos (até 3 vezes o pago), e 12 de 38 errados, em 210 itens de Contagem com o preço pago
LONGE_DAQUI = 10.0
_SERVICO = re.compile(r"\b(?:servic|locac|manutenc|prestac|contratac|aluguel)")
_EMBALA = frozenset(("volume", "peso", "folha"))
DUVIDA = "duvida"           # o veredito da compra que é do mesmo item e não tem uma leitura segura do preço
DO_CONTRATO = "O preço parece ser o do contrato inteiro, e não o de uma unidade."
DA_EMBALAGEM = "O texto não diz se o preço é o de uma unidade ou o da embalagem inteira."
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


def referencia(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]], daqui: frozenset[int] = frozenset()) -> dict[str, dict[str, float]]:
    """{"outros": {"valor", "quantas"}, "daqui": {...}}: o preço do meio de uma unidade do item nas compras que são a mesma coisa pelo texto. `daqui` são os órgãos da cidade da prefeitura."""
    achados: dict[str, list[float]] = {"outros": [], "daqui": []}
    for l in linhas:
        if l["nota"] < PARECIDA or l["preco"] <= 0 or _embalagens(l) or _do_contrato(item, l) or (l["quantidade"] or 1) <= 1 < float(item["quantidade"] or 1):
            continue
        conta = trava.encaixar(item, l)
        if not (conta["nao"] or conta["por"]):
            achados["daqui" if l["orgao_id"] in daqui else "outros"].append(l["preco"] / (conta["cabem"] or 1))
    return {quem: {"valor": statistics.median(v), "quantas": len(v)} for quem, v in achados.items() if len(v) >= (1 if quem == "daqui" else BASTAM)}


def _base(ref: Mapping[str, Mapping[str, float]]) -> float | None:
    return (ref.get("outros") or ref.get("daqui") or {}).get("valor")


def reler(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]], ref: Mapping[str, Mapping[str, float]]) -> list[dict[str, Any]]:
    """As compras com a leitura certa do preço. A que não tem leitura segura sai da conta, com o motivo."""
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
        elif melhor == 1:
            saida.append({**l, "veredito": "mesmo", "cabem": None, "porque": ""})
        else:
            saida.append({**l, "veredito": "outra_unidade", "cabem": melhor, "porque": f"o preço é o da embalagem inteira, que tem {trava.quanto(melhor / cabe, l['unidade'])}"})
    return saida


def longe(valor: float | None, ref: Mapping[str, Mapping[str, float]]) -> str:
    """Por que o valor não vira preço, em uma frase, ou ""."""
    for quem, limite, nome in (("daqui", LONGE_DAQUI, "o que a prefeitura já pagou"), ("outros", LONGE_DOS_OUTROS, "o que outros órgãos pagaram")):
        if valor and (dela := ref.get(quem)) and _perto(valor, dela["valor"]) > math.log(limite):
            vezes = max(valor / dela["valor"], dela["valor"] / valor)
            conta = f"é {vezes:.0f} vezes {nome}" if valor > dela["valor"] else f"é {vezes:.0f} vezes menor que {nome}"
            return f"O valor achado, {busca.reais(valor)}, {conta} ({busca.reais(dela['valor'])}), e por isso não vira preço."
    return ""


def a_cotar(precos: Sequence[Mapping[str, Any]], da_pessoa: bool = False) -> str:
    """Por que o item fica a cotar com as empresas, em uma frase, ou "". `precos` são as compras do item como ficam guardadas, com a referência em cada uma. `da_pessoa` é quando ela disse qual é o tipo
    ou a medida: a referência mistura todos (a cadeira de rodas simples e a motorizada), e não serve para barrar a escolha dela."""
    valem = sorted(p["vale"] for p in precos if p["usa"])
    if not valem:
        return SO_CONTRATOS if any(DO_CONTRATO in (p.get("motivo") or "") for p in precos) else ""
    valor = busca.meio(valem) or 0.0
    if len(valem) > 1 and 2 * sum(_perto(v, valor) <= math.log(CONCORDA) for v in valem) <= len(valem):
        return f"As compras achadas vão de {busca.reais(valem[0])} a {busca.reais(valem[-1])}, longe demais uma da outra, e por isso o valor do meio delas não vira preço."
    return "" if da_pessoa else longe(valor, next((p["referencia"] for p in precos if p.get("referencia")), {}))


def sem_modelo(item: Mapping[str, Any], linhas: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """As compras parecidas pelo texto, já relidas e com a referência, para o preço provisório, que sai antes de o modelo responder. A que não tem leitura segura não entra."""
    ref = referencia(item, linhas)
    return [{**l, "referencia": ref} for l in reler(item, [{**l, "veredito": "mesmo"} for l in linhas], ref) if l["veredito"] != DUVIDA]
