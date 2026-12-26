"""O depósito de 1 dia (contato/deposito_de_um_dia.py) e o uso dele na entrega do edital de fora, com um S3 de mentira na memória."""
from __future__ import annotations

import contextlib
import datetime as dt
import io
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


def adiantar(deposito, portal, chaves=CHAVES, **mais):
    r = entrega.adiantar(chaves, deposito=deposito, baixar=portal, **{"dormir": lambda s: None, **mais})
    r.pop("tempos_ms", None)
    return r


def test_guarda_le_e_nao_usa_o_que_passou_de_um_dia(s3, deposito):
    assert deposito.ler(CHAVES[0], "edital") is None
    assert deposito.guardar(CHAVES[0], "edital", {"texto": "çã"}) is True
    assert deposito.ler(CHAVES[0], "edital") == {"texto": "çã", "jeito": dep.JEITO_DE_PROCURAR} and deposito.ler(CHAVES[0], "termo_de_referencia") is None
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
    r = adiantar(deposito, portal, dormir=esperas.append, relogio=lambda: 0.0)   # relógio parado: a máquina lenta não encurta a pausa medida
    assert r == {"situacao": "preparadas", "feitas": dict.fromkeys(CHAVES, "entregue")}
    assert len(portal.pedidos) == 6 and len(esperas) == 5 and min(esperas) > 2   # 3 s entre todos os pedidos, e não só dentro de cada compra
    clique = entrega.texto(CHAVES[1], deposito=deposito, baixar=None)
    assert clique["de_onde"] == "deposito" and "material de limpeza" in clique["texto"] and clique["documento"]["sequencial"] == 1
    assert len(portal.pedidos) == 6 and deposito.pegar_a_vez() is True   # a vez foi solta
    deposito.soltar_a_vez()
    assert adiantar(deposito, portal)["feitas"] == dict.fromkeys(CHAVES, "ja_estava") and len(portal.pedidos) == 6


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
    assert adiantar(deposito, portal)["situacao"] == "sem_vez" and portal.pedidos == []


def test_a_falha_passageira_do_portal_nao_fica_guardada_e_a_recusa_para_tudo(s3, deposito):
    portal = Portal([arquivo(1)], codigo=404)
    assert set(adiantar(deposito, portal)["feitas"].values()) == {"portal_falhou"} and len(portal.pedidos) == 6
    for chave in CHAVES:
        s3.envelhece(a_falha_de(chave), dep.VALIDADE_DA_FALHA_S + 1)
    portal = Portal([arquivo(1)], codigo=429)
    assert adiantar(deposito, portal) == {"situacao": "portal_recusou", "feitas": {CHAVES[0]: "portal_recusou"}} and len(portal.pedidos) == 2
    assert all(deposito.ler(c, "edital") is None for c in CHAVES) and deposito.pegar_a_vez() is True


def test_quem_nao_tem_a_vez_sai_sem_pedir_nada_e_o_tempo_tem_teto(deposito):
    portal = Portal([arquivo(1)], pdf(TEXTO))
    assert deposito.pegar_a_vez() is True
    assert adiantar(deposito, portal)["situacao"] == "sem_vez" and portal.pedidos == []
    deposito.soltar_a_vez()
    agora = iter(range(0, 10_000, 5))   # cada leitura do relógio anda 5 s
    r = adiantar(deposito, portal, relogio=lambda: float(next(agora)))
    assert r["situacao"] == "tempo" and list(r["feitas"]) == CHAVES[:1]


@pytest.mark.parametrize("chaves", [None, [], CHAVES + CHAVES[:1], ["x"], ["18457226000181-2-000001/2026"]])
def test_a_preparacao_recusa_pedido_fora_do_formato(deposito, chaves):
    with pytest.raises(entrega.EntradaInvalida):
        entrega.adiantar(chaves, deposito=deposito)


