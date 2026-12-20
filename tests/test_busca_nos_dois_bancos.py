"""A busca de compra parecida nos dois bancos (contato/busca_nos_dois_bancos.py), a baixa na hora (contato/baixa_na_hora.py), a fila da
noite (contato/fila_da_noite.py, migração 0036 do piloto) e as rotas da tela (contato/tela_do_piloto.py), item 0.1.13 de 20/12/2026.

Nenhum teste chama o portal ou a AWS. A captação é o banco de teste, pela operação compras_parecidas.buscar da função contato-venda-banco
(ou uma função falsa, quando o teste segura ou derruba a consulta), o portal é o gravado de tests/test_busca_fora_de_contagem.py e o disparo
da baixa é uma lista.

Cobre: as duas consultas saem juntas, a de fora lenta não segura a página e a rota da parte de fora reaproveita a consulta em voo, a de fora
tem teto próprio, uma caída não derruba a outra (a tela mostra o que veio e diz o que faltou), o aviso da baixa com o motivo, o contrato do
Tribunal de Contas de Minas sem baixa, a fila da noite só com os dois bancos vazios, o contrato da captação, as regras do portal na baixa
(host com www, 3 s entre pedidos, parada no 429, teto de tempo, trava própria, certificado conferido) e a baixa de ponta a ponta até o
texto chegar à tela."""
from __future__ import annotations

import inspect
import json
import threading
import time
import urllib.error
from pathlib import Path

import pytest

from contato import acesso_do_piloto as acesso
from contato import baixa_na_hora, db, nuvem
from contato import busca_fora_de_contagem as busca_fora
from contato import busca_nos_dois_bancos as dois
from contato import documentos_da_compra_leitor as leitor
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.lambdas import EventoInvalido, banco, compras_banco
from contato.lambdas import compras_leitor as lambda_leitor
from tests.test_busca_fora_de_contagem import BRASIL, CONTAGEM_LISTADA, OUTRO, UNIAO, Portal, contagem_com_cafe, lista_de, texto_tr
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
    """A função do banco do piloto, nas três operações que a busca chama."""

    def __init__(self, dentro=None, *, lidas=(), erro_dentro=None, erro_estado=None, segura=None, reserva=None):
        self.dentro, self.lidas, self.erro_dentro, self.erro_estado, self.segura = dentro, set(lidas), erro_dentro, erro_estado, segura
        self.reserva = reserva   # None: reserva todas as chaves pedidas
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
            return {"trecho": None, "compras": {c["chave"]: {"de_contagem": c["cnpj"] == CONTAGEM_LISTADA, "guardada": c["chave"] in self.lidas,
                                                             "tem_arquivo_lido": c["chave"] in self.lidas, "tipos_seguros": []}
                                                for c in argumentos["compras"]}}
        if op == dois.OP_FILA:
            return {"id": 1, "vezes": 1, "nova": True}
        if op == dois.OP_RESERVA:
            return self.reserva or {"reservadas": list(argumentos["chaves"]), "outras": {}, "pausa": None}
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

    r = dois.buscar(dois.Bancos(piloto, captacao, None), usuario_id=1, tipo=TR, objeto="café torrado")
    assert r["dentro"]["veio"] and r["fora"]["veio"]
    assert set(r["tempos_ms"]) == {"dentro", "fora", "pagina"}


def test_a_de_fora_lenta_nao_segura_a_pagina_e_a_rota_de_fora_reaproveita_a_consulta():
    solta = threading.Event()
    fora = Captacao([compra_da_captacao(OUTRO, 1, "café torrado e moído")], segura=solta)
    disparos: list[dict] = []
    bancos = dois.Bancos(Piloto(dentro_com_cafe(), lidas={f"{OUTRO}-1-000001/2026"}), fora, disparos.append)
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
        r = dois.de_fora(dois.Bancos(Piloto(), fora, None), usuario_id=1, tipo=TR, objeto="café torrado", dentro_vazio=True)
        assert time.perf_counter() - inicio < 2.0
    finally:
        solta.set()
    assert not r["fora"]["veio"] and not r["fora"]["vindo"] and "ainda não respondeu" in r["fora"]["motivo"]
    assert not r["fila_da_noite"]   # sem a resposta de fora, nada vai à fila
    assert "As compras de outras cidades não vieram" in visual.bloco_de_fora(BASE, TR, r)


def test_a_captacao_caida_nao_derruba_contagem_e_o_erro_nao_vaza_na_tela():
    caida = Captacao(erro=tela.FonteIndisponivel("compras_parecidas.buscar recusado: EventoInvalido: a consulta passou de 8 s"))
    bancos = dois.Bancos(Piloto(dentro_com_cafe()), caida, None)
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
    disparos: list[dict] = []
    fora = Captacao([compra_da_captacao(OUTRO, 1, "limpeza de piscina")])
    r = dois.buscar(dois.Bancos(Piloto(erro_dentro=erro, erro_estado=erro), fora, disparos.append), usuario_id=1, tipo=TR,
                    objeto="limpeza de piscina", esperar_de_fora=True)
    assert not r["dentro"]["veio"] and r["fora"]["veio"] and r["baixando"] is None and not r["fila_da_noite"]
    assert "não disse quais já têm arquivo lido" in r["sem_estado"] and disparos == []
    html = pagina(r)
    assert "As compras de Contagem não vieram" in html and "limpeza de piscina" in html and "não disse quais já têm arquivo lido" in html


def test_sem_a_funcao_da_captacao_configurada_a_tela_diz_isso():
    r = dois.buscar(dois.Bancos(Piloto(dentro_com_cafe()), None, None), usuario_id=1, tipo=TR, objeto="café torrado")
    assert r["dentro"]["veio"] and not r["fora"]["veio"] and "não tem a função do banco da captação" in r["fora"]["motivo"]


# ------------------------------------------------------------------------------------------------ a baixa na hora e o aviso

