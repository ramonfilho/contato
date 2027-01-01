"""Os leitores do portal federal que rodam fora da rede privada e gravam pela função do banco do piloto (terceiro pacote, 18/12/2026).

O portal é simulado com as respostas gravadas de verdade em 18/12/2026 (tests/fixtures/portal_orgao/): nenhuma chamada à rede.
A função do banco do piloto é a de verdade (compras_banco.executar) sobre o Postgres de teste, então cada prova passa pelo mesmo
caminho da nuvem: leitor, pedido em JSON, validação da operação e gravação."""
from __future__ import annotations

import datetime as dt
import gzip
import json
import re
import urllib.parse
from pathlib import Path

import pytest

from carga_mapa import pncp
from contato import compras_leitor, config, db
from contato.lambdas import compras_banco, compras_leitor as lambda_leitor
from tests.test_recusas_no_banco import BancoDasMarcas, passam_os_dias

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "tests" / "fixtures" / "portal_orgao"
TERRAFORM = RAIZ / "carga_mapa" / "terraform"
CNPJ = "18715508000131"
HOJE = dt.date(2026, 12, 18)
OUTRO_CNPJ = "11111111000191"  # um órgão fictício, sem plano publicado
CLIENTE = {"cnpjs": [CNPJ], "funcao_do_banco": "carga-mapa-compras-banco"}


def gravado(nome: str) -> dict:
    return json.loads(gzip.open(PASTA / f"{nome}.json.gz").read())


class Portal:
    """O portal de mentira: as duas páginas gravadas do plano de 2026. Qualquer outra consulta devolve 204."""

    def __init__(self) -> None:
        self.urls: list[str] = []
        self.plano = {n: gravado(f"pca_pagina{n}") for n in (1, 2)}

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        partes = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(partes.query).items()}
        if partes.path.endswith("/pca/atualizacao") and q["cnpj"] == CNPJ and q["dataInicio"] == "20260101":
            return 200, json.dumps(self.plano[int(q["pagina"])]).encode()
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
    return compras_leitor.rodar(op, argumentos, CLIENTE, pedir, prazo=prazo, cliente_do_plano=cliente(portal), dormir=lambda s: None)


def test_a_rotina_do_plano_le_o_ano_corrente_e_o_seguinte_e_aceita_hoje_simulado(con, pedir):
    acesso_do_piloto.semear_cadastro(con, CADASTRO_REAL)
    r = chamar_porta("plano.rotina", {"modo": "mensal", "hoje": "2026-12-01"}, pedir)
    assert r["modo"] == "mensal" and r["anos"] == [2026, 2027] and r["completo"] and r["planos"][0]["itens_lidos"] == 580
    de_novo = chamar_porta("plano.rotina", {"modo": "anual", "hoje": "2026-12-01"}, pedir)
    assert de_novo["modo"] == "anual" and de_novo["resumo"] == "sem mudança"


@pytest.mark.parametrize("op, argumentos", [
    ("plano.ler", {"sql": "x"}), ("plano.ler", {"cnpj": "00000000000000"}), ("plano.ler", {"hoje": "18/12/2026"}),
    ("plano.ler", {"ano": "2026"}), ("plano.rotina", {"modo": "diario"}), ("compras.ler", {}), ("apaga", {})])
def test_evento_fora_da_lista_e_recusado_antes_de_ir_ao_portal(con, pedir, op, argumentos):
    portal = Portal()
    with pytest.raises(ValueError):
        chamar_porta(op, argumentos, pedir, portal)
    assert portal.urls == []


def test_a_funcao_levanta_erro_em_evento_ruim_e_devolve_ok_em_evento_bom(con, pedir, monkeypatch):
    acesso_do_piloto.semear_cadastro(con, CADASTRO_REAL)
    portal = Portal()
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: pedir)
    monkeypatch.setattr(pncp, "Cliente", lambda: cliente(portal))

    class Contexto:
        def get_remaining_time_in_millis(self):
            return 900_000

    resposta = lambda_leitor.handler({"op": "plano.rotina", "modo": "mensal", "hoje": "2026-12-18"}, Contexto())
    assert resposta["ok"] is True and resposta["op"] == "plano.rotina" and resposta["resultado"]["completo"] is True
    resposta = lambda_leitor.handler({"op": "plano.ler", "hoje": "2026-12-18", "ano": 2026, "cnpj": CNPJ})
    assert resposta["resultado"]["planos"][0]["sem_mudanca"] is True
    for evento in ({"op": "outra"}, {"op": "compras.ler"}, {"op": "plano.ler", "sql": "x"}, "texto"):
        with pytest.raises(RuntimeError):
            lambda_leitor.handler(evento)


