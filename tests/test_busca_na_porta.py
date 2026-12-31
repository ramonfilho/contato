"""As perguntas da busca de compras parecidas passam pela porta única (contato/respostas_guardadas.py): a segunda busca igual não paga nada, e a falha da guarda não derruba a página."""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import Future

import pytest

from contato import base_de_leitura, compras_para_escolher as escolher, juiz_da_base_de_leitura as juiz, parecidas_na_busca
from contato import respostas_guardadas as porta, tela_compras_parecidas as pagina, tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_compras_para_escolher import con  # noqa: F401
from tests.test_respostas_guardadas import NaTabela

A, B, C, D = (f"18457226000181-1-00000{n}/2026" for n in range(1, 5))
TEXTOS = {A: "Poste de concreto", B: "Poste metálico", C: "Serviço postal", D: "Iluminação pública"}      # a D só tem o outro nome da coisa


@pytest.fixture
def busca(con, monkeypatch):  # noqa: F811
    """A tela com a função do banco de verdade, com o usuário do ar. Só a lista das compras e o modelo são de mentira, e cada pergunta paga é contada."""
    lugar, pagas = NaTabela(con), []
    compra = lambda k: {"chave_compra": k, "objeto": TEXTOS[k], "objeto_para_o_juiz": TEXTOS[k], "linhas_da_mesma_compra": [k], "mesma_secretaria": False, "digitada": k != D, "bate_por": "palavra"}  # noqa: E731
    monkeypatch.setattr(base_de_leitura, "candidatas_de_contagem", lambda *_, nomes=None, **__: [compra(k) for k in (A, B, C, *([D] if nomes else []))])
    monkeypatch.setattr(escolher, "_com_o_cartao", lambda _con, _p, lista, *_: lista)
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda _: "segredo")
    monkeypatch.setattr(juiz, "nomes_da_coisa", lambda *_: pagas.append("nomes") or {"nomes": ["poste de concreto"], "comum": "iluminação pública", "custo_usd": 0.001})
    monkeypatch.setattr(juiz, "julgar_por_maioria", lambda *_, **__: pagas.append("escolha") or {"escolha": A, "parecida": None, "votos": [f"igual {A}"] * 3, "custo_usd": 0.001})
    monkeypatch.setattr(juiz, "iguais_de_contagem", lambda *_: pagas.append("iguais") or {"iguais": [[A], [A, B], [A, D]], "parecidas": [[B, D], [D], [B]], "inteira": True, "ms": 1.0, "custo_usd": 0.001})
    monkeypatch.setattr(juiz, "relacoes", lambda _o, compras, *_, **__: pagas.append("relacao") or {
        "relacao": {c["chave"]: "igual" if c["chave"] == A else "parecida" for c in compras}, "duvida": [c["chave"] for c in compras if c["chave"] == C], "custo_usd": 0.001, "ms": 1.0})
    trava = threading.Lock()

    def chamar(op, argumentos, leitura_s=None):
        if op == "compras_para_escolher.preparar":
            return {}
        with trava:      # o teste tem uma ligação com o banco só, e a tela pergunta de várias linhas ao mesmo tempo
            return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    vetor = Future()
    vetor.set_result((None, {}))
    fonte = tela.Fonte(chamar, disparar=chamar)
    tres = lambda **mais: fonte.tres_compras(lugar.pessoas["contagem"], "edital", "poste", adiantada=vetor, **mais)  # noqa: E731
    return type("Busca", (), {"lugar": lugar, "pagas": pagas, "fonte": fonte, "tres": staticmethod(tres), "chamar": staticmethod(chamar), "vetor": vetor})


chaves = lambda lista: [c["chave_compra"] for c in lista["compras"]]  # noqa: E731


def test_a_segunda_busca_igual_nao_chama_o_modelo(busca):
    """As três perguntas sobre as compras: a que aponta a mais próxima, a que lista todas as iguais e a relação de cada uma. Os nomes da coisa são a quarta, antes delas."""
    primeira = busca.tres()
    assert {q: busca.pagas.count(q) for q in ("nomes", "escolha", "iguais", "relacao")} == {"nomes": juiz.VOTOS_DOS_NOMES, "escolha": 1, "iguais": 1, "relacao": 4}
    assert primeira["relacoes"] == {A: "igual", B: "parecida", D: "parecida"}
    busca.pagas.clear()
    segunda = busca.tres()
    assert busca.pagas == [] and chaves(segunda) == chaves(primeira) == [A, B, D]      # a C, de resposta dividida, também não volta quando a resposta vem da guarda
    assert segunda["medida"]["resposta_guardada"] and segunda["medida"]["custo_usd"] == 0.0 and segunda["relacoes"] == primeira["relacoes"]


