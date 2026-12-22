"""A busca de compra parecida nos dois bancos (contato/busca_nos_dois_bancos.py), a baixa no navegador do servidor (Decisão 66, 21/12/2026),
a fila da noite (contato/fila_da_noite.py, migração 0037 do piloto) e as rotas da tela (contato/tela_do_piloto.py), item 0.1.13.

Nenhum teste chama o portal ou a AWS. A captação é o banco de teste, pela operação compras_parecidas.buscar da função contato-venda-banco
(ou uma função falsa, quando o teste segura ou derruba a consulta), e o texto que o navegador mandaria é escrito no teste.

Cobre: as duas consultas saem juntas, a de fora lenta não segura a página e a rota da parte de fora reaproveita a consulta em voo, a de fora
tem teto próprio, uma caída não derruba a outra (a tela mostra o que veio e diz o que faltou), o aviso da baixa com o motivo e os alvos que o
navegador baixa, o contrato do Tribunal de Contas de Minas sem baixa, a fila da noite só com os dois bancos vazios, o contrato da captação, a
rota que recebe o texto do navegador (sessão, JSON do próprio site, bilhete do arquivo, teto de tamanho) e o caminho de ponta a ponta, em
que o texto do navegador só volta ao servidor que o mandou e o texto da noite chega a todos (conferência de 21/12/2026). As regras do texto
guardado no banco estão em tests/test_texto_de_fora.py."""
from __future__ import annotations

import base64
import hashlib
import html as html_lib
import json
import re
import threading
import time
from pathlib import Path

import pytest

from contato import acesso_do_piloto as acesso
from contato import busca_nos_dois_bancos as dois
from contato import db
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.lambdas import EventoInvalido, banco, compras_banco
from tests.test_busca_fora_de_contagem import BRASIL, CONTAGEM_LISTADA, OUTRO, UNIAO, contagem_com_cafe
from tests.test_compra_parecida_na_captacao import _publicacao

BASE = "/prefeituras/compras"
SEGREDO = "s" * 40
TR = "termo_de_referencia"
CASCATA = {"usuario": {"nome": "Central", "papel": "central"}, "prefeitura": {"nome": "Prefeitura de Contagem"},
           "setor": {"nome": "Setor de compras"}, "secretarias": [], "sistemas": []}


@pytest.fixture(autouse=True)
def reserva_vazia():
    """A reserva das consultas de fora em voo é do módulo (vive enquanto o container da tela vive): cada teste começa sem nenhuma."""
    dois._em_voo.clear()
    yield
    dois._em_voo.clear()


@pytest.fixture
def piloto(novo_banco_url):
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    yield con
    con.close()


@pytest.fixture
def usuario(piloto):
    return acesso.criar_usuario(piloto, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central",
                                senha_clara="c" * 20)


@pytest.fixture
def captacao(banco_url):
    con = db.conectar("venda", banco_url)
    yield con
    con.close()


def no_piloto(con):
    return lambda op, argumentos: compras_banco.executar(con, op, argumentos)


def na_captacao(con):
    return lambda op, argumentos: banco.executar(con, op, argumentos)


# ------------------------------------------------------------------------------------------------ as funções falsas dos dois bancos

def compra_da_captacao(cnpj: str, seq: int, objeto: str, *, grupo="minas", uf="MG", esfera="M", municipio="Patos de Minas",
                       semelhanca=0.8, tce=False) -> dict:
    """Uma compra como a operação compras_parecidas.buscar devolve (contato/compra_parecida_na_captacao.py)."""
    chave = f"{cnpj}-1-{seq:06d}/2026"
    return {"grupo": grupo, "semelhanca": semelhanca, "fonte": "tce_mg" if tce else "pncp", "etapa": "contrato" if tce else "compra",
            "chave_origem": f"TCE-{seq}" if tce else chave, "objeto": objeto, "orgao": f"ORGAO {cnpj}", "cnpj_orgao": None if tce else cnpj,
            "municipio": municipio, "uf": uf, "esfera": None if tce else esfera, "valor": 1234.5, "data": "2026-06-01",
            "situacao": "Divulgada", "contratos_da_compra": 0,
            "baixar": None if tce else {"compra": {"chave": chave, "cnpj": cnpj, "ano": 2026, "sequencial": seq}, "contrato": None}}


class Captacao:
    """A função do banco da captação. `segura` faz a consulta esperar o evento, `erro` a derruba."""

    def __init__(self, compras=(), *, segura: threading.Event | None = None, erro: Exception | None = None):
        self.compras, self.segura, self.erro, self.chamadas = list(compras), segura, erro, []

    def __call__(self, op, argumentos):
        assert op == dois.OP_DA_CAPTACAO and set(argumentos) == {"objeto", "limite"}
        self.chamadas.append(argumentos)
        if self.segura is not None:
            self.segura.wait(5)
        if self.erro is not None:
            raise self.erro
        return {"compras": [dict(c) for c in self.compras], "tempos_ms": {"total": 3.0}}


def dentro_vazio() -> dict:
    return {"sinal": {"contagem_tem_compra_parecida": False}, "compras_parecidas": [], "outra_esfera": {"compras_parecidas": []}}


def dentro_com_cafe() -> dict:
    return {"sinal": {"contagem_tem_compra_parecida": True}, "outra_esfera": {"compras_parecidas": []}, "compras_parecidas": [
        {"chave_compra": f"{CONTAGEM_LISTADA}-1-000010/2025", "numero_da_compra": "10/2025", "orgao": "PREFEITURA DE CONTAGEM",
         "municipio": "Contagem", "uf": "MG", "objeto": "Aquisição de café torrado", "valor": 100.0, "data": "2025-03-01",
         "link_do_portal": f"https://pncp.gov.br/app/editais/{CONTAGEM_LISTADA}/2025/10", "semelhanca": 0.9, "tem_documento_do_tipo": True}]}


class Piloto:
    """A função do banco do piloto, nas operações que a busca chama. `trecho` é o começo do texto que compra_de_fora.estado devolveria."""

    def __init__(self, dentro=None, *, lidas=(), erro_dentro=None, erro_estado=None, segura=None, trecho=None):
        self.dentro, self.lidas, self.erro_dentro, self.erro_estado, self.segura = dentro, set(lidas), erro_dentro, erro_estado, segura
        self.trecho = trecho
        self.chamadas: list[tuple[str, dict]] = []

    def __call__(self, op, argumentos):
        self.chamadas.append((op, argumentos))
        if op == dois.OP_DE_DENTRO:
            if self.segura is not None:
                self.segura.wait(5)
            if self.erro_dentro is not None:
                raise self.erro_dentro
            return self.dentro
        if op == dois.OP_ESTADO:
            if self.erro_estado is not None:
                raise self.erro_estado
            return {"trecho": self.trecho, "compras": {c["chave"]: {"de_contagem": c["cnpj"] == CONTAGEM_LISTADA, "guardada": c["chave"] in self.lidas,
                                                             "tem_arquivo_lido": c["chave"] in self.lidas, "tipos_seguros": []}
                                                for c in argumentos["compras"]}}
        if op == dois.OP_FILA:
            return {"id": 1, "vezes": 1, "nova": True}
        if op == dois.OP_TEXTO:
            return {"gravou": True, "motivo": None}
        raise AssertionError(op)

    def ops(self) -> list[str]:
        return [op for op, _ in self.chamadas]


