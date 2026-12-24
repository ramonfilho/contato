"""Os leitores do portal federal que rodam fora da rede privada e gravam pela função do banco do piloto (terceiro pacote, 18/12/2026).

O portal é simulado com as respostas gravadas de verdade em 18/12/2026 (tests/fixtures/portal_orgao/): nenhuma chamada à rede.
A função do banco do piloto é a de verdade (compras_banco.executar) sobre o Postgres de teste, então cada prova passa pelo mesmo
caminho da nuvem: leitor, pedido em JSON, validação da operação e gravação."""
from __future__ import annotations

import copy
import datetime as dt
import gzip
import json
import re
import urllib.parse
from pathlib import Path

import pytest

from carga_mapa import pncp
from contato import compras_do_orgao, compras_leitor, config, db
from contato.lambdas import compras_banco, compras_leitor as lambda_leitor

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "tests" / "fixtures" / "portal_orgao"
TERRAFORM = RAIZ / "carga_mapa" / "terraform"
CNPJ = "18715508000131"
HOJE = dt.date(2026, 12, 18)
IBGE = "3118601"
OUTRO_CNPJ = "11111111000191"  # um órgão estadual fictício com unidade na cidade
CLIENTE = {"cnpjs": [CNPJ], "ibge": IBGE, "compras_desde": dt.date(2026, 1, 1), "funcao_do_banco": "carga-mapa-compras-banco"}


def gravado(nome: str) -> dict:
    return json.loads(gzip.open(PASTA / f"{nome}.json.gz").read())


class Portal:
    """O portal de mentira. Plano: as duas páginas gravadas. Compras: o pregão eletrônico em `paginas` páginas de 50 (as 50
    compras gravadas repetidas com número de controle diferente). Qualquer outra consulta devolve 204."""

    def __init__(self, paginas: int = 1, total: int | None = None) -> None:
        self.urls: list[str] = []
        self.outros = 0
        self.recusa_o_municipio = False
        base = gravado("compras_pregao_eletronico_pagina1")["data"]
        self.paginas = []
        for n in range(paginas):
            itens = copy.deepcopy(base)
            for i, item in enumerate(itens):
                if n or paginas > 1:
                    item["numeroControlePNCP"] = f"{CNPJ}-1-{n * 100 + i + 900:06d}/2026"
            self.paginas.append(itens)
        self.total = total if total is not None else 50 * paginas
        self.plano = {n: gravado(f"pca_pagina{n}") for n in (1, 2)}

    def do_municipio(self, q: dict) -> tuple[int, bytes]:
        """A consulta por municipio: o pregao eletronico do Municipio mais as `outros` compras de um orgao estadual (CNPJ fictício)."""
        outros = getattr(self, "outros", 0)
        if self.recusa_o_municipio:
            return 400, b""
        if q["codigoModalidadeContratacao"] != "6":
            return 204, b""
        tudo = [i for pagina in self.paginas for i in pagina]
        for k in range(outros):
            extra = copy.deepcopy(tudo[0])
            extra["orgaoEntidade"] = {**extra.get("orgaoEntidade", {}), "cnpj": OUTRO_CNPJ}
            extra["numeroControlePNCP"] = f"{OUTRO_CNPJ}-1-{k + 1:06d}/2026"
            tudo.append(extra)
        n = int(q["pagina"])
        fatia = tudo[(n - 1) * 50: n * 50]
        if not fatia:
            return 204, b""
        return 200, json.dumps({"data": fatia, "totalPaginas": -(-len(tudo) // 50), "totalRegistros": self.total + outros, "numeroPagina": n}).encode()

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        partes = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(partes.query).items()}
        if partes.path.endswith("/pca/atualizacao") and q["cnpj"] == CNPJ and q["dataInicio"] == "20260101":
            return 200, json.dumps(self.plano[int(q["pagina"])]).encode()
        if partes.path.endswith("/contratacoes/publicacao") and q.get("codigoMunicipioIbge") == IBGE:
            return self.do_municipio(q)
        if partes.path.endswith("/contratacoes/publicacao") and q.get("cnpj") == CNPJ and q["codigoModalidadeContratacao"] == "6" \
                and int(q["pagina"]) <= len(self.paginas):
            n = int(q["pagina"])
            return 200, json.dumps({"data": self.paginas[n - 1], "totalPaginas": len(self.paginas),
                                    "totalRegistros": self.total, "numeroPagina": n}).encode()
        return 204, b""


CLIENTE_REAL = pncp.Cliente


def cliente(portal: Portal) -> pncp.Cliente:
    return CLIENTE_REAL(buscar=portal, dormir=lambda s: None, relogio=lambda: 0.0)


class PrazoDe(compras_leitor.Prazo):
    """Um prazo que deixa abrir só `n` leituras e depois diz que o tempo acabou."""

    def __init__(self, n: int) -> None:
        self.restam = n

    def cabe(self, margem_s: float) -> bool:
        self.restam -= 1
        return self.restam >= 0


SEM_LIMITE = compras_leitor.Prazo(10 ** 9)


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    """O `pedir` da nuvem trocado pela função do banco do piloto de verdade, com a resposta passando por JSON como na Lambda."""
    def _pedir(op: str, argumentos: dict):
        argumentos = json.loads(json.dumps(argumentos))
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    return _pedir


def contar(con, tabela: str) -> int:
    return con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0]


def so_a_modalidade_6(**extra):
    return {"modalidades": [6], **extra}


# ---------- as compras ----------

def test_as_compras_entram_e_a_segunda_rodada_nao_muda_linha_nenhuma(con, pedir):
    portal = Portal()
    primeira = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    assert primeira["completo"] and primeira["compras_novas"] == 50 and primeira["paginas_lidas"] == 1
    assert primeira["por_modalidade"][f"ibge:{IBGE}/2026/6"] == {"total_na_fonte": 50, "no_banco": 50}
    antes = con.execute("SELECT chave_origem, lido_em, atualizado_em FROM compra_publicada_do_orgao ORDER BY chave_origem").fetchall()
    segunda = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6], refazer=True)
    assert segunda["completo"] and segunda["compras_novas"] == 0 and segunda["compras_mudadas"] == 0 and segunda["compras_iguais"] == 50
    depois = con.execute("SELECT chave_origem, lido_em, atualizado_em FROM compra_publicada_do_orgao ORDER BY chave_origem").fetchall()
    assert [tuple(l) for l in antes] == [tuple(l) for l in depois] and len(depois) == 50


