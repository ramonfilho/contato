"""O depósito de 1 dia (contato/deposito_de_um_dia.py) e o uso dele na entrega do edital de fora, com um S3 de mentira na memória."""
from __future__ import annotations

import datetime as dt
import io
import json
from pathlib import Path

import pytest

from contato import deposito_de_um_dia as dep
from contato import entrega_do_edital_de_fora as entrega
from tests.test_entrega_do_edital_de_fora import TEXTO, Portal, arquivo, pdf

CHAVES = [f"18457226000181-1-{n:06d}/2026" for n in (1, 2, 3)]
RAIZ = Path(__file__).resolve().parents[1]


class ErroDoS3(Exception):
    def __init__(self, codigo: str) -> None:
        super().__init__(codigo)
        self.response = {"Error": {"Code": codigo}}


class S3:
    def __init__(self) -> None:
        self.guardados: dict[str, tuple[bytes, dt.datetime]] = {}
        self.fora = False

    def _confere(self, Key, precisa=True):
        if self.fora:
            raise ErroDoS3("SlowDown")
        if precisa and Key not in self.guardados:
            raise ErroDoS3("NoSuchKey")

    def put_object(self, Bucket, Key, Body, IfNoneMatch=None, ContentType=None):
        self._confere(Key, precisa=False)
        if IfNoneMatch == "*" and Key in self.guardados:
            raise ErroDoS3("PreconditionFailed")
        self.guardados[Key] = (Body, dt.datetime.now(dt.UTC))

    def get_object(self, Bucket, Key):
        self._confere(Key)
        return {"Body": io.BytesIO(self.guardados[Key][0]), "LastModified": self.guardados[Key][1]}

    def head_object(self, Bucket, Key):
        self._confere(Key)
        return {"LastModified": self.guardados[Key][1]}

    def delete_object(self, Bucket, Key):
        self._confere(Key, precisa=False)
        self.guardados.pop(Key, None)

    def envelhece(self, Key, segundos):
        corpo, quando = self.guardados[Key]
        self.guardados[Key] = (corpo, quando - dt.timedelta(seconds=segundos))


@pytest.fixture
def s3():
    return S3()


@pytest.fixture
def deposito(s3):
    return dep.Deposito("balde", s3)


def preparar(deposito, portal, chaves=CHAVES, **mais):
    return entrega.preparar(chaves, deposito=deposito, baixar=portal, **{"dormir": lambda s: None, **mais})


def test_guarda_le_e_nao_usa_o_que_passou_de_um_dia(s3, deposito):
    assert deposito.ler(CHAVES[0], "edital") is None
    assert deposito.guardar(CHAVES[0], "edital", {"texto": "çã"}) is True
    assert deposito.ler(CHAVES[0], "edital") == {"texto": "çã"} and deposito.ler(CHAVES[0], "termo_de_referencia") is None
    [nome] = s3.guardados
    assert nome == "textos_de_fora/edital/18457226000181-1-000001-2026.json"
    s3.envelhece(nome, dep.VALIDADE_S + 1)
    assert deposito.ler(CHAVES[0], "edital") is None


def test_so_uma_preparacao_tem_a_vez_e_a_vez_esquecida_vence(s3, deposito):
    assert [deposito.pegar_a_vez(), deposito.pegar_a_vez()] == [True, False]
    s3.envelhece(dep.VEZ, dep.VALIDADE_DA_VEZ_S + 1)
    assert [deposito.pegar_a_vez(), deposito.pegar_a_vez()] == [True, False]
    deposito.soltar_a_vez()
    assert deposito.pegar_a_vez() is True


def test_o_clique_usa_o_texto_preparado_sem_ir_ao_portal(deposito):
    portal, esperas = Portal([arquivo(1)], pdf(TEXTO)), []
    r = preparar(deposito, portal, dormir=esperas.append)
    assert r == {"situacao": "preparadas", "feitas": dict.fromkeys(CHAVES, "entregue")}
    assert len(portal.pedidos) == 6 and len(esperas) == 5 and min(esperas) > 2   # 3 s entre todos os pedidos, e não só dentro de cada compra
    clique = entrega.texto(CHAVES[1], deposito=deposito, baixar=None)
    assert clique["de_onde"] == "deposito" and "material de limpeza" in clique["texto"] and clique["documento"]["sequencial"] == 1
    assert len(portal.pedidos) == 6 and deposito.pegar_a_vez() is True   # a vez foi solta
    deposito.soltar_a_vez()
    assert preparar(deposito, portal)["feitas"] == dict.fromkeys(CHAVES, "ja_estava") and len(portal.pedidos) == 6


def test_sem_texto_preparado_o_clique_baixa_na_hora_e_guarda(deposito):
    portal = Portal([arquivo(1)], pdf(TEXTO))
    primeiro = entrega.texto(CHAVES[0], deposito=deposito, baixar=portal, dormir=lambda s: None)
    segundo = entrega.texto(CHAVES[0], deposito=deposito, baixar=portal)
    assert (primeiro["de_onde"], segundo["de_onde"]) == ("portal", "deposito") and primeiro["texto"] == segundo["texto"] and len(portal.pedidos) == 2


