"""Deixa a pesquisa de preços pronta antes de a pessoa abrir a página (27/12/2026).

Entrada: o usuário, a compra, a função que chama o banco e a chave do modelo.
O que acontece, para cada item que ainda não foi conferido e com vários ao mesmo tempo:
1- O modelo pequeno diz se o item é um serviço feito para um contrato só. Se for, fica guardado que não há preço comparável e por quê, e a página leva ao pedido de preço a três empresas.
2- O banco acha as compras parecidas, e o modelo diz quais são o mesmo item (contato/juiz_dos_precos.py). Só elas dão o valor, e o motivo das outras fica guardado para a página.
3- O item que ficou com menos de três preços ganha uma segunda vez, com o modelo pensando antes de responder. Fica o resultado que tiver mais preços. Acontece em 1 de cada 6 itens. Quando não
   cabe no tempo desta chamada, ele volta na seguinte, que começa por ele, e a página já mostra o que a primeira vez achou.
Saída: {"prontos", "faltam", "custo_usd"}. O item que falhou ou que o prazo não alcançou fica para a chamada seguinte, e a página nunca espera por ele: sem o preparo, ela pesquisa sozinha.
Quem chama: a tela, assim que o pedido vira compra e de novo ao abrir a página dos preços. Os itens são os mesmos desde o pedido, e por isso a resposta já pode estar pronta.
Como se prova: tests/test_preparo_dos_precos.py, com o banco de teste e o modelo falso.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from contato import juiz_dos_precos
from contato.juiz_da_base_de_leitura import ErroDoJuiz

ITENS_DE_UMA_VEZ = 4        # cada item abre até 3 perguntas ao mesmo tempo, e cada um usa uma conexão do banco por vez
PRAZO_S = 18.0              # depois disso nenhum item novo começa. A função da tela tem 30 s
LIMITE_S = 26.0             # a segunda vez de um item acaba até aqui
PENSAR_PRECISA_DE_S = 12.0  # com menos do que isso, a segunda vez fica para a chamada seguinte


def frase_sem_comparacao(depende_de: str) -> str:
    """O que a página e o documento dizem do serviço feito para um contrato só."""
    depende = depende_de.strip(" .").rstrip(",")
    de_que = f"o preço muda com o tamanho do trabalho ({depende[0].lower() + depende[1:]})" if depende else "o preço muda com o tamanho do trabalho"
    return f"Este serviço é feito para um contrato só: {de_que}. Não há preço comparável nas compras de outros órgãos. Peça o preço a pelo menos três empresas."


def preparar(chamar_o_banco: Callable[[str, dict[str, Any]], Any], usuario_id: int, processo_id: int, chave: str, chamada: Callable[[str, dict], dict] | None = None,
             prazo_s: float = PRAZO_S) -> dict[str, Any]:
    comeco = time.monotonic()
    quem = {"usuario_id": usuario_id, "processo_id": processo_id}
    itens = (chamar_o_banco("precos.a_preparar", dict(quem)) or {}).get("itens", [])

    def um(item: dict[str, Any]) -> tuple[bool, float]:
        if time.monotonic() - comeco > prazo_s:
            return False, 0.0
        gasto, do_item = 0.0, {**quem, "item_id": item["item_id"]}
        try:
            tipo = juiz_dos_precos.do_item(item, chave, chamada)
            gasto += tipo["custo_usd"]
            if tipo["so_deste_contrato"]:
                feito = chamar_o_banco("precos.guardar", {**do_item, "sem_comparacao": frase_sem_comparacao(tipo["depende_de"])})
                return bool(feito.get("guardou")), gasto
            compras = chamar_o_banco("precos.candidatos", {**do_item, "nomes": tipo["nomes"]})["candidatos"]
            notas = {c["id"]: c["nota"] for c in compras}

            def guardar(conferidas: dict[str, Any], final: bool) -> dict[str, Any]:
                return chamar_o_banco("precos.guardar", {**do_item, "final": final, "conferencia": [{**r, "nota": notas[r["id"]]} for r in conferidas["respostas"]]})
            primeira = juiz_dos_precos.conferir(item, compras, chave, chamada)
            gasto += primeira["custo_usd"]
        except ErroDoJuiz:
            return False, gasto
        feito = guardar(primeira, final=False)
        if not feito.get("guardou") or feito["pronto"]:
            return bool(feito.get("guardou")), gasto
        sobra = LIMITE_S - (time.monotonic() - comeco)
        if sobra < PENSAR_PRECISA_DE_S:
            return False, gasto
        try:
            segunda = juiz_dos_precos.conferir(item, compras, chave, chamada, pensar=True, tempo=sobra - 1)
            gasto += segunda["custo_usd"]
            if guardar(segunda, final=True)["valem"] > feito["valem"]:
                return True, gasto
        except ErroDoJuiz:
            pass                    # o tempo acabou ou o modelo caiu: vale a primeira vez
        return bool(guardar(primeira, final=True).get("guardou")), gasto
    if not itens:
        return {"prontos": 0, "faltam": 0, "custo_usd": 0.0}
    with ThreadPoolExecutor(ITENS_DE_UMA_VEZ) as grupo:
        feitos = list(grupo.map(um, itens))
    prontos = sum(ok for ok, _ in feitos)
    return {"prontos": prontos, "faltam": len(itens) - prontos, "custo_usd": sum(c for _, c in feitos)}
