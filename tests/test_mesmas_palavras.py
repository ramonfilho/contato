"""As mesmas palavras dão a mesma resposta na tela Compras parecidas, com qualquer caixa, com espaço a mais e com ou sem acento (26/12/2026)."""
import itertools
import json

import pytest

from contato import base_de_leitura, compras_para_escolher as escolher, db, respostas_guardadas
from contato import entrega_do_edital_de_fora as entrega
from contato import juiz_da_base_de_leitura as juiz
from contato import tela_compras_parecidas as pagina
from contato import tela_do_piloto as tela
from contato import vetor_de_sentido as sentido
from contato.lambdas import compras_banco
from contato.mesmas_palavras import chave_da_resposta, mesmas_palavras, para_o_modelo
from scripts.acentos_da_base import acentos

FORMAS = ["oxigênio medicinal", "Oxigênio medicinal", "OXIGÊNIO MEDICINAL", "oxigenio medicinal", "  Oxigenio   MEDICINAL ", "oxige\u0302nio medicinal"]
A, B = "18715508000131-1-000137/2025", "18715508000131-1-000044/2026"


@pytest.fixture
def con(banco_url):
    conexao = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield conexao
    conexao.close()


def test_toda_forma_vira_uma_so():
    assert {mesmas_palavras(f) for f in FORMAS} == {"oxigenio medicinal"}
    assert mesmas_palavras("Papel A4,  75 g/m²") == "papel a4, 75 g/m2" and mesmas_palavras("") == ""
    assert {para_o_modelo(f) for f in FORMAS} == {"oxigênio medicinal"} and para_o_modelo("LICITACAO  para AQUISIÇÃO de xyzwt") == "licitação para aquisição de xyzwt"


def test_o_acento_que_volta_e_o_mais_comum_da_base():
    textos = ["Oxigênio e oxigênio, OXIGENIO OXIGENIO OXIGENIO"] * 3 + ["secretaria " * 9 + "secretária"] + ["único"] * 4
    assert acentos(textos) == {"oxigenio": "oxigênio"}      # a palavra toda em maiúscula não conta, "secretária" é a menos comum, e "único" apareceu pouco


def test_os_modelos_recebem_o_mesmo_texto_e_o_objeto_da_compra_vai_como_esta():
    pedidos = []

    def invocar(_funcao, evento):
        pedidos.append(evento["textos"])
        return {"ok": True, "modelo": sentido.MODELO, "dimensoes": sentido.DIMENSOES, "ms": 1, "vetores": [sentido.para_base64([1.0] + [0.0] * (sentido.DIMENSOES - 1))]}
    for f in FORMAS:
        sentido.vetores([f], sentido.TIPO_PEDIDO, invocar)
    sentido.vetores(["Aquisição de OXIGÊNIO"], sentido.TIPO_COMPRA, invocar)      # mudar este pediria refazer o vetor de toda compra guardada
    assert pedidos == [["oxigênio medicinal"]] * len(FORMAS) + [["Aquisição de OXIGÊNIO"]]
    lista = [{"numero": 1, "chave_compra": A, "objeto": "Dispositivos para Oxigenoterapia"}]
    perguntas = {juiz.pergunta(f, lista) for f in FORMAS}
    assert len(perguntas) == 1 and "1. Dispositivos para Oxigenoterapia" in perguntas.pop()
    assert len({juiz.chave_da_relacao(f, "Dispositivos") for f in FORMAS}) == 1
    assert juiz.chave_da_relacao("oxigênio", "Cateter") != juiz.chave_da_relacao("oxigênio", "Máscara")


def test_a_primeira_resposta_vale_ate_vencer(con):
    executar = lambda op, **a: compras_banco.executar(con, f"respostas_guardadas.{op}", a)  # noqa: E731
    x, y = "a" * 64, "b" * 64
    assert executar("ler", chaves=[x, y]) == {"respostas": {}}
    assert executar("guardar", respostas={x: {"escolha": A}}) == {"guardadas": 1} and executar("guardar", respostas={x: {"escolha": B}}) == {"guardadas": 0}
    assert executar("ler", chaves=[x, y]) == {"respostas": {x: {"escolha": A}}}
    con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = now() - make_interval(days => %s)", (respostas_guardadas.VALE_POR_DIAS,))
    assert executar("ler", chaves=[x]) == {"respostas": {}} and executar("guardar", respostas={x: {"escolha": B}}) == {"guardadas": 1}
    for op, ruim in (("ler", {"chaves": []}), ("ler", {"chaves": ["curta"]}), ("ler", {"chaves": [x] * 21}), ("guardar", {"respostas": {x: {"t": "z" * 5000}}})):
        with pytest.raises(compras_banco.EventoInvalido):
            executar(op, **ruim)


def _banco(con, listas):
    """O banco de verdade só para as respostas. As candidatas são as de `listas`, e a chave é a da função."""
    def chamar(op, argumentos, leitura_s=None):
        if op.startswith("respostas_guardadas."):
            return compras_banco.executar(con, op, argumentos)
        if op == "compras_para_escolher.preparar":
            return {"versao": "1", "palavras": {}}
        if op == "compras_para_escolher.cartoes":
            return {"candidatas": argumentos["candidatas"]}
        lista = [{"chave_compra": c, "objeto": c, "objeto_para_o_juiz": c, "linhas_da_mesma_compra": [c], "mesma_secretaria": False} for c in listas[0]]
        chave = chave_da_resposta("escolha", argumentos["pergunta"], mesmas_palavras(argumentos["objeto"]), listas[0])
        return {"candidatas": lista, "chave_da_resposta": chave, "resposta_guardada": respostas_guardadas.ler(con, [chave]).get(chave)}
    return chamar


