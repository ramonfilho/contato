"""As três compras que podem servir de modelo, na página em que a pessoa já está, com a melhor já escolhida (contato/modelo_em_tres.py)."""
import re
import threading
import time

import pytest

from contato import db, modelo_em_tres
from contato import tela_do_piloto as tela
from tests.test_compras_para_escolher import (  # noqa: F401
    compras,
    con,
    processo,
    site,
    usuarios,
)
from tests.test_tela_do_piloto import consultar, tratar

FRASE = "Falta escolher a compra que serve de modelo."


@pytest.fixture
def pede(site, processo):  # noqa: F811
    """O que a página faz sozinha assim que abre."""
    corpo = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]
    token = re.search(r'name="token" value="([^"]+)"', corpo)[1]
    return lambda acao="as_tres", rota="/compra", **mais: tratar(site.fonte, rota, "POST", {"token": token, "processo": str(processo), "acao": acao, **mais}, site.sessao)


def _gravadas(con):  # noqa: F811
    return [dict(l) for l in con.execute("SELECT * FROM escolha_da_compra_parecida ORDER BY id").fetchall()]


def _opcoes(html):
    """{valor: marcada} de cada opção, na ordem da tela."""
    return {m[1]: "checked" in m[0] for m in re.finditer(r'<input id="modelo-\d" type="radio" name="modelo_da_compra" value="([^"]+)"[^>]*>', html)}


def _selo(html):
    return re.search(r'name="lista_do_modelo" value="([^"]+)"', html)[1]


def test_as_tres_vem_com_a_melhor_escolhida_e_nada_se_grava_sem_a_pessoa(con, compras, site, processo, pede):  # noqa: F811
    antes = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]
    assert FRASE in antes and "data-as-tres" in antes and "está escolhendo" not in antes
    site.juiz(compras["cafe"])
    r = pede()
    opcoes = _opcoes(r["body"])
    assert r["statusCode"] == 200 and len(opcoes) == 4 and list(opcoes)[0] == compras["cafe"] and list(opcoes)[-1] == "sem_modelo"
    assert [k for k, marcada in opcoes.items() if marcada] == [compras["cafe"]] and "Mesma coisa que o pedido" in r["body"]
    assert _gravadas(con) == []                                             # mostrar não é escolher


def test_quem_concorda_grava_no_mesmo_clique_do_complete_o_pedido(con, compras, site, processo, pede, usuarios):  # noqa: F811
    site.juiz(compras["cafe"])
    with db.escrever(con):          # sem o cargo e a matrícula de quem pede, a página pergunta antes de seguir
        con.execute("UPDATE usuario SET cargo = 'Gerente', matricula = '77' WHERE id = %s", (usuarios["saude"],))
    completar = consultar(site.fonte, "/completar", f"processo={processo}", site.sessao)["body"]
    assert "data-as-tres" in completar
    html = pede()["body"]
    r = pede("confirmar", "/completar", lista_do_modelo=_selo(html), modelo_da_compra=compras["cafe"], motivo="Falta café.", data="31/12/2099", prioridade="alta", vinculo="", endereco="Rua Dois, 225", prazo_dias="10",
             plano="fora", dotacao="registro", partes="1")
    assert r["statusCode"] == 303, re.findall(r"Nada foi gravado[^<]*", r["body"])
    [linha] = _gravadas(con)
    assert (linha["origem"], linha["chave_compra"], linha["sugerida"], linha["vale_para"], linha["usuario_id"]) == ("contagem", compras["cafe"], compras["cafe"], "compra", usuarios["saude"])
    assert len(linha["mostradas"]) == 3                                     # o Trocar abre a mesma lista
    depois = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]
    assert FRASE not in depois and "Modelo escolhido:" in depois and "É uma compra antiga" in depois.split('id="modelo-da-compra"')[1]
    assert "data-as-tres" not in consultar(site.fonte, "/completar", f"processo={processo}", site.sessao)["body"]      # quem volta para mudar um dado não escolhe de novo
    assert pede()["body"] == ""


def test_a_parecida_vem_escolhida_e_a_frase_diz_que_nao_e_igual(con, compras, site, pede):  # noqa: F811
    site.juiz(None, parecida=compras["cha"])
    html = pede()["body"]
    assert [k for k, marcada in _opcoes(html).items() if marcada] == [compras["cha"]] and modelo_em_tres.FRASES["parecida"] in html and "Parecida com o pedido" in html


