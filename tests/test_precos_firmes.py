"""A mesma compra com a mesma base dá sempre o mesmo valor, a procura não vai ao banco à toa e a mesma pergunta ao modelo se paga uma vez só (27/12/2026).
Toda operação roda com o usuário do ar (tests/conftest.py, operacoes_com_o_usuario_do_ar)."""
from __future__ import annotations

import itertools

import pytest

from contato import acesso_do_piloto, busca_de_precos, juiz_dos_precos, pesquisa_de_precos, preparo_dos_precos
from tests.test_compra_em_andamento import andar, banco, certo, chamar, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import abrir, carregar, preco
from tests.test_preparo_dos_precos import tudo_em_duvida, compra, modelo, no_banco, preparar  # noqa: F401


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
    assert vezes == ["adaptive"] and set(_valor(quem, compra)[1]) < set(_valor(quem, terceira)[1])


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


def _tres_itens(quem):  # noqa: F811
    itens = [{"tipo": None, "codigo": None, "quantidade": "1", "texto": f"cadeira de rodas {n}", "unidade": "unidade"} for n in range(3)]
    return certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=itens)["id"]


def test_a_compra_grande_nao_passa_do_prazo_e_a_chamada_seguinte_termina(quem, compra, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pesquisa_de_precos, "PROCURA_POR_VEZ_S", 0.0)
    grande = _tres_itens(quem)
    faltam = [sum(i["falta"] == "sem_pesquisa" for i in certo("precos.ler", usuario_id=quem["saude"], processo_id=grande)["itens"]) for _ in range(3)]
    assert faltam == [2, 1, 0]


def test_o_preco_que_aparece_antes_da_conferencia_so_procura_o_item_que_cabe_na_chamada(quem, compra, monkeypatch):  # noqa: F811
    """Com o tipo dos itens já dito pelo modelo, a busca de todos era refeita antes de mostrar um: no pedido de 10 itens, 8 ficavam de 8 a 18 segundos sem preço."""
    for n in range(3):          # os tipos dos três ficam guardados, e a compra com os três começa sem pesquisa
        assert preparar(quem, _outra(quem, "saude", "1", f"cadeira de rodas {n}"), modelo(outro=("DOBRAVEL",)))["faltam"] == 0
    outra, buscas, de_verdade = _tres_itens(quem), [], busca_de_precos.para_conferir
    monkeypatch.setattr(busca_de_precos, "para_conferir", lambda *a, **k: buscas.append(a[1]) or de_verdade(*a, **k))
    itens = [i["item_id"] for i in certo("consultadas.pesquisa", usuario_id=quem["saude"], processo_id=outra, procura=False)["itens"]]
    for nome, procura in (("MOSTRA_POR_VEZ_S", {"procura": False, "mostra": itens}), ("PROCURA_POR_VEZ_S", {})):
        buscas.clear()
        monkeypatch.setattr(pesquisa_de_precos, nome, 0.0)
        r = certo("consultadas.pesquisa", usuario_id=quem["saude"], processo_id=outra, **procura)
        assert len(set(buscas)) == 1 and (r.get("mostrados", itens[:1]), sum(i["falta"] == "sem_pesquisa" for i in r["itens"])) == (itens[:1], 2), nome


def test_com_tres_compras_do_ultimo_ano_o_preco_que_aparece_antes_nao_procura_as_antigas(banco, quem, compra, monkeypatch):  # noqa: F811
    item = {"id": 1, "texto": "cadeira de rodas dobravel", "descricao": None, "quantidade": 2, "unidade": "unidade"}
    carregar(banco, *(preco(n, 90.0, dias=500) for n in (21, 22, 23)))
    desde, procura = [], busca_de_precos.candidatos
    monkeypatch.setattr(busca_de_precos, "candidatos", lambda con, pesos, de, *a, **k: desde.append(de) or procura(con, pesos, de, *a, **k))
    hoje = pesquisa_de_precos._hoje()
    for depressa in (True, False):
        usados = [l["preco"] for l in pesquisa_de_precos._sozinho(banco, item, hoje, depressa=depressa) if l["usa"]]
        assert len(usados) >= 3 and 90.0 not in usados
    assert len(desde) == 3 and len(set(desde)) == 2       # uma ida com pressa, e as duas sem ela


def _outra(quem, usuario, quantidade="7", texto="Cadeira  de RODAS", unidade="Unidade"):  # noqa: F811
    return certo("pedido.abrir", usuario_id=quem[usuario], secretaria=usuario, itens=[{"tipo": None, "codigo": None, "quantidade": quantidade, "texto": texto, "unidade": unidade}])["id"]


