"""A compra entra na lista pelo nome da coisa (contato/nomes_da_coisa.py), com o usuário do ar no banco, e a lista sai em duas partes (27/12/2026)."""
from __future__ import annotations

import json
import time

import pytest

from contato import base_de_leitura, compras_para_escolher as escolher, juiz_da_base_de_leitura as juiz, nomes_da_coisa, tela_compras_parecidas as parecidas
from contato.nomes_da_coisa import PERTO
from tests.test_compras_para_escolher import TR, _compra, compras, con, usuarios  # noqa: F401

NOMES = {"poste": ["poste de concreto", "postes de iluminação"], "post": ["postagem", "poste"], "posted de concreto": ["poste de concreto"],
         "soro fisiológico": ["cloreto de sódio", "solução fisiológica"], "limpeza urbana": ["varrição de ruas", "coleta de lixo"]}


@pytest.fixture
def base(con):  # noqa: F811
    return {"correios": _compra(con, 11, "Contratação dos Correios para postagem de cartas"), "poste": _compra(con, 12, "Aquisição de poste de concreto para iluminação pública"),
            "sodio": _compra(con, 13, "Aquisição de cloreto de sódio 0,9% solução injetável"), "varricao": _compra(con, 14, "Serviço de varrição de ruas e praças"),
            "urbana": _compra(con, 15, "Contratação de limpeza urbana e capina"), "leite2": _compra(con, 16, "Aquisição de leite em pó")}


def _da_lista(con, usuarios, texto, **mais):  # noqa: F811
    """As que têm o nome da coisa. As outras estão na lista só por serem as mais perto do pedido, e o modelo é quem diz se alguma delas aparece."""
    lista = escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto=texto, **mais)["candidatas"]
    assert [c["numero"] for c in lista] == list(range(1, len(lista) + 1)) and not any(c["digitada"] for c in lista if c["bate_por"] == PERTO)
    return [(c["chave_compra"], c["digitada"]) for c in lista if c["bate_por"] != PERTO]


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


def test_a_lista_com_as_digitadas_ja_e_a_final_e_o_pedido_do_resto_nao_mexe_no_que_esta_na_tela():
    banco, chaves = _banco(["a", "b"], ["c", "d"]), lambda r: [c["chave_compra"] for c in r["compras"]]  # noqa: E731
    primeira, _ = _listar(banco, em_partes=True, prontos=False)
    assert chaves(primeira) == ["a", "b"] and not primeira["falta_completar"]          # até 31/12/2026 a página pedia o resto, e a lista só ficava inteira depois dos 3 segundos
    resto, perguntas = _listar(banco, na_tela=["a", "b"])
    assert chaves(resto) == ["a", "b", "c"] and not resto["falta_completar"] and "c" in perguntas and set(perguntas) <= {"c", "d"}      # as que já estão na tela não são perguntadas de novo
    assert chaves(_listar(banco)[0]) == ["a", "b", "c"]                                                             # com os nomes guardados, a mesma lista de uma vez só
    sem_digitada, _ = _listar(_banco([], ["c"]), em_partes=True, prontos=False)
    assert chaves(sem_digitada) == ["c"] and not sem_digitada["falta_completar"]                                    # nada tem a palavra: a lista com os outros nomes já vem no primeiro pedido
    assert chaves(_listar(_banco([], ["c"]))[0]) == ["c"]
    nenhuma, _ = _listar(banco, em_partes=True, relacoes={"a": juiz.NENHUMA, "b": juiz.NENHUMA, "d": juiz.NENHUMA})
    assert chaves(nenhuma) == ["c"]


def test_a_lista_nao_espera_o_modelo_que_demora(monkeypatch):
    """A que tem o nome inteiro no título aparece sem a relação, e a etiqueta dela vem depois."""
    monkeypatch.setattr(parecidas, "PRAZO_DO_RESTO_S", 0.2)
    monkeypatch.setattr(parecidas, "PRAZO_MINIMO_DO_MODELO_S", 0.1)
    inicio = time.perf_counter()
    r, _ = _listar(_banco(["a", "b", "c"], []), demora=1.0)
    assert time.perf_counter() - inicio < 0.8 and len(r["compras"]) == 3 and r["relacoes"] == {}