def test_o_modelo_que_muda_de_ideia_responde_uma_vez_so_as_mesmas_palavras(con):
    listas, vez = [[A, B]], itertools.count()
    respostas = [{"escolha": A}, {"escolha": None, "parecida": B}, {"escolha": None}]
    banco = _banco(con, listas)
    guardar = lambda r: banco("respostas_guardadas.guardar", {"respostas": r})  # noqa: E731
    busca = lambda f: pagina.listar(banco, 1, tipo="edital", objeto=f, vetor=lambda _: (None, {}), julgar=lambda o, c: respostas[next(vez) % 3], guardar=guardar)  # noqa: E731
    vistas = [busca(f) for f in FORMAS]
    assert next(vez) == 1 and {(v["sugerida"], v["modelo_disse"], tuple(c["chave_compra"] for c in v["compras"])) for v in vistas} == {(A, "escolheu", (A, B))}
    assert "resposta_guardada" not in vistas[0]["medida"] and all(v["medida"]["resposta_guardada"] for v in vistas[1:])
    listas[0] = [B, A]                                                                   # a lista mudou: a pergunta é outra, e o modelo responde de novo
    assert busca("oxigênio medicinal")["modelo_disse"] == "nenhuma" and busca("OXIGENIO MEDICINAL")["modelo_disse"] == "nenhuma"


def test_a_falha_do_modelo_nao_fica_guardada(con):
    def caiu(_o, _c):
        raise juiz.ErroDoJuiz("fora do ar")
    guardadas = []
    r = pagina.listar(_banco(con, [[A]]), 1, tipo="edital", objeto="oxigênio", vetor=None, julgar=caiu, guardar=guardadas.append)
    assert r["modelo_disse"] == "falhou" and guardadas == []


def test_o_banco_da_a_mesma_chave_as_mesmas_palavras_e_outra_a_outra_pergunta(con, monkeypatch):
    class Quem:
        prefeitura_id = 1
    monkeypatch.setattr(base_de_leitura, "candidatas_de_contagem", lambda *a, **k: [{"chave_compra": A, "objeto": "Cateter"}])
    monkeypatch.setattr(escolher, "_quem_pede", lambda *_: Quem)
    chave = lambda objeto, pergunta="a" * 64: escolher.candidatas(con, 1, tipo="edital", objeto=objeto, com_o_cartao=False, pergunta=pergunta)["chave_da_resposta"]  # noqa: E731
    assert len({chave(f) for f in FORMAS}) == 1 and chave("oxigênio medicinal", "b" * 64) != chave("oxigênio medicinal") != chave("oxigênio")
    with pytest.raises(escolher.EntradaInvalida):
        chave("oxigênio", "curta")
    assert "chave_da_resposta" not in escolher.candidatas(con, 1, tipo="edital", objeto="oxigênio", com_o_cartao=False)


def test_a_etiqueta_guardada_nao_e_perguntada_de_novo(con, monkeypatch):
    segredo, perguntadas = "s" * 40, []
    fonte = tela.Fonte(lambda op, a, leitura_s=None: compras_banco.executar(con, op, a), disparar=lambda op, a: compras_banco.executar(con, op, a))
    monkeypatch.setattr(tela, "dizer_as_relacoes", lambda o, c: perguntadas.append(o) or {
        "relacao": {x["chave"]: "parecida" if len(perguntadas) == 1 else "nenhuma" for x in c}, "custo_usd": 0, "ms": 1})

    def etiqueta(texto):
        lista = pagina.selar(segredo, {"u": 1, "x": texto, "q": [[A, "Cateter"]], "m": "escolheu"})
        return json.loads(pagina._relacoes(tela, {"lista": lista}, fonte, 1, segredo)["body"])
    assert [etiqueta(f) for f in FORMAS] == [{A: "parecida"}] * len(FORMAS) and len(perguntadas) == 1


class _Deposito:
    vistos = None

    def __init__(self):
        self.guardadas = {}

    def resposta(self, nome):
        return self.guardadas.get(nome)

    def guardar_resposta(self, nome, resposta):
        self.guardadas[nome] = resposta


def test_as_compras_de_outros_orgaos_sao_as_mesmas_para_as_mesmas_palavras(monkeypatch):
    buscas, deposito, situacao = [], _Deposito(), ["encontradas"]
    monkeypatch.setattr(entrega, "sugerir", lambda objeto, *a, **k: buscas.append(objeto) or {
        "situacao": situacao[0], "compras": [{"chave": str(len(buscas))}], "custo_do_modelo_usd": 0.01})
    monkeypatch.setattr(entrega, "PROCURA_PADRAO", None)
    pede = lambda **e: entrega.sugerir_ou_repetir({"op": entrega.OP_SUGERIR, **e}, e.get("documento", "edital"), deposito)  # noqa: E731
    vistas = [pede(objeto=f, nomes=[f"nome {n}"]) for n, f in enumerate(FORMAS)]          # os nomes mudam a cada vez, e a resposta não
    assert len(buscas) == 1 and all(v["compras"] == [{"chave": "1"}] for v in vistas) and vistas[1]["de_onde"] == "resposta_guardada"
    for outro in ({"documento": "estudo_tecnico"}, {"forma": "dispensa"}, {"prova": True}):
        pede(objeto=FORMAS[0], **outro)
    assert len(buscas) == 4
    monkeypatch.setattr(entrega, "_codigo_no_ar", lambda: "outra versão")                 # a publicação de uma busca nova não repete a resposta da antiga
    pede(objeto=FORMAS[0])
    situacao[0] = "juiz_falhou"
    for _ in range(2):
        pede(objeto="papel")
    assert len(buscas) == 7                                                               # a falha não fica guardada
