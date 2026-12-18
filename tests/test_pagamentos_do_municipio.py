"""Os pagamentos da prefeitura por credor e o órgão que só recebe dinheiro dela (18/12/2026, migração 0012 (0015 depois das PRs 174, 177 e 179)).

O portal é um simulado do formulário Livewire, montado com o arquivo CSV gravado de verdade (tests/fixtures/pagamentos_2025-01.csv.txt,
cortado em órgãos e em três credores fictícios). Nenhuma chamada à rede, e o banco é o Postgres de teste."""
from __future__ import annotations

import base64
import datetime as dt
import html
import json
import urllib.error
from pathlib import Path

import pytest
from test_compras_leitor import CLIENTE, SEM_LIMITE

from contato import compras_leitor, db
from contato import pagamentos_do_municipio as pm
from contato.lambdas import EventoInvalido, compras_banco

CSV = (Path(__file__).parent / "fixtures" / "pagamentos_2025-01.csv.txt").read_text(encoding="utf-8")
HOJE = dt.date(2026, 12, 18)
PMMG = "16695025000197"


class Livewire:
    """O portal de mentira: abre a página, aceita 'pesquisar' e entrega o CSV em 'exportarCsv'. Guarda o que recebeu."""

    def __init__(self, csv_do_mes: str = CSV, recusa_na_pagina: int | None = None, desafio: bool = False) -> None:
        self.csv, self.recusa, self.desafio = csv_do_mes, recusa_na_pagina, desafio
        self.pedidos: list = []
        self.snapshot = json.dumps({"data": {"anoPagementoDespesa": None}, "memo": {"name": "pagamentos"}})

    def __call__(self, pedido) -> bytes:
        self.pedidos.append(pedido)
        if self.recusa is not None:
            raise pm.PortalRecusou(f"o portal respondeu {self.recusa} a x")
        if pedido.get_method() == "GET":
            if self.desafio:
                return b"<html><title>Just a moment...</title></html>"
            cabecalho = json.dumps({"data": {"anoDespesaConvenio": None}})
            return (f'<div data-csrf="TOKEN" wire:snapshot="{html.escape(cabecalho)}"></div>'
                    f'<div wire:snapshot="{html.escape(self.snapshot)}"></div>').encode()
        corpo = json.loads(pedido.data)
        componente = corpo["components"][0]
        chamada = componente["calls"][0]["method"]
        assert corpo["_token"] == "TOKEN" and pedido.get_header("User-agent") == pm.AGENTE
        if chamada == "pesquisar":
            return json.dumps({"components": [{"snapshot": '{"depois":"pesquisar"}', "effects": {"html": "ok"}}]}).encode()
        assert componente["snapshot"] == '{"depois":"pesquisar"}'
        return json.dumps({"components": [{"snapshot": "{}", "effects": {"download": {
            "content": base64.b64encode(self.csv.encode()).decode()}}}]}).encode()


def portal(**kw) -> tuple[pm.Portal, Livewire, list]:
    servidor, pausas = Livewire(**kw), []
    return pm.Portal("https://portal.exemplo", "1", abrir=servidor, dormir=pausas.append), servidor, pausas


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    def _pedir(op, argumentos):
        argumentos = json.loads(json.dumps(argumentos))
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    return _pedir


# ---------- o CSV e o filtro ----------

def test_o_csv_gravado_vira_pagamentos_e_so_o_credor_publico_fica():
    linhas = pm.ler_csv(CSV)
    assert linhas[0] == {"credor": "POLÍCIA MILITAR DE MINAS GERAIS", "nap": "44874", "tipo": "Restos a Pagar", "data": "20/12/2024",
                         "centavos": 12244897}
    por_credor = {a["credor"]: a for a in pm.agregar(linhas, 2025, 1)}
    assert por_credor["POLÍCIA MILITAR DE MINAS GERAIS"]["pagamentos"] == 3
    assert por_credor["POLÍCIA MILITAR DE MINAS GERAIS"]["naps"].split(",")[0] == "44874"
    assert "PADARIA FICTICIA LTDA" not in por_credor and "JOAO FICTICIO DA SILVA" not in por_credor
    assert {"CAMARA MUNICIPAL DE CONTAGEM", "SECRETARIA DE ESTADO DA SAUDE", "INSTITUTO ESTADUAL DE TESTE"} <= set(por_credor)


