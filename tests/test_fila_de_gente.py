"""A pessoa número 121 (27/12/2026): com todas as cópias da função do banco ocupadas, ela espera a vez e entra, sem erro e sem "tente de novo".

Entrada: a tela de verdade, uma por pessoa, e uma imitação da nuvem que recusa o pedido 16 com o mesmo erro da AWS (o limite de 15 cópias de
carga_mapa/terraform/compras_funcoes.tf). O que os acessos e a lista devolvem vem do banco de teste. Saída: a página de cada pessoa e quanto ela esperou."""
from __future__ import annotations

import io
import json
import threading
import time

import pytest

from contato import acesso_do_piloto, db, nuvem
from contato import tela_do_piloto as tela
from contato.lambdas import EventoInvalido, compras_banco, falha, ok
from tests.test_compras_piloto import piloto  # noqa: F401 - a fixture do banco do piloto
from tests.test_conexao_da_funcao import url  # noqa: F401 - o endereço do usuário restrito

SEGREDO = "s" * 40
COPIAS = 15


class Cheia(Exception):
    response = {"Error": {"Code": "TooManyRequestsException"}}


class Nuvem:
    """A API da Lambda com um limite de cópias: quem passa dele é recusado na hora, antes de a função rodar."""

    def __init__(self, atender, copias=COPIAS):
        self.vagas, self.atender, self.rodaram, self.recusas, self.por_tras = threading.Semaphore(copias), atender, [], 0, []

    def invoke(self, FunctionName, InvocationType, Payload):  # noqa: N803 - os nomes são os da AWS
        if InvocationType == "Event":        # a linha do registro de acesso: a AWS a guarda na fila dela e a roda quando há cópia livre, e a página não espera
            self.por_tras.append(json.loads(Payload)["op"])
            return {"StatusCode": 202}
        if not self.vagas.acquire(blocking=False):
            self.recusas += 1
            raise Cheia("Rate Exceeded.")
        try:
            evento = json.loads(Payload)
            op = evento.pop("op")
            self.rodaram.append(op)
            try:
                saida = ok(op, self.atender(op, evento))
            except Exception as erro:  # noqa: BLE001 - como a função de verdade
                saida = falha(op, erro)
            return {"Payload": io.BytesIO(json.dumps(saida, default=str).encode())}
        finally:
            self.vagas.release()


@pytest.fixture(autouse=True)
def _sem_prazo_de_outra_pagina(monkeypatch):
    monkeypatch.setattr(nuvem, "_fila_ate", None)


def _pagina(api, usuario_id, caminho="/", consulta=""):
    evento = {"rawPath": f"/piloto{caminho}", "rawQueryString": consulta, "requestContext": {"http": {"method": "GET"}}, "headers": {},
              "cookies": [f"{tela.COOKIE}={tela.abrir_sessao(SEGREDO, usuario_id)}"]}
    return tela.tratar(evento, tela.fonte_pela_lambda("carga-mapa-compras-banco", api=api), SEGREDO, "/piloto")


@pytest.fixture
def banco(piloto, url):  # noqa: F811
    dono = db.conectar("compras", piloto[0], pasta_migracoes=compras_banco.PASTA)
    alguem = [acesso_do_piloto.criar_usuario(dono, prefeitura="contagem", email=f"fila{n}@teste.invalid", nome=f"Fila {n}", papel="central",
                                             senha_clara="uma senha bem comprida 7") for n in (1, 2)]
    dono.commit()
    dono.close()
    con = db.conectar_restrito("compras", url)
    yield con, [a["id"] if isinstance(a, dict) else a for a in alguem]
    con.close()


def test_121_pessoas_no_mesmo_instante_entram_todas_e_cada_pagina_e_uma_chamada_so(banco):
    con, (pessoa, outra) = banco
    guardadas = {}

    def de_verdade(op, argumentos):
        guardadas[op] = json.loads(json.dumps(compras_banco.executar(con, op, argumentos), default=str))
        return guardadas[op]

    for caminho, consulta in (("/", ""), ("/fornecedores", ""), ("/busca", "q=papel")):
        uma = Nuvem(de_verdade)
        assert _pagina(uma, pessoa, caminho, consulta)["statusCode"] == 200 and uma.rodaram == ["acesso.cascata_e_pagina"], caminho
        assert uma.por_tras == ["registro_de_acesso.gravar"]
    _pagina(Nuvem(de_verdade), pessoa)

    def ocupa(op, _argumentos):
        time.sleep(0.03)
        return guardadas[op]

    api, largada, vistas = Nuvem(ocupa), threading.Barrier(121), []

    def abrir():
        largada.wait()
        inicio = time.monotonic()
        resposta = _pagina(api, pessoa)
        vistas.append((resposta["statusCode"], time.monotonic() - inicio, resposta["body"]))

    gente = [threading.Thread(target=abrir) for _ in range(121)]
    [g.start() for g in gente]
    [g.join(30) for g in gente]
    assert [v[0] for v in vistas] == [200] * 121 and api.rodaram == ["acesso.cascata_e_pagina"] * 121
    assert api.recusas > 0 and max(v[1] for v in vistas) < 3
    assert not any("data-volta" in v[2] or "tente" in v[2].lower() for v in vistas)

    # a lista é sempre de quem pede, só das páginas da lista fechada, e a que falha deixa os acessos passarem
    for errado in ({"lista": "compra.listar", "argumentos": {"usuario_id": outra}}, {"lista": "acesso.criar_usuario", "argumentos": {"usuario_id": pessoa}}):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(con, "acesso.cascata_e_pagina", {"usuario_id": pessoa, **errado})
    so_acessos = compras_banco.executar(con, "acesso.cascata_e_pagina", {"usuario_id": pessoa, "lista": "compra.listar", "argumentos": {"usuario_id": pessoa, "x": 1}})
    assert set(so_acessos) == {"cascata"}

    con.execute("SELECT pg_stat_force_next_flush()")
    con.commit()
    relidas = compras_banco.executar(con, "telas.reler", {})        # a rotina da manhã, com o usuário restrito
    assert relidas["relidas"] > 0 and 0 < float(relidas["mb"]) <= 96