def test_a_mais_parecida_sem_arquivo_dispara_a_baixa_das_3_e_a_tela_mostra_o_aviso_com_o_motivo():
    compras = [compra_da_captacao(CONTAGEM_LISTADA, 9, "limpeza de piscina", semelhanca=0.99),   # de Contagem: sai da lista de fora
               compra_da_captacao(OUTRO, 1, "limpeza de piscina"), compra_da_captacao(OUTRO, 2, "limpeza de piscina do clube"),
               compra_da_captacao(BRASIL, 3, "limpeza de piscina", grupo="brasil", uf="SP", municipio="Ouroeste"),
               compra_da_captacao(BRASIL, 4, "piscina", grupo="brasil", uf="SP", municipio="Ouroeste")]
    disparos: list[dict] = []
    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio()), Captacao(compras), disparos.append), usuario_id=1, tipo=TR,
                    objeto="limpeza de piscina", esperar_de_fora=True)
    chaves = [f"{OUTRO}-1-000001/2026", f"{OUTRO}-1-000002/2026", f"{BRASIL}-1-000003/2026"]
    assert [c["chave"] for c in r["fora"]["dados"]["compras"]] == chaves + [f"{BRASIL}-1-000004/2026"]
    assert r["baixando"]["disparou"] and r["baixando"]["chaves"] == chaves and not r["fila_da_noite"]
    assert r["baixando"]["aviso"].startswith("Contagem ainda não fez essa compra, e o sistema está baixando do portal federal o termo de "
                                             "referência das 3 compras mais parecidas de outras cidades")
    (evento,) = disparos
    assert evento["op"] == baixa_na_hora.OP and evento["tipo"] == TR
    assert [c["chave_origem"] for c in evento["compras"]] == chaves
    assert baixa_na_hora.validar({k: v for k, v in evento.items() if k != "op"}) == (TR, evento["compras"])   # o evento que a baixa aceita
    html = pagina(r)
    assert 'role="status"' in html and "data-texto=" in html and 'data-teto="60"' in html and "Contagem ainda não fez essa compra" in html
    assert html.count("Baixando o arquivo do portal federal agora.") == 3
    assert "/compras-parecidas/texto?tipo=termo_de_referencia&amp;chaves=" in html


def test_com_contagem_achando_o_aviso_diz_que_a_mais_parecida_de_fora_ainda_nao_tem_arquivo():
    r = dois.buscar(dois.Bancos(Piloto(dentro_com_cafe()), Captacao([compra_da_captacao(OUTRO, 1, "café")]), lambda e: None),
                    usuario_id=1, tipo="estudo_tecnico", objeto="café torrado", esperar_de_fora=True)
    assert r["baixando"]["aviso"].startswith("O sistema está baixando do portal federal o estudo técnico preliminar da compra mais parecida")
    assert "porque a mais parecida ainda não tem o arquivo lido no sistema" in r["baixando"]["aviso"]


def test_a_mais_parecida_com_arquivo_lido_nao_dispara_nada():
    disparos: list[dict] = []
    compras = [compra_da_captacao(OUTRO, 1, "piscina"), compra_da_captacao(OUTRO, 2, "piscina")]
    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio(), lidas={f"{OUTRO}-1-000001/2026"}), Captacao(compras), disparos.append),
                    usuario_id=1, tipo=TR, objeto="limpeza de piscina", esperar_de_fora=True)
    assert r["baixando"] is None and disparos == [] and r["fora"]["dados"]["compras"][0]["arquivo_lido"] is True
    assert "Arquivo já lido no sistema." in pagina(r)


def test_contrato_do_tribunal_de_contas_de_minas_diz_que_nao_tem_arquivo_e_fica_fora_da_baixa():
    disparos: list[dict] = []
    compras = [compra_da_captacao("", 1, "limpeza de piscina", tce=True, semelhanca=0.95), compra_da_captacao(OUTRO, 2, "limpeza de piscina")]
    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio()), Captacao(compras), disparos.append), usuario_id=1, tipo=TR,
                    objeto="limpeza de piscina", esperar_de_fora=True)
    tce = r["fora"]["dados"]["compras"][0]
    assert tce["sem_arquivo_no_portal"] and tce["link"] is None and tce["para_baixar"] is None
    assert r["baixando"]["chaves"] == [f"{OUTRO}-1-000002/2026"] and len(disparos[0]["compras"]) == 1
    assert visual.SEM_ARQUIVO_NO_PORTAL in pagina(r)

    so_tce = dois.buscar(dois.Bancos(Piloto(dentro_vazio()), Captacao(compras[:1]), disparos.append), usuario_id=1, tipo=TR,
                         objeto="piscina do clube", esperar_de_fora=True)
    html = pagina(so_tce)
    assert so_tce["baixando"] is None and len(disparos) == 1 and visual.SEM_ARQUIVO_NO_PORTAL in html and 'class="baixando"' not in html
    assert not so_tce["fila_da_noite"]   # há compra parecida (sem arquivo), então o pedido não é da fila da noite


def test_a_baixa_que_nao_saiu_vira_aviso_na_tela_e_a_lista_continua():
    def caiu(evento):
        raise nuvem.NuvemErro("disparo de carga-mapa-compras-leitor falhou")

    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio()), Captacao([compra_da_captacao(OUTRO, 1, "piscina")]), caiu), usuario_id=1,
                    tipo=TR, objeto="limpeza de piscina", esperar_de_fora=True)
    assert r["baixando"]["disparou"] is False and "NuvemErro" in r["baixando"]["motivo"]
    html = pagina(r)
    assert "não pôde ser baixado agora" in html and "Baixando o arquivo" not in html and "piscina" in html


# ------------------------------------------------------------------------------------------------ a fila da noite