def test_quando_nenhuma_tem_relacao_nada_vem_escolhido(con, compras, site, processo, pede):  # noqa: F811
    site.juiz(None)
    html = pede()["body"]
    assert not any(_opcoes(html).values()) and len(_opcoes(html)) == 4 and "sem_modelo" in _opcoes(html)          # seguir sem modelo só vem marcado para quem já escolheu assim
    r = pede("escolher_o_modelo", lista_do_modelo=_selo(html), modelo_da_compra="sem_modelo")
    assert r["statusCode"] == 303 and f"/compra?processo={processo}&feito=modelo" in r["headers"]["location"]
    seguinte = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]          # sem outro clique, o quadro que confirma a forma e manda escrever o estudo
    assert "Antes de escrever o estudo técnico, confirme" in seguinte and 'value="confirmar_e_escrever"' in seguinte and FRASE not in seguinte
    assert [(l["origem"], l["chave_compra"]) for l in _gravadas(con)] == [("sem_modelo", None)]


def test_a_ia_que_nao_responde_em_5_segundos_da_a_lista_por_palavras_sem_aviso_e_sem_nenhuma_escolhida(con, compras, site, pede, monkeypatch):  # noqa: F811
    solta = threading.Event()
    monkeypatch.setattr(tela, "julgar_candidatas", lambda *_: solta.wait(30))
    monkeypatch.setattr(tela, "vetor_do_pedido", lambda *_: solta.wait(30))
    try:
        inicio = time.monotonic()
        r = pede()
        assert time.monotonic() - inicio < modelo_em_tres.PRAZO_S == 5.0 and r["statusCode"] == 200
    finally:
        solta.set()
    opcoes = _opcoes(r["body"])
    assert len(opcoes) == 4 and not any(opcoes.values()) and _gravadas(con) == []
    assert not re.search(r"tente|erro|não respondeu|falhou|indispon", re.sub(r"<[^>]+>", " ", r["body"]), re.I)
    # quem segue sem escolher nenhuma não perde a compra: a página pergunta de novo, com a frase no lugar
    volta = pede("escolher_o_modelo", lista_do_modelo=_selo(r["body"]))
    assert volta["statusCode"] == 400 and modelo_em_tres.FALTA_ESCOLHER in volta["body"] and "data-as-tres" in volta["body"] and _gravadas(con) == []


def test_o_banco_que_nao_responde_nao_segura_a_pessoa_nem_escolhe_por_ela(con, compras, site, pede, monkeypatch):  # noqa: F811
    solta = threading.Event()
    monkeypatch.setattr(site.fonte, "tres_compras", lambda *a, **k: solta.wait(30))
    try:
        inicio = time.monotonic()
        assert pede()["statusCode"] == 202 and time.monotonic() - inicio < 5
    finally:
        solta.set()
    assert _gravadas(con) == []


def test_a_troca_da_pessoa_vale_e_guarda_o_que_a_ia_tinha_sugerido(con, compras, site, pede):  # noqa: F811
    site.juiz(compras["cafe"])
    html = pede()["body"]
    assert pede("escolher_o_modelo", lista_do_modelo=_selo(html), modelo_da_compra=compras["leite"])["statusCode"] == 303
    assert [(l["chave_compra"], l["sugerida"]) for l in _gravadas(con)] == [(compras["leite"], compras["cafe"])]
    marcada = pede(escolhida=compras["leite"])                              # e depois de escolher não há mais o que perguntar
    assert marcada["statusCode"] == 200 and marcada["body"] == ""


def test_a_lista_de_outra_compra_ou_mexida_nao_grava(con, compras, site, pede):  # noqa: F811
    site.juiz(compras["cafe"])
    selo = _selo(pede()["body"])
    for campos in ({"lista_do_modelo": selo[:-4] + "AAAA", "modelo_da_compra": compras["cafe"]}, {"lista_do_modelo": selo, "modelo_da_compra": compras["obra"] + "9"}, {"modelo_da_compra": compras["cafe"]}):
        assert pede("escolher_o_modelo", **campos)["statusCode"] == 400
    assert _gravadas(con) == []


def test_quem_nao_esta_com_a_vez_nao_ve_as_tres(compras, site, processo):  # noqa: F811
    site.entrar("central")
    corpo = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]
    assert "data-as-tres" not in corpo and "Ela escolhe a compra que serve de modelo" in corpo


