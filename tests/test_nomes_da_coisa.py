"""A compra entra na lista pelo nome da coisa (contato/nomes_da_coisa.py), com o usuário do ar no banco, e a lista sai em duas partes (27/12/2026)."""
from __future__ import annotations

import time

import pytest

from contato import compras_para_escolher as escolher, juiz_da_base_de_leitura as juiz, tela_compras_parecidas as parecidas
from tests.test_compras_para_escolher import TR, _compra, compras, con, usuarios  # noqa: F401

NOMES = {"poste": ["poste de concreto", "postes de iluminação"], "post": ["postagem", "poste"], "posted de concreto": ["poste de concreto"],
         "soro fisiológico": ["cloreto de sódio", "solução fisiológica"], "limpeza urbana": ["varrição de ruas", "coleta de lixo"]}


@pytest.fixture
def base(con):  # noqa: F811
    return {"correios": _compra(con, 11, "Contratação dos Correios para postagem de cartas"), "poste": _compra(con, 12, "Aquisição de poste de concreto para iluminação pública"),
            "sodio": _compra(con, 13, "Aquisição de cloreto de sódio 0,9% solução injetável"), "varricao": _compra(con, 14, "Serviço de varrição de ruas e praças"),
            "urbana": _compra(con, 15, "Contratação de limpeza urbana e capina"), "leite2": _compra(con, 16, "Aquisição de leite em pó")}


def _da_lista(con, usuarios, texto, **mais):  # noqa: F811
    return [(c["chave_compra"], c["digitada"]) for c in escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto=texto, **mais)["candidatas"]]


@pytest.mark.parametrize(("texto", "na_frente", "depois"), [("poste", ["poste"], []), ("post", [], ["poste"]), ("posted de concreto", ["poste"], []),
                                                             ("soro fisiológico", [], ["sodio"]), ("limpeza urbana", ["urbana"], ["varricao"])])
def test_o_nome_digitado_vem_na_frente_e_os_outros_nomes_completam(con, usuarios, base, texto, na_frente, depois):  # noqa: F811
    lista = _da_lista(con, usuarios, texto, nomes=NOMES[texto])
    assert [k for k, digitada in lista if digitada] == [base[n] for n in na_frente] or texto == "post"
    assert {k for k, _ in lista} == {base[n] for n in [*na_frente, *depois]} and base["correios"] not in dict(lista)
    assert _da_lista(con, usuarios, texto, so_o_digitado=True) == [c for c in lista if c[1]]      # sem os nomes, as da frente são as mesmas


def _listar(banco, em_partes=False, na_tela=None, prontos=True, relacoes=None, demora=0.0):
    perguntas = []

    def relacionar(objeto, compras_):
        perguntas.extend(c["chave"] for c in compras_)
        time.sleep(demora)
        return {"relacao": {c["chave"]: (relacoes or {}).get(c["chave"], juiz.PARECIDA) for c in compras_}, "custo_usd": 0.0}

    def nomes(espera=False):
        return {"nomes": ["outro"], "comum": None}
    nomes.prontos = lambda: prontos
    r = parecidas.listar(banco, 1, tipo=TR, objeto="poste", vetor=None, julgar=lambda o, c: {"escolha": None, "parecida": None, "votos": []}, nomes=nomes, relacionar=relacionar,
                         em_partes=em_partes, na_tela=na_tela)
    return r, perguntas


def _banco(digitadas, outras):
    todas = [{"chave_compra": k, "objeto": k, "linhas_da_mesma_compra": [k], "mesma_secretaria": False, "bate_por": "palavra", "digitada": k in digitadas, "documentos": {}} for k in [*digitadas, *outras]]

    def chamar(op, argumentos, **_):
        if op == "respostas_guardadas.ler":
            return {"respostas": {}}
        return {"candidatas": [dict(c, objeto_para_o_juiz=c["objeto"]) for c in todas if c["digitada"] or not argumentos.get("so_o_digitado")]}
    return chamar


