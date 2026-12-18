"""Os leitores do portal federal que rodam fora da rede privada e gravam pela função do banco do piloto (terceiro pacote, 18/12/2026).

O portal é simulado com as respostas gravadas de verdade em 18/12/2026 (tests/fixtures/portal_orgao/): nenhuma chamada à rede.
A função do banco do piloto é a de verdade (compras_banco.executar) sobre o Postgres de teste, então cada prova passa pelo mesmo
caminho da nuvem: leitor, pedido em JSON, validação da operação e gravação."""
from __future__ import annotations

import copy
import datetime as dt
import gzip
import json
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
CLIENTE = {"cnpjs": [CNPJ], "compras_desde": dt.date(2026, 1, 1), "funcao_do_banco": "carga-mapa-compras-banco"}


def gravado(nome: str) -> dict:
    return json.loads(gzip.open(PASTA / f"{nome}.json.gz").read())


class Portal:
    """O portal de mentira. Plano: as duas páginas gravadas. Compras: o pregão eletrônico em `paginas` páginas de 50 (as 50
    compras gravadas repetidas com número de controle diferente). Qualquer outra consulta devolve 204."""

    def __init__(self, paginas: int = 1, total: int | None = None) -> None:
        self.urls: list[str] = []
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

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        partes = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(partes.query).items()}
        if partes.path.endswith("/pca/atualizacao") and q["cnpj"] == CNPJ and q["dataInicio"] == "20260101":
            return 200, json.dumps(self.plano[int(q["pagina"])]).encode()
        if partes.path.endswith("/contratacoes/publicacao") and q["cnpj"] == CNPJ and q["codigoModalidadeContratacao"] == "6" \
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
    assert primeira["por_modalidade"][f"{CNPJ}/2026/6"] == {"total_na_fonte": 50, "no_banco": 50}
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
    assert primeira["pendentes"] == [f"{CNPJ}/2026/modalidade 6/pagina 3"]
    antes = len(portal.urls)
    segunda = compras_leitor.ler_compras(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE, modalidades=[6])
    assert segunda["completo"] and segunda["paginas_lidas"] == 1 and segunda["compras_novas"] == 50
    assert len(portal.urls) == antes + 1  # só a página 3 foi ao portal
    assert segunda["por_modalidade"][f"{CNPJ}/2026/6"] == {"total_na_fonte": 150, "no_banco": 150}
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
    estado = pedir("compras_do_orgao.estado", {"cnpj": CNPJ, "ano": 2026, "ciclo": HOJE.isoformat()})["modalidades"]["6"]
    assert estado["proxima_pagina"] == 1 and estado["recebidos"] == 0 and estado["concluida"] is False


def test_modalidade_sem_compra_conclui_com_total_zero(con, pedir):
    r = compras_leitor.ler_compras(pedir, cliente(Portal()), CLIENTE, HOJE, SEM_LIMITE, modalidades=[8])
    assert r["completo"] and r["modalidades_concluidas"] == 1 and r["por_modalidade"][f"{CNPJ}/2026/8"] == {"total_na_fonte": 0, "no_banco": 0}


def test_as_janelas_de_compras_sao_de_um_ano_e_nao_passam_de_hoje():
    assert compras_leitor.janelas_de_compras(dt.date(2026, 1, 1), HOJE) == [(dt.date(2026, 1, 1), HOJE)]
    assert compras_leitor.janelas_de_compras(dt.date(2026, 1, 1), dt.date(2027, 2, 3)) == [
        (dt.date(2026, 1, 1), dt.date(2026, 12, 31)), (dt.date(2027, 1, 1), dt.date(2027, 2, 3))]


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

def chamar_porta(op, argumentos, pedir, portal=None, prazo=SEM_LIMITE):
    portal = portal or Portal()
    return compras_leitor.rodar(op, argumentos, CLIENTE, pedir, prazo=prazo, cliente_de_compras=cliente(portal), cliente_do_plano=cliente(portal))


def test_a_rotina_do_plano_le_o_ano_corrente_e_o_seguinte_e_aceita_hoje_simulado(con, pedir):
    r = chamar_porta("plano.rotina", {"modo": "mensal", "hoje": "2026-12-18"}, pedir)
    assert r["modo"] == "mensal" and r["anos"] == [2026, 2027] and r["completo"] and r["planos"][0]["itens_lidos"] == 580
    de_novo = chamar_porta("plano.rotina", {"modo": "anual", "hoje": "2026-12-18"}, pedir)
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


def test_o_cadastro_da_instancia_traz_cnpjs_data_inicial_e_funcao_do_banco():
    cliente_cfg = compras_leitor.cliente_da_config(config.carregar("compras"))
    assert cliente_cfg["compras_desde"] == dt.date(2026, 1, 1) and cliente_cfg["funcao_do_banco"] == "carga-mapa-compras-banco"
    assert CNPJ in cliente_cfg["cnpjs"]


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


def test_o_papel_dos_leitores_so_chama_a_funcao_do_banco_do_piloto():
    politica = LEITOR_TF.split('data "aws_iam_policy_document" "compras_leitor"')[1].split('resource "aws_iam_role" "compras_leitor"')[0]
    assert politica.count('"lambda:InvokeFunction"') == 1 and "function:${local.nome_compras_banco}" in politica
    assert "lambda:*" not in politica and "captacao" not in politica and "var.funcao_banco" not in politica
    assert "permissions_boundary = local.teto_dos_servicos" in LEITOR_TF
    assert 'name   = "chama-o-banco-do-piloto"' in LEITOR_TF


def test_os_tres_relogios_mandam_o_mesmo_evento_do_disparo_simulado():
    assert 'jsonencode({ op = "compras.ler" })' in LEITOR_TF
    assert 'jsonencode({ op = "plano.rotina", modo = "mensal" })' in LEITOR_TF
    assert 'jsonencode({ op = "plano.rotina", modo = "anual" })' in LEITOR_TF
    assert 'cron(30 3 * * ? *)' in LEITOR_TF and 'cron(0 4 1 * ? *)' in LEITOR_TF and 'cron(30 4 2 1 ? *)' in LEITOR_TF
    assert LEITOR_TF.count("maximum_retry_attempts = 0") == 3
    assert LEITOR_TF.count('schedule_expression_timezone = "America/Sao_Paulo"') == 3
    assert "aws_vpc_endpoint" not in LEITOR_TF and "aws_nat_gateway" not in LEITOR_TF


def test_o_pacote_do_piloto_leva_o_cliente_do_portal_e_a_funcao_dos_leitores():
    script = (RAIZ / "scripts" / "aws" / "montar_pacote_lambda.sh").read_text(encoding="utf-8")
    assert '"pncp.py", "compra.py", "publicacao.py"' in script and '"contato/lambdas/compras_leitor.py"' in script