def test_o_pedido_da_pagina_chega_no_adiantar_e_o_log_nao_leva_texto(monkeypatch, deposito, capsys):
    # a forma combinada com a página das 3 compras (pacote 299, contato/tela_compras_parecidas.py, OP_ADIANTAR)
    vistos = []
    monkeypatch.setattr(entrega, "_deposito", lambda: deposito)
    monkeypatch.setattr(entrega, "_do_portal", lambda base, qual, *_: vistos.append((base[-6:], qual)) or ("entregue", {}, "ã" * 50, {}))
    r = entrega.handler({"op": "edital_de_fora.adiantar", "chaves": CHAVES, "documento": "termo_de_referencia"})
    assert r["ok"] is True and r["resultado"]["feitas"] == dict.fromkeys(CHAVES, "entregue")
    assert vistos == [("2026/1", "termo_de_referencia"), ("2026/2", "termo_de_referencia"), ("2026/3", "termo_de_referencia")]
    assert entrega.handler({"op": "edital_de_fora.texto", "chave": CHAVES[2], "documento": "termo_de_referencia"})["resultado"]["de_onde"] == "deposito"
    assert "ã" not in capsys.readouterr().err
    assert entrega.handler({"op": "edital_de_fora.adiantar", "chaves": CHAVES, "chave_compra": "x"})["ok"] is False


def test_guarda_por_30_dias_se_a_compra_tem_o_documento_que_o_sistema_abre(s3, deposito):
    com, sem = Portal([arquivo(1)], pdf(TEXTO)), Portal([arquivo(1, tipo=16, titulo="Ata")])
    adiantar(deposito, com, CHAVES[:1])
    adiantar(deposito, sem, CHAVES[1:2])
    adiantar(deposito, Portal([arquivo(1)], codigo=404), CHAVES[2:])       # a falha passageira não diz nada sobre a compra
    assert deposito.vistos(CHAVES, "edital") == {CHAVES[0]: True, CHAVES[1]: False}
    assert deposito.vistos(CHAVES, "termo_de_referencia") == {}
    s3.envelhece(dep.VISTOS + "edital/18457226000181-1-000002-2026.json", dep.VALIDADE_DO_VISTO_S + 1)
    assert deposito.vistos(CHAVES, "edital") == {CHAVES[0]: True}
    s3.fora = True
    assert deposito.vistos(CHAVES, "edital") == {}                         # sem o S3 a busca segue sem saber


def test_o_que_foi_visto_demora_e_a_busca_nao_espera(deposito, monkeypatch):
    import time
    monkeypatch.setattr(dep, "ESPERA_DOS_VISTOS_S", 0.05)
    monkeypatch.setattr(deposito, "_visto", lambda chave, documento, serve: time.sleep(0.4) or True)
    inicio = time.perf_counter()
    assert deposito.vistos(CHAVES, "edital") == {} and time.perf_counter() - inicio < 0.3


def test_a_funcao_le_e_grava_a_pasta_do_que_ja_viu_e_o_balde_a_limpa_em_30_dias():
    principal = (RAIZ / "carga_mapa/terraform/main.tf").read_text(encoding="utf-8")
    regra = principal[principal.index('"apaga-o-que-se-viu-dos-editais-de-fora-depois-de-30-dias"'):][:300]
    assert f'prefix = "{dep.VISTOS}"' in regra and "days = 30\n" in regra and dep.VALIDADE_DO_VISTO_S == 30 * 24 * 3600
    funcao = (RAIZ / "carga_mapa/terraform/compras_edital_de_fora.tf").read_text(encoding="utf-8")
    assert '"${aws_s3_bucket.dados.arn}/editais_vistos/*"' in funcao and '"editais_vistos/*"' in funcao


def test_a_nuvem_apaga_a_pasta_em_um_dia_e_nao_repete_a_preparacao():
    principal = (RAIZ / "carga_mapa/terraform/main.tf").read_text(encoding="utf-8")
    regra = principal[principal.index('"apaga-os-textos-de-fora-depois-de-1-dia"'):][:300]
    assert f'prefix = "{dep.PASTA}"' in regra and "days = 1\n" in regra
    funcao = (RAIZ / "carga_mapa/terraform/compras_edital_de_fora.tf").read_text(encoding="utf-8")
    assert "maximum_retry_attempts       = 0" in funcao and "maximum_event_age_in_seconds = 60" in funcao
    assert f"timeout       = {dep.VALIDADE_DA_VEZ_S} " in funcao