def test_o_cadastro_da_instancia_traz_a_funcao_do_banco_e_a_lista_vem_do_banco(pedir):
    cfg = config.carregar("compras")
    cliente_cfg = compras_leitor.cliente_da_config(cfg)
    assert cliente_cfg["funcao_do_banco"] == "carga-mapa-compras-banco"
    assert dt.date.fromisoformat(cfg.dados["leitor"]["compras_desde"]) == dt.date(2024, 1, 1)  # a cópia das 23:50 usa esta data
    assert cliente_cfg["cnpjs"] == []  # a lista dos órgãos não mora mais no cadastro
    com_lista = compras_leitor.com_orgaos_do_banco(cliente_cfg, pedir)
    # 31 da semente e 7 com prova de dinheiro (migracao 0012), menos a TransCon, a FUNEC e a Câmara (migracao 0026) e os 7 do Estado e da União (migracao 0033)
    assert CNPJ in com_lista["cnpjs"] and len(com_lista["cnpjs"]) == 28


# ---------- a função do banco recusa o que não é da lista ----------

def test_gravar_o_plano_recusa_campo_a_mais_e_dado_incompleto(con):
    assert "plano_anual.gravar" in compras_banco.OPERACOES
    for argumentos in ({"sql": "DROP TABLE x"}, {"plano": {"id_pca": "1", "cnpj_orgao": CNPJ, "ano": 2026, "cabecalho": {},
                                                           "itens": [{"numero_item": 1}]}}):
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, "plano_anual.gravar", argumentos)


def test_a_leitura_das_compras_pelo_portal_saiu_inteira(con):
    """24/12/2026: as compras vêm da cópia das 23:50, e a leitura própria do piloto, que somava páginas, não tem mais nenhuma porta."""
    assert not [op for op in compras_leitor.OPERACOES if op.startswith("compras.")]
    for op in ("compras_do_orgao.estado", "compras_do_orgao.gravar_pagina"):
        assert op not in compras_banco.OPERACOES
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, op, {})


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
    # os pagamentos (26/12/2026): quatro horas no mesmo dia, e o evento diz qual é a última
    ate, horas = re.search(r'jsonencode\({ op = "pagamentos.ler", tenta_ate = (\d+) }\)', LEITOR_TF).group(1), re.search(r'"cron\(0 ([\d,]+) \* \* \? \*\)"', LEITOR_TF).group(1)
    assert horas.split(",") == ["5", "7", "9", "11"] and horas.split(",")[-1] == ate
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


# ---------- a secretaria de cada linha, como o portal federal a traz (31/12/2026) ----------

from contato import acesso_do_piloto, banco_do_piloto, plano_pdf, secretaria_do_plano  # noqa: E402

CADASTRO_REAL = json.loads((RAIZ / "contato" / "dados" / "cadastro_do_piloto_de_compras.json").read_text(encoding="utf-8"))
ID_DE_2026, ID_DE_2027 = f"{CNPJ}-0-000001/2026", f"{CNPJ}-0-000001/2027"


class PortalComOsDoisAnos(Portal):
    """O portal de 31/12/2026: o plano de 2026 com 153 das 580 secretarias, e o de 2027, aqui com 3 linhas, sem nenhuma."""

    def __init__(self) -> None:
        super().__init__()
        de_2026 = next(p for p in self.plano[2]["data"] if p["anoPca"] == 2026)
        self.de_2027 = {**de_2026, "anoPca": 2027, "idPcaPncp": ID_DE_2027, "itens": [
            {**de_2026["itens"][0], "numeroItem": n, "unidadeRequisitante": None, "grupoContratacaoCodigo": f"{n}-2027"} for n in (1, 2, 3)]}
        self.plano[2] = {**self.plano[2], "data": [*self.plano[2]["data"], self.de_2027]}
        self.conta_certo()

    def itens(self, ano: int) -> list[dict]:
        return [i for pagina in self.plano.values() for p in pagina["data"] if p["anoPca"] == ano for i in p["itens"]]

    def conta_certo(self) -> None:
        total = sum(len(p["itens"]) for pagina in self.plano.values() for p in pagina["data"])
        self.plano = {n: {**pagina, "totalRegistros": total} for n, pagina in self.plano.items()}


def secretarias(con, id_pca: str = ID_DE_2026) -> dict[int, tuple]:
    return {l["numero_item"]: tuple(l) for l in con.execute("SELECT * FROM secretaria_do_item_do_plano WHERE id_pca = %s", (id_pca,)).fetchall()}