def test_a_lista_sai_so_com_as_digitadas_e_se_completa_no_fim_sem_mexer_no_que_esta_na_tela():
    banco, chaves = _banco(["a", "b"], ["c", "d"]), lambda r: [c["chave_compra"] for c in r["compras"]]  # noqa: E731
    primeira, _ = _listar(banco, em_partes=True, prontos=False)
    assert chaves(primeira) == ["a", "b"] and primeira["falta_completar"]
    resto, perguntas = _listar(banco, na_tela=["a", "b"])
    assert chaves(resto) == ["a", "b", "c"] and not resto["falta_completar"] and "c" in perguntas and set(perguntas) <= {"c", "d"}      # as que já estão na tela não são perguntadas de novo
    assert chaves(_listar(banco)[0]) == ["a", "b", "c"]                                                             # com os nomes guardados, a mesma lista de uma vez só
    sem_digitada, _ = _listar(_banco([], ["c"]), em_partes=True, prontos=False)
    assert chaves(sem_digitada) == ["c"] and not sem_digitada["falta_completar"]                                    # nada tem a palavra: a busca espera os nomes
    nenhuma, _ = _listar(banco, em_partes=True, relacoes={"a": juiz.NENHUMA, "b": juiz.NENHUMA, "d": juiz.NENHUMA})
    assert chaves(nenhuma) == ["c"]


def test_a_lista_nao_espera_o_modelo_que_demora(monkeypatch):
    monkeypatch.setattr(parecidas, "PRAZO_DA_LISTA_S", 0.2)
    monkeypatch.setattr(parecidas, "PRAZO_MINIMO_DO_MODELO_S", 0.1)
    inicio = time.perf_counter()
    r, _ = _listar(_banco(["a", "b", "c"], []), demora=1.0)
    assert time.perf_counter() - inicio < 0.8 and len(r["compras"]) == 3 and r["relacoes"] == {}


def test_a_compra_que_as_duas_respostas_nao_confirmam_nao_aparece():
    """A régua é 9 em 10 mostradas (Ramon, 27/12/2026): a que uma resposta do modelo disse que serve e a outra disse que não fica fora, no nome inteiro, nos itens e na parte do nome."""
    from contato import tela_compras_parecidas as parecidas
    compra = lambda chave, por, **mais: {"chave_compra": chave, "bate_por": por, "digitada": True, **mais}  # noqa: E731
    lista = [compra("geladeira", "palavra"), compra("freezer", "itens", duvida=True), compra("fogao", "palavra", duvida=True), compra("cama", "palavra")]
    parecidas._as_que_servem(lista, {"geladeira": "parecida", "freezer": "parecida", "fogao": "parecida", "cama": "nenhuma"}, None, None)
    assert [c["serve"] for c in lista] == [True, False, False, False]
    sozinha = [compra("fogao", "parte", duvida=True)]
    parecidas._as_que_servem(sozinha, {"fogao": "parecida"}, None, None)
    assert [c["serve"] for c in sozinha] == [False]


def test_sem_o_nome_em_nenhum_titulo_a_busca_nao_traz_as_mais_perto_pelo_sentido():
    """Nas 60 buscas de 28/12/2026, das mais perto pelo sentido serviam 7 em 11. Sem elas a lista fica vazia, e a página traz as de outros órgãos."""
    from contato import nomes_da_coisa
    assert not hasattr(nomes_da_coisa, "SENTIDO")


def test_a_relacao_guardada_com_a_duvida_nao_se_pergunta_de_novo():
    """A segunda pessoa com o mesmo pedido lê a resposta do banco, com a dúvida junto, e o modelo não é pago outra vez."""
    import time

    from contato import tela_compras_parecidas as parecidas
    guardado, perguntas = {}, []

    def relacionar(objeto, compras):
        perguntas.append(compras[0]["chave"])
        return {"relacao": {"fogao": "parecida"}, "duvida": ["fogao"], "custo_usd": 0.0001}

    def uma_busca():
        guarda = type("Guarda", (), {"espera": True, "ler": lambda _, _a, chaves, _s=None: ({k: guardado[k] for k in chaves if k in guardado}, []), "soltar": lambda *_: None,
                                     "guardar": lambda _, _a, respostas: guardado.update(respostas)})()
        r = parecidas._Relacoes(relacionar, guarda, "geladeira")
        chegou = lambda ditas: "fogao" in ditas  # noqa: E731
        r.perguntar([{"chave": "fogao", "objeto": "aquisição de fogão"}], chegou)
        r.esperar(time.perf_counter() + 5, chegou)
        r.encerrar()
        return r
    primeira, segunda = uma_busca(), uma_busca()
    assert perguntas == ["fogao"] and primeira.custo_usd == 0.0001 and segunda.custo_usd == 0
    assert primeira.ditas == segunda.ditas == {"fogao": "parecida"} and primeira.duvidas == segunda.duvidas == {"fogao"}