def test_a_compra_que_as_duas_respostas_nao_confirmam_nao_aparece():
    """A régua é 9 em 10 mostradas (Ramon, 27/12/2026): a que uma resposta do modelo disse que serve e a outra disse que não fica fora, no nome inteiro, nos itens e na parte do nome."""
    lista = [_compra_da_lista("geladeira"), _compra_da_lista("freezer", "itens"), _compra_da_lista("fogao"), _compra_da_lista("cama"), _compra_da_lista("forno", "parte")]
    ditas = {"geladeira": "parecida", "freezer": "parecida", "fogao": "parecida", "cama": "nenhuma", "forno": "parecida"}
    for todas in ({}, {"iguais": [[], [], []], "parecidas": [["geladeira", "freezer", "fogao"]] * 3}):      # sem e com a resposta da pergunta que lista todas
        assert _aparecem(lista, ditas=ditas, duvidas=("freezer", "fogao", "forno"), todas=todas) == ["geladeira"]


def _compra_da_lista(chave, por="palavra"):
    return {"chave_compra": chave, "linhas_da_mesma_compra": [chave], "bate_por": por, "digitada": por != PERTO}


def _aparecem(lista, curta=True, aponta=None, todas=None, ditas=None, duvidas=()):
    relacoes = parecidas._Relacoes(None, None, "geladeira")
    relacoes.ditas, relacoes.duvidas = ditas or {}, set(duvidas)
    return [c["chave_compra"] for c in parecidas._Concordancia(lista, curta, aponta or {}, todas or {}, relacoes).as_primeiras(lista, 9)[0]]


def test_a_que_esta_so_perto_do_pedido_precisa_ser_apontada_e_nenhuma_resposta_pode_negar():
    """Nas 60 buscas de 28/12/2026, das mais perto pelo sentido serviam 7 em 11. A que não tem o nome só aparece na busca curta quando a pergunta que aponta a mais próxima a diz."""
    lista, aponta = [_compra_da_lista("freezer", PERTO), _compra_da_lista("cama", PERTO)], {"escolha": None, "parecida": "freezer", "votos": ["parecida freezer"] * 3}
    iguais = lambda n: {"iguais": [["freezer"]] * n + [[]] * (3 - n), "parecidas": [[], [], []]}  # noqa: E731
    assert _aparecem(lista, aponta=aponta, todas=iguais(2)) == ["freezer"]
    assert _aparecem(lista, aponta=aponta, todas=iguais(1)) == []                                                   # uma resposta só não basta
    assert _aparecem(lista, aponta=aponta, todas=iguais(1), ditas={"freezer": "parecida"}) == ["freezer"]           # com a relação a favor, basta
    assert _aparecem(lista, aponta=aponta, todas=iguais(3), ditas={"freezer": "nenhuma"}) == []
    assert _aparecem(lista, aponta=aponta, todas=iguais(3), ditas={"freezer": "parecida"}, duvidas=["freezer"]) == []
    assert _aparecem(lista, aponta={"escolha": None, "votos": ["nenhuma"] * 3}, todas=iguais(3), ditas={"freezer": "igual"}) == []


def test_num_pedido_comprido_vale_a_maioria_das_respostas_e_a_apontada_vem_na_frente():
    lista = [_compra_da_lista(k, por) for k, por in (("a", "palavra"), ("b", PERTO), ("c", "itens"), ("d", PERTO))]
    todas = {"iguais": [["a", "b"], ["b"], ["a", "c"]], "parecidas": [["d"], ["d"], []]}
    assert _aparecem(lista, False, {"escolha": None, "parecida": "d", "votos": ["parecida d", "parecida d", "nenhuma"]}, todas) == ["d", "a", "b"]
    assert _aparecem(lista, False, {"escolha": "b", "votos": ["igual b"] * 3}, todas) == ["b", "a"]                  # a c só tem uma resposta, e a d ninguém apontou
    assert _aparecem(lista, False, {"escolha": "b", "votos": ["igual b"] * 3}) == ["b"]                              # sem a segunda pergunta, vale a apontada