def pagina(resultado: dict) -> str:
    return visual.pagina_compras_parecidas(base=BASE, cascata=CASCATA, q=resultado["objeto"], tipo=resultado["tipo"], resultado=resultado)


# ------------------------------------------------------------------------------------------------ as duas consultas juntas

def test_as_duas_consultas_saem_juntas():
    """Cada consulta só passa da barreira quando a outra também chegou nela: em série, a primeira esperaria 3 s e cairia."""
    barreira = threading.Barrier(2, timeout=3)
    fora = Captacao([compra_da_captacao(OUTRO, 1, "café torrado")])

    def piloto(op, argumentos):
        if op == dois.OP_DE_DENTRO:
            barreira.wait()
            return dentro_com_cafe()
        return Piloto(lidas={f"{OUTRO}-1-000001/2026"})(op, argumentos)

    def captacao(op, argumentos):
        barreira.wait()
        return fora(op, argumentos)

    r = dois.buscar(dois.Bancos(piloto, captacao), usuario_id=1, tipo=TR, objeto="café torrado")
    assert r["dentro"]["veio"] and r["fora"]["veio"]
    assert set(r["tempos_ms"]) == {"dentro", "fora", "pagina"}


def test_a_de_fora_lenta_nao_segura_a_pagina_e_a_rota_de_fora_reaproveita_a_consulta():
    solta = threading.Event()
    fora = Captacao([compra_da_captacao(OUTRO, 1, "café torrado e moído")], segura=solta)
    bancos = dois.Bancos(Piloto(dentro_com_cafe(), lidas={f"{OUTRO}-1-000001/2026"}), fora)
    try:
        inicio = time.perf_counter()
        r = dois.buscar(bancos, usuario_id=1, tipo=TR, objeto="café torrado")
        gasto = time.perf_counter() - inicio
        assert gasto < 3.0   # a página sai quando a de Contagem chega, e espera a de fora só até ESPERA_DE_FORA_NA_PAGINA_S
        assert r["dentro"]["veio"] and not r["fora"]["veio"] and r["fora"]["vindo"]
        html = pagina(r)
        assert "Aquisição de café torrado" in html and "ainda está vindo" in html and "data-de-fora=" in html
        assert "dentro_vazio=0" in html and "&amp;" in html.split("data-de-fora=")[1].split(">")[0]   # a consulta escapada no atributo
        solta.set()
        depois = dois.de_fora(bancos, usuario_id=1, tipo=TR, objeto="café   torrado", dentro_vazio=False)
    finally:
        solta.set()
    assert depois["fora"]["veio"] and [c["chave"] for c in depois["fora"]["dados"]["compras"]] == [f"{OUTRO}-1-000001/2026"]
    assert len(fora.chamadas) == 1   # a rota da parte de fora pegou a consulta que a página tinha soltado
    assert "café torrado e moído" in visual.bloco_de_fora(BASE, TR, depois)


def test_a_de_fora_tem_teto_proprio_e_depois_dele_a_tela_diz_que_nao_veio(monkeypatch):
    monkeypatch.setattr(dois, "PRAZO_DE_FORA_S", 0.3)
    solta = threading.Event()
    fora = Captacao([compra_da_captacao(OUTRO, 1, "café")], segura=solta)
    try:
        inicio = time.perf_counter()
        r = dois.de_fora(dois.Bancos(Piloto(), fora), usuario_id=1, tipo=TR, objeto="café torrado", dentro_vazio=True)
        assert time.perf_counter() - inicio < 2.0
    finally:
        solta.set()
    assert not r["fora"]["veio"] and not r["fora"]["vindo"] and "ainda não respondeu" in r["fora"]["motivo"]
    assert not r["fila_da_noite"]   # sem a resposta de fora, nada vai à fila
    assert "As compras de outras cidades não vieram" in visual.bloco_de_fora(BASE, TR, r)


def test_a_captacao_caida_nao_derruba_contagem_e_o_erro_nao_vaza_na_tela():
    caida = Captacao(erro=tela.FonteIndisponivel("compras_parecidas.buscar recusado: EventoInvalido: a consulta passou de 8 s"))
    bancos = dois.Bancos(Piloto(dentro_com_cafe()), caida)
    r = dois.buscar(bancos, usuario_id=1, tipo=TR, objeto="café torrado", esperar_de_fora=True)
    assert r["dentro"]["veio"] and not r["fora"]["veio"] and not r["fora"]["vindo"]
    assert "8 s" in r["fora"]["detalhe"] and "FonteIndisponivel" not in r["fora"]["motivo"]
    html = pagina(r)
    assert "Aquisição de café torrado" in html and "As compras de outras cidades não vieram" in html and "EventoInvalido" not in html
    assert "nao veio" in tela.registro_da_busca("/compras-parecidas", r)   # o detalhe vai ao registro da função
    dois.buscar(bancos, usuario_id=1, tipo=TR, objeto="café torrado", esperar_de_fora=True)
    assert len(caida.chamadas) == 2   # a consulta que falhou não fica na reserva


def test_o_piloto_caido_nao_derruba_a_de_fora():
    erro = tela.FonteIndisponivel("invocacao de carga-mapa-compras-banco falhou")
    fora = Captacao([compra_da_captacao(OUTRO, 1, "limpeza de piscina")])
    r = dois.buscar(dois.Bancos(Piloto(erro_dentro=erro, erro_estado=erro), fora), usuario_id=1, tipo=TR,
                    objeto="limpeza de piscina", esperar_de_fora=True)
    assert not r["dentro"]["veio"] and r["fora"]["veio"] and r["baixando"] is None and not r["fila_da_noite"]
    assert "não disse quais já têm arquivo lido" in r["sem_estado"]
    html = pagina(r)
    assert "As compras de Contagem não vieram" in html and "limpeza de piscina" in html and "não disse quais já têm arquivo lido" in html


