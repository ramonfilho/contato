"""O leitor lento dos contratos antigos do PNCP (carga_mapa/leitor_lento.py) e a vez do Portal (carga_mapa/vez.py), 14/12/2026.

Os testes rodam sem rede: o Portal é a FonteFalsa de test_carga_mapa, o armazém é uma pasta e o banco é o BancoMemoria.
Só o último teste usa o Postgres de teste, para conferir que a dúvida do contrato antigo fica fora do modelo forte.
"""
from __future__ import annotations

import inspect
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from carga_mapa import armazem as arm  # noqa: E402
from carga_mapa import compra, laco, pncp, vez  # noqa: E402
from carga_mapa import leitor_lento as lento  # noqa: E402
from carga_mapa import publicacao as leitor  # noqa: E402
from contato import classificacao_do_contrato as classificacao  # noqa: E402
from contato import db  # noqa: E402
from tests.test_carga_mapa import Corte, FonteFalsa, FonteQueAnda  # noqa: E402
from tests.test_contratos_pncp import contrato  # noqa: E402
from tests.test_duvidas_da_classificacao import CHAVES, HORA, _linha, con, linha_do_modelo, pedir_ao_banco  # noqa: E402, F401

TERRAFORM = Path(__file__).resolve().parent.parent / "carga_mapa" / "terraform"
INICIO = datetime(2026, 12, 14, 14, 0, 0)  # 14h de Brasília, fora das horas paradas
CFG = laco.Config(grava_publicacao=True, grava_contratos=True)
LIGADO = lento.Opcoes(ligado=True, paginas=20)
DIA_1, DIA_2, DIA_3 = "2022-01-01", "2022-01-02", "2022-01-03"


class BancoDoTeste(leitor.BancoMemoria):
    """O BancoMemoria com a consulta do histórico de execução: rodando traz o início de cada leitura das assinaturas."""

    def __init__(self) -> None:
        super().__init__()
        self.rodando: list[str] = []
        self.consultas: list[str] = []
        self.fora = False

    def consultar(self, sql: str) -> dict:
        self.consultas.append(sql)
        if self.fora:
            raise compra.CompraNaoGravada("a Lambda banco recusou consulta.ler")
        return {"colunas": ["inicio"], "linhas": [[inicio] for inicio in self.rodando]}


class FonteQueRecusa(FonteFalsa):
    """A FonteFalsa que devolve uma recusa (ou levanta um erro de rede) num pedido, ou dele em diante."""

    def __init__(self, itens: list[dict], no_pedido: int, resposta=(429, b""), sempre: bool = False) -> None:
        super().__init__(itens)
        self.no_pedido, self.resposta, self.sempre = no_pedido, resposta, sempre

    def __call__(self, url: str) -> tuple[int, bytes]:
        numero = len(self.urls) + 1
        if numero == self.no_pedido or (self.sempre and numero > self.no_pedido):
            self.urls.append(url)
            if isinstance(self.resposta, Exception):
                raise self.resposta
            return self.resposta
        return super().__call__(url)


def cliente_de(fonte, pode_pedir=lambda: None, dormidas: list[float] | None = None, tem_tempo=lambda: True):
    relogio = iter(range(10_000_000))
    return lento.ClienteLento(buscar=fonte, dormir=(dormidas if dormidas is not None else []).append,
                              relogio=lambda: next(relogio) * 0.001, pode_pedir=pode_pedir, tem_tempo=tem_tempo)


def periodo_curto(armazem, ate: str = DIA_3) -> None:
    """Grava o estado do leitor com um período de poucos dias, para o teste não andar os 4 anos."""
    arm.gravar_json(armazem, lento.CHAVE_DO_ESTADO, {**lento.estado_inicial(INICIO), "ate": ate})


def estado_de(armazem) -> dict:
    return arm.ler_json(armazem, lento.CHAVE_DO_ESTADO)


def rodar(fonte, armazem, banco, opcoes=LIGADO, agora=INICIO, **do_cliente) -> tuple[dict, lento.ClienteLento]:
    cliente = cliente_de(fonte, **do_cliente)
    resumo = lento.rodar(CFG, opcoes, cliente, armazem, banco, lambda: agora, registrar=lambda _: None)
    return resumo, cliente


def tres_dias() -> list[dict]:
    """O dia 1 com 1.200 contratos (3 páginas de 500), o dia 2 vazio e o dia 3 com 10."""
    return [contrato(n, DIA_1) for n in range(1200)] + [contrato(5000 + n, DIA_3) for n in range(10)]


# ---------- o período ----------

def test_o_periodo_vai_de_2022_ate_a_vespera_da_janela_de_365_dias_do_leitor_de_todo_dia():
    estado = lento.estado_inicial(INICIO)
    assert (estado["de"], estado["proximo"], estado["ate"]) == ("2022-01-01", "2022-01-01", "2025-12-13")
    mais_velho_da_janela = laco.dias_fechados(INICIO, laco.DIAS_CONFERIDOS_CONTRATOS)[-1]
    assert mais_velho_da_janela == date(2025, 12, 14) == date.fromisoformat(estado["ate"]) + timedelta(days=1)
    assert (date.fromisoformat(estado["ate"]) - date.fromisoformat(estado["de"])).days + 1 == 1443


def test_as_opcoes_vem_do_ambiente_e_a_chave_nasce_desligada():
    assert lento.opcoes_do_ambiente({}) == lento.Opcoes(ligado=False, paginas=20, horas_paradas=(6, 12))
    ligado = lento.opcoes_do_ambiente({"CARGA_LEITOR_LENTO": "1", "CARGA_LENTO_PAGINAS": "8",
                                       "CARGA_LENTO_HORAS_PARADAS": ""})
    assert ligado == lento.Opcoes(ligado=True, paginas=8, horas_paradas=None)