def rotina(pedir, portal, hoje: str = "2026-12-31") -> dict:
    return compras_leitor.rodar("plano.rotina", {"modo": "mensal", "hoje": hoje}, {**CLIENTE, "cnpj_do_pdf": CNPJ, "prefeitura": "contagem"}, pedir,
                                prazo=SEM_LIMITE, cliente_do_plano=cliente(portal), dormir=lambda s: None)


@pytest.fixture
def com_o_pdf_salvo(con, pedir):
    """O banco do ar em 31/12/2026: as 580 linhas de 2026 com secretaria, 153 do portal e 427 do PDF lido em 18/12/2026."""
    acesso_do_piloto.semear_cadastro(con, CADASTRO_REAL)
    compras_leitor.ler_plano(pedir, cliente(Portal()), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])
    nomes = [s["nome"] for s in CADASTRO_REAL["secretarias"]]
    linhas = [plano_pdf.LinhaDoPdf(0, f"{l['numero_item']}/2026", l["unidade_requisitante"] or nomes[l["numero_item"] % len(nomes)], l["descricao"], l["quantidade"],
                                   l["valor_unitario"], l["valor_total"], l["numero_item"])
              for l in con.execute("SELECT * FROM item_do_plano_anual WHERE id_pca = %s", (ID_DE_2026,)).fetchall()]
    pedir("secretaria_do_plano.gravar", {"prefeitura": "contagem", "id_pca": ID_DE_2026, "linhas": secretaria_do_plano.linhas_como_dicionarios(linhas)})
    salvas = secretarias(con)
    assert len(salvas) == 580 and sum(1 for l in salvas.values() if "pdf" in l) == 427
    return salvas


def test_o_leitor_nao_tem_mais_como_pedir_nada_ao_portal_da_prefeitura():
    """O robots.txt de portal.contagem.mg.gov.br proíbe /arquivos/ e /imgeditor/, as duas pastas em que os PDFs do plano estão (lido em 31/12/2026)."""
    fonte = (RAIZ / "contato" / "compras_leitor.py").read_text(encoding="utf-8")
    assert "portal.contagem.mg.gov.br" not in fonte and "urllib" not in fonte and not hasattr(compras_leitor, "buscar_do_portal_da_prefeitura")


def test_a_rotina_le_os_dois_anos_no_portal_nacional_e_nao_apaga_a_secretaria_que_ja_estava_salva(con, pedir, com_o_pdf_salvo):
    portal = PortalComOsDoisAnos()
    r = rotina(pedir, portal)
    assert r["completo"] and r["falharam"] == [] and {u.split("/api/")[0] for u in portal.urls} == {"https://www.pncp.gov.br"}
    de_2026, de_2027 = r["secretarias"]["planos"]
    assert (de_2026["ano"], de_2026["itens"], de_2026["do_portal"], de_2026["no_cadastro"], de_2026["novas"], de_2026["alteradas"]) == (2026, 580, 153, 580, 0, 0)
    assert secretarias(con) == com_o_pdf_salvo                                    # nem a hora muda
    assert (de_2027["ano"], de_2027["itens"], de_2027["do_portal"], de_2027["sem_secretaria"], de_2027["novas"]) == (2027, 3, 0, 3, 3)
    assert {l[2:7] for l in secretarias(con, ID_DE_2027).values()} == {(None, None, "nenhuma", "nao_casou", secretaria_do_plano.O_PORTAL_NAO_DIZ)}
    linha = con.execute("SELECT ano, numero_item, descricao, valor_total, grupo_contratacao_codigo FROM item_do_plano_anual WHERE id_pca = %s AND numero_item = 2", (ID_DE_2027,)).fetchone()
    assert tuple(linha) == (2027, 2, portal.de_2027["itens"][1]["descricaoItem"], portal.de_2027["itens"][1]["valorTotal"], "2-2027")
    antes = secretarias(con), secretarias(con, ID_DE_2027)
    de_novo = rotina(pedir, PortalComOsDoisAnos())
    assert de_novo["resumo"] == "sem mudança" and (secretarias(con), secretarias(con, ID_DE_2027)) == antes