def test_a_fila_da_noite_recebe_so_o_pedido_que_nenhum_dos_dois_bancos_achou():
    vazio = Piloto(dentro_vazio())
    r = dois.buscar(dois.Bancos(vazio, Captacao([]), None), usuario_id=7, tipo=TR, objeto="cadeira de balanço", esperar_de_fora=True)
    assert r["fila_da_noite"] and (dois.OP_FILA, {"usuario_id": 7, "tipo": TR, "objeto": "cadeira de balanço"}) in vazio.chamadas
    assert "fila da noite" in pagina(r)

    achou_dentro = Piloto(dentro_com_cafe())
    assert not dois.buscar(dois.Bancos(achou_dentro, Captacao([]), None), usuario_id=7, tipo=TR, objeto="café",
                           esperar_de_fora=True)["fila_da_noite"]
    assert dois.OP_FILA not in achou_dentro.ops()

    caiu_dentro = Piloto(erro_dentro=tela.FonteIndisponivel("x"))
    assert not dois.buscar(dois.Bancos(caiu_dentro, Captacao([]), None), usuario_id=7, tipo=TR, objeto="mesa",
                           esperar_de_fora=True)["fila_da_noite"]
    assert dois.OP_FILA not in caiu_dentro.ops()


def test_a_fila_da_noite_espera_a_de_fora_quando_ela_chega_depois():
    solta = threading.Event()
    vazio = Piloto(dentro_vazio())
    bancos = dois.Bancos(vazio, Captacao([], segura=solta), None)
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

def test_o_contrato_da_captacao_no_banco_de_teste_vira_a_compra_que_o_piloto_grava(captacao, piloto):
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
    assert dois.compra_para_baixar(por_chave["TCE-1"], TR) is None and dois.compra_para_baixar(compra, "contrato") is None
    gravada = compras_banco.executar(piloto, "compra_de_fora.gravar", {"compra": dois.compra_para_baixar(compra, TR)})
    assert gravada == {"chave_compra": f"{OUTRO}-1-000113/2026", "gravada": True, "origem": "busca_fora"}


# ------------------------------------------------------------------------------------------------ as regras do portal na baixa

def baixa(portal: Portal, esperas: list, limites: list | None = None):
    def buscar(url, maximo, limite_s):
        if limites is not None:
            limites.append(limite_s)
        return portal(url, maximo)
    return {"dormir": esperas.append, "relogio": lambda: 0.0, "buscar": buscar, "ler_texto": lambda corpo: corpo.decode()}


def prepara_arquivo(portal: Portal, chave: str, assunto: str):
    portal.arquivos[chave] = lista_de(4, "Termo de Referência")
    portal.corpos[f"{chave}#1"] = texto_tr(assunto).encode()


def compra_de_fora(cnpj: str, seq: int, **extra) -> dict:
    return dois.compra_para_baixar(dois.compras_na_captacao(lambda op, a: {"compras": [compra_da_captacao(cnpj, seq, "limpeza de piscina",
                                                                                                            **extra)]}, "x")["compras"][0], TR)


def test_so_o_portal_com_www_por_https_e_o_limite_do_pedido_vem_do_teto():
    chamadas: list = []
    baixar = baixa_na_hora.baixar_com_teto(baixa_na_hora.Teto(60, lambda: 0.0), lambda url, maximo, limite_s: chamadas.append(limite_s) or (200, b"", False))
    for ruim in ("https://pncp.gov.br/api/pncp/v1/orgaos/1/compras/2026/1/arquivos", "http://www.pncp.gov.br/api/x",
                 "https://www.pncp.gov.br.outro.com/api/x", "https://outro.com/?u=https://www.pncp.gov.br/"):
        with pytest.raises(ValueError):
            baixar(ruim, 10)
    assert chamadas == []
    baixar("https://www.pncp.gov.br/api/pncp/v1/orgaos/1/compras/2026/1/arquivos", 10)
    assert chamadas == [leitor.LIMITE_DO_PEDIDO_S]
    agora = [0.0]
    curto = baixa_na_hora.baixar_com_teto(baixa_na_hora.Teto(60, lambda: agora[0]), lambda url, maximo, limite_s: chamadas.append(limite_s) or (200, b"", False))
    agora[0] = 48.0
    curto("https://www.pncp.gov.br/api/x", 10)
    assert chamadas[-1] == pytest.approx(12.0)   # o pedido nunca passa do que falta do teto
    agora[0] = 59.5
    with pytest.raises(baixa_na_hora.TetoEstourado):
        curto("https://www.pncp.gov.br/api/x", 10)


def test_a_baixa_espera_3_s_entre_pedidos_le_um_arquivo_por_compra_e_grava_o_texto(piloto):
    portal, esperas, limites = Portal(), [], []
    compras = [compra_de_fora(OUTRO, 1), compra_de_fora(BRASIL, 2, uf="SP", grupo="brasil", municipio="Ouroeste"),
               compra_de_fora(UNIAO, 3, esfera="F", uf="DF", grupo="federal", municipio="Brasília")]
    for c in compras:
        prepara_arquivo(portal, c["chave_origem"], "limpeza de piscina")
        portal.arquivos[c["chave_origem"]] += lista_de(2, "Edital", 2)   # o segundo arquivo não é lido na hora
    r = baixa_na_hora.rodar({"tipo": TR, "compras": compras}, no_piloto(piloto), dono="teste", **baixa(portal, esperas, limites))
    assert r["parou"] is None and [b["chave_compra"] for b in r["baixadas"]] == [c["chave_origem"] for c in compras]
    assert all(b["serviu"] for b in r["baixadas"]) and r["pedidos_ao_portal"] == 6   # a lista e um arquivo de cada compra
    assert all(u.startswith("https://www.pncp.gov.br/") for u in portal.pedidos)
    assert esperas == [leitor.ESPERA_ENTRE_PEDIDOS_S] * 5   # um pedido por vez, 3 s entre a resposta e o pedido seguinte
    assert limites == [leitor.LIMITE_DO_PEDIDO_S] * 6
    assert not any(u.endswith("/arquivos/2") for u in portal.pedidos)
    de_novo = baixa_na_hora.rodar({"tipo": TR, "compras": compras}, no_piloto(piloto), dono="teste-2", **baixa(portal, [], []))
    assert de_novo["ja_tinha"] == [c["chave_origem"] for c in compras] and de_novo["pedidos_ao_portal"] == 0


