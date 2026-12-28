"""O pedido abre e a pesquisa do objeto começa sozinha, na função do redator, com o banco de teste, o índice do dia de mentira e o modelo que falha de propósito. Nada pago roda aqui."""
from __future__ import annotations

import json
import sys
import threading
import time
from types import SimpleNamespace

import pytest

import contato
from contato import complemento_do_pedido, entrega_do_edital_de_fora, medidas_do_preco, nuvem, preparo_do_pedido
from contato import tela_do_documento as pagina
from contato.lambdas import compras_banco
from contato.lambdas import redator as na_nuvem
from tests.test_compra_em_andamento import abrir, banco, certo, piloto, quem  # noqa: F401
from tests.test_preparo_dos_precos import modelo as juiz_de_mentira
from tests.test_redator_na_nuvem import CopiasDaFuncaoDoBanco, ModeloDeMentira

DE_FORA = [{"orgao": f"Prefeitura {n}", "municipio": m, "uf": "MG", "objeto": f"Aquisição de cadeira de rodas com capacidade de {kg} kg", "chave": f"1122233300018{n}-1-00000{n}/2026"}
           for n, (m, kg) in enumerate((("Betim", 120), ("Ibirité", 120), ("Nova Lima", 100), ("Contagem", 90)))]
MEDIDAS = json.dumps({"simples": False, "medidas": [
    {"item": 1, "nome": "capacidade de peso", "pergunta": "Quantos quilos a cadeira aguenta?", "por_que": "A cadeira que aguenta mais peso custa mais.", "peso": 3, "unidade": "kg", "procura": "cadeira de rodas capacidade kg"}]})
PRIMEIRA, SEGUNDA = "primeira", "segunda"


@pytest.fixture
def caso(quem, monkeypatch):  # noqa: F811
    monkeypatch.setenv(na_nuvem.FUNCAO_DE_FORA, "de-fora")
    copias = CopiasDaFuncaoDoBanco()                      # a pesquisa e os preços andam juntos, cada um com a sua conexão, como na nuvem
    monkeypatch.setattr(compras_banco, "_abrir", copias.abrir)
    monkeypatch.setattr(compras_banco, "_soltar", copias.soltar)
    este = Caso(quem["saude"], abrir(quem["saude"]))
    yield este
    este.mentira.servidor.shutdown()
    for copia in copias.todas:
        copia.fechar()


class Caso:
    def __init__(self, usuario, compra):
        self.quem, self.mentira, self.de_fora, self.termos, self.pausas, self.modelo = {"usuario_id": usuario, "processo_id": compra}, ModeloDeMentira(), DE_FORA, {}, [], {PRIMEIRA: MEDIDAS, SEGUNDA: None}
        self.pedidos_de_fora: list[dict] = []
        self.mentira.responde = self.responder

    def responder(self, pedido, sistema):
        segunda = sistema == medidas_do_preco.chamada_dos_valores({"titulo": "", "itens": []}, [])[0]
        if not segunda:
            return self.modelo[PRIMEIRA]
        return self.modelo[SEGUNDA] or "{}"

    def invocar(self, funcao, pedido):
        if funcao == "de-fora":
            self.pedidos_de_fora.append(pedido)
            if isinstance(self.de_fora, Exception):
                raise self.de_fora
            if pedido["op"] == entrega_do_edital_de_fora.OP_OBJETOS:
                return {"ok": True, "op": pedido["op"], "resultado": {"compras": {t: self.de_fora for t in pedido["textos"]}}}
            return {"ok": True, "op": pedido["op"], "resultado": self.termos.get(pedido["chave"], {"situacao": "sem_documento", "texto": ""})}
        return json.loads(json.dumps(compras_banco.handler(pedido), default=float))

    def rodar(self, resta=lambda: 900.0, chamada=None):
        return na_nuvem.preparar({"op": "redator.preparar", **self.quem}, banco=na_nuvem.Banco("banco", invocar=self.invocar, dormir=self.pausas.append), cliente=self.mentira.cliente, resta=resta,
                                 chamada=chamada or juiz_de_mentira(), dormir=self.pausas.append)

    def objeto(self):
        return certo("compra.ler", **self.quem)["objeto"]


