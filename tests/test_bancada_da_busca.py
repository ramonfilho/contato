"""A bancada que mede a busca das compras parecidas no Mac, antes de publicar (scripts/bancada_da_busca, Decisão 233): a conta e o conjunto de resposta
conhecida, os conjuntos fechados, a cópia da base com a conferência dela, a versão rodada num processo à parte e o arquivo da medida.
O ar é um segundo esquema do Postgres de teste, o vetor é inventado e o programa do Claude é um roteiro que escolhe pela palavra em comum. Nada sai para a rede."""
from __future__ import annotations

import base64
import gzip
import json
import random
import re
import stat
import struct
import sys
import time
from pathlib import Path

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db, vetor_de_sentido
from contato.lambdas import compras_banco
from scripts.bancada_da_busca import __main__ as comando
from scripts.bancada_da_busca import conjuntos, conta, copia, medida, relatorio, roda, versoes
from tests.conftest import url_admin_teste
from tests.test_base_de_leitura import EDITAL, FORA, MUNICIPIO, TR, _compra_com_partes, _parte, _texto

RAIZ = Path(__file__).resolve().parents[1]
K = conta._k


# ------------------------------------------------------------------------------------------------------------------------------- a conta

def test_o_conjunto_conhecido_bate_e_pega_o_erro_de_24_de_dezembro(monkeypatch):
    """O programa antigo só tirava a compra à parte pelo nome do campo, e a que vinha como valor contava como certa."""
    conta.confere_o_conhecido()
    monkeypatch.setattr(conta, "_lugar", lambda campos, marcas: "a_parte" if conta.A_PARTE.intersection(campos) else "parecidas" if conta.PARECIDAS.intersection(campos) else "certas")
    with pytest.raises(conta.GabaritoEstranho, match="resposta conhecida"):
        conta.confere_o_conhecido()


@pytest.mark.parametrize("como", [
    {"a_parte": [K(2)]}, {"nao_vale": {"motivo": "outro público", "compras": [K(2)]}}, {"quase_iguais": [{"chave_da_compra": K(2), "situacao": "a_parte"}]},
    {"outras_do_mesmo_objeto": [{"linhas_da_compra": [K(2)], "situacao": "À parte"}]}, {"aceitas": [{"chave": K(2), "status": "não vale"}]},
    {"outras": {K(2): "a_parte"}}, {"outras": {K(2): {"situacao": "nao_vale"}}}])
def test_a_compra_a_parte_sai_venha_como_nome_ou_como_valor(como):
    assert conta.separa({"chave_da_compra": K(1), **como}) == {"certas": [K(1)], "aceitas": [], "a_parte": [K(2)], "parecidas": []}


def test_a_que_vale_fica_ao_lado_e_a_citada_numa_frase_nao_conta():
    separado = conta.separa({"conjunto": "compra_real", "chave_da_compra": K(1), "linhas_da_compra": [K(1), K(11)], "titulos_dos_documentos": [{"chave": K(1), "situacao": "citou"}],
                             "quase_iguais": [{"chave_da_compra": K(2), "situacao": "vale", "motivo": f"é a {K(3)} com outro número"}]})
    assert separado == {"certas": [K(1), K(11)], "aceitas": [K(2)], "a_parte": [], "parecidas": []}


@pytest.mark.parametrize(("gabarito", "motivo"), [
    ({"chave_da_compra": K(1), "outras_do_mesmo_objeto": [{"chave_da_compra": K(2)}]}, "não diz se vale"),
    ({"chave_da_compra": K(1), "campo_novo": [K(2)]}, "campo_novo"),
    ({"certas": [K(1)], "a_parte": [K(1)]}, "à parte"),
    ({"conjunto": "compra_real", "chave_da_compra": "nenhuma"}, "compra_real"),
    ({"conjunto": "nunca_comprada", "certas": [K(1)]}, "nunca_comprada")])
def test_gabarito_que_a_conta_nao_entende_para_em_vez_de_virar_certa(gabarito, motivo):
    with pytest.raises(conta.GabaritoEstranho, match=motivo):
        conta.separa(gabarito)


def test_a_compra_fora_da_copia_sai_da_conta():
    caso = {"n": "1", "certas": [K(1)], "aceitas": [], "a_parte": [], "parecidas": []}
    resposta = {"cartoes": [[K(5)]], "lista": [[K(5)]], "selecionada": None, "disse": "nenhuma"}
    assert conta.julga(caso, resposta, {K(5)})["tipo"] == "fora_da_base" and conta.julga(caso, resposta, {K(1)})["certa_nas_3"] is None


def _linhas(*lugares):
    """Um pedido de compra real por lugar em que a certa saiu (None fora das 3), selecionada quando está em primeiro."""
    return [{"n": str(i), "tipo": "certa", "disse": "escolheu", "leu": 20, "a_parte_em_primeiro": False, "certa_na_lista": 1, "aceita_na_lista": 1, "certa_nas_3": x, "aceita_nas_3": x,
             "certa_selecionada": x == 1, "aceita_selecionada": x == 1} for i, x in enumerate(lugares, 1)]


def test_a_regua_do_ramon():
    """"A régua é 9 de 10 certo e 10 de 10 entre as opções.\""""
    resultado = lambda *lugares: conta.contra_a_regua(conta.soma(_linhas(*lugares)))["resultado"]
    assert resultado(*[1] * 9, 3) == conta.PASSA
    assert resultado(*[1] * 9, None) == conta.NAO_PASSA          # 9 de 10 certo, e uma fora das opções
    assert resultado(*[1] * 8, 2, 3) == conta.NAO_PASSA
    so_em_primeiro = _linhas(*[1] * 10)
    for linha in so_em_primeiro[:2]:
        linha["certa_selecionada"] = False
    assert conta.contra_a_regua(conta.soma(so_em_primeiro))["resultado"] == conta.DEPENDE
    assert conta.contra_o_limite_do_tempo([2.0, 3.0])["resultado"] == conta.PASSA and conta.contra_o_limite_do_tempo([2.0, 3.01]) == {
        "pedidos": 2, "acima_de_3_s": 1, "resultado": conta.NAO_PASSA}


def test_ganhou_e_perdeu_contra_o_ar():
    c = conta.compara(_linhas(1, 2, None, 1), _linhas(1, 1, 3, 2))
    assert c["certa_em_primeiro"] == {"ganhou": ["2"], "perdeu": ["4"], "chance_do_acaso": 1.0} and c["certa_entre_as_3"]["ganhou"] == ["3"]
    assert conta.chance(15, 3) == pytest.approx(0.0075, abs=1e-4) and conta.chance(0, 0) == 1.0


