"""A dúvida de medida: o programa não decide sozinho entre o rolo e o metro, nem entre a caixa e a unidade, quando os outros órgãos compraram dos dois jeitos e a prefeitura nunca comprou.
A página pergunta, com a resposta mais provável marcada, e enquanto ninguém responde o item não tem valor e a etapa não segue. Tudo entra pelas operações do banco."""
from __future__ import annotations

import base64
import datetime as dt
from types import SimpleNamespace

import pytest

from contato import busca_de_precos, tabela_dos_precos
from contato import tela_dos_precos as tela
from tests.test_compra_em_andamento import andar, ate, banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import carregar, preco
from tests.test_preparo_dos_precos import COMUM, _a_resposta_curta_do_teste, modelo, preparar  # noqa: F401

# o texto do item, a compra do rolo, o preço dela, a compra por metro e o preço do metro
CASOS = {"jardim": ("mangueira jardim", "MANGUEIRA JARDIM ROLO 30M", 44.0, "MANGUEIRA JARDIM", 1.5, 30),
         "kraft": ("papel kraft", "PAPEL KRAFT BOBINA 100M", 190.0, "PAPEL KRAFT", 2.0, 100),
         "led": ("mangueira de led", "MANGUEIRA DE LED ROLO 100M", 1360.0, "MANGUEIRA DE LED", 13.0, 100)}


def abrir(quem, texto, unidade="unidade", quantidade="100"):  # noqa: F811
    eu = quem["saude"]
    compra = certo("pedido.abrir", usuario_id=eu, secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": quantidade, "texto": texto, "unidade": unidade}])["id"]
    ate(eu, quem["central"], compra, "pesquisa-de-precos")
    return eu, compra


def o_item(eu, compra):
    (item,) = certo("precos.ler", usuario_id=eu, processo_id=compra)["itens"]
    return item


@pytest.mark.parametrize("caso", CASOS)
@pytest.mark.parametrize("com_modelo", [True, False])
def test_entre_o_rolo_e_o_metro_a_pagina_pergunta(banco, quem, caso, com_modelo):  # noqa: F811
    texto, rolo, caro, metro, barato, metros = CASOS[caso]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    if com_modelo:
        preparar(quem, compra, modelo())
    item = o_item(eu, compra)
    por_rolo = f"por rolo de {metros} metros"
    assert item["unitario"] is None and item["total"] is None and item["falta"] == "medida" and item["o_que_fazer"] == ""       # basta um clique, e não três empresas
    assert [f["nome"] for f in item["escolha"]["faixas"]] == ["por metro", por_rolo]
    assert item["escolha"]["escolhida"] == "por metro" and item["escolha"]["da_pessoa"] is False
    # o envio da etapa diz qual item falta
    assert texto in andar(eu, compra, "pesquisa-de-precos", "enviou", "secretaria")["recusado"]
    # um clique resolve, e as duas respostas dão o preço da medida escolhida
    for nome, perto in ((por_rolo, caro), ("por metro", barato)):
        certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="escolheu", texto=nome)
        item = o_item(eu, compra)
        assert float(item["unitario"]) == pytest.approx(perto, rel=0.1) and item["falta"] is None and item["escolha"]["escolhida"] == nome and item["escolha"]["da_pessoa"] is True
    assert andar(eu, compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True


@pytest.mark.parametrize("pagou, decide", [
    (((45.0, 150.0),), True),
    (((45.0, 150.0), (1.6, 200.0)), False),      # ela comprou dos dois jeitos
    (((45.0, 2.0),), False),                     # duas unidades não dizem o que são as cem de agora
])
def test_a_prefeitura_que_ja_comprou_decide_quando_a_compra_dela_diz_uma_medida_so(banco, quem, pagou, decide):  # noqa: F811
    texto, rolo, caro, metro, barato, _ = CASOS["jardim"]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)),
             *(preco(50 + n, valor, descricao=texto.upper(), cidade="Contagem")._replace(quantidade=quantas) for n, (valor, quantas) in enumerate(pagou)))
    eu, compra = abrir(quem, texto)
    preparar(quem, compra, modelo())
    item = o_item(eu, compra)
    if decide:
        assert float(item["unitario"]) == pytest.approx(caro, rel=0.05) and item["escolha"] is None and item["falta"] is None
    else:
        assert item["unitario"] is None and item["falta"] == "medida"