def test_compra_que_mudou_no_portal_vira_uma_linha_mudada_e_nenhuma_duplicada(con, pedir):
    portal = Portal()
    compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    portal.paginas[0][0]["situacaoCompraNome"] = "Revogada"
    r = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6], refazer=True)
    assert (r["compras_novas"], r["compras_mudadas"], r["compras_iguais"]) == (0, 1, 49)
    assert contar(con, "compra_publicada_do_orgao") == 50


def test_modalidade_concluida_no_ciclo_e_pulada_sem_ir_ao_portal(con, pedir):
    portal = Portal()
    compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    pedidos = len(portal.urls)
    r = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    assert r["modalidades_puladas"] == 1 and r["paginas_lidas"] == 0 and len(portal.urls) == pedidos


def test_sem_tempo_a_leitura_para_antes_da_pagina_e_a_chamada_seguinte_continua_de_onde_parou(con, pedir):
    portal = Portal(paginas=3, total=150)
    primeira = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, PrazoDe(2), modalidades=[6])
    assert primeira["completo"] is False and primeira["paginas_lidas"] == 2 and contar(con, "compra_publicada_do_orgao") == 100
    assert primeira["pendentes"] == [f"ibge:{IBGE}/2026/modalidade 6/pagina 3"]
    antes = len(portal.urls)
    segunda = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    assert segunda["completo"] and segunda["paginas_lidas"] == 1 and segunda["compras_novas"] == 50
    assert len(portal.urls) == antes + 1  # só a página 3 foi ao portal
    assert segunda["por_modalidade"][f"ibge:{IBGE}/2026/6"] == {"total_na_fonte": 150, "no_banco": 150}
    assert contar(con, "compra_publicada_do_orgao") == 150


def test_no_dia_seguinte_o_ciclo_novo_recomeca_da_primeira_pagina(con, pedir):
    portal = Portal(paginas=2, total=100)
    compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, PrazoDe(1), modalidades=[6])
    r = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE + dt.timedelta(days=1), SEM_LIMITE, modalidades=[6])
    assert r["completo"] and r["paginas_lidas"] == 2 and r["compras_iguais"] == 50 and r["compras_novas"] == 50


def test_portal_com_total_diferente_do_recebido_falha_e_a_modalidade_recomeca(con, pedir):
    portal = Portal(paginas=2, total=130)
    with pytest.raises(compras_do_orgao.LeituraIncompleta):
        compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    estado = pedir("compras_do_orgao.estado", {"cnpj": f"ibge:{IBGE}", "ano": 2026, "ciclo": HOJE.isoformat()})["modalidades"]["6"]
    assert estado["proxima_pagina"] == 1 and estado["recebidos"] == 0 and estado["concluida"] is False


def test_modalidade_sem_compra_conclui_com_total_zero(con, pedir):
    r = compras_leitor.ler_compras(pedir, cliente(Portal()), CLIENTE, HOJE, SEM_LIMITE, modalidades=[8])
    assert r["completo"] and r["modalidades_concluidas"] == 1 and r["por_modalidade"][f"ibge:{IBGE}/2026/8"] == {"total_na_fonte": 0, "no_banco": 0}


def test_as_janelas_de_compras_sao_de_um_ano_e_nao_passam_de_hoje():
    assert compras_leitor.janelas_de_compras(dt.date(2026, 1, 1), HOJE) == [(dt.date(2026, 1, 1), HOJE)]
    assert compras_leitor.janelas_de_compras(dt.date(2026, 1, 1), dt.date(2027, 2, 3)) == [
        (dt.date(2026, 1, 1), dt.date(2026, 12, 31)), (dt.date(2027, 1, 1), dt.date(2027, 2, 3))]


# ---------- as compras do município inteiro (19/12/2026) ----------

def test_a_consulta_por_municipio_leva_o_ibge_da_configuracao_e_nenhum_cnpj():
    url = pncp.montar_url_compras_do_municipio(IBGE, "20260101", "20261218", 6, 2)
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
    assert q == {"dataInicial": "20260101", "dataFinal": "20261218", "codigoModalidadeContratacao": "6",
                 "codigoMunicipioIbge": IBGE, "pagina": "2", "tamanhoPagina": "50"}


def test_a_leitura_do_municipio_faz_uma_consulta_por_modalidade_e_nenhuma_por_cnpj(con, pedir):
    portal = Portal()
    r = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE)
    pedidos = [{k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(u).query).items()} for u in portal.urls]
    assert len(pedidos) == 13 and sorted(int(p["codigoModalidadeContratacao"]) for p in pedidos) == list(range(1, 14))
    assert all(p["codigoMunicipioIbge"] == IBGE and "cnpj" not in p for p in pedidos)
    assert r["completo"] and r["modalidades_concluidas"] == 13 and r["compras_novas"] == 50


def test_so_entram_as_compras_dos_cnpjs_da_lista_e_a_conferencia_usa_o_total_do_municipio(con, pedir):
    portal = Portal()
    portal.outros = 7
    r = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    assert r["compras_novas"] == 50 and r["compras_de_outros_orgaos"] == 7 and r["paginas_lidas"] == 2
    assert r["por_modalidade"][f"ibge:{IBGE}/2026/6"] == {"total_na_fonte": 57, "no_banco": 50}
    assert contar(con, "compra_publicada_do_orgao") == 50
    assert con.execute("SELECT count(*) FROM compra_publicada_do_orgao WHERE cnpj_orgao = %s", (OUTRO_CNPJ,)).fetchone()[0] == 0


def test_a_lista_pode_crescer_so_pela_configuracao_com_cnpjs_ficticios(con, pedir):
    portal = Portal()
    portal.outros = 7
    cliente_de_dois = {**CLIENTE, "cnpjs": [CNPJ, OUTRO_CNPJ]}
    r = compras_leitor.ler_compras(pedir, cliente(portal), cliente_de_dois, HOJE, SEM_LIMITE, modalidades=[6])
    assert r["compras_novas"] == 57 and r["compras_de_outros_orgaos"] == 0
    assert r["por_modalidade"][f"ibge:{IBGE}/2026/6"] == {"total_na_fonte": 57, "no_banco": 57}