# ---------- a rodada ----------

def test_le_um_dia_por_vez_pelo_caminho_dos_contratos_guarda_onde_parou_e_se_desliga_no_fim(tmp_path):
    armazem, banco, fonte = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste(), FonteFalsa(tres_dias())
    periodo_curto(armazem)
    duas_paginas = lento.Opcoes(ligado=True, paginas=2)

    primeira, _ = rodar(fonte, armazem, banco, duas_paginas)
    assert (primeira["paginas"], primeira["contratos_gravados"], primeira["dias_lidos"]) == (2, 1000, 0)
    assert (primeira["dias_que_faltam"], primeira["dia_em_leitura"], primeira["pagina"]) == (3, DIA_1, 2)
    assert primeira["parou_por"] == "o teto de páginas da rodada" and primeira["recusas"] == 0

    segunda, _ = rodar(fonte, armazem, banco, duas_paginas)  # repete a página do cursor e lê a última do dia 1
    assert (segunda["contratos_gravados"], segunda["dias_lidos"], segunda["dias_que_faltam"]) == (200, 1, 2)
    assert estado_de(armazem)["proximo"] == DIA_2 and estado_de(armazem)["cursor"] is None

    vazio, cliente = rodar(fonte, armazem, banco, duas_paginas)  # o dia vazio custa 2 pedidos: a lista dele e a prova
    assert (vazio["dias_lidos"], vazio["contratos_gravados"], cliente.pedidos) == (1, 0, 2)

    terceira, cliente = rodar(fonte, armazem, banco, duas_paginas)  # o dia de 10 contratos
    assert (terceira["dias_lidos"], terceira["contratos_gravados"], cliente.pedidos) == (1, 10, 1)
    assert terceira["dias_que_faltam"] == 0 and terceira["terminou"] is True
    assert terceira["contratos_gravados_no_total"] == 1210 and terceira["dias_abaixo_do_total_do_portal"] == 0

    # os contratos entraram na tabela dos outros, com a etapa contrato, e cada dia tem a linha dele no registro
    assert len(banco.publicacoes) == 1210
    assert {p["etapa"] for p in banco.publicacoes.values()} == {leitor.ETAPA_CONTRATO}
    registro = {linha["dia"]: (linha["total_fonte"], linha["total_gravado"])
                for linha in banco.ler_leituras(leitor.FONTE, leitor.LISTA_CONTRATOS, DIA_1)}
    assert registro == {DIA_1: (1200, 1200), DIA_2: (0, 0), DIA_3: (10, 10)}
    assert len(armazem.listar("bruto/pncp/contratos/")) == 3  # o arquivo bruto de cada lote com contrato

    antes = len(fonte.urls)
    quarta, cliente = rodar(fonte, armazem, banco, duas_paginas)  # terminado, ele nunca mais pede
    assert (quarta["parou_por"], cliente.pedidos, len(fonte.urls)) == ("o período terminou", 0, antes)
    assert quarta["terminou"] is True and quarta["dias_que_faltam"] == 0


def test_a_chave_desligada_nao_pede_nada_e_nao_grava_estado(tmp_path):
    armazem, banco, fonte = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste(), FonteFalsa(tres_dias())
    resumo, cliente = rodar(fonte, armazem, banco, lento.Opcoes(ligado=False))
    assert resumo["ligado"] is False and resumo["parou_por"] == "a chave do leitor lento está desligada"
    assert cliente.pedidos == 0 and fonte.urls == [] and armazem.ler(lento.CHAVE_DO_ESTADO) is None
    assert resumo["dias_que_faltam"] == 1443  # o resumo diz o tamanho do período mesmo desligado


def test_o_resumo_da_rodada_sai_numa_linha_de_log_com_o_que_o_registro_da_nuvem_precisa(tmp_path):
    armazem, banco, linhas = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste(), []
    periodo_curto(armazem)
    lento.rodar(CFG, LIGADO, cliente_de(FonteFalsa(tres_dias())), armazem, banco, lambda: INICIO,
                registrar=linhas.append)
    resumo = json.loads(linhas[0])
    assert len(linhas) == 1 and resumo["leitor_lento"] == "contrato"
    assert {"dias_lidos", "dias_que_faltam", "recusas", "contratos_gravados", "pedidos", "parou_por",
            "dia_em_leitura", "pausa_s", "terminou", "ligado"} <= set(resumo)
    assert (resumo["dias_lidos"], resumo["dias_que_faltam"], resumo["contratos_gravados"]) == (3, 0, 1210)


# ---------- a recusa ----------

@pytest.mark.parametrize("resposta, motivo", [((429, b""), "HTTP 429"), ((403, b""), "HTTP 403"),
                                               ((200, b"<html>bloqueio</html>"), "HTTP 200 sem JSON")])
def test_para_na_primeira_recusa_sem_nova_tentativa_e_a_rodada_seguinte_continua_de_onde_parou(tmp_path, resposta, motivo):
    armazem, banco = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste()
    periodo_curto(armazem, ate=DIA_1)
    fonte = FonteQueRecusa(tres_dias(), no_pedido=2, resposta=resposta)

    resumo, cliente = rodar(fonte, armazem, banco)
    assert (cliente.pedidos, len(fonte.urls)) == (2, 2)  # o pedido recusado não é repetido
    assert (resumo["recusas"], resumo["contratos_gravados"], resumo["dias_lidos"]) == (1, 500, 0)
    assert f"recusa {motivo}" in resumo["parou_por"] and resumo["erros"] == []
    estado = estado_de(armazem)
    assert (estado["cursores"][DIA_1]["pagina"], estado["recusas_seguidas"], estado["pausa_s"]) == (1, 1, 10.0)
    assert estado["descansa_ate"] is None  # a primeira recusa só dobra a pausa, e a rodada seguinte tenta

    depois, _ = rodar(fonte, armazem, banco, agora=INICIO + timedelta(hours=1))
    assert (depois["contratos_gravados"], depois["dias_lidos"], depois["terminou"]) == (700, 1, True)
    assert depois["pausa_s"] == 10.0 and estado_de(armazem)["recusas_seguidas"] == 0  # a pausa não cai sozinha
    assert len(banco.publicacoes) == 1200 and depois["recusas_no_total"] == 1


