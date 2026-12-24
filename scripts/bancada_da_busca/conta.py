"""A conta da bancada: que compras o gabarito dá como certas, onde cada uma saiu e o que isso dá contra as réguas do Ramon.

Entrada: o gabarito de cada pedido, como as provas o escrevem, e a resposta de uma versão (as compras dos 3 cartões, a selecionada e o que o modelo disse).
O que acontece:
1- separa() põe cada compra do gabarito em um de quatro lugares: certas (a compra que deu origem ao pedido, com todas as publicações dela), aceitas (outra
   compra que o gabarito diz que vale), a_parte (a que ele diz que não conta) e parecidas (para o pedido de coisa nunca comprada). A compra à parte sai da
   conta quando o nome do campo diz isso e também quando o valor diz ({"situacao": "a_parte"}). Em 24/12/2026 um programa que só olhava o nome do campo
   contou como certas 293 compras que o gabarito deixava fora. Campo que a conta não conhece para o programa, em vez de virar certa.
2- julga() vê, em cada pedido, em que lugar saiu a certa e, ao lado, a melhor entre a certa e as aceitas.
3- soma() e contra_a_regua() juntam os pedidos.
Saída: números por pedido, sem o texto do pedido e sem a chave da compra.
confere_o_conhecido() roda a conta num conjunto inventado de resposta conhecida. Toda medida começa por ele, e para se um número não bater.
"""
from __future__ import annotations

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
REGUA_DO_TEMPO = '"Um servidor ter que esperar mais de 3 segundos para receber a resposta da requisição dele é inaceitável" (Ramon, 22/12/2026 às 15:33:01)'
LIMITE_DO_TEMPO_S = 3.0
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

def _posicao(alvo: set[str], compras: list[list[str]]) -> int | None:
    return next((i for i, linhas in enumerate(compras, 1) if alvo.intersection(linhas)), None)


def julga(caso: dict[str, Any], resposta: dict[str, Any], na_base: set[str] | None = None) -> dict[str, Any]:
    """Onde saiu a compra do gabarito. Cada cartão traz as chaves de todas as publicações da compra dele. `na_base` são as compras que a cópia tem: o pedido
    cuja compra não está nela sai da conta, porque nenhuma versão poderia achar."""
    certas, parecidas = set(caso["certas"]), set(caso["parecidas"])
    aceitas, a_parte = certas | set(caso["aceitas"]), set(caso["a_parte"])
    tipo = "certa" if certas else "parecida" if parecidas else "nenhuma"
    if na_base is not None and tipo != "nenhuma" and not (certas or parecidas) & na_base:
        tipo = "fora_da_base"
    cartoes, lista, selecionada = resposta["cartoes"], resposta.get("lista") or [], resposta.get("selecionada") or []
    primeiro = set(cartoes[0]) if cartoes else set()
    ja_vem = bool(primeiro.intersection(selecionada))
    linha = {"n": caso["n"], "tipo": tipo, "disse": resposta["disse"], "leu": len(lista), "a_parte_em_primeiro": bool(a_parte & primeiro)}
    for nome, alvo in (("certa", certas), ("aceita", aceitas)) if tipo == "certa" else (("parecida", parecidas),) if tipo == "parecida" else ():
        linha |= {f"{nome}_na_lista": _posicao(alvo, lista), f"{nome}_nas_3": _posicao(alvo, cartoes[:3]), f"{nome}_selecionada": ja_vem and bool(alvo & primeiro)}
    return linha


def soma(linhas: list[dict[str, Any]]) -> dict[str, Any]:
    """Os pedidos juntos: os de compra real, os de coisa nunca comprada com parecida e os sem parecida."""
    por_tipo = {tipo: [x for x in linhas if x["tipo"] == tipo] for tipo in ("certa", "parecida", "nenhuma", "fora_da_base")}
    saida: dict[str, Any] = {"fora_da_base": len(por_tipo["fora_da_base"])}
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


def contra_a_regua(total: dict[str, Any], quem: str = "certa") -> dict[str, Any]:
    """9 de 10 certo e 10 de 10 entre as opções, nos pedidos de compra real. `quem` é certa (só a compra do gabarito) ou aceita (com as que ele aceita)."""
    pedidos, n = total["compra_real"]["pedidos"], total["compra_real"][quem]
    certo = {leitura: n[leitura] * 10 >= 9 * pedidos for leitura in LEITURAS_DO_CERTO}
    entre = n["entre_as_3"] == pedidos
    passa = [entre and c for c in certo.values()]
    return {"certo": certo, "entre_as_opcoes": entre, "resultado": None if not pedidos else PASSA if all(passa) else NAO_PASSA if not any(passa) else DEPENDE}


def contra_o_limite_do_tempo(segundos: list[float]) -> dict[str, Any]:
    acima = sum(s > LIMITE_DO_TEMPO_S for s in segundos)
    return {"pedidos": len(segundos), "acima_de_3_s": acima, "resultado": None if not segundos else NAO_PASSA if acima else PASSA}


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
    # o cartão é de outra publicação da mesma compra
    ({"conjunto": "compra_real", "chave_da_compra": _k(4), "linhas_da_compra": [_k(4), _k(40)]}, [[41, 40], [55], [56]], 41, IGUAL),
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
)
CONTAGEM_CONHECIDA = {
    "fora_da_base": 0, "modelo_falhou": 0,
    "compra_real": {"pedidos": 7, "a_parte_em_primeiro": 3, "certa": {"na_lista": 5, "entre_as_3": 5, "em_primeiro": 3, "ja_selecionada": 2},
                    "aceita": {"na_lista": 5, "entre_as_3": 5, "em_primeiro": 4, "ja_selecionada": 3}},
    "nunca_comprada_com_parecida": {"pedidos": 1, "disse_igual": 0, "disse_parecida": 1, "disse_nenhuma": 0, "entre_as_3": 1, "na_lista": 1},
    "nunca_comprada_sem_parecida": {"pedidos": 1, "disse_igual": 0, "disse_parecida": 0, "disse_nenhuma": 1}}


def confere_o_conhecido() -> None:
    """Conta o conjunto inventado e levanta GabaritoEstranho se um número sair diferente do escrito à mão em CONTAGEM_CONHECIDA."""
    linhas = []
    for n, (gabarito, cartoes, selecionada, disse) in enumerate(_CONHECIDOS, 1):
        compras = [[_k(k) for k in cartao] for cartao in cartoes]
        linhas.append(julga({"n": n, **separa(gabarito)}, {"cartoes": compras, "lista": compras, "disse": disse, "selecionada": [_k(selecionada)] if selecionada else None}))
    total = soma(linhas)
    if total != CONTAGEM_CONHECIDA:
        raise GabaritoEstranho(f"a conta do conjunto de resposta conhecida deu {total}, e o certo é {CONTAGEM_CONHECIDA}")