# -------------------------------------------------------------------------------------------------------------------- os conjuntos fechados

@pytest.fixture
def pasta(tmp_path, monkeypatch):
    for nome, valor in (("DADOS", tmp_path), ("PASTA", tmp_path / "bancada"), ("FECHADA", tmp_path / "bancada" / "nao_abrir"), ("USADAS", tmp_path / "bancada" / "compras_usadas.txt")):
        monkeypatch.setattr(conjuntos, nome, valor)
    return tmp_path


def _conjunto(pasta, *certas, texto="comprar lanche inventado"):
    (pasta / "p.json").write_text(json.dumps([{"n": i, "pedido": f"{texto} {i}", "tipo": "edital", "forma": ""} for i, _ in enumerate(certas, 1)]))
    (pasta / "g.json").write_text(json.dumps({"feito_em": "hoje", "pedidos": [{"n": i, "certas": [K(c)]} for i, c in enumerate(certas, 1)]}))
    return pasta / "p.json", pasta / "g.json"


def test_o_conjunto_guardado_nao_mostra_pedido_nem_compra(pasta):
    resumo = conjuntos.guardar("prova-a", "fixo", *_conjunto(pasta, 1, 2))
    assert resumo["pedidos"] == resumo["de_compra_real"] == 2 and "lanche" not in json.dumps(resumo) and K(1) not in json.dumps(resumo)
    (arquivo,) = conjuntos.FECHADA.glob("*")
    assert b"lanche" not in arquivo.read_bytes() and "nao_abrir" in (conjuntos.PASTA / "LEIA_ANTES.txt").read_text()
    aberto = conjuntos.abrir("prova-a")
    assert aberto["casos"][0] == {"n": "1", "pedido": "comprar lanche inventado 1", "tipo": "edital", "forma": None, "secretaria": None, "certas": [K(1)], "aceitas": [], "a_parte": [], "parecidas": []}
    with pytest.raises(conjuntos.ConjuntoRecusado, match="não se troca"):
        conjuntos.guardar("prova-a", "fixo", *_conjunto(pasta, 3))


def test_o_inedito_recusa_compra_usada_e_decide_uma_versao_so(pasta):
    with pytest.raises(conjuntos.ConjuntoRecusado, match="lista das compras usadas"):
        conjuntos.guardar("novo", "inedito", *_conjunto(pasta, 5))
    conjuntos.guardar("prova-a", "fixo", *_conjunto(pasta, 1, 2))
    with pytest.raises(conjuntos.ConjuntoRecusado, match="1 pedidos já foi usada") as erro:
        conjuntos.guardar("novo", "inedito", *_conjunto(pasta, 5, 2))
    assert K(2) not in str(erro.value)
    conjuntos.guardar("novo", "inedito", *_conjunto(pasta, 5, 6))
    assert conjuntos.usadas()[K(6)] == "conjunto novo" and conjuntos.decide(conjuntos.abrir("novo"), "abc")
    conjuntos.anotar_medida("novo", "abc", Path("medida.txt"))
    assert conjuntos.decide(conjuntos.abrir("novo"), "abc") and not conjuntos.decide(conjuntos.abrir("novo"), "def")
    assert not conjuntos.decide(conjuntos.abrir("prova-a"), "abc")


def test_pedido_sem_gabarito_e_recusado(pasta):
    pedidos, gabarito = _conjunto(pasta, 1, 2)
    gabarito.write_text(json.dumps([{"n": 1, "certas": [K(1)]}]))
    with pytest.raises(conjuntos.ConjuntoRecusado, match="1 pedidos não têm gabarito"):
        conjuntos.guardar("prova-a", "fixo", pedidos, gabarito)


# ------------------------------------------------------------------------------------------------------------------------------- a base

OBJETOS = ("Aquisição de café torrado e moído", "Locação de ambulância com motorista", "Reforma do telhado da escola municipal", "Contratação de show de música para o aniversário da cidade",
           "Aquisição de papel sulfite", "Serviço de vigilância armada")


def _vetor(texto: str) -> list[float]:
    """Um vetor inventado, sempre o mesmo para o mesmo texto. As palavras em comum aproximam."""
    soma = [0.0] * vetor_de_sentido.DIMENSOES
    for palavra in texto.lower().split():
        r = random.Random(palavra)
        soma = [s + r.gauss(0, 1) for s in soma]
    tamanho = sum(s * s for s in soma) ** 0.5
    return [s / tamanho for s in soma]


def _funcao_do_vetor(_funcao, evento):
    vetores = [base64.b64encode(struct.pack(f"<{vetor_de_sentido.DIMENSOES}f", *_vetor(t))).decode() for t in evento["textos"]]
    return {"ok": True, "modelo": vetor_de_sentido.MODELO, "dimensoes": vetor_de_sentido.DIMENSOES, "vetores": vetores, "ms": 5.0}


def _preencher(con):
    vetor_de_sentido.preencher(lambda op, a: compras_banco.executar(con, op, a), _funcao_do_vetor)


@pytest.fixture
def ar_url(novo_banco_url):
    return novo_banco_url()


@pytest.fixture
def no_ar(ar_url):
    """O banco do ar, de mentira: cada documento cita o número da compra dele, em duas partes que dividem a página 3."""
    con = db.conectar("compras", ar_url, pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara="c" * 20)
    for n, objeto in enumerate(OBJETOS, 1):
        dividida = f"fim do edital e ANEXO I {n}"
        _compra_com_partes(con, MUNICIPIO, n, objeto, _parte(EDITAL, 1, [f"EDITAL Processo {n}/2026 " + _texto(n, 60), "clausulas", dividida]), _parte(TR, 3, [dividida, _texto(100 + n, 60)]))
        con.execute("UPDATE texto_do_documento_da_compra SET texto = replace(texto, %s || E'\\f' || %s, %s) WHERE texto LIKE '%%' || %s || '%%'", (dividida, dividida, dividida, dividida))
    _compra_com_partes(con, FORA, 90, "Compra de outro município", _parte(TR, 1, [_texto(90, 30)]))
    con.execute("UPDATE parte_do_documento_da_compra SET vigente = FALSE WHERE chave_compra = %s", (f"{MUNICIPIO}-1-000006/2026",))       # um texto que ficou sem partes
    _preencher(con)
    con.execute("DELETE FROM vetor_de_sentido_da_compra WHERE chave_compra = %s", (f"{MUNICIPIO}-1-000005/2026",))                       # uma compra que ainda não tem vetor
    yield con
    con.close()