def test_compras_ja_gravadas_pelo_cnpj_continuam_com_a_mesma_chave_e_o_municipio_nao_duplica(con, pedir):
    portal = Portal()
    compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, cnpj=CNPJ, modalidades=[6])
    antes = con.execute("SELECT chave_origem, lido_em, atualizado_em FROM compra_publicada_do_orgao ORDER BY chave_origem").fetchall()
    r = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    assert r["compras_novas"] == 0 and r["compras_mudadas"] == 0 and r["compras_iguais"] == 50
    depois = con.execute("SELECT chave_origem, lido_em, atualizado_em FROM compra_publicada_do_orgao ORDER BY chave_origem").fetchall()
    assert [tuple(l) for l in antes] == [tuple(l) for l in depois]


def test_municipio_concluido_e_pulado_e_o_que_parou_continua_da_pagina_seguinte(con, pedir):
    portal = Portal(paginas=3, total=150)
    primeira = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, PrazoDe(2), modalidades=[6])
    assert primeira["completo"] is False and primeira["pendentes"] == [f"ibge:{IBGE}/2026/modalidade 6/pagina 3"]
    segunda = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    assert segunda["completo"] and segunda["paginas_lidas"] == 1
    pedidos = len(portal.urls)
    terceira = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    assert terceira["modalidades_puladas"] == 1 and len(portal.urls) == pedidos
    refeita = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6], refazer=True)
    assert refeita["paginas_lidas"] == 3 and refeita["compras_novas"] == 0


def test_parametro_recusado_para_com_erro_claro_e_sem_tentar_de_novo(con, pedir):
    portal = Portal()
    portal.recusa_o_municipio = True
    with pytest.raises(compras_leitor.LeitorFalhou, match="recusou a consulta por municipio"):
        compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE)
    assert len(portal.urls) == 1


def test_sem_ibge_na_configuracao_a_leitura_do_municipio_nao_roda():
    sem = {k: v for k, v in CLIENTE.items() if k != "ibge"}
    with pytest.raises(compras_leitor.LeitorFalhou, match="ibge"):
        compras_leitor.ler_compras(lambda *a: None, cliente(Portal()), sem, HOJE, SEM_LIMITE)


def test_o_banco_recusa_linha_fora_da_lista_de_cnpjs(con):
    base = {"cnpj": f"ibge:{IBGE}", "inicio": "2026-01-01", "fim": "2026-12-18", "ciclo": "2026-12-18", "modalidade": 6, "pagina": 1,
            "total_paginas": 1, "total_na_fonte": 1, "recebidos_ate_aqui": 1}
    linha = {c: None for c in compras_banco.banco_do_piloto.COLUNAS_COMPRA}
    linha.update(chave_origem="x", cnpj_orgao=OUTRO_CNPJ)
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "compras_do_orgao.gravar_pagina", {**base, "cnpjs": [CNPJ], "linhas": [linha]})


# ---------- o plano anual ----------

def test_o_plano_entra_com_580_itens_e_a_segunda_rodada_diz_sem_mudanca_sem_regravar_linha(con, pedir):
    portal = Portal()
    primeira = compras_leitor.ler_plano(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])
    plano = primeira["planos"][0]
    assert primeira["completo"] and plano["itens_lidos"] == 580 and plano["novos"] == 580 and plano["valor_total"] == 1643502889.79
    antes = con.execute("SELECT numero_item, lido_em FROM item_do_plano_anual ORDER BY numero_item").fetchall()
    mudancas = contar(con, "mudanca_do_plano_anual")
    segunda = compras_leitor.ler_plano(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])
    assert segunda["resumo"] == "sem mudança" and segunda["planos"][0]["sem_mudanca"] is True
    depois = con.execute("SELECT numero_item, lido_em FROM item_do_plano_anual ORDER BY numero_item").fetchall()
    assert [tuple(l) for l in antes] == [tuple(l) for l in depois] and contar(con, "mudanca_do_plano_anual") == mudancas == 580


def test_mudanca_no_plano_do_portal_aparece_no_historico(con, pedir):
    portal = Portal()
    compras_leitor.ler_plano(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])
    portal.plano[1]["data"][1]["itens"][0]["quantidadeEstimada"] = 12345
    r = compras_leitor.ler_plano(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])
    assert r["planos"][0]["alterados"] == 1 and "1 alterados" in r["resumo"]
    assert con.execute("SELECT count(*) FROM mudanca_do_plano_anual WHERE tipo = 'alterado'").fetchone()[0] == 1


def test_ano_sem_plano_publicado_nao_e_erro(con, pedir):
    r = compras_leitor.ler_plano(pedir, cliente(Portal()), CLIENTE, HOJE, SEM_LIMITE, anos=[2027])
    assert r["completo"] and r["resumo"] == "nenhum plano publicado" and contar(con, "plano_anual_de_contratacoes") == 0


def test_sem_tempo_o_plano_fica_pendente_e_diz_que_ficou_pela_metade(con, pedir):
    r = compras_leitor.ler_plano(pedir, cliente(Portal()), CLIENTE, HOJE, PrazoDe(0), anos=[2026])
    assert r["completo"] is False and r["pendentes"] == [f"{CNPJ}/2026"] and contar(con, "item_do_plano_anual") == 0


# ---------- a porta de entrada: o disparo simulado é o mesmo evento do relógio ----------

PAGINA_SO_DE_2030 = ('<div class="ptrans_titulo_nivel_transparencia">Plano de Contratações Anual - 2030</div>'
                     '<a href="https://exemplo.invalido/imgeditor/PCA 2030.pdf"></a>').encode()


def prefeitura_sem_pdf_dos_anos_lidos(url):
    """Para os testes do portal federal: a página da prefeitura só lista 2030, então a rotina do plano não grava secretaria."""
    return 200, PAGINA_SO_DE_2030


def chamar_porta(op, argumentos, pedir, portal=None, prazo=SEM_LIMITE):
    portal = portal or Portal()
    return compras_leitor.rodar(op, argumentos, CLIENTE, pedir, prazo=prazo, cliente_de_compras=cliente(portal), cliente_do_plano=cliente(portal),
                                buscar_pdf=prefeitura_sem_pdf_dos_anos_lidos, dormir=lambda s: None)


def test_a_rotina_do_plano_le_o_ano_corrente_e_o_seguinte_e_aceita_hoje_simulado(con, pedir):
    r = chamar_porta("plano.rotina", {"modo": "mensal", "hoje": "2026-12-01"}, pedir)
    assert r["modo"] == "mensal" and r["anos"] == [2026, 2027] and r["completo"] and r["planos"][0]["itens_lidos"] == 580
    de_novo = chamar_porta("plano.rotina", {"modo": "anual", "hoje": "2026-12-01"}, pedir)
    assert de_novo["modo"] == "anual" and de_novo["resumo"] == "sem mudança"


