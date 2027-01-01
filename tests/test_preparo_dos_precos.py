"""O preparo da pesquisa de preços antes de a pessoa abrir a página (contato/preparo_dos_precos.py), com o banco de teste e o modelo falso."""
from __future__ import annotations

import json
import re

import threading
import time
import pytest

from contato import acesso_do_piloto, busca_de_precos, juiz_dos_precos, leitura_das_compras, pesquisa_de_precos, preparo_dos_precos
from contato import trava_das_unidades as trava
from contato import juiz_da_base_de_leitura as juiz
from tests.test_compra_em_andamento import andar, banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import HOJE, abrir, carregar, preco

COMUM = "UMA UNIDADE É: uma cadeira\nO TAMANHO DEPENDE DE: nada\nTIPO: comum\nNOMES: cadeira de rodas"
SO = "UMA UNIDADE É: o serviço inteiro\nO TAMANHO DEPENDE DE: Número de cadeiras e o estado delas\nTIPO: só deste contrato\nNOMES: manutenção de cadeira"


def no_banco(op, argumentos):
    return certo(op, **argumentos)


def modelo(tipo=COMUM, outro=(), vezes=None):
    """Responde como o modelo: o tipo do item, e que é outra coisa a compra cuja linha tem uma das palavras dadas."""
    vezes = [] if vezes is None else vezes

    def chamada(_chave, corpo):
        texto = corpo["messages"][0]["content"]
        if "Compras:" not in texto:
            resposta = tipo
        else:
            def uma(linha):
                tem = next((p for p in outro if p in linha), None)
                return linha.split(".")[0] + (f": SAI | {tem} | de outro uso" if tem else ": ENTRA")
            resposta = "\n".join(map(uma, texto.split("Compras:\n")[1].split("\n</compras>")[0].splitlines()))
            vezes.append(corpo["thinking"]["type"])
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
    assert por_preco[90.0]["usa"] is False and por_preco[90.0]["motivo"] == 'É outro item: a compra diz "INFANTIL" (de outro uso).'
    # a caixa com 2 cadeiras entra pelo preço de uma, com a conta à mostra
    assert por_preco[1100.0]["vale"] == 550.0 and por_preco[1100.0]["conversao"]["cabem"] == 2 and "2 unidades" in por_preco[1100.0]["conversao"]["conta"]
    assert float(item["unitario"]) == 530.0
    # a segunda chamada não gasta nada, porque tudo já está conferido
    assert preparar(quem, compra, None) == {"prontos": 0, "faltam": 0, "custo_usd": 0.0}


def test_o_servico_de_um_contrato_so_vai_direto_ao_pedido_a_tres_empresas(banco, quem, compra):  # noqa: F811
    assert preparar(quem, compra, modelo(SO))["prontos"] == 1
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert item["precos"] == [] and item["unitario"] is None and item["falta"] == "sem_preco"
    assert item["sem_comparacao"].startswith("Este serviço é feito para um contrato só: o preço muda com o tamanho do trabalho (número de cadeiras e o estado delas).")
    # a justificativa só diz por que não há preço comparável, e o pedido às empresas é a instrução da página
    assert item["justificativa_do_sistema"] == item["sem_comparacao"] and item["o_que_fazer"] == "Peça o preço a pelo menos três empresas."
    base = dict(usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="cotou", dia=HOJE.isoformat())
    for n, valor in enumerate(("900.00", "1000.00", "1100.00"), 1):
        (item,) = certo("precos.anotar", **base, empresa=f"Oficina {n}", valor=valor)["itens"]
        assert item["justificativa_do_sistema"].endswith("Por isso o valor vem do preço pedido direto a empresas, pelo art. 5º, IV, do decreto 826/2023.")
        assert item["o_que_fazer"] == ("" if n == 3 else "Peça o preço a pelo menos três empresas.")
    with acesso_do_piloto.visao_do_usuario(banco, quem["saude"]) as v:      # o que os documentos da compra recebem
        (do_documento,) = pesquisa_de_precos.resumo(v, compra)["itens"]
    assert do_documento["justificativa"].startswith("Este serviço é feito para um contrato só") and float(do_documento["unitario"]) == 1000.0
    assert not re.search(r"\bpeça\b", json.dumps([do_documento, item["precos"], item["cotacoes"]], ensure_ascii=False, default=str), re.IGNORECASE)


def test_sem_o_modelo_a_pagina_pesquisa_sozinha_e_o_preparo_seguinte_poe_o_conferido_no_lugar(quem, compra):  # noqa: F811
    def fora_do_ar(_chave, _corpo):
        raise juiz.ErroDoJuiz("HTTP 529")
    assert preparar(quem, compra, fora_do_ar)["faltam"] == 1
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert item["conferido"] is False and item["valem"] >= 3
    assert preparar(quem, compra, modelo(outro=("INFANTIL",)))["prontos"] == 1
    assert certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["conferido"] is True