def test_o_que_a_ia_disse_fica_guardado_e_na_linha_do_registro(compras, site, pede, capsys):  # noqa: F811
    """A medida da IA precisa do que ela disse, do que custou e do que a pessoa fez."""
    site.juiz(compras["cafe"])
    pede()
    linha = next(l for l in capsys.readouterr().out.splitlines() if "compras parecidas:" in l and "as_tres" in l)
    assert '"modelo_disse": "escolheu"' in linha and "custo_usd" in linha


def test_seguir_sem_modelo_antes_de_a_lista_chegar_deixa_o_pedido_completo(con, compras, site, processo, pede, usuarios):  # noqa: F811
    """Ramon, 02/01/2027: "modelo não impede o pedido de ficar completo". O sim à pergunta grava a escolha, e nenhuma tela mostra pendência por causa dela."""
    from contato import documento_em_pdf, etapas_da_compra, falta_no_pedido
    from contato.tela_do_documento import _do_pedido
    with db.escrever(con):
        con.execute("UPDATE usuario SET cargo = 'Gerente', matricula = '77' WHERE id = %s", (usuarios["saude"],))
    tudo = {"motivo": "Falta café para as unidades.", "data": "31/12/2099", "endereco": "Rua Dois, 225", "prazo_dias": "10", "plano": "fora", "dotacao": "registro", "partes": "1"}
    assert pede("confirmar", "/completar", modelo_da_compra="sem_modelo", **tudo)["statusCode"] == 303
    [linha] = _gravadas(con)
    assert (linha["origem"], linha["chave_compra"], linha["usuario_id"]) == ("sem_modelo", None, usuarios["saude"])
    compra = site.fonte.compra(usuarios["saude"], processo)
    assert falta_no_pedido.falta(compra) == [] and etapas_da_compra.situar(compra)["etapa"] == "estudo-tecnico"
    painel = consultar(site.fonte, "/compras", f"processo={processo}&painel=etapas", site.sessao)["body"]
    for slug in ("pedido", "modelo"):
        assert f'id="etapa-{processo}-{slug}" class="feita"' in painel, slug
    for tela_ in (painel, consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"], consultar(site.fonte, "/completar", f"processo={processo}", site.sessao)["body"]):
        assert FRASE not in tela_ and "Falta preencher" not in tela_
    assert documento_em_pdf.o_que_segura(compra, "pedido", _do_pedido(compra)) == []          # o papel sai


def test_na_pagina_da_compra_sem_modelo_as_tres_ficam_a_vista_e_o_botao_troca(con, compras, site, processo, pede, usuarios):  # noqa: F811
    """Ramon, 02/01/2027: na etapa 3, o quadro dizia só "Nenhuma", mesmo para a escolha gravada antes de a página nova existir."""
    site.juiz(compras["cafe"])
    site.fonte.gravar_escolha(usuarios["saude"], processo, {"tipo": "estudo_tecnico", "origem": "sem_modelo", "mostradas": [], "texto_buscado": "café"})
    quadro = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"].split('id="modelo-da-compra"')[1].split("</section>")[0]
    assert "data-as-tres" in quadro and "Usar a compra marcada como modelo" in quadro and 'value="escolher_o_modelo"' in quadro
    html = pede(escolhida="sem_modelo")["body"]
    assert "porque você escolheu seguir assim" in html and len(_opcoes(html)) == 4
    assert pede("escolher_o_modelo", lista_do_modelo=_selo(html), modelo_da_compra=compras["cafe"])["statusCode"] == 303
    assert [l["origem"] for l in _gravadas(con)] == ["sem_modelo", "contagem"]
    depois = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"].split('id="modelo-da-compra"')[1].split("</section>")[0]
    assert "data-as-tres" not in depois and "É uma compra antiga" in depois


def test_o_nome_curto_do_modelo_diz_o_que_foi_comprado():
    from contato.tela_da_compra import titulo_do_modelo
    for inteiro, curto in (("[Portal de Compras Públicas] - Registro de Preços para futura e eventual aquisição de Café Tipo Gourmet, pacote de 500g, com a finalidade de atender", "Café Tipo Gourmet, pacote de 500g"),
                           ("CONTRATAÇÃO DE EMPRESA(S) ESPECIALIZADA(S) NO FORNECIMENTO DE PRODUTOS ODONTOLÓGICOS PARA ATENDER A REDE SUS", "Produtos odontológicos"), ("Registro de preços", "Registro de preços"), ("", "")):
        assert titulo_do_modelo(inteiro) == curto