def test_a_baixa_para_no_primeiro_429_sem_pedir_de_novo_e_solta_a_trava(piloto):
    portal, esperas = Portal(), []
    compras = [compra_de_fora(OUTRO, 1), compra_de_fora(OUTRO, 2)]
    for c in compras:
        prepara_arquivo(portal, c["chave_origem"], "limpeza de piscina")
    portal.falhas = [429]
    r = baixa_na_hora.rodar({"tipo": TR, "compras": compras}, no_piloto(piloto), dono="teste", **baixa(portal, esperas))
    assert "HTTP 429" in r["parou"] and r["baixadas"] == [] and r["pedidos_ao_portal"] == 1 and len(portal.pedidos) == 1
    assert piloto.execute("SELECT count(*) AS n FROM compra_publicada_do_orgao WHERE origem = 'busca_fora'").fetchone()["n"] == 0
    assert compras_banco.executar(piloto, "trava_do_leitor.pegar", {"nome": "leitor", "dono": "outro", "segundos": 60})["pegou"]


def test_a_compra_seguinte_nao_comeca_sem_margem_no_teto(piloto):
    portal = Portal()
    agora = [0.0]
    compras = [compra_de_fora(OUTRO, 1)]
    prepara_arquivo(portal, compras[0]["chave_origem"], "piscina")
    teto = baixa_na_hora.Teto(baixa_na_hora.TETO_S, lambda: agora[0])
    agora[0] = baixa_na_hora.TETO_S - baixa_na_hora.MARGEM_DA_COMPRA_S + 1
    ctx = busca_fora.Contexto(banco=no_piloto(piloto), baixar=baixa_na_hora.baixar_com_teto(teto, lambda u, m, limite_s: portal(u, m)),
                              ritmo=leitor.Ritmo(lambda s: None, lambda: agora[0]), ler_texto=lambda b: b.decode())
    r = baixa_na_hora.baixar(ctx, tipo=TR, compras=compras, teto=teto)
    assert "teto" in r["parou"] and r["baixadas"] == [] and portal.pedidos == []


def test_a_segunda_baixa_espera_a_trava_e_desiste_depois_de_30_s():
    pedidos: list[tuple[str, dict]] = []
    livre_na = [3]

    def pedir(op, argumentos):
        pedidos.append((op, argumentos))
        if op == "trava_do_leitor.pegar":
            livre_na[0] -= 1
            return {"pegou": livre_na[0] <= 0, "dono": "outra"}
        if op == "compra_de_fora.guardadas":
            return {"guardadas": {c: {} for c in argumentos["chaves"]}}
        if op == "baixa_na_hora.pausa":
            return {"pausa": None}
        return {"soltou": True}

    esperas: list[float] = []
    compras = [compra_de_fora(OUTRO, 1)]
    r = baixa_na_hora.rodar({"tipo": TR, "compras": compras}, pedir, dono="d", dormir=esperas.append, relogio=lambda: 0.0,
                            buscar=lambda *a, **k: pytest.fail("a compra guardada não vai ao portal"))
    assert esperas == [baixa_na_hora.INTERVALO_DA_TRAVA_S] * 2 and r["ja_tinha"] == [compras[0]["chave_origem"]]
    assert {a["nome"] for op, a in pedidos if op.startswith("trava_do_leitor")} == {"leitor"} and pedidos[-1][0] == "trava_do_leitor.soltar"
    assert all(a["dono"].startswith(baixa_na_hora.DONO_DA_BAIXA) for op, a in pedidos if op.startswith("trava_do_leitor"))

    relogio = iter(range(0, 1000, 10))
    livre_na[0] = 10**6
    pedidos.clear()
    nunca = baixa_na_hora.rodar({"tipo": TR, "compras": compras}, pedir, dono="d", dormir=lambda s: None, relogio=lambda: next(relogio),
                                buscar=lambda *a, **k: pytest.fail("sem a trava nada vai ao portal"))
    assert "segurou a trava" in nunca["parou"] and nunca["pedidos_ao_portal"] == 0
    assert all(op == "trava_do_leitor.pegar" for op, _ in pedidos[:-1])
    assert pedidos[-1][0] == "baixa_na_hora.registrar" and pedidos[-1][1]["resultados"][0]["situacao"] == "nao_tentada"   # a reserva fica livre


@pytest.mark.parametrize("argumentos", [
    {"tipo": TR, "compras": []}, {"tipo": "planilha", "compras": [{"chave_origem": f"{OUTRO}-1-000001/2026"}]},
    {"tipo": TR, "compras": [{"chave_origem": f"{OUTRO}-1-000001/2026"}] * 4}, {"tipo": TR, "compras": [{"chave_origem": "x"}]},
    {"tipo": TR, "compras": [{"chave_origem": f"{OUTRO}-2-000001/2026"}]}, {"tipo": "contrato", "compras": [{"chave_origem": f"{OUTRO}-1-000001/2026"}]},
    {"tipo": TR, "compras": [{"chave_origem": f"{OUTRO}-1-000001/2026"}], "url": "https://outro.com"}])
def test_a_baixa_recusa_evento_fora_do_formato(argumentos):
    with pytest.raises(ValueError):
        baixa_na_hora.validar(argumentos)