def test_o_evento_das_compras_do_relogio_roda_so_com_a_operacao(con, pedir):
    r = chamar_porta("compras.ler", {"hoje": "2026-12-18", "modalidades": [6]}, pedir)
    assert r["completo"] and r["compras_novas"] == 50


@pytest.mark.parametrize("op, argumentos", [
    ("compras.ler", {"sql": "x"}), ("compras.ler", {"cnpj": "00000000000000"}), ("compras.ler", {"modalidades": [99]}),
    ("compras.ler", {"refazer": "sim"}), ("compras.ler", {"hoje": "18/12/2026"}), ("plano.ler", {"ano": "2026"}),
    ("plano.rotina", {"modo": "diario"}), ("apaga", {})])
def test_evento_fora_da_lista_e_recusado_antes_de_ir_ao_portal(con, pedir, op, argumentos):
    portal = Portal()
    with pytest.raises(ValueError):
        chamar_porta(op, argumentos, pedir, portal)
    assert portal.urls == []


def test_a_funcao_levanta_erro_em_evento_ruim_e_devolve_ok_em_evento_bom(con, pedir, monkeypatch):
    portal = Portal()
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: pedir)
    monkeypatch.setattr(pncp, "cliente_contratos", lambda: cliente(portal))
    monkeypatch.setattr(pncp, "Cliente", lambda: cliente(portal))
    monkeypatch.setattr(compras_leitor, "buscar_do_portal_da_prefeitura", prefeitura_sem_pdf_dos_anos_lidos)

    class Contexto:
        def get_remaining_time_in_millis(self):
            return 900_000

    resposta = lambda_leitor.handler({"op": "plano.rotina", "modo": "mensal", "hoje": "2026-12-18"}, Contexto())
    assert resposta["ok"] is True and resposta["op"] == "plano.rotina" and resposta["resultado"]["completo"] is True
    resposta = lambda_leitor.handler({"op": "compras.ler", "hoje": "2026-12-18", "modalidades": [6]})
    assert resposta["resultado"]["compras_novas"] == 50
    for evento in ({"op": "outra"}, {"op": "compras.ler", "sql": "x"}, "texto"):
        with pytest.raises(RuntimeError):
            lambda_leitor.handler(evento)


def test_o_cadastro_da_instancia_traz_data_inicial_e_funcao_do_banco_e_a_lista_vem_do_banco(pedir):
    cliente_cfg = compras_leitor.cliente_da_config(config.carregar("compras"))
    assert cliente_cfg["compras_desde"] == dt.date(2024, 1, 1) and cliente_cfg["funcao_do_banco"] == "carga-mapa-compras-banco"
    assert cliente_cfg["cnpjs"] == []  # a lista dos órgãos não mora mais no cadastro
    com_lista = compras_leitor.com_orgaos_do_banco(cliente_cfg, pedir)
    # 31 da semente e 7 com prova de dinheiro (migracao 0012), menos a TransCon, a FUNEC e a Câmara (migracao 0026) e os 7 do Estado e da União (migracao 0033)
    assert CNPJ in com_lista["cnpjs"] and len(com_lista["cnpjs"]) == 28


# ---------- a função do banco recusa o que não é da lista ----------

def test_as_tres_operacoes_novas_recusam_campo_a_mais_e_dado_incompleto(con):
    for op in ("plano_anual.gravar", "compras_do_orgao.estado", "compras_do_orgao.gravar_pagina"):
        assert op in compras_banco.OPERACOES
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, op, {"sql": "DROP TABLE x"})
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "plano_anual.gravar", {"plano": {"id_pca": "1", "cnpj_orgao": CNPJ, "ano": 2026,
                                                                      "cabecalho": {}, "itens": [{"numero_item": 1}]}})
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "compras_do_orgao.estado", {"cnpj": CNPJ, "ano": 2026, "ciclo": "hoje"})
    base = {"cnpj": CNPJ, "inicio": "2026-01-01", "fim": "2026-12-18", "ciclo": "2026-12-18", "modalidade": 6, "pagina": 1,
            "total_paginas": 1, "total_na_fonte": 1, "recebidos_ate_aqui": 1}
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "compras_do_orgao.gravar_pagina", {**base, "linhas": [{"chave_origem": "x"}]})


# ---------- o Terraform: função fora da rede, sem segredo, papel que chama só o banco do piloto ----------

LEITOR_TF = (TERRAFORM / "compras_leitor.tf").read_text(encoding="utf-8")
FUNCOES_TF = (TERRAFORM / "compras_funcoes.tf").read_text(encoding="utf-8")


def test_a_funcao_dos_leitores_fica_fora_da_rede_privada_e_sem_segredo():
    funcao = LEITOR_TF.split('resource "aws_lambda_function" "compras_leitor"')[1].split("# ---------- os três relógios")[0]
    assert "vpc_config" not in funcao and "CONTATO_COMPRAS_BANCO_URL" not in funcao and "sensitive(" not in funcao
    assert 'handler       = "contato.lambdas.compras_leitor.handler"' in funcao and "timeout       = 900" in funcao
    assert 'nome_compras_leitor = "${var.prefixo}-compras-leitor"' in LEITOR_TF


def test_o_papel_dos_leitores_so_chama_a_funcao_do_banco_do_piloto_e_a_que_guarda_a_linha_da_rodada():
    politica = LEITOR_TF.split('data "aws_iam_policy_document" "compras_leitor"')[1].split('resource "aws_iam_role" "compras_leitor"')[0]
    assert politica.count('"lambda:InvokeFunction"') == 2 and "function:${local.nome_compras_banco}" in politica
    # a função do banco da captação entrou em 23/12/2026 (item 0.1.18), só para a linha de cada rodada
    assert "RegistraARodadaNaCaptacao" in politica and "lambda:*" not in politica
    assert "permissions_boundary = local.teto_dos_servicos" in LEITOR_TF
    assert 'name   = "chama-o-banco-do-piloto"' in LEITOR_TF