def test_a_recusa_seguida_dobra_a_pausa_ate_o_teto_e_faz_o_leitor_pular_rodadas(tmp_path):
    armazem, banco = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste()
    periodo_curto(armazem)
    fonte = FonteQueRecusa(tres_dias(), no_pedido=0, sempre=True)  # o Portal recusa todo pedido

    rodar(fonte, armazem, banco)
    segunda, _ = rodar(fonte, armazem, banco, agora=INICIO + timedelta(hours=1))
    assert (segunda["pausa_s"], segunda["recusas_no_total"]) == (20.0, 2)
    assert segunda["descansa_ate"] == "2026-12-14T16:55:00"  # 2 horas contadas do começo da rodada, menos 5 minutos
    pedidos = len(fonte.urls)

    pulada, cliente = rodar(fonte, armazem, banco, agora=INICIO + timedelta(hours=2))
    assert cliente.pedidos == 0 and len(fonte.urls) == pedidos and pulada["parou_por"].startswith("descanso")

    terceira, cliente = rodar(fonte, armazem, banco, agora=INICIO + timedelta(hours=3))
    assert cliente.pedidos == 1 and terceira["pausa_s"] == 40.0
    assert terceira["descansa_ate"] == "2026-12-14T20:55:00"  # 4 horas depois da terceira recusa seguida
    assert lento.descanso(INICIO, 9) == INICIO + timedelta(hours=24) - timedelta(minutes=5)
    for _ in range(4):
        estado = estado_de(armazem)
        arm.gravar_json(armazem, lento.CHAVE_DO_ESTADO, {**estado, "descansa_ate": None})
        ultima, _ = rodar(fonte, armazem, banco)
    assert ultima["pausa_s"] == lento.PAUSA_MAXIMA_S == 60.0


def test_a_queda_de_rede_para_a_rodada_sem_contar_como_recusa_e_guarda_o_que_leu(tmp_path):
    armazem, banco = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste()
    periodo_curto(armazem)
    fonte = FonteQueRecusa(tres_dias(), no_pedido=2, resposta=TimeoutError("tempo esgotado"))
    resumo, cliente = rodar(fonte, armazem, banco)
    assert (cliente.pedidos, resumo["recusas"], resumo["contratos_gravados"]) == (2, 0, 500)
    assert "TimeoutError" in resumo["parou_por"] and estado_de(armazem)["pausa_s"] == lento.PAUSA_S
    erro_500, cliente = rodar(FonteQueRecusa(tres_dias(), no_pedido=1, resposta=(503, b"")), armazem, banco)
    assert (cliente.pedidos, erro_500["recusas"]) == (1, 0) and "HTTP 503" in erro_500["parou_por"]


def test_o_banco_que_recusa_a_gravacao_vira_erro_da_rodada(tmp_path):
    class BancoQueRecusa(BancoDoTeste):
        def gravar_publicacoes(self, lista):
            raise leitor.PublicacaoNaoGravada("a Lambda banco recusou publicacoes.gravar")

    armazem = arm.ArmazemPasta(str(tmp_path))
    periodo_curto(armazem)
    resumo, _ = rodar(FonteFalsa(tres_dias()), armazem, BancoQueRecusa())
    assert resumo["erros"] and resumo["parou_por"] == "o banco recusou a gravação"
    assert estado_de(armazem)["proximo"] == DIA_1 and estado_de(armazem)["cursor"] is None  # nada andou sem gravar


# ---------- o dia que o Portal não entrega (25/12/2026) ----------

class PortalComDiaRuim:
    """A FonteFalsa que devolve a resposta ruim nos pedidos de certos dias. fora diz as horas em que ele não responde a nada."""

    def __init__(self, itens: list[dict], ruins: dict[str, object], a_partir_da_pagina: int = 1) -> None:
        self.fonte, self.ruins, self.a_partir_da_pagina, self.dias = FonteFalsa(itens), ruins, a_partir_da_pagina, []
        self.fora = False

    def __call__(self, url: str) -> tuple[int, bytes]:
        campos = dict(par.split("=") for par in url.split("?")[1].split("&"))
        dia = f"{campos['dataInicial'][:4]}-{campos['dataInicial'][4:6]}-{campos['dataInicial'][6:]}"
        self.dias.append(dia)
        resposta = TimeoutError("tempo esgotado") if self.fora else (
            self.ruins.get(dia) if int(campos["pagina"]) >= self.a_partir_da_pagina else None)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta or self.fonte(url)

    def pedidos(self) -> list[str]:
        """Os dias pedidos desde a última pergunta, sem repetir os seguidos."""
        dias, self.dias = self.dias, []
        return [dia for n, dia in enumerate(dias) if n == 0 or dias[n - 1] != dia]


def dias_de(quantos: int, contratos: int = 3) -> list[dict]:
    return [contrato(100 * dia + n, (date(2022, 1, 1) + timedelta(days=dia)).isoformat()) for dia in range(quantos) for n in range(contratos)]


@pytest.mark.parametrize("ruim, motivo", [((403, b""), "recusa HTTP 403"), ((500, b""), "HTTP 500"), ((429, b""), "recusa HTTP 429"),
                                          (TimeoutError("tempo esgotado"), "TimeoutError"), ((200, b"<html>bloqueio</html>"), "HTTP 200 sem JSON")])
