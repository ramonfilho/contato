"""A resposta da pessoa entra no texto do termo e do estudo, sem IA, no texto e nas tabelas (contato/resposta_no_documento.py, 31/12/2026).

A compra e os documentos são inventados. Cada teste grava a escrita pelo mesmo caminho de quem escreve, e responde pela função do banco, com o usuário restrito."""
import copy
from decimal import Decimal

import pytest

from contato import escrita_da_compra as escrita
from contato import ficha_guardada, troca_do_dado
from contato.escrita_da_compra import ESTUDO, TERMO, id_da_sugestao, id_do_lugar
from tests.test_compra_em_andamento import abrir, andar, banco, certo, chamar, com_precos, escolher, piloto, quem  # noqa: F401
from tests.test_escrita_da_compra import COM_IA_ESTUDO, COM_IA_TERMO, LISTA_COM_IA, LISTA_SEM_IA, SEM_IA

CONTA = """1. OBJETO

1.1. Compra de vaso de barro. A troca do vaso quebrado sai em até 5 (cinco) dias úteis (sugestão: é o prazo mais comum em compras de Contagem).

1.2. A garantia é de 12 meses.

2. ESTIMATIVA DO VALOR DA CONTRATAÇÃO

Item | Quantidade | Preço unitário | Valor total
1 | [ABERTO 1: quantidade do item 1] | [ABERTO 2: preço unitário] | [ABERTO 2: total do item]
2 | 10 | [ABERTO 2: preço unitário] | [ABERTO 2: total do item]
Total | | | [ABERTO 2: valor total estimado]

2.1. O valor estimado é de [ABERTO 2: valor total estimado].

3. GESTÃO DO CONTRATO

Função | Nome | Cargo
Suplente | [ABERTO: nome] | [ABERTO: cargo]
Fiscal | [ABERTO: nome] | [ABERTO: cargo]
"""
LISTA_DA_CONTA = """1. Quantos vasos pequenos? (a) 40 (b) 1.200 {quantidade do item 1 = 1.200} (c) outra quantidade
2. Qual é o preço de cada vaso?
3. A lista dos preços está no processo? (sim ou não)
"""


@pytest.fixture(params=escrita.VERSOES)
def versao(request, monkeypatch):
    """As duas versões do programa que escreve passam pelo mesmo caminho."""
    monkeypatch.setenv(escrita.VARIAVEL_DA_VERSAO, request.param)
    return request.param


@pytest.fixture
def ligada(monkeypatch):
    monkeypatch.setenv(escrita.VARIAVEL_DA_VERSAO, "sem_ia")


def gravar(usuario, compra, tipo, e, *, de_novo=False, certo=certo):  # noqa: F811
    """O caminho de QUEM GRAVA, como contato/escrita_da_compra.py o descreve."""
    comum = {"usuario_id": usuario, "documento_id": certo("documento.comecar", usuario_id=usuario, processo_id=compra, tipo=tipo, de_novo=de_novo)["documento_id"]}
    ficha = certo("documento.ler_ficha", usuario_id=usuario, processo_id=compra)["ficha"]
    e = escrita.com_respostas(e, ficha.get("respostas") or {})
    certo("documento.partes", **comum, redator="Versão de teste", partes=escrita.lista_das_partes(e))
    for p in escrita.partes_prontas(e):
        certo("documento.gravar_parte", **comum, ordem=p["ordem"], estado="escrevendo")
        certo("documento.gravar_parte", **comum, **p)
    certo("documento.guardar_ficha", **comum, ficha=escrita.na_ficha(ficha, tipo, e))
    assert certo("documento.terminar", **comum)["terminou"] is True


def no_estudo(quem, e):  # noqa: F811
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    com_precos(quem["saude"], compra)
    gravar(quem["saude"], compra, ESTUDO, e)
    return compra


def ler(quem, compra, tipo=ESTUDO):  # noqa: F811
    lido = certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo=tipo)
    return lido["documento"]["escrita"], {p["ordem"]: p for p in lido["partes"]}, lido["documento"]


def a_conta():
    return escrita.converter({ESTUDO: CONTA}, LISTA_DA_CONTA)[ESTUDO]


