"""O que o sistema sugeriu no Novo pedido e o que a pessoa escolheu, lidos do que já fica gravado (contato/sugestao_e_escolha.py). O modelo é de mentira, e o resto é o caminho da tela."""
from __future__ import annotations

import html
import re

import pytest

from contato import escolha_do_item
from contato import juiz_da_base_de_leitura as juiz
from contato import sugestao_e_escolha as leitura
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_pedido_pelo_catalogo import (  # noqa: F401 - as fixtures do pedido
    CHAVES,
    con,
    fonte,
    sessao_de,
    tok,
    tratar,
)

CATALOGO = {c: {"tipo": "material", "codigo": c, "descricao": d} for c, d in ((1001, "PAPEL SULFITE A4 BRANCO 75 G"), (1002, "PAPEL TOALHA INTERFOLHA"), (1003, "CANETA ESFEROGRAFICA AZUL"))}
CATALOGO[2001] = {"tipo": "servico", "codigo": 2001, "descricao": "SERVICO DE LIMPEZA PREDIAL"}


@pytest.fixture
def modelo(monkeypatch):
    """texto: os códigos que o modelo devolve, em ordem. Texto fora daqui não tem item nenhum."""
    respostas: dict[str, tuple[int, ...]] = {}

    def escolher(texto, *_, **__):
        if texto not in respostas:
            raise escolha_do_item.EscolhaIndisponivel("nenhum item para escolher")
        return {"itens": [CATALOGO[c] for c in respostas[texto]], "por": "escolha", "sem_ia": None, "duvidou": False, "a_vista": [], "medida": None, "custo": 0}
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave")
    monkeypatch.setattr(escolha_do_item, "escolher", escolher)
    return respostas


def _na_tela(fonte, sessao, texto, **campos):  # noqa: F811
    """A linha que a página mostra: a consulta e, em seguida, a escolha do modelo."""
    manda = lambda acao: tratar(fonte, "/pedido", "POST", {"token": tok(sessao), "acao": acao, "n": "1", "t": texto, **campos}, sessao=sessao)["body"]
    consulta = manda("linha")
    return consulta if campos else manda("escolher") or consulta


def _campo(corpo, nome):
    return html.unescape(re.search(rf'name="{nome}_1" value="([^"]*)"', corpo)[1])


def _abre(fonte, sessao, texto, corpo, item=None, **mais):  # noqa: F811
    """O Abrir pedido com o item que já estava na linha ou, com `item`, com o que a pessoa escolheu."""
    marcado = re.search(r'value="([^"]*)" selected', corpo)
    campos = {"token": tok(sessao), "acao": "abrir", "t_1": texto, "n_1": "2", "a_1": mais.get("b_1") or texto, "i_1": item or (marcado[1] if marcado else _campo(corpo, "i")),
              "c_1": tela.DA_PESSOA + texto if item else _campo(corpo, "c"), **mais}
    r = tratar(fonte, "/pedido", "POST", campos, sessao=sessao)
    assert r["statusCode"] == 303, r["body"][:300]


def _ler(con, quem="central"):  # noqa: F811
    from contato import acesso_do_piloto
    return compras_banco.executar(con, "pedido.sugestoes", {"usuario_id": acesso_do_piloto.autenticar(con, f"{quem}@teste.invalid", CHAVES[quem]).id})["linhas"]


def test_as_quatro_escolhas_da_pessoa_se_leem_do_que_ja_fica_gravado(fonte, con, modelo):  # noqa: F811
    saude = sessao_de(fonte, "saude")
    modelo |= {"papel sulfite": (1001, 1002, 1003), "papel toalha": (1002, 1001, 1003), "caneta azul": (1003, 1001)}
    _abre(fonte, saude, "papel sulfite", _na_tela(fonte, saude, "papel sulfite"))                                   # aceitou a primeira
    _abre(fonte, saude, "papel toalha", _na_tela(fonte, saude, "papel toalha"), item="material:1003")               # a terceira da lista
    _na_tela(fonte, saude, "caneta azul")
    outro = _na_tela(fonte, saude, "caneta azul", p="limpeza predial")                                              # procurou outro item
    assert 'value="servico:2001"' in outro
    _abre(fonte, saude, "caneta azul", outro, item="servico:2001", b_1="limpeza predial")
    _abre(fonte, saude, "starship", _na_tela(fonte, saude, "starship"), item="nenhum")                              # o que o catálogo não tem
    assert [(l["texto"], l["sugeridos"], l["escolhido"], l["posicao"], l["como"]) for l in _ler(con)] == [
        ("papel sulfite", ["material:1001", "material:1002", "material:1003"], "material:1001", 1, leitura.PRIMEIRA),
        ("papel toalha", ["material:1002", "material:1001", "material:1003"], "material:1003", 3, leitura.OUTRA_DA_LISTA),
        ("caneta azul", ["material:1003", "material:1001"], "servico:2001", None, leitura.FORA_DA_LISTA),
        ("starship", [], None, None, leitura.SEM_ITEM)]


def test_cada_secretaria_le_so_as_linhas_dela(fonte, con, modelo):  # noqa: F811
    modelo["papel sulfite"] = (1001, 1002)
    for quem in ("saude", "educacao"):
        sessao = sessao_de(fonte, quem)
        _abre(fonte, sessao, "papel sulfite", _na_tela(fonte, sessao, "papel sulfite"))
    todas = _ler(con)
    assert len(todas) == 2 and [_ler(con, q) for q in ("saude", "educacao")] == [[todas[0]], [todas[1]]]


def test_a_lista_que_a_pessoa_nao_viu_nao_conta(fonte, con, modelo):  # noqa: F811
    """A IA não respondeu a uma pessoa, e outra perguntou o mesmo depois. E a lista que o programa do Mac trocou depois de o pedido abrir."""
    saude = sessao_de(fonte, "saude")
    modelo["papel sulfite"] = (1001, 1002)
    _abre(fonte, saude, "papel sulfite", _na_tela(fonte, saude, "papel sulfite"))
    _abre(fonte, saude, "papel sulfite", _na_tela(fonte, saude, "papel sulfite"), item="material:1002", f_1="cheia")
    assert [(l["como"], l["sugeridos"], l["sem_ia"]) for l in _ler(con)] == [(leitura.PRIMEIRA, ["material:1001", "material:1002"], None), (leitura.SEM_IA, [], "cheia")]
    con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = now() + interval '1 hour'")
    assert [l["como"] for l in _ler(con)] == [leitura.SEM_LISTA, leitura.SEM_IA]


def test_o_pedido_editado_depois_conta_o_item_da_abertura(fonte, con, modelo):  # noqa: F811
    from contato import acesso_do_piloto
    saude, eu = sessao_de(fonte, "saude"), acesso_do_piloto.autenticar(con, "saude@teste.invalid", CHAVES["saude"]).id
    modelo["papel sulfite"] = (1001, 1002)
    _abre(fonte, saude, "papel sulfite", _na_tela(fonte, saude, "papel sulfite"))
    antes = _ler(con)
    novo = {"tipo": "material", "codigo": 1002, "quantidade": "2", "texto": "papel sulfite", "unidade": "unidade", "escolha": {"por": "pessoa", "para": "papel sulfite"}, "item_id": antes[0]["item_id"]}
    assert fonte.trocar_item(eu, antes[0]["processo_id"], [novo], 0) == {"trocou": 1}
    assert con.execute("SELECT codigo FROM item_do_pedido").fetchone()["codigo"] == 1002 and _ler(con) == antes and antes[0]["posicao"] == 1