def _ar(con, troca=None):
    def invocar(evento):
        op, argumentos = evento["op"], {k: v for k, v in evento.items() if k != "op"}
        if troca and op == "partes_do_documento_da_compra.buscar":
            chave = argumentos["chave_compra"]
            return {"ok": True, "resultado": {**invocar_de_verdade({**argumentos, "chave_compra": troca(chave)}, op), "chave_compra": chave}}
        return {"ok": True, "resultado": invocar_de_verdade(argumentos, op)}

    def invocar_de_verdade(argumentos, op):
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    return copia.Ar(invocar)


@pytest.fixture
def copiada(no_ar, novo_banco_url):
    """copiada(ar) devolve a conexão da cópia montada, com os vetores."""
    abertas = []

    def montar(ar, ate=None):
        url = novo_banco_url()
        con = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)
        abertas.append(con)

        def outra():
            abertas.append(db.conectar("compras", url, migrar_ao_abrir=False))
            return abertas[-1]
        if ate is not None:
            assert copia.montar(con, ar, outra, ate) is False
        assert copia.montar(con, ar, outra, time.time() + 60) is True
        _preencher(con)
        pendentes = copia.pendentes_no_ar(ar)
        con.execute("DELETE FROM vetor_de_sentido_da_compra WHERE chave_compra = ANY(%s)", (pendentes,))
        return con, pendentes
    yield montar
    for con in abertas:
        con.close()


def _listas(no_ar, con):
    pedidos = [{"usuario_id": 1, "tipo": TR, "objeto": texto, "vetor_do_pedido": _funcao_do_vetor("", {"textos": [texto]})["vetores"][0]} for texto in ("café moído", "show no aniversário")]
    return [tuple(copia._lista(compras_banco.executar(c, "compras_para_escolher.candidatas", p)) for c in (no_ar, con)) for p in pedidos]


def _nao_batem(itens):
    return [i["o_que"] for i in itens if not i["bate"]]


def test_a_copia_confere_e_da_as_mesmas_listas_do_ar(no_ar, copiada):
    ar = _ar(no_ar)
    con, pendentes = copiada(ar, ate=0)                      # a primeira chamada acaba o tempo antes de ler os documentos, e a segunda continua
    assert pendentes == [f"{MUNICIPIO}-1-000005/2026"]
    itens = copia.conferir(con, ar, pendentes, _listas(no_ar, con))
    assert _nao_batem(itens) == [] and itens[-1]["maior_diferenca_da_nota"] == 0
    textos = lambda c: c.execute("SELECT chave_compra, texto FROM texto_do_documento_da_compra ORDER BY 1").fetchall()
    # o texto inteiro volta igual, com a página dividida uma vez só, e o texto sem partes entra vazio, para o número de documentos ser o mesmo
    assert {tuple(l) for l in textos(con)} == {(k, "" if k.endswith("000006/2026") else t) for k, t in textos(no_ar)}
    assert con.execute("SELECT count(*) FROM vetor_de_sentido_da_compra").fetchone()[0] == len(OBJETOS) - 1      # as 4 de Contagem e a de fora com parte e vetor


def test_so_o_empate_da_nota_troca_a_ordem():
    lista = [("a", 0.5, ["a"], {}, "x"), ("b", 0.4999, ["b"], {}, "y"), ("c", 0.3, ["c"], {}, "z")]
    assert copia.mesma_lista(lista, [lista[1], lista[0], lista[2]]) and not copia.mesma_lista(lista, [lista[0], lista[2], lista[1]])
    assert not copia.mesma_lista(lista, [lista[0], lista[1], ("c", 0.3, ["c"], {}, "outro texto")]) and not copia.mesma_lista(lista, lista[:2])


def test_texto_trocado_depois_da_chegada_nao_passa(no_ar, copiada):
    ar = _ar(no_ar)
    con, pendentes = copiada(ar)
    con.execute("UPDATE parte_do_documento_da_compra SET texto = (SELECT texto FROM parte_do_documento_da_compra WHERE chave_compra = %s AND ordem = 1) WHERE chave_compra = %s AND ordem = 1",
                (f"{MUNICIPIO}-1-000001/2026", f"{MUNICIPIO}-1-000002/2026"))
    assert _nao_batem(copia.conferir(con, ar, pendentes)) == ["partes com o texto que chegou para aquela compra", "amostra lida de novo do ar, com o mesmo texto"]


def test_texto_de_outra_compra_na_chegada_nao_passa(no_ar, copiada):
    """O erro da cópia de 24/12/2026: cada compra com o texto da seguinte. A contagem e o resumo batem, e o número dentro do documento denuncia."""
    seguinte = lambda chave: f"{MUNICIPIO}-1-{int(chave[17:23]) % 5 + 1:06d}/2026" if chave.startswith(MUNICIPIO) and not chave.endswith("000006/2026") else chave
    ar = _ar(no_ar, seguinte)
    con, pendentes = copiada(ar)
    assert _nao_batem(copia.conferir(con, ar, pendentes)) == ["compras com documento que cita o número delas (e o de outra, sorteada)"]


def test_a_base_que_mudou_durante_a_copia_nao_passa(no_ar, copiada):
    ar = _ar(no_ar)
    con, pendentes = copiada(ar)
    _compra_com_partes(no_ar, MUNICIPIO, 70, "Compra que entrou no meio da cópia", _parte(TR, 1, ["Processo 70/2026 " + _texto(70, 30)]))
    assert "a base do ar não mudou durante a cópia" in _nao_batem(copia.conferir(con, ar, pendentes))


def test_o_ar_so_recebe_operacao_que_le(no_ar):
    ar = _ar(no_ar)
    with pytest.raises(copia.CopiaErrada, match="só leem"):
        ar("vetor_de_sentido.gravar", vetores=[])
    assert ar.chamadas == 0 and all(op in compras_banco.OPERACOES for op in copia.SO_LEITURA)
    grande = copia.Ar(lambda e: {"ok": False, "erro": "Function.ResponseSizeTooLarge"} if "sequencial_documento" not in e and e.get("com_texto") is not False
                      else {"ok": True, "resultado": json.loads(json.dumps(compras_banco.executar(no_ar, e["op"], {k: v for k, v in e.items() if k != "op"})))})
    assert len(grande.partes(f"{MUNICIPIO}-1-000001/2026")) == 2 and grande.chamadas == 3      # a resposta grande demais é lida documento por documento