def _perguntas(quem, usuario, numero, **respostas) -> int:  # noqa: F811
    """Quantas perguntas a pesquisa desta compra fez ao modelo."""
    responde, feitas = modelo(**respostas), []

    def conta(chave, corpo):
        feitas.append(corpo)
        return responde(chave, corpo)
    assert preparo_dos_precos.preparar(no_banco, quem[usuario], numero, "chave", conta)["prontos"] == 1
    return len(feitas)


def test_a_mesma_faixa_de_quantidade_em_outra_secretaria_nao_paga_nada_e_outra_faixa_ou_outro_item_paga(quem, compra):  # noqa: F811
    assert _perguntas(quem, "saude", compra, outro=("INFANTIL",)) == 4                  # as três do tipo do item e a das compras
    dela = _outra(quem, "obras")
    assert _perguntas(quem, "obras", dela, outro=("DOBRAVEL",)) == 0                    # 2 e 7 cadeiras são a mesma faixa
    (visto,) = certo("precos.ler", usuario_id=quem["obras"], processo_id=dela)["itens"]
    assert visto["unitario"] == _valor(quem, compra)[0] and visto["total"] != visto["unitario"]
    assert _perguntas(quem, "obras", _outra(quem, "obras", quantidade="13")) == 4
    assert _perguntas(quem, "obras", _outra(quem, "obras", texto="cadeira de rodas infantil")) == 4
    assert [juiz_dos_precos.faixa_da_quantidade(n) for n in (0.5, 1, 2, 12, 13, 999, 1000)] == ["1", "1", "2 a 12", "2 a 12", "13 a 999", "13 a 999", "1.000 ou mais"]


def test_o_que_uma_prefeitura_perguntou_nao_responde_a_outra(banco, quem, compra):  # noqa: F811
    assert _perguntas(quem, "saude", compra) == 4
    cadastro = acesso_do_piloto.carregar_cadastro()
    cadastro["prefeitura"] = {"slug": "betim", "nome": "Prefeitura de Betim"}
    acesso_do_piloto.semear_cadastro(banco, cadastro)
    dela = acesso_do_piloto.criar_usuario(banco, prefeitura="betim", email="b@teste.invalid", nome="Bia", papel="secretaria", senha_clara="uma-senha-comprida-9", secretaria="saude")
    de_la = {**quem, "saude": dela}
    assert _perguntas(de_la, "saude", _outra(de_la, "saude")) == 4 and _perguntas(de_la, "saude", _outra(de_la, "saude")) == 0
    no_cadastro = {l["slug"]: l["id"] for l in banco.execute("SELECT slug, id FROM prefeitura").fetchall()}
    assert [acesso_do_piloto.numero_da_prefeitura(banco, u) for u in (quem["saude"], quem["obras"], dela)] == [no_cadastro[s] for s in ("contagem", "contagem", "betim")]
    with pytest.raises(acesso_do_piloto.AcessoNegado):
        acesso_do_piloto.numero_da_prefeitura(banco, 999_999)


def test_a_resposta_que_o_modelo_nao_deu_nao_fica_guardada(quem, compra):  # noqa: F811
    from contato import juiz_da_base_de_leitura as juiz
    responde, tipos = modelo(outro=("INFANTIL",)), itertools.count()

    def pela_metade(chave, corpo):
        texto = corpo["messages"][0]["content"]
        if "Compras:" not in texto and next(tipos) == 0:
            raise juiz.ErroDoJuiz("o tempo acabou")                                     # uma das três respostas do tipo do item não chega
        r = responde(chave, corpo)
        r["content"][0]["text"] = "\n".join(l for l in r["content"][0]["text"].splitlines() if "INFANTIL" not in l)
        return r
    assert preparar(quem, compra, pela_metade)["prontos"] == 1
    # o tipo veio com dois votos, e sobre a cadeira infantil o modelo não respondeu: os dois são perguntados na próxima vez, e o resto não
    perguntadas = []

    def conta(chave, corpo):
        perguntadas.append(corpo["messages"][0]["content"])
        return responde(chave, corpo)
    assert preparar(quem, abrir(quem), conta)["prontos"] == 1
    das_compras = [p for p in perguntadas if "Compras:" in p]
    assert len(perguntadas) == 4 and len(das_compras) == 1 and das_compras[0].count("\n1. ") == 1 and "INFANTIL" in das_compras[0] and "\n2. " not in das_compras[0]