def test_os_relogios_mandam_o_mesmo_evento_do_disparo_simulado():
    assert 'jsonencode({ op = "plano.rotina", modo = "mensal" })' in LEITOR_TF
    assert 'jsonencode({ op = "plano.rotina", modo = "anual" })' in LEITOR_TF
    assert 'cron(0 4 1-3 * ? *)' in LEITOR_TF and 'cron(30 4 2-4 1 ? *)' in LEITOR_TF
    assert 'jsonencode({ op = "pagamentos.ler" })' in LEITOR_TF and 'cron(0 5 * * ? *)' in LEITOR_TF
    # item 0.1.14 (20/12/2026): os relógios da leitura das compras saíram (os das 22:30 e 23:15), e a cópia noturna traz a lista da captação
    assert 'jsonencode({ op = "compras.ler" })' not in LEITOR_TF and "compras_leitor_compras" not in LEITOR_TF
    assert "cron(30 22 * * ? *)" not in LEITOR_TF and "cron(15 23 * * ? *)" not in LEITOR_TF
    assert "horario_leitor_compras" not in LEITOR_TF
    # o relógio das 05:30 dos documentos (19/12/2026) saiu em 20/12/2026: o leitor único das 00:30 (compras_leitura_de_imagem.tf) o substituiu
    assert 'jsonencode({ op = "compras.documentos" })' not in LEITOR_TF
    assert LEITOR_TF.count("maximum_retry_attempts = 0") == 4  # os 3 relógios e a função
    assert LEITOR_TF.count('schedule_expression_timezone = "America/Sao_Paulo"') == 3
    assert "aws_vpc_endpoint" not in LEITOR_TF and "aws_nat_gateway" not in LEITOR_TF


def test_a_aws_nao_repete_a_funcao_do_leitor():
    """24/12/2026: o portal dos pagamentos respondeu 500, e a AWS repetiu a rodada inteira mais duas vezes, até as 05:46."""
    bloco = re.search(r'resource "aws_lambda_function_event_invoke_config" "compras_leitor_repeticao" \{(.+?)\n\}', LEITOR_TF, re.DOTALL).group(1)
    assert "function_name          = aws_lambda_function.compras_leitor.function_name" in bloco
    assert "maximum_retry_attempts = 0" in bloco


def test_o_pacote_do_piloto_leva_o_cliente_do_portal_e_a_funcao_dos_leitores():
    script = (RAIZ / "scripts" / "aws" / "montar_pacote_lambda.sh").read_text(encoding="utf-8")
    assert '"pncp.py", "compra.py", "publicacao.py"' in script and '"contato/lambdas/compras_leitor.py"' in script


# ---------- a secretaria de cada linha, lida do PDF da prefeitura (item 8 do cartão do sistema 1) ----------

from tests.pdf_apoio import pdf_de_teste  # noqa: E402
from tests.test_secretaria_do_plano import CADASTRO as CADASTRO_DE_TESTE, TEXTO as TEXTO_DO_PDF  # noqa: E402

PAGINA_DA_PREFEITURA = (RAIZ / "tests" / "fixtures" / "plano_pdf" / "pagina_do_plano.html").read_text(encoding="utf-8")
NOME_DO_PDF = "PLANO DE CONTRAÇÕES ANUAL - PCA Contagem - 2026_ Atualização 11_2026(1).pdf"


@pytest.fixture(autouse=True)
def sem_rede_e_sem_espera(monkeypatch):
    """Nenhum teste deste arquivo fala com a internet nem espera relógio: o leitor da prefeitura padrão falha o teste."""
    def proibido(url, limite_s=60.0):
        raise AssertionError(f"o teste tentou abrir a internet: {url}")
    monkeypatch.setattr(compras_leitor, "buscar_do_portal_da_prefeitura", proibido)
    monkeypatch.setattr(compras_leitor, "ESPERA_ENTRE_PEDIDOS_DO_PDF_S", 0.0)


class Prefeitura:
    """O site da prefeitura de mentira: a página gravada em 18/12/2026 e um PDF de teste (as 8 linhas do texto sintético)."""

    def __init__(self, tmp_path, pagina: str = PAGINA_DA_PREFEITURA, respostas: dict | None = None) -> None:
        self.pdf = pdf_de_teste(TEXTO_DO_PDF, tmp_path / "plano.pdf").read_bytes()
        self.pagina = pagina
        self.respostas = respostas or {}
        self.urls: list[str] = []

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        if url in self.respostas:
            return self.respostas[url]
        if url == compras_leitor.PAGINA_DO_PLANO:
            return 200, self.pagina.encode()
        if url.endswith(".pdf"):
            return 200, self.pdf
        return 404, b""


def test_a_pagina_gravada_lista_o_plano_de_2026_e_deixa_o_relatorio_de_2025_de_fora():
    achados = compras_leitor.pdfs_publicados(PAGINA_DA_PREFEITURA)
    assert [(a["ano"], a["nome"], a["atualizacao"]) for a in achados] == [(2026, NOME_DO_PDF, (2026, 11))]
    assert achados[0]["endereco"].endswith("2026_%20Atualiza%C3%A7%C3%A3o%2011_2026(1).pdf")


def test_a_atualizacao_mais_nova_do_ano_e_o_ano_mais_novo_vencem():
    pagina = PAGINA_DA_PREFEITURA + """
      <div class="ptrans_titulo_nivel_transparencia sw_lato_black">Plano de Contratações Anual - 2026</div>
      <a href="https://portal.contagem.mg.gov.br/imgeditor/PLANO DE CONTRAÇÕES ANUAL - PCA Contagem - 2026_ Atualização 12_2026.pdf"></a>
      <div class="ptrans_titulo_nivel_transparencia sw_lato_black">Plano de Contratações Anual - 2027</div>
      <a href="https://portal.contagem.mg.gov.br/imgeditor/PCA 2027 rascunho.pdf"></a>"""
    achados = compras_leitor.pdfs_publicados(pagina)
    assert [(a["ano"], a["atualizacao"]) for a in achados] == [(2027, (0, 0)), (2026, (2026, 12)), (2026, (2026, 11))]


@pytest.fixture
def plano_de_teste(con):
    """O plano de teste de 8 itens gravado como o leitor do portal o grava, e o cadastro de teste (5 secretarias)."""
    from contato import acesso_do_piloto
    from tests.test_secretaria_do_plano import gravar_plano_de_teste, ID_PCA
    acesso_do_piloto.semear_cadastro(con, CADASTRO_DE_TESTE)
    from tests.test_secretaria_do_plano import itens_de_teste
    gravar_plano_de_teste(con, itens_de_teste())
    return {"id_pca": ID_PCA, "ano": 2026}


CLIENTE_DE_TESTE = {**CLIENTE, "prefeitura": "teste"}


