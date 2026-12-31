"""A compra que já passou da etapa dos preços guarda o valor com que passou.

A conta mudou em 28/12/2026: a trava do valor absurdo, a metade do centavo e a mesma empresa pelo CNPJ. A compra enviada antes disso continua com a conta de antes, em toda página e em todo documento.
Aqui a compra de antes é a que tem o envio sem `conta_dos_precos`. A prova com a compra feita de verdade no código de antes está na conferência do pacote."""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
import re
import threading
import zipfile
from decimal import Decimal

import pytest

from contato import pesquisa_de_precos, preparo_dos_precos, tabela_dos_precos, tela_dos_precos
from tests.test_compra_em_andamento import andar, ate, banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import carregar, preco
from tests.test_preparo_dos_precos import _a_resposta_curta_do_teste, modelo  # noqa: F401

MESA, LAPIS, PASTA = "MESA DE ESCRITORIO EM MADEIRA", "LAPIS PRETO REDONDO", "PASTA PLASTICA TRANSPARENTE"
ANEXO = {"nome": "proposta.pdf", "base64": base64.b64encode(b"%PDF-1.4 proposta").decode()}
UMA, OUTRA = "11222333000181", "11444777000161"      # números de exemplo, que fecham a conta e não são de empresa nenhuma


def cotar(eu, compra, item, empresa, valor, cnpj=None):
    certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item, acao="cotou", empresa=empresa, valor=str(valor), dia=dt.date.today().isoformat(), anexo=ANEXO, **({"cnpj": cnpj} if cnpj else {}))


def ler(eu, compra):
    return certo("precos.ler", usuario_id=eu, processo_id=compra)


def so_o_mesmo_produto(chave, corpo):
    """O modelo que aceita só a compra cujo produto está escrito no item."""
    do_item = corpo["messages"][0]["content"].split("Compras:")[0].lower()
    return modelo(outro=[p for p in ("CADEIRA", "MESA", "LAPIS", "PASTA") if p.lower() not in do_item])(chave, corpo)


@pytest.fixture
def aberta(banco, quem):  # noqa: F811
    """Quatro itens, cada um com uma das contas que mudaram: a cadeira de 100 e 400 (a trava), a mesa, o lápis de 1,13 e 1,14 (a metade) e a pasta, com duas empresas de nome igual."""
    carregar(banco, preco(1, 100.0), preco(2, 400.0), *(preco(n, v, descricao=MESA) for n, v in ((3, 780.0), (4, 787.0), (5, 794.0))), preco(6, 1.13, descricao=LAPIS), preco(7, 1.14, descricao=LAPIS),
             preco(8, 500.0, descricao=PASTA))
    eu, central = quem["saude"], quem["central"]
    itens = [{"tipo": None, "codigo": None, "quantidade": q, "texto": t, "unidade": "unidade"} for t, q in (("cadeira de rodas", "2"), (MESA.lower(), "3"), (LAPIS.lower(), "1000"), (PASTA.lower(), "10"))]
    compra = certo("pedido.abrir", usuario_id=eu, secretaria="saude", itens=itens)["id"]
    ate(eu, central, compra, "pesquisa-de-precos")
    vez = threading.Lock()

    def uma_por_vez(op, argumentos):        # a conexão do teste é uma só, e o preparo pergunta de todos os itens juntos
        with vez:
            return certo(op, **argumentos)
    assert preparo_dos_precos.preparar(uma_por_vez, eu, compra, "chave", so_o_mesmo_produto)["prontos"] == 4
    pasta = ler(eu, compra)["itens"][3]["item_id"]
    cotar(eu, compra, pasta, "Silva ME", 900, UMA)
    cotar(eu, compra, pasta, "Silva Ltda", 1000, OUTRA)
    return eu, central, compra


