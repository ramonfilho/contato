"""O campo Quem pede, no banco de teste: a secretaria só vê e só escolhe as pessoas dela, e a de outra secretaria não muda a compra (02/01/2027)."""
from __future__ import annotations

import html

from tests.test_complemento_pela_tela import _campos, pedido, saude  # noqa: F401 - as peças de teste de lá
from tests.test_pedido_pelo_catalogo import con, fonte, sessao_de, tok, tratar  # noqa: F401


def _gravados(con, pedido):  # noqa: F811
    return {l["campo"]: l["valor"] for l in con.execute("SELECT campo, valor FROM campo_da_compra WHERE processo_id = %s AND starts_with(campo, 'quem_pede') ORDER BY id", (int(pedido),)).fetchall()}


def test_a_pessoa_de_outra_secretaria_nao_aparece_e_e_recusada(con, fonte, saude, pedido):  # noqa: F811
    de_fora = con.execute("SELECT id, nome FROM usuario WHERE papel = 'secretaria' AND secretaria_id = (SELECT id FROM secretaria WHERE slug = 'educacao') ORDER BY id LIMIT 1").fetchone()
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    lista = corpo.split('<select id="quem_pede"')[1].split("</select>")[0]
    assert f'value="{de_fora["id"]}"' not in lista and de_fora["nome"] not in html.unescape(lista)
    envia = _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "seguir", "endereco": "Rua Dois, 225"}
    for quem in (str(de_fora["id"]), "999999"):
        r = tratar(fonte, "/completar", "POST", envia | {"quem_pede": quem}, sessao=saude)
        assert r["statusCode"] == 400 and "não está cadastrada na secretaria que pede" in html.unescape(r["body"])
    assert _gravados(con, pedido) == {}


def test_a_outra_secretaria_nao_escolhe_quem_pede_nesta_compra(con, fonte, saude, pedido):  # noqa: F811
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    fora = {"quem_pede": "fora", "quem_pede_nome": "Ana Teste", "quem_pede_cargo": "Gerente", "quem_pede_matricula": "77"}
    envia = lambda quem: tratar(fonte, "/completar", "POST", _campos(corpo) | {"token": tok(quem), "processo": pedido, "acao": "seguir", "endereco": "Rua Dois, 225"} | fora, sessao=quem)
    assert envia(sessao_de(fonte, "educacao"))["statusCode"] in (400, 403, 404) and _gravados(con, pedido) == {}
    assert envia(saude)["statusCode"] == 303 and _gravados(con, pedido) == fora
    r = tratar(fonte, "/documento", consulta=f"processo={pedido}&tipo=pedido", sessao=saude)
    papel = tratar(fonte, r["headers"]["location"].split("/compras", 1)[1].split("?")[0], consulta=r["headers"]["location"].split("?", 1)[1].split("#")[0], sessao=saude)["body"] if r["statusCode"] == 303 else r["body"]
    assert "Ana Teste" in papel and "Gerente" in papel