def test_a_funcao_dos_leitores_roda_a_baixa_com_a_trava_da_noite_e_nunca_levanta(monkeypatch):
    pedidos: list[tuple[str, dict]] = []

    def pedir(op, argumentos):
        pedidos.append((op, argumentos))
        if op == "trava_do_leitor.pegar":
            return {"pegou": True, "dono": argumentos["dono"]}
        if op == "compra_de_fora.guardadas":
            return {"guardadas": {c: {} for c in argumentos["chaves"]}}
        if op == "baixa_na_hora.pausa":
            return {"pausa": None}
        return {"soltou": True}

    monkeypatch.setattr(lambda_leitor.compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: pedir)
    evento = {"op": baixa_na_hora.OP, "tipo": TR, "compras": [compra_de_fora(OUTRO, 1)]}
    resposta = lambda_leitor.handler(evento)
    assert resposta["ok"] is True and resposta["resultado"]["ja_tinha"] == [f"{OUTRO}-1-000001/2026"]
    assert {a["nome"] for op, a in pedidos if op.startswith("trava_do_leitor")} == {baixa_na_hora.NOME_DA_TRAVA}
    assert baixa_na_hora.NOME_DA_TRAVA == lambda_leitor.NOME_DA_TRAVA   # uma invocação por vez fala com o portal, contando a noite
    assert lambda_leitor.handler({"op": baixa_na_hora.OP, "tipo": TR, "compras": []})["ok"] is False   # recusa sem levantar

    def quebra(*a, **k):
        raise leitor.FonteRecusou("o portal respondeu HTTP 429")

    monkeypatch.setattr(baixa_na_hora, "rodar", quebra)
    resposta = lambda_leitor.handler(evento)
    assert resposta["ok"] is False and "429" in resposta["erro"]   # a AWS não repete a chamada assíncrona que não levantou


def test_nada_desliga_a_conferencia_do_certificado():
    for modulo in (baixa_na_hora, leitor, nuvem, dois, busca_fora, tela):
        codigo = inspect.getsource(modulo)
        for proibido in ("CERT_NONE", "_create_unverified_context", "check_hostname = False", "verify=False"):
            assert proibido not in codigo, (modulo.__name__, proibido)


def test_o_get_do_portal_usa_o_limite_que_a_baixa_passa(monkeypatch):
    usados: list = []

    def abrir(pedido, timeout):
        usados.append((pedido.full_url, timeout))
        raise urllib.error.HTTPError(pedido.full_url, 404, "nao achou", {}, None)

    monkeypatch.setattr(leitor.urllib.request, "urlopen", abrir)
    assert leitor.buscar_do_portal("https://www.pncp.gov.br/api/x", 10, limite_s=7.5) == (404, b"", False)
    assert leitor.buscar_do_portal("https://www.pncp.gov.br/api/x", 10) == (404, b"", False)
    assert [t for _, t in usados] == [7.5, leitor.LIMITE_DO_PEDIDO_S]


# ------------------------------------------------------------------------------------------------ o disparo sem esperar

class _Resposta:
    def __init__(self, status, corpo=b""):
        self.status, self._corpo = status, corpo

    def read(self):
        return self._corpo

    def getheader(self, nome, padrao=None):
        return padrao


class _Conexao:
    def __init__(self, resposta):
        self.resposta, self.pedidos = resposta, []

    def request(self, metodo, caminho, body=None, headers=None):
        self.pedidos.append((metodo, caminho, body, headers))

    def getresponse(self):
        return self.resposta

    def close(self):
        pass


@pytest.fixture
def na_lambda(monkeypatch):
    for nome, valor in (("AWS_LAMBDA_FUNCTION_NAME", "carga-mapa-compras-tela"), ("AWS_ACCESS_KEY_ID", "AKIATESTE"),
                        ("AWS_SECRET_ACCESS_KEY", "segredo-de-teste"), ("AWS_SESSION_TOKEN", "token-de-teste"), ("AWS_REGION", "us-east-1")):
        monkeypatch.setenv(nome, valor)
    monkeypatch.setattr(nuvem, "_leve_desligado", False)


def test_o_disparo_vai_como_event_e_espera_o_202(na_lambda, monkeypatch):
    con = _Conexao(_Resposta(202))
    monkeypatch.setattr(nuvem, "_conexao_viva", lambda host: con)
    monkeypatch.setattr(nuvem, "cliente", lambda *a, **k: pytest.fail("o boto3 não pode ser iniciado"))
    nuvem.disparar("carga-mapa-compras-leitor", {"op": baixa_na_hora.OP})
    metodo, caminho, corpo, cab = con.pedidos[0]
    assert caminho == "/2015-03-31/functions/carga-mapa-compras-leitor/invocations" and cab["x-amz-invocation-type"] == "Event"
    assert json.loads(corpo) == {"op": baixa_na_hora.OP}
    monkeypatch.setattr(nuvem, "_conexao_viva", lambda host: _Conexao(_Resposta(200)))
    with pytest.raises(nuvem.NuvemErro, match="HTTP 200"):
        nuvem.disparar("carga-mapa-compras-leitor", {})


def test_o_disparo_pelo_boto3_tambem_e_event():
    chamadas: list[dict] = []

    class Api:
        def __init__(self, codigo):
            self.codigo = codigo

        def invoke(self, **k):
            chamadas.append(k)
            return {"StatusCode": self.codigo}

    nuvem.disparar("f", {"op": "x"}, api=Api(202))
    assert chamadas[0]["InvocationType"] == "Event" and json.loads(chamadas[0]["Payload"]) == {"op": "x"}
    with pytest.raises(nuvem.NuvemErro, match="StatusCode 200"):
        nuvem.disparar("f", {}, api=Api(200))


# ------------------------------------------------------------------------------------------------ as rotas da tela, de ponta a ponta

def evento(rota: str, consulta: str = "", sessao: str | None = None, metodo: str = "GET") -> dict:
    return {"rawPath": BASE + rota, "rawQueryString": consulta, "requestContext": {"http": {"method": metodo}},
            "cookies": [f"{tela.COOKIE}={sessao}"] if sessao else []}


def test_as_rotas_da_compra_parecida_pedem_login(piloto):
    fonte = tela.fonte_direta(piloto)
    assert tela.tratar(evento("/compras-parecidas", "q=piscina"), fonte, SEGREDO, BASE)["headers"]["location"] == BASE + "/entrar"
    for rota in ("/compras-parecidas/de-fora", "/compras-parecidas/texto"):
        r = tela.tratar(evento(rota, "q=piscina"), fonte, SEGREDO, BASE)
        assert r["statusCode"] == 401 and r["headers"]["content-type"].startswith("application/json")