def test_a_secretaria_que_o_portal_passa_a_trazer_entra_e_o_nome_fora_do_cadastro_nao_apaga_a_salva(con, pedir, com_o_pdf_salvo):
    portal = PortalComOsDoisAnos()
    sem = [i for i in portal.itens(2026) if not i["unidadeRequisitante"]][:2]
    nome = CADASTRO_REAL["secretarias"][0]["nome"]
    sem[0]["unidadeRequisitante"], sem[1]["unidadeRequisitante"] = nome, "Secretaria que o cadastro não tem"
    portal.de_2027["itens"][0]["unidadeRequisitante"], portal.de_2027["itens"][1]["unidadeRequisitante"] = nome, "Secretaria que o cadastro não tem"
    rotina(pedir, portal)
    depois, de_2027 = secretarias(con), secretarias(con, ID_DE_2027)
    assert depois[sem[0]["numeroItem"]][3:6] == (nome, "portal", "portal")
    assert depois[sem[1]["numeroItem"]] == com_o_pdf_salvo[sem[1]["numeroItem"]]
    assert de_2027[1][2] and de_2027[1][4] == "portal" and de_2027[2][2:4] == (None, "Secretaria que o cadastro não tem")
    rotina(pedir, PortalComOsDoisAnos())                                            # o portal volta a mandar vazio
    assert secretarias(con) == depois and secretarias(con, ID_DE_2027) == de_2027


def falta_um_item(portal):
    portal.plano[2] = {**portal.plano[2], "data": [{**p, "itens": p["itens"][:-1]} for p in portal.plano[2]["data"]]}


@pytest.mark.parametrize("quebra", [
    lambda portal: setattr(portal, "plano", {1: portal.plano[1], 2: {}}), falta_um_item,
    lambda portal: setattr(portal, "plano", {n: {**p, "data": [], "totalRegistros": 0} for n, p in portal.plano.items()})])
def test_a_pagina_pela_metade_ou_vazia_nao_apaga_nada_do_plano_salvo(con, pedir, com_o_pdf_salvo, quebra):
    itens = con.execute("SELECT * FROM item_do_plano_anual ORDER BY id_pca, numero_item").fetchall()
    portal = PortalComOsDoisAnos()
    quebra(portal)
    rotina(pedir, portal)
    assert [tuple(l) for l in con.execute("SELECT * FROM item_do_plano_anual ORDER BY id_pca, numero_item").fetchall()] == [tuple(l) for l in itens]
    assert secretarias(con) == com_o_pdf_salvo


@pytest.mark.parametrize("resposta", [(403, b""), (429, b""), (500, b""), (200, b"<html>captcha</html>")])
def test_a_recusa_do_portal_nao_apaga_nada_do_plano_salvo(con, pedir, com_o_pdf_salvo, resposta):
    r = rotina(pedir, PortalQueFalha(resposta, CNPJ))
    assert r["completo"] is False and len(r["falharam"]) == 1
    assert con.execute("SELECT count(*) FROM item_do_plano_anual WHERE retirado_em IS NULL AND ano = 2026").fetchone()[0] == 580
    assert secretarias(con) == com_o_pdf_salvo


def test_o_plano_revisado_guarda_a_linha_que_saiu_e_diz_de_quais_linhas_a_secretaria_e_antiga(con, pedir, com_o_pdf_salvo):
    portal = PortalComOsDoisAnos()
    mudou, so_o_valor, saiu = [i for i in portal.itens(2026) if not i["unidadeRequisitante"]][-3:]
    mudou["classificacaoSuperiorCodigo"], so_o_valor["valorTotal"] = "outra", 1.0
    for pagina in portal.plano.values():
        for p in pagina["data"]:
            p["itens"] = [i for i in p["itens"] if i is not saiu]
    portal.conta_certo()
    r = rotina(pedir, portal)
    assert [(p["alterados"], p["retirados"]) for p in r["planos"] if p["ano"] == 2026] == [(2, 1)]
    assert con.execute("SELECT count(*) FROM item_do_plano_anual WHERE id_pca = %s", (ID_DE_2026,)).fetchone()[0] == 580      # a que saiu fica, com a data
    assert secretarias(con) == com_o_pdf_salvo and r["secretarias"]["planos"][0]["mudaram_de_classe"] == [mudou["numeroItem"]]


def test_so_o_plano_do_municipio_ganha_secretaria_e_o_que_o_banco_recusa_nao_esconde_o_do_outro_ano():
    pedidos = []

    def banco(op, argumentos):
        pedidos.append((op, argumentos))
        if argumentos["id_pca"] == ID_DE_2026:
            raise compras_leitor.LeitorFalhou("a funcao do banco do piloto recusou secretaria_do_plano.do_portal")
        return {}
    planos = [{"id_pca": ID_DE_2026, "ano": 2026, "cnpj": CNPJ}, {"id_pca": None, "ano": 2027, "cnpj": CNPJ}, {"id_pca": ID_DE_2027, "ano": 2027, "cnpj": CNPJ},
              {"id_pca": f"{OUTRO_CNPJ}-0-1/2026", "ano": 2026, "cnpj": OUTRO_CNPJ}]
    r = compras_leitor.anotar_secretarias(banco, {**CLIENTE, "cnpj_do_pdf": CNPJ, "prefeitura": "contagem"}, planos)
    assert pedidos == [("secretaria_do_plano.do_portal", {"prefeitura": "contagem", "id_pca": i}) for i in (ID_DE_2026, ID_DE_2027)]
    assert r["completo"] is False and r["pendentes"] == [ID_DE_2026] and r["falharam"][0].startswith("a secretaria do plano 2026: ")