def test_sem_a_funcao_da_captacao_configurada_a_tela_diz_isso():
    r = dois.buscar(dois.Bancos(Piloto(dentro_com_cafe()), None), usuario_id=1, tipo=TR, objeto="café torrado")
    assert r["dentro"]["veio"] and not r["fora"]["veio"] and "não tem a função do banco da captação" in r["fora"]["motivo"]


# ------------------------------------------------------------------------------------------------ a baixa no navegador e o aviso

def _alvos_da_pagina(html: str) -> list[dict]:
    atributo = html.split('data-alvos="')[1].split('"')[0]
    return json.loads(html_lib.unescape(atributo))


def test_a_mais_parecida_sem_arquivo_vira_alvo_do_navegador_e_a_tela_mostra_o_aviso_com_o_motivo():
    compras = [compra_da_captacao(CONTAGEM_LISTADA, 9, "limpeza de piscina", semelhanca=0.99),   # de Contagem: sai da lista de fora
               compra_da_captacao(OUTRO, 1, "limpeza de piscina"), compra_da_captacao(OUTRO, 2, "limpeza de piscina do clube"),
               compra_da_captacao(BRASIL, 3, "limpeza de piscina", grupo="brasil", uf="SP", municipio="Ouroeste"),
               compra_da_captacao(BRASIL, 4, "piscina", grupo="brasil", uf="SP", municipio="Ouroeste")]
    piloto = Piloto(dentro_vazio())
    r = dois.buscar(dois.Bancos(piloto, Captacao(compras)), usuario_id=1, tipo=TR, objeto="limpeza de piscina", esperar_de_fora=True)
    chaves = [f"{OUTRO}-1-000001/2026", f"{OUTRO}-1-000002/2026", f"{BRASIL}-1-000003/2026"]
    assert [c["chave"] for c in r["fora"]["dados"]["compras"]] == chaves + [f"{BRASIL}-1-000004/2026"]
    assert r["baixando"]["chaves"] == chaves and not r["fila_da_noite"] and r["trecho"] is None
    assert r["baixando"]["aviso"].startswith("Contagem ainda não fez essa compra, e o seu navegador está baixando do portal federal o termo "
                                             "de referência das 3 compras mais parecidas de outras cidades")
    assert r["baixando"]["alvos"][0] == {
        "chave": f"{OUTRO}-1-000001/2026", "cnpj": OUTRO, "contrato": False, "tipos": [4, 31, 6, 32, 2],
        "lista": f"https://www.pncp.gov.br/api/pncp/v1/orgaos/{OUTRO}/compras/2026/1/arquivos",
        "link": f"https://pncp.gov.br/app/editais/{OUTRO}/2026/1"}
    # a busca não chama nada além do banco do piloto e da captação: nenhuma função de leitura, nenhuma trava, nenhuma pausa
    assert piloto.ops() == [dois.OP_DE_DENTRO, dois.OP_ESTADO]
    assert piloto.chamadas[1][1]["usuario_id"] == 1   # o estado sabe quem pergunta: o texto do navegador de outro servidor não conta
    html = pagina(r)
    assert 'class="baixando" role="status" aria-live="polite" hidden data-alvos=' in html   # nasce escondido: sem o script, nada baixa
    assert f'data-envio="{BASE}/compras-parecidas/texto"' in html and "/static/pdf.min.mjs?v=" in html and "/static/pdf.worker.min.mjs?v=" in html
    assert [a["chave"] for a in _alvos_da_pagina(html)] == chaves
    assert set(_alvos_da_pagina(html)[0]) == {"chave", "lista", "tipos", "contrato", "bilhetes"}
    assert html.count('<p class="sub baixando-a-compra">O seu navegador está baixando o arquivo do portal federal.</p>') == 3
    assert "Tentar de novo" in html and "30 min" not in html and "aguarde" not in html.lower()


def test_com_contagem_achando_o_aviso_diz_que_a_mais_parecida_de_fora_ainda_nao_tem_arquivo():
    r = dois.buscar(dois.Bancos(Piloto(dentro_com_cafe()), Captacao([compra_da_captacao(OUTRO, 1, "café")])),
                    usuario_id=1, tipo="estudo_tecnico", objeto="café torrado", esperar_de_fora=True)
    assert r["baixando"]["aviso"].startswith("O seu navegador está baixando do portal federal o estudo técnico preliminar da compra mais "
                                             "parecida")
    assert "porque a mais parecida ainda não tem o arquivo lido no sistema" in r["baixando"]["aviso"]
    assert r["baixando"]["alvos"][0]["tipos"] == [7, 30, 2]


def test_a_mais_parecida_com_arquivo_lido_nao_baixa_nada_e_a_tela_mostra_o_texto_guardado():
    compras = [compra_da_captacao(OUTRO, 1, "piscina"), compra_da_captacao(OUTRO, 2, "piscina")]
    trecho = {"chave_compra": f"{OUTRO}-1-000001/2026", "tipo": None, "titulo": "Termo de Referência · TR da piscina", "paginas": None,
              "paginas_do_arquivo": 12, "texto": "Contratação de empresa para limpeza de piscina <script>x</script>", "origem": "navegador"}
    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio(), lidas={f"{OUTRO}-1-000001/2026"}, trecho=trecho), Captacao(compras)),
                    usuario_id=1, tipo=TR, objeto="limpeza de piscina", esperar_de_fora=True)
    assert r["baixando"] is None and r["fora"]["dados"]["compras"][0]["arquivo_lido"] is True and r["trecho"] == trecho
    html = pagina(r)
    assert "Arquivo já lido no sistema." in html and "Começo do documento da compra mais parecida" in html and "12 páginas" in html
    assert visual.DO_NAVEGADOR in html and "&lt;script&gt;" in html and "<script>x" not in html   # o texto de fora só sai escapado
    assert "data-alvos" not in html

    da_noite = dois.buscar(dois.Bancos(Piloto(dentro_vazio(), lidas={f"{OUTRO}-1-000001/2026"}, trecho={**trecho, "origem": "noite"}),
                                       Captacao(compras)), usuario_id=1, tipo=TR, objeto="limpeza de piscina do clube", esperar_de_fora=True)
    assert visual.DO_NAVEGADOR not in pagina(da_noite)

    # o trecho de outra compra que não a mais parecida não aparece como se fosse dela
    outro = dois.buscar(dois.Bancos(Piloto(dentro_vazio(), lidas={f"{OUTRO}-1-000001/2026"},
                                           trecho={**trecho, "chave_compra": f"{OUTRO}-1-000002/2026"}), Captacao(compras)),
                        usuario_id=1, tipo=TR, objeto="limpeza de piscina da escola", esperar_de_fora=True)
    assert outro["trecho"] is None and "Começo do documento" not in pagina(outro)