def test_o_nao_tem_de_um_jeito_antigo_de_procurar_nao_vale_mais(s3, deposito):
    """Até 24/12/2026 a leitura não via o termo de dentro do edital, e guardou "não tem" de compras que têm. O "tem" daquele jeito continua valendo."""
    import json
    agora = dt.datetime.now(dt.UTC)
    for chave, situacao in ((CHAVES[0], "sem_documento"), (CHAVES[1], "entregue")):
        nome = chave.replace("/", "-") + ".json"
        s3.guardados[f"{dep.VISTOS}termo_de_referencia/{nome}"] = (json.dumps({"tem_o_documento": situacao == "entregue"}).encode(), agora)
        s3.guardados[f"{dep.PASTA}termo_de_referencia/{nome}"] = (json.dumps({"situacao": situacao}).encode(), agora)
    assert deposito.vistos(CHAVES, "termo_de_referencia") == {CHAVES[1]: True}
    assert deposito.ler(CHAVES[0], "termo_de_referencia") is None and deposito.ler(CHAVES[1], "termo_de_referencia") == {"situacao": "entregue"}
    deposito.guardar(CHAVES[0], "termo_de_referencia", {"situacao": "sem_documento"})
    assert deposito.vistos(CHAVES, "termo_de_referencia") == {CHAVES[0]: False, CHAVES[1]: True} and deposito.ler(CHAVES[0], "termo_de_referencia")["situacao"] == "sem_documento"


SETE = [f"18457226000181-1-{n:06d}/2026" for n in range(4, 11)]
RESERVA = SETE[:2]


class PortalPorCompra(Portal):
    """Só as compras de `com` têm o edital."""

    def __init__(self, *com):
        super().__init__([arquivo(1)], pdf(TEXTO))
        self.com = com

    def __call__(self, url, maximo):
        numero = int(url.split("/compras/2026/")[1].split("/")[0])
        codigo, corpo, grande = super().__call__(url, maximo)
        return (codigo, corpo if numero in self.com else b"[]", grande) if url.endswith("/arquivos") else (codigo, corpo, grande)


@pytest.mark.parametrize(("com", "abertas"), [
    ((1, 2, 3, 4, 5), 3), ((2, 4, 5), 3),    # uma das 3 da tela tem o documento: a reserva nem é aberta
    ((4, 5, 6, 7), 6), ((5, 7, 9, 10), 9),   # nenhuma delas tem: segue até 3 das outras terem
    ((9,), 10), ((), 10)])                   # confere todas, e para quando elas acabam
def test_a_reserva_so_e_aberta_quando_nenhuma_das_tres_tem_o_documento(deposito, com, abertas):
    """25/12/2026: as 3 primeiras podem não ter publicado o documento, e a quarta em diante tem. A página só oferece outra quando nenhuma das 3 serve."""
    r = adiantar(deposito, PortalPorCompra(*com), reserva=SETE)
    esperado = {n: "entregue" if n in com else "sem_documento" for n in range(1, abertas + 1)}
    assert r["situacao"] == "preparadas" and {int(k[17:23]): v for k, v in r["feitas"].items()} == esperado
    # a página lê do depósito o que se soube de cada uma, e a que não foi aberta não aparece
    assert entrega.conferidas([*CHAVES, *SETE], deposito=deposito) == {"tem": {k: v == "entregue" for k, v in r["feitas"].items()}, "falharam": []}


@pytest.mark.parametrize(("iguais", "abertas"), [((1,), 3), ((1, 2, 3), 3), ((2, 3), 7), ((), 7)])
def test_a_que_tem_o_documento_so_segura_a_reserva_quando_e_da_mesma_coisa(deposito, iguais, abertas):
    """O pedido 3 da medida de 25/12/2026, à tarde. A 1 tem o documento. Se ela é de outra coisa, a reserva é aberta até 3 terem: a 4, a 5 e a 7."""
    r = adiantar(deposito, PortalPorCompra(1, 4, 5, 7), reserva=SETE, iguais=[CHAVES[n - 1] for n in iguais])
    assert r["situacao"] == "preparadas" and len(r["feitas"]) == abertas
    with pytest.raises(entrega.EntradaInvalida, match="iguais"):
        adiantar(deposito, PortalPorCompra(1), iguais="1")