def test_as_duas_procuras_viram_uma_lista_so_e_cada_compra_entra_uma_vez():
    perto = [{"chave_compra": k, "numero": n} for n, k in enumerate("abc", 1)]
    pelos_nomes = [{"chave_compra": k, "numero": n, "bate_por": "itens", "digitada": k == "d", "item": f"item {k}"} for n, k in enumerate("db", 1)]
    juntas = base_de_leitura._juntar_as_procuras(perto, pelos_nomes)
    assert [(c["numero"], c["chave_compra"], c["bate_por"], c["digitada"], c.get("item")) for c in juntas] == [
        (1, "a", PERTO, False, None), (2, "b", "itens", False, "item b"), (3, "c", PERTO, False, None), (4, "d", "itens", True, "item d")]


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
        parecidas._esperar([], r, time.perf_counter() + 5, lambda: chegou(r.ditas))
        r.encerrar()
        return r
    primeira, segunda = uma_busca(), uma_busca()
    assert perguntas == ["fogao"] and primeira.custo_usd == 0.0001 and segunda.custo_usd == 0
    assert primeira.ditas == segunda.ditas == {"fogao": "parecida"} and primeira.duvidas == segunda.duvidas == {"fogao"}


def test_na_busca_curta_o_modelo_le_20_compras_antes_as_que_tem_o_nome():
    """O gasto da busca curta: com a lista inteira, a mais cara passava de 1 centavo de dólar (28/12/2026)."""
    from contato import base_de_leitura, nomes_da_coisa
    juntas = [{"chave_compra": n, "numero": n + 1, "objeto": "[Portal de Compras Públicas] - " + "x" * 400, "bate_por": nomes_da_coisa.PERTO if n < 20 else nomes_da_coisa.PALAVRA} for n in range(25)]
    lidas = base_de_leitura._as_que_o_modelo_le(juntas)
    assert [c["chave_compra"] for c in lidas] == [*range(15), *range(20, 25)] and [c["numero"] for c in lidas] == list(range(1, 21)) and {c["objeto"] for c in lidas} == {"x" * 210}      # 4.200 letras na lista inteira
    assert nomes_da_coisa.busca_curta("poste de concreto para a rua") and not nomes_da_coisa.busca_curta("poste de concreto armado para a rua")


def test_o_item_com_acento_e_achado_e_uma_vez_basta(con):
    """Até 28/12/2026 o nome era procurado sem acento num texto com acento, e a coisa que o contrato escreve uma vez só não contava: 7 de 25 buscas vazias tinham a compra num item."""
    from contato import nomes_da_coisa
    from tests.test_base_de_leitura import MUNICIPIO, TR as TIPO, _compra_com_partes, _parte
    _compra_com_partes(con, MUNICIPIO, 71, "Mobiliário para as escolas", _parte(TIPO, 1, ["ITEM 4: CADEIRA DE ESCRITÓRIO GIRATÓRIA UN 30 R$ 410,00"]))
    _compra_com_partes(con, MUNICIPIO, 72, "Serviço de limpeza", _parte(TIPO, 1, ["O posto terá mesa, armário e cadeira de escritório para o vigia."]))
    achadas = nomes_da_coisa.nos_itens(con, ["cadeira de escritorio"], [f"{MUNICIPIO}-1-000071/2026", f"{MUNICIPIO}-1-000072/2026"])
    assert list(achadas) == [f"{MUNICIPIO}-1-000071/2026"]
    por, item = achadas[f"{MUNICIPIO}-1-000071/2026"]
    assert por == nomes_da_coisa.ITENS and item.startswith("CADEIRA DE ESCRITÓRIO")


def test_o_pedaco_de_item_com_as_palavras_fora_de_ordem_entra_so_na_busca_curta(con, usuarios):  # noqa: F811
    """31/12/2026: de 21 buscas curtas sem compra que servisse, 10 tinham uma na base, e o documento a escreve com outra ordem ou com palavras no meio."""
    from contato import nomes_da_coisa
    from tests.test_base_de_leitura import MUNICIPIO, TR as TIPO, _compra_com_partes, _parte
    _compra_com_partes(con, MUNICIPIO, 73, "Apoio às festas da cidade", _parte(TIPO, 1, ["O lote traz: estrutura com tenda piramidal branca, 4 x 4 m. Quantidade: 15 unidades"]))
    _compra_com_partes(con, MUNICIPIO, 74, "Serviço de limpeza", _parte(TIPO, 1, ["O vigia fica na tenda da entrada durante o dia, sem outra tarefa. " + "Texto comum do contrato. " * 30]))
    com, sem = f"{MUNICIPIO}-1-000073/2026", f"{MUNICIPIO}-1-000074/2026"
    achadas = nomes_da_coisa.nos_itens(con, ["locação de tendas"], [com, sem], com_trechos=True)
    assert list(achadas) == [com] and achadas[com][0] == nomes_da_coisa.TRECHO and achadas[com][1].startswith("tenda piramidal")
    assert nomes_da_coisa.nos_itens(con, ["locação de tendas"], [com, sem]) == {}
    por = {texto: {c["chave_compra"]: c["bate_por"] for c in escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto=texto, nomes=["tendas"])["candidatas"]}
           for texto in ("locação de tendas", "locação de tendas brancas grandes para as festas da cidade")}
    assert por["locação de tendas"][com] == nomes_da_coisa.TRECHO and nomes_da_coisa.TRECHO not in por["locação de tendas brancas grandes para as festas da cidade"].values()