def test_a_tela_mostra_as_duas_medidas_com_a_provavel_marcada(banco, quem, monkeypatch):  # noqa: F811
    texto, rolo, caro, metro, barato, _ = CASOS["led"]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    preparar(quem, compra, modelo())
    item = o_item(eu, compra)
    tela.marcar_os_provisorios([item], True)
    assert "Escolha a medida" in tela.etiqueta_do_item(item) and tela.pede_atencao(item)
    pg = SimpleNamespace(pode=True, numero=compra, abre=None, confere=True, procura=False)
    monkeypatch.setattr(tela, "formulario", lambda _pg, _item, acao, dentro, **mais: f"[{acao} {mais['texto']}]{dentro}")
    html = tela.escolha_da_medida(pg, item)
    assert "[escolheu por metro]" in html and "[escolheu por rolo de 100 metros]" in html and html.count("Mais provável") == 1 and "No valor" not in html
    assert "O pedido não diz se o preço é por metro ou por rolo de 100 metros." in html and "Sem a resposta ele fica sem valor" in html
    assert "Ninguém escolheu ainda" in tela.escolha_da_medida(SimpleNamespace(pode=False), item)


def test_a_resposta_sobre_a_medida_nao_prende_o_preco_provisorio(banco, quem):  # noqa: F811
    """Quem escolhe a medida antes de o modelo conferir as compras responde sobre o pedido. A conferência ainda chega, tira a compra de outro produto, e a resposta vale sobre o resultado."""
    texto, rolo, caro, metro, barato, _ = CASOS["led"]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    item = o_item(eu, compra)
    assert item["conferido"] is False and item["falta"] == "medida"
    certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="escolheu", texto="por metro")
    assert o_item(eu, compra)["espera"] is True
    preparar(quem, compra, modelo())
    item = o_item(eu, compra)
    assert item["conferido"] is True and item["falta"] is None and float(item["unitario"]) == pytest.approx(barato, rel=0.1)


def test_a_compra_em_duvida_posta_de_volta_nao_da_valor_sem_a_resposta(banco, quem):  # noqa: F811
    texto, rolo, caro, metro, barato, _ = CASOS["led"]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    preparar(quem, compra, modelo())
    item = o_item(eu, compra)
    certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="pos", preco_id=item["precos"][0]["id"])
    assert o_item(eu, compra)["falta"] == "medida"


def caixas(caras, avulsas, texto="CANETA AZUL", tem=50):
    return [*(preco(n, v, descricao=f"{texto} CAIXA COM {tem} UNIDADES", unidade="CAIXA") for n, v in enumerate(caras, 1)), *(preco(n, v, descricao=texto) for n, v in enumerate(avulsas, 21))]


@pytest.mark.parametrize("caras, avulsas, falta, sugerida, valor", [
    ((40.0, 41.0, 42.0), (0.9, 0.95, 1.0, 41.5, 43.0), "medida", "por unidade", None),        # os outros compraram das duas formas
    ((40.0, 41.0, 42.0), (), "medida", "por caixa com 50", None),                              # só há caixa: a unidade do pedido pode ser a caixa
    ((40.0,), (0.9, 0.95, 1.0, 1.1), None, None, 0.95),                                        # todos pagaram pela caneta, e a conta decide sozinha
    ((40.0,), (39.0, 41.0, 43.0, 44.0), None, None, 41.0),                                     # todos pagaram pela caixa, escrita como unidade
])
def test_entre_a_caixa_e_a_unidade_so_pergunta_quando_as_compras_servem_as_duas(banco, quem, caras, avulsas, falta, sugerida, valor):  # noqa: F811
    carregar(banco, *caixas(caras, avulsas))
    eu, compra = abrir(quem, "caneta azul", quantidade="300")
    preparar(quem, compra, a_caixa_tem_cinquenta)
    item = o_item(eu, compra)
    assert item["falta"] == falta and (item["escolha"] or {}).get("escolhida") == sugerida
    assert item["unitario"] is None if valor is None else float(item["unitario"]) == pytest.approx(valor, rel=0.06)
    if falta:
        certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="escolheu", texto="por caixa com 50")
        assert float(o_item(eu, compra)["unitario"]) == pytest.approx(41.5, rel=0.05)