def test_a_volta_seguinte_continua_de_onde_a_outra_parou(deposito):
    """Dez compras não cabem no tempo de uma volta. A página pede outra, e o que já se sabe não é pedido de novo."""
    portal, agora = PortalPorCompra(9), [0.0]

    def baixar(url, maximo):
        agora[0] += 6
        return portal(url, maximo)
    voltas = []
    while len(voltas) < 5 and (not voltas or voltas[-1]["situacao"] == "tempo"):
        voltas.append(adiantar(deposito, baixar, reserva=SETE, relogio=lambda: agora[0]))
    assert [v["situacao"] for v in voltas] == ["tempo", "preparadas"] and len(portal.pedidos) == len(set(portal.pedidos)) == 11
    assert entrega.conferidas([*CHAVES, *SETE], deposito=deposito)["tem"] == {k: k[17:23] == "000009" for k in [*CHAVES, *SETE]}


def test_o_que_ja_se_sabe_conta_para_as_tres_sem_novo_download(deposito):
    adiantar(deposito, PortalPorCompra(1, 2, 3))
    portal = PortalPorCompra(4)
    assert set(adiantar(deposito, portal, reserva=RESERVA)["feitas"].values()) == {"ja_estava"} and portal.pedidos == []


def test_a_pergunta_da_pagina_so_le_o_deposito_e_nao_enche_o_registro(s3, deposito, monkeypatch, capsys):
    monkeypatch.setattr(entrega, "_deposito", lambda: deposito)
    adiantar(deposito, PortalPorCompra(2))
    r = entrega.handler({"op": entrega.OP_CONFERIDAS, "chaves": CHAVES, "documento": "edital"})
    assert r == {"ok": True, "op": entrega.OP_CONFERIDAS, "resultado": {"tem": {CHAVES[0]: False, CHAVES[1]: True, CHAVES[2]: False}, "falharam": []}} and capsys.readouterr().err == ""
    s3.fora = True
    assert entrega.handler({"op": entrega.OP_CONFERIDAS, "chaves": CHAVES})["resultado"] == {"tem": {}, "falharam": []}
    monkeypatch.setattr(entrega, "_deposito", lambda: None)
    assert entrega.handler({"op": entrega.OP_CONFERIDAS, "chaves": CHAVES})["resultado"] == {"tem": {}, "falharam": []}


def test_a_preparacao_leva_o_objeto_de_cada_compra_ate_a_leitura(deposito, monkeypatch):
    lidos = []
    monkeypatch.setattr(entrega, "_do_portal", lambda base, qual, baixar, ritmo, relogio, fim, objeto: lidos.append(objeto) or ("sem_documento", {}, "", {}))
    entrega.adiantar(CHAVES[:2], "edital", RESERVA[:1], {CHAVES[0]: "canecas", RESERVA[0]: "copos"}, deposito=deposito, dormir=lambda s: None)
    assert lidos == ["canecas", None, "copos"]


class PortalQueFalha(PortalPorCompra):
    """Todas têm o edital. As de `falha` ({número da compra: o que acontece}) falham já na lista de arquivos: um código HTTP, ou "sem resposta"."""

    def __init__(self, falha):
        super().__init__(1, 2, 3, 4, 5)
        self.falha = falha

    def __call__(self, url, maximo):
        r = super().__call__(url, maximo)
        falha = self.falha.get(int(url.split("/compras/2026/")[1].split("/")[0]))
        if falha == "sem resposta":
            raise TimeoutError("timed out")
        return (falha, b"", False) if falha else r

    @property
    def compras_pedidas(self):
        return sorted({int(u.split("/compras/2026/")[1].split("/")[0]) for u in self.pedidos})


def a_falha_de(chave):
    return f"{dep.FALHAS}edital/{chave.replace('/', '-')}.json"


@pytest.mark.parametrize(("falha", "situacao"), [
    (500, "portal_recusou"), (503, "portal_recusou"), (403, "portal_recusou"), (400, "portal_falhou"), ("sem resposta", "portal_falhou")])
