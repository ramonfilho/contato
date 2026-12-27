"""O preparo da pesquisa de preços antes de a pessoa abrir a página (contato/preparo_dos_precos.py), com o banco de teste e o modelo falso."""
from __future__ import annotations

import pytest

from contato import juiz_da_base_de_leitura as juiz
from contato import preparo_dos_precos
from tests.test_compra_em_andamento import andar, banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import abrir, carregar, preco

COMUM = "UMA UNIDADE É: uma cadeira\nO TAMANHO DEPENDE DE: nada\nTIPO: comum\nNOMES: cadeira de rodas"
SO = "UMA UNIDADE É: o serviço inteiro\nO TAMANHO DEPENDE DE: Número de cadeiras e o estado delas\nTIPO: só deste contrato\nNOMES: manutenção de cadeira"


def no_banco(op, argumentos):
    return certo(op, **argumentos)


def modelo(tipo=COMUM, outro=()):
    """Responde como o modelo: o tipo do item, e "outro" para as compras cuja linha tem uma das palavras dadas."""
    def chamada(_chave, corpo):
        texto = corpo["messages"][0]["content"]
        if "Compras:" not in texto:
            resposta = tipo
        else:
            linhas = texto.split("Compras:\n")[1].splitlines()
            resposta = "\n".join(l.split(".")[0] + (": OUTRO é infantil, o item é de adulto" if any(p in l for p in outro) else ": OUTRA UNIDADE item 1 cadeira, compra 2 cadeiras" if "COM 2 CADEIRAS" in l else ": MESMO")
                                 for l in linhas)
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": resposta}], "usage": {"input_tokens": 2000, "output_tokens": 200}}
    return chamada


@pytest.fixture
def compra(banco, quem):  # noqa: F811
    carregar(banco, preco(1, 500.0), preco(2, 520.0), preco(3, 540.0), preco(4, 90.0, descricao="CADEIRA DE RODAS INFANTIL EM ACO"),
             preco(5, 1100.0, descricao="CADEIRA DE RODAS DOBRAVEL EM ACO CAIXA COM 2 CADEIRAS", unidade="CAIXA"))
    return abrir(quem)


def preparar(quem, compra, chamada):  # noqa: F811
    return preparo_dos_precos.preparar(no_banco, quem["saude"], compra, "chave", chamada)


def test_so_o_mesmo_item_da_o_valor_e_o_outro_fica_com_o_motivo(quem, compra):  # noqa: F811
    r = preparar(quem, compra, modelo(outro=("INFANTIL",)))
    assert (r["prontos"], r["faltam"]) == (1, 0) and 0 < r["custo_usd"] < 0.01
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    por_preco = {p["preco"]: p for p in item["precos"]}
    assert item["conferido"] is True and item["sem_comparacao"] is None and item["valem"] == 4
    assert por_preco[90.0]["usa"] is False and por_preco[90.0]["motivo"] == "É outro item: é infantil, o item é de adulto."
    # a caixa com 2 cadeiras entra pelo preço de uma, com a conta à mostra
    assert por_preco[1100.0]["vale"] == 550.0 and por_preco[1100.0]["conversao"]["cabem"] == 2 and "2 cadeiras" in por_preco[1100.0]["conversao"]["conta"]
    assert float(item["unitario"]) == 530.0
    # a segunda chamada não gasta nada, porque tudo já está conferido
    assert preparar(quem, compra, None) == {"prontos": 0, "faltam": 0, "custo_usd": 0.0}


def test_o_servico_de_um_contrato_so_vai_direto_ao_pedido_a_tres_empresas(quem, compra):  # noqa: F811
    assert preparar(quem, compra, modelo(SO))["prontos"] == 1
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert item["precos"] == [] and item["unitario"] is None and item["falta"] == "sem_preco"
    assert item["sem_comparacao"].startswith("Este serviço é feito para um contrato só: o preço muda com o tamanho do trabalho (número de cadeiras e o estado delas).")
    assert "três empresas" in item["sem_comparacao"] and "art. 5º, IV" in item["justificativa_do_sistema"]


def test_sem_o_modelo_a_pagina_pesquisa_sozinha_e_o_preparo_seguinte_poe_o_conferido_no_lugar(quem, compra):  # noqa: F811
    def fora_do_ar(_chave, _corpo):
        raise juiz.ErroDoJuiz("HTTP 529")
    assert preparar(quem, compra, fora_do_ar)["faltam"] == 1
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert item["conferido"] is False and item["valem"] >= 3
    assert preparar(quem, compra, modelo(outro=("INFANTIL",)))["prontos"] == 1
    assert certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["conferido"] is True


def test_a_compra_que_passou_da_etapa_e_a_de_outra_secretaria_nao_mudam(quem, compra):  # noqa: F811
    preparar(quem, compra, modelo())
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]
    assert certo("precos.a_preparar", usuario_id=quem["obras"], processo_id=compra) is None
    assert andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True
    assert certo("precos.guardar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], conferencia=[]) == {"guardou": False}
    assert certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["unitario"] == item["unitario"]