def test_a_pesquisa_fica_no_banco_e_a_pagina_e_o_redator_leem_dali(caso):
    assert certo("complemento.medidas", **caso.quem) == {"prontas": False, "perguntas": [], "resto": [], "vistas": False} and caso.objeto() is None
    assert caso.rodar()["situacao"] == "preparado"
    gravada = caso.objeto()
    assert gravada["medidas"] and "guardadas" not in gravada and not gravada["faltou"]
    da_tela = certo("complemento.medidas", **caso.quem)
    assert da_tela["prontas"] and [q["pergunta"] for q in da_tela["perguntas"]] == ["Quantos quilos a cadeira aguenta?"]
    chamadas = len(caso.mentira.pedidos)
    caso.rodar()                                              # a nuvem entregou o mesmo pedido duas vezes: nada é perguntado de novo
    assert len(caso.mentira.pedidos) == chamadas
    assert certo("chamadas_de_ia.relatorio")["total"]["chamadas"] >= chamadas


def test_a_compra_seguinte_igual_usa_o_que_a_primeira_leu_no_portal(caso, quem):  # noqa: F811
    longo = "A cadeira de rodas tem capacidade mínima de 130 kg. " + "O fornecimento segue a ordem da secretaria. " * 90
    caso.de_fora = [c for c in DE_FORA if c["municipio"] != "Contagem"]
    for c in caso.de_fora:
        caso.termos[c["chave"]] = {"situacao": "texto", "texto": longo + "Laudo de ensaio de laboratório acreditado."}
    caso.rodar()
    abertas = [p for p in caso.pedidos_de_fora if p["op"] == entrega_do_edital_de_fora.OP_TEXTO]
    assert len(abertas) == 3 and preparo_do_pedido.pesquisa.PAUSA_S in caso.pausas                  # um pedido por vez ao portal, com a pausa entre eles
    itens = [{"tipo": None, "codigo": None, "quantidade": "5", "texto": "cadeira de rodas dobrável", "unidade": "unidade"}]
    outra, de_obras = (certo("pedido.abrir", usuario_id=quem[s], secretaria=s, itens=itens)["id"] for s in ("saude", "obras"))
    temos = certo("complemento.do_mesmo_objeto", usuario_id=quem["saude"], processo_id=outra)
    assert [g["orgao"] for g in temos["guardadas"]] == [f"{c['orgao']} (MG)" for c in caso.de_fora]
    assert certo("complemento.do_mesmo_objeto", usuario_id=quem["obras"], processo_id=de_obras)["guardadas"] == []          # nada de outra secretaria aparece
    segunda = Caso(quem["saude"], outra)
    segunda.rodar()
    segunda.mentira.servidor.shutdown()
    assert not [p for p in segunda.pedidos_de_fora if p["op"] == entrega_do_edital_de_fora.OP_TEXTO] and segunda.objeto()["repetidos"]


def test_quem_confirma_logo_depois_de_abrir_nao_paga_a_pesquisa_de_novo(caso):
    """As duas rodadas na mesma hora, com o clique repetido junto. A segunda e a terceira esperam a primeira, e o modelo responde uma vez a cada pergunta: a do objeto e a de cada item."""
    juiz, feitas, saidas, trava = juiz_de_mentira(), [], [], threading.Lock()

    def conta(chave, corpo):
        with trava:
            feitas.append(json.dumps(corpo, sort_keys=True, default=str))
        time.sleep(0.05)
        return juiz(chave, corpo)
    caso.mentira.sempre = lambda: time.sleep(0.2)
    evento = {"op": "redator.preparar", **caso.quem}
    uma = lambda: saidas.append(na_nuvem.preparar(evento, banco=na_nuvem.Banco("banco", invocar=caso.invocar, dormir=lambda s: time.sleep(0.05)), cliente=caso.mentira.cliente,  # noqa: E731
                                                  resta=lambda: 900.0, chamada=conta, dormir=lambda s: time.sleep(0.01)))
    fios = [threading.Thread(target=uma) for _ in range(3)]
    for f in fios:
        f.start()
    for f in fios:
        f.join(60)
    assert [s["situacao"] for s in saidas] == ["preparado"] * 3 and caso.objeto()["medidas"]
    assert len(caso.mentira.pedidos) == len(set(map(str, caso.mentira.pedidos))) and len(caso.mentira.pedidos) in (1, 2)          # a pergunta do objeto e, quando sobra medida, a dos valores
    assert len(feitas) == 3          # as três respostas da maioria, sobre o único item, pagas uma vez só. Sem a vez eram nove