def test_a_primeira_compra_que_falha_nao_deixa_as_outras_sem_preparo(s3, deposito, falha, situacao):
    """25/12/2026: a fila parava na primeira recusa, e quem escolhia a segunda ou a terceira esperava o download na hora."""
    portal = PortalQueFalha({1: falha})
    r = adiantar(deposito, portal, reserva=RESERVA)
    assert r == {"situacao": "preparadas", "feitas": {CHAVES[0]: situacao, CHAVES[1]: "entregue", CHAVES[2]: "entregue"}}
    assert entrega.conferidas([*CHAVES, *RESERVA], deposito=deposito) == {"tem": {CHAVES[1]: True, CHAVES[2]: True}, "falharam": [CHAVES[0]]}
    antes = len(portal.pedidos)
    assert entrega.texto(CHAVES[1], deposito=deposito, baixar=portal)["de_onde"] == "deposito" and len(portal.pedidos) == antes   # quem escolhe a segunda não espera
    # a página pede o preparo de novo a cada poucos segundos, e a que falhou não volta para a frente da fila antes de 2 minutos
    outro = PortalQueFalha({})
    assert adiantar(deposito, outro)["feitas"] == {CHAVES[0]: "falhou_ha_pouco", CHAVES[1]: "ja_estava", CHAVES[2]: "ja_estava"} and outro.pedidos == []
    s3.envelhece(a_falha_de(CHAVES[0]), dep.VALIDADE_DA_FALHA_S + 1)
    assert adiantar(deposito, outro)["feitas"][CHAVES[0]] == "entregue" and outro.compras_pedidas == [1]


def test_a_compra_que_saiu_do_portal_nao_tem_o_documento_e_nao_se_pede_de_novo(deposito):
    """25/12/2026: 4 das 662 compras abertas nas medidas respondem 404, "Compra não encontrada". Ela contava como falha do portal, e voltava a cada pedido."""
    portal = PortalQueFalha({1: 404})
    assert adiantar(deposito, portal)["feitas"] == {CHAVES[0]: "sem_documento", CHAVES[1]: "entregue", CHAVES[2]: "entregue"}
    assert entrega.conferidas(CHAVES, deposito=deposito) == {"tem": {CHAVES[0]: False, CHAVES[1]: True, CHAVES[2]: True}, "falharam": []}
    antes = len(portal.pedidos)
    clique = entrega.texto(CHAVES[0], deposito=deposito, baixar=portal)
    assert (clique["situacao"], clique["documento"]["motivo"], len(portal.pedidos)) == ("sem_documento", "nao esta mais no portal", antes)


def test_quem_escolhe_a_compra_que_falhou_faz_uma_tentativa_nova(deposito):
    adiantar(deposito, PortalQueFalha({1: 500}))
    r = entrega.texto(CHAVES[0], deposito=deposito, baixar=PortalQueFalha({}), dormir=lambda s: None)
    assert (r["situacao"], r["de_onde"]) == ("entregue", "portal")
    assert entrega.conferidas(CHAVES, deposito=deposito) == {"tem": dict.fromkeys(CHAVES, True), "falharam": []}      # o que se soube vale mais que a falha


def test_a_compra_demorada_nao_gasta_o_tempo_das_outras(deposito, monkeypatch):
    agora, limites = [0.0], []

    def do_portal(base, qual, baixar, ritmo, relogio, fim, objeto):
        limites.append(fim - agora[0])
        demorada = base.endswith("/1")
        agora[0] = fim if demorada else agora[0] + 6
        return ("sem_tempo", {}, "", {}) if demorada else ("entregue", {}, "texto", {})
    monkeypatch.setattr(entrega, "_do_portal", do_portal)
    assert adiantar(deposito, None, relogio=lambda: agora[0]) == {"situacao": "tempo", "feitas": {CHAVES[0]: "sem_tempo", CHAVES[1]: "entregue"}}
    assert limites == [entrega.UMA_COMPRA_S] * 2
    assert adiantar(deposito, None, relogio=lambda: agora[0])["feitas"] == {CHAVES[0]: "falhou_ha_pouco", CHAVES[1]: "ja_estava", CHAVES[2]: "entregue"}


def test_com_gente_esperando_o_portal_tem_menos_tempo_para_responder(deposito, monkeypatch):
    from contato import documentos_da_compra_leitor as leitor
    esperas = []

    class SemResposta:
        sock = type("Sock", (), {"settimeout": lambda self, segundos: esperas.append(segundos)})()

        def request(self, *a, **k):
            raise TimeoutError("timed out")

    @contextlib.contextmanager
    def conexao(host):
        yield SemResposta()
    monkeypatch.setattr(entrega.nuvem, "conexao", conexao)
    assert set(adiantar(deposito, None)["feitas"].values()) == {"portal_falhou"}
    entrega.texto(CHAVES[0], deposito=deposito, dormir=lambda s: None)
    assert esperas == [entrega.RESPOSTA_DO_PORTAL_S] * 4 and entrega.RESPOSTA_DO_PORTAL_S < leitor.LIMITE_DO_PEDIDO_S
    assert 3 * (entrega.RESPOSTA_DO_PORTAL_S + leitor.ESPERA_ENTRE_PEDIDOS_S) <= entrega.TEMPO_DA_PREPARACAO_S     # as três sem resposta cabem numa volta