def test_csv_que_mudou_de_colunas_para_a_leitura():
    with pytest.raises(pm.PagamentosInvalidos, match="mudou"):
        pm.ler_csv('"Credor","Valor"\n"X","R$1,00"\n')


@pytest.mark.parametrize("credor,orgao,casa", [
    ("POLÍCIA MILITAR DE MINAS GERAIS", "POLICIA MILITAR DO ESTADO DE MINAS GERAIS", True),
    ("Secretaria de Estado de Fazenda de Minas Gerais", "SECRETARIA DE ESTADO DE FAZENDA DE MINAS GERAIS", True),
    ("SECRETARIA DE ESTADO DA SAUDE", "SECRETARIA DE ESTADO DE FAZENDA DE MINAS GERAIS", False),
    ("PADARIA", "PADARIA FICTICIA", False)])
def test_o_nome_do_credor_casa_so_com_o_mesmo_orgao(credor, orgao, casa):
    assert pm.nomes_casam(credor, orgao) is casa


# ---------- o portal ----------

def test_o_portal_pesquisa_o_mes_e_baixa_o_csv_com_3_segundos_entre_pedidos():
    p, servidor, pausas = portal()
    assert p.ler_mes(2025, 1) == CSV
    assert pausas == [3.0, 3.0, 3.0]
    pesquisa = json.loads(servidor.pedidos[1].data)["components"][0]["updates"]
    assert pesquisa == {"anoPagementoDespesa": "2025", "dataInicialPagementoDespesa": "2025-01-01",
                        "dataFinalPagementoDespesa": "2025-01-31", "ugPagementoDespesa": "1"}


def test_o_portal_escolhe_o_snapshot_do_proprio_formulario_e_nao_o_primeiro_da_pagina():
    p, servidor, _ = portal()
    p.ler_mes(2025, 2)
    assert json.loads(servidor.pedidos[1].data)["components"][0]["snapshot"] == servidor.snapshot


@pytest.mark.parametrize("kw,texto", [({"recusa_na_pagina": 429}, "429"), ({"desafio": True}, "teste de robo")])
def test_recusa_ou_desafio_para_a_leitura_sem_tentar_outro_caminho(kw, texto):
    p, servidor, _ = portal(**kw)
    with pytest.raises(pm.PortalRecusou, match=texto):
        p.ler_mes(2025, 1)
    assert len(servidor.pedidos) == 1


def test_erro_de_rede_vira_recusa_sem_o_endereco_do_pedido():
    p = pm.Portal("https://portal.exemplo", "1")
    p._opener.open = lambda *a, **k: (_ for _ in ()).throw(urllib.error.HTTPError("u", 403, "x", {}, None))  # type: ignore[method-assign]
    with pytest.raises(pm.PortalRecusou, match="403"):
        p.ler_mes(2025, 1)


def test_os_meses_da_rodada_sao_o_anterior_e_o_corrente():
    assert pm.meses_da_rodada(dt.date(2026, 1, 3)) == [(2025, 12), (2026, 1)]


# ---------- o banco ----------

def test_a_rotina_grava_liga_o_pmmg_e_repetir_nao_muda_nada(con, pedir):
    p, _, _ = portal()
    r = pm.ler_e_gravar(p, pedir, HOJE, meses=[(2025, 1)])
    assert r["completo"] and r["credores_publicos"] == 5
    assert con.execute("SELECT count(*) FROM pagamento_a_credor").fetchone()[0] == 5
    linha = con.execute("SELECT situacao, origem, prova FROM orgao_do_cliente WHERE cnpj = %s", (PMMG,)).fetchone()
    assert linha["situacao"] == "incluido" and "pagamento" in linha["prova"].lower()
    segunda = pm.ler_e_gravar(portal()[0], pedir, HOJE, meses=[(2025, 1)])
    assert segunda["meses"][0]["novos"] == 0 and segunda["meses"][0]["mudados"] == 0 and segunda["meses"][0]["iguais"] == 5