def test_o_pedido_comprido_tambem_nao_paga_de_novo_e_nao_pergunta_a_relacao(busca):
    pedido = "poste de concreto armado para iluminação pública das avenidas"
    listar = lambda: busca.fonte.tres_compras(busca.lugar.pessoas["contagem"], "edital", pedido, adiantada=busca.vetor)  # noqa: E731
    primeira = listar()
    assert sorted(busca.pagas) == sorted(["nomes"] * juiz.VOTOS_DOS_NOMES + ["escolha", "iguais"]) and chaves(primeira) == [A, B, C]      # a B e a C completam as 3
    assert primeira["relacoes"] == {A: "igual"} and primeira["sugerida"] == A
    busca.pagas.clear()
    segunda = listar()
    assert busca.pagas == [] and chaves(segunda) == chaves(primeira) and segunda["medida"]["resposta_guardada"] and segunda["medida"]["custo_usd"] == 0.0


def test_a_primeira_parte_do_pedido_comprido_e_a_mesma_quando_os_nomes_ja_se_sabem(busca, monkeypatch):
    """Na segunda busca igual os outros nomes da coisa já estão guardados. A lista continua a primeira, e o modelo não é perguntado de outra."""
    monkeypatch.setattr(pagina, "PRAZO_DA_LISTA_S", 30.0)      # aqui se conta a lista e as perguntas, e não a pressa do computador
    pedido = "poste de concreto armado para iluminação pública das avenidas"
    listar = lambda: busca.fonte.tres_compras(busca.lugar.pessoas["contagem"], "edital", pedido, adiantada=busca.vetor, em_partes=True)  # noqa: E731
    primeira = listar()
    busca.fonte.tres_compras(busca.lugar.pessoas["contagem"], "edital", pedido, adiantada=busca.vetor)      # a lista inteira, que espera os nomes e os guarda
    busca.pagas.clear()
    segunda = listar()
    assert busca.pagas == [] and chaves(segunda) == chaves(primeira) == [A, B, C] and not primeira["falta_completar"]


def test_so_uma_das_duas_respostas_guardada_paga_so_a_outra(busca, monkeypatch):
    """A pergunta que caiu na primeira vez é a única que a segunda busca igual faz."""
    da_lista = juiz.iguais_de_contagem
    monkeypatch.setattr(juiz, "iguais_de_contagem", lambda *_: (_ for _ in ()).throw(juiz.ErroDoJuiz("fora do ar")))
    primeira = busca.tres()
    monkeypatch.setattr(juiz, "iguais_de_contagem", da_lista)
    busca.pagas.clear()
    segunda = busca.tres()
    assert primeira["medida"]["erro_do_modelo"] == "fora do ar" and busca.pagas == ["iguais"] and "resposta_guardada" not in segunda["medida"]
    assert chaves(primeira) == chaves(segunda) == [A, B, D]


def test_a_lista_em_partes_e_o_resto_dela_tambem_nao_pagam_de_novo(busca, monkeypatch):
    das_iguais = juiz.iguais_de_contagem          # chega depois das relações, para elas ficarem guardadas: com uma compra na tela, a página não as espera
    monkeypatch.setattr(juiz, "iguais_de_contagem", lambda *a, **k: time.sleep(0.5) or das_iguais(*a, **k))
    for vez in range(2):
        parte = busca.tres(em_partes=True)
        resto = busca.tres(na_tela=chaves(parte)) if parte["falta_completar"] else parte
        assert chaves(resto) == [A] and (vez == 0 or busca.pagas == [])          # a A tem lugar só pelas perguntas da lista, e a relação das outras não entra
        busca.pagas.clear()


def test_a_duvida_vai_para_a_guarda_e_volta(busca):
    busca.tres()
    nome = juiz.chave_da_relacao("poste", TEXTOS[C])
    assert busca.fonte.respostas_guardadas(busca.lugar.pessoas["contagem"]).ler("relacao", [nome])[0] == {nome: {"relacao": "parecida", "duvida": True}}


def test_a_falha_da_guarda_nao_derruba_a_busca(busca):
    def chamar(op, argumentos, leitura_s=None):
        if op.startswith("respostas_guardadas."):
            raise tela.FonteIndisponivel("fora do ar")
        return busca.chamar(op, {k: v for k, v in argumentos.items() if k != "pergunta"}, leitura_s)
    lista = tela.Fonte(chamar, disparar=chamar).tres_compras(busca.lugar.pessoas["contagem"], "edital", "poste", adiantada=busca.vetor)
    assert chaves(lista) == [A, B, D] and {"nomes", "escolha", "iguais", "relacao"} == set(busca.pagas)