def test_o_que_a_empresa_da_aos_empregados_dela_nao_e_item_comprado(con):
    """31/12/2026: três compras de outro assunto apareciam como a mesma coisa, porque o contrato manda os funcionários da empresa usarem o que a pessoa procurou."""
    from contato import nomes_da_coisa
    from tests.test_base_de_leitura import MUNICIPIO, TR as TIPO, _compra_com_partes, _parte
    _compra_com_partes(con, MUNICIPIO, 75, "Serviço de limpeza", _parte(TIPO, 1, ["A CONTRATADA deverá entregar aos seus empregados crachá com foto e cordão, 2 unidades por pessoa."]))
    _compra_com_partes(con, MUNICIPIO, 76, "Serviço de portaria", _parte(TIPO, 1, ["Os funcionários do posto usarão, por todo o mês, o crachá com cordão. Quantidade: 2 unidades"]))
    _compra_com_partes(con, MUNICIPIO, 77, "Material para o recadastramento", _parte(TIPO, 1, ["Lote 2: cordão e crachá em PVC para os servidores. Quantidade: 900 unidades"]))
    chaves = [f"{MUNICIPIO}-1-0000{n}/2026" for n in (75, 76, 77)]
    assert list(nomes_da_coisa.nos_itens(con, ["crachá com cordão"], chaves, com_trechos=True)) == chaves[2:]


@pytest.mark.parametrize("texto", ["AQUISIÇÃO DE CADEIRA", "3º café m² – ação", "a\u2013ç\U0001f600é"])
def test_o_texto_dobrado_tem_cada_letra_no_mesmo_lugar(texto):
    from contato import nomes_da_coisa
    lidos = nomes_da_coisa._Lidos()
    lidos.textos["x", 1] = [texto]
    dobrado = lidos.dobrado(("x", 1), 0)
    assert len(dobrado) == len(texto) and all(chr(b) == letra.lower() for b, letra in zip(dobrado, texto) if letra.isascii())


def test_a_escolha_dos_documentos_le_pelo_indice(con):
    """O que fazia a lista demorar até 2,6 s: com duas palavras, o Postgres trocava o índice pela leitura das palavras de todos os documentos. A proibição vale só para esta consulta."""
    from contato import nomes_da_coisa
    na_consulta: list[str] = []

    class Espia:
        def transaction(self):
            return con.transaction()

        def execute(self, sql, *a):
            if "palavras_do_documento_por_balde" in sql:
                na_consulta.append(con.execute("SHOW enable_seqscan").fetchone()[0])
            return con.execute(sql, *a)
    nomes_da_coisa.nos_itens(Espia(), ["mesa cadeira"], ["x"])
    assert na_consulta == ["off"] and con.execute("SHOW enable_seqscan").fetchone()[0] == "on"


@pytest.mark.parametrize(("nome", "coisas"), [("locação de tendas", [("tendas",)]), ("tendas e palco", [("tendas", "palco"), ("tendas",), ("palco",)]), ("manutenção", [("manutencao",)])])
def test_a_forma_do_contrato_nao_conta_e_cada_coisa_vale_por_si(nome, coisas):
    from contato import nomes_da_coisa, palavra_inteira
    assert [tuple(map(palavra_inteira.sem_acento, c)) for c in nomes_da_coisa._coisas_do_nome(nome)] == coisas


def test_a_do_pedaco_de_item_precisa_das_tres_respostas_e_a_relacao_nao_pode_negar():
    """Em 60 buscas de 31/12/2026, com a relação ou com as três respostas serviam 83% das mostradas, e com as duas, 91%."""
    lista = [_compra_da_lista("tenda", "trecho")]
    iguais = lambda n: {"iguais": [["tenda"]] * n + [[]] * (3 - n), "parecidas": [[], [], []]}  # noqa: E731
    assert _aparecem(lista, todas=iguais(3), ditas={"tenda": "parecida"}) == _aparecem(lista, todas=iguais(3)) == ["tenda"]
    assert _aparecem(lista, todas=iguais(2), ditas={"tenda": "igual"}) == []
    assert _aparecem(lista, todas=iguais(3), ditas={"tenda": "nenhuma"}) == _aparecem(lista, todas=iguais(3), ditas={"tenda": "parecida"}, duvidas=["tenda"]) == []