@pytest.mark.parametrize("horas_entre_rodadas", [1, 24])
def test_o_primeiro_dia_recusado_em_toda_rodada_nao_segura_os_de_tras_e_volta_no_fim(tmp_path, ruim, motivo, horas_entre_rodadas):
    armazem, banco, portal = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste(), PortalComDiaRuim(dias_de(3), {DIA_1: ruim})
    periodo_curto(armazem)
    sempre = lento.Opcoes(ligado=True, paginas=20, horas_paradas=None)

    def rodada(numero: int) -> dict:
        return rodar(portal, armazem, banco, sempre, agora=INICIO + timedelta(hours=horas_entre_rodadas * numero))[0]

    primeira = rodada(0)
    assert portal.pedidos() == [DIA_1] and motivo in primeira["parou_por"] and primeira["dias_lidos"] == 0
    segunda = rodada(1)  # antes de 25/12/2026 toda rodada parava no dia 1, e os dias 2 e 3 nunca eram lidos
    # O recusado volta 20 horas depois, logo que a rodada lê um dia. A recusa que fala do robô para a rodada até na segunda vez.
    do_robo = horas_entre_rodadas == 24 and motivo in ("recusa HTTP 429", "HTTP 200 sem JSON")
    assert portal.pedidos() == ([DIA_2, DIA_3, DIA_1] if horas_entre_rodadas == 1 else [DIA_2, DIA_1] if do_robo else [DIA_2, DIA_1, DIA_3])
    depois = list(map(rodada, range(2, 6 * 24 // horas_entre_rodadas)))
    assert len(banco.publicacoes) == 6 and estado_de(armazem)["proximo"] == "2022-01-04"
    avisos = [resumo["aviso"] for resumo in (segunda, *depois) if resumo.get("aviso")]
    assert len(avisos) == lento.RODADAS_DO_AVISO == 2 and "2022-01-01 (o portal recusou 2 vezes" in avisos[0]  # o alarme pede 2 em 3
    assert set(depois[-1]["dias_recusados"]) == {DIA_1} and depois[-1]["dias_que_faltam"] == 1 and depois[-1]["terminou"] is False
    portal.ruins = {}
    volta = rodar(portal, armazem, banco, sempre, agora=INICIO + timedelta(days=30))[0]
    assert volta["terminou"] is True and len(banco.publicacoes) == 9 and estado_de(armazem)["recusados"] == {}


def test_o_dia_que_cai_no_meio_continua_da_pagina_em_que_parou(tmp_path):
    armazem, banco = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste()
    portal = PortalComDiaRuim(tres_dias(), {DIA_1: (500, b"")}, a_partir_da_pagina=2)  # o dia 1 tem 3 páginas, e a 2 cai
    periodo_curto(armazem)
    primeira = rodar(portal, armazem, banco)[0]
    assert (primeira["contratos_gravados"], estado_de(armazem)["cursores"][DIA_1]["pagina"]) == (500, 1)
    portal.ruins = {}
    segunda = rodar(portal, armazem, banco, agora=INICIO + timedelta(hours=1))[0]
    assert segunda["terminou"] is True and len(banco.publicacoes) == 1210 and segunda["contratos_gravados"] == 710
    assert (estado_de(armazem)["cursores"], estado_de(armazem)["abaixo"]) == ({}, [])


def test_a_queda_de_17_horas_de_19_12_2026_nao_poe_dia_nenhum_na_lista_nem_avisa_ninguem(tmp_path):
    """Cada rodada da queda parou num dia novo. Com o Portal de volta, todos são lidos, e o leitor termina com o período inteiro."""
    armazem, banco, portal = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste(), PortalComDiaRuim(dias_de(60), {})
    periodo_curto(armazem, ate="2022-03-01")
    comeco, avisos = datetime(2026, 12, 19, 12, 44), []
    for hora in range(72):
        agora = comeco + timedelta(hours=hora)
        portal.fora = hora < 17
        avisos.append(rodar(portal, armazem, banco, lento.Opcoes(ligado=True, paginas=5), agora=agora)[0].get("aviso"))
        if hora == 16:
            assert len(estado_de(armazem)["recusados"]) == 17
    assert avisos == [None] * 72 and estado_de(armazem)["terminou_em"]
    assert len(banco.publicacoes) == 180 and estado_de(armazem)["recusados"] == {}


def test_o_dia_que_ficou_sem_a_vez_do_portal_nao_conta_como_recusado(tmp_path):
    armazem, banco = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste()
    periodo_curto(armazem)
    resumo, cliente = rodar(FonteFalsa(tres_dias()), armazem, banco, pode_pedir=lambda: ("outro leitor está lendo", False))
    assert (cliente.pedidos, resumo["parou_por"]) == (0, "outro leitor está lendo")
    assert (estado_de(armazem)["recusados"], estado_de(armazem)["proximo"]) == ({}, DIA_1)


def test_o_estado_guardado_antes_de_25_12_2026_continua_valendo(tmp_path):
    armazem, banco = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste()
    antigo = {campo: valor for campo, valor in lento.estado_inicial(INICIO).items() if campo not in ("recusados", "cursores", "aviso")}
    arm.gravar_json(armazem, lento.CHAVE_DO_ESTADO, {**antigo, "ate": DIA_3})
    assert rodar(FonteFalsa(tres_dias()), armazem, banco)[0]["terminou"] is True


def test_a_funcao_termina_com_erro_quando_um_dia_entra_na_lista_dos_recusados(monkeypatch):
    class Contexto:
        def get_remaining_time_in_millis(self) -> int:
            return 900_000

    monkeypatch.setitem(sys.modules, "boto3", type("Boto3", (), {"client": staticmethod(lambda nome: None)}))
    monkeypatch.setenv("CARGA_BALDE", "balde-de-teste")
    monkeypatch.setenv("CARGA_FUNCAO_BANCO", "banco-de-teste")
    monkeypatch.setattr(lento.arm, "ArmazemS3", lambda balde: None)
    resumo = {"erros": [], "contratos_lidos": 7, "contratos_gravados": 7}
    monkeypatch.setattr(lento, "rodar", lambda *a, **k: resumo)
    assert lento.handler.__wrapped__({}, Contexto()) == resumo
    resumo["aviso"] = "1 item da fila foi para a lista dos recusados"
    with pytest.raises(RuntimeError, match="lista dos recusados") as erro:
        lento.handler.__wrapped__({}, Contexto())
    assert erro.value.resultado_da_rodada is resumo


# ---------- o robô: a identificação e a pausa ----------

def _fora_do_banco(fonte: FonteFalsa, banco: BancoDoTeste) -> list[str]:
    return [i["numeroControlePNCP"] for i in fonte.itens if ("pncp", i["numeroControlePNCP"]) not in banco.publicacoes]


def test_achado_a5_uma_resposta_vazia_por_engano_nao_pula_o_dia_dos_contratos_antigos(tmp_path):
    armazem, banco, fonte = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste(), FonteQueAnda(tres_dias(), vazias={1})
    periodo_curto(armazem)
    primeira, _ = rodar(fonte, armazem, banco)
    assert primeira["dias_lidos"] == 0 and "vazia" in primeira["parou_por"]
    segunda, _ = rodar(fonte, armazem, banco)
    assert segunda["terminou"] is True and _fora_do_banco(fonte, banco) == []


def test_achado_a5_o_mes_inteiro_vazio_e_falha_do_portal_e_o_leitor_nao_passa_do_dia(tmp_path):
    armazem, banco, fonte = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste(), FonteFalsa([])
    periodo_curto(armazem)
    for _ in range(3):
        resumo, cliente = rodar(fonte, armazem, banco)
        assert (resumo["dias_lidos"], cliente.pedidos) == (0, 2) and "nos 30 dias seguintes" in resumo["parou_por"]
    assert banco.leituras == {}


@pytest.mark.parametrize("depois_da_pagina", [1, 2])  # o contrato 900, da página 2, sai antes ou depois de ser lido
def test_achado_a7_o_contrato_antigo_excluido_durante_a_leitura_nao_deixa_outro_fora_do_banco(tmp_path, depois_da_pagina):
    fonte = FonteQueAnda([contrato(n, DIA_1) for n in range(2100)],
                         lambda f: f.itens.pop(900) if len(f.itens) == 2100 and len(f.urls) == depois_da_pagina else None)
    armazem, banco = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste()
    periodo_curto(armazem, ate=DIA_1)
    resumo, _ = rodar(fonte, armazem, banco)
    assert len(fonte.itens) == 2099 and _fora_do_banco(fonte, banco) == []
    # quando o excluído nunca foi lido a conta do dia não bate de primeira, e o dia é relido uma vez do começo
    assert resumo["terminou"] is True and resumo["dias_abaixo_do_total_do_portal"] == 0


def test_o_robo_usa_o_pedido_identificado_do_leitor_e_espera_5_segundos_entre_um_pedido_e_o_seguinte(tmp_path):
    assert lento.ClienteLento()._buscar is pncp.buscar_contratos  # o mesmo pedido, com o User-Agent do leitor
    assert "User-Agent" in inspect.getsource(pncp.buscar_http) and pncp.USER_AGENT.startswith("carga-mapa/")
    assert lento.PAUSA_S > pncp.ESPERA_ENTRE_PEDIDOS_S
    armazem, dormidas = arm.ArmazemPasta(str(tmp_path)), []
    periodo_curto(armazem)
    _, cliente = rodar(FonteFalsa(tres_dias()), armazem, BancoDoTeste(), dormidas=dormidas)
    assert cliente.pedidos == 6 and len(dormidas) == 5 and all(4.9 < pausa <= 5.0 for pausa in dormidas)


# ---------- a vez do Portal ----------

def test_a_vez_segura_enquanto_o_outro_leitor_le_e_perto_da_rodada_seguinte_dele(tmp_path):
    armazem = arm.ArmazemPasta(str(tmp_path))
    de_15, leitores = vez.LEITOR_DE_15_MINUTOS, {vez.LEITOR_DE_15_MINUTOS: True, "outro": False}

    def segura(minuto: int, segundo: int = 0) -> str | None:
        return vez.quem_segura(armazem, INICIO + timedelta(minutes=minuto, seconds=segundo), 90, leitores)

    assert "ainda não registrou" in segura(0)  # o leitor obrigatório sem registro segura, e o outro sem registro não
    vez.entrar(armazem, de_15, INICIO, limite_s=600, intervalo_s=900)
    assert "está lendo desde 2026-12-14T14:00:00" in segura(5)
    assert segura(10, 1) is None  # a rodada que morreu sem gravar o fim deixa de segurar no limite da função
    vez.sair(armazem, de_15, INICIO + timedelta(seconds=30))
    assert segura(1) is None and segura(13, 29) is None  # livre do fim da rodada até 90 s antes da seguinte
    assert "começa às 2026-12-14T14:15:00" in segura(13, 31)
    assert "começa às" in segura(20)  # a rodada seguinte atrasada continua segurando
    assert segura(45, 1) is None  # 2 intervalos sem rodada nova: o relógio do outro leitor está parado
    vez.entrar(armazem, "outro", INICIO, limite_s=900)  # leitor sem intervalo fixo só segura enquanto lê
    assert "o outro está lendo" in segura(1)
    vez.sair(armazem, "outro", INICIO + timedelta(seconds=50))
    assert segura(1) is None


def test_o_registro_da_vez_fecha_mesmo_quando_a_rodada_cai_e_nunca_derruba_o_leitor(tmp_path):
    armazem = arm.ArmazemPasta(str(tmp_path))
    with pytest.raises(RuntimeError), vez.do_leitor(armazem, "leitor", lambda: INICIO, 600, 900):
        raise RuntimeError("a rodada caiu")
    registro = arm.ler_json(armazem, vez.chave("leitor"))
    assert registro["terminou"] == registro["comecou"] == "2026-12-14T14:00:00" and registro["intervalo_s"] == 900

    class ArmazemFora:
        def gravar(self, chave, conteudo):
            raise OSError("S3 fora")

        def ler(self, chave):
            raise OSError("S3 fora")

    with vez.do_leitor(ArmazemFora(), "leitor", lambda: INICIO, 600):
        pass  # o S3 fora não vira erro do leitor
    assert "não abriu" in vez.quem_segura(ArmazemFora(), INICIO, 90, {"leitor": False})


def test_os_dois_leitores_de_intervalo_fixo_gravam_a_vez_na_entrada_da_rodada():
    assert "vez.do_leitor(armazem, vez.LEITOR_DE_15_MINUTOS" in inspect.getsource(laco.handler)
    assert "vez.do_leitor(armazem, LEITOR_OUTRAS" in inspect.getsource(laco.handler_outras_modalidades)
    assert set(lento.LEITORES_QUE_SEGURAM) == {vez.LEITOR_DE_15_MINUTOS, laco.LEITOR_OUTRAS}
    assert lento.LEITORES_QUE_SEGURAM[vez.LEITOR_DE_15_MINUTOS] is True
    assert laco.intervalo_do_ambiente({"CARGA_INTERVALO_S": "900"}) == 900
    assert laco.intervalo_do_ambiente({}) is None and laco.intervalo_do_ambiente({"CARGA_INTERVALO_S": ""}) is None
    assert laco.limite_da_funcao_s(None) == 900
    assert lento.FOLGA_S > pncp.LIMITE_CONTRATOS_S  # nenhum pedido de 55 s fica no ar quando o outro leitor acorda


def test_o_cliente_espera_a_vez_do_outro_leitor_e_nao_pede_quando_nao_vale_esperar():
    fonte, dormidas = FonteFalsa([contrato(1, DIA_1)]), []
    respostas = iter([("o leitor_de_15_minutos está lendo", True), ("o leitor_de_15_minutos está lendo", True), None])
    cliente = cliente_de(fonte, pode_pedir=lambda: next(respostas), dormidas=dormidas)
    pagina = cliente.pagina(pncp.ROTA_CONTRATOS, "20220101", 0, 1)
    assert len(pagina.itens) == 1 and cliente.esperas == 2 and dormidas == [20.0, 20.0] and len(fonte.urls) == 1

    parado = cliente_de(fonte, pode_pedir=lambda: ("a leitura diária das assinaturas está rodando", False))
    with pytest.raises(lento.SemVez):
        parado.pagina(pncp.ROTA_CONTRATOS, "20220101", 0, 1)
    assert parado.pedidos == 0 and len(fonte.urls) == 1 and "assinaturas" in parado.sem_vez

    sem_tempo = cliente_de(fonte, pode_pedir=lambda: ("o leitor_de_15_minutos está lendo", True),
                           tem_tempo=lambda: False)
    with pytest.raises(lento.SemVez):
        sem_tempo.pagina(pncp.ROTA_CONTRATOS, "20220101", 0, 1)
    assert sem_tempo.pedidos == 0 and sem_tempo.esperas == 0


def test_a_rodada_nao_pede_com_outro_leitor_pedindo_nem_na_hora_parada(tmp_path):
    armazem, banco, fonte = arm.ArmazemPasta(str(tmp_path)), BancoDoTeste(), FonteFalsa(tres_dias())
    periodo_curto(armazem)
    agora = INICIO + timedelta(minutes=5)

    def tenta(quando: datetime = agora, opcoes: lento.Opcoes = LIGADO) -> tuple[dict, lento.ClienteLento]:
        return rodar(fonte, armazem, banco, opcoes, agora=quando,
                     pode_pedir=lambda: lento.motivo_para_nao_pedir(opcoes, armazem, banco, quando),
                     tem_tempo=lambda: True)

    # 1- o leitor de 15 minutos ainda não registrou rodada: o leitor lento não pede
    sem_registro = lento.motivo_para_nao_pedir(LIGADO, armazem, banco, agora)
    assert sem_registro is not None and sem_registro[1] is True and "ainda não registrou" in sem_registro[0]
    vez.entrar(armazem, vez.LEITOR_DE_15_MINUTOS, INICIO, limite_s=600, intervalo_s=900)
    vez.sair(armazem, vez.LEITOR_DE_15_MINUTOS, INICIO + timedelta(seconds=30))

    # 2- a leitura diária das assinaturas está rodando: nenhum pedido sai, e a rodada diz o motivo
    banco.rodando = ["2026-12-14T13:50:00-03:00"]
    resumo, cliente = tenta()
    assert cliente.pedidos == 0 and fonte.urls == [] and "assinaturas está rodando" in resumo["parou_por"]
    assert lento.JOB_DAS_ASSINATURAS in banco.consultas[0] and "estado = 'rodando'" in banco.consultas[0]

    # 3- o banco não respondeu se ela está rodando: o leitor também não pede
    banco.rodando, banco.fora = [], True
    resumo, cliente = tenta()
    assert cliente.pedidos == 0 and "o banco não disse" in resumo["parou_por"]

    # 4- a hora parada, pela hora de Brasília
    banco.fora = False
    resumo, cliente = tenta(datetime(2026, 12, 15, 7, 0, 0))
    assert cliente.pedidos == 0 and resumo["parou_por"] == "hora parada, das 6 às 12 de Brasília"
    assert lento.hora_parada(LIGADO, datetime(2026, 12, 15, 5, 59)) is False
    assert lento.hora_parada(LIGADO, datetime(2026, 12, 15, 12, 0)) is False

    # 5- a linha "rodando" de mais de 3 horas é de uma leitura que morreu, e não segura
    banco.rodando = ["2026-12-14T10:00:00-03:00"]
    resumo, cliente = tenta()
    assert cliente.pedidos == 6 and resumo["terminou"] is True and resumo["esperas_pela_vez"] == 0
    assert len(banco.consultas) >= 5  # a pergunta é feita antes de cada pedido


# ---------- a nuvem ----------

def test_o_terraform_cria_o_leitor_lento_com_relogio_proprio_e_chave():
    lento_tf = (TERRAFORM / "leitor_lento.tf").read_text(encoding="utf-8")
    funcao = re.search(r'resource "aws_lambda_function" "leitor_lento" \{(.+?)\n\}', lento_tf, re.DOTALL).group(1)
    assert 'command = ["carga_mapa.leitor_lento.handler"]' in funcao and re.search(r"timeout\s*=\s*900\b", funcao)
    assert "image_uri     = var.imagem_laco_uri" in funcao  # a mesma imagem do leitor
    assert 'CARGA_LEITOR_LENTO = local.leitor_lento_ligado ? "1" : "0"' in funcao
    assert "CARGA_LENTO_PAGINAS = tostring(var.paginas_leitor_lento_contratos)" in funcao
    assert "CARGA_LENTO_HORAS_PARADAS = var.horas_paradas_leitor_lento_contratos" in funcao
    relogio = re.search(r'resource "aws_scheduler_schedule" "leitor_lento" \{(.+?)\n\}', lento_tf, re.DOTALL).group(1)
    assert "schedule_expression = var.horario_leitor_lento_contratos" in relogio
    assert 'state               = local.leitor_lento_ligado ? "ENABLED" : "DISABLED"' in relogio
    assert "maximum_retry_attempts = 0" in relogio
    assert "leitor_lento_ligado = var.leitor_lento_contratos_ligado && var.grava_contratos" in lento_tf
    # 22/12/2026 (Decisão 80, registro 1179): todo programa agendado tem alarme, e o leitor lento ganhou o dele, que
    # liga com 2 das últimas 3 rodadas com erro. Antes ele ficava sem alarme porque o resumo da rodada já ia ao log.
    alarme = re.search(r'resource "aws_cloudwatch_metric_alarm" "leitor_lento_com_erro" \{(.+?)\n\}', lento_tf,
                       re.DOTALL).group(1)
    assert "FunctionName = aws_lambda_function.leitor_lento[0].function_name" in alarme
    assert re.search(r"evaluation_periods\s*=\s*3\b", alarme) and re.search(r"datapoints_to_alarm\s*=\s*2\b", alarme)
    variaveis = (TERRAFORM / "variables.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "leitor_lento_contratos_ligado" \{[^}]*type\s*=\s*bool', variaveis, re.DOTALL)
    assert re.search(r'variable "horario_leitor_lento_contratos" \{[^}]*default\s*=\s*"rate\(1 hour\)"', variaveis,
                     re.DOTALL)
    assert re.search(r'variable "paginas_leitor_lento_contratos" \{[^}]*default\s*=\s*20\b', variaveis, re.DOTALL)
    assert re.search(r'variable "horas_paradas_leitor_lento_contratos" \{[^}]*default\s*=\s*"6-12"', variaveis,
                     re.DOTALL)
    laco_tf = (TERRAFORM / "laco.tf").read_text(encoding="utf-8")
    assert re.search(r"leitor_lento\s+= aws_lambda_function\.leitor_lento\[0\]\.function_name", laco_tf)
    assert "aws_lambda_function.leitor_lento[0].arn" in laco_tf  # o papel do relógio chama a função
    assert "CARGA_INTERVALO_S = tostring(var.intervalo_pncp_minutos * 60)" in laco_tf
    outras_tf = (TERRAFORM / "outras_modalidades.tf").read_text(encoding="utf-8")
    assert 'CARGA_INTERVALO_S = var.horario_pregao_concorrencia_inexigibilidade == "rate(1 hour)" ? "3600" : ""' in outras_tf
    assert lento.MARGEM_MS == 90_000 and lento.PAGINAS_POR_RODADA == 20


def test_toda_funcao_que_usa_o_papel_dos_leitores_pode_escrever_no_grupo_de_log_dela_e_so_nos_grupos_listados():
    """14/12/2026: a primeira rodada do leitor lento gravou 410 contratos e deixou o grupo de log com 0 fluxos, porque
    o papel dos leitores não listava o grupo dele. A função nova que usar o papel sem a linha do log reprova aqui."""
    funcoes = set()
    for arquivo in sorted(TERRAFORM.glob("*.tf")):
        texto = arquivo.read_text(encoding="utf-8")
        for nome, corpo in re.findall(r'resource "aws_lambda_function" "(\w+)" \{(.+?)\n\}', texto, re.DOTALL):
            if re.search(r"role\s*=\s*aws_iam_role\.laco\.arn", corpo):
                funcoes.add(nome)
                assert f"depends_on = [aws_cloudwatch_log_group.{nome}," in corpo  # o grupo de log tem o nome da função
    assert "leitor_lento" in funcoes and len(funcoes) == 6
    laco_tf = (TERRAFORM / "laco.tf").read_text(encoding="utf-8")
    log = re.search(r'sid\s*=\s*"Log"(.+?)\n  \}', laco_tf, re.DOTALL).group(1)
    assert 'actions = ["logs:CreateLogStream", "logs:PutLogEvents"]' in log  # só criar o fluxo e escrever a linha
    grupos = set(re.findall(r'"\$\{aws_cloudwatch_log_group\.(\w+)\.arn\}:\*"', log))
    assert grupos == funcoes  # um grupo por função do papel, e nenhum curinga
    assert "*" not in re.sub(r'\.arn\}:\*"', "", re.sub(r"#[^\n]*", "", log))


def test_o_leitor_lento_grava_a_propria_rodada_na_vez_do_portal_e_nunca_espera_por_ela(tmp_path):
    fonte = inspect.getsource(lento.handler)
    assert "vez.do_leitor(armazem, vez.LEITOR_LENTO, evento.agora_brasilia, laco.limite_da_funcao_s(contexto)" in fonte
    assert "if opcoes.ligado else contextlib.nullcontext()" in fonte  # desligado, não grava nada
    assert vez.LEITOR_LENTO not in lento.LEITORES_QUE_SEGURAM  # o registro dele não segura a vez dele mesmo
    armazem = arm.ArmazemPasta(tmp_path)
    with vez.do_leitor(armazem, vez.LEITOR_LENTO, lambda: INICIO, 900, 3600):
        dentro = arm.ler_json(armazem, vez.chave(vez.LEITOR_LENTO))
        assert dentro["comecou"] == INICIO.isoformat(timespec="seconds") and dentro["terminou"] is None
        # com a rodada do leitor lento aberta, a vez dos outros dois continua sendo a única coisa que ele confere
        vez.entrar(armazem, vez.LEITOR_DE_15_MINUTOS, INICIO - timedelta(minutes=5), 600, 900)
        vez.sair(armazem, vez.LEITOR_DE_15_MINUTOS, INICIO - timedelta(minutes=4))
        assert vez.quem_segura(armazem, INICIO, lento.FOLGA_S, lento.LEITORES_QUE_SEGURAM) is None
    fora = arm.ler_json(armazem, vez.chave(vez.LEITOR_LENTO))
    assert fora["terminou"] == INICIO.isoformat(timespec="seconds") and fora["intervalo_s"] == 3600
    assert vez.chave(vez.LEITOR_LENTO) == "estado/portal_em_uso/leitor_lento_contratos.json"
    lento_tf = (TERRAFORM / "leitor_lento.tf").read_text(encoding="utf-8")
    assert 'CARGA_INTERVALO_S = var.horario_leitor_lento_contratos == "rate(1 hour)" ? "3600" : ""' in lento_tf


# ---------- o modelo forte fica fora do contrato antigo (Postgres de teste) ----------

def test_a_duvida_do_contrato_antigo_fica_fora_do_modelo_forte_e_a_da_leitura_diaria_continua(con):  # noqa: F811
    assert classificacao.PRIMEIRO_DIA_DA_LEITURA_DIARIA == "2025-12-10"
    classificacao.gravar(con, [linha_do_modelo(CHAVES[0], origem="modelo_da_nuvem"),
                               linha_do_modelo(CHAVES[1], origem="modelo_da_nuvem")], agora=HORA)
    with db.escrever(con):  # o primeiro contrato é do leitor lento, e o segundo é do primeiro dia da leitura diária
        for chave, publicada_em in ((CHAVES[0], "2025-12-09T23:59:59-03:00"), (CHAVES[1], "2025-12-10T00:00:00-03:00")):
            con.execute("UPDATE publicacao SET etapa = 'contrato', publicada_em = %s WHERE chave_origem = %s",
                        (publicada_em, chave))
    pedir = pedir_ao_banco(con)
    fila = pedir({"op": "classificacoes.duvidas_para_o_modelo_forte"})
    assert fila["duvidas_sem_segunda_leitura"] == 1 and [p["chave_origem"] for p in fila["pares"]] == [CHAVES[1]]
    abertas = pedir({"op": "classificacoes.duvidas_abertas"})
    assert (abertas["total"], abertas["esperam_o_modelo_forte"], abertas["antigas_fora_do_modelo_forte"]) == (0, 1, 1)
    assert abertas["duvidas"] == []  # o e-mail das dúvidas só leva o que o modelo forte leu
    assert _linha(con, CHAVES[0])["em_duvida"] == 1  # o contrato antigo continua em dúvida


@pytest.mark.parametrize("modo", ["queda", "banco", "morte"])
def test_a_rodada_cortada_guarda_a_subida_e_o_dia_e_relido(modo, tmp_path):
    fonte = FonteFalsa([contrato(n, DIA_1) for n in range(2600)])  # 6 páginas de 500
    corte = Corte(fonte, modo)
    armazem, banco = corte.armazem(tmp_path), corte.recusa_no(BancoDoTeste())
    periodo_curto(armazem, DIA_1)

    def rodada(paginas: int = 20) -> dict:
        return rodar(corte, armazem, banco, lento.Opcoes(ligado=True, paginas=paginas))[0]

    rodada(2)  # para no meio da lista
    assert not estado_de(armazem)["cursor"]["subiu"]
    corte.roda(rodada)
    # a queda do Portal tira o dia da frente com o cursor dele, e nos outros dois cortes ele continua na frente
    ponto = estado_de(armazem)["cursores"][DIA_1] if modo == "queda" else estado_de(armazem)["cursor"]
    assert ponto["subiu"] and ponto["maior"] == 2601
    ultima = rodada()
    assert estado_de(armazem)["abaixo"] == [] and estado_de(armazem)["terminou_em"]
    assert len(banco.publicacoes) == 2601  # o dia foi relido do começo, com o contrato que entrou
    assert ultima["declarados"] == {"20220101": [2600, 2600]}