def test_a_recusa_que_fala_do_robo_para_na_hora_e_vale_para_todas(s3, deposito):
    """A etiqueta do robô: no primeiro "pedidos demais" ele para, e não pede mais nada por 2 minutos, nem para a pessoa seguinte nem no clique."""
    portal = PortalQueFalha({1: 429})
    assert adiantar(deposito, portal, reserva=RESERVA) == {"situacao": "portal_recusou", "feitas": {CHAVES[0]: "portal_recusou"}} and len(portal.pedidos) == 1
    assert entrega.conferidas(CHAVES, deposito=deposito) == {"tem": {}, "falharam": CHAVES}
    outra_pessoa = PortalQueFalha({})
    assert set(adiantar(deposito, outra_pessoa, chaves=RESERVA)["feitas"].values()) == {"falhou_ha_pouco"}
    clique = entrega.texto(RESERVA[0], deposito=deposito, baixar=outra_pessoa)
    assert (clique["situacao"], clique["documento"]["recusa"], clique["de_onde"], clique["texto"]) == ("portal_recusou", "do_robo", "deposito", None)
    assert outra_pessoa.pedidos == []
    s3.envelhece(dep.DO_ROBO, dep.VALIDADE_DA_FALHA_S + 1)
    assert adiantar(deposito, outra_pessoa, chaves=RESERVA)["feitas"] == dict.fromkeys(RESERVA, "entregue")


def test_a_pagina_de_verificacao_tambem_fala_do_robo(deposito):
    portal = Portal([arquivo(1)], b"<html><body><div class='g-recaptcha'></div></body></html>")
    r = entrega.texto(CHAVES[0], deposito=deposito, baixar=portal, dormir=lambda s: None)
    assert (r["situacao"], r["documento"]["recusa"]) == ("portal_recusou", "do_robo") and deposito.que_falharam(CHAVES, "edital") == set(CHAVES)


@pytest.mark.parametrize(("falha", "pedidas"), [
    ({1: 500, 2: 500, 3: 500}, [1, 2, 3]),                      # as três recusadas: o bloqueio é do portal, e a reserva não é pedida
    (dict.fromkeys((1, 2, 3), "sem resposta"), [1, 2, 3]),
    ({1: 400, 2: 400, 3: 400}, [1, 2, 3, 4, 5]),                # o pedido que o portal não entende fala da compra, e não dele
    ({1: 404, 2: 500, 3: 500}, [1, 2, 3]),
    ({1: 500, 2: 404, 3: 500}, [1, 2, 3, 4, 5])])               # uma recusa, depois outra, com uma resposta no meio: não é o portal
def test_as_tres_sao_sempre_pedidas_e_a_reserva_nao_insiste_num_portal_fora_do_ar(deposito, falha, pedidas):
    portal = PortalQueFalha(falha)
    r = adiantar(deposito, portal, reserva=RESERVA)
    assert portal.compras_pedidas == pedidas and list(r["feitas"]) == [*CHAVES, *RESERVA][:len(pedidas)]
    assert [k for k, v in r["feitas"].items() if v == "entregue"] == [c for n, c in enumerate([*CHAVES, *RESERVA], 1) if n in pedidas and n not in falha]
    # a volta seguinte da página não pede nada de novo
    quantos = len(portal.pedidos)
    adiantar(deposito, portal, reserva=RESERVA)
    assert len(portal.pedidos) == quantos


def test_sem_o_s3_nada_consta_como_falha(s3, deposito):
    deposito.anotar_falha(CHAVES[0], "edital")
    s3.fora = True
    deposito.anotar_falha(CHAVES[1], "edital", do_robo=True)
    assert deposito.que_falharam(CHAVES, "edital") == set() and deposito.robo_recusado() is False
    s3.fora = False
    assert deposito.que_falharam(CHAVES, "edital") == {CHAVES[0]} and deposito.que_falharam(CHAVES, "termo_de_referencia") == set() and deposito.que_falharam([], "edital") == set()