def test_a_operacao_do_plano_com_secretarias_e_recusada_com_campo_a_mais_ou_plano_que_nao_existe(con, pedir):
    acesso_do_piloto.semear_cadastro(con, CADASTRO_REAL)
    for argumentos in ({"modo": "mensal"}, {"cnpj": "00000000000000"}):
        with pytest.raises(ValueError):
            chamar_porta("plano.secretarias", argumentos, pedir)
    for argumentos in ({"prefeitura": "contagem"}, {"prefeitura": "contagem", "id_pca": ID_DE_2026, "linhas": []}, {"prefeitura": "contagem", "id_pca": ID_DE_2026},
                       {"prefeitura": "outra", "id_pca": ID_DE_2026}):
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, "secretaria_do_plano.do_portal", argumentos)


def test_o_disparo_a_mao_da_secretaria_le_so_o_municipio(con, pedir, monkeypatch):
    acesso_do_piloto.semear_cadastro(con, CADASTRO_REAL)
    portal = PortalComOsDoisAnos()
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: pedir)
    monkeypatch.setattr(pncp, "Cliente", lambda: cliente(portal))
    resposta = lambda_leitor.handler({"op": "plano.secretarias", "hoje": "2026-12-31"})
    assert resposta["ok"] is True and [p["itens"] for p in resposta["resultado"]["secretarias"]["planos"]] == [580, 3]
    assert all(f"cnpj={CNPJ}" in u for u in portal.urls)


PDF_REAL = Path.home() / "Desktop/empregabilidade/estrategia/escritorio_2026-10/portfolio/prefeituras_2026-12-03/pca_contagem/pca_2026_atualizacao_11_2026.pdf"


@pytest.mark.skipif(not PDF_REAL.exists(), reason="o PDF do plano anual so existe na maquina do Ramon")
def test_com_o_arquivo_entregue_o_cadastro_do_piloto_liga_as_580_linhas_a_uma_secretaria_e_a_rotina_as_mantem(con, pedir):
    acesso_do_piloto.semear_cadastro(con, CADASTRO_REAL)
    compras_leitor.ler_plano(pedir, cliente(Portal()), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])
    linhas = secretaria_do_plano.linhas_como_dicionarios(plano_pdf.ler_linhas(plano_pdf.texto_do_pdf(PDF_REAL)))
    g = pedir("secretaria_do_plano.gravar", {"prefeitura": "contagem", "id_pca": ID_DE_2026, "linhas": linhas})
    assert (g["linhas_do_pdf"], g["itens"], g["com_secretaria"], g["no_cadastro"]) == (580, 580, 580, 580) and g["fora_do_cadastro"] == {}
    assert g["sem_casar"] == [] and g["conflitos_com_o_portal"] == []
    antes = secretarias(con)
    rotina(pedir, PortalComOsDoisAnos())
    assert secretarias(con) == antes


# ---------- a lista maior de órgãos nas rotinas do plano (19/12/2026) ----------

def test_a_leitura_do_plano_comeca_por_quem_nunca_foi_lido_e_a_chamada_seguinte_continua_de_onde_parou(con, pedir):
    portal = Portal()
    dois = {**CLIENTE, "cnpjs": [CNPJ, OUTRO_CNPJ]}
    primeira = compras_leitor.ler_plano(pedir, cliente(portal), dois, HOJE, PrazoDe(1), anos=[2026])
    assert primeira["completo"] is False and primeira["pendentes"] == [f"{OUTRO_CNPJ}/2026"]
    portal.urls.clear()
    segunda = compras_leitor.ler_plano(pedir, cliente(portal), dois, HOJE, SEM_LIMITE, anos=[2026])
    assert segunda["completo"] and f"cnpj={OUTRO_CNPJ}" in portal.urls[0]  # o que ficou para trás vai primeiro


