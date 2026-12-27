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
from contato.lambdas import compras_banco
from contato.lambdas import compras_leitor as lambda_leitor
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

PAGINA_SO_DE_2030 = ('<div class="ptrans_titulo_nivel_transparencia">Plano de Contratações Anual - 2030</div>'
                     '<a href="https://exemplo.invalido/imgeditor/PCA 2030.pdf"></a>').encode()


def prefeitura_sem_pdf_dos_anos_lidos(url):
    """Para os testes do portal federal: a página da prefeitura só lista 2030, então a rotina do plano não grava secretaria."""
    return 200, PAGINA_SO_DE_2030


def chamar_porta(op, argumentos, pedir, portal=None, prazo=SEM_LIMITE):
    portal = portal or Portal()
    return compras_leitor.rodar(op, argumentos, CLIENTE, pedir, prazo=prazo, cliente_do_plano=cliente(portal),
                                buscar_pdf=prefeitura_sem_pdf_dos_anos_lidos, dormir=lambda s: None)


def test_a_rotina_do_plano_le_o_ano_corrente_e_o_seguinte_e_aceita_hoje_simulado(con, pedir):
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
    portal = Portal()
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: pedir)
    monkeypatch.setattr(pncp, "Cliente", lambda: cliente(portal))
    monkeypatch.setattr(compras_leitor, "buscar_do_portal_da_prefeitura", prefeitura_sem_pdf_dos_anos_lidos)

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


# ---------- a secretaria de cada linha, lida do PDF da prefeitura (item 8 do cartão do sistema 1) ----------

from tests.pdf_apoio import pdf_de_teste
from tests.test_secretaria_do_plano import CADASTRO as CADASTRO_DE_TESTE
from tests.test_secretaria_do_plano import TEXTO as TEXTO_DO_PDF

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
    from tests.test_secretaria_do_plano import ID_PCA, gravar_plano_de_teste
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


@pytest.mark.parametrize("resposta, erro", [((403, b""), "HTTP 403"), ((200, b"<html>captcha</html>"), "nao um PDF")])
def test_a_leitura_para_quando_o_endereco_do_pdf_recusa_ou_devolve_pagina_em_vez_de_pdf(con, pedir, plano_de_teste, tmp_path, resposta, erro):
    endereco = compras_leitor.pdfs_publicados(PAGINA_DA_PREFEITURA)[0]["endereco"]
    prefeitura = Prefeitura(tmp_path, respostas={endereco: resposta})
    with pytest.raises(compras_leitor.FonteRecusou, match=erro):
        compras_leitor.ler_secretarias(pedir, CLIENTE_DE_TESTE, [plano_de_teste], SEM_LIMITE, buscar=prefeitura, dormir=lambda s: None)
    assert len(prefeitura.urls) == 2 and secretarias(con) == []


PDF_DE_2027 = """<div class="ptrans_titulo_nivel_transparencia sw_lato_black">Plano de Contratações Anual - 2027</div>
      <a href="https://portal.contagem.mg.gov.br/imgeditor/PCA 2027.pdf"></a>"""


@pytest.fixture
def rotina_dos_pdfs(monkeypatch, tmp_path):
    """Um dia da rotina com dois planos já lidos (2026 e 2027). Devolve o resultado, os planos cuja secretaria foi gravada e os PDFs pedidos."""
    monkeypatch.setattr(compras_leitor, "ler_plano", lambda *a, **k: {
        "completo": True, "pendentes": [], "falharam": [], "planos": [{"id_pca": f"{CNPJ}-0-1/{ano}", "ano": ano, "cnpj": CNPJ} for ano in (2026, 2027)]})
    marcas = BancoDasMarcas()

    def dia(resposta_de_2026=None, dias: float = 1):
        marcas.passam_os_dias(dias)
        de_2026 = compras_leitor.pdfs_publicados(PAGINA_DA_PREFEITURA)[0]["endereco"]
        prefeitura = Prefeitura(tmp_path, pagina=PAGINA_DA_PREFEITURA + PDF_DE_2027, respostas={de_2026: resposta_de_2026} if resposta_de_2026 else {})
        gravados = []

        def pedir(op, argumentos):
            if op.startswith("recusas_do_portal."):
                return marcas(op, argumentos)
            gravados.append(argumentos["id_pca"][-4:])
            return {}

        r = compras_leitor.rodar("plano.rotina", {"modo": "mensal", "hoje": "2026-12-01"}, CLIENTE, pedir, prazo=SEM_LIMITE, buscar_pdf=prefeitura, dormir=lambda s: None)
        return r, gravados, [2026 if u == de_2026 else 2027 for u in prefeitura.urls[1:]]
    return dia