def test_o_edital_de_outra_forma_nao_conta_e_a_fila_segue(deposito, monkeypatch):
    """Decisões 143 e 144: o aviso de dispensa não serve de modelo para licitação. A compra que só aparece pelo contrato vem sem a forma, e quem a diz é o edital."""
    class PorForma(PortalPorCompra):
        def __call__(self, url, maximo):
            numero = int(url.split("/compras/2026/")[1].split("/")[0])
            monkeypatch.setattr(entrega, "texto_pelo_pdfium", lambda corpo, passou_do_tempo: ("AVISO DE DISPENSA. " if numero < 4 else "EDITAL DE PREGÃO ELETRÔNICO. ") + TEXTO)
            return super().__call__(url, maximo)
    portal, todas = PorForma(*range(1, 11)), [*CHAVES, *SETE]
    r = adiantar(deposito, portal, reserva=SETE, forma="pregao_eletronico")
    assert [int(k[17:23]) for k in r["feitas"]] == [1, 2, 3, 4, 5, 6] and set(r["feitas"].values()) == {"entregue"}
    tem = lambda forma: entrega.conferidas(todas, forma=forma, deposito=deposito)["tem"]  # noqa: E731
    assert [tem("pregao_eletronico")[k] for k in todas[:6]] == [False] * 3 + [True] * 3 and [tem("dispensa")[k] for k in todas[:6]] == [True] * 3 + [False] * 3
    assert set(tem(None).values()) == {True} and set(tem(None)) == set(todas[:6])
    # quem pede dispensa depois já tem as 3, sem ir ao portal, e o clique entrega o texto de qualquer uma
    antes = len(portal.pedidos)
    assert set(adiantar(deposito, portal, reserva=SETE, forma="dispensa")["feitas"].values()) == {"ja_estava"} and len(portal.pedidos) == antes
    assert entrega.texto(CHAVES[0], deposito=deposito)["documento"]["forma"] == "dispensa"
    # a compra de que o portal informa a modalidade já passou na regra pela busca, e o que se lê no texto dela não a tira (25/12/2026)
    sabida = entrega.conferidas(todas[:6], forma="pregao_eletronico", com_a_forma=CHAVES[:1], deposito=deposito)["tem"]
    assert [sabida[k] for k in todas[:6]] == [True, False, False, True, True, True]
    assert len(adiantar(deposito, portal, reserva=SETE, forma="pregao_eletronico", com_a_forma=CHAVES[:1])["feitas"]) == 3


def test_quem_espera_a_vez_deixa_recado_e_a_reserva_cede(s3, deposito):
    """A fila de 10 compras de uma pessoa não segura as 3 primeiras de outra."""
    outra = [f"18457226000181-1-{n:06d}/2026" for n in (21, 22, 23)]

    class ComOutraPessoa(PortalPorCompra):
        def __call__(self, url, maximo):
            if len(self.pedidos) == 1:      # a outra página pede no meio das 3 primeiras desta
                assert adiantar(deposito, PortalPorCompra(), chaves=outra)["situacao"] == "sem_vez"
            return super().__call__(url, maximo)
    r = adiantar(deposito, ComOutraPessoa(9), reserva=SETE)
    assert r["situacao"] == "cedeu" and list(r["feitas"]) == CHAVES
    assert adiantar(deposito, PortalPorCompra(21), chaves=outra)["situacao"] == "preparadas"
    assert deposito.outra_espera("edital|" + "|".join(outra)) is False                         # o recado de quem já foi atendido não segura ele mesmo
    s3.envelhece(dep.RECADO, dep.VALIDADE_DO_RECADO_S + 1)
    assert list(adiantar(deposito, PortalPorCompra(9), reserva=SETE)["feitas"]) == [*CHAVES, *SETE]
    # a própria página, que pede de novo enquanto a dela roda, não se faz ceder
    assert deposito.pegar_a_vez("a") is True and deposito.pegar_a_vez("a") is False and deposito.outra_espera("a") is False and deposito.outra_espera("b") is True


# ---------- a segunda procura no adiantar e na conferidas (26/12/2026) ----------

PEDIDO = "material de limpeza para as escolas"


def _segunda(*numeros, chamadas=None):
    def segunda(pedido, nomes, comum, documento, forma, **mais):
        if chamadas is not None:
            chamadas.append((pedido, nomes, comum, set(mais["da_tela"])))
        return {"achadas": [{"chave": f"18457226000181-1-{n:06d}/2026", "objeto": f"limpeza {n}", "relacao": "igual", "forma": None} for n in numeros], "custo_usd": 0.0007}
    return segunda


