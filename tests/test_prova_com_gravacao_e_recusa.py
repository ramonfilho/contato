"""As duas opções da prova do par (contato/prova_do_par.py): --grava, no Postgres de teste pela função do banco com o usuário restrito, e
--simula-recusa. Os modelos são de mentira e nenhum teste usa rede."""
from __future__ import annotations

import json
import signal

import psycopg
import pytest

from contato import atualizacao_da_noite as noite
from contato import classificador_das_decisoes as cl
from contato import db
from contato import decisoes_doc_tce_mg as doc
from contato import decisoes_no_banco as dnb
from contato import prova_do_par as pp
from contato.lambdas import compras_banco, compras_migracao
from tests.test_classificador_das_decisoes import IMPROCEDENTE, SEM_CAUSA, abre_com
from tests.test_compras_piloto import _ao_app, _url_do_app, piloto  # noqa: F401
from tests.test_decisoes_no_banco import _usuario, linha

TCE = linha(numero="Denúncia 1160157", chave="27828-7ce9e02c", grupo="improcedente", resultado="improcedente", causa="", causa_id="", causas=[],
            documento="", artigo="", trecho="", como_causa="", decisao="improcedente, arquivamento")
TCU = linha(tribunal="TCU", numero="Acórdão 1/2026 Plenário", chave="INFORMATIVO-LC-1-0", data="2026", decisao="Tese: É regular exigir X.",
            como_causa="leitura")
PELA_REGRA = linha(numero="Denúncia 1148837", chave="27836-232213e7")
CHAVES = [TCE["chave"], TCU["chave"], PELA_REGRA["chave"]]


@pytest.fixture
def banco(piloto, monkeypatch):  # noqa: F811
    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    con = db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA)
    dnb.gravar(con, [TCE, TCU, PELA_REGRA])
    _ao_app(monkeypatch, dono, papel)
    yield con, dono, papel
    con.close()


def pedir(op, argumentos):
    r = compras_banco.handler({"op": op, **argumentos})
    if not r["ok"]:
        raise RuntimeError(r["erro"])
    return r["resultado"]


def tudo(con):
    return [dict(x) for x in con.execute("SELECT * FROM decisao_do_tribunal ORDER BY id").fetchall()]


def roda(capsys, chaves, *respostas, pede=pedir):
    abre = abre_com(*respostas)
    codigo = pp.rodar_com_gravacao(chaves, pede, lambda: "segredo-que-nao-pode-sair", abre=abre, dorme=lambda s: None)
    saida = capsys.readouterr().out
    assert "segredo" not in saida
    linhas = [json.loads(x.removeprefix("PROVA_DO_PAR ")) for x in saida.splitlines() if x.startswith("PROVA_DO_PAR ")]
    return codigo, {e: [x for x in linhas if x["etapa"] == e] for e in {x["etapa"] for x in linhas}}


def test_grava_pelo_caminho_da_noite_le_igual_e_apaga_sem_mexer_nas_de_verdade(banco, capsys):
    con, _, _ = banco
    antes = tudo(con)
    codigo, r = roda(capsys, CHAVES, IMPROCEDENTE, IMPROCEDENTE, IMPROCEDENTE, SEM_CAUSA)
    concorda, discorda, regra = r["gravada"]
    assert codigo == 0 and r["fecho"][0]["passou"] is True
    assert (concorda["gravado"]["grupo"], concorda["gravado"]["resultado"]) == ("improcedente", "improcedente")
    assert discorda["gravado"]["grupo"] == "a_ler" and discorda["gravado"]["resultado"].startswith(cl.SEM_CLASSE)
    assert regra["regra"] == regra["gravado"]["grupo"] == "improcedente" and regra["respostas"] == []   # a regra rotulou, sem modelo
    assert all(x["lido_igual_ao_enviado"] and x["gravado"]["numero"].startswith("TESTE ") for x in r["gravada"])
    assert sorted(r["limpeza"][0]["apagadas"]) == sorted(f"TESTE-{c}" for c in CHAVES) and r["limpeza"][0]["sobraram"] == 0
    assert r["fecho"][0]["sem_classe"] == 1 and tudo(con) == antes


def test_as_outras_leituras_nao_veem_a_decisao_de_teste(banco):
    con, _, _ = banco
    usuario = _usuario(con)
    leituras = [("decisoes.chaves", {}), ("exigencias.contar", {}), ("decisoes.estado", {"usuario_id": usuario}),
                ("decisoes.buscar", {"usuario_id": usuario, "causa": "qualificacao_tecnica"}),
                ("decisoes.buscar", {"usuario_id": usuario, "palavras": "denúncia"})]
    antes = [pedir(op, a) for op, a in leituras]
    pedir("decisoes.gravar", {"linhas": [linha(chave="TESTE-1", numero="TESTE Denúncia 1")]})
    assert [pedir(op, a) for op, a in leituras] == antes
    assert [x["chave"] for x in pedir("decisoes_de_teste.ler", {})["decisoes"]] == ["TESTE-1"]
    assert pedir("decisoes_de_teste.apagar", {}) == {"apagadas": ["TESTE-1"]} and pedir("decisoes_de_teste.apagar", {}) == {"apagadas": []}


