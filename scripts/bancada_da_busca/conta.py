"""A conta da bancada: que compras o gabarito dá como certas, onde cada uma saiu e o que isso dá contra as réguas do Ramon.

Entrada: o gabarito de cada pedido, como as provas o escrevem, a resposta de uma versão (as compras dos 3 cartões, a selecionada e o que o modelo disse) e a
junção da base do dia, que diz que publicações são a mesma compra.
O que acontece:
1- separa() põe cada compra do gabarito em um de quatro lugares: certas (a compra que deu origem ao pedido, com todas as publicações dela), aceitas (outra
   compra que o gabarito diz que vale), a_parte (a que ele diz que não conta) e parecidas (para o pedido de coisa nunca comprada). A compra à parte sai da
   conta quando o nome do campo diz isso e também quando o valor diz ({"situacao": "a_parte"}). Em 24/12/2026 um programa que só olhava o nome do campo
   contou como certas 293 compras que o gabarito deixava fora. Campo que a conta não conhece para o programa, em vez de virar certa.
2- julga() vê, em cada pedido, em que lugar saiu a certa. O que decide é a conta "aceita": a compra que deu origem ao pedido ou outra do mesmo objeto que o
   gabarito diz que vale, porque a Decisão 133 do Ramon diz que ela também é certa. Ao lado fica a conta "certa", só com a compra que deu origem ao pedido.
   Cada cartão vale pela compra que ele mostra. A versão medida também diz que publicações juntou nele, e isso não entra na conta, porque a versão que
   juntasse compras diferentes acertaria mais só por juntar. O que é a mesma compra quem diz é a base do dia, igual para toda versão.
3- soma(), contra_a_regua() e contra_o_limite_do_tempo() juntam os pedidos.
Saída: números por pedido, sem o texto do pedido e sem a chave da compra.
confere_o_conhecido() roda a conta num conjunto inventado de resposta conhecida. Toda medida começa por ele, e para se um número não bater.
"""
from __future__ import annotations

import contextlib
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from typing import Any

CHAVE = re.compile(r"\d{14}-1-\d{6}/\d{4}")
A_PARTE = {"a_parte", "nao_vale"}
CERTAS = {"chave_da_compra", "linhas_da_compra", "certas", "certa", "chave_certa"}
ACEITAS = {"aceitas"}
PARECIDAS = {"parecidas", "parecida"}
COM_SITUACAO = {"outras_do_mesmo_objeto", "quase_iguais"}    # cada compra da lista diz se vale, se não vale ou se fica à parte
SO_DOCUMENTO = {"titulos_dos_documentos"}                    # a lista de arquivos repete a chave da compra, e não é outra compra
MAIOR_MARCA = 40                                             # letras: um valor mais comprido que isso é explicação, e não situação

REGUA_DO_ACERTO = '"A régua é 9 de 10 certo e 10 de 10 entre as opções." (Ramon, 21/12/2026 às 18:28:01)'
O_QUE_E_CERTO = ('"Se o mesmo objeto implicar em um documento que seja realmente parecido, sim. [...] Salvo esse tipo de discordância, pode sim." '
                 "(Ramon, 23/12/2026 às 07:45:55, Decisão 133, sobre contar como certa outra compra do mesmo objeto)")
REGUA_DO_TEMPO = '"Um servidor ter que esperar mais de 3 segundos para receber a resposta da requisição dele é inaceitável" (Ramon, 22/12/2026 às 15:33:01)'
ENTRE_3_E_20 = ('"238: SIM" (Ramon, 24/12/2026 às 15:55:57, sobre o pacote que deixa pedidos entre 3 e 20 segundos subir com o número anotado, desde que ele não '
                "aumente esse número)")
LIMITE_DO_TEMPO_S, LIMITE_MAIOR_S = 3.0, 20.0
IGUAL, PARECIDA, NENHUMA, FALHOU = "escolheu", "parecida", "nenhuma", "falhou"      # o que a página diz que o modelo respondeu


class GabaritoEstranho(ValueError):
    """O gabarito tem uma compra que a conta não sabe pôr em nenhum dos quatro lugares, ou que está em dois que não combinam."""


# ------------------------------------------------------------------------------------------------------------------ o gabarito