def _conferidas(deposito, chaves=CHAVES, relacoes=("igual", "igual", "parecida"), **mais):
    return entrega.conferidas(chaves, "edital", cartoes=[[c, r] for c, r in zip(chaves[:3], relacoes, strict=False)], pedido=PEDIDO, deposito=deposito, **mais)


def test_a_segunda_procura_corre_quando_a_primeira_igual_nao_tem_e_abre_o_que_achou(deposito):
    chamadas = []
    portal = PortalPorCompra(20)
    r = adiantar(deposito, portal, documento="edital", reserva=SETE[:1], iguais=[*CHAVES, SETE[0]], pedido=PEDIDO, nomes=["limpeza"], segunda=_segunda(20, 21, chamadas=chamadas))
    assert r["situacao"] == "preparadas" and r["custo_do_modelo_usd"] == 0.0007 and chamadas == [(PEDIDO, ["limpeza"], None, {*CHAVES, SETE[0]})]
    assert r["feitas"][f"18457226000181-1-{20:06d}/2026"] == "entregue" and list(r["feitas"])[3] == SETE[0]      # a igual da reserva vem antes das da segunda
    c = _conferidas(deposito, [*CHAVES, SETE[0]])
    assert c["escolha"] == {"decidida": True, "chave": None}
    assert (c["segunda"]["situacao"], [a["chave"][17:23] for a in c["segunda"]["compras"]], c["segunda"]["abrindo"]) == ("pronta", ["000020"], 0)
    # uma volta nova não procura de novo
    adiantar(deposito, portal, documento="edital", pedido=PEDIDO, segunda=lambda *a, **k: pytest.fail("a segunda procura já foi feita"))


def test_a_segunda_procura_nao_corre_quando_a_primeira_igual_tem_e_nao_segura_a_escolha(deposito, s3):
    r = adiantar(deposito, PortalPorCompra(1, 2, 3), documento="edital", iguais=CHAVES[:2], pedido=PEDIDO, segunda=lambda *a, **k: pytest.fail("não precisava"))
    assert "custo_do_modelo_usd" not in r and _conferidas(deposito)["segunda"] == {"situacao": "nao_correu", "compras": [], "abrindo": 0}
    s3.guardados.clear()
    adiantar(deposito, PortalPorCompra(), documento="edital", iguais=[], pedido=PEDIDO, segunda=_segunda())      # nenhuma da tela é igual: ela começa na hora
    assert _conferidas(deposito, relacoes=("parecida",) * 3)["segunda"]["situacao"] == "pronta"


def test_a_segunda_procura_que_falha_nao_derruba_o_adiantar_e_volta_na_proxima(deposito):
    def quebra(*a, **k):
        raise RuntimeError("fora do ar")
    r = adiantar(deposito, PortalPorCompra(), documento="edital", iguais=[], pedido=PEDIDO, segunda=quebra)
    assert r["situacao"] == "preparadas" and _conferidas(deposito)["segunda"] == {"situacao": "pronta", "compras": [], "abrindo": 0}
    chamadas = []
    adiantar(deposito, PortalPorCompra(), documento="edital", iguais=[], pedido=PEDIDO, segunda=_segunda(20, chamadas=chamadas))
    assert len(chamadas) == 1


def test_a_escolha_nao_espera_a_reserva_e_a_que_ja_se_sabe_sem_o_documento_nao_se_abre_de_novo(deposito, s3):
    portal = PortalPorCompra(2)
    adiantar(deposito, portal, documento="edital", reserva=SETE, iguais=CHAVES)
    assert _conferidas(deposito, [*CHAVES, *SETE])["escolha"] == {"decidida": True, "chave": CHAVES[1]}
    s3.guardados = {k: v for k, v in s3.guardados.items() if k.startswith(dep.VISTOS)}      # outro dia: o texto sumiu, e o que se viu continua
    portal = PortalPorCompra(2)
    r = adiantar(deposito, portal, documento="edital", iguais=CHAVES)
    assert r["feitas"] == {CHAVES[0]: "ja_visto_sem", CHAVES[1]: "entregue", CHAVES[2]: "ja_visto_sem"} and len(portal.pedidos) == 2