def test_a_vez_e_de_uma_rodada_so_e_a_que_morreu_a_perde(caso, banco, quem):  # noqa: F811
    pede = lambda de, **mais: certo("complemento.pegar_a_vez", trabalho="preparo", quem=de, **caso.quem, **mais)  # noqa: E731
    primeira = pede("rodada-um", segundos=90)
    assert primeira["minha"] and pede("rodada-dois") == {"minha": False, "ate": primeira["ate"], "desde": primeira["desde"]} and pede("rodada-um", segundos=90)["minha"]
    assert certo("complemento.pegar_a_vez", trabalho="modelo", quem="rodada-dois", **caso.quem)["minha"]          # escolher o modelo é outro trabalho
    assert certo("complemento.soltar_a_vez", trabalho="preparo", quem="rodada-dois", **caso.quem) == {"soltou": False}
    assert pede("rodada-um", segundos=1)["minha"]
    time.sleep(1.1)
    assert pede("rodada-dois")["minha"] and not pede("rodada-um")["minha"]          # quem morreu não solta, e a vez vence
    assert caso.objeto() is None and "recusado" in pede("curta")                     # a vez não aparece como pesquisa em lugar nenhum
    assert certo("complemento.pegar_a_vez", trabalho="preparo", quem="rodada-tres", usuario_id=quem["obras"], processo_id=caso.quem["processo_id"]) == {"minha": False, "ate": None, "desde": None, "parar": True}


def test_o_que_a_pessoa_respondeu_nao_se_perde_quando_a_pesquisa_volta(caso, banco):  # noqa: F811
    caso.rodar()
    chave = certo("complemento.medidas", **caso.quem)["perguntas"][0]["chave"]
    antes = complemento_do_pedido._da_pesquisa(banco, caso.quem["processo_id"])
    complemento_do_pedido._gravar(banco, caso.quem["usuario_id"], caso.quem["processo_id"], "objeto", None, medidas_do_preco.responder(antes, {chave: "160 kg"}), [], antes["origem"], pelo_modelo=True, confirmado=True)
    banco.commit()
    certo("complemento.guardar_objeto", pesquisa=antes, **caso.quem)
    assert certo("complemento.medidas", **caso.quem)["perguntas"][0]["resposta"] == "160 kg"


def test_o_modelo_que_nao_responde_nao_grava_pesquisa_vazia_e_a_fonte_fora_do_ar_nao_cala_a_outra(caso, capsys):
    caso.mentira.sempre = lambda: "529"
    com_pressa = iter([900.0] * 6 + [100.0] * 400)
    assert caso.rodar(resta=lambda: next(com_pressa))["situacao"] == "preparado" and caso.objeto() is None          # gravada vazia, ela valeria como "nada a perguntar"
    assert "objeto_sem_modelo" in capsys.readouterr().out
    caso.mentira.sempre, caso.de_fora = lambda: None, nuvem.NuvemErro("fora do ar")
    caso.rodar()
    assert caso.objeto()["medidas"]


def test_a_chave_sem_credito_manda_o_aviso_e_nao_a_pessoa(caso):
    caso.mentira.sem_credito.add(caso.mentira.chave)
    assert caso.rodar() == {"situacao": "sem_credito", "motivo": "o crédito acabou"}


