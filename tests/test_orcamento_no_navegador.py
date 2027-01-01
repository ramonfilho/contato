"""O código da lei anterior, escrito pela pessoa na parte da verba, é reconhecido na hora, sem clique, nos motores do Safari e do Chrome (31/12/2026)."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from contato import orcamento_da_prefeitura, tela_do_complemento  # noqa: E402
from tests.test_espera_no_navegador import navegador  # noqa: E402,F401 - a fixture do navegador

JS = Path(tela_do_complemento.__file__).parent / "tela_estatica" / "compra.js"


def test_o_codigo_de_2026_e_reconhecido_enquanto_a_pessoa_escreve(navegador):  # noqa: F811
    antigo = min(orcamento_da_prefeitura.so_de_antes(2027)[1])
    frase = orcamento_da_prefeitura.frase_do_antigo(2027)
    bloco = tela_do_complemento.bloco_da_dotacao({"itens": [], "opcoes": {}, "pedido": {"dotacao": {"codigo": "", "origem": "Escreva o código."}}, "lei": []})
    p = navegador.new_page()
    p.route("**/*", lambda rota: rota.fulfill(content_type="text/html; charset=utf-8", body=f"<!doctype html><meta charset=utf-8><form>{bloco}</form><script>{JS.read_text(encoding='utf-8')}</script>"))
    p.goto("http://prova.invalid/completar")
    campo = p.locator("[name=dotacao_outra], #procura-a-verba").first
    campo.fill(antigo[:20])
    assert frase not in p.inner_text("form")
    campo.fill(f"{antigo[:4]}.{antigo[4:13]} {antigo[13:17]} {antigo[17:]}00")
    assert frase in p.inner_text("form")
    campo.fill("1131.10.301")
    assert frase not in p.inner_text("form")