# A busca curta numa ida só ao modelo (31/12/2026): os nomes prontos da palavra principal entram na primeira lista, e ela não espera o que não muda a resposta


@pytest.mark.parametrize(("texto", "palavra"), [("abraçadeira", "abracadeira"), ("Abraçadeiras de nylon", "abracadeira"), ("aquisição de abridor", "abridor"), ("locação de abridor", "abridor")])
def test_os_nomes_prontos_sao_os_da_palavra_que_diz_a_coisa(texto, palavra):
    da_lista = {x["palavra"]: [*x["nomes"], x["comum"]] for x in nomes_da_coisa.linhas_prontas()}
    assert nomes_da_coisa.da_palavra_principal(texto) == da_lista[palavra]


def test_sem_a_palavra_no_arquivo_ou_num_pedido_comprido_nao_ha_nome_pronto():
    assert nomes_da_coisa.da_palavra_principal("xyzwq de abridor") == [] == nomes_da_coisa.da_palavra_principal("abridor de latas manual em inox para a cozinha central")


def _busca_curta(iguais, relacoes=None, demora_da_relacao=None, demora_dos_nomes=2.0, da_palavra=("poste de luz",), chaves=("a", "b")):
    """(a resposta da primeira parte, quanto ela levou, os argumentos de cada leitura da lista)."""
    leituras = []

    def banco(op, argumentos, **_):
        if op == "respostas_guardadas.ler":
            return {"respostas": {}}
        leituras.append(argumentos)
        return {"candidatas": [{"chave_compra": k, "objeto": k, "objeto_para_o_juiz": k, "linhas_da_mesma_compra": [k], "mesma_secretaria": False, "bate_por": "palavra", "digitada": True, "documentos": {}}
                               for k in [*chaves, *(["com o outro nome"] if argumentos.get("nomes") == ["do modelo"] else [])]]}

    def nomes(espera=False):
        time.sleep(demora_dos_nomes)
        return {"nomes": ["do modelo"], "comum": None}
    nomes.prontos, nomes.da_palavra = (lambda: False), list(da_palavra)

    def relacionar(objeto, compras_, perguntas=None):
        time.sleep((demora_da_relacao or {}).get(compras_[0]["chave"], 0.0))
        return {"relacao": {c["chave"]: (relacoes or {}).get(c["chave"], juiz.NENHUMA) for c in compras_}, "custo_usd": 0.0}
    inicio = time.perf_counter()
    r = parecidas.listar(banco, 1, tipo=TR, objeto="poste", vetor=None, julgar=lambda o, c, perguntas=None: {"escolha": None, "parecida": None, "votos": ["nenhuma"] * 3}, nomes=nomes,
                         iguais=lambda o, c: {"iguais": iguais, "parecidas": [[], [], []], "inteira": True}, relacionar=relacionar, em_partes=True)
    return r, time.perf_counter() - inicio, leituras


def test_com_os_nomes_prontos_a_primeira_lista_ja_e_a_inteira_e_nao_espera_os_do_modelo():
    r, levou, leituras = _busca_curta([["a"], ["a"], ["a"]])
    assert [c["chave_compra"] for c in r["compras"]] == ["a"] and not r["falta_completar"] and levou < 1.5
    assert [x.get("nomes") for x in leituras] == [["poste de luz"]] and "so_o_digitado" not in leituras[0]
    nenhuma, levou, leituras = _busca_curta([[], [], []])
    assert nenhuma["compras"] == [] and nenhuma["modelo_disse"] == "nenhuma" and not nenhuma["falta_completar"] and levou < 1.5 and len(leituras) == 1


def test_com_uma_compra_na_tela_a_relacao_que_falta_nao_segura_a_pagina():
    r, levou, _ = _busca_curta([["a"], ["a"], ["a"]], relacoes={"b": juiz.IGUAL}, demora_da_relacao={"b": 2.0})
    assert [c["chave_compra"] for c in r["compras"]] == ["a"] and not r["falta_completar"] and levou < 1.5
    r, levou, _ = _busca_curta([[], [], []], relacoes={"b": juiz.IGUAL}, demora_da_relacao={"b": 1.6})          # sem nenhuma na tela, ela é esperada
    assert [c["chave_compra"] for c in r["compras"]] == ["b"] and levou >= 1.6