def a_caixa_tem_cinquenta(_chave, corpo):
    """O modelo que lê 50 canetas na compra da caixa."""
    texto = corpo["messages"][0]["content"]
    resposta = COMUM if "Compras:" not in texto else "\n".join(l.split(".")[0] + (": item 1 caneta, compra 50 canetas = OUTRA UNIDADE" if "COM 50" in l else ": nada = MESMO")
                                                               for l in texto.split("Compras:\n")[1].splitlines())
    return {"stop_reason": "end_turn", "content": [{"type": "text", "text": resposta}], "usage": {"input_tokens": 2000, "output_tokens": 200}}


def test_o_total_pela_metade_diz_quantos_itens_estao_sem_preco(banco, quem):  # noqa: F811
    texto, rolo, caro, metro, barato, _ = CASOS["led"]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    pesquisa, lida = certo("precos.ler", usuario_id=eu, processo_id=compra), certo("compra.ler", usuario_id=eu, processo_id=compra)
    da_tabela = tabela_dos_precos.em_html(tabela_dos_precos.documento(lida, pesquisa, "Sara", "Contagem"))
    assert "Valor estimado da compra: R$ 0,00. O item ainda não tem preço." in da_tabela
    assert "Ninguém escolheu a medida ainda, e as compras achadas não estão no valor." in da_tabela and "O valor usa" not in da_tabela
    certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=pesquisa["itens"][0]["item_id"], acao="escolheu", texto="por metro")
    da_tabela = tabela_dos_precos.em_html(tabela_dos_precos.documento(lida, certo("precos.ler", usuario_id=eu, processo_id=compra), "Sara", "Contagem"))
    assert "O valor usa por metro, escolhida por quem fez a pesquisa." in da_tabela and "sem preço" not in da_tabela


@pytest.mark.parametrize("totais, frase", [((1, 2), ""), ((1, None), "1 item ainda está sem preço e não entra neste valor."), ((None, None, 3), "2 itens ainda estão sem preço e não entram neste valor."),
                                           ((None, None), "Nenhum dos 2 itens tem preço ainda.")])
def test_a_frase_do_que_ficou_fora_do_total(totais, frase):
    assert busca_de_precos.fora_do_total([{"total": t} for t in totais]) == frase


ANEXO = {"nome": "p.pdf", "base64": base64.b64encode(b"%PDF-1.4 p").decode()}


@pytest.fixture
def led(banco, quem):  # noqa: F811
    texto, rolo, caro, metro, barato, _ = CASOS["led"]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    preparar(quem, compra, modelo())
    return eu, compra


def test_tres_empresas_dao_o_valor_sem_a_medida(led):
    eu, compra = led
    item = o_item(eu, compra)
    for n, v in enumerate(("14.00", "15.00", "16.00")):
        certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="cotou", empresa=f"Loja {n} do Vale", valor=v, dia=dt.date.today().isoformat(), anexo=ANEXO)
    item = o_item(eu, compra)
    assert str(item["unitario"]) == "15.00" and item["falta"] is None and item["valem"] == 3 and item["escolha"]["pendente"] is True
    lida, r = certo("compra.ler", usuario_id=eu, processo_id=compra), certo("precos.ler", usuario_id=eu, processo_id=compra)
    assert "Ninguém escolheu a medida ainda" in tabela_dos_precos.em_html(tabela_dos_precos.documento(lida, r, "Sara", "Contagem"))
    assert andar(eu, compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True


def test_a_escolha_vale_sobre_a_pesquisa_nova(led, quem):  # noqa: F811
    eu, compra = led
    item = o_item(eu, compra)
    certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="escolheu", texto="por metro")
    antes = o_item(eu, compra)
    assert certo("precos.pedir_de_novo", usuario_id=eu, processo_id=compra) == {"pedidos": 1}
    esperando = o_item(eu, compra)
    assert esperando["espera"] is True and esperando["unitario"] == antes["unitario"]
    preparar(quem, compra, modelo())
    depois = o_item(eu, compra)
    assert depois["falta"] is None and depois["escolha"]["da_pessoa"] is True and depois["escolha"]["escolhida"] == "por metro" and depois["unitario"] == antes["unitario"]


def test_tirar_um_preco_depois_da_escolha(led):
    eu, compra = led
    item = o_item(eu, compra)
    certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="escolheu", texto="por rolo de 100 metros")
    item = o_item(eu, compra)
    usados = [p for p in item["precos"] if p["usa"]]
    assert usados and all(1000 < p["vale"] < 2000 for p in usados) and item["valem"] == len(usados)
    certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="tirou", preco_id=usados[0]["id"], texto="Compra de outro modelo.")
    assert o_item(eu, compra)["valem"] == len(usados) - 1