def test_credor_publico_sem_cnpj_fica_na_lista_e_nao_some(con, pedir):
    pm.ler_e_gravar(portal()[0], pedir, HOJE, meses=[(2025, 1)])
    sem = {c["credor"]: c for c in pedir("pagamentos_do_municipio.sem_cnpj", {})["credores"]}
    assert sem["SECRETARIA DE ESTADO DA SAUDE"]["valor_centavos"] == 100050
    assert "nenhum CNPJ" in sem["SECRETARIA DE ESTADO DA SAUDE"]["motivo"]
    assert "POLÍCIA MILITAR DE MINAS GERAIS" not in sem


def test_a_camara_e_o_pmmg_da_semente_ganham_a_prova_e_a_decisao_de_pessoa_nao_muda(con, pedir):
    con.execute("UPDATE orgao_do_cliente SET situacao = 'excecao', origem = 'pessoa', motivo = 'decidido por uma pessoa' WHERE cnpj = %s", (PMMG,))
    pm.ler_e_gravar(portal()[0], pedir, HOJE, meses=[(2025, 1)])
    assert con.execute("SELECT situacao FROM orgao_do_cliente WHERE cnpj = %s", (PMMG,)).fetchone()[0] == "excecao"
    camara = con.execute("SELECT situacao, prova FROM orgao_do_cliente WHERE cnpj = '18561209000190'").fetchone()
    assert camara["situacao"] == "incluido" and "lei_5539" in camara["prova"] and "lei_e_anexo_n_5679" in camara["prova"]


def test_a_migracao_traz_a_prova_dos_nove_cnpjs_das_168_compras(con):
    linhas = {l["cnpj"]: l for l in con.execute("SELECT cnpj, situacao, prova, motivo FROM orgao_do_cliente").fetchall()}
    incluidos = ["16695025000197", "16907746000113", "17504325000104", "05487631000109", "00394494010441", "00394494011928", "00394494011090"]
    assert all(linhas[c]["situacao"] == "incluido" and linhas[c]["prova"] for c in incluidos)
    for c in ("03389126000198", "17322264000164", "65179400000151"):
        assert linhas[c]["situacao"] == "duvida" and linhas[c]["prova"] is None and "Procurado em 18/12/2026" in linhas[c]["motivo"]


def test_as_operacoes_da_lambda_recusam_evento_fora_do_formato(con):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "pagamentos_do_municipio.gravar", {"ano": 2025})
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "pagamentos_do_municipio.gravar", {"ano": 2025, "mes": 13, "hoje": "2026-12-18", "credores": [], "linhas_lidas": 0})
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "pagamentos_do_municipio.ligar", {"dia": "ontem"})


# ---------- a porta do leitor ----------

def test_a_porta_do_leitor_roda_pagamentos_ler_e_recusa_campo_fora_da_lista(pedir):
    p, _, _ = portal()
    r = compras_leitor.rodar("pagamentos.ler", {"hoje": "2026-12-18"}, CLIENTE, pedir, prazo=SEM_LIMITE, portal_de_pagamentos=p)
    assert r["completo"] and [m["mes"] for m in r["meses"]] == ["2026-11", "2026-12"]
    with pytest.raises(ValueError, match="aceita so"):
        compras_leitor.rodar("pagamentos.ler", {"cnpj": "1"}, CLIENTE, pedir, prazo=SEM_LIMITE)


def test_recusa_do_portal_volta_incompleta_com_o_motivo(pedir):
    p, _, _ = portal(recusa_na_pagina=403)
    r = compras_leitor.rodar("pagamentos.ler", {"hoje": "2026-12-18"}, CLIENTE, pedir, prazo=SEM_LIMITE, portal_de_pagamentos=p)
    assert r["completo"] is False and "403" in r["pendentes"][0]