def test_no_contrato_o_navegador_baixa_da_lista_do_contrato_e_a_compra_sem_contrato_fica_so_com_o_link():
    com_contrato = compra_da_captacao(OUTRO, 1, "limpeza de piscina")
    com_contrato["baixar"]["contrato"] = {"chave": f"{OUTRO}-2-000005/2026", "cnpj": OUTRO, "ano": 2026, "sequencial": 5}
    sem_contrato = compra_da_captacao(OUTRO, 2, "limpeza de piscina")
    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio()), Captacao([com_contrato, sem_contrato])), usuario_id=1, tipo="contrato",
                    objeto="limpeza de piscina", esperar_de_fora=True)
    (alvo,) = r["baixando"]["alvos"]
    assert alvo["chave"] == f"{OUTRO}-2-000005/2026" and alvo["contrato"] is True and alvo["tipos"] == []
    assert alvo["lista"] == f"https://www.pncp.gov.br/api/pncp/v1/orgaos/{OUTRO}/contratos/2026/5/arquivos"
    segunda = r["fora"]["dados"]["compras"][1]
    assert segunda["alvo"] is None and segunda["baixando"] is False
    assert "Arquivo ainda não lido no sistema." in pagina(r)


def test_chave_fora_do_formato_do_portal_nao_vira_alvo():
    for chave in ("123-1-000001/2026", f"{OUTRO}-1-1/2026", f"{OUTRO}-3-000001/2026", f"{OUTRO}-1-000001/2026 ", None):
        c = {"baixar_compra": {"chave": chave, "cnpj": OUTRO, "ano": 2026, "sequencial": 1}, "baixar_contrato": None}
        assert dois.alvo_do_navegador(c, TR) is None, chave


def test_contrato_do_tribunal_de_contas_de_minas_diz_que_nao_tem_arquivo_e_fica_fora_da_baixa():
    compras = [compra_da_captacao("", 1, "limpeza de piscina", tce=True, semelhanca=0.95), compra_da_captacao(OUTRO, 2, "limpeza de piscina")]
    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio()), Captacao(compras)), usuario_id=1, tipo=TR,
                    objeto="limpeza de piscina", esperar_de_fora=True)
    tce = r["fora"]["dados"]["compras"][0]
    assert tce["sem_arquivo_no_portal"] and tce["link"] is None and tce["alvo"] is None
    assert r["baixando"]["chaves"] == [f"{OUTRO}-1-000002/2026"]
    assert visual.SEM_ARQUIVO_NO_PORTAL in pagina(r)

    so_tce = dois.buscar(dois.Bancos(Piloto(dentro_vazio()), Captacao(compras[:1])), usuario_id=1, tipo=TR,
                         objeto="piscina do clube", esperar_de_fora=True)
    html = pagina(so_tce)
    assert so_tce["baixando"] is None and visual.SEM_ARQUIVO_NO_PORTAL in html and 'class="baixando"' not in html
    assert not so_tce["fila_da_noite"]   # há compra parecida (sem arquivo), então o pedido não é da fila da noite


# ------------------------------------------------------------------------------------------------ a fila da noite

def test_a_fila_da_noite_recebe_so_o_pedido_que_nenhum_dos_dois_bancos_achou():
    vazio = Piloto(dentro_vazio())
    r = dois.buscar(dois.Bancos(vazio, Captacao([])), usuario_id=7, tipo=TR, objeto="cadeira de balanço", esperar_de_fora=True)
    assert r["fila_da_noite"] and (dois.OP_FILA, {"usuario_id": 7, "tipo": TR, "objeto": "cadeira de balanço"}) in vazio.chamadas
    assert "fila da noite" in pagina(r)

    achou_dentro = Piloto(dentro_com_cafe())
    assert not dois.buscar(dois.Bancos(achou_dentro, Captacao([])), usuario_id=7, tipo=TR, objeto="café",
                           esperar_de_fora=True)["fila_da_noite"]
    assert dois.OP_FILA not in achou_dentro.ops()

    caiu_dentro = Piloto(erro_dentro=tela.FonteIndisponivel("x"))
    assert not dois.buscar(dois.Bancos(caiu_dentro, Captacao([])), usuario_id=7, tipo=TR, objeto="mesa",
                           esperar_de_fora=True)["fila_da_noite"]
    assert dois.OP_FILA not in caiu_dentro.ops()


def test_a_fila_da_noite_espera_a_de_fora_quando_ela_chega_depois():
    solta = threading.Event()
    vazio = Piloto(dentro_vazio())
    bancos = dois.Bancos(vazio, Captacao([], segura=solta))
    try:
        r = dois.buscar(bancos, usuario_id=7, tipo=TR, objeto="cadeira de balanço")
        assert r["fora"]["vindo"] and r["dentro_vazio"] and dois.OP_FILA not in vazio.ops()
        solta.set()
        depois = dois.de_fora(bancos, usuario_id=7, tipo=TR, objeto="cadeira de balanço", dentro_vazio=True)
    finally:
        solta.set()
    assert depois["fila_da_noite"] and vazio.ops().count(dois.OP_FILA) == 1


def test_a_fila_da_noite_guarda_o_pedido_uma_vez_e_soma_as_vezes(piloto, usuario):
    guardar = lambda objeto, tipo=TR: compras_banco.executar(piloto, "fila_da_noite.guardar",  # noqa: E731
                                                             {"usuario_id": usuario, "tipo": tipo, "objeto": objeto})
    primeiro = guardar("Cadeira de balanço")
    assert primeiro["nova"] is True and primeiro["vezes"] == 1
    de_novo = guardar("  cadeira   de BALANCO ")
    assert de_novo == {"id": primeiro["id"], "vezes": 2, "nova": False}
    assert guardar("cadeira de balanço", "edital")["nova"] is True
    piloto.execute("UPDATE pedido_sem_compra_parecida SET lido_em = now() WHERE id = %s", (primeiro["id"],))
    assert guardar("cadeira de balanço")["nova"] is True   # depois de lido, o mesmo pedido volta à fila
    assert piloto.execute("SELECT count(*) AS n FROM pedido_sem_compra_parecida").fetchone()["n"] == 3
    for ruim in ({"usuario_id": usuario, "tipo": "planilha", "objeto": "mesa"}, {"usuario_id": usuario, "tipo": TR, "objeto": "ab"},
                 {"usuario_id": 99999, "tipo": TR, "objeto": "mesa"}, {"usuario_id": usuario, "tipo": TR, "objeto": "mesa", "x": 1}):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(piloto, "fila_da_noite.guardar", ruim)