def test_quem_nao_ve_a_compra_nao_prepara_nem_grava(caso, quem):  # noqa: F811
    de_outro = {"usuario_id": quem["obras"], "processo_id": caso.quem["processo_id"]}
    assert na_nuvem.preparar({"op": "redator.preparar", **de_outro}, banco=na_nuvem.Banco("banco", invocar=caso.invocar), cliente=caso.mentira.cliente, resta=lambda: 900.0)["situacao"] == "ninguem_espera"
    pesquisa = {"origem": "x", "medidas": [], "simples": True}
    assert "recusado" in certo("complemento.guardar_objeto", pesquisa=pesquisa, **de_outro) and "recusado" in certo("complemento.do_mesmo_objeto", **de_outro)
    assert "recusado" in certo("complemento.guardar_objeto", pesquisa={"medidas": []}, **caso.quem) and "recusado" in certo("complemento.descricoes_pagas", textos=[])
    with pytest.raises(ValueError, match="EventoInvalido"):
        na_nuvem.preparar({"op": "redator.preparar", "usuario_id": 1}, banco=None, cliente=None, resta=lambda: 900.0)


def test_a_funcao_do_indice_responde_so_com_o_objeto_e_sem_ir_ao_portal(monkeypatch):
    vistos = []

    def buscar(_ix, *, objeto, **mais):
        vistos.append((objeto, mais))
        if len(objeto) < 4:
            from contato.compra_parecida_na_captacao import EntradaInvalida
            raise EntradaInvalida("curto")
        return {"compras": [{"orgao": "Prefeitura", "municipio": "Betim", "uf": "MG", "objeto": "cadeira", "valor": 10, "baixar": {"compra": {"chave": "1-1-1/2026"}}}, {"orgao": "Outra", "municipio": "X", "uf": "SP", "objeto": "cadeira", "baixar": {}}]}
    falso = SimpleNamespace(buscar=buscar, IndiceAusente=type("IndiceAusente", (RuntimeError,), {}))          # o de verdade pede o numpy
    monkeypatch.setitem(sys.modules, "contato.indice_de_fora", falso)
    monkeypatch.setattr(contato, "indice_de_fora", falso, raising=False)
    monkeypatch.setitem(entrega_do_edital_de_fora.objetos_de_fora.__kwdefaults__, "indice", lambda: "o índice")
    r = entrega_do_edital_de_fora.handler({"op": "edital_de_fora.objetos", "textos": ["cadeira de rodas", "x"]})
    assert r["ok"] and r["resultado"]["compras"]["x"] == [] and [c["chave"] for c in r["resultado"]["compras"]["cadeira de rodas"]] == ["1-1-1/2026", None]
    assert vistos[0][1]["compra_pelo_contrato"] is True and set(r["resultado"]["compras"]["cadeira de rodas"][0]) == {"orgao", "municipio", "uf", "objeto", "chave"}
    assert entrega_do_edital_de_fora.handler({"op": "edital_de_fora.objetos", "textos": []})["ok"] is False


def test_a_tela_dispara_o_preparo_quando_o_pedido_abre_e_nao_espera(monkeypatch, capsys):
    chamadas = []
    monkeypatch.setenv(pagina.VARIAVEL_DO_REDATOR, "o-redator")
    monkeypatch.setattr(nuvem, "disparar", lambda funcao, evento: chamadas.append((funcao, evento)))
    pagina.preparar_o_pedido(3, 41)
    pagina.preparar_o_pedido(3, 41, confirmado=True)          # quem confirmou pode fechar a página
    assert chamadas == [("o-redator", {"op": "redator.preparar", "usuario_id": 3, "processo_id": 41}), ("o-redator", {"op": "redator.preparar", "usuario_id": 3, "processo_id": 41, "confirmado": True})]

    def recusa(*_):
        raise nuvem.NuvemErro("a AWS recusou")
    monkeypatch.setattr(nuvem, "disparar", recusa)
    pagina.preparar_o_pedido(3, 41)                            # a página segue: o estudo técnico faz a pesquisa quando for escrito
    assert "preparo do pedido" in capsys.readouterr().err
    monkeypatch.delenv(pagina.VARIAVEL_DO_REDATOR)
    pagina.preparar_o_pedido(3, 41)
