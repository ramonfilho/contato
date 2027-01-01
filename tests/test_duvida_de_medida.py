"""O item vendido de duas formas: por metro ou por rolo, por unidade ou por caixa. O valor já sai com a medida que o pedido diz ou, quando ele não diz, com a mais provável. Nada espera pela pessoa, e ela
troca se quiser. Ramon, 01/01/2027: "O SERVIDOR N TEM QUE FICAR LENDO NEM ESCOLHENDO NADA." Tudo entra pelas operações do banco."""
from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest

from contato import busca_de_precos, pesquisa_de_precos, tabela_dos_precos
from contato import tela_dos_precos as tela
from tests.test_compra_em_andamento import andar, ate, banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import carregar, preco
from tests.test_preparo_dos_precos import COMUM, tudo_em_duvida, modelo, preparar  # noqa: F401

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
def test_entre_o_rolo_e_o_metro_o_valor_ja_sai_com_o_mais_provavel(banco, quem, caso, com_modelo):  # noqa: F811
    texto, rolo, caro, metro, barato, metros = CASOS[caso]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    if com_modelo:
        preparar(quem, compra, modelo())
    item = o_item(eu, compra)
    por_rolo = f"por rolo de {metros} metros"
    assert float(item["unitario"]) == pytest.approx(barato, rel=0.1) and item["total"] is not None and item["falta"] is None
    assert [f["nome"] for f in item["escolha"]["faixas"]] == ["por metro", por_rolo]
    assert item["escolha"]["escolhida"] == "por metro" and item["escolha"]["da_pessoa"] is False and item["escolha"]["pendente"] is False
    # quem quer troca com um clique, e as duas respostas dão o preço da medida escolhida
    for nome, perto in ((por_rolo, caro), ("por metro", barato)):
        certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="escolheu", texto=nome)
        item = o_item(eu, compra)
        assert float(item["unitario"]) == pytest.approx(perto, rel=0.1) and item["falta"] is None and item["escolha"]["escolhida"] == nome and item["escolha"]["da_pessoa"] is True


def test_ninguem_precisa_escolher_a_medida_para_enviar(led):
    eu, compra = led
    assert o_item(eu, compra)["escolha"]["da_pessoa"] is False and andar(eu, compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True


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
        assert float(item["unitario"]) < 3 and item["falta"] is None and item["escolha"]["escolhida"] == "por metro"


def test_a_tela_mostra_as_duas_medidas_com_a_provavel_marcada(banco, quem, monkeypatch):  # noqa: F811
    texto, rolo, caro, metro, barato, _ = CASOS["led"]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    preparar(quem, compra, modelo())
    item = o_item(eu, compra)
    tela.marcar_os_provisorios([item], True)
    assert "Medida provável" in tela.etiqueta_do_item(item) and tela.pede_atencao(item)
    pg = SimpleNamespace(pode=True, numero=compra, abre=None, confere=True, procura=False)
    monkeypatch.setattr(tela, "formulario", lambda _pg, _item, acao, dentro, **mais: f"[{acao} {mais['texto']}]{dentro}")
    html = tela.escolha_da_medida(pg, item)
    assert "[escolheu por metro]" not in html and "[escolheu por rolo de 100 metros]" in html and html.count("No valor") == 1 and "Medida usada no valor" in html
    assert "O pedido não diz se o preço é por metro ou por rolo de 100 metros. A marcada é a mais provável, e já está no valor." in html and "Sem a resposta" not in html
    assert "O valor usa: <b>por metro</b>" in tela.escolha_da_medida(SimpleNamespace(pode=False), item)


def test_a_resposta_sobre_a_medida_nao_prende_o_preco_provisorio(banco, quem):  # noqa: F811
    """Quem escolhe a medida antes de o modelo conferir as compras responde sobre o pedido. A conferência ainda chega, tira a compra de outro produto, e a resposta vale sobre o resultado."""
    texto, rolo, caro, metro, barato, _ = CASOS["led"]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    item = o_item(eu, compra)
    assert item["conferido"] is False and item["falta"] is None
    certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="escolheu", texto="por metro")
    assert o_item(eu, compra)["espera"] is True
    preparar(quem, compra, modelo())
    item = o_item(eu, compra)
    assert item["conferido"] is True and item["falta"] is None and float(item["unitario"]) == pytest.approx(barato, rel=0.1)


def test_a_compra_posta_de_volta_entra_com_a_leitura_da_medida_no_valor(banco, quem):  # noqa: F811
    texto, rolo, caro, metro, barato, _ = CASOS["led"]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    preparar(quem, compra, modelo())
    item = o_item(eu, compra)
    fora = next(p for p in item["precos"] if p["preco"] > 1000)
    for acao in ("tirou", "pos"):
        certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao=acao, preco_id=fora["id"], texto="Era outro modelo.")
    item = o_item(eu, compra)
    assert next(p for p in item["precos"] if p["id"] == fora["id"])["vale"] == pytest.approx(13.6, abs=0.1) and float(item["unitario"]) == pytest.approx(barato, rel=0.1)


def caixas(caras, avulsas, texto="CANETA AZUL", tem=50):
    return [*(preco(n, v, descricao=f"{texto} CAIXA COM {tem} UNIDADES", unidade="CAIXA") for n, v in enumerate(caras, 1)), *(preco(n, v, descricao=texto) for n, v in enumerate(avulsas, 21))]