def test_da_busca_na_tela_ao_texto_baixado_de_ponta_a_ponta(piloto, usuario, captacao, capsys):
    """A pessoa busca, a tela mostra Contagem e as compras de fora, dispara a baixa e mostra o aviso. A baixa roda (aqui, na mão, com o
    portal gravado), e a rota do texto passa a devolver o começo do texto no lugar do aviso. A busca seguinte não baixa de novo."""
    for seq, cnpj, uf, esfera, municipio in ((113, OUTRO, "MG", "M", "Patos de Minas"), (114, BRASIL, "SP", "M", "Ouroeste"),
                                             (115, UNIAO, "DF", "F", "Brasília")):
        _publicacao(captacao, f"{cnpj}-1-{seq:06d}/2026", "Contratação de empresa para limpeza e manutenção de piscina", cnpj=cnpj, uf=uf,
                    esfera=esfera, municipio=municipio)
    captacao.execute("ANALYZE publicacao")
    disparos: list[dict] = []
    fonte = tela.fonte_direta(piloto)
    bancos = dois.Bancos(piloto=fonte.chamar, captacao=na_captacao(captacao), disparar=disparos.append)
    sessao = tela.abrir_sessao(SEGREDO, usuario)

    vazia = tela.tratar(evento("/compras-parecidas", "", sessao), fonte, SEGREDO, BASE, bancos=bancos)
    assert vazia["statusCode"] == 200 and 'name="q"' in vazia["body"] and "Compras parecidas" in vazia["body"]
    curta = tela.tratar(evento("/compras-parecidas", "q=ab", sessao), fonte, SEGREDO, BASE, bancos=bancos)
    assert "Escreva de 3 a 2.000 letras" in curta["body"]
    assert tela.tratar(evento("/compras-parecidas", "", sessao, "POST"), fonte, SEGREDO, BASE, bancos=bancos)["statusCode"] == 405

    r = tela.tratar(evento("/compras-parecidas", "q=limpeza+de+piscina&tipo=termo_de_referencia&esperar=1", sessao), fonte, SEGREDO,
                    BASE, bancos=bancos)
    assert r["statusCode"] == 200
    html = r["body"]
    assert "Compras de Contagem" in html and "Contagem não tem compra parecida com essa." in html
    assert f"https://pncp.gov.br/app/editais/{OUTRO}/2026/113" in html and "Patos de Minas/MG" in html and "R$" in html
    assert "Contagem ainda não fez essa compra" in html and 'class="baixando"' in html
    registro = capsys.readouterr().err
    assert "[tela-do-piloto] /compras-parecidas: dentro" in registro and "pagina" in registro and "baixa de 3 disparada" in registro
    (disparo,) = disparos
    chaves = [c["chave_origem"] for c in disparo["compras"]]

    texto = evento("/compras-parecidas/texto", "tipo=termo_de_referencia&chaves=" + ",".join(chaves), sessao)
    antes = tela.tratar(texto, fonte, SEGREDO, BASE, bancos=bancos)
    assert json.loads(antes["body"]) == {"chegou": False, "html": ""}

    portal, esperas = Portal(), []
    for chave in chaves:
        prepara_arquivo(portal, chave, "limpeza e manutenção de piscina")
    feita = baixa_na_hora.rodar({k: v for k, v in disparo.items() if k != "op"}, fonte.chamar, dono="teste", **baixa(portal, esperas))
    assert feita["parou"] is None and len(feita["baixadas"]) == 3

    depois = json.loads(tela.tratar(texto, fonte, SEGREDO, BASE, bancos=bancos)["body"])
    assert depois["chegou"] is True and "O texto chegou" in depois["html"] and "piscina" in depois["html"]

    dois._em_voo.clear()
    de_novo = dois.buscar(bancos, usuario_id=usuario, tipo=TR, objeto="limpeza de piscina", esperar_de_fora=True)
    assert de_novo["baixando"] is None and all(c["arquivo_lido"] for c in de_novo["fora"]["dados"]["compras"]) and len(disparos) == 1

    parte = json.loads(tela.tratar(evento("/compras-parecidas/de-fora", "q=limpeza+de+piscina&tipo=termo_de_referencia&dentro_vazio=1",
                                          sessao), fonte, SEGREDO, BASE, bancos=bancos)["body"])
    assert parte["veio"] is True and "Arquivo já lido no sistema." in parte["html"]


def test_o_handler_monta_os_dois_bancos_pelas_variaveis_e_a_tela_sem_elas_diz_o_que_falta(piloto, monkeypatch):
    fonte = tela.fonte_direta(piloto)
    disparados: list = []
    monkeypatch.setattr(nuvem, "disparar", lambda funcao, evento, api=None: disparados.append((funcao, evento)))
    bancos = tela.bancos_pela_lambda(fonte, "contato-venda-banco", "carga-mapa-compras-leitor")
    assert bancos.piloto is fonte.chamar and callable(bancos.captacao)
    bancos.disparar({"op": baixa_na_hora.OP})
    assert disparados == [("carga-mapa-compras-leitor", {"op": baixa_na_hora.OP})]
    sem = tela.bancos_pela_lambda(fonte, "", "")
    assert sem.captacao is None and sem.disparar is None


def test_a_cascata_que_nao_veio_nao_derruba_a_pagina(piloto, usuario, monkeypatch):
    fonte = tela.fonte_direta(piloto)

    def caiu(usuario_id):
        raise tela.FonteIndisponivel("x")

    monkeypatch.setattr(fonte, "cascata", caiu)
    bancos = dois.Bancos(piloto=fonte.chamar, captacao=Captacao([compra_da_captacao(OUTRO, 1, "limpeza de piscina")]), disparar=None)
    r = tela.tratar(evento("/compras-parecidas", "q=limpeza+de+piscina&esperar=1", tela.abrir_sessao(SEGREDO, usuario)), fonte, SEGREDO,
                    BASE, bancos=bancos)
    assert r["statusCode"] == 200 and "limpeza de piscina" in r["body"]


# ------------------------------------------------------------------------------------- a trava de disparo da baixa na hora