def _cheia_por(segundos, atender):
    api = Nuvem(atender)
    [api.vagas.acquire() for _ in range(COPIAS)]
    threading.Timer(segundos, api.vagas.release).start()
    return api


def test_quem_grava_com_tudo_ocupado_espera_e_grava_uma_vez_so():
    api = _cheia_por(0.5, lambda op, argumentos: {"gravou": argumentos["nome"]})
    inicio = time.monotonic()
    assert tela.fonte_pela_lambda("f-compras", api=api).chamar("acesso.criar_usuario", {"nome": "Maria"}) == {"gravou": "Maria"}
    assert api.rodaram == ["acesso.criar_usuario"] and api.recusas > 0 and 0.4 < time.monotonic() - inicio < 2


def test_o_banco_sem_vaga_tambem_espera_porque_nada_rodou():
    respostas = [RuntimeError("OperationalError: too many connections for role"), RuntimeError("OperationalError: too many connections for role"), None]

    def atender(op, argumentos):
        erro = respostas.pop(0)
        if erro:
            raise erro
        return "entrou"

    assert tela.fonte_pela_lambda("f-compras", api=Nuvem(atender)).chamar("ping", {}) == "entrou" and not respostas


def test_a_pagina_inteira_tem_um_prazo_so_e_no_fim_dele_nada_rodou():
    api = _cheia_por(5, lambda op, argumentos: "tarde demais")
    nuvem.esperar_vaga_ate(time.monotonic() + 0.4)
    inicio = time.monotonic()
    for _ in range(2):              # a segunda chamada da mesma página não ganha prazo novo
        with pytest.raises(tela.FonteIndisponivel):
            tela.fonte_pela_lambda("f-compras", api=api).chamar("acesso.criar_usuario", {})
    assert time.monotonic() - inicio < 1.5 and api.rodaram == []
    assert nuvem.ESPERA_DA_VAGA_S <= tela.PRAZO_DA_FILA_S < 30 and nuvem.pausa_na_fila(5) <= 0.05 < 0.075 <= nuvem.pausa_na_fila(0)


def test_a_lista_adiantada_nao_passa_para_o_pedido_seguinte():
    fonte = tela.fonte_pela_lambda("f-compras", api=Nuvem(lambda op, argumentos: "nova"))
    fonte._adiantada = ("compra.listar", "{}", "de outra pessoa")
    tela.tratar({"rawPath": "/piloto/static/tela.css", "requestContext": {"http": {"method": "GET"}}}, fonte, SEGREDO, "/piloto")
    assert fonte._adiantada is None and fonte._pedir("compra.listar", {}) == "nova"


def test_nos_segundos_da_publicacao_a_funcao_antiga_ainda_atende(monkeypatch):
    """A tela nova chega antes da função do banco nova: a chamada junta é recusada, e a página faz as duas de antes."""
    from contato.lambdas import operacao
    antigas = tuple(o for o in compras_banco.OPERACOES if o != "acesso.cascata_e_pagina")

    def atender(op, argumentos):
        operacao({"op": op}, antigas)
        return {"quem": op}

    api = Nuvem(atender)
    fonte = tela.fonte_pela_lambda("f-compras", api=api)
    fonte.adiantar(7, "compra.listar", {"usuario_id": 7})
    assert fonte.cascata(7) == {"quem": "acesso.cascata"} and fonte._pedir("compra.listar", {"usuario_id": 7}) == {"quem": "compra.listar"}
    nuvem.esperar_vaga_ate(time.monotonic() - 60)       # o prazo velho de outra página
    monkeypatch.setattr(tela.toque, "e_toque", lambda *a: True)
    tela.handler({})
    assert nuvem.tempo_na_fila() == nuvem.ESPERA_DA_VAGA_S