def test_o_usuario_restrito_continua_sem_apagar_decisao_de_verdade(banco):
    _, dono, papel = banco
    with psycopg.connect(_url_do_app(dono, papel), autocommit=True) as app, pytest.raises(psycopg.errors.InsufficientPrivilege):
        app.execute("DELETE FROM decisao_do_tribunal")


@pytest.mark.parametrize("quebra_em", ["decisoes_de_teste.ler", "decisoes.gravar"])
def test_a_falha_no_meio_apaga_do_mesmo_jeito_e_a_prova_nao_passa(banco, capsys, quebra_em):
    con, _, _ = banco
    antes, vezes = tudo(con), []

    def quebra(op, argumentos):
        if op == quebra_em:
            vezes.append(op)
            if len(vezes) == 2:        # a primeira decisão já entrou no banco
                raise RuntimeError("caiu no meio")
        return pedir(op, argumentos)
    codigo, r = roda(capsys, CHAVES[:2], IMPROCEDENTE, IMPROCEDENTE, IMPROCEDENTE, IMPROCEDENTE, pede=quebra)
    assert codigo == 1 and "caiu no meio" in r["falha"][0]["erro"] and r["limpeza"][0]["sobraram"] == 0
    assert "TESTE-27828-7ce9e02c" in r["limpeza"][0]["apagadas"] and tudo(con) == antes


def test_a_ordem_de_parar_da_aws_tambem_apaga(banco, capsys):
    con, _, _ = banco
    antes = tudo(con)

    def para(op, argumentos):
        r = pedir(op, argumentos)
        if op == "decisoes.gravar":
            signal.raise_signal(signal.SIGTERM)
        return r
    de_antes = signal.signal(signal.SIGTERM, pp._ordem_de_parar)
    try:
        with pytest.raises(SystemExit):
            roda(capsys, CHAVES[:1], IMPROCEDENTE, IMPROCEDENTE, pede=para)
    finally:
        signal.signal(signal.SIGTERM, de_antes)
    assert tudo(con) == antes


def test_a_sobra_de_uma_prova_morta_sai_antes_de_comecar(banco, capsys):
    pedir("decisoes.gravar", {"linhas": [linha(chave="TESTE-velha", numero="TESTE Denúncia 1")]})
    codigo, r = roda(capsys, CHAVES[:1], IMPROCEDENTE, IMPROCEDENTE)
    assert codigo == 0 and r["abertura"][0]["sobra_de_prova_anterior_apagada"] == ["TESTE-velha"]


# ---------- a recusa simulada ----------

def simula(capsys, ambiente):
    pedidos = []

    def banco_de_mentira(op, argumentos):
        pedidos.append(op)
        return {"decisoes": []}
    codigo = pp.simula_recusa(banco_de_mentira, ambiente)
    return codigo, [json.loads(x.removeprefix("PROVA_DO_PAR ")) for x in capsys.readouterr().out.splitlines()], pedidos


def test_a_recusa_e_o_site_mudo_avisam_e_saem_com_3_sem_rede(capsys, monkeypatch):
    monkeypatch.setattr("socket.socket.connect", lambda *a: pytest.fail("abriu conexão"))
    codigo, (recusa, mudo, fecho), pedidos = simula(capsys, {})
    assert codigo == 3 and set(pedidos) == {"decisoes.chaves"} and fecho["os_dois_casos_avisaram"] is True
    assert "HTTP 403" in recusa["aviso"][0] and "o diário não respondeu a São Paulo" in mudo["aviso"][0]


def test_com_a_chave_que_cala_a_recusa_so_o_site_mudo_avisa(capsys):
    """O caso de 23/12/2026 às 14:37: HTTP 403 com a chave ligada foi para a nota, e a tarefa saiu com 0."""
    codigo, (recusa, mudo, fecho), _ = simula(capsys, {noite.CHAVE_DIARIO_SEM_ALARME: "1"})
    assert recusa["aviso"] == [] and "sem alarme" in recusa["nota"][0]
    assert mudo["aviso"] and codigo == 3 and fecho["os_dois_casos_avisaram"] is False


def test_a_pagina_de_recusa_da_borda_com_http_200_para_o_leitor():
    """O corpo que o painel do TCE-MG devolveu em 10/12/2026. Antes ele passava por uma busca sem nenhuma edição, e o dia lido andava."""
    import io
    pagina = b"<html><head><title>Request Rejected</title></head><body>The requested URL was rejected. Please consult with your administrator."
    with pytest.raises(doc.Bloqueio, match="recusa da borda"):
        list(doc.Cliente(pausa=0, abre=lambda req, timeout: io.BytesIO(pagina)).busca("Denúncia", "01/12/2026", "23/12/2026"))


@pytest.mark.parametrize("argumentos", [["--simula-recusa", "a-1"], ["--simula-recusa", "--grava"], ["--outra"]])
def test_opcao_errada_recusa_antes_de_tudo(argumentos, capsys, monkeypatch):
    monkeypatch.setattr("contato.config.carregar", lambda *a: pytest.fail("abriu a configuração"))
    assert pp.main(argumentos) == 2 and "recusa" in capsys.readouterr().out