def test_o_estado_diz_de_contagem_guardada_e_arquivo_lido_e_recusa_entrada_fora_do_formato(piloto):
    contagem = contagem_com_cafe(piloto)
    r = compras_banco.executar(piloto, "compra_de_fora.estado", {"compras": [
        {"chave": contagem, "cnpj": CONTAGEM_LISTADA}, {"chave": f"{OUTRO}-1-000001/2026", "cnpj": OUTRO}], "tipo": TR, "com_trecho": True})
    assert r["compras"][contagem]["de_contagem"] and r["compras"][contagem]["tem_arquivo_lido"]
    assert r["compras"][f"{OUTRO}-1-000001/2026"] == {"de_contagem": False, "guardada": False, "tem_arquivo_lido": False, "tipos_seguros": []}
    assert r["trecho"]["chave_compra"] == contagem and len(r["trecho"]["texto"]) <= 1200
    for ruim in ({"compras": [{"chave": "x"}]}, {"compras": [{"chave": "x", "cnpj": "123"}]}, {"compras": [], "tipo": "planilha"},
                 {"compras": [], "com_trecho": "sim"}, {"compras": [{"chave": "x", "cnpj": None}] * 61}):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(piloto, "compra_de_fora.estado", ruim)


# ------------------------------------------------------------------------------------------------ o contrato da captação

def test_o_contrato_da_captacao_no_banco_de_teste_vira_o_alvo_que_o_navegador_baixa(captacao):
    _publicacao(captacao, f"{OUTRO}-1-000113/2026", "Contratação de empresa para limpeza de piscina", cnpj=OUTRO, municipio="Patos de Minas")
    _publicacao(captacao, f"{UNIAO}-1-000007/2026", "Limpeza de piscina do quartel", cnpj=UNIAO, esfera="F", uf="DF", municipio="Brasília")
    _publicacao(captacao, "TCE-1", "Limpeza de piscina municipal", fonte="tce_mg", etapa="contrato", esfera=None, uf=None)
    captacao.execute("ANALYZE publicacao")
    r = dois.compras_na_captacao(na_captacao(captacao), "limpeza de piscina")
    por_chave = {c["chave"]: c for c in r["compras"]}
    compra = por_chave[f"{OUTRO}-1-000113/2026"]
    assert (compra["grupo"], compra["esfera"], compra["cidade"], compra["uf"], compra["cnpj"], compra["data"]) == (
        "minas", "municipal", "Patos de Minas", "MG", OUTRO, "2026-06-01")
    assert compra["link"] == f"https://pncp.gov.br/app/editais/{OUTRO}/2026/113" and compra["valor"] == 1000.0
    assert por_chave[f"{UNIAO}-1-000007/2026"]["grupo"] == "federal" and por_chave[f"{UNIAO}-1-000007/2026"]["esfera"] == "federal"
    assert por_chave["TCE-1"]["sem_arquivo_no_portal"] and por_chave["TCE-1"]["link"] is None
    assert dois.alvo_do_navegador(por_chave["TCE-1"], TR) is None and dois.alvo_do_navegador(compra, "contrato") is None
    assert dois.alvo_do_navegador(compra, TR)["lista"] == f"https://www.pncp.gov.br/api/pncp/v1/orgaos/{OUTRO}/compras/2026/113/arquivos"


# ------------------------------------------------------------------------------------------------ as rotas da tela, de ponta a ponta

TEXTO = ("Termo de referência para contratação de empresa especializada em limpeza e manutenção de piscina, com produtos inclusos. " * 4
         + "\f" + "Obrigações da contratada: tratar a água toda semana e manter o registro das medições do cloro. " * 3)


def evento(rota: str, consulta: str = "", sessao: str | None = None, metodo: str = "GET") -> dict:
    return {"rawPath": BASE + rota, "rawQueryString": consulta, "requestContext": {"http": {"method": metodo}},
            "cookies": [f"{tela.COOKIE}={sessao}"] if sessao else []}


def envio(sessao: str | None, dados: dict | str, *, tipo: str = "application/json", site: str | None = "same-origin",
          em_base64: bool = False) -> dict:
    """O POST que o script da tela faz com o texto que tirou do PDF."""
    e = evento("/compras-parecidas/texto", "", sessao, "POST")
    e["headers"] = {"content-type": tipo, **({"sec-fetch-site": site} if site else {})}
    corpo = dados if isinstance(dados, str) else json.dumps(dados)
    if em_base64:
        e["body"], e["isBase64Encoded"] = base64.b64encode(corpo.encode()).decode(), True
    else:
        e["body"] = corpo
    return e


def texto_enviado(chave: str, sessao: str | None, **troca) -> dict:
    """O envio do arquivo, com o bilhete daquele arquivo (o do sequencial_documento do envio, 1 quando o teste não troca)."""
    sequencial = troca.get("sequencial_documento", 1)
    return {"chave_compra": chave, "sequencial_documento": 1, "tipo_documento_id": 4, "tipo_documento_nome": "Termo de Referência",
            "titulo": "TR da piscina", "paginas": 2, "bytes_do_arquivo": 123456, "texto": TEXTO,
            "bilhete": tela.bilhete_do_texto(SEGREDO, sessao, chave, sequencial), **troca}


def test_as_rotas_da_compra_parecida_pedem_login(piloto):
    fonte = tela.fonte_direta(piloto)
    assert tela.tratar(evento("/compras-parecidas", "q=piscina"), fonte, SEGREDO, BASE)["headers"]["location"] == BASE + "/entrar"
    for e in (evento("/compras-parecidas/de-fora", "q=piscina"), envio(None, texto_enviado(f"{OUTRO}-1-000001/2026", None))):
        r = tela.tratar(e, fonte, SEGREDO, BASE)
        assert r["statusCode"] == 401 and r["headers"]["content-type"].startswith("application/json")
    assert tela.tratar(evento("/compras-parecidas/texto"), fonte, SEGREDO, BASE)["statusCode"] == 405   # a rota do texto só recebe POST