def test_a_pergunta_que_ficou_no_meio_nao_segura_o_pedido_seguinte(busca, monkeypatch):
    """A nuvem para a cópia da tela quando a página volta. Sem soltar a vez, o pedido que completa a lista esperaria 2 s por ela. E sem as respostas do modelo a primeira parte não mostra
    compra nenhuma: a que aparecesse podia não servir, e o que está na tela não sai mais dela."""
    solta = threading.Event()
    monkeypatch.setattr(juiz, "relacoes", lambda *_, **__: solta.wait(5) and {"relacao": {}, "duvida": [], "custo_usd": 0.0, "ms": 1.0})
    monkeypatch.setattr(juiz, "nomes_da_coisa", lambda *_: solta.wait(5) and {"nomes": [], "comum": None, "custo_usd": 0.0})
    monkeypatch.setattr(juiz, "julgar_por_maioria", lambda *_, **__: solta.wait(5) and {"escolha": None, "votos": []})
    monkeypatch.setattr(juiz, "iguais_de_contagem", lambda *_: solta.wait(5) and {"iguais": [], "parecidas": [], "inteira": False, "custo_usd": 0.0})
    for prazo, segundos in (("PRAZO_DA_LISTA_S", 1.5), ("PRAZO_DAS_DUAS_S", 1.9), ("TEMPO_DA_PERGUNTA_S", 0.5)):
        monkeypatch.setattr(pagina, prazo, segundos)
    try:
        inicio = time.monotonic()
        parte = busca.tres(em_partes=True)
        assert chaves(parte) == [] and parte["falta_completar"] and time.monotonic() - inicio < 2.5
        guarda = busca.fonte.respostas_guardadas(busca.lugar.pessoas["contagem"])
        pedido = busca.chamar("compras_para_escolher.candidatas", {"pergunta": juiz.RESUMO_DA_PERGUNTA, "usuario_id": busca.lugar.pessoas["contagem"], "tipo": "edital", "objeto": "poste"})
        assert not pedido["com_outra_pessoa"] and not pedido["das_iguais"]["com_outra_pessoa"]
        assert guarda.ler("nomes_da_coisa", [juiz.chave_dos_nomes("poste")]) == ({}, [])
        assert guarda.ler("relacao", [juiz.chave_da_relacao("poste", TEXTOS[k]) for k in (A, B, C)]) == ({}, [])
    finally:
        solta.set()


def test_duas_pessoas_juntas_pagam_os_nomes_uma_vez(busca):
    nome, quem_chegou = juiz.chave_dos_nomes("guindaste"), busca.lugar.de("contagem")
    assert quem_chegou.ler("nomes_da_coisa", [nome]) == ({}, [])      # a vez é dela
    chegaram = tela.adiantar_os_nomes("guindaste", busca.fonte.respostas_guardadas(busca.lugar.pessoas["contagem"]))
    time.sleep(0.3)
    busca.chamar("respostas_guardadas.guardar", {"usuario_id": busca.lugar.pessoas["contagem"], "assunto": "nomes_da_coisa", "respostas": {nome: {"nomes": ["guincho"], "comum": None}}})
    assert chegaram(espera=True) == {"nomes": ["guincho"], "comum": None, "custo_usd": 0.0} and busca.pagas == []


def test_os_outros_orgaos_na_busca_do_alto_dizem_de_quem_sao_e_nao_pagam_de_novo(busca, monkeypatch):
    pedidos = []
    monkeypatch.setenv(pagina.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")
    monkeypatch.setattr(pagina.nuvem, "invocar", lambda _f, evento, **_: pedidos.append(evento) or {"ok": True, "resultado": {
        "situacao": "nenhuma", "compras": [], "recusadas_pelo_juiz": [], **({"de_onde": "resposta_guardada"} if len(pedidos) > 1 else {})}})
    monkeypatch.setattr(busca.fonte, "texto_certo", lambda _u, texto: texto)
    cascata = {"token": "t", "prefeitura": {"slug": "contagem", "nome": "Contagem"}, "secretarias": [], "usuario": {"papel": "central"}}
    for _ in range(2):
        r = parecidas_na_busca.atender(tela, {"texto": "poste", "parte": "fora", "pedaco": "1"}, busca.fonte, busca.lugar.pessoas["contagem"], lambda: cascata, "")
        assert r["statusCode"] == 200
    assert busca.pagas == ["nomes"] * juiz.VOTOS_DOS_NOMES and pedidos[0] == pedidos[1]
    assert (pedidos[0]["prefeitura"], pedidos[0]["nomes_do_modelo"], pedidos[0]["nomes"]) == ("contagem", True, ["poste de concreto"])
    contadas = busca.lugar.con.execute("SELECT count(*) AS n FROM chamada_de_ia WHERE tarefa = %s AND passo = 'compras_de_outros_orgaos'", (porta.SEM_PAGAR,)).fetchone()["n"]
    assert contadas == 1