class PortalQueFalha(Portal):
    """O mesmo portal, com a resposta dada para os órgãos escolhidos."""

    def __init__(self, resposta: tuple[int, bytes], *cnpjs: str) -> None:
        super().__init__()
        self.resposta, self.cnpjs = resposta, cnpjs

    def __call__(self, url: str) -> tuple[int, bytes]:
        if any(f"cnpj={c}&" in url for c in self.cnpjs):
            self.urls.append(url)
            return self.resposta
        return super().__call__(url)

    def orgaos(self) -> list[str]:
        """Os órgãos pedidos, na ordem, uma vez cada."""
        return list(dict.fromkeys(re.search(r"cnpj=(\d+)", u).group(1) for u in self.urls))


def test_o_orgao_que_falha_em_tres_rodadas_nao_deixa_os_outros_sem_leitura(con, pedir):
    """25/12/2026: quem nunca foi lido vai primeiro, então o órgão que falhava era o primeiro de toda rodada, e nenhum outro era lido."""
    dois = {**CLIENTE, "cnpjs": [OUTRO_CNPJ, CNPJ]}
    for _ in range(3):
        portal = PortalQueFalha((404, b""), OUTRO_CNPJ)
        r = compras_leitor.ler_plano(pedir, cliente(portal), dois, HOJE, SEM_LIMITE, anos=[2026])
        assert portal.orgaos()[0] == OUTRO_CNPJ and [p["itens_lidos"] for p in r["planos"]] == [580]
        assert r["completo"] is False and r["pendentes"] == [f"{OUTRO_CNPJ}/2026"] and len(r["falharam"]) == 1 and "HTTP 404" in r["falharam"][0]
    assert contar(con, "item_do_plano_anual") == 580


SEM_PLANO = "22222222000191"


def dia_do_plano(con, pedir, resposta, *recusados: str, cnpjs=(OUTRO_CNPJ, SEM_PLANO, CNPJ), dias: float = 1, **extra) -> tuple[dict, list[str]]:
    """Um dia da rotina do plano, `dias` depois do anterior. Devolve o resultado e os órgãos e anos pedidos, na ordem."""
    passam_os_dias(con, dias)
    portal = PortalQueFalha(resposta, *recusados)
    r = compras_leitor.ler_plano(pedir, cliente(portal), {**CLIENTE, "cnpjs": list(cnpjs)}, HOJE.replace(day=1), SEM_LIMITE, anos=[2026, 2027], **extra)
    return r, portal.orgaos()


def lidos(r: dict) -> list[str]:
    return list(dict.fromkeys(p["cnpj"] for p in r["planos"]))


@pytest.mark.parametrize("codigo", [403, 500])
def test_o_primeiro_orgao_recusado_nos_tres_dias_da_rotina_nao_deixa_os_outros_sem_leitura(con, pedir, codigo):
    """A conferência de 25/12/2026: com o 403 no primeiro órgão, cada dia fazia 1 pedido, não lia nenhum e deixava 56 pendentes."""
    dia = (con, pedir, (codigo, b""), OUTRO_CNPJ)
    r, orgaos = dia_do_plano(*dia)
    assert orgaos == [OUTRO_CNPJ] and lidos(r) == [] and len(r["pendentes"]) == 6 and r["falharam"] == [
        f"{OUTRO_CNPJ}/2026: PNCP pca {OUTRO_CNPJ} 20250101-20251231 pagina 1: HTTP {codigo}"]      # o plano de 2026 pode ter saído em 2025
    r, orgaos = dia_do_plano(*dia)
    assert orgaos == [SEM_PLANO, CNPJ, OUTRO_CNPJ] and lidos(r) == [SEM_PLANO, CNPJ] and contar(con, "item_do_plano_anual") == 580
    assert sorted(r["pendentes"]) == [f"{OUTRO_CNPJ}/{ano}" for ano in (2026, 2027)]
    r, orgaos = dia_do_plano(*dia)
    assert orgaos[-1] == OUTRO_CNPJ and lidos(r) == [SEM_PLANO, CNPJ]
    itens = pedir("recusas_do_portal.lista", {})["itens"]
    assert [(i["fila"], i["chave_do_item"]) for i in itens] == [("plano_anual", f"{OUTRO_CNPJ}/2026")] and f"HTTP {codigo}" in itens[0]["marca"]
    # no mês seguinte o portal o entrega, e as marcas saem
    r, orgaos = dia_do_plano(con, pedir, (204, b""), dias=30)
    assert r["completo"] and lidos(r)[-1] == OUTRO_CNPJ and pedir("recusas_do_portal.ler", {"fila": "plano_anual"})["marcas"] == {}


def test_os_dois_primeiros_orgaos_com_erro_500_nao_deixam_os_outros_sem_leitura_nos_tres_dias(con, pedir):
    """O outro caso da conferência: o portal fora do ar para dois órgãos parava tudo nos três dias. Cada recusa nova para um dia."""
    vistos = [dia_do_plano(con, pedir, (500, b""), OUTRO_CNPJ, SEM_PLANO) for _ in range(3)]
    assert [lidos(r) for r, _ in vistos] == [[], [], [CNPJ]] and vistos[2][1][0] == CNPJ
    assert contar(con, "item_do_plano_anual") == 580