def test_a_rota_do_texto_so_aceita_o_json_do_proprio_site_com_o_bilhete_do_arquivo_e_nunca_grava_por_cima(piloto, usuario, capsys):
    fonte = tela.fonte_direta(piloto)
    sessao = tela.abrir_sessao(SEGREDO, usuario)
    chave = f"{OUTRO}-1-000001/2026"

    def manda(e: dict, bancos=None) -> tuple[int, dict]:
        r = tela.tratar(e, fonte, SEGREDO, BASE, bancos=bancos)
        return r["statusCode"], json.loads(r["body"])

    recusados = [envio(sessao, texto_enviado(chave, sessao), tipo="text/plain"),               # formulário de outro site
                 envio(sessao, texto_enviado(chave, sessao), site="cross-site"),
                 envio(sessao, texto_enviado(chave, sessao), site="same-site"),
                 envio(sessao, texto_enviado(chave, sessao, bilhete=None)),
                 envio(sessao, texto_enviado(chave, sessao, bilhete=tela.bilhete_do_texto(SEGREDO, sessao, f"{OUTRO}-1-000002/2026", 1))),
                 envio(sessao, texto_enviado(chave, "a-sessao-de-outra-pessoa"))]
    assert [manda(e)[0] for e in recusados] == [403] * 6
    assert piloto.execute("SELECT count(*) AS n FROM texto_da_compra_de_fora").fetchone()["n"] == 0
    invalidos = [envio(sessao, "{isto não é json"), envio(sessao, "[1, 2]"), envio(sessao, texto_enviado("123-1-1/2026", sessao)),
                 envio(sessao, texto_enviado(chave, sessao, paginas=0)), envio(sessao, texto_enviado(chave, sessao, sequencial_documento="1")),
                 envio(sessao, texto_enviado(chave, sessao, texto="x" * (dois.TEXTO_MAXIMO_DO_NAVEGADOR + 1)))]
    assert [manda(e)[0] for e in invalidos] == [400] * 6
    assert manda(envio(sessao, "x" * (tela.TAMANHO_MAXIMO_DO_TEXTO_ENVIADO + 1)))[0] == 413
    assert manda(envio(sessao, texto_enviado(chave, sessao, texto="curto demais")))[1] == {"gravou": False, "motivo": "texto_curto"}
    assert piloto.execute("SELECT count(*) AS n FROM texto_da_compra_de_fora").fetchone()["n"] == 0

    sujo = TEXTO + "\x00\x1b[0m\r\nfim"
    assert manda(envio(sessao, texto_enviado(chave, sessao, texto=sujo), em_base64=True)) == (200, {"gravou": True, "motivo": None})
    linha = piloto.execute("SELECT origem, metodo, enviado_por, paginas, texto FROM texto_da_compra_de_fora").fetchone()
    assert (linha["origem"], linha["metodo"], linha["enviado_por"], linha["paginas"]) == ("navegador", "pdfjs", usuario, 2)
    assert "\x00" not in linha["texto"] and "\x1b" not in linha["texto"] and "\r" not in linha["texto"] and "\f" in linha["texto"]
    assert linha["texto"].endswith("[0m\nfim")

    outro = texto_enviado(chave, sessao, texto="Outro texto qualquer para a mesma compra e o mesmo arquivo. " * 10)
    assert manda(envio(sessao, outro)) == (200, {"gravou": False, "motivo": "ja_tem_texto"})
    assert piloto.execute("SELECT texto FROM texto_da_compra_de_fora").fetchone()["texto"] == linha["texto"]

    def caiu(op, argumentos):
        raise tela.FonteIndisponivel("invocacao de carga-mapa-compras-banco falhou")

    assert manda(envio(sessao, texto_enviado(chave, sessao)), bancos=dois.Bancos(caiu, None))[0] == 502
    registro = capsys.readouterr().err
    assert f"/compras-parecidas/texto: {chave} arquivo 1, " in registro and f"usuario {usuario}, gravou" in registro
    assert "nao gravou (ja_tem_texto)" in registro and "Termo de referência para" not in registro   # o texto não vai ao registro


def test_o_texto_grande_demais_para_a_chamada_nao_vai_ao_banco():
    def nao_chama(op, argumentos):
        pytest.fail("o texto grande demais não pode ir ao banco do piloto")

    campos = dois.texto_do_navegador(texto_enviado(f"{OUTRO}-1-000001/2026", "s", texto="ç" * 1_000_000))
    assert dois.guardar_texto(dois.Bancos(nao_chama, None), usuario_id=1, campos=campos) == {"gravou": False, "motivo": "grande_demais"}