@pytest.mark.parametrize("caras, avulsas, valor", [
    ((40.0, 41.0, 42.0), (0.9, 0.95, 1.0, 41.5, 43.0), 0.87),        # os outros compraram das duas formas
    ((40.0, 41.0, 42.0), (), 0.82),                                  # só há caixa, e ela diz quantas vêm
    ((40.0,), (0.9, 0.95, 1.0, 1.1), 0.95),                          # todos pagaram pela caneta
    ((40.0,), (39.0, 41.0, 43.0, 44.0), 0.82),                       # todos pagaram pela caixa, escrita como unidade
    ((40.0, 41.0, 42.0), (0.5, 0.52, 1.6, 4.0, 9.0), 0.83),          # as avulsas não concordam entre si, e o valor continua
])
def test_o_pedido_por_unidade_sai_com_o_preco_de_uma_sem_pergunta(banco, quem, caras, avulsas, valor):  # noqa: F811
    carregar(banco, *caixas(caras, avulsas))
    eu, compra = abrir(quem, "caneta azul", quantidade="300")
    preparar(quem, compra, a_caixa_tem_cinquenta)
    item = o_item(eu, compra)
    assert item["falta"] is None and item["escolha"]["escolhida"] == "por unidade" and item["escolha"]["frase"] == "O pedido é por unidade." and float(item["unitario"]) == pytest.approx(valor, rel=0.06)
    assert [f["nome"] for f in item["escolha"]["faixas"]] == ["por unidade", "por caixa com 50"]
    tela.marcar_os_provisorios([item], True)
    assert "Medida provável" not in tela.etiqueta_do_item(item) and "Escolha a medida" not in tela.etiqueta_do_item(item)
    # quem quer a caixa troca, e o preço dela, longe de quem comprou uma só, nunca sai como resolvido
    certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="escolheu", texto="por caixa com 50")
    item = o_item(eu, compra)
    tela.marcar_os_provisorios([item], True)
    assert float(item["unitario"]) == pytest.approx(41.0, rel=0.06) and ("Resolvido" in tela.etiqueta_do_item(item)) is (len([v for v in avulsas if v < 10]) <= len(caras) + len([v for v in avulsas if v > 30]))
    assert item["falta"] == (None if item["valem"] >= 3 else "justificativa")


def test_a_pergunta_nunca_tem_uma_opcao_so():
    item = {"falta": None, "a_cotar": "As compras não concordam.", "escolha": {"frase": "", "faixas": [{"nome": "por caixa com 50"}], "escolhida": "por unidade", "da_pessoa": False, "pendente": False}}
    assert tela.medidas(item) == [] and not tela.pode_trocar_a_medida(item)


def test_a_compra_enviada_com_a_conta_de_antes_fica_como_passou(led, banco):  # noqa: F811
    """Na conta 2 o item com duas medidas ficava sem as compras públicas até a pessoa escolher, e o valor vinha só das empresas."""
    eu, compra = led
    item = o_item(eu, compra)
    for n, v in enumerate(("14.00", "15.00", "16.00")):
        certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="cotou", empresa=f"Loja {n} do Vale", valor=v, dia=pesquisa_de_precos._hoje().isoformat(), anexo=ANEXO)
    assert andar(eu, compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True
    assert o_item(eu, compra)["valem"] > 3
    banco.execute("UPDATE andamento_da_compra SET conta_dos_precos = 2 WHERE processo_id = %s AND conta_dos_precos = 3", (compra,))
    banco.execute("UPDATE precos_achados_do_item SET precos = (SELECT jsonb_agg(p || jsonb_build_object('usa', false, 'motivo', %s::text)) FROM jsonb_array_elements(precos) p) WHERE processo_id = %s",
                  (busca_de_precos.FALTA_A_MEDIDA, compra))
    banco.commit()
    item = o_item(eu, compra)
    assert str(item["unitario"]) == "15.00" and item["valem"] == 3 and item["escolha"]["pendente"] is True


def a_caixa_tem_cinquenta(_chave, corpo):
    """O modelo que aceita todas. Quantas canetas vêm na caixa quem lê é o programa."""
    texto = corpo["messages"][0]["content"]
    resposta = COMUM if "Compras:" not in texto else "\n".join(l.split(".")[0] + ": ENTRA" for l in texto.split("Compras:\n")[1].splitlines() if l[:1].isdigit())
    return {"stop_reason": "end_turn", "content": [{"type": "text", "text": resposta}], "usage": {"input_tokens": 2000, "output_tokens": 200}}


def test_a_tabela_do_processo_diz_a_medida_do_valor_e_quem_escolheu(banco, quem):  # noqa: F811
    texto, rolo, caro, metro, barato, _ = CASOS["led"]
    carregar(banco, *(preco(n, caro + n / 10, descricao=rolo) for n in range(1, 7)), *(preco(n, barato + n / 100, descricao=metro, unidade="METRO") for n in range(11, 17)))
    eu, compra = abrir(quem, texto)
    pesquisa, lida = certo("precos.ler", usuario_id=eu, processo_id=compra), certo("compra.ler", usuario_id=eu, processo_id=compra)
    da_tabela = tabela_dos_precos.em_html(tabela_dos_precos.documento(lida, pesquisa, "Sara", "Contagem"))
    assert "O valor usa por metro, a medida mais provável." in da_tabela and "sem preço" not in da_tabela and "Ninguém escolheu" not in da_tabela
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


def test_as_respostas_das_empresas_entram_junto_com_as_compras(led):
    eu, compra = led
    item = o_item(eu, compra)
    for n, v in enumerate(("14.00", "15.00", "16.00")):
        certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item["item_id"], acao="cotou", empresa=f"Loja {n} do Vale", valor=v, dia=pesquisa_de_precos._hoje().isoformat(), anexo=ANEXO)
    item = o_item(eu, compra)
    assert 13 < float(item["unitario"]) < 15 and item["falta"] is None and item["valem"] > 3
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