def _nome(texto: Any) -> str:
    """"À parte" e "a_parte" são o mesmo nome."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", str(texto)) if not unicodedata.combining(c))
    return re.sub(r"[\s\-]+", "_", sem_acento.strip().lower())


def _achadas(valor: Any, campos: tuple[str, ...] = (), marcas: tuple[str, ...] = ()) -> Iterator[tuple[str, tuple[str, ...], frozenset[str]]]:
    """(a chave, os campos até ela, os valores curtos escritos ao lado dela e do que a envolve). A chave citada no meio de uma frase não conta."""
    if isinstance(valor, str):
        if CHAVE.fullmatch(valor.strip()):
            yield valor.strip(), campos, frozenset(marcas)
    elif isinstance(valor, dict):
        ao_lado = marcas + tuple(_nome(v) for v in valor.values() if isinstance(v, str) and len(v) <= MAIOR_MARCA)
        for campo, v in valor.items():
            if CHAVE.fullmatch(str(campo).strip()):          # {chave: situação}, ou {chave: {"situacao": ...}}
                dela = [v] if isinstance(v, str) else [x for x in v.values() if isinstance(x, str)] if isinstance(v, dict) else []
                yield str(campo).strip(), campos, frozenset(marcas + tuple(_nome(x) for x in dela if len(x) <= MAIOR_MARCA))
            else:
                yield from _achadas(v, (*campos, _nome(campo)), ao_lado)
    elif isinstance(valor, (list, tuple)):
        for v in valor:
            yield from _achadas(v, campos, marcas)


def _lugar(campos: tuple[str, ...], marcas: frozenset[str]) -> str | None:
    nomes = set(campos)
    if A_PARTE & (nomes | marcas):
        return "a_parte"
    if SO_DOCUMENTO & nomes:
        return None
    if PARECIDAS & nomes:
        return "parecidas"
    if COM_SITUACAO & nomes:
        if "vale" in marcas:
            return "aceitas"
        raise GabaritoEstranho(f"uma compra de {'.'.join(campos)} não diz se vale, se não vale ou se fica à parte")
    if ACEITAS & nomes:
        return "aceitas"
    if CERTAS & nomes:
        return "certas"
    raise GabaritoEstranho(f"não sei o que é a compra que está no campo {'.'.join(campos) or '(sem nome)'}")


def separa(gabarito: dict[str, Any]) -> dict[str, list[str]]:
    """{"certas", "aceitas", "a_parte", "parecidas"}: as chaves de compra de cada lugar."""
    lugares: dict[str, set[str]] = {"certas": set(), "aceitas": set(), "a_parte": set(), "parecidas": set()}
    for chave, campos, marcas in _achadas(gabarito):
        lugar = _lugar(campos, marcas)
        if lugar is not None:
            lugares[lugar].add(chave)
    for nome in ("certas", "aceitas"):
        if lugares[nome] & lugares["a_parte"]:
            raise GabaritoEstranho(f"a mesma compra está nas {nome} e nas que ficam à parte")
    lugares["aceitas"] -= lugares["certas"]
    lugares["parecidas"] -= lugares["a_parte"]
    esperado = {"compra_real": True, "nunca_comprada": False}.get(_nome(gabarito.get("conjunto", "")))
    if esperado is not None and esperado != bool(lugares["certas"]):
        raise GabaritoEstranho(f"o conjunto do pedido é {gabarito['conjunto']}, e ele tem {len(lugares['certas'])} compra certa")
    return {nome: sorted(chaves) for nome, chaves in lugares.items()}


# --------------------------------------------------------------------------------------------------------- a resposta de um pedido

def mesma(a: list[str], b: list[str], compra_de: dict[str, str]) -> bool:
    """Se dois cartões mostram a mesma compra, pela junção da base do dia. A primeira chave de cada um é a que a tela mostra."""
    return bool(a) and bool(b) and compra_de.get(a[0], a[0]) == compra_de.get(b[0], b[0])


def julga(caso: dict[str, Any], resposta: dict[str, Any], na_base: set[str] | None = None, compra_de: dict[str, str] | None = None) -> dict[str, Any]:
    """Onde saiu a certa. Cada cartão é uma lista de chaves: a primeira é a da compra que a tela mostra, e só ela conta, e as outras são as que a versão juntou
    nele. `compra_de` é a junção da base do dia ({publicação: compra}), e outra publicação da certa conta por ela. `na_base` são as publicações que a cópia
    tem: o pedido sem nenhuma certa nela sai da conta, porque nenhuma versão poderia achar."""
    compra_de = compra_de or {}
    de = lambda chaves: {compra_de.get(k, k) for k in chaves}
    # o que o gabarito escreveu da própria publicação vem antes do que ele escreveu de outra da mesma compra
    em_ordem = ("parecidas", "a_parte", "aceitas", "certas")
    da_chave = {k: lugar for lugar in em_ordem for k in caso[lugar]}
    da_compra = {compra: lugar for lugar in em_ordem for compra in de(caso[lugar])}
    lugar = lambda cartao: da_chave.get(cartao[0]) or da_compra.get(compra_de.get(cartao[0], cartao[0])) if cartao else None
    posicao = lambda lugares, cartoes: next((i for i, cartao in enumerate(cartoes, 1) if lugar(cartao) in lugares), None)
    tipo = "certa" if caso["certas"] else "parecida" if caso["parecidas"] else "nenhuma"
    if na_base is not None and tipo != "nenhuma" and de(caso["certas"] + caso["aceitas"] if tipo == "certa" else caso["parecidas"]).isdisjoint(de(na_base)):
        tipo = "fora_da_base"
    cartoes, lista = resposta["cartoes"][:3], resposta.get("lista") or []
    ja_vem = bool(cartoes) and mesma(cartoes[0], resposta.get("selecionada") or [], compra_de)
    linha = {"n": caso["n"], "tipo": tipo, "disse": resposta["disse"], "leu": len(lista), "a_parte_em_primeiro": posicao({"a_parte"}, cartoes[:1]) == 1,
             "cartoes_que_juntam_outra": sum(len(de(cartao)) > 1 for cartao in cartoes)}
    for nome, alvo in (("certa", {"certas"}), ("aceita", {"certas", "aceitas"})) if tipo == "certa" else (("parecida", {"parecidas"}),) if tipo == "parecida" else ():
        linha |= {f"{nome}_na_lista": posicao(alvo, lista), f"{nome}_nas_3": posicao(alvo, cartoes), f"{nome}_selecionada": ja_vem and posicao(alvo, cartoes) == 1}
    return linha


def alvos(registro: Any) -> set[str]:
    """As compras que um registro qualquer dá como certas ou como as que valem. O campo que a conta não conhece não é gabarito, e não entra."""
    achadas = set()
    for chave, campos, marcas in _achadas(registro):
        with contextlib.suppress(GabaritoEstranho):
            if _lugar(campos, marcas) in ("certas", "aceitas"):
                achadas.add(chave)
    return achadas


def soma(linhas: list[dict[str, Any]]) -> dict[str, Any]:
    """Os pedidos juntos: os de compra real, os de coisa nunca comprada com parecida e os sem parecida."""
    por_tipo = {tipo: [x for x in linhas if x["tipo"] == tipo] for tipo in ("certa", "parecida", "nenhuma", "fora_da_base")}
    saida: dict[str, Any] = {"fora_da_base": len(por_tipo["fora_da_base"]), "cartoes_que_juntam_outra": sum(x["cartoes_que_juntam_outra"] for x in linhas)}
    reais = por_tipo["certa"]
    saida["compra_real"] = {"pedidos": len(reais), "a_parte_em_primeiro": sum(x["a_parte_em_primeiro"] for x in reais), **{
        nome: {"na_lista": sum(x[f"{nome}_na_lista"] is not None for x in reais), "entre_as_3": sum(x[f"{nome}_nas_3"] is not None for x in reais),
               "em_primeiro": sum(x[f"{nome}_nas_3"] == 1 for x in reais), "ja_selecionada": sum(x[f"{nome}_selecionada"] for x in reais)}
        for nome in ("certa", "aceita")}}
    for tipo in ("parecida", "nenhuma"):
        disse = Counter(x["disse"] for x in por_tipo[tipo])
        saida[f"nunca_comprada_{'com' if tipo == 'parecida' else 'sem'}_parecida"] = {
            "pedidos": len(por_tipo[tipo]), "disse_igual": disse[IGUAL], "disse_parecida": disse[PARECIDA], "disse_nenhuma": disse[NENHUMA],
            **({"entre_as_3": sum(x["parecida_nas_3"] is not None for x in por_tipo[tipo]), "na_lista": sum(x["parecida_na_lista"] is not None for x in por_tipo[tipo])}
               if tipo == "parecida" else {})}
    saida["modelo_falhou"] = sum(x["disse"] == FALHOU for x in linhas)
    return saida


# ----------------------------------------------------------------------------------------------------- contra a régua e contra o ar

PASSA, NAO_PASSA, DEPENDE = "PASSA", "NÃO PASSA", "DEPENDE DA LEITURA"
# "Certo" foi contado dos dois jeitos nas provas de dezembro de 2026, e o Ramon ainda não disse qual vale. Os dois saem lado a lado.
LEITURAS_DO_CERTO = {"em_primeiro": "a certa no primeiro cartão", "ja_selecionada": "a certa no primeiro cartão e já selecionada"}


def contra_a_regua(total: dict[str, Any], quem: str = "aceita") -> dict[str, Any]:
    """9 de 10 certo e 10 de 10 entre as opções, nos pedidos de compra real. `quem` é aceita (com as que valem, pela Decisão 133, e é a conta que decide) ou
    certa (só a compra que deu origem ao pedido)."""
    pedidos, n = total["compra_real"]["pedidos"], total["compra_real"][quem]
    certo = {leitura: n[leitura] * 10 >= 9 * pedidos for leitura in LEITURAS_DO_CERTO}
    entre = n["entre_as_3"] == pedidos
    passa = [entre and c for c in certo.values()]
    return {"certo": certo, "entre_as_opcoes": entre, "resultado": None if not pedidos else PASSA if all(passa) else NAO_PASSA if not any(passa) else DEPENDE}


def contra_o_limite_do_tempo(segundos: list[float], da_outra: list[float] | None = None) -> dict[str, Any]:
    """A régua dos 3 segundos e, para a versão que deixa pedidos acima dela, a Decisão 238: até 20 segundos ela pode subir com o número anotado, se não aumentar
    o da versão com que é comparada (`da_outra`, estimada com as mesmas buscas do ar). `pode_subir` é None quando não há com o que comparar."""
    entre = lambda s: sum(LIMITE_DO_TEMPO_S < x <= LIMITE_MAIOR_S for x in s)
    acima, demais = entre(segundos), sum(x > LIMITE_MAIOR_S for x in segundos)
    antes = entre(da_outra) if da_outra else None
    return {"pedidos": len(segundos), "acima_de_3_s": acima + demais, "acima_de_20_s": demais, "entre_3_e_20_na_outra": antes,
            "resultado": None if not segundos else NAO_PASSA if acima + demais else PASSA,
            "pode_subir": None if not segundos else False if demais else True if not acima else None if antes is None else acima <= antes}


def chance(ganhou: int, perdeu: int) -> float:
    """A chance de o acaso dar uma diferença desse tamanho ou maior, se as duas versões fossem iguais (teste do sinal, dos dois lados)."""
    n = ganhou + perdeu
    return 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(min(ganhou, perdeu) + 1)) / 2 ** n)


def compara(ar: list[dict[str, Any]], nova: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Os pedidos que a versão nova ganhou e perdeu contra a do ar, em cada conta."""
    antes, saida = {x["n"]: x for x in ar}, {}
    contas = {f"{nome}_{conta}": (tipo, teste) for tipo, nomes in (("certa", ("certa", "aceita")), ("parecida", ("parecida",))) for nome in nomes for conta, teste in (
        ("entre_as_3", lambda x, nome=nome: x[f"{nome}_nas_3"] is not None), ("em_primeiro", lambda x, nome=nome: x[f"{nome}_nas_3"] == 1),
        ("ja_selecionada", lambda x, nome=nome: x[f"{nome}_selecionada"]))}
    contas["sem_parecida_disse_nenhuma"] = ("nenhuma", lambda x: x["disse"] == NENHUMA)
    for nome, (tipo, teste) in contas.items():
        pares = [(antes[x["n"]], x) for x in nova if x["tipo"] == tipo and antes.get(x["n"], {}).get("tipo") == tipo]
        ganhou, perdeu = [x["n"] for a, x in pares if teste(x) and not teste(a)], [x["n"] for a, x in pares if teste(a) and not teste(x)]
        if pares:
            saida[nome] = {"ganhou": ganhou, "perdeu": perdeu, "chance_do_acaso": chance(len(ganhou), len(perdeu))}
    return saida