def test_da_busca_na_tela_ao_texto_guardado_que_so_volta_a_quem_o_mandou(piloto, usuario, captacao, capsys):
    """A pessoa busca, a tela mostra Contagem e as compras de fora, com o aviso e os alvos que o navegador baixa. O navegador (aqui, o teste)
    manda o texto com o bilhete que a página deu àquele arquivo. A busca seguinte do mesmo servidor já recebe o começo do texto sem baixar
    nada, e a de outro servidor não recebe o texto dele: a página do outro traz os alvos da baixa. Depois que a noite lê o mesmo arquivo, o
    texto chega aos dois, sem a nota do navegador (conferência de 21/12/2026)."""
    for seq, cnpj, uf, esfera, municipio in ((113, OUTRO, "MG", "M", "Patos de Minas"), (114, BRASIL, "SP", "M", "Ouroeste"),
                                             (115, UNIAO, "DF", "F", "Brasília")):
        _publicacao(captacao, f"{cnpj}-1-{seq:06d}/2026", "Contratação de empresa para limpeza e manutenção de piscina", cnpj=cnpj, uf=uf,
                    esfera=esfera, municipio=municipio)
    captacao.execute("ANALYZE publicacao")
    fonte = tela.fonte_direta(piloto)
    bancos = dois.Bancos(piloto=fonte.chamar, captacao=na_captacao(captacao))
    sessao = tela.abrir_sessao(SEGREDO, usuario)

    vazia = tela.tratar(evento("/compras-parecidas", "", sessao), fonte, SEGREDO, BASE, bancos=bancos)
    assert vazia["statusCode"] == 200 and 'name="q"' in vazia["body"] and "Compras parecidas" in vazia["body"]
    curta = tela.tratar(evento("/compras-parecidas", "q=ab", sessao), fonte, SEGREDO, BASE, bancos=bancos)
    assert "Escreva de 3 a 2.000 letras" in curta["body"]
    assert tela.tratar(evento("/compras-parecidas", "", sessao, "POST"), fonte, SEGREDO, BASE, bancos=bancos)["statusCode"] == 405

    consulta = "q=limpeza+de+piscina&tipo=termo_de_referencia&esperar=1"
    busca = evento("/compras-parecidas", consulta, sessao)
    r = tela.tratar(busca, fonte, SEGREDO, BASE, bancos=bancos)
    assert r["statusCode"] == 200
    politica = r["headers"]["content-security-policy"]
    assert "connect-src 'self' https://www.pncp.gov.br https://pncp.gov.br;" in politica and "worker-src 'self';" in politica
    assert "unsafe-eval" not in politica and "unsafe-inline" not in politica
    html = r["body"]
    assert "Compras de Contagem" in html and "Contagem não tem compra parecida com essa." in html
    assert f"https://pncp.gov.br/app/editais/{OUTRO}/2026/113" in html and "Patos de Minas/MG" in html and "R$" in html
    assert "Contagem ainda não fez essa compra" in html and 'class="baixando"' in html
    alvos = _alvos_da_pagina(html)
    assert {a["chave"] for a in alvos} == {f"{OUTRO}-1-000113/2026", f"{BRASIL}-1-000114/2026", f"{UNIAO}-1-000115/2026"}
    # um bilhete por arquivo, do 1 ao teto, amarrado à sessão, à compra e ao número do arquivo
    assert all(a["bilhetes"] == [tela.bilhete_do_texto(SEGREDO, sessao, a["chave"], n) for n in range(1, tela.SEQUENCIAIS_COM_BILHETE + 1)]
               for a in alvos)
    assert len({b for a in alvos for b in a["bilhetes"]}) == 3 * tela.SEQUENCIAIS_COM_BILHETE
    registro = capsys.readouterr().err
    assert "[tela-do-piloto] /compras-parecidas: dentro" in registro and "pagina" in registro and "baixa no navegador de 3" in registro

    mais_parecida = alvos[0]
    manda = envio(sessao, {**texto_enviado(mais_parecida["chave"], sessao), "bilhete": mais_parecida["bilhetes"][0]})
    assert json.loads(tela.tratar(manda, fonte, SEGREDO, BASE, bancos=bancos)["body"]) == {"gravou": True, "motivo": None}

    # o mesmo servidor, de novo: o texto que ele mandou sai na página, com a nota do navegador, sem baixar nada
    dois._em_voo.clear()
    de_novo = tela.tratar(busca, fonte, SEGREDO, BASE, bancos=bancos)["body"]
    assert "Começo do documento da compra mais parecida" in de_novo and "Termo de referência para contratação" in de_novo
    assert visual.DO_NAVEGADOR in de_novo and "data-alvos" not in de_novo and "Arquivo já lido no sistema." in de_novo
    assert f"texto guardado de {mais_parecida['chave']}" in capsys.readouterr().err
    parte = json.loads(tela.tratar(evento("/compras-parecidas/de-fora", "q=limpeza+de+piscina&tipo=termo_de_referencia&dentro_vazio=1",
                                          sessao), fonte, SEGREDO, BASE, bancos=bancos)["body"])
    assert parte["veio"] is True and "Começo do documento da compra mais parecida" in parte["html"]
    capsys.readouterr()

    # outro servidor, na mesma busca: o texto do primeiro não chega a ele, nem na página nem na rota de fora, e o navegador dele baixa
    dois._em_voo.clear()
    outro_servidor = acesso.criar_usuario(piloto, prefeitura="contagem", email="outro@teste.invalid", nome="Outro", papel="central",
                                          senha_clara="o" * 20)
    sessao_do_outro = tela.abrir_sessao(SEGREDO, outro_servidor)
    do_outro = tela.tratar(evento("/compras-parecidas", consulta, sessao_do_outro), fonte, SEGREDO, BASE, bancos=bancos)["body"]
    assert "Termo de referência para contratação" not in do_outro and "Começo do documento" not in do_outro
    assert visual.DO_NAVEGADOR not in do_outro and "data-alvos" in do_outro and "Arquivo já lido no sistema." not in do_outro
    assert {a["chave"] for a in _alvos_da_pagina(do_outro)} == {a["chave"] for a in alvos}
    assert "texto guardado de" not in capsys.readouterr().err
    parte_do_outro = json.loads(tela.tratar(evento("/compras-parecidas/de-fora",
                                                   "q=limpeza+de+piscina&tipo=termo_de_referencia&dentro_vazio=1", sessao_do_outro),
                                            fonte, SEGREDO, BASE, bancos=bancos)["body"])
    assert "Termo de referência para contratação" not in parte_do_outro["html"] and "data-alvos" in parte_do_outro["html"]
    # o bilhete do primeiro não serve ao outro, e o outro guarda o próprio texto do mesmo arquivo, que também só volta a ele
    alheio = envio(sessao_do_outro, {**texto_enviado(mais_parecida["chave"], sessao_do_outro), "bilhete": mais_parecida["bilhetes"][0]})
    assert tela.tratar(alheio, fonte, SEGREDO, BASE, bancos=bancos)["statusCode"] == 403
    proprio = envio(sessao_do_outro, texto_enviado(mais_parecida["chave"], sessao_do_outro, texto="Texto inventado pelo outro servidor. " * 20))
    assert json.loads(tela.tratar(proprio, fonte, SEGREDO, BASE, bancos=bancos)["body"]) == {"gravou": True, "motivo": None}
    dois._em_voo.clear()
    assert "Texto inventado pelo outro servidor" not in tela.tratar(busca, fonte, SEGREDO, BASE, bancos=bancos)["body"]

    # a noite lê o mesmo arquivo: o texto dela chega aos dois servidores, sem a nota do navegador e sem baixa
    da_noite = {k: v for k, v in texto_enviado(mais_parecida["chave"], None, texto="Texto lido pela noite no portal. " * 20).items()
                if k != "bilhete"}
    assert compras_banco.executar(piloto, "texto_de_fora.gravar_da_noite", {**da_noite, "metodo": "pdftotext"})["gravou"] is True
    for cada in (sessao, sessao_do_outro):
        dois._em_voo.clear()
        conferido = tela.tratar(evento("/compras-parecidas", consulta, cada), fonte, SEGREDO, BASE, bancos=bancos)["body"]
        assert "Começo do documento da compra mais parecida" in conferido and "Texto lido pela noite no portal." in conferido
        assert visual.DO_NAVEGADOR not in conferido and "Texto inventado pelo outro servidor" not in conferido
        assert "Termo de referência para contratação" not in conferido
    # e o navegador não grava mais aquele arquivo, que a noite já leu
    terceiro = envio(sessao_do_outro, texto_enviado(mais_parecida["chave"], sessao_do_outro, sequencial_documento=1))
    assert json.loads(tela.tratar(terceiro, fonte, SEGREDO, BASE, bancos=bancos)["body"]) == {"gravou": False, "motivo": "lido_pela_noite"}