def test_o_numero_da_compra_no_documento():
    compra = {"processo": "061/2024", "numero_da_compra": "00044", "ano_da_compra": 2026}
    assert copia.numeros_da_compra(compra) == [("61", "2024"), ("44", "2026")]
    assert copia.cita("PROCESSO Nº 0061 / 24", [("61", "2024")]) and not copia.cita("PROCESSO Nº 161/2024 e 61/2025", [("61", "2024")])


# -------------------------------------------------------------------------------------------------------- a versão, num processo à parte

CLAUDE_FALSO = '''#!{python}
"""Escolhe a candidata com mais palavras do pedido, no formato que a página pede, e conta quantas vezes foi chamado."""
import json, os, sys, uuid
a = sys.argv
assert os.environ["CLAUDE_CODE_DISABLE_THINKING"] == "1" and os.environ["CLAUDE_CODE_MAX_RETRIES"] == "0" and not any(k.startswith(("ANTHROPIC", "AWS")) for k in os.environ)
extra = json.loads(os.environ["CLAUDE_CODE_EXTRA_BODY"])
assert extra["thinking"] == {{"type": "disabled"}} and extra["max_tokens"] > 0
pedido, _, resto = a[a.index("-p") + 1].removeprefix("Pedido: ").partition("\\n\\nCandidatas:\\n")
candidatas = [linha.split(". ", 1) for linha in resto.splitlines() if ". " in linha]
comum = lambda t: len({{p for p in t.lower().split() if len(p) > 3}} & set(pedido.lower().split()) - {{"para"}})
numero, objeto = max(candidatas, key=lambda c: comum(c[1]))
resultado = "igual" if comum(objeto) >= 2 else "diferente"
open(os.path.join({pasta!r}, uuid.uuid4().hex), "w").close()
modelo = a[a.index("--model") + 1]
print(json.dumps({{"type": "result", "is_error": False, "result": f"PEDIDO: x\\nMAIS PRÓXIMA: {{numero}}\\nELA COMPRA: y\\nDIFERENÇA: nada\\nRESULTADO: {{resultado}}", "duration_api_ms": 400,
                  "stop_reason": "end_turn", "modelUsage": {{modelo: {{}}}}, "usage": {{"input_tokens": 900, "output_tokens": 60, "output_tokens_details": {{"thinking_tokens": {pensa}}}}}}}))
'''


@pytest.fixture
def tarefa(no_ar, ar_url, tmp_path):
    (tmp_path / "chamadas").mkdir()

    def claude(pensa=0):
        programa = tmp_path / "claude"
        programa.write_text(CLAUDE_FALSO.format(python=sys.executable, pasta=str(tmp_path / "chamadas"), pensa=pensa))
        programa.chmod(programa.stat().st_mode | stat.S_IXUSR)
        return str(programa)
    pedidos = [{"n": "1", "pedido": "Comprar café torrado  para a copa", "tipo": TR, "forma": None, "secretaria": None},
               {"n": "2", "pedido": "show de música no aniversário", "tipo": EDITAL, "forma": "licitacao", "secretaria": "saude"},
               {"n": "3", "pedido": "submarino oceânico", "tipo": TR, "forma": None, "secretaria": None}]
    return {"banco": ar_url, "usuario_id": 1, "respostas": str(tmp_path / "respostas"), "claude": claude(), "ate": time.time() + 120, "pedidos": pedidos, "claude_que_pensa": claude}


def _com_vetores(tarefa):
    """O que versoes.Vetores faz, com o vetor inventado no lugar do modelo."""
    eventos = versoes.rodar(RAIZ, {**tarefa, "claude_que_pensa": None, "modo": "eventos"})
    return {**tarefa, "claude_que_pensa": None, "vetores": {e["resumo"]: {"resposta": _funcao_do_vetor("", e["evento"]), "ms": 20.0} for e in eventos}}, {e["n"]: e for e in eventos}


def test_a_versao_responde_pela_mesma_porta_da_pagina_e_a_resposta_do_modelo_e_guardada(tarefa, tmp_path):
    pronta, eventos = _com_vetores(tarefa)
    assert eventos["1"]["evento"] == {"op": "vetores", "tipo": "query", "textos": ["Comprar café torrado para a copa"]}
    r = {linha["n"]: linha for linha in versoes.rodar(RAIZ, {**pronta, "modo": "acerto"}, 2)}
    cafe, show = f"{MUNICIPIO}-1-000001/2026", f"{MUNICIPIO}-1-000004/2026"
    assert (r["1"]["cartoes"][0], r["1"]["selecionada"], r["1"]["disse"]) == ([cafe], [cafe], "escolheu") and len(r["1"]["cartoes"]) == 3
    assert r["2"]["cartoes"][0] == [show] and r["3"]["disse"] == "nenhuma" and r["3"]["selecionada"] is None and len(r["1"]["lista"]) == 5
    feitas = len(list((tmp_path / "chamadas").iterdir()))
    assert feitas == 9 and versoes.rodar(RAIZ, {**pronta, "modo": "acerto"}) and len(list((tmp_path / "chamadas").iterdir())) == feitas      # a mesma pergunta não se repete


def test_o_tempo_sai_do_codigo_da_versao(tarefa):
    pronta, eventos = _com_vetores(tarefa)
    versoes.rodar(RAIZ, {**pronta, "modo": "acerto"})
    primeira, *medidas = versoes.rodar(RAIZ, {**pronta, "modo": "banco"})
    assert primeira["primeira_busca_ms"] > 0 and [op.rsplit(".", 1)[-1] for op, _ in medidas[0]["chamadas"]] == ["preparar", "candidatas", "cartoes"]
    chamadas = lambda *ms: {m["n"]: [[op, x] for (op, _), x in zip(m["chamadas"], ms)] for m in medidas}
    vetor = lambda ms: {e["resumo"]: ms for e in eventos.values()}
    # o preparo corre junto com o vetor, e os cartões junto com o modelo, que responde em 400 ms
    for linha in versoes.rodar(RAIZ, {**pronta, "modo": "espera", "chamadas": chamadas(40.0, 20.0, 30.0), "espera": {"vetor": vetor(20.0)}}, 3):
        assert 455 <= linha["total"] < 1500 and linha["banco"] >= 85 and linha["modelo"] >= 395
    for linha in versoes.rodar(RAIZ, {**pronta, "modo": "espera", "chamadas": chamadas(200.0, 100.0, 150.0), "espera": {"vetor": vetor(500.0), "modelo_ms": {n: 1200.0 for n in "123"}}}, 3):
        assert linha["total"] >= 1795 and linha["total"] < linha["vetor"] + linha["banco"] + linha["modelo"]