def test_o_modelo_que_cai_no_meio_nao_perde_as_respostas_que_ja_deu(banco, quem):  # noqa: F811
    from contato import juiz_da_base_de_leitura as juiz
    carregar(banco, *(preco(n, 400.0 + n, descricao=f"CADEIRA DE RODAS DOBRAVEL EM ACO MODELO {n}") for n in range(1, 31)))
    numero, responde, lidas = abrir(quem), modelo(), []

    def so_um_bloco_responde(chave, corpo):
        texto = corpo["messages"][0]["content"]
        if "Compras:" in texto and "MODELO 30\n" not in texto:
            raise juiz.ErroDoJuiz("HTTP 529")
        return responde(chave, corpo)

    def conta(chave, corpo):
        lidas.append(corpo["messages"][0]["content"])
        return responde(chave, corpo)
    # as cinco do bloco que respondeu dão o preço, as outras não entram, e nenhuma pergunta se repete
    assert preparar(quem, numero, so_um_bloco_responde)["prontos"] == 1
    assert _valor(quem, numero)[1] and len(_valor(quem, numero)[1]) == juiz_dos_precos.BLOCO
    assert preparar(quem, abrir(quem), conta)["prontos"] == 1
    assert len(lidas) == juiz_dos_precos.PERGUNTAS[0] / juiz_dos_precos.BLOCO and not any("MODELO 30\n" in t for t in lidas)      # e na próxima compra só as outras são perguntadas


# ---- o preço só muda quando a pessoa pede

def _item(quem, numero):  # noqa: F811
    return certo("precos.ler", usuario_id=quem["saude"], processo_id=numero)["itens"][0]


def _pede(quem, numero):  # noqa: F811
    return certo("precos.pedir_de_novo", usuario_id=quem["saude"], processo_id=numero)


def _fora_do_ar(_chave, _corpo):
    from contato import juiz_da_base_de_leitura as juiz
    raise juiz.ErroDoJuiz("HTTP 529")


def test_o_valor_so_muda_quando_a_pessoa_pede_e_ela_ve_o_que_entrou_e_o_valor_antes_e_depois(banco, quem, compra):  # noqa: F811
    preparar(quem, compra, modelo(outro=("INFANTIL",)))
    antes = _item(quem, compra)
    carregar(banco, preco(6, 700.0, descricao="CADEIRA DE RODAS DOBRAVEL EM ALUMINIO"))
    assert preparar(quem, compra, modelo())["prontos"] == 0 and _item(quem, compra) == antes and antes["mudou"] is None
    # até o resultado vale o preço de antes, e o segundo pedido não conta de novo
    assert (_pede(quem, compra), _pede(quem, compra)) == ({"pedidos": 1}, {"pedidos": 0})
    pedido = _item(quem, compra)
    assert (pedido["unitario"], pedido["pedida"], pedido["espera"], pedido["conferido"]) == (antes["unitario"], True, True, True)
    vezes = []
    assert preparar(quem, compra, modelo(vezes=vezes))["prontos"] == 1 and vezes == ["adaptive"]
    depois = _item(quem, compra)
    assert (depois["mudou"]["antes"], depois["mudou"]["agora"], depois["mudou"]["a_pedido"]) == (antes["unitario"], depois["unitario"], True) and depois["unitario"] != antes["unitario"]
    assert [p["id"] for p in depois["mudancas"]["entrou"]] == [6] and depois["mudancas"]["saiu"] == [] and not depois["espera"]
    assert preparar(quem, compra, modelo())["prontos"] == 0 and _item(quem, compra) == depois


def test_a_pesquisa_nova_com_a_mesma_base_nao_muda_nada_e_nao_paga_nada(quem, compra):  # noqa: F811
    preparar(quem, compra, modelo(outro=("INFANTIL",)))
    antes = _item(quem, compra)
    _pede(quem, compra)
    assert _perguntas(quem, "saude", compra, outro=("DOBRAVEL",)) == 0
    depois = _item(quem, compra)
    assert depois["unitario"] == antes["unitario"] and (depois["mudou"]["entraram"], depois["mudou"]["sairam"]) == (0, 0)


def test_o_pedido_com_o_modelo_fora_do_ar_fica_com_o_preco_de_antes_e_termina_quando_ele_volta(banco, quem, compra):  # noqa: F811
    preparar(quem, compra, modelo(outro=("INFANTIL",)))
    antes = _item(quem, compra)
    carregar(banco, preco(6, 700.0, descricao="CADEIRA DE RODAS DOBRAVEL EM ALUMINIO"))
    _pede(quem, compra)
    assert preparar(quem, compra, _fora_do_ar)["faltam"] == 1
    parado = _item(quem, compra)
    assert (parado["unitario"], parado["pedida"], parado["mudou"]) == (antes["unitario"], True, None)
    assert preparar(quem, compra, modelo(outro=("INFANTIL",)))["prontos"] == 1 and _item(quem, compra)["mudou"]["entraram"] == 1


