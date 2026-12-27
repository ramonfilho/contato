"""O nome curto da compra (contato/nome_da_compra.py, 27/12/2026): sai do que a pessoa escreveu, vale para a compra antiga e pode ser trocado."""
import pytest

from contato import compra_em_andamento as compra_, db, processo_da_compra as processo
from contato.lambdas import compras_banco
from contato.nome_da_compra import CABE, curto, da_compra
from tests.test_compra_em_andamento import abrir, banco, piloto, quem  # noqa: F401
from tests.test_tela_da_compra import BASE, site  # noqa: F401

CATALOGO = "POSTE CONCRETO, NOME: POSTE DE CONCRETO, TIPO: CIRCULAR, ALTURA: 9 M"


def item(texto, quantidade=1, unidade="unidade", descricao=None):
    return {"texto": texto, "quantidade": quantidade, "unidade": unidade, "descricao": descricao}


@pytest.mark.parametrize("escrito, nome", [
    ("poste de concreto", "Poste de concreto"), ("10 postes de concreto", "Postes de concreto"), ("10 x poste DE concreto", "Poste de concreto"),
    ("POSTE DE CONCRETO, 9 METROS, CIRCULAR", "Poste de concreto"), ("Solicito a aquisição de cadeiras giratórias para a recepção", "Cadeiras giratórias para a recepção"),
    ("papel A4 branco 75 g", "Papel A4 branco 75 g"), ("LÂMPADA LED 18W", "Lâmpada LED 18W"), ("seringa descartavel (5 ml)", "Seringa descartavel"),
    ("serviço de manutenção preventiva e corretiva de aparelhos de ar condicionado de várias unidades", "Serviço de manutenção preventiva e corretiva de aparelhos"),
    ("478411", ""), ("Compressas de gaze: pacote com 10", "Compressas de gaze"), ("", "")])
def test_o_nome_e_curto_e_sai_do_que_a_pessoa_escreveu(escrito, nome):
    assert curto(escrito) == nome


def test_o_print_do_ramon_e_os_varios_itens():
    assert da_compra([item("poste de concreto", 10, "unidade", CATALOGO)]) == "Postes de concreto"
    assert da_compra([item("poste de concreto", 1)]) == "Poste de concreto" and da_compra([item("cimento", 100, "saco")]) == "Cimento"
    assert da_compra([item("cadeira giratória", 5)]) == "Cadeira giratória", "a palavra que precisa concordar fica como a pessoa escreveu"
    assert da_compra([item("478411", 10, "unidade", CATALOGO)]) == "Poste concreto", "sem palavra escrita, vale o começo do nome do catálogo"
    dois = [item("poste de concreto", 10), item("Cabo de alumínio", 300, "metro")]
    assert da_compra(dois) == "Postes de concreto e cabo de alumínio"
    muitos = [*dois, *(item(f"parafuso tamanho {n}", 5) for n in range(5))]
    assert da_compra(muitos) == "Postes de concreto, cabo de alumínio e outros 5 itens" or da_compra(muitos).endswith("e outros 4 itens")
    assert len(da_compra([item("palavra comprida " * 9, 5) for _ in range(9)] + muitos)) <= CABE
    assert da_compra([item("luva", 5), item("luva", 9), item("máscara", 9)]) == "Luvas e máscaras"
    assert da_compra([], None, "Luvas") == "Luvas" and da_compra(dois, "Iluminação da praça") == "Iluminação da praça"


def test_a_compra_antiga_ganha_o_nome_bom_sem_mudar_o_que_esta_gravado(piloto, quem):  # noqa: F811
    numero = abrir(quem["saude"])
    con = db.conectar("compras", piloto[0], pasta_migracoes=compras_banco.PASTA)
    con.execute("UPDATE item_do_pedido SET texto = 'poste de concreto', quantidade = 10, unidade = 'unidade' WHERE processo_id = %s", (numero,))
    con.execute("UPDATE processo SET titulo = %s WHERE id = %s", (f"Pedido de 10 x {CATALOGO}", numero))
    con.commit()
    dela = quem["saude"]
    assert compra_.ler(con, dela, numero)["processo"]["titulo"] == "Postes de concreto"
    assert [c["titulo"] for c in compra_.listar(con, dela)["compras"] if c["id"] == numero][0] == compra_.ler(con, dela, numero)["processo"]["titulo"]
    assert processo.ler(con, dela, numero)["processo"]["titulo"] == [p["titulo"] for p in processo.listar(con, dela) if p["id"] == numero][0]
    assert con.execute("SELECT titulo FROM processo WHERE id = %s", (numero,)).fetchone()["titulo"] == f"Pedido de 10 x {CATALOGO}"


def test_a_pessoa_troca_o_nome_na_pagina_da_compra_e_o_vazio_volta_para_o_do_pedido(site, quem):  # noqa: F811
    numero = abrir(quem["saude"])
    antes = site.pagina("saude", "/compra", f"processo={numero}")
    assert 'data-abre="campos-nome"' in antes and 'id="campos-nome"' in antes
    r = site.abre("saude", "/compra", campos={"processo": str(numero), "acao": "anotar", "etapa": "pedido", "nome": "Postes da praça <b>"})
    assert r["statusCode"] in (302, 303) and r["headers"]["location"].endswith("#nome")
    for rota, consulta in (("/compra", f"processo={numero}"), ("/compras", ""), ("/documento", f"processo={numero}&tipo=pedido")):
        assert "Postes da praça" in site.pagina("saude", rota, consulta) and "praça <b>" not in site.abre("saude", rota, consulta)["body"], rota
    assert "Nome da compra: Postes da praça" in site.pagina("saude", "/compra", f"processo={numero}")
    site.abre("saude", "/compra", campos={"processo": str(numero), "acao": "anotar", "etapa": "pedido", "nome": ""})
    assert "<h1>Postes da praça" not in site.pagina("saude", "/compra", f"processo={numero}")