def responde(quem, compra, qual, valores=None, opcao=None, visto=None, tipo=ESTUDO, como="saude"):  # noqa: F811
    if visto is None:
        e = ler(quem, compra, tipo)[0]
        visto = next((x["visto"] for x in (*e["perguntas"], *e["sugestoes"], *e["lugares"].values()) if x["id"] == qual), "")
    return chamar("documento.responder", usuario_id=quem[como], processo_id=compra, tipo=tipo, respostas=[{"qual": qual, "opcao": opcao, "valores": valores or {}, "visto": visto}])["resultado"]


def test_com_a_chave_desligada_a_pagina_nao_recebe_nada_e_a_resposta_e_recusada(quem, monkeypatch):  # noqa: F811
    monkeypatch.delenv(escrita.VARIAVEL_DA_VERSAO, raising=False)
    compra = no_estudo(quem, a_conta())
    e, partes, _ = ler(quem, compra)
    assert e is None
    r = responde(quem, compra, a_conta()["perguntas"][0]["id"], opcao=0, visto="")
    assert "não tem perguntas" in r["recusado"] and ler(quem, compra)[1] == partes


@pytest.mark.parametrize("documento, lista", [(COM_IA_ESTUDO, LISTA_COM_IA), (SEM_IA, LISTA_SEM_IA), (COM_IA_TERMO, LISTA_COM_IA), (CONTA, LISTA_DA_CONTA)])
def test_cada_pergunta_e_cada_lugar_se_responde_ate_nao_faltar_nada(quem, versao, documento, lista):  # noqa: F811
    compra = no_estudo(quem, escrita.converter({ESTUDO: documento}, lista)[ESTUDO])
    for _ in range(40):
        e, partes, _ = ler(quem, compra)
        p = next((p for p in e["perguntas"] if not p["respondida"]), None)
        if p:
            assert p["campos"] or p["opcoes"]
            n = len(p["opcoes"]) - 1 if p["opcoes"] else None
            pede = p["opcoes"][n]["pede"] if p["opcoes"] else [c["id"] for c in p["campos"]]
            assert responde(quem, compra, p["id"], {k: "10,00" for k in pede}, n) == {"gravada": True}
        elif livre := next((x for x in e["lugares"].values() if not x["valor"]), None):
            assert responde(quem, compra, livre["id"], {"texto": "Escrito pela pessoa"}) == {"gravada": True}
        else:
            break
    assert e["faltam"] == 0 and all(escrita.e_do_gestor(n) for n in escrita.lugares(list(partes.values())))          # ele é campo fixo, e vazio não falta
    assert all(p["por"] == "sistema" for p in partes.values())