def secretarias(con):
    return [tuple(l) for l in con.execute("SELECT * FROM secretaria_do_item_do_plano ORDER BY numero_item").fetchall()]


def test_o_pdf_da_prefeitura_e_lido_gravado_e_a_segunda_rodada_nao_muda_linha(con, pedir, plano_de_teste, tmp_path):
    prefeitura = Prefeitura(tmp_path)
    r = compras_leitor.ler_secretarias(pedir, CLIENTE_DE_TESTE, [plano_de_teste], SEM_LIMITE, buscar=prefeitura, dormir=lambda s: None)
    assert r["completo"] and r["pedidos"] == 2 and prefeitura.urls[0] == compras_leitor.PAGINA_DO_PLANO
    pdf = r["pdfs"][0]
    assert (pdf["arquivo"], pdf["linhas_do_pdf"], pdf["itens"], pdf["com_secretaria"], pdf["novas"]) == (NOME_DO_PDF, 8, 8, 8, 8)
    antes = secretarias(con)
    assert len(antes) == 8
    de_novo = compras_leitor.ler_secretarias(pedir, CLIENTE_DE_TESTE, [plano_de_teste], SEM_LIMITE, buscar=prefeitura, dormir=lambda s: None)
    assert (de_novo["pdfs"][0]["novas"], de_novo["pdfs"][0]["alteradas"], de_novo["pdfs"][0]["iguais"]) == (0, 0, 8)
    assert secretarias(con) == antes


def test_entre_um_pedido_e_outro_a_leitura_espera_e_o_robo_se_identifica(con, pedir, plano_de_teste, tmp_path):
    esperas = []
    compras_leitor.ler_secretarias(pedir, CLIENTE_DE_TESTE, [plano_de_teste], SEM_LIMITE, buscar=Prefeitura(tmp_path), dormir=esperas.append)
    assert esperas == [compras_leitor.ESPERA_ENTRE_PEDIDOS_DO_PDF_S]
    assert compras_leitor.USER_AGENT_DO_PDF == pncp.USER_AGENT == "carga-mapa/1.0"


@pytest.mark.parametrize("pagina_resposta, erro", [
    ((403, b""), "HTTP 403"), ((429, b""), "HTTP 429"), ((503, b""), "HTTP 503"), ((404, b""), "HTTP 404"),
    ((200, b"<html><body>Verifique que voce e humano <div class='g-recaptcha'></div></body></html>"), "captcha"),
    ((200, b"<html>pagina sem nenhum bloco de plano</html>"), "mudou")])
def test_a_leitura_para_na_primeira_recusa_na_pagina_sem_tentar_de_novo(con, pedir, plano_de_teste, tmp_path, pagina_resposta, erro):
    prefeitura = Prefeitura(tmp_path, respostas={compras_leitor.PAGINA_DO_PLANO: pagina_resposta})
    with pytest.raises(compras_leitor.FonteRecusou, match=erro):
        compras_leitor.ler_secretarias(pedir, CLIENTE_DE_TESTE, [plano_de_teste], SEM_LIMITE, buscar=prefeitura, dormir=lambda s: None)
    assert prefeitura.urls == [compras_leitor.PAGINA_DO_PLANO] and secretarias(con) == []


def test_a_leitura_para_quando_o_endereco_do_pdf_recusa_ou_devolve_pagina_em_vez_de_pdf(con, pedir, plano_de_teste, tmp_path):
    endereco = compras_leitor.pdfs_publicados(PAGINA_DA_PREFEITURA)[0]["endereco"]
    for resposta, erro in (((403, b""), "HTTP 403"), ((200, b"<html>captcha</html>"), "nao um PDF")):
        prefeitura = Prefeitura(tmp_path, respostas={endereco: resposta})
        with pytest.raises(compras_leitor.FonteRecusou, match=erro):
            compras_leitor.ler_secretarias(pedir, CLIENTE_DE_TESTE, [plano_de_teste], SEM_LIMITE, buscar=prefeitura, dormir=lambda s: None)
        assert len(prefeitura.urls) == 2 and secretarias(con) == []


def test_plano_de_um_ano_sem_pdf_na_pagina_e_dito_sem_erro_e_sem_tempo_fica_pendente(con, pedir, plano_de_teste, tmp_path):
    r = compras_leitor.ler_secretarias(pedir, CLIENTE_DE_TESTE, [{**plano_de_teste, "ano": 2030}], SEM_LIMITE,
                                       buscar=Prefeitura(tmp_path), dormir=lambda s: None)
    assert r["completo"] and r["pdfs"][0]["situacao"] == "a pagina nao tem PDF deste ano" and secretarias(con) == []
    prefeitura = Prefeitura(tmp_path)
    sem_tempo = compras_leitor.ler_secretarias(pedir, CLIENTE_DE_TESTE, [plano_de_teste], PrazoDe(0), buscar=prefeitura, dormir=lambda s: None)
    assert sem_tempo["completo"] is False and sem_tempo["pendentes"] == [plano_de_teste["id_pca"]] and prefeitura.urls == []


def test_a_operacao_do_plano_com_secretarias_aceita_hoje_e_e_recusada_com_campo_a_mais(con, pedir, tmp_path):
    prefeitura = Prefeitura(tmp_path)
    with pytest.raises(ValueError):
        chamar_porta("plano.secretarias", {"modo": "mensal"}, pedir)
    with pytest.raises(ValueError):
        chamar_porta("plano.secretarias", {"cnpj": "00000000000000"}, pedir)
    assert prefeitura.urls == []


def test_a_rotina_mensal_le_o_portal_e_depois_a_secretaria_no_pdf_e_a_segunda_vez_nao_muda_nada(con, pedir, tmp_path):
    """Ponta a ponta com o plano gravado do portal (915 itens de 2 planos). O PDF de teste tem 8 linhas e o plano de 2026 tem 580:
    a leitura diz isso e grava as linhas sem casar com o motivo, em vez de inventar secretaria."""
    from contato import acesso_do_piloto
    acesso_do_piloto.semear_cadastro(con, CADASTRO_DE_TESTE)
    prefeitura = Prefeitura(tmp_path)
    portal = Portal()
    evento = {"modo": "mensal", "hoje": "2026-12-01"}
    kw = dict(prazo=SEM_LIMITE, cliente_do_plano=cliente(portal), buscar_pdf=prefeitura, dormir=lambda s: None)
    cliente_da_prefeitura = {**CLIENTE, "prefeitura": "teste"}
    r = compras_leitor.rodar("plano.rotina", evento, cliente_da_prefeitura, pedir, **kw)
    assert r["modo"] == "mensal" and r["anos"] == [2026, 2027] and "secretarias" in r
    gravado_2026 = [p for p in r["secretarias"]["pdfs"] if p["ano"] == 2026]
    assert len(gravado_2026) == 1 and gravado_2026[0]["itens"] == 580 and gravado_2026[0]["linhas_do_pdf"] == 8
    antes = secretarias(con)
    de_novo = compras_leitor.rodar("plano.rotina", evento, cliente_da_prefeitura, pedir, **kw)
    assert [(p["novas"], p["alteradas"]) for p in de_novo["secretarias"]["pdfs"]] == [(0, 0)] and secretarias(con) == antes


