"""Deixa a pesquisa de preços pronta antes de a pessoa abrir a página (27/12/2026).

Entrada: o usuário, a compra, a função que chama o banco e a chave do modelo.
O que acontece, para cada item que ainda não foi conferido e com vários ao mesmo tempo:
1- O modelo pequeno diz se o item é um serviço feito para um contrato só. Se for, fica guardado que não há preço comparável e por quê, e a página leva ao pedido de preço a três empresas.
2- O banco acha as compras parecidas, e o modelo diz quais são o mesmo item (contato/juiz_dos_precos.py). Só elas dão o valor, e o motivo das outras fica guardado para a página.
3- As compras aceitas voltam ao modelo, que pensa antes de responder, e só as que passam de novo dão o valor. Quando não cabe no tempo desta chamada, o item volta na seguinte.
4- Os preços se espalharam: o modelo diz o que o pedido não diz e de que tipo é cada compra. A página já sai com um tipo escolhido, e a pessoa troca com um clique, se quiser.
5- Cada resposta do modelo fica guardada assim que chega, e a chamada que cai no meio não perde as que já vieram. O preço só é gravado com a conferência inteira.
Saída: {"prontos", "faltam", "custo_usd"}. O item que falhou ou que o prazo não alcançou fica para a chamada seguinte, e a página nunca espera por ele: sem o preparo, ela mostra o preço
provisório, com o que já se sabe (contato/pesquisa_de_precos.py), e o preparo o completa quando o modelo volta.
Quem chama: a tela, assim que o pedido vira compra e de novo ao abrir a página dos preços. Os itens são os mesmos desde o pedido, e por isso a resposta já pode estar pronta.
Como se prova: tests/test_preparo_dos_precos.py, com o banco de teste e o modelo falso.
"""
from __future__ import annotations

import re
import secrets
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from contato import juiz_dos_precos
from contato.juiz_da_base_de_leitura import ErroDoJuiz

ITENS_DE_UMA_VEZ = 10       # cada item faz as perguntas dele em fila, e abre até 3 ao mesmo tempo em cada passo. Com 4 por vez, dez itens iam em três levas, e a página esperava 14 segundos
LIGACOES_AO_BANCO = 4       # quantas chamadas ao banco uma compra faz ao mesmo tempo aqui, com qualquer número de itens. O banco do piloto aguenta perto de 80 ligações somando todo mundo
PRAZO_S = 18.0              # depois disso nenhum item novo começa. A função da tela tem 30 s
LIMITE_S = 26.0             # a segunda leitura de um item, e a pergunta dos tipos, acabam até aqui
TIPOS_PRECISAM_DE_S = 6.0   # a pergunta dos tipos é curta, e a função da tela tem 30 s
PENSAR_PRECISA_DE_S = 12.0  # com menos do que isso, a segunda vez fica para a chamada seguinte


NAO_DIZ_O_QUE_E = "O texto do item não diz qual é o produto ou o serviço. Com a descrição escrita no pedido, a pesquisa é refeita sozinha."


def frase_sem_comparacao(depende_de: str) -> str:
    """Por que o serviço feito para um contrato só não tem preço comparável. A frase vai para o processo, e por isso só diz o motivo: o que a pessoa faz agora é `o_que_fazer`, da página."""
    depende = depende_de.strip(" .").rstrip(",")
    de_que = f"o preço muda com o tamanho do trabalho ({depende[0].lower() + depende[1:]})" if depende else "o preço muda com o tamanho do trabalho"
    return f"Este serviço é feito para um contrato só: {de_que}. Não há preço comparável nas compras de outros órgãos."


def do_que_depende(frase: str | None) -> str:
    """O caminho de volta de `frase_sem_comparacao`: o que muda o tamanho do trabalho, para o pedido de preço dizer à empresa. Vazio quando a frase não traz."""
    achado = re.search(r"o preço muda com o tamanho do trabalho \((.+)\)\. Não há", frase or "")
    return achado[1] if achado else ""


