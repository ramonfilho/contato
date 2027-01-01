"""Deixa a pesquisa de preços pronta antes de a pessoa abrir a página (27/12/2026).

Entrada: o usuário, a compra, a função que chama o banco e a chave do modelo.
O que acontece, para cada item que ainda não foi conferido e com vários ao mesmo tempo:
1- O modelo pequeno diz se o item é um serviço feito para um contrato só. Se for, fica guardado que não há preço comparável e por quê, e a página leva ao pedido de preço a três empresas.
2- O banco acha as compras parecidas. Um programa diz quais são o mesmo item e quais não são, e o modelo decide só as que ele deixou em dúvida (contato/juiz_dos_precos.py). Só as aceitas dão o valor, e o
   motivo das outras fica guardado para a página.
3- A pergunta que falha ou é cortada não se repete: vale o que já veio, e a dúvida sem resposta fica fora da conta. Com três compras claras, o item termina mesmo com o modelo fora do ar.
   Com o banco ocupado, a lista de compras pode chegar tarde demais para o modelo ler. Aí o item não fecha: ele volta na chamada seguinte, e o preço provisório continua na tela.
4- Os preços se espalharam: o modelo diz o que o pedido não diz e de que tipo é cada compra. A página já sai com um tipo escolhido, e a pessoa troca com um clique, se quiser.
5- Cada resposta do modelo fica guardada, e não se paga de novo. O preço só é gravado com a conferência inteira.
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
LIMITE_S = 26.0             # a leitura das dúvidas de um item, e a pergunta dos tipos, acabam até aqui
TIPOS_PRECISAM_DE_S = 6.0   # a pergunta dos tipos é curta, e a função da tela tem 30 s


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
        tipo = item.get("tipo")
        if not tipo:
            try:
                tipo = juiz_dos_precos.do_item(item, chave, chamada)
                gasto += tipo.pop("custo_usd")
            except ErroDoJuiz:
                if juiz_dos_precos.e_servico(item):         # só o modelo sabe se o serviço é de um contrato só. O produto segue com o que o programa lê
                    return False, gasto
        if tipo and tipo.get("vago"):
            return bool(no_banco("precos.guardar", {**do_item, "como_estava": item["como_estava"], "tipo": tipo, "sem_comparacao": NAO_DIZ_O_QUE_E}).get("guardou")), gasto
        if tipo and tipo["so_deste_contrato"]:
            feito = no_banco("precos.guardar", {**do_item, "como_estava": item["como_estava"], "tipo": tipo, "sem_comparacao": frase_sem_comparacao(tipo["depende_de"])})
            return bool(feito.get("guardou")), gasto
        achado = no_banco("precos.candidatos", {**do_item, **({"tipo": tipo} if tipo else {})})
        compras, sobra = achado["candidatos"], LIMITE_S - (time.monotonic() - comeco)
        notas, chaves = {c["id"]: c["nota"] for c in compras}, {c["id"]: c["chave"] for c in compras}
        conferidas = juiz_dos_precos.conferir(item, compras, chave, chamada, achado["nomes"], sobra - 1, {c["id"]: c["dito"] for c in compras if c["dito"]}, achado["bastam"])
        gasto += conferidas["custo_usd"]

        def guardar(**mais: Any) -> dict[str, Any]:
            # só o que o modelo respondeu agora vai com o nome da resposta, e por isso se guarda. O que o programa decide ele decide de novo
            return no_banco("precos.guardar", {**do_item, "como_estava": item["como_estava"], **mais, "conferencia": [
                {**{k: r.get(k) for k in ("id", "veredito", "cabem", "por", "porque", "falta", "a_mais", "lido")}, "nota": notas[r["id"]], "chave": chaves[r["id"]] if r["id"] in conferidas["do_modelo"] else None}
                for r in conferidas["respostas"]]})
        if conferidas.get("falhou"):      # o modelo não respondeu nada, ou o tempo acabou antes de ele ler o que faltava: o item volta na chamada seguinte, e o que ele já leu não se paga de novo
            if conferidas["do_modelo"]:
                guardar(so_respostas=True)
            return False, gasto
        feito = guardar()
        if not (quais := feito.get("espalhados")):
            return bool(feito.get("guardou")), gasto
        # os preços se espalharam: o modelo diz de que tipo é cada compra. Sem tempo, o item volta na chamada seguinte, que só faz esta pergunta. Se o modelo não responde, o item fica pronto sem os tipos,
        # com o aviso de valor incerto, e a pergunta não é paga de novo
        sobra, por_id, tipos = LIMITE_S - (time.monotonic() - comeco), {c["id"]: c for c in compras}, {"nao_diz": "", "de_cada": []}
        if sobra < TIPOS_PRECISAM_DE_S:
            return False, gasto
        try:
            lidos = juiz_dos_precos.tipos(item, [por_id[i] for i in quais], chave, chamada, tempo=sobra)
            gasto += lidos["custo_usd"]
            tipos = {"chave": feito["chave_dos_tipos"], "nao_diz": lidos["nao_diz"], "de_cada": lidos["de_cada"]}
        except ErroDoJuiz:
            pass
        return bool(guardar(tipos=tipos).get("guardou")), gasto
    if not itens:
        return {"prontos": 0, "faltam": esperando, **({"esperando": esperando} if esperando else {}), "custo_usd": 0.0}
    try:
        with ThreadPoolExecutor(ITENS_DE_UMA_VEZ) as grupo:
            feitos = list(grupo.map(um, itens))
    finally:
        chamar_o_banco("precos.soltar", {"quem": vez, "chaves": sorted({i["vez"] for i in itens})})
    prontos = sum(ok for ok, _ in feitos)
    return {"prontos": prontos, "faltam": len(itens) - prontos + esperando, **({"esperando": esperando} if esperando else {}), "custo_usd": sum(c for _, c in feitos)}
