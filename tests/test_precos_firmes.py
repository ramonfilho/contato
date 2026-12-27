"""A mesma compra com a mesma base dá sempre o mesmo valor, a procura não vai ao banco à toa e a mesma pergunta ao modelo se paga uma vez só (27/12/2026).
Toda operação roda com o usuário do ar (tests/conftest.py, operacoes_com_o_usuario_do_ar)."""
from __future__ import annotations

import itertools

from contato import busca_de_precos, pesquisa_de_precos, preparo_dos_precos
from tests.test_compra_em_andamento import banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import abrir, carregar, preco
from tests.test_preparo_dos_precos import compra, modelo, no_banco, preparar  # noqa: F401


def _valor(quem, numero):  # noqa: F811
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=numero)["itens"]
    return item["unitario"], [p["id"] for p in item["precos"] if p["usa"]]


def test_a_mesma_compra_pesquisada_de_novo_da_o_mesmo_valor_mesmo_com_o_modelo_respondendo_outra_coisa(banco, quem, compra):  # noqa: F811
    assert preparar(quem, compra, modelo(outro=("INFANTIL",)))["faltam"] == 0
    outra, vezes = abrir(quem), []
    assert preparar(quem, outra, modelo(outro=("DOBRAVEL",), vezes=vezes))["faltam"] == 0
    assert _valor(quem, outra) == _valor(quem, compra) and vezes == []
    # a compra nova que entra na base é a única perguntada
    carregar(banco, preco(6, 530.0, descricao="CADEIRA DE RODAS DOBRAVEL EM ALUMINIO"))
    terceira = abrir(quem)
    preparar(quem, terceira, modelo(vezes=vezes))
    assert vezes == ["disabled"] and set(_valor(quem, compra)[1]) < set(_valor(quem, terceira)[1])


def test_as_duas_paginas_abertas_juntas_pagam_a_conferencia_uma_vez(quem, compra):  # noqa: F811
    pagas, segunda, primeira_vez = [], [], itertools.count()
    responde = modelo(outro=("INFANTIL",))

    def da_outra_pagina(chave, corpo):
        pagas.append("segunda")
        return responde(chave, corpo)

    def chamada(chave, corpo):
        pagas.append("primeira")
        if "Compras:" in corpo["messages"][0]["content"] and next(primeira_vez) == 0:
            segunda.append(preparar(quem, compra, da_outra_pagina))
        return responde(chave, corpo)
    assert preparar(quem, compra, chamada)["prontos"] == 1
    assert "segunda" not in pagas and segunda == [{"prontos": 0, "faltam": 1, "esperando": 1, "custo_usd": 0.0}]
    assert preparar(quem, compra, da_outra_pagina)["faltam"] == 0 and "segunda" not in pagas


def test_a_chamada_que_falha_solta_a_vez_para_a_seguinte(quem, compra):  # noqa: F811
    from contato import juiz_da_base_de_leitura as juiz

    def fora_do_ar(_chave, _corpo):
        raise juiz.ErroDoJuiz("HTTP 529")
    assert preparar(quem, compra, fora_do_ar)["faltam"] == 1
    assert preparar(quem, compra, modelo())["prontos"] == 1


def test_a_procura_de_um_item_vai_ao_banco_no_maximo_cinco_vezes(banco, quem, compra):  # noqa: F811
    idas = []

    class Conta:
        def execute(self, sql, valores=()):
            if "@@" in sql:
                idas.append(sql)
            return banco.execute(sql, valores)
    achadas = busca_de_precos.achar(Conta(), "cadeira de rodas dobravel em aco reforcado com apoio regulavel", "unidade", pesquisa_de_precos._hoje(), 2.0)
    assert sum(p["usa"] for p in achadas) == 3 and len(idas) <= 5


def test_a_compra_grande_nao_passa_do_prazo_e_a_chamada_seguinte_termina(quem, compra, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pesquisa_de_precos, "PROCURA_POR_VEZ_S", 0.0)
    itens = [{"tipo": None, "codigo": None, "quantidade": "1", "texto": f"cadeira de rodas {n}", "unidade": "unidade"} for n in range(3)]
    grande = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=itens)["id"]
    faltam = [sum(i["falta"] == "sem_pesquisa" for i in certo("precos.ler", usuario_id=quem["saude"], processo_id=grande)["itens"]) for _ in range(3)]
    assert faltam == [2, 1, 0]


def test_outra_secretaria_com_o_mesmo_item_nao_paga_nenhum_julgamento(quem, compra):  # noqa: F811
    preparar(quem, compra, modelo(outro=("INFANTIL",)))
    item, vezes = {"tipo": None, "codigo": None, "quantidade": "7", "texto": "Cadeira  de RODAS", "unidade": "Unidade"}, []
    dela = certo("pedido.abrir", usuario_id=quem["obras"], secretaria="obras", itens=[item])["id"]
    r = preparo_dos_precos.preparar(no_banco, quem["obras"], dela, "chave", modelo(outro=("DOBRAVEL",), vezes=vezes))
    assert r["prontos"] == 1 and vezes == []
    (visto,) = certo("precos.ler", usuario_id=quem["obras"], processo_id=dela)["itens"]
    assert visto["unitario"] == _valor(quem, compra)[0]
