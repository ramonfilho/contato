"""A conta da bancada: onde saiu a certa de cada pedido e o que isso dá contra as réguas do Ramon.

Entrada: o gabarito de cada pedido, a resposta de uma versão (as compras dos 3 cartões, a selecionada e o que o modelo disse) e as compras da base do dia.
O que acontece:
1- julga() troca o gabarito e a resposta por compras, com compras.py, e vê em que lugar saiu a certa. Dali em diante só se compara compra. O que decide é a conta
   "aceita": a compra que deu origem ao pedido ou outra do mesmo objeto que o gabarito diz que vale, porque a Decisão 133 do Ramon diz que ela também é certa. Ao
   lado fica a conta "certa", só com a compra que deu origem ao pedido. O pedido de coisa nunca comprada cujo gabarito não diz se Contagem tem parecida sai da conta.
2- soma() junta os pedidos.
3- resultado() é o veredito da medida, contra a Decisão 117, no acerto, e contra os 3 segundos e a Decisão 238, no tempo. O texto do arquivo e o .json saem dele.
Saída: números por pedido, sem o texto do pedido e sem número de compra.
confere_o_conhecido() roda a conta num conjunto inventado de resposta conhecida. Toda medida começa por ele, e para se um número não bater.
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Any

from scripts.bancada_da_busca.compras import Compras, Gabarito, GabaritoEstranho, Resposta, separa

# A Decisão 117 é a régua do acerto desta página. "9 de 10 certo e 10 de 10 entre as opções" é de outra tela, a do item do Catálogo Federal.
A_PERGUNTA_DA_REGUA = ('A pergunta (22/12/2026 às 17:28:06): "com essa definição, a peça fica pronta quando o redator recebe o certo em 9 de cada 10 pedidos?" A definição que ela trazia: '
                       '"para compra de Contagem, o teste parte de uma compra real e escreve o pedido a partir dela, então o certo é o sistema devolver aquela compra. Para pedido de coisa '
                       'que Contagem nunca comprou, o certo é a resposta "nenhuma"."')
REGUA_DO_ACERTO = ('"117: o certo é a resposta devolver nenhuma e ir buscar em fontes fora, correto? E sim por enquanto, se não chegar uma arquitetura superior logo acima." '
                   "(Ramon, 22/12/2026 às 17:37:57, Decisão 117, entrada 1297 do registro de decisões)")
O_QUE_A_REGUA_NAO_DIZ = ("A Decisão 117 é da véspera da página com 3 opções (Decisão 138, 23/12/2026), quando o sistema devolvia uma compra só ou nenhuma. Por isso ela não diz se o certo é estar "
                         "entre as 3, no primeiro cartão ou já vir selecionada, nem se os pedidos de coisa nunca comprada entram nos 9 em 10. As duas dúvidas são a Decisão 281, aberta com o Ramon. "
                         "Enquanto ele não responde, os números saem separados, o veredito só sai quando todos concordam, e a soma não decide nada.")
O_CERTO_NA_NUNCA_COMPRADA = ('Na coisa nunca comprada, o certo é mostrar a parecida, quando Contagem tem uma, e responder "nenhuma", quando não tem: "Óbvio que quando não tem mostra as parecidas. Do '
                             'contrário pra q elas serviriam?" (Ramon, 23/12/2026 às 12:47:27, Decisão 169, na entrada 1297 do registro)')
O_QUE_E_CERTO = ('"Se o mesmo objeto implicar em um documento que seja realmente parecido, sim. [...] Salvo esse tipo de discordância, pode sim." '
                 "(Ramon, 23/12/2026 às 07:45:55, Decisão 133, sobre contar como certa outra compra do mesmo objeto)")
REGUA_DO_TEMPO = '"Um servidor ter que esperar mais de 3 segundos para receber a resposta da requisição dele é inaceitável" (Ramon, 22/12/2026 às 15:33:01)'
ENTRE_3_E_20 = ('"238: SIM" (Ramon, 24/12/2026 às 15:55:57, sobre o pacote que deixa pedidos entre 3 e 20 segundos subir com o número anotado, desde que ele não '
                "aumente esse número)")
LIMITE_DO_TEMPO_S, LIMITE_MAIOR_S = 3.0, 20.0
IGUAL, PARECIDA, NENHUMA, FALHOU = "escolheu", "parecida", "nenhuma", "falhou"      # o que a página diz que o modelo respondeu


# --------------------------------------------------------------------------------------------------------- a resposta de um pedido

def julga(caso: dict[str, Any], resposta: dict[str, Any], na_base: set[str] | None = None, compra_de: Compras | dict[str, str] | None = None) -> dict[str, Any]:
    """Onde saiu a certa. O gabarito e a resposta viram compras aqui, e a conta só vê compras. `compra_de` são as compras da base do dia, ou a junção delas."""
    compras = Compras.desta(compra_de)
    return _conta(compras.gabarito(caso), compras.resposta(resposta), compras.com_documento if na_base is None else compras.de(na_base))


def _tipo(g: Gabarito, com_documento: frozenset | None) -> str:
    """certa (compra real), parecida e nenhuma (coisa nunca comprada, com e sem parecida em Contagem), que entram na conta, e as duas que não entram: sem_gabarito,
    quando ninguém disse se há parecida, e fora_da_base, quando a cópia (`com_documento`) não tem nenhuma das esperadas, porque nenhuma versão poderia achar."""
    tipo = "certa" if g.origem else "sem_gabarito" if g.parecidas is None else "parecida" if g.parecidas else "nenhuma"
    esperadas = g.certas if tipo == "certa" else g.parecidas if tipo == "parecida" else None
    return "fora_da_base" if esperadas and com_documento is not None and esperadas.isdisjoint(com_documento) else tipo


def tipos(casos: list[dict[str, Any]], compra_de: Compras | dict[str, str] | None) -> Counter[str]:
    """Quantos pedidos há de cada tipo, antes de qualquer resposta."""
    compras = Compras.desta(compra_de)
    return Counter(_tipo(compras.gabarito(caso), compras.com_documento) for caso in casos)


def _conta(g: Gabarito, r: Resposta, com_documento: frozenset | None) -> dict[str, Any]:
    onde = lambda alvo, compras: next((i for i, compra in enumerate(compras, 1) if compra in alvo), None)
    tipo = _tipo(g, com_documento)
    ja_vem = bool(r.cartoes) and r.selecionada is not None and r.selecionada == r.cartoes[0]
    linha = {"n": g.n, "tipo": tipo, "disse": r.disse, "leu": len(r.lista), "a_parte_em_primeiro": onde(g.a_parte, r.cartoes[:1]) == 1, "cartoes_que_juntam_outra": r.juntam_outra,
             "a_parte_que_sao_certas": g.a_parte_que_sao_certas}
    for nome, alvo in (("certa", g.origem), ("aceita", g.certas)) if tipo == "certa" else (("parecida", g.parecidas),) if tipo == "parecida" else ():
        linha |= {f"{nome}_na_lista": onde(alvo, r.lista), f"{nome}_nas_3": onde(alvo, r.cartoes), f"{nome}_selecionada": ja_vem and onde(alvo, r.cartoes) == 1}
    return linha


def soma(linhas: list[dict[str, Any]]) -> dict[str, Any]:
    """Os pedidos juntos: os de compra real, os de coisa nunca comprada com parecida e os sem parecida. Dos que não entram na conta só sai quantos são."""
    por_tipo = {tipo: [x for x in linhas if x["tipo"] == tipo] for tipo in ("certa", "parecida", "nenhuma", "fora_da_base", "sem_gabarito")}
    saida: dict[str, Any] = {"fora_da_base": len(por_tipo["fora_da_base"]), "sem_gabarito": len(por_tipo["sem_gabarito"]), "cartoes_que_juntam_outra": sum(x["cartoes_que_juntam_outra"] for x in linhas),
                             "pedidos_com_certa_a_parte": sum(x["a_parte_que_sao_certas"] > 0 for x in linhas)}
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

PASSA, NAO_PASSA, DEPENDE = "PASSA", "NÃO PASSA", "DEPENDE DA DECISÃO 281"
# o que é receber o certo numa compra real: a Decisão 117 não diz, e as três leituras saem
LEITURAS = {"entre_as_3": "certa entre as 3 opções", "em_primeiro": "certa no primeiro cartão", "ja_selecionada": "certa no primeiro cartão, já selecionada"}


def _nove_de_dez(certos: int, de: int) -> dict[str, Any]:
    return {"certos": certos, "de": de, "pede": math.ceil(9 * de / 10), "passa": certos * 10 >= 9 * de}


def contra_a_regua(total: dict[str, Any], quem: str = "aceita") -> dict[str, Any]:
    """A Decisão 117, o certo em 9 de cada 10 pedidos, em dois números separados: as compras reais, em três leituras do que é receber o certo, e a coisa nunca
    comprada, em que o certo é a parecida entre as 3, quando o gabarito diz que Contagem tem uma, e a resposta "nenhuma", quando ele diz que não tem.
    `resultado` só é PASSA ou NÃO PASSA quando os dois números e as três leituras concordam. Quando não, ele depende da Decisão 281, que o Ramon ainda não respondeu.
    Sem compra real na conta não há resultado, porque é por ela que se decide. A soma dos dois tipos vai ao lado, sem resultado.
    `quem` é aceita (com as que valem, pela Decisão 133, e é a conta que decide) ou certa (só a compra que deu origem ao pedido)."""
    reais, saiu = total["compra_real"]["pedidos"], total["compra_real"][quem]
    com, sem = total["nunca_comprada_com_parecida"], total["nunca_comprada_sem_parecida"]
    nunca, certos_na_nunca = com["pedidos"] + sem["pedidos"], com["entre_as_3"] + sem["disse_nenhuma"]
    das_reais, da_nunca = {leitura: _nove_de_dez(saiu[leitura], reais) for leitura in LEITURAS}, _nove_de_dez(certos_na_nunca, nunca)
    veredito = lambda contas: PASSA if all(c["passa"] for c in contas) else DEPENDE if any(c["passa"] for c in contas) else NAO_PASSA
    return {"resultado": veredito([*das_reais.values(), *([da_nunca] if nunca else [])]) if reais else None,
            "compras_reais": {"resultado": veredito(das_reais.values()), "contas": das_reais} if reais else None,
            "nunca_compradas": {"resultado": veredito([da_nunca]), **da_nunca} if nunca else None,
            "soma_que_nao_decide": {leitura: {"certos": saiu[leitura] + certos_na_nunca, "de": reais + nunca} for leitura in LEITURAS} if reais and nunca else None}


def contra_o_limite_do_tempo(segundos: list[float], da_outra: list[float] | None = None, a_outra_esta_no_ar: bool = True) -> dict[str, Any]:
    """A régua dos 3 segundos e, para a versão que deixa pedidos acima dela, a Decisão 238: até 20 segundos ela pode subir com o número anotado, se não aumentar
    o do ar. `da_outra` é a versão com que ela é comparada, estimada com as mesmas buscas. Sem a do ar para comparar, `barrada` é None, e só o número sai."""
    entre = lambda s: sum(LIMITE_DO_TEMPO_S < x <= LIMITE_MAIOR_S for x in s)
    acima, demais = entre(segundos), sum(x > LIMITE_MAIOR_S for x in segundos)
    antes = entre(da_outra) if da_outra else None
    return {"pedidos": len(segundos), "acima_de_3_s": acima + demais, "acima_de_20_s": demais, "entre_3_e_20_na_outra": antes,
            "resultado": None if not segundos else NAO_PASSA if acima + demais else PASSA,
            "barrada": None if not segundos else True if demais else False if not acima else None if antes is None or not a_outra_esta_no_ar else acima > antes}


def resultado(versoes: list[dict[str, Any]], a_outra_esta_no_ar: bool, por_que_nao_decide: list[str], inedito: bool = False) -> dict[str, Any]:
    """O veredito da medida. É daqui que saem o texto do arquivo, que a trava da publicação lê, e o campo "resultado" do .json. O conjunto fixo decide se um pacote
    sobe, pela régua das compras reais. O fecho da busca para o teste de janeiro só sai de conjunto inédito (`inedito`)."""
    medida, outra = versoes[-1], versoes[0] if len(versoes) > 1 else None
    segundos = lambda v: (v["tempo"].get("ar") or {}).get("segundos") or []
    por_que = [*por_que_nao_decide, *([] if medida["soma"]["compra_real"]["pedidos"] else ["nenhuma compra real entrou na conta"])]
    return {"commit": medida["commit"], "decide": not por_que, "por_que_nao_decide": por_que, "pode_fechar_a_busca": inedito and not por_que, "acerto": contra_a_regua(medida["soma"]),
            "tempo": contra_o_limite_do_tempo(segundos(medida), segundos(outra) if outra else None, a_outra_esta_no_ar)}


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
    # coisa nunca comprada cujo gabarito não diz se há parecida: sai da conta, seja qual for a resposta
    ({"conjunto": "nunca_comprada", "chave_da_compra": "nenhuma", "linhas_da_compra": []}, [[73], [74], [75]], None, NENHUMA),
    # a certa em primeiro, sem vir selecionada
    ({"conjunto": "compra_real", "chave_da_compra": _k(9), "linhas_da_compra": [_k(9)]}, [[9], [67], [68]], None, PARECIDA),
    # o cartão mostra a compra à parte, e a versão medida juntou a certa nele. A base do dia diz que são duas compras, e isso não é acerto
    ({"certas": [_k(10)], "a_parte": [_k(31)]}, [[31, 10], [69], [70]], 31, IGUAL),
    # o cartão mostra uma publicação que o gabarito deixou à parte, e a base do dia diz que ela é a própria certa. É acerto
    ({"certas": [_k(11)], "a_parte": [_k(32)]}, [[32], [71], [72]], 32, IGUAL),
)
_JUNCAO_CONHECIDA = {_k(41): _k(4), _k(40): _k(4), _k(32): _k(11)}
CONTAGEM_CONHECIDA = {
    "fora_da_base": 0, "sem_gabarito": 1, "modelo_falhou": 0, "cartoes_que_juntam_outra": 1, "pedidos_com_certa_a_parte": 1,
    "compra_real": {"pedidos": 9, "a_parte_em_primeiro": 4, "certa": {"na_lista": 6, "entre_as_3": 6, "em_primeiro": 4, "ja_selecionada": 3},
                    "aceita": {"na_lista": 6, "entre_as_3": 6, "em_primeiro": 5, "ja_selecionada": 4}},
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