def preparar(chamar_o_banco: Callable[[str, dict[str, Any]], Any], usuario_id: int, processo_id: int, chave: str, chamada: Callable[[str, dict], dict] | None = None,
             prazo_s: float = PRAZO_S) -> dict[str, Any]:
    comeco, vagas = time.monotonic(), threading.BoundedSemaphore(LIGACOES_AO_BANCO)

    def no_banco(op: str, argumentos: dict[str, Any]) -> Any:
        """O item espera a vez dele no banco, que é curta. Quem demora é o modelo, e essa espera não ocupa ligação nenhuma."""
        with vagas:
            return chamar_o_banco(op, argumentos)
    quem = {"usuario_id": usuario_id, "processo_id": processo_id}
    vez = secrets.token_hex(8)      # o nome desta chamada: a pergunta que outra página está fazendo agora não se paga de novo
    lista = chamar_o_banco("precos.a_preparar", {**quem, "quem": vez}) or {}
    itens, esperando = lista.get("itens", []), lista.get("esperando", 0)

    def um(item: dict[str, Any]) -> tuple[bool, float]:
        if time.monotonic() - comeco > prazo_s:
            return False, 0.0
        gasto, do_item = 0.0, {**quem, "item_id": item["item_id"]}
        try:
            tipo = item.get("tipo")
            if not tipo:
                tipo = juiz_dos_precos.do_item(item, chave, chamada)
                gasto += tipo.pop("custo_usd")
            if tipo.get("vago"):
                return bool(no_banco("precos.guardar", {**do_item, "como_estava": item["como_estava"], "tipo": tipo, "sem_comparacao": NAO_DIZ_O_QUE_E}).get("guardou")), gasto
            if tipo["so_deste_contrato"]:
                feito = no_banco("precos.guardar", {**do_item, "como_estava": item["como_estava"], "tipo": tipo, "sem_comparacao": frase_sem_comparacao(tipo["depende_de"])})
                return bool(feito.get("guardou")), gasto
            compras = no_banco("precos.candidatos", {**do_item, "tipo": tipo})["candidatos"]
            notas = {c["id"]: c["nota"] for c in compras}

            def guardar(conferidas: dict[str, Any], final: bool = False, caiu: bool = False, **mais: Any) -> dict[str, Any]:
                # a compra sobre a qual o modelo não respondeu vai sem o nome da resposta, e por isso não se guarda: na próxima pesquisa ela é perguntada. A reserva não é resposta dele
                return no_banco("precos.guardar", {**do_item, "como_estava": item["como_estava"], "final": final, **mais, **({"so_as_respostas": True} if caiu else {}), "conferencia": [
                    {**{k: r.get(k) for k in ("id", "veredito", "cabem", "por", "porque", "falta", "a_mais")}, "nota": notas[r["id"]],
                     "chave": None if r.get("sem_resposta") or r["veredito"] == juiz_dos_precos.RESERVA else chaves[r["id"]][r["id"] in pensadas], "pensada": r["id"] in pensadas}
                    for r in conferidas["respostas"]]})

            def separar_em_tipos(conferidas: dict[str, Any], quais: list[int], nome: str) -> tuple[bool, float]:
                """Os preços se espalharam: o modelo diz de que tipo é cada compra, e o item só fica pronto com a resposta. Sem ela, ou sem tempo, ele volta na chamada seguinte, que só faz esta pergunta."""
                sobra, por_id = LIMITE_S - (time.monotonic() - comeco), {c["id"]: c for c in compras}
                if sobra < TIPOS_PRECISAM_DE_S:
                    return False, 0.0
                try:
                    lidos = juiz_dos_precos.tipos(item, [por_id[i] for i in quais], chave, chamada, tempo=sobra)
                except ErroDoJuiz:
                    return False, 0.0
                return bool(guardar(conferidas, True, tipos={"chave": nome, "nao_diz": lidos["nao_diz"], "de_cada": lidos["de_cada"]}).get("guardou")), float(lidos["custo_usd"])
            chaves, pensadas = {c["id"]: c["chaves"] for c in compras}, set()
            ditas = {c["id"]: {"id": c["id"], **c["dito"]} for c in compras if c["dito"]}
            primeira = juiz_dos_precos.conferir(item, [c for c in compras if c["id"] not in ditas], chave, chamada)
        except ErroDoJuiz:
            return False, gasto
        ditas |= {r["id"]: r for r in primeira["respostas"]}
        primeira["respostas"] = [ditas[c["id"]] for c in compras if c["id"] in ditas]
        gasto += primeira["custo_usd"]
        if primeira.get("falhou"):      # o modelo caiu no meio: o que ele já respondeu fica guardado, e o item volta na chamada seguinte, que só pergunta o resto
            guardar(primeira, caiu=True)
            return False, gasto
        feito = guardar(primeira)
        if not feito.get("guardou") or feito["pronto"]:
            return bool(feito.get("guardou")), gasto
        sobra = LIMITE_S - (time.monotonic() - comeco)
        if sobra < PENSAR_PRECISA_DE_S:
            return False, gasto
        segunda = juiz_dos_precos.reconferir(item, compras, primeira, chave, chamada, tempo=sobra - 1, ja={c["id"]: c["pensado"] for c in compras if c["pensado"]})
        gasto += segunda["custo_usd"] - primeira["custo_usd"]
        pensadas |= segunda["pensadas"]
        if segunda.get("falhou"):
            guardar(segunda, caiu=True)
            return False, gasto
        feito = guardar(segunda, final=True)
        if quais := feito.get("espalhados"):
            pronto, custo = separar_em_tipos(segunda, quais, feito["chave_dos_tipos"])
            return pronto, gasto + custo
        return bool(feito.get("guardou")), gasto
    if not itens:
        return {"prontos": 0, "faltam": esperando, **({"esperando": esperando} if esperando else {}), "custo_usd": 0.0}
    try:
        with ThreadPoolExecutor(ITENS_DE_UMA_VEZ) as grupo:
            feitos = list(grupo.map(um, itens))
    finally:
        chamar_o_banco("precos.soltar", {"quem": vez, "chaves": sorted({i["vez"] for i in itens})})
    prontos = sum(ok for ok, _ in feitos)
    return {"prontos": prontos, "faltam": len(itens) - prontos + esperando, **({"esperando": esperando} if esperando else {}), "custo_usd": sum(c for _, c in feitos)}