def tres_de_fora() -> list[dict]:
    return [compra_da_captacao(OUTRO, 1, "limpeza de piscina"), compra_da_captacao(OUTRO, 2, "limpeza de piscina do clube"),
            compra_da_captacao(BRASIL, 3, "limpeza de piscina", grupo="brasil", uf="SP", municipio="Ouroeste")]


def reservar(piloto, *chaves: str) -> dict:
    return compras_banco.executar(piloto, "baixa_na_hora.reservar", {"tipo": TR, "chaves": list(chaves)})


def test_a_mesma_compra_nao_e_reservada_duas_vezes_enquanto_a_baixa_esta_em_curso(piloto):
    um, dois_ = f"{OUTRO}-1-000001/2026", f"{OUTRO}-1-000002/2026"
    assert reservar(piloto, um, dois_)["reservadas"] == [um, dois_]
    de_novo = reservar(piloto, um, dois_)   # a recarga da página, ou outro servidor, logo depois
    assert de_novo["reservadas"] == [] and {k: v["situacao"] for k, v in de_novo["outras"].items()} == {um: "em_curso", dois_: "em_curso"}
    linha = piloto.execute("SELECT EXTRACT(EPOCH FROM nova_tentativa_depois_de - comecou_em) AS s FROM tentativa_de_baixa_na_hora "
                           "WHERE chave_compra = %s", (um,)).fetchone()
    assert round(float(linha["s"])) == 120   # se a invocação morrer, a compra fica livre em 2 minutos
    piloto.execute("UPDATE tentativa_de_baixa_na_hora SET nova_tentativa_depois_de = now() - interval '1 second' WHERE chave_compra = %s", (um,))
    assert reservar(piloto, um, dois_)["reservadas"] == [um]
    with pytest.raises(EventoInvalido):
        compras_banco.executar(piloto, "baixa_na_hora.reservar", {"tipo": TR, "chaves": ["x"]})


def test_a_tela_nao_dispara_de_novo_a_compra_em_curso_e_espera_o_texto_da_baixa_que_ja_saiu():
    chaves = [f"{OUTRO}-1-000001/2026", f"{OUTRO}-1-000002/2026", f"{BRASIL}-1-000003/2026"]
    reserva = {"reservadas": [chaves[2]], "outras": {k: {"situacao": "em_curso", "motivo": None, "depois_de": "20/12 18:10"} for k in chaves[:2]},
               "pausa": None}
    disparos: list[dict] = []
    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio(), reserva=reserva), Captacao(tres_de_fora()), disparos.append), usuario_id=1, tipo=TR,
                    objeto="limpeza de piscina", esperar_de_fora=True)
    (evento,) = disparos
    assert [c["chave_origem"] for c in evento["compras"]] == [chaves[2]]   # só a que a tela reservou vai ao portal
    assert r["baixando"]["disparou"] and r["baixando"]["chaves"] == chaves and r["baixando"]["ja_em_curso"] == chaves[:2]
    assert 'role="status"' in pagina(r)   # o aviso fica, e a tela espera o texto das três

    tudo_em_curso = {"reservadas": [], "outras": {k: {"situacao": "em_curso", "motivo": None, "depois_de": "20/12 18:10"} for k in chaves},
                     "pausa": None}
    disparos.clear()
    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio(), reserva=tudo_em_curso), Captacao(tres_de_fora()), disparos.append), usuario_id=1,
                    tipo=TR, objeto="limpeza de piscina", esperar_de_fora=True)
    assert disparos == [] and r["baixando"]["disparou"] and r["baixando"]["ja_em_curso"] == chaves


def test_a_compra_que_nao_rendeu_texto_nao_volta_ao_portal_ate_o_prazo_e_a_tela_diz_quando(piloto):
    portal = Portal()
    compra = compra_de_fora(OUTRO, 1)
    portal.arquivos[compra["chave_origem"]] = lista_de(4, "Termo de Referência")
    portal.corpos[f"{compra['chave_origem']}#1"] = b""   # o arquivo veio vazio: nenhum texto legível
    assert reservar(piloto, compra["chave_origem"])["reservadas"] == [compra["chave_origem"]]
    r = baixa_na_hora.rodar({"tipo": TR, "compras": [compra]}, no_piloto(piloto), dono="t", **baixa(portal, []))
    assert r["baixadas"] == [{"chave_compra": compra["chave_origem"], "serviu": False}] and len(portal.pedidos) == 2
    linha = piloto.execute("SELECT situacao, motivo, EXTRACT(EPOCH FROM nova_tentativa_depois_de - terminou_em) AS s "
                           "FROM tentativa_de_baixa_na_hora WHERE chave_compra = %s", (compra["chave_origem"],)).fetchone()
    assert linha["situacao"] == "sem_texto" and "texto legível" in linha["motivo"]
    assert round(float(linha["s"])) == 7 * 24 * 3600
    de_novo = reservar(piloto, compra["chave_origem"])
    assert de_novo["reservadas"] == [] and de_novo["outras"][compra["chave_origem"]]["situacao"] == "sem_texto"

    disparos: list[dict] = []
    fonte = tela.fonte_direta(piloto)
    bancos = dois.Bancos(fonte.chamar, Captacao([compra_da_captacao(OUTRO, 1, "limpeza de piscina")]), disparos.append)
    usuario_id = piloto.execute("SELECT id FROM usuario ORDER BY id LIMIT 1").fetchone()
    r = dois.buscar(bancos, usuario_id=usuario_id["id"] if usuario_id else 1, tipo=TR, objeto="limpeza de piscina", esperar_de_fora=True)
    assert disparos == [] and not r["baixando"]["disparou"]   # a recarga não manda o arquivo ilegível de novo ao portal
    assert r["baixando"]["motivo"].startswith("a última tentativa não rendeu texto legível, e a próxima fica para depois de ")
    assert "não rendeu texto legível" in pagina(r)