def test_a_resposta_entra_no_texto_e_na_tabela_e_a_conta_sai_sozinha(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    e, _, _ = ler(quem, compra)
    quantidade, preco = e["perguntas"]
    assert e["avisos"] == ["A lista dos preços está no processo?"]          # sem lugar no texto, ela não pede clique
    assert [c["nome"] for c in preco["campos"]] == ["preço unitário, item 1", "preço unitário, item 2"]          # os totais saem da conta, e ninguém os escreve
    assert responde(quem, compra, quantidade["id"], opcao=1) == {"gravada": True}
    e, partes, _ = ler(quem, compra)
    assert partes[2]["quadros"][0]["linhas"][0][1] == "1.200" and e["perguntas"][0]["respondida"] and not e["perguntas"][1]["respondida"]
    um, dois = (id_do_lugar(f"preço unitário, item {n}") for n in (1, 2))
    responde(quem, compra, preco["id"], {um: "10,5"})
    _, partes, _ = ler(quem, compra)
    assert partes[2]["quadros"][0]["linhas"][0] == ["1", "1.200", "R$ 10,50", "R$ 12.600,00"] and "[FALTA: valor total estimado]" in partes[2]["texto"]
    responde(quem, compra, preco["id"], {um: "10,50", dois: "3"})
    e, partes, _ = ler(quem, compra)
    assert partes[2]["quadros"][0]["linhas"] == [["1", "1.200", "R$ 10,50", "R$ 12.600,00"], ["2", "10", "R$ 3,00", "R$ 30,00"], ["Total", "", "", "R$ 12.630,00"]]
    assert partes[2]["texto"] == "2.1. O valor estimado é de R$ 12.630,00." and all(p["respondida"] for p in e["perguntas"])


def test_quem_muda_a_resposta_troca_o_valor_em_todo_lugar_e_a_conta_de_novo(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    quantidade, preco = ler(quem, compra)[0]["perguntas"]
    responde(quem, compra, preco["id"], {id_do_lugar(f"preço unitário, item {n}"): "2" for n in (1, 2)})
    responde(quem, compra, quantidade["id"], opcao=0)
    assert ler(quem, compra)[1][2]["quadros"][0]["linhas"][-1][-1] == "R$ 100,00"
    responde(quem, compra, quantidade["id"], opcao=1)
    assert ler(quem, compra)[1][2]["quadros"][0]["linhas"][-1][-1] == "R$ 2.420,00" and "R$ 2.420,00" in ler(quem, compra)[1][2]["texto"]
    # a opção que pede para escrever abre o lugar de novo, e a de antes não fica no papel
    responde(quem, compra, quantidade["id"], opcao=2)
    e, partes, _ = ler(quem, compra)
    assert not e["perguntas"][0]["respondida"] and "FALTA" in partes[2]["texto"] and partes[2]["quadros"][0]["linhas"][1][-1] == "R$ 20,00"


def test_a_conta_que_nao_fecha_volta_a_pedir_o_total(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    quantidade, preco = ler(quem, compra)[0]["perguntas"]
    responde(quem, compra, quantidade["id"], {id_do_lugar("quantidade do item 1"): "de 10 a 20"}, opcao=2)
    responde(quem, compra, preco["id"], {id_do_lugar(f"preço unitário, item {n}"): "2" for n in (1, 2)})
    p = ler(quem, compra)[0]["perguntas"][1]
    assert not p["respondida"] and [c["nome"] for c in p["campos"]] == ["preço unitário, item 1", "total do item, item 1", "preço unitário, item 2"]
    responde(quem, compra, preco["id"], {**{c["id"]: c["valor"] for c in p["campos"]}, id_do_lugar("total do item, item 1"): "40"})
    assert ler(quem, compra)[1][2]["texto"].endswith("R$ 60,00.") and ler(quem, compra)[0]["faltam"] == 4


def test_o_numero_com_palavra_entra_inteiro_na_conta_ou_a_pessoa_escreve_o_total(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    quantidade, preco = ler(quem, compra)[0]["perguntas"]
    campo, um = id_do_lugar("quantidade do item 1"), id_do_lugar("preço unitário, item 1")
    responde(quem, compra, preco["id"], {um: "10,50"})
    for dita, total in (("3 mil", "R$ 31.500,00"), ("1,5 mil caixas", "R$ 15.750,00"), ("2 dúzias", "[FALTA: total do item, item 1]"), ("1,200", "[FALTA: total do item, item 1]"), ("0,250", "R$ 2,63")):
        responde(quem, compra, quantidade["id"], {campo: dita}, opcao=2)
        e, partes, _ = ler(quem, compra)
        assert partes[2]["quadros"][0]["linhas"][0] == ["1", dita, "R$ 10,50", total]
        pede = "total do item, item 1" in [c["nome"] for c in e["perguntas"][1]["campos"]]
        assert pede is ("FALTA" in total)          # o sistema não adivinha quantos são, e pede o total
    responde(quem, compra, quantidade["id"], opcao=0)
    responde(quem, compra, preco["id"], {um: "2 mil"})
    assert ler(quem, compra)[1][2]["quadros"][0]["linhas"][0][-1] == "R$ 80.000,00"


@pytest.mark.parametrize("texto, vale", [
    ("3 mil", 3000), ("3mil", 3000), ("R$ 2 mil", 2000), ("2 milhões de reais", 2_000_000), ("3 (três) mil caixas", 3000), ("1.620 (mil seiscentos e vinte) caixas", 1620), ("R$ 1.234,50", Decimal("1234.50")),
    ("48 vasos", 48), ("12 meses", 12), ("10 diárias", 10), ("R$ 10,50 por caixa", Decimal("10.50")), ("2 dúzias", None), ("3 mil e quinhentos", None), ("3 e meia", None), ("50 centavos", None), ("10 %", None),
    ("10 caixas com doze", None), ("2 centos", None), ("3 k", None), ("R$ 200 por mês", None), ("1.500 mil", None), ("10 a 20", None), ("5 a dez", None), ("mil", None), ("", None)])
def test_o_numero_de_uma_celula(texto, vale):
    assert escrita.numero(texto) == vale


def test_o_lugar_sem_pergunta_e_um_campo_por_linha_e_se_apaga(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    lugares = ler(quem, compra)[0]["lugares"]
    suplente, fiscal = "nome (Gestão do contrato), Suplente", "nome (Gestão do contrato), Fiscal"
    assert {suplente, fiscal} <= set(lugares) and len(lugares) == 4
    responde(quem, compra, lugares[suplente]["id"], {"texto": "Pessoa de Teste"})
    e, partes, _ = ler(quem, compra)
    assert [l[1] for l in partes[3]["quadros"][0]["linhas"]] == ["Pessoa de Teste", f"[FALTA: {fiscal}]"]
    # a tela continua com o campo, com o que ela escreveu, e o papel sai com o texto
    assert e["lugares"][suplente]["valor"] == "Pessoa de Teste" and e["partes"]["3"]["quadros"][0]["linhas"][0][1] == f"[FALTA: {suplente}]"
    responde(quem, compra, lugares[suplente]["id"], {"texto": " "}, visto=e["lugares"][suplente]["visto"])
    e, partes, _ = ler(quem, compra)
    assert partes[3]["quadros"][0]["linhas"][0][1] == f"[FALTA: {suplente}]" and e["partes"] == {}


def test_mudar_a_sugestao_troca_so_aquele_valor_e_a_origem_fica_fora_do_texto(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    (s,) = ler(quem, compra)[0]["sugestoes"]
    responde(quem, compra, s["id"], {"texto": "10 (dez) dias úteis"})
    e, partes, _ = ler(quem, compra)
    assert "em até 10 (dez) dias úteis." in partes[1]["texto"] and "12 meses" in partes[1]["texto"] and "sugest" not in partes[1]["texto"]
    assert (e["sugestoes"][0]["valor"], e["sugestoes"][0]["era"], e["sugestoes"][0]["id"]) == ("10 (dez) dias úteis", "5 (cinco) dias úteis", s["id"])
    responde(quem, compra, s["id"], {"texto": "5 (cinco) dias úteis"})
    e, partes, _ = ler(quem, compra)
    assert "em até 5 (cinco) dias úteis." in partes[1]["texto"] and e["sugestoes"] == [s]


def test_se_outra_pessoa_respondeu_no_meio_nada_se_grava(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    quantidade = ler(quem, compra)[0]["perguntas"][0]
    assert responde(quem, compra, quantidade["id"], opcao=0, visto="") == {"gravada": True}
    assert responde(quem, compra, quantidade["id"], opcao=0, visto="") == {"gravada": True}          # o segundo clique, ou o envio repetido
    antes = ler(quem, compra)[1]
    assert responde(quem, compra, quantidade["id"], opcao=1, visto="") == {"gravada": False, "mudou": True}
    assert responde(quem, compra, "p-0000000000", opcao=1, visto="") == {"gravada": False, "mudou": True}
    assert ler(quem, compra)[1] == antes
    # duas perguntas respondidas ao mesmo tempo por duas pessoas entram as duas
    preco = ler(quem, compra)[0]["perguntas"][1]
    assert responde(quem, compra, preco["id"], {id_do_lugar("preço unitário, item 1"): "2"}, visto="") == {"gravada": True}
    assert ler(quem, compra)[1][2]["quadros"][0]["linhas"][0] == ["1", "40", "R$ 2,00", "R$ 80,00"]


def test_a_parte_corrigida_a_mao_nao_e_trocada_e_a_pagina_mostra_a_frase(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    (s,) = ler(quem, compra)[0]["sugestoes"]
    responde(quem, compra, s["id"], {"texto": "10 (dez) dias úteis"})
    parte = ler(quem, compra)[1][1]
    certo("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO, ordem=1, sobre=parte["id"], texto="Reescrito pela pessoa: a troca sai em 10 (dez) dias úteis.")
    e, _, d = ler(quem, compra)
    assert e["sugestoes"] == [] and d["a_trocar"] is None
    sem_a_marca = {"qual": s["id"], "opcao": None, "valores": {"texto": "15 dias úteis"}, "visto": ""}
    r = chamar("documento.responder", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO, respostas=[sem_a_marca])["resultado"]
    assert r == {"gravada": False, "mudou": True, "sairam": [{"nome": "a sugestão “5 (cinco) dias úteis”", "dito": "15 dias úteis"}]}          # a frase saiu do texto, e a página mostra o que ela escreveu


def test_a_resposta_que_muda_mostra_a_frase_velha_da_parte_corrigida_a_mao(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, escrita.converter({ESTUDO: COM_IA_ESTUDO}, LISTA_COM_IA)[ESTUDO])
    quantidade = ler(quem, compra)[0]["perguntas"][0]
    responde(quem, compra, quantidade["id"], opcao=1)
    certo("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO, ordem=1, sobre=ler(quem, compra)[1][1]["id"], texto="1.1. A praça precisa de 48 vasos novos.")
    responde(quem, compra, quantidade["id"], {quantidade["campos"][0]["id"]: "60 vasos"}, opcao=2)
    _, partes, d = ler(quem, compra)
    assert partes[2]["texto"].endswith("A quantidade final é 60 vasos.") and "48 vasos" in partes[1]["texto"]
    (x,) = d["a_trocar"]["frases"]
    assert (x["valor"], x["agora"], x["ordem"], x["certo"]) == ("48 vasos", "60 vasos", 1, True)
    assert certo("documento.trocar_dado", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO, visto=d["a_trocar"]["visto"], escolhidas=[0])["feito"] is True
    _, partes, d = ler(quem, compra)
    assert partes[1]["texto"] == "1.1. A praça precisa de 60 vasos novos." and d["a_trocar"] is None and partes[1]["por"] == "pessoa"


def test_a_reescrita_recebe_as_respostas_e_a_que_chega_no_meio_nao_se_perde(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    e, _, _ = ler(quem, compra)
    responde(quem, compra, e["perguntas"][0]["id"], opcao=1)
    responde(quem, compra, e["sugestoes"][0]["id"], {"texto": "10 dias úteis"})
    responde(quem, compra, e["lugares"]["cargo (Gestão do contrato), Fiscal"]["id"], {"texto": "Fiscal de teste"})
    gravar(quem["saude"], compra, ESTUDO, a_conta(), de_novo=True)
    e, partes, _ = ler(quem, compra)
    assert partes[2]["quadros"][0]["linhas"][0][1] == "1.200" and "10 dias úteis" in partes[1]["texto"] and partes[3]["quadros"][0]["linhas"][1][2] == "Fiscal de teste"
    assert [(p["texto"], p["respondida"]) for p in e["perguntas"]] == [("Quantos vasos pequenos?", True), ("Qual é o preço de cada vaso?", False)]
    # a sugestão mudada ainda se muda outra vez, e a próxima escrita leva a última
    responde(quem, compra, e["sugestoes"][0]["id"], {"texto": "20 dias úteis"})
    assert "20 dias úteis" in ler(quem, compra)[1][1]["texto"]
    gravar(quem["saude"], compra, ESTUDO, a_conta(), de_novo=True)
    assert "20 dias úteis" in ler(quem, compra)[1][1]["texto"]
    # quem escreve leu a ficha antes da resposta: a do banco vale
    velha, agora = {"regras": {}, "decide": {}, "respostas": {}, "escrita": {TERMO: {"perguntas": []}}}, {"regras": {}, "decide": {}, "respostas": {"p-1": {}}, "escrita": {ESTUDO: {"perguntas": [1]}, TERMO: {"perguntas": [2]}}}
    assert ficha_guardada.com_as_correcoes(velha, agora) == {**agora, "escrita": {ESTUDO: {"perguntas": [1]}, TERMO: {"perguntas": []}}}


def test_depois_de_o_documento_ser_escrito_de_novo_a_resposta_ainda_muda_na_tabela_e_no_total(quem, versao):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    quantidade, preco = ler(quem, compra)[0]["perguntas"]
    campo = id_do_lugar("quantidade do item 1")
    fiscal = ler(quem, compra)[0]["lugares"]["nome (Gestão do contrato), Fiscal"]
    responde(quem, compra, quantidade["id"], {campo: "4000"}, opcao=2)
    responde(quem, compra, preco["id"], {id_do_lugar(f"preço unitário, item {n}"): "2" for n in (1, 2)})
    responde(quem, compra, fiscal["id"], {"texto": "Pessoa de Teste"})
    for dita, total in (("1200", "R$ 2.420,00"), ("50", "R$ 120,00")):          # a segunda escrita parte do que a primeira guardou
        gravar(quem["saude"], compra, ESTUDO, a_conta(), de_novo=True)
        e, partes, _ = ler(quem, compra)
        assert e["perguntas"][0]["respondida"] and e["lugares"]["nome (Gestão do contrato), Fiscal"]["valor"] == "Pessoa de Teste" and e["faltam"] == 3
        assert responde(quem, compra, quantidade["id"], {campo: dita}, opcao=2) == {"gravada": True}
        tabela, texto = (ler(quem, compra)[1][2][k] for k in ("quadros", "texto"))
        assert tabela[0]["linhas"][0][1] == dita and tabela[0]["linhas"][-1][-1] == total and texto.endswith(f"{total}.")
    responde(quem, compra, fiscal["id"], {"texto": ""}, visto=ler(quem, compra)[0]["lugares"]["nome (Gestão do contrato), Fiscal"]["visto"])
    assert ler(quem, compra)[1][3]["quadros"][0]["linhas"][1][1] == "[FALTA: nome (Gestão do contrato), Fiscal]"
    # a parte que a pessoa corrige à mão depois continua dela, e a resposta que muda não a troca
    certo("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO, ordem=2, sobre=ler(quem, compra)[1][2]["id"], texto="2.1. Escrito pela pessoa.")
    responde(quem, compra, quantidade["id"], {campo: "60"}, opcao=2)
    assert ler(quem, compra)[1][2]["texto"] == "2.1. Escrito pela pessoa."


def test_a_resposta_diz_quando_o_documento_mudou_alem_dela(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    e, partes, _ = ler(quem, compra)
    na_tela, (quantidade, preco) = max(p["id"] for p in partes.values()), e["perguntas"]

    def manda(qual, valores, opcao=None, visto=""):
        return certo("documento.responder", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO, respostas=[{"qual": qual, "opcao": opcao, "valores": valores, "visto": visto}], sobre=na_tela)
    assert manda(quantidade["id"], {}, 0) == {"gravada": True} == manda(quantidade["id"], {}, 0)          # a segunda é a mesma, mandada de novo porque a volta não chegou
    assert manda(preco["id"], {id_do_lugar("preço unitário, item 1"): "2"}) == {"gravada": True, "tambem_mudou": "uma parte"}
    gravar(quem["saude"], compra, ESTUDO, a_conta(), de_novo=True)
    cargo = e["lugares"]["cargo (Gestão do contrato), Fiscal"]["id"]
    assert manda(cargo, {"texto": "Fiscal de teste"}) == {"gravada": True, "tambem_mudou": "o texto todo"}
    assert manda(cargo, {"texto": "Outro"}) == {"gravada": False, "mudou": True, "tambem_mudou": "o texto todo"}


def test_so_quem_escreve_responde_e_so_antes_de_enviar(quem, ligada):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    p = ler(quem, compra)[0]["perguntas"][0]
    assert "não muda agora" in responde(quem, compra, p["id"], opcao=0, visto="", como="central")["recusado"]
    assert chamar("documento.responder", usuario_id=quem["obras"], processo_id=compra, tipo=ESTUDO, respostas=[{"qual": p["id"], "opcao": 0, "valores": {}, "visto": ""}])["resultado"].get("recusado")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    assert "não muda agora" in responde(quem, compra, p["id"], opcao=0, visto="")["recusado"]


@pytest.mark.parametrize("resposta", [{"qual": "x"}, {"qual": "p-0000000000", "opcao": "1", "valores": {}, "visto": ""}, {"qual": "l-0000000000", "opcao": None, "valores": {"texto": "[FALTA: x]"}, "visto": ""},
                                      {"qual": "l-0000000000", "opcao": None, "valores": {"texto": "x" * 4001}, "visto": ""}, {"qual": "../etc", "opcao": None, "valores": {}, "visto": ""}])
def test_a_resposta_fora_do_formato_e_recusada(quem, ligada, resposta):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    assert chamar("documento.responder", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO, respostas=[resposta])["resultado"]["recusado"]


def test_o_total_so_sai_da_tabela_que_se_entende():
    def total(cabeca, linha):
        return escrita.da_conta([{"ordem": 1, "texto": "", "quadros": [{"titulo": "", "cabeca": cabeca, "linhas": [linha]}]}])
    assert total(["Item", "Quantidade", "Valor unitário", "Valor total"], ["1", "1.000", "R$ 0,055", "[FALTA: t]"]) == {"t": "R$ 55,00"}
    assert total(["Item", "Quantidade", "Valor mensal por van", "Total em 12 meses"], ["1", "2", "R$ 10,00", "[FALTA: t]"]) == {}          # faltam os 12 meses na conta
    assert total(["Item", "Quantidade", "Valor unitário", "Valor total"], ["1", "10 a 20", "R$ 1,00", "[FALTA: t]"]) == {}
    assert total(["Item", "Quantidade", "Valor unitário", "Valor total"], ["1", "3 mil", "R$ 10,50", "[FALTA: t]"]) == {"t": "R$ 31.500,00"}
    assert total(["Item", "Quantidade", "Valor unitário", "Valor total"], ["1", "10 por escola", "R$ 10,50", "[FALTA: t]"]) == {}
    assert total(["Item", "Quantidade", "Valor unitário", "Valor total"], ["1", "10 caixas", "10,50 por caixa", "[FALTA: t]"]) == {"t": "R$ 105,00"}
    assert id_da_sugestao({"trecho": "A", "valor": "a"}) == id_da_sugestao({"trecho": "a", "valor": "a"}) and troca_do_dado.a_mao_com_a_resposta_velha([], []) == []


def corrige(quem, compra, ordem, texto, tipo=ESTUDO):  # noqa: F811
    return certo("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo=tipo, ordem=ordem, sobre=ler(quem, compra, tipo)[1][ordem]["id"], texto=texto)


def test_o_numero_da_tabela_ainda_muda_depois_que_a_pessoa_corrige_a_frase_da_mesma_parte(quem, versao):  # noqa: F811
    compra = no_estudo(quem, a_conta())
    quantidade, preco = ler(quem, compra)[0]["perguntas"]
    campo = id_do_lugar("quantidade do item 1")
    responde(quem, compra, quantidade["id"], {campo: "4000"}, opcao=2)
    responde(quem, compra, preco["id"], {id_do_lugar(f"preço unitário, item {n}"): "2" for n in (1, 2)})
    assert corrige(quem, compra, 2, "2.1. A conta foi feita pela secretaria.")["gravada"]
    for dita, total in (("40", "R$ 100,00"), ("50", "R$ 120,00")):
        e, partes, _ = ler(quem, compra)
        assert [p["respondida"] for p in e["perguntas"]] == [True, True]
        assert responde(quem, compra, quantidade["id"], {campo: dita}, opcao=2) == {"gravada": True}
        _, partes, _ = ler(quem, compra)
        assert partes[2]["quadros"][0]["linhas"][0][1] == dita and partes[2]["quadros"][0]["linhas"][-1][-1] == total
        assert partes[2]["texto"] == "2.1. A conta foi feita pela secretaria." and partes[2]["por"] == "pessoa"


def test_a_celula_trocada_por_outro_caminho_fica_e_as_outras_continuam_com_o_campo():
    e = a_conta()
    pronta = escrita.com_respostas(e, {e["perguntas"][0]["id"]: {"opcao": 1, "valores": {}}})
    sem = escrita.sem_as_respostas(e["partes"], pronta["partes"])
    assert [escrita.sem_resposta(p, sem) for p in pronta["partes"]] == e["partes"]
    parte = copy.deepcopy(pronta["partes"][1])
    parte["quadros"][0]["linhas"][1][1] = "12"
    volta = escrita.sem_resposta(parte, sem)["quadros"][0]["linhas"]
    assert volta[0][1] == "[FALTA: quantidade do item 1]" and volta[1][1] == "12"
    parte["quadros"][0]["linhas"].pop()          # outra tabela: nada do que estava guardado serve para ela
    assert escrita.sem_resposta(parte, sem)["quadros"] == parte["quadros"]