def test_cada_chamada_ao_banco_leva_o_tempo_dela_no_ar():
    """No ar de 24/12/2026 o preparo levou 19 vezes o tempo do Mac, e os cartões 6. Um fator só para o banco inteiro erraria os dois."""
    no_ar, calibracao = {"preparar": 380.0, "candidatas": 60.0, "cartoes": 98.0}, {"preparar": 20.0, "candidatas": 6.0, "cartoes": 17.0}
    tipico = {"preparar": 380.0, "candidatas": 60.0, "cartoes": 90.0}
    iguais = medida.estima_chamadas([["preparar", 23.0], ["candidatas", 5.0], ["cartoes", 30.0]], no_ar, tipico, calibracao, calibracao)
    assert iguais == [["preparar", 380.0], ["candidatas", 60.0], ["cartoes", 98.0]]                     # a versão que não muda o banco leva o tempo que o ar já teve
    mudou = medida.estima_chamadas([["preparar", 44.0], ["nova", 10.0]], no_ar, tipico, {"preparar": 40.0, "nova": 10.0}, calibracao)
    assert mudou[0] == ["preparar", 760.0] and mudou[1][1] == pytest.approx(10 * 530 / 43)              # o dobro no Mac é o dobro no ar, e a chamada nova vai pelo banco inteiro


def test_o_atraso_de_uma_busca_no_ar_nao_cresce_com_o_trabalho_da_chamada():
    """O lote 15 faz numa chamada só o que o 17 faz em três. Multiplicar por 14 uma chamada que já tinha atrasado no ar inventava uma busca de 6,6 s."""
    estima = lambda busca, mac, antes: medida.estima_chamadas([["candidatas", 1.0]], {"candidatas": busca}, {"candidatas": 60.0}, {"candidatas": mac}, {"candidatas": antes})[0][1]
    assert estima(60.0, 84.0, 6.0) == 840.0 and estima(310.0, 84.0, 6.0) == 1090.0                     # os 250 ms de atraso continuam 250
    assert estima(60.0, 3.0, 6.0) == 30.0 and estima(310.0, 3.0, 6.0) == 280.0 and estima(20.0, 3.0, 6.0) == 10.0      # e o tempo nunca fica negativo


def test_o_que_a_bancada_nao_imita_para_a_medida(tarefa, tmp_path):
    pronta, _ = _com_vetores(tarefa)
    with pytest.raises(versoes.Parou, match="vetor que não foi calculado"):
        versoes.rodar(RAIZ, {**pronta, "vetores": {}, "modo": "acerto"})
    with pytest.raises(versoes.Parou, match="pensou"):
        versoes.rodar(RAIZ, {**pronta, "claude": tarefa["claude_que_pensa"](7), "respostas": str(tmp_path / "outras"), "modo": "acerto"})
    vazia = tmp_path / "versao"
    (vazia / "contato").mkdir(parents=True)
    (vazia / "contato" / "__init__.py").write_text("")
    with pytest.raises(versoes.Parou, match="não consegui abrir contato.db"):
        versoes.rodar(vazia, {**pronta, "modo": "acerto"})


def test_a_assinatura_presa_nao_vira_tempo_nem_erro_da_versao(tarefa, tmp_path, monkeypatch):
    """Em 24/12/2026 a assinatura segurou nove perguntas por 50 segundos. A tentativa que falha não conta, e a resposta lenta não muda o acerto."""
    programa = Path(tarefa["claude"])
    de_verdade = programa.read_text()
    programa.write_text(de_verdade.replace("a = sys.argv\n", f"a = sys.argv\nif not os.path.exists({str(tmp_path / 'ja')!r}): open({str(tmp_path / 'ja')!r}, 'w').close(); sys.exit(1)\n", 1)
                        .replace('"duration_api_ms": 400', '"duration_api_ms": 30000'))
    monkeypatch.setattr(roda.time, "sleep", lambda _: None)
    pedido = {"model": "claude-haiku-5-5", "max_tokens": 600, "system": "s", "thinking": {"type": "disabled"}, "messages": [{"role": "user", "content": "Pedido: café torrado\n\nCandidatas:\n1. Aquisição de café torrado\n"}]}
    assert roda.perguntar_ao_claude(str(programa), pedido)["ms"] == 30000 and (tmp_path / "ja").exists()
    with pytest.raises(roda.SemTempo):
        roda.perguntar_ao_claude(str(programa), pedido, time.time() - 1)
    pronta, eventos = _com_vetores(tarefa)
    r = {linha["n"]: linha for linha in versoes.rodar(RAIZ, {**pronta, "modo": "acerto"})}
    assert r["1"]["disse"] == "escolheu"                     # 30 s de API não derrubam o acerto
    medidas = versoes.rodar(RAIZ, {**pronta, "modo": "banco"})[1:]
    (linha,) = versoes.rodar(RAIZ, {**pronta, "pedidos": pronta["pedidos"][:1], "modo": "espera", "chamadas": {m["n"]: m["chamadas"] for m in medidas},
                                    "espera": {"vetor": {e["resumo"]: 1.0 for e in eventos.values()}}})
    assert 7900 < linha["modelo"] < 9500                     # e na conta do tempo a chamada para no limite de 8 s da versão


def test_a_versao_sem_o_nome_combinado_para(monkeypatch, tmp_path):
    monkeypatch.setitem(roda.PORTAS, "juiz", ("contato.juiz_da_base_de_leitura", ("chamar", "um_nome_que_nao_existe")))
    with pytest.raises(roda.ForaDaBancada, match="um_nome_que_nao_existe"):
        roda.abrir_as_portas(str(RAIZ))


def test_a_ficha_da_versao_diz_se_ela_precisa_de_um_clone(tarefa):
    (ficha,) = versoes.processo(sys.executable, "roda.py", {**tarefa, "claude_que_pensa": None, "codigo": str(RAIZ), "pedidos": [], "modo": "ficha"}, RAIZ)
    assert ficha["migracoes_do_codigo"] == ficha["migracoes_do_banco"] > 40 and ficha["modelo_do_codigo"] == ficha["modelo_do_banco"]