def test_so_uma_invocacao_fala_com_o_portal_por_vez_contando_a_rodada_da_noite(piloto):
    assert baixa_na_hora.NOME_DA_TRAVA == lambda_leitor.NOME_DA_TRAVA == "leitor"
    # a rodada da noite segura a trava: a baixa espera e desiste sem ir ao portal, e a compra fica livre para a próxima tentativa
    assert compras_banco.executar(piloto, "trava_do_leitor.pegar", {"nome": "leitor", "dono": "rodada-da-noite", "segundos": 600})["pegou"]
    compra = compra_de_fora(OUTRO, 1)
    reservar(piloto, compra["chave_origem"])
    relogio = iter(range(0, 1000, 5))
    r = baixa_na_hora.rodar({"tipo": TR, "compras": [compra]}, no_piloto(piloto), dono="t", dormir=lambda s: None,
                            relogio=lambda: next(relogio), buscar=lambda *a, **k: pytest.fail("com a noite lendo, nada vai ao portal"))
    assert "segurou a trava" in r["parou"] and reservar(piloto, compra["chave_origem"])["reservadas"] == [compra["chave_origem"]]
    compras_banco.executar(piloto, "trava_do_leitor.soltar", {"nome": "leitor", "dono": "rodada-da-noite"})

    # a baixa segura a trava: a rodada da noite espera por ela, e outra rodada é recusada na hora
    respostas = iter([{"pegou": False, "dono": "na_hora:abc"}, {"pegou": False, "dono": "na_hora:abc"}, {"pegou": True, "dono": "noite"}])
    esperas: list[float] = []
    assert lambda_leitor.pegar_a_trava(lambda op, a: next(respostas), "noite", 900, dormir=esperas.append, relogio=lambda: 0.0)["pegou"]
    assert esperas == [lambda_leitor.INTERVALO_DA_ESPERA_S] * 2
    outra = lambda_leitor.pegar_a_trava(lambda op, a: {"pegou": False, "dono": "outra-rodada"}, "noite", 900,
                                        dormir=lambda s: pytest.fail("rodada contra rodada não espera"), relogio=lambda: 0.0)
    assert not outra["pegou"]
    relogio_longo = iter([0.0, 0.0, 100.0])
    desiste = lambda_leitor.pegar_a_trava(lambda op, a: {"pegou": False, "dono": "na_hora:abc"}, "noite", 900, dormir=lambda s: None,
                                          relogio=lambda: next(relogio_longo))
    assert not desiste["pegou"]   # a baixa que passou do teto (vence sozinha em 75 s) não segura a noite para sempre


def test_o_429_segura_as_proximas_baixas_por_30_minutos_e_a_tela_diz_ate_quando(piloto):
    portal = Portal()
    compras = [compra_de_fora(OUTRO, 1), compra_de_fora(OUTRO, 2)]
    for c in compras:
        prepara_arquivo(portal, c["chave_origem"], "limpeza de piscina")
    portal.falhas = [429]
    reservar(piloto, *[c["chave_origem"] for c in compras])
    r = baixa_na_hora.rodar({"tipo": TR, "compras": compras}, no_piloto(piloto), dono="a", **baixa(portal, []))
    assert "HTTP 429" in r["recusa"] and len(portal.pedidos) == 1
    situacoes = {x["chave_compra"]: x["situacao"] for x in piloto.execute("SELECT chave_compra, situacao FROM tentativa_de_baixa_na_hora").fetchall()}
    assert situacoes == {compras[0]["chave_origem"]: "falhou", compras[1]["chave_origem"]: "nao_tentada"}
    linha = piloto.execute("SELECT EXTRACT(EPOCH FROM ate - visto_em) AS s, motivo FROM pausa_do_portal").fetchone()
    assert round(float(linha["s"])) == 30 * 60 and "429" in linha["motivo"]

    # outra invocação, já com a trava livre: confere a pausa e não pede nada ao portal
    depois = baixa_na_hora.rodar({"tipo": TR, "compras": [compras[1]]}, no_piloto(piloto), dono="b",
                                 **{**baixa(portal, []), "buscar": lambda *a, **k: pytest.fail("com a pausa, nada vai ao portal")})
    assert "em pausa até" in depois["parou"] and depois["pedidos_ao_portal"] == 0
    pausa = reservar(piloto, compras[1]["chave_origem"])
    assert pausa["reservadas"] == [] and pausa["pausa"]["ate"]

    disparos: list[dict] = []
    reserva = {"reservadas": [], "outras": {}, "pausa": {"ate": "20/12 18:40", "motivo": "o portal respondeu HTTP 429"}}
    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio(), reserva=reserva), Captacao(tres_de_fora()), disparos.append), usuario_id=1, tipo=TR,
                    objeto="limpeza de piscina", esperar_de_fora=True)
    assert disparos == [] and not r["baixando"]["disparou"] and "em pausa até 20/12 18:40" in r["baixando"]["motivo"]
    assert "em pausa até 20/12 18:40" in pagina(r) and "Baixando o arquivo" not in pagina(r)


def test_a_linha_baixando_da_compra_some_junto_com_o_aviso_quando_o_texto_chega():
    disparos: list[dict] = []
    r = dois.buscar(dois.Bancos(Piloto(dentro_vazio()), Captacao(tres_de_fora()), disparos.append), usuario_id=1, tipo=TR,
                    objeto="limpeza de piscina", esperar_de_fora=True)
    html = pagina(r)
    assert html.count('<p class="sub baixando-a-compra">Baixando o arquivo do portal federal agora.</p>') == 3
    assert html.count("Baixando o arquivo") == 3   # nenhuma linha "Baixando" fica sem a marca que o script apaga
    js = (Path(visual.__file__).parent / "tela_estatica" / "tela.js").read_text(encoding="utf-8")
    chegou = js[js.index("if (!d.chegou)"):]
    chegou = chegou[:chegou.index("el.remove();") + len("el.remove();")]
    assert "todos('.baixando-a-compra').forEach(function (linha) { linha.remove(); });" in chegou   # no mesmo passo que tira o aviso
