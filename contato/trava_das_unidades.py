"""A trava das unidades de medida da pesquisa de preços: o preço de uma compra só entra na conta de um item quando a passagem de uma unidade para a outra é segura (27/12/2026).

Para que serve: sem ela, a limpeza de caixa d'água comprada por metro cúbico entrou como se fosse por litro, e o litro saiu a R$ 105, contra R$ 0,10 do contrato.
Entrada: o texto e a unidade do item, o texto e a unidade da compra, e o que o modelo pequeno leu sobre quanto vem em uma unidade de cada um.
O que acontece, nesta ordem:
1- As duas são medidas de verdade (litro, quilo, metro, hora, mês): a conta sai da tabela deste arquivo, e nunca do modelo. Entre medidas de coisas diferentes, como litro e metro, não há conta.
2- Só uma é medida de verdade: a conta sai quando o texto do outro lado diz, uma vez só, quanto vem nele ("galão de 5 litros"). O item que não diz a medida dele ("22.500 serviços") não ganha
   conta: a compra volta com `por`, que é a medida dela, e quem escolhe a medida é a pessoa.
3- Nenhuma é: a caixa, o pacote e o kit só valem uma unidade quando os dois textos dizem a mesma embalagem. Senão, a conta só sai com os dois tamanhos escritos e na mesma medida.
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
_CONTADAS = {"dúzia": 12, "cento": 100, "milheiro": 1000}       # contra a unidade, também são contas certas
_MAIS_NOMES = {"mililitro": "ml mililitro mililitros", "miligrama": "mg miligrama miligramas", "grama": "g gr grs grama gramas", "tonelada": "t ton tonelada toneladas",
               "milímetro": "mm milimetro milimetros", "centímetro": "cm centimetro centimetros", "hectare": "ha hectare hectares", "minuto": "min minuto minutos", "bimestre": "bimestre bimestral",
               "trimestre": "trimestre trimestral", "semestre": "semestre semestral", "ano": "ano anos anual", "folha": "folha folhas fl fls", "dúzia": "dz duzia duzias", "cento": "cento centos ct",
               "milheiro": "milheiro milheiros mil mlh"}
_DO_NOME = {s: nome for nome, siglas in _MAIS_NOMES.items() for s in siglas.split()}
JUNTA_VARIAS = frozenset(("caixa", "pacote", "conjunto", "fardo", "cartela", "par", "bloco", "resma", "saco"))      # a embalagem que costuma trazer mais de uma
SEM_MEDIDA = frozenset((None, "unidade", "outro", "outros", "outra", "outras", "na", "diversos", "verba", "global"))
MESES_DO_CONTRATO = frozenset((12, 24, 36, 48, 60))         # doze unidades de um serviço contínuo são os doze meses dele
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


def _so_uma(texto: str, grupo: str) -> float | None:
    achadas = busca.medidas(texto).get(grupo, ())
    return next(iter(achadas)) if len(achadas) == 1 else None


def _contagens(texto: str) -> set[int]:
    return {int(a or b) for a, b in _CONTAGEM.findall(texto)}


def _sem_conta(porque: str, por: str | None = None) -> dict[str, Any]:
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


def _das_medidas(item: Mapping[str, Any], compra: Mapping[str, Any], do_item: str | None, da_compra: str | None) -> dict[str, Any]:
    """Ao menos uma das duas unidades é medida de verdade."""
    a, b = _FIXAS.get(do_item or ""), _FIXAS.get(da_compra or "")
    if a and b:
        if a[0] != b[0]:
            return _sem_conta(f"a compra é por {da_compra}, e o pedido é por {do_item}")
        return _conta(b[1] / a[1], f"{_por_extenso(1, da_compra)} tem {_por_extenso(b[1] / a[1], do_item)}")
    grupo, tamanho = a or b or ("", 1)
    if grupo == "meses":
        if (compra if a else item).get("quantidade") in MESES_DO_CONTRATO:
            return _conta(1 / tamanho if a else tamanho, f"uma unidade do contrato é um mês, e {'o pedido' if a else 'a compra'} é por {do_item if a else da_compra}")
    elif (dito := _so_uma(compra["descricao"] if a else item["texto"], grupo)) is not None:
        quantas = _por_extenso(dito / tamanho, do_item if a else da_compra)
        return _conta(dito / tamanho, f"uma unidade da compra tem {quantas}") if a else _conta(tamanho / dito, f"uma unidade do item tem {quantas}")
    if b and do_item in SEM_MEDIDA:
        return _sem_conta("", por=da_compra)
    return _sem_conta(f"a compra é por {da_compra or 'unidade'}, o pedido é por {do_item or 'unidade'}, e o texto não diz a conta entre os dois")


def _dos_ditos(ditos: tuple[float, str, float, str]) -> dict[str, Any]:
    """Os dois tamanhos que o modelo leu, e que quem chama já conferiu nos textos. Folha contra folha tem conta, e unidade contra metro não tem."""
    minha, dela = (nome((m.split() or [""])[0]) for m in (ditos[1], ditos[3]))
    x, y = _FIXAS.get(minha or ""), _FIXAS.get(dela or "")
    if bool(x) != bool(y) or (x and y and x[0] != y[0]):
        return _sem_conta(OUTRA_EMBALAGEM)
    cabem = ditos[2] * (y[1] if y else 1) / (ditos[0] * (x[1] if x else 1))
    return _conta(cabem, f"uma unidade do item tem {numero(ditos[0])} {ditos[1]}, e uma da compra tem {numero(ditos[2])} {ditos[3]}".strip())


def encaixar(item: Mapping[str, Any], compra: Mapping[str, Any], ditos: tuple[float, str, float, str] | None = None, outra: bool = False) -> dict[str, Any]:
    """`ditos` é quanto vem em uma unidade do item, em que medida, quanto vem em uma da compra, e em que medida. `outra` é quando o modelo só disse que a embalagem é outra."""
    do_item, da_compra = nome(item["unidade"]), nome(compra["unidade"])
    if do_item in _FIXAS or da_compra in _FIXAS:
        return _das_medidas(item, compra, do_item, da_compra)
    if do_item in _CONTADAS or da_compra in _CONTADAS:
        if any(u not in _CONTADAS and u not in SEM_MEDIDA for u in (do_item, da_compra)):
            return _sem_conta(OUTRA_EMBALAGEM)
        return _conta(_CONTADAS.get(da_compra or "", 1) / _CONTADAS.get(do_item or "", 1), f"a compra é por {da_compra or 'unidade'}, e o pedido é por {do_item or 'unidade'}")
    if ditos:
        return _dos_ditos(ditos)
    varias = [u for u in (do_item, da_compra) if u in JUNTA_VARIAS]
    if varias and do_item != da_compra:
        meu, dela = busca.sem_acento(item["texto"]), busca.sem_acento(compra["descricao"])
        # cada embalagem precisa estar escrita do outro lado: a resma não vale uma caixa só porque o item diz "caixa"
        diz = all(any(re.search(rf"\b{re.escape(s)}\b", outro) for s in busca.SIGLAS.get(u, u).split()) for u, outro in ((da_compra, meu), (do_item, dela)) if u in JUNTA_VARIAS)
        if not diz and _contagens(meu).isdisjoint(_contagens(dela)):
            return _sem_conta(OUTRA_EMBALAGEM)
    elif outra:
        return _sem_conta(OUTRA_EMBALAGEM)
    return _conta(1, "")