def test_o_commit_do_ar_e_o_da_ultima_publicacao_verde(monkeypatch):
    pedidos, resposta = [], [json.dumps([{"headSha": "HEAD"}])]
    de_verdade = versoes.subprocess.run

    def run(comando, **opcoes):
        if comando[0] != "gh":
            return de_verdade(comando, **opcoes)
        pedidos.append(comando)
        return versoes.subprocess.CompletedProcess(comando, 0, resposta[0], "")
    monkeypatch.setattr(versoes.subprocess, "run", run)
    assert versoes.no_ar() == versoes.resolver("HEAD") and re.fullmatch(r"[0-9a-f]{40}", versoes.no_ar())
    assert pedidos[0][pedidos[0].index("--workflow") + 1] == "publica.yml" and {"success", "main"} <= set(pedidos[0])
    resposta[0] = "[]"
    with pytest.raises(versoes.Parou, match="--ar"):
        versoes.no_ar()


def test_a_bancada_so_apaga_banco_dela():
    for nome in ("contato_teste", "bancada", "bancada_2026_12_24; DROP", "segunda_busca_2026_12_24"):
        with pytest.raises(versoes.Parou, match="não é um banco da bancada"):
            versoes.apagar(nome)
    assert comando.nome_da_copia("2026-12-24") == "bancada_2026_12_24" and versoes.NOME_DA_COPIA.fullmatch("bancada_2026_12_24_ab12cd3")


# ------------------------------------------------------------------------------------------------------------------ os pedidos conhecidos

def test_os_pedidos_de_resposta_sabida():
    conhecidos = medida.pedidos_conhecidos()
    assert len({p["chave"] for p in conhecidos if p["chave"]}) == 5 and [p["chave"] for p in conhecidos[5:]] == [None, None] and all(len(p["pedido"]) > 20 for p in conhecidos)
    respostas = {p["n"]: {"disse": "escolheu", "cartoes": [[p["chave"]]], "selecionada": [p["chave"]]} if p["chave"] else {"disse": "parecida", "cartoes": [[K(9)]], "selecionada": None}
                 for p in conhecidos}
    assert medida.erros_nos_conhecidos(conhecidos, respostas) == []
    respostas["conhecido 2"]["cartoes"], respostas["nunca 1"]["disse"] = [[K(9)], [conhecidos[1]["chave"]]], "escolheu"
    assert medida.erros_nos_conhecidos(conhecidos, respostas) == ["conhecido 2", "nunca 1"]


# ------------------------------------------------------------------------------------------------------------------ o arquivo da medida

def _versao(nome, commit, linhas, segundos):
    return {"nome": nome, "commit": commit * 40, "assunto": "um assunto", "banco": "a cópia, sem mudança", "linhas": linhas, "soma": conta.soma(linhas), "custo_por_pedido": 0.0016,
            "tempo": {"mac": {"vetor": 20.0, "banco": 60.0, "modelo": 1300.0, "total": 1400.0}, "segundos_no_ar": segundos, "primeira_busca_ms": 900.0,
                      "vetor_mudou": False, "pergunta_mudou": False, "chamadas_novas": 0, "por_pedido": []}}


def _uma_medida(**troca):
    ar, nova = _linhas(*[1] * 7, 2, 3, None), _linhas(*[1] * 9, 2)
    return {"feita_em": "24/12/2026 17:45:10", "conjunto": {"nome": "prova-a", "pedidos": 10}, "decide": True, "e_o_do_ar": False, "conhecidos": 7,
            "base": {"banco": "bancada_2026_12_24", "quando": "24/12/2026 17:20:00", "commit_do_ar": "a" * 40, "compras_da_prefeitura": 682},
            "calibracao": {"commit": "c" * 40, "quando": "24/12/2026 17:30:00", "pedidos": 40}, "comparacao": conta.compara(ar, nova), "duracao_s": 300, "perguntas": 240, "carga_do_mac": 4.0,
            "versoes": [_versao("versão do ar", "a", ar, [2.8, 3.2]), _versao("versão medida", "b", nova, [2.0, 2.2])], **troca}


def test_o_arquivo_traz_o_commit_a_base_e_o_resultado_contra_as_reguas():
    texto = relatorio.texto(_uma_medida())
    for frase in ("b" * 40, "a" * 40, "bancada_2026_12_24", "conferida em 24/12/2026 17:20:00", "A régua é 9 de 10 certo e 10 de 10 entre as opções.", "21/12/2026 às 18:28:01",
                  "22/12/2026 às 15:33:01", "decide se a versão sobe", "MEDIDO NO MAC", "ESTIMADO PARA O AR. Não é medida", "acima de 3 s: 1 de 2. NÃO PASSA", "acima de 3 s: 0 de 2. PASSA"):
        assert frase in texto, frase
    assert re.search(r"certa entre as 3 opções +9 +9 +10 +10 +10 de 10", texto) and re.search(r"resultado +NÃO PASSA +NÃO PASSA +PASSA +PASSA", texto)
    assert "ganhou 2 (8, 9) e perdeu 0. Chance do acaso: 50,0%." in texto
    # a conclusão vem antes dos números
    assert texto.index("RESULTADO\n- Acerto: PASSA. A certa saiu entre as 3 opções em 10 de 10, no primeiro cartão em 9 e já selecionada em 9.") < texto.index("1. CONTRA A RÉGUA")
    assert "- Contra o ar, no primeiro cartão: ganhou 2 e perdeu 0. A diferença não passa do que o acaso daria." in texto
    assert "\u2014" not in texto and ";" not in texto and not conta.CHAVE.search(texto)
    sem = relatorio.texto(_uma_medida(calibracao=None, decide=False))
    assert "ainda não foi calibrada" in sem and "não decide sozinho" in sem
    com_palpite = _uma_medida()
    com_palpite["versoes"][1]["tempo"]["chamadas_novas"] = 2
    assert "palpite" not in texto and "A versão medida faz 2 chamadas ao banco que a rodada da calibração não tinha, e o tempo delas no ar é um palpite." in relatorio.texto(com_palpite)
    assert [relatorio._minutos(s) for s in (20, 61, 540)] == ["menos de 1 minuto", "1 minuto", "9 minutos"]