def test_a_primeira_lista_sem_nenhuma_e_a_resposta_quando_os_nomes_do_modelo_nao_chegam_a_tempo():
    r, levou, _ = _busca_curta([[], [], []], demora_dos_nomes=4.0, da_palavra=())
    assert r["compras"] == [] and r["modelo_disse"] == "nenhuma" and not r["falta_completar"] and levou < 3


def test_as_que_tem_o_nome_sao_achadas_no_preparo_e_a_lista_e_a_mesma(con, usuarios, base, monkeypatch):  # noqa: F811
    from contato.compras_na_memoria import ComprasNaMemoria
    guardada, pede = ComprasNaMemoria(), {"tipo": TR, "objeto": "soro fisiológico", "nomes": NOMES["soro fisiológico"]}
    sem_o_preparo = escolher.candidatas(con, usuarios["saude"], guardada=guardada, **pede)["candidatas"]
    preparo = json.loads(json.dumps(escolher.preparar(con, usuarios["saude"], guardada=guardada, **pede)))
    assert base["sodio"] in preparo["quem_tem"]
    de_verdade, vezes = base_de_leitura._quem_tem_o_nome, []
    monkeypatch.setattr(base_de_leitura, "_quem_tem_o_nome", lambda *a, **k: vezes.append(1) or de_verdade(*a, **k))
    assert escolher.candidatas(con, usuarios["saude"], guardada=guardada, preparo=preparo, **pede)["candidatas"] == sem_o_preparo and not vezes
    escolher.candidatas(con, usuarios["saude"], guardada=guardada, preparo=preparo, **{**pede, "nomes": ["outro nome"]})
    assert vezes == [1]                    # os nomes do preparo são outros, e a procura é feita de novo
    with pytest.raises(escolher.EntradaInvalida):
        escolher.candidatas(con, usuarios["saude"], guardada=guardada, preparo={**preparo, "quem_tem": {"x": ["qualquer", True, None]}}, **pede)


def test_com_pressa_saem_mais_perguntas_e_valem_as_primeiras_que_chegam(monkeypatch):
    lugar = iter(range(20))

    def uma(objeto, candidatas, chave, chamada=None, com_parecida=False):
        n = next(lugar)
        time.sleep(1.5 if n in (0, 4) else 0.0)
        return {"modelo": "m", "veredito": juiz.IGUAL, "escolha": "a", "parecida": None, "custo_usd": 0.1}
    monkeypatch.setattr(juiz, "julgar", uma)
    inicio = time.perf_counter()
    r = juiz.julgar_por_maioria("poste", [{"numero": 1, "chave_compra": "a", "objeto": "a"}], "chave", perguntas=4)
    ditas = juiz.relacoes("poste", [{"chave": "a", "objeto": "a"}], "chave", prazo_s=5, perguntas=juiz.RELACAO_COM_PRESSA)
    assert time.perf_counter() - inicio < 1 and r["escolha"] == "a" and r["custo_usd"] == pytest.approx(0.4)
    assert ditas["relacao"] == {"a": juiz.IGUAL} and ditas["duvida"] == [] and ditas["custo_usd"] == pytest.approx(0.3)


def test_a_lista_nao_depende_de_a_relacao_chegar_antes_ou_depois():
    """31/12/2026: a mesma busca dava uma lista no pedido e outra na busca do alto, conforme a ordem de chegada das respostas."""
    listas = [[c["chave_compra"] for c in _busca_curta([["a"], ["a"], ["a"]], relacoes={"b": juiz.IGUAL}, demora_da_relacao=demora)[0]["compras"]] for demora in ({}, {"b": 0.8})]
    assert listas == [["a"], ["a"]]
    listas = [[c["chave_compra"] for c in _busca_curta([["a"], ["a"], []], relacoes={"a": juiz.IGUAL, "b": juiz.IGUAL}, demora_da_relacao=demora)[0]["compras"]] for demora in ({}, {"b": 0.8})]
    assert listas == [["a", "b"], ["a", "b"]]                  # sem nenhuma certa só pelas perguntas da lista, todas as relações contam