def enviar_como_antes(banco, eu, compra, monkeypatch):  # noqa: F811
    """O envio de antes: sem a trava que hoje segura a cadeira, e sem a conta gravada na linha."""
    for i in ler(eu, compra)["itens"]:
        certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=i["item_id"], acao="justificou", texto="A base só tem estas compras.")
    with monkeypatch.context() as m:
        m.setattr(pesquisa_de_precos, "o_que_impede", lambda *_: None)
        assert andar(eu, compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True
    banco.execute("UPDATE andamento_da_compra SET conta_dos_precos = NULL WHERE processo_id = %s", (compra,))
    banco.commit()


def test_a_compra_enviada_antes_fica_com_o_valor_com_que_passou(banco, aberta, monkeypatch):  # noqa: F811
    eu, central, compra = aberta
    hoje = ler(eu, compra)
    assert [i["unitario"] for i in hoje["itens"]] == [None, Decimal("787.00"), Decimal("1.14"), Decimal("900.00")]        # a conta de hoje: a cadeira barrada, a metade para cima e as três empresas
    enviar_como_antes(banco, eu, compra, monkeypatch)
    passou = ler(eu, compra)
    # a de antes: o meio de 100 e 400, a metade para baixo, e a Silva contada uma vez (500 e 1.000)
    assert [i["unitario"] for i in passou["itens"]] == [Decimal("250.00"), Decimal("787.00"), Decimal("1.13"), Decimal("750.00")]
    assert passou["total"] == Decimal("500.00") + Decimal("2361.00") + Decimal("1130.00") + Decimal("7500.00") and passou["faltam"] == 0
    assert {i["justificativa"] for i in passou["itens"]} == {"A base só tem estas compras."} and not any(i["a_cotar"] for i in passou["itens"])
    # o que o redator lê, e a tabela que vai para o processo
    lida = certo("compra.ler", usuario_id=eu, processo_id=compra)
    assert lida["precos"]["total"] == Decimal("11491.00") and [i["unitario"] for i in lida["precos"]["itens"]] == [i["unitario"] for i in passou["itens"]]
    da_tabela = tabela_dos_precos.em_html(tabela_dos_precos.documento(lida, passou, "Sara", "Contagem"))
    assert "R$ 11.491,00" in da_tabela and "incerto" not in da_tabela       # a cadeira vai de 100 a 400, e a tabela aprovada não dizia nada disso
    # a aprovação não muda nada, e a devolução abre a compra de novo, com a conta de hoje
    assert andar(central, compra, "pesquisa-de-precos", "aprovou", "compras")["feito"] is True
    assert ler(eu, compra)["total"] == Decimal("11491.00")


def test_a_compra_que_volta_segue_a_conta_de_hoje_e_guarda_a_justificativa(banco, aberta, monkeypatch):  # noqa: F811
    eu, central, compra = aberta
    enviar_como_antes(banco, eu, compra, monkeypatch)
    assert andar(central, compra, "pesquisa-de-precos", "devolveu", "compras", motivo="Falta um preço da cadeira.")["feito"] is True
    cadeira, _, lapis, pasta = ler(eu, compra)["itens"]
    assert cadeira["unitario"] is None and cadeira["falta"] == "sem_preco" and cadeira["justificativa"] == "A base só tem estas compras."
    assert lapis["unitario"] == Decimal("1.14") and lapis["falta"] is None and pasta["unitario"] == Decimal("900.00")
    cotar(eu, compra, cadeira["item_id"], "Cadeiras do Vale", 420)
    cadeira = ler(eu, compra)["itens"][0]
    assert cadeira["unitario"] == Decimal("420.00") and cadeira["falta"] is None        # a justificativa escrita continua valendo
    assert andar(eu, compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True
    assert banco.execute("SELECT conta_dos_precos AS c FROM andamento_da_compra WHERE processo_id = %s AND etapa = 'pesquisa-de-precos' ORDER BY id DESC LIMIT 1", (compra,)).fetchone()["c"] == pesquisa_de_precos.CONTA
    assert ler(eu, compra)["itens"][2]["unitario"] == Decimal("1.14")


def test_antes_valia_a_ultima_linha_da_pesquisa(banco, aberta, monkeypatch):  # noqa: F811
    """A segunda leitura do modelo que não acabou deixava uma linha não conferida, e era o preço dela que a página mostrava. Hoje essa linha é um pedido de pesquisa nova."""
    eu, _, compra = aberta
    mesa = ler(eu, compra)["itens"][1]
    precos = [{**p, "vale": 800.0, "preco": 800.0} for p in mesa["precos"][:1]]
    banco.execute("INSERT INTO precos_achados_do_item (processo_id, item_id, item_como_estava, precos, conferido, pesquisados_em, usuario_id) SELECT processo_id, item_id, item_como_estava, %s, false, "
                  "pesquisados_em, usuario_id FROM precos_achados_do_item WHERE item_id = %s ORDER BY id DESC LIMIT 1", (json.dumps(precos, default=str), mesa["item_id"]))
    banco.commit()
    assert ler(eu, compra)["itens"][1]["unitario"] == mesa["unitario"] != Decimal("800.00")
    enviar_como_antes(banco, eu, compra, monkeypatch)
    assert ler(eu, compra)["itens"][1]["unitario"] == Decimal("800.00")


def escritos(eu, compra):
    """O preço da resposta e o total do item como a pessoa lê, na tela, na tabela do processo e na planilha."""
    pesquisa, lida = ler(eu, compra), certo("compra.ler", usuario_id=eu, processo_id=compra)
    (item,) = pesquisa["itens"]
    documento = tabela_dos_precos.documento(lida, pesquisa, "Sara", "Contagem")
    folhas = zipfile.ZipFile(io.BytesIO(tabela_dos_precos.em_planilha(documento)))
    numeros = {n for nome in folhas.namelist() if nome.startswith("xl/worksheets/sheet") for n in re.findall(r"<v>([\d.]+)</v>", folhas.read(nome).decode())}
    return {"tela": [tela_dos_precos.dinheiro(item["cotacoes"][0][k]) for k in ("preco", "vale")], "total": tela_dos_precos.dinheiro(item["total"]), "redator": lida["precos"]["total"],
            "tabela": "R$ 2,66" in tabela_dos_precos.em_html(documento), "planilha": "2.66" in numeros}


def test_o_preco_escrito_da_compra_enviada_antes_continua_como_estava(banco, quem, monkeypatch):  # noqa: F811
    """A resposta de R$ 2,665 aparecia como R$ 2,66, e o item de 2 unidades somava R$ 5,34. Hoje ela aparece como R$ 2,67, mas a compra que já foi enviada não muda, nem na lista de preços."""
    eu, central = quem["saude"], quem["central"]
    compra = certo("pedido.abrir", usuario_id=eu, secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": "borracha branca", "unidade": "unidade"}])["id"]
    ate(eu, central, compra, "pesquisa-de-precos")
    cotar(eu, compra, ler(eu, compra)["itens"][0]["item_id"], "Papelaria do Vale", 2.665)
    assert escritos(eu, compra) == {"tela": ["R$ 2,67", "R$ 2,67"], "total": "R$ 5,34", "redator": Decimal("5.34"), "tabela": False, "planilha": False}
    enviar_como_antes(banco, eu, compra, monkeypatch)
    assert escritos(eu, compra) == {"tela": ["R$ 2,66", "R$ 2,66"], "total": "R$ 5,34", "redator": Decimal("5.34"), "tabela": True, "planilha": True}
