"""A norma nova que o portal da prefeitura não abriu volta a ser pedida, e sai no aviso (28/12/2026).

A varredura é a de verdade, com a gravação e as marcas no banco pelo usuário do ar. O portal é de mentira: a lista pública traz o decreto 12/2026, "Dispõe sobre o registro
de preços nas secretarias", e a página dele falha do jeito de cada caso."""
import datetime as dt
import json
import urllib.error

import pytest

from contato import atualizacao_da_noite as an
from contato import db
from contato import normas_atualizacao as na
from contato.lambdas import compras_banco
from tests.test_normas_atualizacao import INTEGRA_12, cliente, pagina_da_norma, paginas_do_portal, portfolio
from tests.test_recusas_no_banco import dias_antes

VIEW = na.NORMA.format(id=206)


@pytest.fixture
def con(banco_url):
    c = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield c
    c.close()


def _portal():
    paginas = paginas_do_portal(obs_10="")
    paginas[VIEW] = pagina_da_norma(12, 206, INTEGRA_12, ementa="Dispõe sobre o registro de preços nas secretarias.")
    return paginas


def _noite(con, raiz, dia, paginas=None, dias_desde_a_anterior=1, **erro):
    """Uma noite da etapa dos decretos, com as marcas do banco envelhecidas como no calendário. Devolve o relatório e as normas pedidas."""
    for l in con.execute("SELECT fila, item, marca FROM item_recusado_pelo_portal WHERE marca IS NOT NULL").fetchall():
        con.execute("UPDATE item_recusado_pelo_portal SET marca = %s WHERE fila = %s AND item = %s", (dias_antes(l["marca"], dias_desde_a_anterior), l["fila"], l["item"]))
    c = cliente(paginas or _portal(), **erro)
    r = an.atualiza_decretos(lambda op, a: compras_banco.executar(con, op, a), raiz, dt.date.fromisoformat(dia), botao=False, cliente=c, aviso_de_norma_de_fora=True)
    return r, [u.rsplit("/", 1)[1] for u in c._abre.pedidos if "/view/" in u]


def _na_base(con):
    return con.execute("SELECT count(*) AS n FROM norma_artigo WHERE tipo = 'decreto' AND numero = 12 AND ano = 2026").fetchone()["n"] > 0


def _nao_abriram(raiz):
    return json.loads((raiz / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DA_ULTIMA_VARREDURA).read_text(encoding="utf-8")).get("nao_abriram", {})


@pytest.mark.parametrize("falha", [{"codigo": 500}, {"codigo": 503}, "página sem o texto"])
def test_o_decreto_novo_que_nao_abriu_sai_no_aviso_e_entra_na_noite_seguinte(con, usuario_do_ar, tmp_path, falha):
    raiz = portfolio(tmp_path)
    if isinstance(falha, dict):
        r, _ = _noite(con, raiz, "2026-12-22", erro_em="/view/206", **falha)
    else:
        r, _ = _noite(con, raiz, "2026-12-22", {**_portal(), VIEW: "<html>em manutenção</html>"})
    [aviso] = [a for a in r["aviso"] if "não abriram" in a]
    assert "decreto 12/2026" in aviso and VIEW in aviso and not _na_base(con)
    r, pedidas = _noite(con, raiz, "2026-12-23")                                       # sem esperar os 30 dias
    assert r["rodou"] and "206" in pedidas and _na_base(con)
    assert any("decretos novos de compras entraram na base: decreto 12/2026" in a for a in r["aviso"])
    assert _nao_abriram(raiz) == {} and _noite(con, raiz, "2026-12-24")[0]["rodou"] is False      # e a cadência volta a ser a de sempre
    assert any(op.startswith("normas.") for op in usuario_do_ar.chamadas)


def test_a_norma_que_segue_sem_abrir_avisa_duas_vezes_e_e_pedida_em_toda_varredura(con, tmp_path):
    raiz, avisos, rodou = portfolio(tmp_path), [], []
    for n, dia in enumerate(("2026-12-22", "2026-12-23", "2026-12-24", "2027-01-22", "2027-02-21")):
        r, pedidas = _noite(con, raiz, dia, erro_em="/view/206", codigo=500)
        rodou.append((r["rodou"], "206" in pedidas))
        avisos.append(sum("não abriram" in a for a in r["aviso"]))
    assert rodou == [(True, True), (True, True), (False, False), (True, True), (True, True)] and avisos == [1, 1, 0, 0, 0]
    assert _nao_abriram(raiz)["206"][0] == 4
    _noite(con, raiz, "2027-03-23")
    assert _na_base(con) and _nao_abriram(raiz) == {}


@pytest.mark.parametrize("codigo", [404, 410])
def test_a_norma_que_o_portal_diz_nao_existir_nao_volta_a_ser_pedida(con, tmp_path, codigo):
    raiz = portfolio(tmp_path)
    r, _ = _noite(con, raiz, "2026-12-22", erro_em="/view/206", codigo=codigo)
    assert _nao_abriram(raiz) == {} and not any("não abriram" in a for a in r["aviso"])
    assert _noite(con, raiz, "2026-12-23")[0]["rodou"] is False


def test_a_queda_da_conexao_conta_como_pagina_que_nao_abriu(tmp_path):
    raiz, c = portfolio(tmp_path), cliente(_portal())
    abre = c._abre
    def cai(pedido, *a, **kw):  # noqa: E306
        if str(getattr(pedido, "full_url", pedido)).endswith("/view/206"):
            raise urllib.error.URLError("timed out")
        return abre(pedido, *a, **kw)
    cai.pedidos, c._abre = abre.pedidos, cai
    rel = na.varrer(raiz, c, hoje="2026-12-22")
    assert rel["bloqueio"] is None and _nao_abriram(raiz)["206"][0] == 1 and any("não abriram" in a for a in rel["aviso"])