def test_o_disparo_simulado_da_secretaria_e_o_mesmo_evento_do_relogio(con, pedir, tmp_path, monkeypatch):
    from contato import acesso_do_piloto
    acesso_do_piloto.semear_cadastro(con, CADASTRO_DE_TESTE)
    portal = Portal()
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: pedir)
    monkeypatch.setattr(pncp, "Cliente", lambda: cliente(portal))
    monkeypatch.setattr(compras_leitor, "buscar_do_portal_da_prefeitura", Prefeitura(tmp_path))
    monkeypatch.setattr(compras_leitor, "PREFEITURA_PADRAO", "teste")
    resposta = lambda_leitor.handler({"op": "plano.secretarias", "hoje": "2026-12-18"})
    assert resposta["ok"] is True and resposta["op"] == "plano.secretarias"
    assert resposta["resultado"]["secretarias"]["pdfs"][0]["arquivo"] == NOME_DO_PDF


PDF_REAL = Path.home() / "Desktop/empregabilidade/estrategia/escritorio_2026-10/portfolio/prefeituras_2026-12-03/pca_contagem/pca_2026_atualizacao_11_2026.pdf"


@pytest.mark.skipif(not PDF_REAL.exists(), reason="o PDF do plano anual so existe na maquina do Ramon")
def test_com_o_pdf_real_o_cadastro_do_piloto_e_o_plano_gravado_as_580_linhas_ficam_ligadas_a_uma_secretaria(con, pedir, tmp_path):
    from contato import acesso_do_piloto
    cadastro = json.loads((RAIZ / "contato" / "dados" / "cadastro_do_piloto_de_compras.json").read_text(encoding="utf-8"))
    acesso_do_piloto.semear_cadastro(con, cadastro)
    portal = Portal()
    compras_leitor.ler_plano(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])
    id_pca = [l[0] for l in con.execute("SELECT id_pca FROM plano_anual_de_contratacoes WHERE ano = 2026").fetchall()][0]
    prefeitura = Prefeitura(tmp_path)
    prefeitura.pdf = PDF_REAL.read_bytes()
    cliente_real = {**CLIENTE, "prefeitura": "contagem"}
    r = compras_leitor.ler_secretarias(pedir, cliente_real, [{"id_pca": id_pca, "ano": 2026}], SEM_LIMITE, buscar=prefeitura, dormir=lambda s: None)
    g = r["pdfs"][0]
    assert (g["linhas_do_pdf"], g["itens"], g["com_secretaria"], g["no_cadastro"]) == (580, 580, 580, 580) and g["fora_do_cadastro"] == {}
    assert g["sem_casar"] == [] and g["conflitos_com_o_portal"] == []
    antes = secretarias(con)
    de_novo = compras_leitor.ler_secretarias(pedir, cliente_real, [{"id_pca": id_pca, "ano": 2026}], SEM_LIMITE, buscar=prefeitura, dormir=lambda s: None)
    assert de_novo["pdfs"][0]["novas"] == 0 and de_novo["pdfs"][0]["alteradas"] == 0 and secretarias(con) == antes


# ---------- a lista maior de órgãos nas rotinas do plano (19/12/2026) ----------

def test_a_leitura_do_plano_comeca_por_quem_nunca_foi_lido_e_a_chamada_seguinte_continua_de_onde_parou(con, pedir):
    portal = Portal()
    dois = {**CLIENTE, "cnpjs": [CNPJ, OUTRO_CNPJ]}
    primeira = compras_leitor.ler_plano(pedir, cliente(portal), dois, HOJE, PrazoDe(1), anos=[2026])
    assert primeira["completo"] is False and primeira["pendentes"] == [f"{OUTRO_CNPJ}/2026"]
    portal.urls.clear()
    segunda = compras_leitor.ler_plano(pedir, cliente(portal), dois, HOJE, SEM_LIMITE, anos=[2026])
    assert segunda["completo"] and f"cnpj={OUTRO_CNPJ}" in portal.urls[0]  # o que ficou para trás vai primeiro


def test_a_funcao_do_banco_diz_quando_cada_orgao_foi_conferido(con, pedir):
    assert pedir("plano_anual.conferidos", {"ano": 2026}) == {"conferidos": {}}
    compras_leitor.ler_plano(pedir, cliente(Portal()), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])
    conferidos = pedir("plano_anual.conferidos", {"ano": 2026})["conferidos"]
    assert list(conferidos) == [CNPJ] and conferidos[CNPJ]
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "plano_anual.conferidos", {"ano": 2026, "sql": "x"})


def test_o_pdf_da_prefeitura_e_pedido_uma_vez_e_so_para_o_plano_do_orgao_do_pdf(con, pedir, plano_de_teste, tmp_path):
    prefeitura = Prefeitura(tmp_path)
    cliente_pdf = {**CLIENTE_DE_TESTE, "cnpj_do_pdf": CNPJ}
    planos = [{**plano_de_teste, "cnpj": CNPJ}] + [{"id_pca": f"{OUTRO_CNPJ}-1-{n}", "ano": 2026, "cnpj": OUTRO_CNPJ} for n in range(24)]
    r = compras_leitor.ler_secretarias(pedir, cliente_pdf, planos, SEM_LIMITE, buscar=prefeitura, dormir=lambda s: None)
    assert r["completo"] and len(r["pdfs"]) == 1 and r["pedidos"] == 2 and len(prefeitura.urls) == 2


def test_o_cadastro_traz_o_cnpj_do_pdf_e_ele_tem_de_estar_na_lista_do_banco(pedir):
    assert compras_leitor.cliente_da_config(config.carregar("compras"))["cnpj_do_pdf"] == CNPJ
    cfg = config.carregar("compras")
    cfg.dados["piloto"] = {**cfg.dados["piloto"], "cnpj_do_pdf": "00000000000000"}
    with pytest.raises(compras_leitor.LeitorFalhou):
        compras_leitor.com_orgaos_do_banco(compras_leitor.cliente_da_config(cfg), pedir)