def test_a_linha_do_pacote_no_arquivo_que_a_publicacao_le(tmp_path):
    arquivo, da_medida = tmp_path / "vereditos_do_lote_18.txt", tmp_path / "medida.txt"
    assert relatorio.apontar(arquivo, "394", "a" * 40, da_medida) == f"394 | {'a' * 40} | falta a conferência | {da_medida}"
    arquivo.write_text(f"# lote 18\n394 | {'a' * 7} | conferencia_394.txt | medida_velha.txt\n395 | {'c' * 40} | conferencia_395.txt | não muda acerto nem tempo: só o texto da tela\n")
    relatorio.apontar(arquivo, "394", "a" * 40, da_medida)
    linhas = arquivo.read_text().splitlines()
    assert linhas[1] == f"394 | {'a' * 40} | conferencia_394.txt | {da_medida}" and linhas[0] == "# lote 18" and linhas[2].startswith("395 | ")
    relatorio.apontar(arquivo, "394", "b" * 40, da_medida)      # a conferência era de outro commit, e não vale para este
    assert arquivo.read_text().splitlines()[1] == f"394 | {'b' * 40} | falta a conferência | {da_medida}"
    # o formato que dados/roda_lote_fila.sh confere: quatro campos, o número do pacote e o commit
    assert all(len(c) == 4 and re.fullmatch(r"\d+", c[0]) and re.fullmatch(r"[0-9a-f]{7,40}", c[1]) for linha in linhas[1:] if (c := [x.strip() for x in linha.split("|")]))


def test_a_prova_le_a_rodada_do_ar_e_compara(tmp_path):
    cartao = lambda n: {"chave_compra": K(n), "linhas_da_mesma_compra": [K(n), K(n + 100)]}
    registro = {"ms_do_vetor": 500.0, "ms_do_banco": 650.0, "ms_do_modelo": 1200.0, "ms_total": 2350.0}
    linha = {"n": 1, "pedido": "x", "pagina": {"segundos": 2.8, "chaves": [K(1), K(2), K(3)], "selecionada": K(1), "veredito": "escolheu"}, "registro": [{"medida": registro}],
             "direta": {"resultado": {"compras": [cartao(1), cartao(3), cartao(2)], "sugerida": K(1), "modelo_disse": "escolheu", "medida": registro}}}
    (tmp_path / "saidas.jsonl").write_text(json.dumps(linha) + "\n")
    ar = comando.respostas_do_ar(tmp_path / "saidas.jsonl")
    assert ar["1"]["etapas"] == {"vetor": 500.0, "banco": 650.0, "modelo": 1200.0} and ar["1"]["direta"]["selecionada"] == [K(1), K(101)]
    (tmp_path / "outra.jsonl").write_text(json.dumps({**linha, "registro": registro}))
    assert comando.respostas_do_ar(tmp_path / "outra.jsonl") == ar
    pagina, direta = {"1": ar["1"]["pagina"]}, {"1": ar["1"]["direta"]}
    assert comando.concordam(pagina, direta) == {"primeiro_cartao": 1, "as_3_compras": 1, "resposta_do_modelo": 1}
    outra = {"1": {"cartoes": [[K(2)], [K(1)], [K(9)]], "disse": "parecida"}}
    assert comando.concordam(pagina, outra) == {"primeiro_cartao": 0, "as_3_compras": 0, "resposta_do_modelo": 0}


def test_as_respostas_do_modelo_ficam_comprimidas(tarefa, tmp_path):
    """Elas repetem o pedido, e por isso uma procura de texto na pasta de dados não pode achá-lo."""
    pronta, _ = _com_vetores(tarefa)
    versoes.rodar(RAIZ, {**pronta, "modo": "acerto"})
    arquivos = list((tmp_path / "respostas").rglob("*.json.gz"))
    assert len(arquivos) == 9 and all("RESULTADO" in gzip.decompress(a.read_bytes()).decode() and b"RESULTADO" not in a.read_bytes() for a in arquivos)


# ------------------------------------------------------------------------------------------------------------ de ponta a ponta, sem nuvem

SABIDAS = {21: ("Manutenção preventiva e corretiva dos elevadores do prédio administrativo", "consertar os elevadores do prédio administrativo"),
           22: ("Fornecimento de mudas de árvores nativas, adubo e estacas de madeira", "mudas de árvores nativas para os parques")}


@pytest.fixture
def bancada_montada(no_ar, pasta, tarefa, monkeypatch):
    """Uma cópia de verdade, num banco com data sorteada, da base inventada. O vetor e o Claude são falsos."""
    for n, (objeto, _) in SABIDAS.items():
        _compra_com_partes(no_ar, MUNICIPIO, n, objeto, _parte(TR, 1, [f"Processo {n}/2026 " + _texto(n, 60)]))
    _preencher(no_ar)
    monkeypatch.setattr(versoes, "SERVIDOR", re.sub(r"/[^/]+$", "", url_admin_teste().split("?")[0]))
    monkeypatch.setattr(versoes, "vetores_de", lambda codigo, t: [{"resumo": r, "resposta": _funcao_do_vetor("", e), "ms": 20.0} for r, e in t["eventos"].items()])
    monkeypatch.setattr(versoes, "PROCESSOS", 2)
    monkeypatch.setattr(versoes, "no_ar", lambda: pytest.fail("o teste foi ao GitHub"))
    for modulo, nome, valor in ((medida, "RESPOSTAS", conjuntos.FECHADA / "respostas"), (medida, "EM_ANDAMENTO", conjuntos.FECHADA / "em_andamento"),
                                (comando, "MEDIDAS", conjuntos.PASTA / "medidas"), (comando, "CALIBRACAO", conjuntos.PASTA / "calibracao.json")):
        monkeypatch.setattr(modulo, nome, valor)
    monkeypatch.setattr(medida.shutil, "which", lambda _: tarefa["claude"])
    sabidos = [{"n": f"conhecido {n}", "pedido": pedido, "tipo": TR, "chave": f"{MUNICIPIO}-1-{n:06d}/2026"} for n, (_, pedido) in SABIDAS.items()]
    monkeypatch.setattr(medida, "pedidos_conhecidos", lambda de_verdade=medida.pedidos_conhecidos: sabidos + de_verdade()[5:])
    dia = f"{random.randint(1000, 1999)}-01-01"
    nome = comando.nome_da_copia(dia)
    with versoes.administrador() as admin:
        admin.execute(f'CREATE DATABASE "{nome}"')
    try:
        con = db.conectar("compras", versoes.url_de(nome), pasta_migracoes=compras_banco.PASTA)
        ar = _ar(no_ar)
        assert copia.montar(con, ar, lambda: db.conectar("compras", versoes.url_de(nome), migrar_ao_abrir=False), time.time() + 60)
        _preencher(con)
        assert _nao_batem(copia.conferir(con, ar, [])) == []
        con.close()
        yield dia, nome
    finally:
        versoes.apagar(nome)