@pytest.mark.parametrize("resposta", [(429, b""), (200, b"<html>verificacao de robo</html>")])
def test_a_recusa_que_fala_do_robo_para_sempre_o_plano_mas_so_depois_dos_outros_orgaos(con, pedir, resposta):
    dia = (con, pedir, resposta, OUTRO_CNPJ)
    assert dia_do_plano(*dia)[1] == [OUTRO_CNPJ]
    r, orgaos = dia_do_plano(*dia, cnpjs=(OUTRO_CNPJ, CNPJ))
    assert orgaos == [CNPJ, OUTRO_CNPJ] and lidos(r) == [CNPJ] and len(r["falharam"]) == 1
    dia_do_plano(*dia, cnpjs=(OUTRO_CNPJ,))
    r, orgaos = dia_do_plano(*dia, cnpjs=(OUTRO_CNPJ, CNPJ), dias=8)
    assert orgaos == [CNPJ, OUTRO_CNPJ] and len(r["falharam"]) == 1 and len(r["pendentes"]) == 2      # na lista, e mesmo assim ele para


def test_com_o_portal_lento_os_dias_da_rotina_chegam_a_todos_os_orgaos(pedir):
    """26/12/2026: o órgão sem plano não deixa registro, e toda rodada recomeçava pelos mesmos. Aqui cabem 12 leituras de cada rodada, de 28 órgãos e 2 anos."""
    cnpjs, lidos_no_mes = [f"{n:014d}" for n in range(1, 29)], set()

    class Cabem:
        def __init__(self, quantas: int) -> None:
            self.quantas = quantas

        def cabe(self, margem: float) -> bool:
            self.quantas -= 1
            return self.quantas >= 0

    for dia in (1, 2, 3):
        r = compras_leitor.ler_plano(pedir, cliente(Portal()), {**CLIENTE, "cnpjs": cnpjs}, dt.date(2027, 1, dia), Cabem(24), anos=[2027, 2028])
        assert len(r["planos"]) == 24 and r["planos"][0]["cnpj"] == cnpjs[(dia - 1) * compras_leitor.A_LISTA_ANDA_POR_DIA]
        lidos_no_mes |= {p["cnpj"] for p in r["planos"]}
    assert lidos_no_mes == set(cnpjs)


def test_o_portal_que_nem_responde_a_um_orgao_nao_esconde_os_outros(con, pedir):
    class Mudo(PortalQueFalha):
        def __call__(self, url):
            codigo, corpo = super().__call__(url)
            if codigo == 0:
                raise TimeoutError("tempo esgotado")
            return codigo, corpo

    for esperados in ([], [CNPJ], [CNPJ]):
        portal = Mudo((0, b""), OUTRO_CNPJ)
        r = compras_leitor.ler_plano(pedir, cliente(portal), {**CLIENTE, "cnpjs": [OUTRO_CNPJ, CNPJ]}, HOJE, SEM_LIMITE, anos=[2026])
        assert lidos(r) == esperados
        passam_os_dias(con)


def test_o_plano_que_o_banco_nao_aceita_nao_esconde_os_outros_e_dois_seguidos_param(con, pedir):
    recusa = {CNPJ}

    def banco(op, argumentos):
        if op == compras_leitor.OP_PLANO and argumentos["plano"]["cnpj_orgao"] in recusa:
            raise compras_leitor.LeitorFalhou("a funcao do banco do piloto recusou plano_anual.gravar")
        return pedir(op, argumentos)

    class DoisPlanos(Portal):
        def __call__(self, url):
            codigo, corpo = super().__call__(url.replace(OUTRO_CNPJ, CNPJ))
            return codigo, corpo.replace(CNPJ.encode(), OUTRO_CNPJ.encode()) if OUTRO_CNPJ in url else corpo

    dois = {**CLIENTE, "cnpjs": [CNPJ, OUTRO_CNPJ]}
    r = compras_leitor.ler_plano(banco, cliente(DoisPlanos()), dois, HOJE, SEM_LIMITE, anos=[2026])
    assert lidos(r) == [OUTRO_CNPJ] and len(r["falharam"]) == 1 and r["falharam"][0].startswith(f"{CNPJ}/2026: a funcao do banco do piloto recusou")
    assert pedir("recusas_do_portal.ler", {"fila": "plano_anual"})["marcas"] == {}      # quem recusou foi o banco
    recusa.add(OUTRO_CNPJ)
    with pytest.raises(compras_leitor.LeitorFalhou):
        compras_leitor.ler_plano(banco, cliente(DoisPlanos()), dois, HOJE, SEM_LIMITE, anos=[2026])


