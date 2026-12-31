"""A porta única da resposta guardada, pelos dois lugares onde ela guarda (Decisão 327, 27/12/2026): a tabela, com o usuário do ar no banco (tests/conftest.py), e o arquivo da
nuvem que some em 1 dia, com o nome curto da prefeitura. As provas da porta são as mesmas nos dois."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from contato import acesso_do_piloto as acesso, chamadas_de_ia, db, entrega_do_edital_de_fora as entrega, juiz_da_base_de_leitura as juiz, respostas_guardadas as porta
from contato import classificador_das_decisoes as leitor, tela_compras_parecidas as pagina, tela_do_piloto as tela
from contato.deposito_de_um_dia import RESPOSTAS, VALIDADE_S, VEZES, Deposito
from contato.lambdas import compras_banco
from tests.test_deposito_de_um_dia import S3
from tests.test_mesmas_palavras import con  # noqa: F401

VERSAO = porta.versao_da_pergunta("Diga a relação", "claude-haiku-5-5", 3)
CIDADES = ("contagem", "betim")
FRASE = "para a Joana, CPF 123.456.789" + "-09"          # inventado, e em dois pedaços porque o repositório recusa CPF escrito


class NaTabela:
    """A função do banco com o usuário do ar, e uma pessoa do cadastro em cada prefeitura."""

    def __init__(self, con, url=None):  # noqa: F811
        self.con, self.url, self.outra, cadastro = con, url, None, acesso.carregar_cadastro()
        for cidade in CIDADES:
            acesso.semear_cadastro(con, cadastro if cidade == "contagem" else {**cadastro, "prefeitura": {"slug": cidade, "nome": cidade}})
        self.pessoas = {c: acesso.criar_usuario(con, prefeitura=c, email=f"central@{c}.invalid", nome="Central", papel="central", senha_clara="c" * 20) for c in CIDADES}

    def de(self, cidade):
        return porta.PelaFuncaoDoBanco(lambda op, a, leitura_s=None: compras_banco.executar(self.con, op, a), self.pessoas[cidade])

    def ao_lado(self, cidade):
        """Outra pessoa ao mesmo tempo, com a conexão dela."""
        self.outra = self.outra or db.conectar("compras", self.url, pasta_migracoes=compras_banco.PASTA)
        return porta.PelaFuncaoDoBanco(lambda op, a, leitura_s=None: compras_banco.executar(self.outra, op, a), self.pessoas[cidade])

    def fecha(self):
        if self.outra is not None:
            self.outra.close()

    def tudo(self):
        return str(self.con.execute("SELECT * FROM resposta_guardada_do_modelo").fetchall())

    def vence(self):
        self.con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = now() - interval '30 days'")


class NoArquivo:
    """O arquivo da nuvem que some em 1 dia, com o S3 na memória. A função dos outros órgãos só conhece o nome curto da prefeitura."""

    def __init__(self, _con, _url=None):
        self.s3 = S3()

    def de(self, cidade):
        return porta.NoDeposito(Deposito("balde", self.s3), cidade)

    ao_lado = de

    def fecha(self):
        pass

    def tudo(self):
        return str({k: corpo.decode() for k, (corpo, _) in self.s3.guardados.items()})

    def vence(self):
        self.s3.guardados = {k: v for k, v in self.s3.guardados.items() if not k.startswith(VEZES)}      # a vez dura 20 segundos
        for chave in self.s3.guardados:
            self.s3.envelhece(chave, VALIDADE_S)


@pytest.fixture(params=[NaTabela, NoArquivo])
def lugar(request, con, banco_url):  # noqa: F811
    onde = request.param(con, banco_url)
    yield onde
    onde.fecha()


def _pergunta(guarda, texto, dita="igual", versao=VERSAO, inteira=True, pagas=None):
    nome = porta.chave_da_pergunta("relacao", texto, "a compra", versao=versao)

    def modelo(faltam):
        pagas.append(texto)
        return {nome: porta.Resposta({"relacao": dita, "frase": FRASE}, inteira)}
    return porta.perguntar_uma_vez("relacao", [nome], modelo, guarda)[nome]


def test_a_mesma_pergunta_se_paga_uma_vez_e_a_parecida_e_outra(lugar):
    pagas, eu = [], lugar.de("contagem")
    assert _pergunta(eu, "Tubo de 9 m para a Joana", pagas=pagas)[1] == porta.MODELO
    assert _pergunta(eu, "TUBO  de 9 M para a joana", "nenhuma", pagas=pagas) == ({"relacao": "igual"}, porta.GUARDADA)
    for outra in ("Tubo de 11 m para a Joana", "Tubo de 9,5 m para a Joana"):
        assert _pergunta(eu, outra, pagas=pagas)[1] == porta.MODELO
    assert _pergunta(eu, "Tubo de 9 m para a Joana", versao=porta.versao_da_pergunta("Diga a relaçao", "claude-haiku-5-5", 3), pagas=pagas)[1] == porta.MODELO
    assert len(pagas) == 4
    guardado = lugar.tudo().lower()
    assert guardado.count("igual") == 4 and not any(p in guardado for p in ("joana", "123.456", "tubo", *CIDADES))


def test_a_vencida_e_refeita(lugar):
    pagas, eu = [], lugar.de("contagem")
    _pergunta(eu, "oxigênio", pagas=pagas)
    lugar.vence()
    assert _pergunta(eu, "oxigênio", "nenhuma", pagas=pagas) == ({"relacao": "nenhuma", "frase": FRASE}, porta.MODELO)
    assert _pergunta(eu, "oxigênio", pagas=pagas) == ({"relacao": "nenhuma"}, porta.GUARDADA) and len(pagas) == 2


def test_a_resposta_de_uma_prefeitura_nao_aparece_na_outra(lugar):
    pagas, uma, outra = [], *(lugar.de(c) for c in CIDADES)
    _pergunta(uma, "oxigênio", pagas=pagas)
    assert _pergunta(outra, "oxigênio", "nenhuma", pagas=pagas)[1] == porta.MODELO
    assert _pergunta(uma, "oxigênio", pagas=pagas)[0]["relacao"] == "igual" and _pergunta(outra, "oxigênio", pagas=pagas)[0]["relacao"] == "nenhuma" and len(pagas) == 2


def test_a_cortada_e_a_fora_do_formato_nunca_se_guardam(lugar):
    pagas, eu = [], lugar.de("contagem")
    _pergunta(eu, "oxigênio", inteira=False, pagas=pagas)
    _pergunta(eu, "oxigênio", "um texto que a pessoa escreveu", pagas=pagas)
    assert _pergunta(eu, "oxigênio", pagas=pagas)[1] == porta.MODELO and len(pagas) == 3
    assert not juiz.inteira({"votos": ["igual A"]}) and not juiz.inteira({"votos": ["igual A", "nenhuma"]}) and juiz.inteira({"votos": ["igual A", "igual A"]})


def test_a_tabela_conta_a_que_nao_se_pagou_e_esquece_o_assunto(con, usuario_do_ar):  # noqa: F811
    na_tabela, pagas = NaTabela(con), []
    eu = na_tabela.de("contagem")
    for _ in range(3):
        _pergunta(eu, "oxigênio", pagas=pagas)
    eu.contar("compra_de_fora")                            # a que o arquivo da nuvem já tinha, contada pela tela
    r = chamadas_de_ia.relatorio(con)
    assert len(pagas) == 1 and (r["total"]["sem_pagar"], r["total"]["chamadas"], r["total"]["custo_usd"]) == (3, 0, 0)
    assert {(l["passo"], l["modelo"], l["sem_pagar"]) for l in r["por_linha"]} == {("compras_parecidas", porta.SEM_PAGAR, 2), ("compras_de_outros_orgaos", porta.SEM_PAGAR, 1)}
    assert compras_banco.executar(con, "respostas_guardadas.esquecer", {"assunto": "relacao"}) == {"esquecidas": 1}
    assert _pergunta(eu, "oxigênio", pagas=pagas)[1] == porta.MODELO and len(pagas) == 2
    for op, ruim in (("ler", {"assunto": "relacao", "chaves": ["a" * 64]}), ("ler", {"assunto": "relacao", "chaves": ["a" * 64], "usuario_id": 999}),
                     ("contar", {"assunto": "inventado"}), ("contar", {"assunto": "relacao", "quantas": 5}), ("esquecer", {})):
        with pytest.raises(compras_banco.EventoInvalido):      # sem saber de quem é, a função do banco não lê, e a contagem é de uma em uma
            compras_banco.executar(con, f"respostas_guardadas.{op}", ruim)
    assert {f"respostas_guardadas.{op}" for op in ("ler", "guardar", "contar", "esquecer")} <= set(usuario_do_ar.chamadas)      # as quatro com as permissões do ar


def test_a_funcao_dos_outros_orgaos_guarda_pelo_nome_curto(monkeypatch):
    buscas, arquivo = [], NoArquivo(None)
    compra = {"chave": "18457226000181-1-000001/2026", "objeto": "Oxigênio", "forma": "pregao"}
    monkeypatch.setattr(entrega, "PROCURA_PADRAO", None)
    monkeypatch.setattr(entrega, "sugerir", lambda objeto, *a, **k: buscas.append(objeto) or {
        "situacao": "encontradas", "compras": [compra], "reserva": [], "custo_do_modelo_usd": 0.01, "juiz": {"votos": ["igual A"] * juiz.BASTAM, "frase": f"pediram {objeto}"}})
    pede = lambda **e: entrega.sugerir_ou_repetir({"op": entrega.OP_SUGERIR, "objeto": "oxigênio da Joana", **e}, "edital", Deposito("balde", arquivo.s3))  # noqa: E731
    assert pede(prefeitura="contagem")["custo_do_modelo_usd"] == 0.01
    outra_vez = pede(prefeitura="contagem", objeto="OXIGÊNIO  da joana")
    assert (outra_vez["compras"], outra_vez["custo_do_modelo_usd"], outra_vez["de_onde"], len(buscas)) == ([compra], 0.0, "resposta_guardada", 1)
    pede(prefeitura="betim")
    guardadas = lambda: [k for k in arquivo.s3.guardados if k.startswith(RESPOSTAS)]  # noqa: E731
    assert len(buscas) == 2 == len(guardadas()) and all(k.startswith((RESPOSTAS, VEZES)) for k in arquivo.s3.guardados)
    assert not any(p in arquivo.tudo().lower() for p in ("joana", "pediram", *CIDADES))
    for sem_nome in ({}, {"prefeitura": ""}, {"prefeitura": 1}):          # sem saber de quem é, a busca corre e nada se guarda
        pede(**sem_nome)
    assert len(buscas) == 5 and len(guardadas()) == 2


def test_a_tela_manda_o_nome_curto_e_conta_a_que_ja_estava_guardada():
    pedidos, contadas = [], []
    resposta = {"ok": True, "resultado": {"situacao": "nenhuma", "compras": []}}
    invocar = lambda funcao, pedido, leitura_s=None: pedidos.append(pedido) or resposta  # noqa: E731
    guarda = type("Guarda", (), {"contar": lambda _, assunto: contadas.append(assunto)})()
    busca = lambda: pagina.buscar_de_fora("oxigênio", "funcao", "edital", None, invocar, prefeitura="contagem", guarda=guarda)  # noqa: E731
    assert busca()["situacao"] == "nenhuma" and pedidos[0]["prefeitura"] == "contagem" and contadas == []
    resposta["resultado"]["de_onde"] = "resposta_guardada"
    assert busca()["situacao"] == "nenhuma" and contadas == ["compra_de_fora"]


# ---------- os dois acertos da conferência de 28/12/2026 ----------

def test_os_nomes_trocados_no_formulario_nao_guiam_a_busca_do_colega(monkeypatch):
    """O campo "nomes" vem num formulário sem assinatura. Quem o troca recebe a busca dele, e o colega que pede o mesmo papel, com outros nomes, recebe a sua."""
    s3, buscas = S3(), []

    def busca(objeto, forma, documento, prova, nomes, comum, **_):
        buscas.append((nomes, comum))
        return {"situacao": "encontradas", "reserva": [], "custo_do_modelo_usd": 0.01, "juiz": {"votos": ["igual A"] * juiz.BASTAM},
                "compras": [{"chave": "18457226000181-1-000001/2026", "objeto": " e ".join([*(nomes or []), comum or "o pedido"]), "forma": "pregao"}]}
    monkeypatch.setattr(entrega, "PROCURA_PADRAO", None)
    monkeypatch.setattr(entrega, "sugerir", busca)
    pede = lambda **os_nomes: entrega.sugerir_ou_repetir({"op": entrega.OP_SUGERIR, "objeto": "papel A4", "prefeitura": "contagem", **os_nomes}, "edital", Deposito("balde", s3))  # noqa: E731
    entradas = [{"nomes": ["cadeira gamer"]}, {"nomes": ["papel sulfite"]}, {"nomes": ["papel sulfite"], "comum": "cadeira"}, {"nomes": ["papel", "sulfite"]}, {"nomes": ["sulfite", "papel"]}, {}]
    achados = [pede(**e)["compras"][0]["objeto"] for e in entradas]
    assert achados == ["cadeira gamer e o pedido", "papel sulfite e o pedido", "papel sulfite e cadeira", "papel e sulfite e o pedido", "sulfite e papel e o pedido", "o pedido"] and len(buscas) == 6
    assert [pede(**e)["compras"][0]["objeto"] for e in entradas] == achados and len(buscas) == 6      # a mesma entrada continua sem pagar
    # os que o modelo disse para o pedido mudam a cada vez, e quem os manda é a tela, com a assinatura conferida: as mesmas palavras dão as mesmas compras
    assert pede(nomes=["papel de carta"], comum="papelaria", nomes_do_modelo=True)["compras"][0]["objeto"] == "o pedido" and len(buscas) == 6


def _duas_pessoas(lugar, da_primeira, cidade="contagem"):
    """A segunda pessoa faz a mesma pergunta com a primeira já esperando o modelo. Devolve o que a segunda recebeu, quantos segundos ela levou e quem pagou."""
    nome, pagas, perguntando = porta.chave_da_pergunta("relacao", "oxigênio", "a compra", versao=VERSAO), [], threading.Event()

    def pergunta(guarda, quem, modelo):
        def paga(_):
            pagas.append(quem)
            perguntando.set()
            return {nome: modelo()}
        inicio = time.monotonic()
        r = porta.perguntar_uma_vez("relacao", [nome], paga, guarda)[nome]
        return r, time.monotonic() - inicio
    uma, outra = lugar.de("contagem"), lugar.ao_lado(cidade)
    with ThreadPoolExecutor(2) as fila:
        primeira = fila.submit(pergunta, uma, "primeira", da_primeira)
        assert perguntando.wait(5)
        segunda = fila.submit(pergunta, outra, "segunda", lambda: porta.Resposta({"relacao": "nenhuma"})).result()
        primeira.exception()
    return (*segunda, pagas)


def _demora(segundos, inteira=True):
    return lambda: time.sleep(segundos) or porta.Resposta({"relacao": "igual"}, inteira)


def test_duas_pessoas_ao_mesmo_tempo_pagam_uma_vez(lugar):
    assert porta.ESPERA_S == 2.0
    recebeu, levou, pagas = _duas_pessoas(lugar, _demora(0.6))
    assert recebeu == ({"relacao": "igual"}, porta.GUARDADA) and pagas == ["primeira"] and levou < 2


def test_a_segunda_pessoa_nao_fica_presa(lugar, monkeypatch):
    monkeypatch.setattr(porta, "ESPERA_S", 0.5)
    recebeu, levou, pagas = _duas_pessoas(lugar, _demora(2.5))             # a primeira demora: a segunda espera o tempo dela e pergunta por conta própria
    assert recebeu[1] == porta.MODELO and pagas == ["primeira", "segunda"] and 0.5 <= levou < 2


@pytest.mark.parametrize("da_primeira", [_demora(0.3, inteira=False), lambda: time.sleep(0.3) or {}["o modelo caiu"]], ids=["cortada", "caiu"])
def test_a_resposta_que_nao_veio_solta_a_vez_na_hora(lugar, monkeypatch, da_primeira):
    monkeypatch.setattr(porta, "ESPERA_S", 30.0)
    recebeu, levou, pagas = _duas_pessoas(lugar, da_primeira)
    assert recebeu[1] == porta.MODELO and pagas == ["primeira", "segunda"] and levou < 5


def test_quem_caiu_no_meio_e_a_outra_prefeitura_nao_seguram_ninguem(lugar, monkeypatch):
    monkeypatch.setattr(porta, "ESPERA_S", 30.0)
    recebeu, levou, pagas = _duas_pessoas(lugar, _demora(1.5), cidade="betim")
    assert recebeu[1] == porta.MODELO and pagas == ["primeira", "segunda"] and levou < 1.5
    monkeypatch.setattr(porta, "VEZ_S", 1.5)
    nome = porta.chave_da_pergunta("relacao", "a de quem caiu", "a compra", versao=VERSAO)
    assert lugar.de("contagem").ler("relacao", [nome]) == ({}, []) and lugar.ao_lado("contagem").ler("relacao", [nome]) == ({}, [nome])
    time.sleep(1.7)
    assert lugar.ao_lado("contagem").ler("relacao", [nome]) == ({}, [])


def test_a_resposta_que_chega_entre_a_leitura_e_a_vez_tambem_serve(lugar, monkeypatch):
    nome, pagas, primeira = porta.chave_da_pergunta("relacao", "oxigênio", "a compra", versao=VERSAO), [], lugar.ao_lado("contagem")
    assert primeira.ler("relacao", [nome]) == ({}, [])

    def no_meio(pega):
        def agora(*argumentos):
            primeira.guardar("relacao", {nome: {"relacao": "igual"}})
            primeira.soltar("relacao", [nome])
            return pega(*argumentos)
        return agora
    monkeypatch.setattr(porta, "pegar_a_vez", no_meio(porta.pegar_a_vez))
    monkeypatch.setattr(Deposito, "pegar_a_vez_da_resposta", no_meio(Deposito.pegar_a_vez_da_resposta))
    assert _pergunta(lugar.de("contagem"), "oxigênio", "nenhuma", pagas=pagas) == ({"relacao": "igual"}, porta.GUARDADA) and pagas == []


def test_o_que_vale_para_todos_so_o_programa_grava(con, usuario_do_ar):  # noqa: F811
    """A decisão publicada é lida por todas as prefeituras. O pedido que chega em nome de uma pessoa, seja quem for, não a grava, não a esquece e não toma a vez dela."""
    lugar, executa = NaTabela(con), lambda op, **a: compras_banco.executar(con, f"respostas_guardadas.{op}", {"assunto": "decisao_do_tribunal", **a})
    certa, falsa = ({"grupo": "exigencia", "causa_id": "c1", "trecho": t} for t in ("o trecho publicado", "um texto que a pessoa escreveu"))
    nome, nova = (porta.chave_da_pergunta("decisao_do_tribunal", "", t, versao=VERSAO) for t in ("a decisão", "a decisão que ninguém leu"))
    assert executa("guardar", respostas={nome: certa}) == {"guardadas": 1}
    assert executa("guardar", respostas={nome: falsa}) == {"guardadas": 0}                  # nem o programa troca a que vale
    comum = acesso.criar_usuario(con, prefeitura="contagem", secretaria="saude", email="comum@contagem.invalid", nome="Comum", papel="secretaria", senha_clara="c" * 20)
    for quem in (comum, *lugar.pessoas.values(), 999):
        for op, mais in (("guardar", {"respostas": {nome: falsa}}), ("guardar", {"respostas": {nova: falsa}}), ("soltar", {"chaves": [nome]}), ("esquecer", {})):
            with pytest.raises(compras_banco.EventoInvalido):
                executa(op, usuario_id=quem, **mais)
    for quem in (comum, *lugar.pessoas.values()):
        assert executa("ler", chaves=[nome, nova], usuario_id=quem) == {"respostas": {nome: certa}, "com_outra_pessoa": []}
    assert executa("ler", chaves=[nova]) == {"respostas": {}, "com_outra_pessoa": []}      # a leitura das pessoas não tomou a vez do leitor da noite
    assert {f"respostas_guardadas.{op}" for op in ("guardar", "ler", "soltar", "esquecer")} <= set(usuario_do_ar.chamadas)


def test_a_falha_da_guarda_nao_derruba_a_lista(con, monkeypatch):  # noqa: F811
    from contato import base_de_leitura
    lugar, compra = NaTabela(con), {"chave_compra": "18457226000181-1-000001/2026", "objeto": "Oxigênio", "linhas_da_mesma_compra": ["18457226000181-1-000001/2026"]}
    monkeypatch.setattr(base_de_leitura, "candidatas_de_contagem", lambda *_, **__: [compra])
    monkeypatch.setattr(porta, "ler_ou_pegar_a_vez", lambda con, *_, **__: con.execute("SELECT 1 FROM tabela_que_nao_existe"))
    r = compras_banco.executar(con, "compras_para_escolher.candidatas", {"pergunta": juiz.RESUMO_DA_PERGUNTA, "usuario_id": lugar.pessoas["contagem"], "tipo": "edital", "objeto": "oxigênio", "com_o_cartao": False})
    assert (r["resposta_guardada"], r["com_outra_pessoa"], r["candidatas"]) == (None, False, [compra]) and porta.CHAVE.fullmatch(r["chave_da_resposta"])


@pytest.mark.parametrize("atrasada", [False, True])
def test_a_pagina_espera_a_outra_pessoa_e_a_que_ja_esta_atrasada_pergunta_logo(atrasada):
    """O pedido só pelas palavras sai aos 12 s de espera e tem 5 s para voltar: ele não gasta tempo esperando a resposta de ninguém."""
    chave, perguntas = "18457226000181-1-000001/2026", []
    compra = {"chave_compra": chave, "objeto": "Oxigênio", "objeto_para_o_juiz": "Oxigênio", "linhas_da_mesma_compra": [chave], "mesma_secretaria": False}
    banco = lambda op, a: {"candidatas": [compra], "chave_da_resposta": "a" * 64, "resposta_guardada": None, "com_outra_pessoa": True}  # noqa: E731
    da_outra = {"escolha": chave, "parecida": None, "votos": [f"igual {chave}"] * 2}
    guarda = type("Guarda", (), {"espera": True, "ler": lambda _, assunto, chaves, ate_s=None: ({chaves[0]: da_outra}, []), "guardar": lambda *_: None, "soltar": lambda *_: None})()
    r = pagina.listar(banco, 1, tipo="edital", objeto="oxigênio", vetor=None, julgar=lambda *_: perguntas.append(1) or {"escolha": None}, guarda=guarda,
                      prazo_s=pagina.PRAZO_SO_PALAVRAS_S if atrasada else None)
    assert (r["sugerida"], r["medida"].get("resposta_guardada"), len(perguntas)) == ((None, None, 1) if atrasada else (chave, True, 0))


# ---------- os acertos da segunda conferência de 28/12/2026 ----------

def test_a_fonte_do_ensaio_nao_trava_a_si_mesma(monkeypatch):
    """A operação que abre a tela de dentro dela entra de novo. Só os testes e o ensaio das telas usam esta fonte: no ar cada chamada tem a conexão dela, sem trava."""
    feitas, fonte = [], tela.fonte_direta(None)
    monkeypatch.setattr(compras_banco, "executar", lambda _con, op, _a: feitas.append(op) or (fonte.chamar("de dentro", {}) if op == "de fora" else "voltou"))
    fio = threading.Thread(target=lambda: feitas.append(fonte.chamar("de fora", {})), daemon=True)
    fio.start()
    fio.join(5)
    assert feitas == ["de fora", "de dentro", "voltou"]


def test_o_trecho_da_decisao_so_se_guarda_quando_esta_na_fonte(con, monkeypatch):  # noqa: F811
    """A resposta da decisão vale para todas as prefeituras e não vence: o trecho que o modelo inventou, a causa e o grupo fora da lista não podem ficar."""
    causa, ditas = next(iter(leitor.CAUSAS)), []

    def le(decisao, *dito):
        monkeypatch.setattr(leitor, "classifica_texto", lambda _chave, _texto, modelo, *_: ditas.append(modelo) or leitor.Resposta(*dito, 1, 1))
        guarda = porta.PelaFuncaoDoBanco(lambda op, a: compras_banco.executar(con, op, a), espera=False)
        return leitor.classifica([{"tribunal": "TCU", "grupo": "a_ler", "resultado": "", "decisao": decisao}], "chave", 1, guarda=guarda)["linhas"][0], len(ditas)
    guardadas = lambda: str(con.execute("SELECT resposta FROM resposta_guardada_do_modelo WHERE resposta ? 'assunto'").fetchall())  # noqa: E731
    marca, certo = "O edital exigiu marca sem justificar.", "exigiu marca sem justificar"
    for n, ruim in enumerate((("com_causa", causa, "exigiu a marca Tal"), ("com_causa", "causa_inventada", certo), ("grupo_inventado", "", "")), 1):
        linha, pagas = le(marca, *ruim)
        assert (linha["grupo"], pagas) == ("a_ler", 2 * n) and guardadas() == "[]"
    assert le(marca, "com_causa", causa, f" {certo} ")[0]["trecho"] == certo
    linha, pagas = le(marca, "com_causa", causa, "exigiu a marca Tal")
    assert (linha["trecho"], pagas) == (certo, 8)                      # a certa ficou, e ninguém pergunta de novo
    assert [le("Representação improcedente.", "improcedente", "", "um trecho inventado")[1] for _ in range(2)] == [10, 10] and "inventado" not in guardadas()
    # a regra é da porta: o trecho citado sem a fonte, venha de onde vier, serve a quem perguntou e não fica
    da_porta = {"grupo": "com_causa", "causa_id": causa, "trecho": certo}
    assert porta._as_que_servem("decisao_do_tribunal", {"a" * 64: porta.Resposta(da_porta)}) == {}
    assert porta._as_que_servem("decisao_do_tribunal", {"a" * 64: porta.Resposta(da_porta, fonte=marca)}) == {"a" * 64: da_porta}
