"""O que começa sozinho quando o pedido abre, dentro da função do redator: a pesquisa do objeto e, depois dela, os preços que ainda faltam (27/12/2026).

Para que serve: a página "Complete o pedido" acha as perguntas prontas, e o estudo técnico já nasce com o que o objeto exige e com o valor em reais. Ninguém aperta nada.
Entrada: a compra, a função que chama o banco, a que lê as compras de outros órgãos e a que pergunta ao modelo. Quem as liga é contato/lambdas/redator.py.
O que acontece:
1- `do_objeto` junta o que o sistema já tem do mesmo objeto (o índice do dia, os preços pagos e os termos de Contagem), faz as duas chamadas curtas de contato/pesquisa_do_objeto.py e
   grava em complemento_do_pedido, assunto 'objeto'. A página e o redator leem dali. São uns 15 segundos, e a página nunca espera por eles;
2- `completar_o_objeto` abre no portal o termo de até cinco compras iguais, só quando sobrou pergunta sem sugestão e nenhuma compra igual já os leu, e grava de novo;
3- `terminar_os_precos` confere os itens que a tela não alcançou (contato/preparo_dos_precos.py), até acabar ou até o tempo da função ficar curto.
Saída: tudo fica no banco. O que falhar aqui o estudo técnico faz de novo quando for escrito, e a falha nunca chega à pessoa.
Quem usa: contato/lambdas/redator.py, na abertura do pedido (redator.preparar) e no começo do estudo. Como se prova: tests/test_preparo_do_pedido.py.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from contato import pesquisa_do_objeto as pesquisa
from contato import preparo_dos_precos
from contato import valores_do_objeto as valores

Banco = Callable[..., Any]                                         # op(nome, **campos)
DeFora = Callable[[Sequence[str]], Mapping[str, Sequence[Mapping[str, Any]]]]        # {texto: as compras de outros órgãos}
RODADAS_PARADAS = 3           # chamadas seguidas do preparo dos preços sem nenhum item novo: o modelo está fora do ar
SOBRA_S = 60                  # o que tem de restar da função depois de cada rodada dos preços
LETRAS_DO_TERMO = 3_000       # o arquivo menor do que isso é um aviso ou uma página só, e não um termo


class SemModelo(Exception):
    """O modelo não respondeu. Nada foi gravado, e o estudo técnico faz a pesquisa quando for escrito."""


def do_objeto(compra: Mapping[str, Any], *, quem: Mapping[str, int], banco: Banco, de_fora: DeFora, perguntar: Callable[[str, str], str]) -> tuple[dict[str, Any], dict[str, Any]]:
    """(a pesquisa gravada, as compras de fora que ela viu). Uma fonte fora do ar não cala a outra."""
    vistas: dict[str, list[dict[str, Any]]] = {}
    calou: list[BaseException] = []

    def do_que_temos(textos: Sequence[str]) -> list[valores.Linha]:
        with ThreadPoolExecutor(1) as ao_lado:
            pagas = ao_lado.submit(banco, "complemento.descricoes_pagas", textos=list(textos))
            linhas, falhas = [], []
            try:
                vistas.update({t: list(c) for t, c in de_fora(textos).items()})
                linhas += valores.do_indice(lambda t: vistas.get(t, []), textos)
            except Exception as erro:             # noqa: BLE001
                falhas.append(erro)
            try:
                linhas += [valores.Linha(x["orgao"], x["texto"]) for x in pagas.result()["linhas"]]
            except Exception as erro:             # noqa: BLE001
                falhas.append(erro)
        if len(falhas) == 2:
            raise falhas[0]
        return linhas

    def ouvir(sistema: str, entrada: str) -> str:
        try:
            return perguntar(sistema, entrada)
        except Exception as erro:                 # a pesquisa segue sem o modelo, e aqui se sabe que ele calou
            calou.append(erro)
            raise
    temos = banco("complemento.do_mesmo_objeto", **quem)
    achada = pesquisa.pesquisar(compra, de_contagem=[pesquisa.Termo(t["orgao"], t["texto"], contagem=True) for t in temos["de_contagem"]], do_que_temos=do_que_temos,
                                perguntar=ouvir, guardadas=temos["guardadas"], lista=temos.get("lista"))
    if calou and not achada["medidas"] and not achada["simples"]:         # nem a primeira pergunta teve resposta: gravada assim, ela valeria como "nada a perguntar"
        raise SemModelo(type(calou[0]).__name__) from calou[0]
    banco("complemento.guardar_objeto", pesquisa=achada, **quem)
    return achada, vistas


def completar_o_objeto(achada: Mapping[str, Any], compra: Mapping[str, Any], vistas: Mapping[str, Sequence[Mapping[str, Any]]], *, quem: Mapping[str, int], banco: Banco,
                       texto_de_fora: Callable[[str, str], str | None], perguntar: Callable[[str, str], str], dormir: Callable[[float], None] = time.sleep) -> bool:
    """Se abriu algum termo no portal. Sem pergunta em aberto, ou com o que outra compra igual já leu, o portal não é chamado."""
    if not pesquisa.falta_sugestao(achada):
        return False
    todas = list({c.get("chave"): c for lista in vistas.values() for c in lista if c.get("chave")}.values())
    nova = pesquisa.completar(achada, compra, compras=todas, texto=texto_de_fora, perguntar=perguntar, dormir=dormir)
    if nova == dict(achada):
        return False
    banco("complemento.guardar_objeto", pesquisa=nova, **quem)
    return True


def terminar_os_precos(chamar_o_banco: Callable[[str, dict[str, Any]], Any], quem: Mapping[str, int], chave: str, *, resta: Callable[[], float], chamada: Callable[[str, dict], dict] | None = None,
                       dormir: Callable[[float], None] = time.sleep) -> dict[str, int]:
    """{"prontos", "faltam"}. Cada volta confere os itens que cabem em 20 segundos, e a seguinte continua de onde ela parou."""
    prontos, faltam, paradas = 0, 0, 0
    while resta() > preparo_dos_precos.LIMITE_S + SOBRA_S:
        r = preparo_dos_precos.preparar(chamar_o_banco, quem["usuario_id"], quem["processo_id"], chave, chamada)
        prontos, faltam, paradas = prontos + r["prontos"], r["faltam"], 0 if r["prontos"] else paradas + 1
        if not faltam or paradas == RODADAS_PARADAS:
            break
        dormir(paradas * 3)
    return {"prontos": prontos, "faltam": faltam}