def test_a_funcao_levanta_o_erro_do_plano_depois_de_ler_os_outros_orgaos(con, pedir, monkeypatch):
    """A falha ao anotar a secretaria vem junto, e não apaga a lista dos órgãos que falharam no portal federal."""
    portal = PortalQueFalha((404, b""), OUTRO_CNPJ)

    def banco(op, argumentos):
        if op == compras_leitor.OP_SECRETARIAS:
            raise compras_leitor.LeitorFalhou(f"a funcao do banco do piloto recusou {op}")
        return pedir(op, argumentos)
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: banco)
    monkeypatch.setattr(compras_leitor, "com_orgaos_do_banco", lambda cliente_cfg, pedir: {**cliente_cfg, "cnpjs": [OUTRO_CNPJ, CNPJ]})
    monkeypatch.setattr(pncp, "Cliente", lambda: cliente(portal))
    with pytest.raises(RuntimeError, match=rf"falhou em 3: {OUTRO_CNPJ}/2026: .*HTTP 404 \| {OUTRO_CNPJ}/2027: .* \| a secretaria do plano 2026: ") as erro:
        lambda_leitor.handler({"op": "plano.rotina", "modo": "mensal", "hoje": "2026-12-01"})
    assert contar(con, "item_do_plano_anual") == 580 and lambda_leitor._linhas(erro.value.resultado_da_rodada)[0] == 580


def test_a_funcao_do_banco_diz_quando_cada_orgao_foi_conferido(con, pedir):
    assert pedir("plano_anual.conferidos", {"ano": 2026}) == {"conferidos": {}}
    compras_leitor.ler_plano(pedir, cliente(Portal()), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])
    conferidos = pedir("plano_anual.conferidos", {"ano": 2026})["conferidos"]
    assert list(conferidos) == [CNPJ] and conferidos[CNPJ]
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "plano_anual.conferidos", {"ano": 2026, "sql": "x"})


def test_o_cadastro_traz_o_cnpj_do_pdf_e_ele_tem_de_estar_na_lista_do_banco(pedir):
    assert compras_leitor.cliente_da_config(config.carregar("compras"))["cnpj_do_pdf"] == CNPJ
    cfg = config.carregar("compras")
    cfg.dados["piloto"] = {**cfg.dados["piloto"], "cnpj_do_pdf": "00000000000000"}
    with pytest.raises(compras_leitor.LeitorFalhou):
        compras_leitor.com_orgaos_do_banco(compras_leitor.cliente_da_config(cfg), pedir)


def test_a_rodada_dos_dias_2_e_3_so_le_o_que_ficou_pendente_no_mes(con, pedir):
    acesso_do_piloto.semear_cadastro(con, CADASTRO_REAL)
    portal = Portal()
    dois = {**CLIENTE, "cnpjs": [CNPJ, OUTRO_CNPJ], "cnpj_do_pdf": OUTRO_CNPJ, "prefeitura": "contagem"}
    kw = dict(prazo=SEM_LIMITE, cliente_do_plano=cliente(portal), dormir=lambda s: None)
    compras_leitor.rodar("plano.rotina", {"modo": "mensal", "hoje": "2026-12-01"}, dois, pedir, **kw)  # o dia 1 leu o Município
    con.execute("UPDATE plano_anual_de_contratacoes SET conferido_em = '2026-12-01T04:00:00-03:00'")
    do_dia_1 = sum(f"cnpj={CNPJ}" in u for u in portal.urls)
    portal.urls.clear()
    r = compras_leitor.rodar("plano.rotina", {"modo": "mensal", "hoje": "2026-12-02"}, dois, pedir, **kw)
    assert r["ja_conferidos_no_mes"] == 1
    assert 0 < sum(f"cnpj={CNPJ}" in u for u in portal.urls) < do_dia_1  # só o plano de 2027, que ainda não existe, é procurado de novo
    assert any(f"cnpj={OUTRO_CNPJ}" in u for u in portal.urls)  # o do cnpj_do_pdf e o sem plano seguem sendo lidos
    portal.urls.clear()
    mes_novo = compras_leitor.rodar("plano.rotina", {"modo": "mensal", "hoje": "2027-01-01"}, dois, pedir, **kw)
    assert mes_novo["ja_conferidos_no_mes"] == 0 and any(f"cnpj={CNPJ}" in u for u in portal.urls)