def test_o_pdf_de_um_ano_recusado_nos_tres_dias_da_rotina_nao_deixa_o_do_outro_sem_leitura(rotina_dos_pdfs):
    """25/12/2026: a leitura começava sempre pelo ano mais velho, e o PDF recusado dele deixava o do ano novo sem leitura no mês inteiro."""
    r, gravados, pedidos = rotina_dos_pdfs((403, b""))
    assert (gravados, pedidos, r["completo"]) == ([], [2026], False) and "HTTP 403" in r["falharam"][0]
    r, gravados, pedidos = rotina_dos_pdfs((403, b""))
    assert (gravados, pedidos) == (["2027"], [2027, 2026]) and r["pendentes"] == [f"{CNPJ}-0-1/2026"] and "HTTP 403" in r["falharam"][0]
    r, gravados, pedidos = rotina_dos_pdfs((403, b""))
    assert (gravados, pedidos, r["falharam"]) == (["2027"], [2027], []) and r["pendentes"] == [f"{CNPJ}-0-1/2026"]      # descansa, sem alarme
    r, gravados, pedidos = rotina_dos_pdfs(dias=30)
    assert (gravados, pedidos, r["completo"]) == (["2027", "2026"], [2027, 2026], True)


def test_o_pdf_que_nao_se_le_nao_deixa_o_do_outro_ano_sem_leitura(rotina_dos_pdfs):
    r, gravados, pedidos = rotina_dos_pdfs((200, b"%PDF-1.4 quebrado"))
    assert (gravados, pedidos) == (["2027"], [2026, 2027]) and r["falharam"][0].startswith("o PDF do plano 2026: ") and r["completo"] is False


def test_a_pagina_no_lugar_do_pdf_para_sempre_mas_o_outro_ano_e_lido_antes(rotina_dos_pdfs):
    """O HTML no lugar do PDF pode ser a página de verificação, que fala do robô."""
    assert rotina_dos_pdfs((200, b"<html>captcha</html>"))[1:] == ([], [2026])
    for _ in range(2):
        r, gravados, pedidos = rotina_dos_pdfs((200, b"<html>captcha</html>"))
        assert gravados == ["2027"] and pedidos in ([2027, 2026], [2027])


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
    """A recusa do site da prefeitura vem junto, e não apaga a lista dos órgãos que falharam no portal federal."""
    portal = PortalQueFalha((404, b""), OUTRO_CNPJ)
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: pedir)
    monkeypatch.setattr(compras_leitor, "com_orgaos_do_banco", lambda cliente_cfg, pedir: {**cliente_cfg, "cnpjs": [OUTRO_CNPJ, CNPJ]})
    monkeypatch.setattr(pncp, "Cliente", lambda: cliente(portal))
    monkeypatch.setattr(compras_leitor, "buscar_do_portal_da_prefeitura", lambda url: (403, b""))
    with pytest.raises(RuntimeError, match=rf"falhou em 3: {OUTRO_CNPJ}/2026: .*HTTP 404 \| {OUTRO_CNPJ}/2027: .* \| o PDF do plano na prefeitura: .*HTTP 403") as erro:
        lambda_leitor.handler({"op": "plano.rotina", "modo": "mensal", "hoje": "2026-12-01"})
    assert contar(con, "item_do_plano_anual") == 580 and lambda_leitor._linhas(erro.value.resultado_da_rodada)[0] == 580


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