# --------------------------------------------------------------------------------------------------- o conjunto de resposta conhecida

def _k(n: int) -> str:
    return f"99999999999999-1-{n:06d}/2026"      # um órgão que não existe


# (o gabarito, os 3 cartões, a selecionada, o que o modelo disse). Os números das compras são inventados.
_CONHECIDOS: tuple[tuple[dict[str, Any], list[list[int]], int | None, str], ...] = (
    ({"conjunto": "compra_real", "chave_da_compra": _k(1), "linhas_da_compra": [_k(1)]}, [[1], [50], [51]], 1, IGUAL),
    # a à parte como valor do campo, em primeiro, e a certa em segundo
    ({"conjunto": "compra_real", "chave_da_compra": _k(2), "linhas_da_compra": [_k(2)], "quase_iguais": [
        {"chave_da_compra": _k(20), "linhas_da_compra": [_k(20)], "situacao": "a_parte", "diferenca": f"o lote da {_k(2)} é outro"}]}, [[20], [2], [52]], 20, IGUAL),
    # a à parte como nome do campo, em primeiro, e a certa fora das 3
    ({"certas": [_k(3)], "a_parte": [_k(30)]}, [[30], [53], [54]], 30, IGUAL),
    # o cartão mostra outra publicação da certa, e quem diz que é a mesma compra é a base do dia
    ({"conjunto": "compra_real", "chave_da_compra": _k(4), "linhas_da_compra": [_k(4), _k(40)]}, [[41], [55], [56]], 41, IGUAL),
    # a aceita em primeiro, e a do gabarito em terceiro
    ({"conjunto": "compra_real", "chave_da_compra": _k(5), "linhas_da_compra": [_k(5)], "outras_do_mesmo_objeto": [
        {"chave_da_compra": _k(57), "linhas_da_compra": [_k(57)], "situacao": "vale"}]}, [[57], [58], [5]], 57, IGUAL),
    # a que não vale em primeiro, e a certa fora das 3
    ({"conjunto": "compra_real", "chave_da_compra": _k(6), "linhas_da_compra": [_k(6)], "outras_do_mesmo_objeto": [
        {"chave_da_compra": _k(60), "linhas_da_compra": [_k(60)], "situacao": "não vale"}]}, [[60], [59], [61]], None, NENHUMA),
    # coisa nunca comprada: uma com parecida e uma sem
    ({"conjunto": "nunca_comprada", "chave_da_compra": "nenhuma", "linhas_da_compra": [], "parecidas": [{"chave_da_compra": _k(7), "linhas_da_compra": [_k(7)]}]},
     [[62], [7], [63]], None, PARECIDA),
    ({"conjunto": "nunca_comprada", "chave_da_compra": "nenhuma", "linhas_da_compra": [], "parecidas": []}, [[64], [65], [66]], None, NENHUMA),
    # a certa em primeiro, sem vir selecionada
    ({"conjunto": "compra_real", "chave_da_compra": _k(9), "linhas_da_compra": [_k(9)]}, [[9], [67], [68]], None, PARECIDA),
    # o cartão mostra a compra à parte, e a versão medida juntou a certa nele. A base do dia diz que são duas compras, e isso não é acerto
    ({"certas": [_k(10)], "a_parte": [_k(31)]}, [[31, 10], [69], [70]], 31, IGUAL),
)
_JUNCAO_CONHECIDA = {_k(41): _k(4), _k(40): _k(4)}
CONTAGEM_CONHECIDA = {
    "fora_da_base": 0, "modelo_falhou": 0, "cartoes_que_juntam_outra": 1,
    "compra_real": {"pedidos": 8, "a_parte_em_primeiro": 4, "certa": {"na_lista": 5, "entre_as_3": 5, "em_primeiro": 3, "ja_selecionada": 2},
                    "aceita": {"na_lista": 5, "entre_as_3": 5, "em_primeiro": 4, "ja_selecionada": 3}},
    "nunca_comprada_com_parecida": {"pedidos": 1, "disse_igual": 0, "disse_parecida": 1, "disse_nenhuma": 0, "entre_as_3": 1, "na_lista": 1},
    "nunca_comprada_sem_parecida": {"pedidos": 1, "disse_igual": 0, "disse_parecida": 0, "disse_nenhuma": 1}}


def confere_o_conhecido() -> None:
    """Conta o conjunto inventado e levanta GabaritoEstranho se um número sair diferente do escrito à mão em CONTAGEM_CONHECIDA."""
    linhas = []
    for n, (gabarito, cartoes, selecionada, disse) in enumerate(_CONHECIDOS, 1):
        compras = [[_k(k) for k in cartao] for cartao in cartoes]
        linhas.append(julga({"n": n, **separa(gabarito)}, {"cartoes": compras, "lista": compras, "disse": disse, "selecionada": [_k(selecionada)] if selecionada else None},
                            compra_de=_JUNCAO_CONHECIDA))
    total = soma(linhas)
    if total != CONTAGEM_CONHECIDA:
        raise GabaritoEstranho(f"a conta do conjunto de resposta conhecida deu {total}, e o certo é {CONTAGEM_CONHECIDA}")