def test_o_provisorio_se_completa_uma_vez_so_e_diz_o_que_saiu(quem, compra):  # noqa: F811
    assert preparar(quem, compra, _fora_do_ar)["faltam"] == 1
    provisorio = _item(quem, compra)
    assert (provisorio["conferido"], provisorio["espera"], provisorio["mudou"]) == (False, True, None) and provisorio["unitario"] is not None
    dobraveis = modelo(outro=("DOBRAVEL",))
    assert preparar(quem, compra, dobraveis)["prontos"] == 1
    completo = _item(quem, compra)
    assert completo["conferido"] and completo["mudou"]["a_pedido"] is False and completo["mudou"]["antes"] == provisorio["unitario"]
    assert completo["mudancas"]["saiu"] and all("DOBRAVEL" in p["motivo"] for p in completo["mudancas"]["saiu"])
    assert preparar(quem, compra, modelo())["prontos"] == 0 and _item(quem, compra) == completo


@pytest.mark.parametrize("como", ["tirou", "justificou", "cotou", "enviou e voltou"])
def test_o_provisorio_que_a_pessoa_confirmou_so_muda_se_ela_pedir(quem, compra, como):  # noqa: F811
    preparar(quem, compra, _fora_do_ar)
    item, da_saude = _item(quem, compra), {"usuario_id": quem["saude"], "processo_id": compra}
    if como == "enviou e voltou":
        assert andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True
        assert andar(quem["central"], compra, "pesquisa-de-precos", "devolveu", "compras", motivo="Confira os preços.")["feito"] is True
    else:
        mais = {"tirou": {"preco_id": item["precos"][0]["id"], "texto": "É de outro tamanho."}, "justificou": {"texto": "Só há um fabricante."},
                "cotou": {"empresa": "Cadeiras de Minas", "valor": "510.00", "dia": pesquisa_de_precos._hoje().isoformat()}}[como]
        certo("precos.anotar", **da_saude, item_id=item["item_id"], acao=como, **mais)
    confirmado = _item(quem, compra)
    assert confirmado["espera"] is False and preparar(quem, compra, modelo(outro=("DOBRAVEL",)))["prontos"] == 0
    # nem a chamada que já estava no meio quando ela confirmou
    assert certo("precos.guardar", **da_saude, item_id=item["item_id"], conferencia=[]) == {"guardou": True, "valem": None, "pronto": True}
    assert _item(quem, compra)["unitario"] == confirmado["unitario"]
    assert _pede(quem, compra) == {"pedidos": 1} and preparar(quem, compra, modelo(outro=("DOBRAVEL",)))["prontos"] == 1 and _item(quem, compra)["conferido"] is True


def test_so_quem_esta_com_a_vez_pede_a_pesquisa_nova(quem, compra):  # noqa: F811
    preparar(quem, compra, modelo())
    assert chamar("precos.pedir_de_novo", usuario_id=quem["central"], processo_id=compra)["resultado"].get("recusado")
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    antes = _item(quem, compra)
    assert chamar("precos.pedir_de_novo", usuario_id=quem["saude"], processo_id=compra)["resultado"].get("recusado") and _item(quem, compra) == antes


def test_a_carga_deixa_a_lista_de_espera_do_indice_pequena(banco, quem):  # noqa: F811
    """A carga enche a lista de espera do índice das palavras, e cada procura a relê inteira. Com o limite de 64 kB ela nunca passa de umas poucas páginas."""
    carregar(banco, *(preco(n, 400.0 + n, descricao=f"CADEIRA DE RODAS DOBRAVEL EM ACO MODELO {n} " + " ".join(f"PARTE{n}X{k}" for k in range(20))) for n in range(1, 1201)))
    assert banco.execute("SELECT gin_clean_pending_list('idx_preco_pelas_palavras') AS paginas").fetchone()["paginas"] <= 10


@pytest.mark.parametrize("tirada", ["INSERT ON chamada_de_ia", "ALL ON resposta_guardada_do_modelo"], ids=["a conta", "a guarda"])
def test_a_falha_da_conta_ou_da_guarda_nao_derruba_o_preparo(banco, piloto, quem, compra, capsys, tirada):  # noqa: F811
    """Sem a conta, a resposta guardada serve do mesmo jeito. Sem a guarda, o modelo é perguntado de novo. Nas duas o preço sai, e a falha fica no registro."""
    vezes = []
    assert preparar(quem, compra, modelo(vezes=vezes))["faltam"] == 0 and vezes == ["adaptive"]
    banco.execute(f'REVOKE {tirada} FROM "{piloto[1]}"')
    outra = abrir(quem)
    assert preparar(quem, outra, modelo(vezes=vezes))["faltam"] == 0 and _valor(quem, outra) == _valor(quem, compra)
    assert len(vezes) == (1 if "chamada_de_ia" in tirada else 2) and "[respostas-guardadas]" in (registro := capsys.readouterr().err) and "InsufficientPrivilege" in registro