def test_a_falha_do_deposito_nao_derruba_o_clique(s3, deposito):
    s3.fora = True
    r = entrega.texto(CHAVES[0], deposito=deposito, baixar=Portal([arquivo(1)], pdf(TEXTO)), dormir=lambda s: None)
    assert (r["situacao"], r["de_onde"]) == ("entregue", "portal")
    portal = Portal([arquivo(1)])
    assert preparar(deposito, portal)["situacao"] == "sem_vez" and portal.pedidos == []


def test_a_falha_passageira_do_portal_nao_fica_guardada_e_a_recusa_para_tudo(deposito):
    portal = Portal([arquivo(1)], codigo=404)
    assert set(preparar(deposito, portal)["feitas"].values()) == {"portal_falhou"} and len(portal.pedidos) == 6
    portal = Portal([arquivo(1)], codigo=429)
    assert preparar(deposito, portal) == {"situacao": "portal_recusou", "feitas": {CHAVES[0]: "portal_recusou"}} and len(portal.pedidos) == 2
    assert all(deposito.ler(c, "edital") is None for c in CHAVES) and deposito.pegar_a_vez() is True


def test_quem_nao_tem_a_vez_sai_sem_pedir_nada_e_o_tempo_tem_teto(deposito):
    portal = Portal([arquivo(1)], pdf(TEXTO))
    assert deposito.pegar_a_vez() is True
    assert preparar(deposito, portal)["situacao"] == "sem_vez" and portal.pedidos == []
    deposito.soltar_a_vez()
    agora = iter(range(0, 10_000, 5))   # cada leitura do relógio anda 5 s
    r = preparar(deposito, portal, relogio=lambda: float(next(agora)))
    assert r["situacao"] == "tempo" and list(r["feitas"]) == CHAVES[:1]


@pytest.mark.parametrize("chaves", [None, [], CHAVES + CHAVES[:1], ["x"], ["18457226000181-2-000001/2026"]])
def test_a_preparacao_recusa_pedido_fora_do_formato(deposito, chaves):
    with pytest.raises(entrega.EntradaInvalida):
        entrega.preparar(chaves, deposito=deposito)


@pytest.mark.parametrize("resultado, prova, chaves", [
    ({"compras": [{"chave": c} for c in CHAVES]}, False, CHAVES), ({"compras": [], "recusadas_pelo_juiz": [{"chave": CHAVES[0]}]}, False, CHAVES[:1]),
    ({"compras": []}, False, None), ({"compras": [{"chave": CHAVES[0]}]}, True, None)])
def test_a_sugestao_dispara_a_preparacao_do_que_a_pagina_mostra(monkeypatch, resultado, prova, chaves):
    chamadas = []

    class Api:
        def invoke(self, **pedido):
            chamadas.append(pedido)
    monkeypatch.setenv("CONTATO_ENTREGA_BALDE", "balde")
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "carga-mapa-compras-edital-de-fora")
    monkeypatch.setattr(entrega.nuvem, "cliente", lambda servico: Api())
    monkeypatch.setattr(entrega, "sugerir", lambda *a: {"situacao": "x", **resultado})
    r = entrega.handler({"op": entrega.OP_SUGERIR, "objeto": "limpeza", "documento": "termo_de_referencia", "prova": prova})
    assert r["ok"] is True
    if chaves is None:
        assert chamadas == []
        return
    assert r["resultado"]["preparacao"] == "disparada" and chamadas[0]["InvocationType"] == "Event"
    assert chamadas[0]["FunctionName"] == "carga-mapa-compras-edital-de-fora"
    assert json.loads(chamadas[0]["Payload"]) == {"op": "edital_de_fora.preparar", "chaves": chaves, "documento": "termo_de_referencia"}


def test_a_falha_do_disparo_nao_derruba_as_3_compras(monkeypatch):
    def sem_api(servico):
        raise RuntimeError("sem vaga")
    monkeypatch.setenv("CONTATO_ENTREGA_BALDE", "balde")
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "f")
    monkeypatch.setattr(entrega.nuvem, "cliente", sem_api)
    monkeypatch.setattr(entrega, "sugerir", lambda *a: {"situacao": "encontradas", "compras": [{"chave": CHAVES[0]}]})
    r = entrega.handler({"op": entrega.OP_SUGERIR, "objeto": "limpeza"})
    assert r["ok"] is True and r["resultado"]["preparacao"] == "falhou"


def test_a_nuvem_apaga_a_pasta_em_um_dia_e_nao_repete_a_preparacao():
    principal = (RAIZ / "carga_mapa/terraform/main.tf").read_text(encoding="utf-8")
    regra = principal[principal.index('"apaga-os-textos-de-fora-depois-de-1-dia"'):][:300]
    assert f'prefix = "{dep.PASTA}"' in regra and "days = 1\n" in regra
    funcao = (RAIZ / "carga_mapa/terraform/compras_edital_de_fora.tf").read_text(encoding="utf-8")
    assert "maximum_retry_attempts       = 0" in funcao and "maximum_event_age_in_seconds = 60" in funcao
    assert f"timeout       = {dep.VALIDADE_DA_VEZ_S} " in funcao