def test_a_rodada_dos_dias_2_e_3_so_le_o_que_ficou_pendente_no_mes(con, pedir, tmp_path):
    from contato import acesso_do_piloto
    acesso_do_piloto.semear_cadastro(con, CADASTRO_DE_TESTE)
    portal = Portal()
    dois = {**CLIENTE, "cnpjs": [CNPJ, OUTRO_CNPJ], "cnpj_do_pdf": OUTRO_CNPJ, "prefeitura": "teste"}
    kw = dict(prazo=SEM_LIMITE, cliente_do_plano=cliente(portal), buscar_pdf=Prefeitura(tmp_path), dormir=lambda s: None)
    compras_leitor.rodar("plano.rotina", {"modo": "mensal", "hoje": "2026-12-01"}, dois, pedir, **kw)  # o dia 1 leu o Município
    con.execute("UPDATE plano_anual_de_contratacoes SET conferido_em = '2026-12-01T04:00:00-03:00'")
    do_dia_1 = sum(f"cnpj={CNPJ}" in u for u in portal.urls)
    portal.urls.clear()
    r = compras_leitor.rodar("plano.rotina", {"modo": "mensal", "hoje": "2026-12-02"}, dois, pedir, **kw)
    assert r["ja_conferidos_no_mes"] == 1
    assert 0 < sum(f"cnpj={CNPJ}" in u for u in portal.urls) < do_dia_1  # só o plano de 2027, que ainda não existe, é procurado de novo
    assert any(f"cnpj={OUTRO_CNPJ}" in u for u in portal.urls)  # o órgão do PDF e o sem plano seguem sendo lidos
    portal.urls.clear()
    mes_novo = compras_leitor.rodar("plano.rotina", {"modo": "mensal", "hoje": "2027-01-01"}, dois, pedir, **kw)
    assert mes_novo["ja_conferidos_no_mes"] == 0 and any(f"cnpj={CNPJ}" in u for u in portal.urls)


# ---------- o endereço do PDF com acento, espaço e % (conserto de 18/12/2026) e o domínio ----------

BASE = "https://portal.contagem.mg.gov.br/imgeditor/"
BUSCAR_DE_VERDADE = compras_leitor.buscar_do_portal_da_prefeitura  # antes de o autouse trocar pelo que proibe a internet


@pytest.mark.parametrize("entrada, esperado", [
    (BASE + "PLANO DE CONTRAÇÕES ANUAL - PCA 2026_ Atualização 11_2026(1).pdf",
     BASE + "PLANO%20DE%20CONTRA%C3%87%C3%95ES%20ANUAL%20-%20PCA%202026_%20Atualiza%C3%A7%C3%A3o%2011_2026(1).pdf"),
    (BASE + "PCA%202026%20Atualiza%C3%A7%C3%A3o.pdf", BASE + "PCA%202026%20Atualiza%C3%A7%C3%A3o.pdf"),  # nao codifica duas vezes
    (BASE + "PCA 2026%20nova ção.pdf", BASE + "PCA%202026%20nova%20%C3%A7%C3%A3o.pdf"),  # misturado
    (BASE + "plano.pdf?v=1&x=2", BASE + "plano.pdf?v=1&x=2")])
def test_o_endereco_do_pdf_sai_so_com_ascii_e_sem_codificar_duas_vezes(entrada, esperado):
    assert compras_leitor.endereco_seguro(entrada) == esperado
    assert compras_leitor.endereco_seguro(esperado) == esperado  # idempotente
    compras_leitor.endereco_seguro(entrada).encode("ascii")


def test_o_urllib_de_verdade_baixa_pelo_endereco_com_acento_espaco_e_porcento(monkeypatch):
    """Servidor local do proprio teste (127.0.0.1, sem internet): o urllib real monta e envia o pedido, o que os testes com
    buscar falso nunca faziam. A pagina oficial de mentira e o servidor, entao o dominio confere."""
    import http.server
    import threading
    caminhos: list[str] = []

    class Servidor(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            caminhos.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.end_headers()
            self.wfile.write(b"%PDF-1.4 teste")

        def log_message(self, *a):
            pass

    servidor = http.server.HTTPServer(("127.0.0.1", 0), Servidor)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{servidor.server_port}/imgeditor/"
    monkeypatch.setattr(compras_leitor, "PAGINA_DO_PLANO", base + "pagina/")
    try:
        for nome in ("PLANO DE CONTRAÇÕES - Atualização 11_2026(1).pdf", "com espaco.pdf", "ja%20codificado%C3%A7.pdf"):
            codigo, corpo = BUSCAR_DE_VERDADE(base + nome)
            assert (codigo, corpo) == (200, b"%PDF-1.4 teste")
    finally:
        servidor.shutdown()
    assert caminhos == ["/imgeditor/PLANO%20DE%20CONTRA%C3%87%C3%95ES%20-%20Atualiza%C3%A7%C3%A3o%2011_2026(1).pdf",
                        "/imgeditor/com%20espaco.pdf", "/imgeditor/ja%20codificado%C3%A7.pdf"]


def test_pdf_de_outro_dominio_para_a_leitura_antes_de_baixar(con, pedir, plano_de_teste, tmp_path):
    pagina = PAGINA_DA_PREFEITURA.replace("https://portal.contagem.mg.gov.br/imgeditor/PLANO", "https://outro.exemplo.invalido/imgeditor/PLANO")
    prefeitura = Prefeitura(tmp_path, pagina=pagina)
    with pytest.raises(compras_leitor.FonteRecusou, match="outro.exemplo.invalido.*dominio da pagina oficial"):
        compras_leitor.ler_secretarias(pedir, CLIENTE_DE_TESTE, [plano_de_teste], SEM_LIMITE, buscar=prefeitura, dormir=lambda s: None)
    assert prefeitura.urls == [compras_leitor.PAGINA_DO_PLANO]  # so a pagina foi pedida
    compras_leitor.conferir_dominio_do_pdf("https://www.portal.contagem.mg.gov.br/imgeditor/x.pdf")
    with pytest.raises(compras_leitor.FonteRecusou):
        compras_leitor.conferir_dominio_do_pdf("http://portal.contagem.mg.gov.br/imgeditor/x.pdf")
