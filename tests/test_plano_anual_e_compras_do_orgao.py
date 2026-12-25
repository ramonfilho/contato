"""O leitor do plano anual e das compras de um órgão, e a gravação no banco do piloto (18/12/2026).

O portal é simulado com respostas GRAVADAS de verdade em 18/12/2026 (tests/fixtures/portal_orgao/, em gzip): o plano de 2026
da Prefeitura de Contagem (580 itens, R$ 1.643.502.889,79, em duas páginas de 500 itens) e 50 compras de pregão eletrônico
dela. O banco é o Postgres de teste, com as migrações de contato/migracoes_compras/ aplicadas.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import urllib.parse
from pathlib import Path

import pytest

from carga_mapa import pncp
from contato import banco_do_piloto as banco, compras_do_orgao, db, plano_anual, rotina_do_piloto
from contato.lambdas import compras_banco

PASTA = Path(__file__).resolve().parent / "fixtures" / "portal_orgao"
CNPJ = "18715508000131"
HOJE = dt.date(2026, 12, 18)
AGORA = "2026-12-18T14:00:00Z"


def gravado(nome: str) -> dict:
    return json.loads(gzip.open(PASTA / f"{nome}.json.gz").read())


class PortalGravado:
    """Serve as respostas gravadas. Quem não foi gravado (outra janela, outra modalidade, outra página) volta 204."""

    def __init__(self, compras_de_uma_pagina: bool = True) -> None:
        self.urls: list[str] = []
        self.compras = gravado("compras_pregao_eletronico_pagina1")
        if compras_de_uma_pagina:  # a página 2 dessa modalidade não foi gravada, então o teste diz que são 50 numa página só
            self.compras = {**self.compras, "totalRegistros": 50, "totalPaginas": 1, "paginasRestantes": 0}

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        partes = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(partes.query).items()}
        if partes.path.endswith("/pca/atualizacao") and q["cnpj"] == CNPJ and q["dataInicio"] == "20260101":
            return 200, json.dumps(gravado(f"pca_pagina{q['pagina']}")).encode()
        if partes.path.endswith("/contratacoes/publicacao") and q["cnpj"] == CNPJ and q["codigoModalidadeContratacao"] == "6" \
                and q["pagina"] == "1":
            return 200, json.dumps(self.compras).encode()
        return 204, b""


def cliente(portal) -> pncp.Cliente:
    return pncp.Cliente(buscar=portal, dormir=lambda s: None, relogio=lambda: 0.0)


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


# ---------- os endereços ----------

def test_endereco_do_plano_leva_cnpj_janela_e_pagina():
    url = pncp.montar_url_pca(CNPJ, "20260101", "20261231", 2)
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    assert url.startswith("https://www.pncp.gov.br/api/consulta/v1/pca/atualizacao?")
    assert q == {"dataInicio": ["20260101"], "dataFim": ["20261231"], "cnpj": [CNPJ], "pagina": ["2"], "tamanhoPagina": ["500"]}


def test_endereco_das_compras_do_orgao_leva_a_modalidade():
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(pncp.montar_url_compras_do_orgao(CNPJ, "20260101", "20261218", 6, 1)).query)
    assert q["codigoModalidadeContratacao"] == ["6"] and q["cnpj"] == [CNPJ] and q["tamanhoPagina"] == ["50"]


def test_o_pedido_de_uma_pagina_pelo_endereco_novo_mantem_o_intervalo_e_a_mensagem_de_erro():
    dormidas: list[float] = []
    relogio = iter(range(1000))
    c = pncp.Cliente(buscar=lambda url: (500, b""), dormir=dormidas.append, relogio=lambda: next(relogio) * 0.001, tentativas=2)
    with pytest.raises(pncp.FonteFora, match="pca teste: HTTP 500"):
        c.ler_url("https://pncp.gov.br/x", 1, "pca teste")
    assert dormidas  # a espera entre pedidos continua valendo


# ---------- o plano anual ----------

def test_janelas_sao_uma_por_ano_e_nenhuma_passa_de_365_dias():
    assert plano_anual.janelas_do_ano(2026, HOJE) == [("20250101", "20251231"), ("20260101", "20261231")]
    assert plano_anual.janelas_do_ano(2027, HOJE) == [("20260101", "20261231")]  # 2027 ainda não começou
    assert plano_anual.janelas_do_ano(2025, HOJE)[-1] == ("20260101", "20261231")  # o plano de 2025 foi atualizado em 2026
    for inicio, fim in plano_anual.janelas_do_ano(2026, HOJE):
        assert (dt.datetime.strptime(fim, "%Y%m%d") - dt.datetime.strptime(inicio, "%Y%m%d")).days <= pncp.JANELA_MAXIMA_DIAS


def test_plano_de_2026_de_contagem_tem_580_itens_e_o_valor_medido():
    portal = PortalGravado()
    planos = plano_anual.ler_plano(cliente(portal), CNPJ, 2026, HOJE)
    assert len(planos) == 1
    plano = planos[0]
    assert plano.id_pca == "18715508000131-0-000001/2026"
    assert len(plano.itens) == 580
    assert plano.valor_total == 1_643_502_889.79
    assert [i["numero_item"] for i in plano.itens] == sorted({i["numero_item"] for i in plano.itens})
    # 2 janelas. A de 2025 vem vazia e é pedida de novo. A de 2026 tem 2 páginas de 500 itens (o plano de 2026 começa na página 1 e
    # termina na 2), e a página 1 é relida no fim
    assert len(portal.urls) == 5


def _com_a_pagina_2_repetindo_a_1(url: str):
    """O portal que abre a página 2 com o último item da 1 no lugar do que devia estar ali. O total é o mesmo."""
    status, corpo = PortalGravado()(url)
    if "pca/atualizacao" not in url or "&pagina=2&" not in url or not corpo:
        return status, corpo
    pagina = json.loads(corpo)
    pagina["data"][0]["itens"][0] = gravado("pca_pagina1")["data"][-1]["itens"][-1]
    return status, json.dumps(pagina).encode()


def test_o_item_repetido_nao_esconde_o_pulado_e_o_plano_nao_e_lido_pela_metade():
    # A soma das páginas dava os 915 que o portal declara, e o item pulado saía do plano como se o órgão o tivesse retirado.
    with pytest.raises(plano_anual.LeituraIncompleta, match="915 itens .* vieram 914 diferentes"):
        plano_anual.ler_plano(cliente(_com_a_pagina_2_repetindo_a_1), CNPJ, 2026, HOJE)


@pytest.mark.parametrize("le", [lambda c: plano_anual.ler_plano(c, CNPJ, 2026, HOJE),
                                lambda c: compras_do_orgao.ler_modalidade(c, CNPJ, "20260101", "20261218", 6)])
def test_uma_resposta_vazia_por_engano_nao_vira_orgao_sem_plano_nem_modalidade_sem_compra(le):
    portal, vazias = PortalGravado(), []

    def falha_uma_vez(url: str):
        if ("dataInicio=20260101" in url or "publicacao?" in url) and not vazias:
            vazias.append(url)
            return 204, b""
        return portal(url)

    with pytest.raises(pncp.FonteFora, match="vazia no meio da lista"):
        le(cliente(falha_uma_vez))


def test_o_plano_de_2025_da_mesma_resposta_fica_de_fora_do_de_2026_e_vem_inteiro_no_de_2025():
    planos = plano_anual.ler_plano(cliente(PortalGravado()), CNPJ, 2025, HOJE)
    assert [p.id_pca for p in planos] == ["18715508000131-0-000001/2025"]
    assert len(planos[0].itens) == 335


def test_a_secretaria_que_o_portal_nao_preenche_fica_nula_e_nao_inventada():
    plano = plano_anual.ler_plano(cliente(PortalGravado()), CNPJ, 2026, HOJE)[0]
    sem = [i for i in plano.itens if i["unidade_requisitante"] is None]
    assert len(sem) == 427
    assert {i["unidade_requisitante"] for i in plano.itens if i["unidade_requisitante"]} >= {"Secretaria Municipal de Saúde"}
    saude = [i for i in plano.itens if i["unidade_requisitante"] == "Secretaria Municipal de Saúde"]
    assert len(saude) == 44  # o estudo de 17/12 contou 47 pelo PDF, e o portal só preenche 44 deles


def test_item_com_campos_vazios_vira_linha_com_nulos():
    linha = plano_anual.linha_do_item({"numeroItem": 7, "descricaoItem": " ", "valorTotal": None, "quantidadeEstimada": 2})
    assert linha["numero_item"] == 7 and linha["descricao"] is None and linha["valor_total"] is None and linha["quantidade"] == 2.0


def test_leitura_incompleta_recusa_e_nao_grava(con):
    pagina1 = gravado("pca_pagina1")

    def portal(url: str):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if q["dataInicio"] == "20260101" and q["pagina"] == "1":
            return 200, json.dumps({**pagina1, "paginasRestantes": 0, "totalPaginas": 1}).encode()  # só a página 1 de 915 itens
        return 204, b""

    with pytest.raises(plano_anual.LeituraIncompleta, match="915"):
        plano_anual.ler_plano(cliente(portal), CNPJ, 2026, HOJE)
    assert con.execute("SELECT count(*) FROM item_do_plano_anual").fetchone()[0] == 0


def test_cnpj_mal_formado_e_recusado():
    with pytest.raises(ValueError):
        plano_anual.ler_plano(cliente(PortalGravado()), "18.715.508/0001-31", 2026, HOJE)


def test_sem_plano_publicado_devolve_lista_vazia():
    assert plano_anual.ler_plano(cliente(PortalGravado()), "11111111000191", 2027, HOJE) == []


# ---------- a gravação do plano ----------

def test_grava_580_itens_e_a_segunda_leitura_grava_zero(con):
    plano = plano_anual.ler_plano(cliente(PortalGravado()), CNPJ, 2026, HOJE)[0]
    primeiro = banco.gravar_plano(con, plano, AGORA)
    assert (primeiro.novos, primeiro.alterados, primeiro.retirados) == (580, 0, 0)
    assert con.execute("SELECT count(*) FROM item_do_plano_anual").fetchone()[0] == 580
    assert float(con.execute("SELECT sum(valor_total) FROM item_do_plano_anual").fetchone()[0]) == pytest.approx(1_643_502_889.79, abs=0.01)
    segundo = banco.gravar_plano(con, plano, "2026-12-19T14:00:00Z")
    assert segundo.sem_mudanca
    assert con.execute("SELECT count(*) FROM mudanca_do_plano_anual").fetchone()[0] == 580  # só os 580 "novo" da primeira
    cab = con.execute("SELECT total_de_itens, lido_em, conferido_em FROM plano_anual_de_contratacoes").fetchone()
    assert tuple(cab) == (580, AGORA, "2026-12-19T14:00:00Z")
    leitura = con.execute("SELECT total_na_fonte, total_gravado FROM leitura_do_portal_por_orgao WHERE tipo = 'plano'").fetchone()
    assert tuple(leitura) == (580, 580)


def test_item_alterado_novo_e_retirado_entram_no_historico(con):
    plano = plano_anual.ler_plano(cliente(PortalGravado()), CNPJ, 2026, HOJE)[0]
    banco.gravar_plano(con, plano, AGORA)
    itens = [dict(i) for i in plano.itens]
    alterado, retirado = itens[0], itens[1]
    antes_valor = alterado["valor_total"]
    alterado["valor_total"] = antes_valor + 100.0
    alterado["atualizado_no_portal_em"] = "2026-12-20T09:00:00"
    itens.pop(1)
    itens.append({**itens[2], "numero_item": 9999, "descricao": "ITEM NOVO"})
    novo_plano = plano_anual.PlanoLido(plano.id_pca, plano.cnpj_orgao, plano.ano, plano.cabecalho, itens)
    r = banco.gravar_plano(con, novo_plano, "2026-12-21T08:00:00Z")
    assert (r.novos, r.alterados, r.retirados) == (1, 1, 1)
    mudancas = {(m[0], m[1]): m for m in con.execute(
        "SELECT numero_item, tipo, antes, depois FROM mudanca_do_plano_anual WHERE registrada_em = %s", ("2026-12-21T08:00:00Z",)).fetchall()}
    assert set(mudancas) == {(alterado["numero_item"], "alterado"), (retirado["numero_item"], "retirado"), (9999, "novo")}
    antes = json.loads(mudancas[(alterado["numero_item"], "alterado")][2])
    depois = json.loads(mudancas[(alterado["numero_item"], "alterado")][3])
    assert antes["valor_total"] == antes_valor and depois["valor_total"] == antes_valor + 100.0
    assert con.execute("SELECT retirado_em FROM item_do_plano_anual WHERE numero_item = %s", (retirado["numero_item"],)).fetchone()[0] \
        == "2026-12-21T08:00:00Z"
    # o item que volta a aparecer deixa de estar retirado e entra no histórico como alterado
    volta = plano_anual.PlanoLido(plano.id_pca, plano.cnpj_orgao, plano.ano, plano.cabecalho, plano.itens)
    banco.gravar_plano(con, volta, "2026-12-22T08:00:00Z")
    assert con.execute("SELECT retirado_em FROM item_do_plano_anual WHERE numero_item = %s", (retirado["numero_item"],)).fetchone()[0] is None


def test_so_a_hora_de_atualizacao_do_portal_mudar_nao_vira_mudanca(con):
    plano = plano_anual.ler_plano(cliente(PortalGravado()), CNPJ, 2026, HOJE)[0]
    banco.gravar_plano(con, plano, AGORA)
    itens = [{**i, "atualizado_no_portal_em": "2026-12-30T00:00:00"} for i in plano.itens]
    r = banco.gravar_plano(con, plano_anual.PlanoLido(plano.id_pca, plano.cnpj_orgao, plano.ano, plano.cabecalho, itens), AGORA)
    assert r.sem_mudanca


# ---------- as compras ----------

def test_cinquenta_compras_de_pregao_eletronico_viram_linhas_com_unidade_e_endereco():
    lidas = compras_do_orgao.ler_compras(cliente(PortalGravado()), CNPJ, dt.date(2026, 1, 1), HOJE)
    assert [c.modalidade for c in lidas] == list(range(1, 14))
    pregao = lidas[5]
    assert pregao.total_na_fonte == 50 and len(pregao.linhas) == 50
    assert sum(len(c.linhas) for c in lidas) == 50
    primeira = pregao.linhas[0]
    assert primeira["chave_origem"] == "18715508000131-1-000002/2026"
    assert primeira["unidade"] == "Secretaria Municipal de Saúde"
    assert primeira["ano_da_compra"] == 2026 and primeira["numero_da_compra"] == "59"
    assert primeira["link_do_portal"] == "https://pncp.gov.br/app/editais/18715508000131/2026/2"
    assert primeira["valor_estimado"] == 6586750.98 and primeira["valor_final"] == 4114781.79
    assert primeira["registro_preco"] == 1 and primeira["cancelada"] == 0
    assert primeira["publicada_em"] == "2026-01-07T09:06:51-03:00"


def test_compra_publicada_antes_de_janeiro_nao_foi_pedida():
    portal = PortalGravado()
    compras_do_orgao.ler_compras(cliente(portal), CNPJ, dt.date(2026, 1, 1), HOJE, modalidades=(6,))
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(portal.urls[0]).query))
    assert (q["dataInicial"], q["dataFinal"]) == ("20260101", "20261218")


def test_periodo_maior_que_um_ano_e_recusado():
    with pytest.raises(ValueError, match="365"):
        compras_do_orgao.ler_compras(cliente(PortalGravado()), CNPJ, dt.date(2025, 1, 1), HOJE)


def test_leitura_com_menos_compras_que_o_portal_disse_ter_recusa():
    # a página 2 (as 20 compras restantes) não foi gravada e o portal simulado responde 204 nela
    with pytest.raises(pncp.FonteFora, match="pagina 2: vazia no meio da lista"):
        compras_do_orgao.ler_modalidade(cliente(PortalGravado(compras_de_uma_pagina=False)), CNPJ, "20260101", "20261218", 6)
    # e a que declara 70 numa página só, com 50 compras, também não passa
    portal = PortalGravado()
    portal.compras["totalRegistros"] = 70
    with pytest.raises(compras_do_orgao.LeituraIncompleta, match="70 compras .* vieram 50 diferentes"):
        compras_do_orgao.ler_modalidade(cliente(portal), CNPJ, "20260101", "20261218", 6)


def test_link_de_numero_de_controle_estranho_e_nulo():
    assert compras_do_orgao.link_da_compra("sem-formato") is None
    assert compras_do_orgao.link_da_compra(None) is None


def test_grava_as_compras_sem_duplicar_e_confere_o_total_por_modalidade(con):
    lidas = compras_do_orgao.ler_compras(cliente(PortalGravado()), CNPJ, dt.date(2026, 1, 1), HOJE)
    r = banco.gravar_compras(con, CNPJ, dt.date(2026, 1, 1), HOJE, lidas, AGORA)
    assert r.por_modalidade[6] == (50, 50) and r.por_modalidade[8] == (0, 0) and r.total_no_banco == 50
    assert con.execute("SELECT count(*) FROM compra_publicada_do_orgao").fetchone()[0] == 50
    r2 = banco.gravar_compras(con, CNPJ, dt.date(2026, 1, 1), HOJE, lidas, "2026-12-19T14:00:00Z")
    assert r2.total_no_banco == 50
    assert con.execute("SELECT count(*) FROM compra_publicada_do_orgao").fetchone()[0] == 50
    assert con.execute("SELECT min(lido_em) FROM compra_publicada_do_orgao").fetchone()[0] == AGORA  # a primeira leitura fica
    assert con.execute("SELECT min(atualizado_em) FROM compra_publicada_do_orgao").fetchone()[0] == "2026-12-19T14:00:00Z"
    por_secretaria = dict(con.execute("SELECT unidade, count(*) FROM compra_publicada_do_orgao GROUP BY unidade").fetchall())
    assert sum(por_secretaria.values()) == 50 and "Secretaria Municipal de Saúde" in por_secretaria


# ---------- a rotina ----------

def test_rotina_le_o_ano_corrente_e_o_seguinte_e_diz_sem_mudanca_na_segunda_rodada(con):
    c = cliente(PortalGravado())
    primeira = rotina_do_piloto.rodar_plano(con, c, [CNPJ], HOJE, AGORA)
    assert [(r.ano, r.itens_lidos) for r in primeira] == [(2026, 580)]  # 2027 não tem plano publicado
    assert rotina_do_piloto.resumo_do_plano(primeira).startswith("18715508000131-0-000001/2026: 580 novos")
    segunda = rotina_do_piloto.rodar_plano(con, c, [CNPJ], HOJE, "2026-12-19T14:00:00Z")
    assert rotina_do_piloto.resumo_do_plano(segunda) == "sem mudança"


def test_rotina_de_plano_sem_plano_algum_diz_isso():
    assert rotina_do_piloto.resumo_do_plano([]) == "nenhum plano publicado"


def test_rotina_das_compras_le_de_janeiro_ate_hoje(con):
    r = rotina_do_piloto.rodar_compras(con, cliente(PortalGravado()), [CNPJ], HOJE, AGORA)
    assert len(r) == 1 and r[0].total_no_banco == 50


def test_falha_do_portal_sobe_como_excecao_para_o_alarme(con):
    c = pncp.Cliente(buscar=lambda url: (503, b""), dormir=lambda s: None, relogio=lambda: 0.0, tentativas=1)
    with pytest.raises(pncp.FonteFora):
        rotina_do_piloto.rodar_plano(con, c, [CNPJ], HOJE, AGORA)