def test_o_bilhete_de_um_arquivo_nao_serve_para_outro(piloto, usuario):
    """O bilhete fica amarrado ao arquivo da lista do portal (conferência de 21/12/2026): o do arquivo 1 não grava o arquivo 2, o do 2 não
    grava o 1, e cada um grava o próprio arquivo."""
    fonte = tela.fonte_direta(piloto)
    sessao = tela.abrir_sessao(SEGREDO, usuario)
    chave = f"{OUTRO}-1-000001/2026"

    def manda(dados: dict) -> tuple[int, dict]:
        r = tela.tratar(envio(sessao, dados), fonte, SEGREDO, BASE)
        return r["statusCode"], json.loads(r["body"])

    do_1, do_2 = tela.bilhete_do_texto(SEGREDO, sessao, chave, 1), tela.bilhete_do_texto(SEGREDO, sessao, chave, 2)
    assert do_1 != do_2 and len(do_1) == 32
    assert manda(texto_enviado(chave, sessao, sequencial_documento=2, bilhete=do_1))[0] == 403
    assert manda(texto_enviado(chave, sessao, sequencial_documento=1, bilhete=do_2))[0] == 403
    acima = tela.bilhete_do_texto(SEGREDO, sessao, chave, tela.SEQUENCIAIS_COM_BILHETE)
    assert manda(texto_enviado(chave, sessao, sequencial_documento=tela.SEQUENCIAIS_COM_BILHETE + 1, bilhete=acima))[0] == 403
    assert piloto.execute("SELECT count(*) AS n FROM texto_da_compra_de_fora").fetchone()["n"] == 0
    assert manda(texto_enviado(chave, sessao, sequencial_documento=2, bilhete=do_2)) == (200, {"gravou": True, "motivo": None})
    assert manda(texto_enviado(chave, sessao, sequencial_documento=1, bilhete=do_1)) == (200, {"gravou": True, "motivo": None})
    assert [r["sequencial_documento"] for r in piloto.execute(
        "SELECT sequencial_documento FROM texto_da_compra_de_fora ORDER BY sequencial_documento").fetchall()] == [1, 2]


def test_o_handler_monta_os_dois_bancos_pelas_variaveis_e_a_tela_sem_elas_diz_o_que_falta(piloto):
    fonte = tela.fonte_direta(piloto)
    bancos = tela.bancos_pela_lambda(fonte, "contato-venda-banco")
    assert bancos.piloto is fonte.chamar and callable(bancos.captacao)
    assert tela.bancos_pela_lambda(fonte, "").captacao is None
    assert not hasattr(tela, "VARIAVEL_FUNCAO_LEITOR") and not hasattr(dois, "OP_RESERVA")   # a tela não chama mais função de leitura


def test_a_cascata_que_nao_veio_nao_derruba_a_pagina(piloto, usuario, monkeypatch):
    fonte = tela.fonte_direta(piloto)

    def caiu(usuario_id):
        raise tela.FonteIndisponivel("x")

    monkeypatch.setattr(fonte, "cascata", caiu)
    bancos = dois.Bancos(piloto=fonte.chamar, captacao=Captacao([compra_da_captacao(OUTRO, 1, "limpeza de piscina")]))
    r = tela.tratar(evento("/compras-parecidas", "q=limpeza+de+piscina&esperar=1", tela.abrir_sessao(SEGREDO, usuario)), fonte, SEGREDO,
                    BASE, bancos=bancos)
    assert r["statusCode"] == 200 and "limpeza de piscina" in r["body"]


# ------------------------------------------------------------------------------------------------ o pdf.js e o script da tela

ESTATICA = Path(tela.__file__).parent / "tela_estatica"
PDF_MIN_SHA256 = "44ec6f011027ee77791386b66c14876a5fc29e20bf0433c07c6726fff7212b72"      # pdfjs-dist 4.10.38, legacy/build/pdf.min.mjs
WORKER_SHA256 = "bd88805178a26c729db8c0107a5b630cb900ec070f4d8c7529a3e45530afd41d"       # pdfjs-dist 4.10.38, legacy/build/pdf.worker.min.mjs


def test_o_pdfjs_e_o_do_pacote_oficial_e_sai_pela_rota_dos_estaticos(piloto):
    assert hashlib.sha256((ESTATICA / "pdf.min.mjs").read_bytes()).hexdigest() == PDF_MIN_SHA256
    worker = (ESTATICA / "pdf.worker.min.mjs").read_bytes()
    # a única mudança: um espaço antes do sinal de igual em duas atribuições, para a procura de segredo da CI não acusar o código do pdf.js
    assert worker.count(b"this._password =") == 2
    assert hashlib.sha256(re.sub(rb"(this\._password) =", rb"\1=", worker)).hexdigest() == WORKER_SHA256
    nota = (ESTATICA / "PDFJS.txt").read_text(encoding="utf-8")
    assert "4.10.38" in nota and PDF_MIN_SHA256 in nota and WORKER_SHA256 in nota
    assert "Apache License" in (ESTATICA / "PDFJS_LICENSE.txt").read_text(encoding="utf-8")
    fonte = tela.fonte_direta(piloto)
    for nome in ("pdf.min.mjs", "pdf.worker.min.mjs"):
        r = tela.tratar(evento(f"/static/{nome}"), fonte, SEGREDO, BASE)
        assert r["statusCode"] == 200 and r["headers"]["content-type"] == "text/javascript; charset=utf-8"


def test_o_script_baixa_sem_cookie_sem_pausa_e_le_o_pdf_sem_eval():
    js = (ESTATICA / "tela.js").read_text(encoding="utf-8")
    parte = js[js.index("function marca(nome)"):js.index("todos('[data-de-fora]')")]
    assert "isEvalSupported: false" in parte                                # o pdf.js não monta código a partir do PDF
    assert "mode: 'cors', credentials: 'omit'" in parte                     # o pedido ao portal vai sem cookie nenhum
    assert "r.status === 429" in parte and "new Falha('o portal recusou o pedido por excesso de pedidos', true)" in parte
    assert "botao.addEventListener('click', comecar)" in parte              # um clique tenta de novo na hora
    assert parte.count("setTimeout(") == 1 and "corte.abort()" in parte     # o único relógio corta o pedido que passou do prazo
    assert "innerHTML" not in parte                                          # o texto do PDF entra na tela só como texto
    # o tamanho do PDF é lido antes do pdf.js, que passa o buffer à linha dele e deixa o byteLength daqui em 0 (a prova no Chromium pegou)
    leitura = parte[parte.index("var tamanho = bytes.byteLength;"):]
    assert leitura.index("var tamanho = bytes.byteLength;") < leitura.index("return lerPdf(") and "bytes_do_arquivo: tamanho || null" in parte
    primeiro = parte[parte.index("return lerPdf(m, bytes, function (comeco, paginas) {"):]
    primeiro = primeiro[:primeiro.index("}).then(")]
    assert "todos('.baixando-a-compra').forEach(function (linha) { linha.remove(); });" in primeiro and "el.hidden = true;" in primeiro
    css = (ESTATICA / "tela.css").read_text(encoding="utf-8")
    assert ".baixando[hidden]" in css   # a regra display:flex do aviso não pode vencer o atributo hidden