def test_duas_chamadas_do_preparo_ao_mesmo_tempo_nao_mudam_o_preco_que_ja_apareceu(banco, quem, compra):  # noqa: F811
    preparar(quem, compra, modelo())
    (antes,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    # a segunda chamada começou antes de a primeira terminar, e o modelo dela recusou tudo
    r = certo("precos.guardar", usuario_id=quem["saude"], processo_id=compra, item_id=antes["item_id"], conferencia=[])
    assert r == {"guardou": True, "valem": None, "pronto": True}
    assert certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"] == [antes] and antes["valem"] > 0


def test_a_compra_que_passou_da_etapa_e_a_de_outra_secretaria_nao_mudam(quem, compra):  # noqa: F811
    preparar(quem, compra, modelo())
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]
    assert certo("precos.a_preparar", usuario_id=quem["obras"], processo_id=compra) is None
    assert andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True
    assert certo("precos.guardar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], conferencia=[]) == {"guardou": False}
    assert certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["unitario"] == item["unitario"]


def test_o_modelo_que_recusa_tudo_termina_o_item_sem_preco(quem, compra):  # noqa: F811
    vezes = []
    assert preparar(quem, compra, modelo(outro=("ACO",), vezes=vezes)) | {"custo_usd": 0} == {"prontos": 1, "faltam": 0, "custo_usd": 0}
    assert vezes == ["adaptive"] and certo("precos.a_preparar", usuario_id=quem["saude"], processo_id=compra)["itens"] == []


def test_sem_tempo_para_ler_as_duvidas_o_item_nao_espera_e_a_pagina_ja_mostra_o_provisorio(quem, compra, monkeypatch):  # noqa: F811
    monkeypatch.setattr(preparo_dos_precos, "PRAZO_S", 0.0)
    r = preparo_dos_precos.preparar(no_banco, quem["saude"], compra, "chave", modelo(), prazo_s=-1)
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert (r["prontos"], r["faltam"]) == (0, 1) and item["conferido"] is False and item["valem"] >= 3 and item["incerto"] is None


def test_com_o_banco_ocupado_o_item_nao_fecha_sem_leitura_e_o_preco_continua_na_tela(quem, compra, monkeypatch):  # noqa: F811
    """A lista de compras chegou tarde, e nenhuma pergunta coube no tempo. Em 01/01/2027 o item fechava assim mesmo: o preço sumia da tela, e o envio prendia."""
    vezes, limite = [], preparo_dos_precos.LIMITE_S
    monkeypatch.setattr(preparo_dos_precos, "LIMITE_S", 4.0)
    r = preparar(quem, compra, modelo(vezes=vezes))
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert (r["prontos"], r["faltam"]) == (0, 1) and not vezes and item["conferido"] is False and item["unitario"] is not None and item["valem"] >= 3 and item["falta"] is None
    monkeypatch.setattr(preparo_dos_precos, "LIMITE_S", limite)
    assert preparar(quem, compra, modelo(outro=("INFANTIL",), vezes=vezes))["prontos"] == 1 and len(vezes) == 1
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert item["conferido"] is True and item["valem"] == 4


def test_o_tempo_que_acaba_no_meio_guarda_o_que_o_modelo_ja_leu(quem, compra, monkeypatch):  # noqa: F811
    """A chamada seguinte só pergunta o que faltava, e a mesma compra não se paga duas vezes."""
    lidas, precisa = [], juiz_dos_precos.LEITURA_PRECISA_DE_S
    monkeypatch.setattr(juiz_dos_precos, "BLOCO", 1)
    monkeypatch.setattr(juiz_dos_precos, "PERGUNTAS", (2, 20))
    responde = modelo()

    def anota(chave, corpo):
        texto = corpo["messages"][0]["content"]
        if "Compras:" in texto:
            lidas.append(texto.split("Compras:\n")[1].split("\n</compras>")[0])
            monkeypatch.setattr(juiz_dos_precos, "LEITURA_PRECISA_DE_S", 1000.0)      # o relógio não deixa sair a segunda leva
        return responde(chave, corpo)
    assert preparar(quem, compra, anota)["prontos"] == 0 and len(lidas) == 2
    assert certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["conferido"] is False
    monkeypatch.setattr(juiz_dos_precos, "LEITURA_PRECISA_DE_S", precisa)
    antes = list(lidas)
    assert preparar(quem, compra, anota)["prontos"] == 1 and len(lidas) > 2 and set(antes).isdisjoint(lidas[2:])
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert item["conferido"] is True and item["valem"] >= 3


def test_com_tres_compras_claras_o_item_termina_mesmo_com_o_modelo_fora_do_ar(banco, quem, o_programa_decide):  # noqa: F811
    """A conferência que falha não segura a página: vale o que o programa leu, e ninguém tenta de novo (31/12/2026)."""
    def fora_do_ar(_chave, _corpo):
        raise juiz.ErroDoJuiz("HTTP 529")
    carregar(banco, *(preco(n, 500.0 + n, descricao="CADEIRA DE RODAS EM ACO") for n in range(1, 4)), preco(9, 90.0, descricao="CADEIRA DE RODAS DE BRINQUEDO"))
    compra = abrir(quem)
    assert preparar(quem, compra, fora_do_ar)["prontos"] == 1
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert item["conferido"] is True and item["valem"] >= 3 and item["unitario"] is not None


def test_o_item_que_muda_e_o_unico_refeito(banco, quem, compra):  # noqa: F811
    preparar(quem, compra, modelo())
    assert certo("precos.a_preparar", usuario_id=quem["saude"], processo_id=compra)["itens"] == []
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    banco.execute("INSERT INTO item_do_pedido (processo_id, texto, descricao, quantidade, unidade) SELECT processo_id, 'Cadeira de rodas de banho', descricao, quantidade, unidade "
                  "FROM item_do_pedido WHERE id = %s", (item["item_id"],))
    assert [i["texto"][:25] for i in certo("precos.a_preparar", usuario_id=quem["saude"], processo_id=compra)["itens"]] == ["Cadeira de rodas de banho"]
    assert preparar(quem, compra, modelo())["prontos"] == 1
    banco.execute("UPDATE item_do_pedido SET quantidade = quantidade + 1 WHERE id = %s", (item["item_id"],))
    banco.commit()
    assert [i["item_id"] for i in certo("precos.a_preparar", usuario_id=quem["saude"], processo_id=compra)["itens"]] == [item["item_id"]]


LER = leitura_das_compras.ler


@pytest.fixture(autouse=True)
def tudo_em_duvida(monkeypatch):
    """Nestes testes o programa deixa toda compra em dúvida, e quem decide é o modelo falso. O que o programa decide sozinho está em tests/test_leitura_das_compras.py."""
    def em_duvida(item, compra, nomes=()):
        conta = trava.encaixar(item, compra, pelos_textos=True)
        if conta["nao"]:
            return LER(item, compra, nomes)
        return {"id": compra["id"], "decide": "duvida", "veredito": "outra_unidade" if conta["cabem"] else "mesmo", "cabem": conta["cabem"], "por": conta["por"], "porque": conta["porque"], "falta": "", "a_mais": ""}
    monkeypatch.setattr(leitura_das_compras, "ler", em_duvida)


@pytest.fixture
def o_programa_decide(monkeypatch, tudo_em_duvida):
    monkeypatch.setattr(leitura_das_compras, "ler", LER)


def test_dez_itens_andam_juntos_e_o_banco_atende_quatro_por_vez():
    """O modelo só responde quando os dez itens perguntam ao mesmo tempo. Com quatro por vez, a espera dele acabava e o teste caía."""
    juntos, trava, agora, mais = threading.Barrier(10, timeout=20), threading.Lock(), [0], [0]
    primeira = threading.local()

    def banco_falso(op, argumentos):
        with trava:
            agora[0] += 1
            mais[0] = max(mais[0], agora[0])
        time.sleep(0.01)
        with trava:
            agora[0] -= 1
        if op == "precos.a_preparar":
            return {"itens": [{"item_id": n, "como_estava": "x", "vez": f"v{n}", "texto": f"item {n}", "unidade": "unidade", "quantidade": 1.0, "tipo": {"so_deste_contrato": False, "nomes": []}} for n in range(10)]}
        if op == "precos.candidatos":
            return {"candidatos": [{"id": 1, "nota": 0.9, "unidade": "unidade", "descricao": "ITEM", "chave": "a", "dito": None, "nova": True}], "nomes": [], "bastam": False}
        return {"guardou": True}

    def chamada(_chave, _corpo):
        if not getattr(primeira, "foi", False):
            primeira.foi = True
            juntos.wait()
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": "1: ENTRA"}], "usage": {"input_tokens": 1, "output_tokens": 1}}
    assert preparo_dos_precos.preparar(banco_falso, 1, 1, "chave", chamada)["prontos"] == 10
    assert 1 < mais[0] <= preparo_dos_precos.LIGACOES_AO_BANCO == 4


def test_a_busca_de_cada_item_nao_segura_a_gravacao_do_banco(quem, compra, monkeypatch):  # noqa: F811
    """Há uma trava só para toda gravação. Com a busca dentro dela, os dez itens de uma compra iam em fila, e a gravação de qualquer outra pessoa esperava por eles."""
    presas, de_verdade = [], {n: getattr(busca_de_precos, n) for n in ("para_conferir", "achar")}

    def olha(nome):
        def busca(con, *resto, **mais):
            presas.append((nome, con.execute("SELECT count(*) AS n FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()").fetchone()["n"]))
            return de_verdade[nome](con, *resto, **mais)
        return busca
    for nome in de_verdade:
        monkeypatch.setattr(busca_de_precos, nome, olha(nome))
    como = {"usuario_id": quem["saude"], "processo_id": compra, "procura": False}
    (item,) = certo("consultadas.pesquisa", **como)["itens"]
    mostrado = certo("consultadas.pesquisa", **como, mostra=[item["item_id"]])
    assert mostrado["mostrados"] == [item["item_id"]] and mostrado["itens"][0]["unitario"] is not None and mostrado["itens"][0]["conferido"] is False
    assert preparar(quem, compra, modelo())["prontos"] == 1
    assert presas == [("para_conferir", 0), ("para_conferir", 0)]
