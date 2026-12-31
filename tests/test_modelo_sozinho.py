"""O sistema escolhe sozinho a compra que serve de modelo (contato/modelo_sozinho.py), e a secretaria não passa pela tela de escolha."""
import re
import time

import pytest

from contato import modelo_sozinho
from tests.test_compras_para_escolher import (  # noqa: F401
    ETP,
    TR,
    _compra,
    _de_fora,
    compras,
    con,
    processo,
    site,
    usuarios,
)
from tests.test_tela_do_piloto import consultar, tratar


@pytest.fixture
def pede(site, processo):  # noqa: F811
    """O que a página da compra faz sozinha: o mesmo formulário, com a hora em que ela abriu."""
    corpo = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]
    forma = re.search(r"<form[^>]*data-escolhe-o-modelo.*?</form>", corpo, re.S)[0]
    campos = dict(re.findall(r'type="hidden" name="(token|processo|desde)" value="([^"]*)"', forma))
    assert abs(int(campos["desde"]) - time.time()) < 60
    return lambda **mais: tratar(site.fonte, "/compra", "POST", {**campos, "acao": "modelo_sozinho", **mais}, site.sessao)


def _gravadas(con):  # noqa: F811
    return [dict(l) for l in con.execute("SELECT * FROM escolha_da_compra_parecida ORDER BY id").fetchall()]


def test_a_pagina_da_compra_nao_pede_para_escolher_e_o_sistema_fica_com_a_que_viria_marcada(con, compras, site, processo, pede):  # noqa: F811
    antes = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]
    assert "O sistema está escolhendo a compra que serve de modelo." in antes and "Escolher o modelo" not in antes
    site.juiz(compras["cafe"])
    assert (pede()["statusCode"], len(_gravadas(con))) == (200, 1)
    [linha] = _gravadas(con)
    assert (linha["origem"], linha["chave_compra"], linha["vale_para"], linha["pelo_sistema"], linha["sugerida"]) == ("contagem", compras["cafe"], "compra", True, None)
    assert len(linha["mostradas"]) == 3                                     # o Trocar abre a lista que o sistema leu
    depois = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]
    assert "data-escolhe-o-modelo" not in depois and "Modelo escolhido:" in depois and '<span class="quem">Sistema</span>' in depois
    assert pede()["statusCode"] == 200 and len(_gravadas(con)) == 1         # a segunda aba não escolhe outra vez


def test_quem_esta_sem_javascript_aperta_o_botao_e_volta_a_compra(compras, site, processo, pede):  # noqa: F811
    r = pede(pagina="1")
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith(f"/compra?processo={processo}")


def test_sem_nenhuma_igual_a_compra_segue_sem_modelo(con, compras, site, pede):  # noqa: F811
    assert pede()["statusCode"] == 200
    assert [(l["origem"], l["pelo_sistema"]) for l in _gravadas(con)] == [("sem_modelo", True)]


def test_a_de_outro_orgao_so_entra_com_o_documento_conferido(con, compras, site, pede):  # noqa: F811
    site.ligar_a_busca_de_fora()
    achadas = _de_fora((1, "igual", None, {"forma": None}), (2, "igual", None, {"forma": None}))
    chaves = [c["chave"] for c in achadas]
    site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": achadas, "reserva": []}}
    site.documentos = {}
    assert pede()["statusCode"] == 202 and _gravadas(con) == [] and site.adiantados      # ninguém abriu o documento ainda: a página pergunta de novo
    site.documentos = {chaves[0]: False, chaves[1]: True}
    assert pede()["statusCode"] == 200
    assert [(l["origem"], l["chave_compra"], l["orgao"]) for l in _gravadas(con)] == [("outro_orgao", chaves[1], "MUNICIPIO DE ITUIUTABA")]


def test_a_busca_que_nao_responde_nao_segura_a_compra_para_sempre(con, compras, site, pede):  # noqa: F811
    site.juiz("falha")
    assert pede()["statusCode"] == 202 and _gravadas(con) == []
    assert pede(desde=str(int(time.time() - modelo_sozinho.PACIENCIA_S - 1)))["statusCode"] == 200
    assert [l["origem"] for l in _gravadas(con)] == ["sem_modelo"]


def test_a_escolha_da_pessoa_vale_mais_que_a_do_sistema(con, compras, site, usuarios, processo, pede, monkeypatch):  # noqa: F811
    """A pessoa escolheu no meio da busca do sistema: a dela fica."""
    site.juiz(compras["cafe"])
    busca = site.fonte.tres_compras

    def no_meio(*a, **k):
        site.fonte.gravar_escolha(usuarios["saude"], processo, {"tipo": ETP, "origem": "contagem", "chave_compra": compras["leite"], "linhas": [compras["leite"]],
                                                                "mostradas": [compras["leite"]], "texto_buscado": "café", "so_o_documento": False})
        return busca(*a, **k)
    monkeypatch.setattr(site.fonte, "tres_compras", no_meio)
    assert pede()["statusCode"] == 200
    assert [(l["chave_compra"], l["pelo_sistema"]) for l in _gravadas(con)] == [(compras["leite"], False)]


def test_quem_nao_esta_com_a_vez_nao_dispara_a_escolha(con, compras, site, processo):  # noqa: F811
    site.entrar("central")
    corpo = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]
    assert "data-escolhe-o-modelo" not in corpo and "O sistema escolhe a compra que serve de modelo quando ela abrir esta página." in corpo
    r = tratar(site.fonte, "/compra", "POST", {"token": re.search(r'name="token" value="([^"]+)"', corpo)[1],
                                               "processo": str(processo), "acao": "modelo_sozinho", "desde": "0"}, site.sessao)
    assert r["statusCode"] == 200 and _gravadas(con) == []