def test_medir_e_provar_de_ponta_a_ponta(bancada_montada, pasta, monkeypatch, capsys):
    dia, nome = bancada_montada
    pedidos = [{"n": 1, "pedido": "comprar café torrado para a copa", "tipo": TR, "forma": ""}, {"n": 2, "pedido": "show de música no aniversário", "tipo": EDITAL, "forma": "licitacao"},
               {"n": 3, "pedido": "submarino oceânico", "tipo": TR, "forma": ""}]
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    gabarito = [{"n": 1, "chave_da_compra": chave(1), "quase_iguais": [{"chave_da_compra": chave(2), "situacao": "a_parte"}]}, {"n": 2, "certas": [chave(3)], "a_parte": [chave(4)]},
                {"n": 3, "conjunto": "nunca_comprada", "chave_da_compra": "nenhuma"}]
    (pasta / "p.json").write_text(json.dumps(pedidos))
    (pasta / "g.json").write_text(json.dumps(gabarito))
    conjuntos.guardar("ponta", "fixo", pasta / "p.json", pasta / "g.json")
    executar = lambda *a: (monkeypatch.setattr(sys, "argv", ["bancada", *a]), monkeypatch.setattr(versoes, "no_python_da_nuvem", lambda: None), comando.main())[-1]

    # sem cópia conferida, nada é medido
    comum = ("--conjunto", "ponta", "--base", dia, "--commit", "HEAD")
    assert executar("medir", *comum, "--ar", "HEAD") == 3 and "não há cópia conferida" in capsys.readouterr().err
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:
        copia.anotar(con, "conferida", {"quando": "24/12/2026 17:20:00", "commit_do_ar": "a" * 40, "compras_da_prefeitura": 7, "usuario_id": con.execute(
            "SELECT id FROM usuario WHERE email = %s", (copia.USUARIO_DA_COPIA,)).fetchone()[0], "impressao": copia.impressao(con)})
    # a chamada que não tem tempo para tudo guarda o que fez, e a seguinte continua
    monkeypatch.setattr(medida, "PRIMEIRO_PASSO_S", 0)
    pedido = ("medir", *comum, "--ar", "HEAD~1", "--lote", "18", "--pacote", "394")
    assert executar(*pedido, "--segundos", "28") == 4 and "continua de onde parou" in capsys.readouterr().out and not comando.MEDIDAS.exists()
    (passos,) = medida.EM_ANDAMENTO.iterdir()
    assert {"conta.json.gz"} < {a.name for a in passos.iterdir()} and any(a.name.endswith("_ficha.json.gz") for a in passos.iterdir())
    assert executar(*pedido) == 0 and list(medida.EM_ANDAMENTO.iterdir()) == []
    saida = capsys.readouterr().out
    # a do pedido 1 em primeiro, a do 2 fora do primeiro lugar, porque o modelo aponta a que o gabarito deixa à parte
    assert re.search(r"certa no primeiro cartão +1 +1 +1 +1 +2 de 2", saida) and "à parte no primeiro cartão: 1 pedido na versão do ar, 1 pedido na versão medida." in saida and "É igual." in saida and "ainda não foi calibrada" in saida
    (arquivo,) = comando.MEDIDAS.glob("medida_*.json")
    dados = json.loads(arquivo.read_text())
    assert [x["certa_nas_3"] == 1 for x in dados["versoes"][1]["linhas"] if x["tipo"] == "certa"] == [True, False] and dados["conhecidos"] == 4
    assert not conta.CHAVE.search(arquivo.read_text()) and "submarino oceânico" not in arquivo.read_text()
    assert (pasta / "vereditos_do_lote_18.txt").read_text().split(" | ")[2:] == ["falta a conferência", f"{arquivo.with_suffix('.txt')}\n"]
    assert conjuntos.abrir("ponta")["medidas"][0]["arquivo"] == arquivo.with_suffix(".txt").name

    # a cópia mexida depois de conferida não serve
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:
        for sinal in ("x", ""):
            con.execute("UPDATE texto_do_documento_da_compra SET texto = CASE WHEN %s = '' THEN left(texto, -1) ELSE texto || %s END WHERE chave_compra = %s", (sinal, sinal, chave(2)))
            assert (copia.impressao(con) == copia.ficha(con)["conferida"]["impressao"]) == (sinal == "")
            if sinal:
                assert executar("medir", *comum, "--ar", "HEAD") == 3 and "mudou depois de conferida" in capsys.readouterr().err

    # a rodada do ar, de mentira: as mesmas compras, com o tempo do ar
    casos = {c["n"]: c for c in conjuntos.abrir("ponta")["casos"]}
    registro = {"ms_do_vetor": 500.0, "ms_do_preparo": 130.0, "ms_do_banco": 60.0, "ms_dos_cartoes": 80.0, "ms_do_modelo": 1200.0, "ms_total": 1800.0}
    linhas = []
    for n, (primeira, disse) in {"1": (1, "escolheu"), "2": (4, "escolheu"), "3": (1, "nenhuma")}.items():
        outras = [k for k in (1, 2, 3, 4) if k != primeira][:2]
        compras = [{"chave_compra": chave(k), "linhas_da_mesma_compra": [chave(k)]} for k in (primeira, *outras)]
        escolhida = chave(primeira) if disse == "escolheu" else None
        linhas.append({"n": int(n), "pedido": casos[n]["pedido"], "registro": [{"medida": registro}], "pagina": {
            "segundos": 2.2, "chaves": [c["chave_compra"] for c in compras], "selecionada": escolhida, "veredito": disse},
            "direta": {"resultado": {"compras": compras, "sugerida": escolhida, "modelo_disse": disse, "medida": registro}}})
    (pasta / "saidas.jsonl").write_text("\n".join(map(json.dumps, linhas)))
    codigo = executar("provar", *comum, "--saidas", str(pasta / "saidas.jsonl"))
    prova = capsys.readouterr().out
    assert "PROVA DA BANCADA" in prova and (codigo == 0) == ("a calibração do tempo foi guardada" in prova)
    if codigo == 0:                                          # o primeiro cartão do pedido sem parecida depende do vetor inventado
        assert executar("medir", *comum, "--ar", "HEAD") == 0
        saida = capsys.readouterr().out
        assert "É o commit que está no ar." in saida and "ESTIMADO PARA O AR. Não é medida" in saida
        tempo = json.loads(sorted(comando.MEDIDAS.glob("medida_*.json"))[-1].read_text())["versoes"][0]["tempo"]
        # 500 do vetor, a lista, 1.200 do modelo e 400 fora da busca
        assert all(2.15 < s < 3.0 for s in tempo["segundos_no_ar"]) and not tempo["pergunta_mudou"]
    assert "\u2014" not in prova and not conta.CHAVE.search(prova)
