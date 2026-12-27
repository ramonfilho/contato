"""O pedido ao diário do TCE-MG pela função de São Paulo (contato/repasse_do_diario.py, item 0.1.11, Decisão 174, 23/12/2026).

Entrada: um site de mentira nesta máquina (127.0.0.1), com cookie, token, busca, redirecionamento e PDF, no lugar do diário. O que acontece:
o Cliente do leitor, sem mudança, fala com ele por dentro da função, com a resposta passando pelo mesmo JSON da AWS. Os testes conferem a
busca, o PDF no limite e acima dele, a recusa, o endereço de fora, a chamada sem repetição, a noite inteira e o Terraform. Nenhum pedido vai
ao site do tribunal nem à AWS."""
from __future__ import annotations

import base64
import http.client
import http.server
import io
import json
import re
import tarfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from contato import atualizacao_da_noite as an
from contato import decisoes_atualizacao as da
from contato import decisoes_doc_tce_mg as doc
from contato import repasse_do_diario as rd
from tests.test_atualizacao_da_noite import (  # noqa: F401 - semente é a fixture
    AMBIENTE,
    BALDE,
    HOJE,
    Banco,
    CsvFalso,
    S3Falso,
    semente,
)
from tests.test_decisoes_atualizacao import AMOSTRA
from tests.test_normas_atualizacao import cliente as cliente_dos_decretos
from tests.test_normas_atualizacao import paginas_do_portal

RAIZ = Path(__file__).resolve().parents[1]
FUNCAO_TF = (RAIZ / "carga_mapa" / "terraform" / "compras_diario_de_minas.tf").read_text(encoding="utf-8")
LEITURA_TF = (RAIZ / "carga_mapa" / "terraform" / "compras_leitura_de_imagem.tf").read_text(encoding="utf-8")
PAPEL_TF = (RAIZ / "infra" / "github" / "main.tf").read_text(encoding="utf-8")
SEIS_MB = 6 * 1024 * 1024
TEXTOS_DE_VERDADE = da.textos_das_edicoes      # a fixture semente troca esta função, e a noite inteira daqui usa a verdadeira
ARN = "arn:aws:lambda:sa-east-1:111122223333:function:carga-mapa-compras-diario-de-minas"


class Site(http.server.ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Pagina)
        self.pdfs: dict[str, bytes] = {"28010": b"%PDF-1.7 " + bytes(range(256)) * 40}
        self.fora_da_janela: dict[str, bytes] = {}      # edições que o site ainda entrega, mas a busca não traz mais
        self.recusa: str | None = None
        self.destino_do_redirecionamento = "/"
        self.pedidos: list[tuple[str, str, str]] = []


class _Pagina(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _responde(self, codigo: int, corpo: bytes, *cabecalhos: tuple[str, str]):
        self.send_response(codigo)
        for nome, valor in cabecalhos:
            self.send_header(nome, valor)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _atende(self):
        site, caminho = self.server, self.path
        campos = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()))
        site.pedidos.append((self.command, caminho, self.headers["User-Agent"]))
        if site.recusa and caminho.startswith(site.recusa):
            return self._responde(403, b"Forbidden")
        if caminho == "/vai":
            return self._responde(302, b"", ("Location", site.destino_do_redirecionamento))
        if caminho == "/":
            return self._responde(200, b'<input name="__RequestVerificationToken" type="hidden" value="tok-home" />',
                                  ("Set-Cookie", "sessao=abc; path=/; secure; HttpOnly"), ("Set-Cookie", "anti=xyz; path=/"))
        if not {"sessao=abc", "anti=xyz"} <= set((self.headers["Cookie"] or "").split("; ")):
            return self._responde(400, b"sem cookie")
        if caminho == "/Busca" and campos["__RequestVerificationToken"] == "tok-home":
            return self._responde(200, b'<input name="__RequestVerificationToken" type="hidden" value="tok-busca" />')
        if caminho.startswith("/Busca/BuscaDados/") and campos["__RequestVerificationToken"] == "tok-busca":
            itens = "".join(f'<li><span class="data_aviso">21/12/2026</span><a href="/Busca/ViewDiario/{e}">x</a>'
                            "<h3>Coordenadoria de Registro</h3><p>Denúncia</p></li>" for e in site.pdfs)
            return self._responde(200, f"<ul>{itens}</ul>Total de registros: {len(site.pdfs)}<br />Páginas: 1".encode())
        if caminho.startswith("/Busca/ViewDiario/"):
            return self._responde(200, {**site.pdfs, **site.fora_da_janela}[caminho.rsplit("/", 1)[1]], ("Content-Type", "application/pdf"))
        return self._responde(404, b"")

    do_GET = do_POST = _atende


@pytest.fixture
def site():
    s = Site()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def funcao(site, respostas: list[int] | None = None) -> rd.Invoca:
    """A função de São Paulo com o site de mentira na outra ponta. O pedido e a resposta passam pelo JSON, como na AWS."""
    def conecta(host, timeout):
        assert host == "doc.tce.mg.gov.br" and 0 < timeout <= 120
        return http.client.HTTPConnection("127.0.0.1", site.server_port, timeout=timeout)

    def invoca(evento):
        resposta = json.dumps(rd.handler(json.loads(json.dumps(evento)), conecta=conecta))
        if respostas is not None:
            respostas.append(len(resposta))
        return json.loads(resposta)
    return invoca


def leitor(site, respostas=None) -> doc.Cliente:
    return doc.Cliente(abre=rd.abre_por_sao_paulo(funcao(site, respostas)), dorme=lambda s: None)


# ---------- o leitor de sempre, por dentro da função ----------

def test_a_busca_com_cookie_e_token_e_o_pdf_chegam_iguais(site):
    c = leitor(site)
    paginas = list(c.busca("Denúncia", "08/12/2026", "22/12/2026"))
    assert [(p, total, paginas_) for p, total, paginas_, _ in paginas] == [(1, 1, 1)] and paginas[0][3][0]["edicao"] == 28010
    assert paginas[0][3][0]["previa"] == "Denúncia"
    assert c.pdf_da_edicao(28010) == site.pdfs["28010"]
    assert [(m, p) for m, p, _ in site.pedidos] == [("GET", "/"), ("POST", "/Busca"), ("POST", "/Busca/BuscaDados/1"),
                                                    ("GET", "/Busca/ViewDiario/28010")]
    assert {agente for _, _, agente in site.pedidos} == {doc.CLIENTE}


def test_a_recusa_do_diario_continua_parando_o_leitor(site):
    site.recusa = "/Busca/BuscaDados/"
    with pytest.raises(doc.Bloqueio, match="HTTP 403"):
        list(leitor(site).busca("Denúncia", "08/12/2026", "22/12/2026"))
    assert len(site.pedidos) == 3                       # nenhum pedido repetido depois da recusa


def test_o_pdf_no_limite_passa_e_cabe_nos_6_mb(site):
    site.pdfs["28011"] = b"%PDF" + b"x" * (rd.LIMITE_DO_CORPO - 4)
    respostas: list[int] = []
    c = leitor(site, respostas)
    c._pede(doc.BASE + "/")
    assert c.pdf_da_edicao(28011) == site.pdfs["28011"]
    assert max(respostas) < SEIS_MB - 100_000           # sobra espaço para os cabeçalhos


def test_o_pdf_acima_do_limite_nao_deixa_arquivo_e_diz_o_motivo(site, tmp_path):
    site.pdfs["28011"] = b"%PDF" + b"x" * (rd.LIMITE_DO_CORPO - 3)
    tamanhos: list[int] = []
    c = leitor(site, tamanhos)
    c._pede(doc.BASE + "/")
    r = doc.baixa_edicoes(c, [28010, 28011], str(tmp_path))
    assert r["baixadas"] == 1 and r["faltam"] == 1 and r["bloqueio"] is None
    assert r["falhas"][0]["edicao"] == 28011 and f"{rd.LIMITE_DO_CORPO + 1} bytes" in r["falhas"][0]["erro"]
    assert [p.name for p in tmp_path.iterdir()] == ["28010.pdf"]      # nem o PDF cortado, nem o .parcial
    assert tamanhos[-1] < 1000                                        # a função não tenta mandar o que não cabe


# ---------- a função só atende o diário ----------

@pytest.mark.parametrize("url", ["https://exemplo.invalid/", "http://doc.tce.mg.gov.br/", "https://doc.tce.mg.gov.br.exemplo.invalid/",
                                 "https://doc.tce.mg.gov.br@exemplo.invalid/", "https://doc.tce.mg.gov.br:8443/", ""])
def test_outro_endereco_e_recusado_antes_da_conexao(url):
    r = rd.handler({"metodo": "GET", "url": url}, conecta=lambda *a, **k: pytest.fail("não devia abrir conexão"))
    assert r["ok"] is False and "só atende" in r["erro"]
    assert rd.handler({"metodo": "DELETE", "url": doc.BASE + "/"}, conecta=lambda *a, **k: pytest.fail("não"))["ok"] is False


@pytest.mark.parametrize("destino", ["https://exemplo.invalid/", "http://exemplo.invalid/"])
def test_redirecionamento_para_fora_nao_sai_pelos_estados_unidos(site, destino):
    site.destino_do_redirecionamento = destino
    with pytest.raises(rd.RespostaNaoVeio):
        leitor(site)._pede(doc.BASE + "/vai")
    assert len(site.pedidos) == 1


def test_redirecionamento_dentro_do_diario_passa_pela_funcao(site):
    assert b"tok-home" in leitor(site)._pede(doc.BASE + "/vai")
    assert [p for _, p, _ in site.pedidos] == ["/vai", "/"]


def test_cabecalho_de_fora_da_lista_nao_vai_ao_diario():
    visto = {}

    class Conexao:
        def __init__(self, host, timeout):
            visto["tempo"] = timeout

        def request(self, metodo, caminho, body, headers):
            visto.update(headers=headers, caminho=caminho)
            raise TimeoutError("tempo")

        def close(self):
            visto["fechou"] = True
    r = rd.handler({"metodo": "GET", "url": doc.BASE + "/a?b=1", "cabecalhos": {"X-Forwarded-For": "1.2.3.4", "User-agent": "x"},
                    "tempo_s": 900}, conecta=Conexao)
    assert r == {"ok": False, "erro": "o diário não respondeu a São Paulo: TimeoutError: tempo"}
    assert visto == {"tempo": 120, "headers": {"User-agent": "x", "Connection": "close"}, "caminho": "/a?b=1", "fechou": True}


# ---------- a chamada da AWS ----------

class Api:
    def __init__(self, resposta=None, erro=None):
        self.resposta, self.erro, self.chamadas = resposta, erro, []

    def invoke(self, **kw):
        self.chamadas.append(kw)
        if self.erro:
            raise self.erro
        return {"Payload": io.BytesIO(json.dumps(self.resposta[0]).encode()), **self.resposta[1]}


@pytest.mark.parametrize("api, motivo", [
    (Api(({"errorMessage": "Task timed out"}, {"FunctionError": "Unhandled"})), "Task timed out"),
    (Api(erro=RuntimeError("AccessDenied")), "AccessDenied"),
    (Api(({"ok": True, "codigo": 200, "cabecalhos": [], "corpo_b64": "%%%"}, {})), "chamada da função"),
    (Api(({"ok": True, "codigo": 200, "cabecalhos": []}, {})), "KeyError"),
])
def test_falha_da_funcao_vira_erro_de_rede_e_a_chamada_nao_se_repete(api, motivo):
    abre = rd.abre_por_sao_paulo(rd.invoca_pela_aws(ARN, api))
    with pytest.raises(urllib.error.URLError, match=motivo):
        abre(urllib.request.Request(doc.BASE + "/"), timeout=5)
    assert len(api.chamadas) == 1 and api.chamadas[0]["FunctionName"] == ARN


def test_o_cliente_da_aws_fala_com_sao_paulo_espera_o_pdf_e_nao_repete(monkeypatch):
    import sys
    import types
    visto = {}
    api = Api(({"ok": True, "codigo": 200, "cabecalhos": [], "corpo_b64": base64.b64encode(b"oi").decode()}, {}))
    boto3 = types.SimpleNamespace(client=lambda servico, **kw: visto.update(servico=servico, **kw) or api)
    monkeypatch.setitem(sys.modules, "boto3", boto3)
    monkeypatch.setitem(sys.modules, "botocore", types.ModuleType("botocore"))
    monkeypatch.setitem(sys.modules, "botocore.config", types.SimpleNamespace(Config=lambda **kw: kw))
    c = rd.cliente_do_diario({rd.CHAVE_DA_FUNCAO: ARN})
    assert visto == {}                                   # o cliente da AWS só nasce no primeiro pedido, dentro da etapa das decisões
    assert c._pede(doc.BASE + "/") == b"oi"
    assert visto["servico"] == "lambda" and visto["region_name"] == "sa-east-1"
    assert visto["config"]["retries"] == {"total_max_attempts": 1, "mode": "standard"}
    assert visto["config"]["read_timeout"] > 150 > rd.TEMPO_MAXIMO_S


def test_sem_a_variavel_o_pedido_sai_direto_como_antes():
    assert rd.cliente_do_diario({}) is None and rd.cliente_do_diario({rd.CHAVE_DA_FUNCAO: ""}) is None


# ---------- a noite inteira ----------

def noite(site, monkeypatch, s3, banco):
    monkeypatch.setattr(da, "textos_das_edicoes", TEXTOS_DE_VERDADE)
    monkeypatch.setattr(da.shutil, "which", lambda nome: "/bin/pdftotext")
    monkeypatch.setattr(da, "texto_do_pdf", lambda caminho, na_ordem_do_pdf=False: AMOSTRA)
    return an.rodar(banco, AMBIENTE, hoje=HOJE, s3=s3, cliente_dos_decretos=cliente_dos_decretos(paginas_do_portal()),
                    cliente_do_diario=leitor(site), abre_csv=CsvFalso())


def test_a_noite_le_por_sao_paulo_grava_e_o_dia_lido_anda(semente, site, monkeypatch):  # noqa: F811
    banco, s3 = Banco(), S3Falso()
    r = noite(site, monkeypatch, s3, banco)
    t = r["decisoes"]["tce_mg"]
    assert r["aviso"] == [] and t["bloqueio"] is None and t["edicoes_lidas"] == 1 and t["edicoes_sem_leitura"] == [] and t["novas"] >= 1
    assert "decisoes/lido_ate.json" in s3.nomes() and any(x["tribunal"] == "TCE-MG" for x in banco.decisoes)


def estado_do_diario(s3) -> dict:
    with tarfile.open(fileobj=io.BytesIO(s3.objetos[(BALDE, an.OBJETO_DO_ESTADO)]), mode="r:gz") as pacote:
        return json.load(pacote.extractfile(f"{an.PASTA_DAS_DECISOES}/{an.ARQUIVO_DO_LIDO_ATE}"))


def pdfs_pedidos(site) -> list[str]:
    return [p.rsplit("/", 1)[1] for _, p, _ in site.pedidos if "/ViewDiario/" in p]


def test_a_edicao_perdida_e_pedida_de_novo_fora_da_janela_ate_ser_lida(semente, site, monkeypatch):  # noqa: F811
    grande = b"%PDF" + b"x" * rd.LIMITE_DO_CORPO
    site.pdfs["28011"] = grande
    banco, s3 = Banco(), S3Falso()
    r = noite(site, monkeypatch, s3, banco)
    # a noite 1: a edição inteira entra, a grande não grava nada, e o aviso diz o número, a data e o motivo
    assert len(r["aviso"]) == 1 and "1 edição(ões) sem leitura" in r["aviso"][0] and "edição 28011, de 21/12/2026" in r["aviso"][0]
    assert "passa do limite" in r["aviso"][0] and "toda noite, sem limite" in r["aviso"][0]
    links = [x["link"] for x in banco.decisoes if x["tribunal"] == "TCE-MG"]
    assert links and not any("28011" in x for x in links)
    assert not any("28011" in n for n in s3.nomes())
    assert estado_do_diario(s3) == {"tce_mg": HOJE.isoformat(), an.EDICOES_QUE_FALTARAM: {"28011": "21/12/2026"}}
    # as noites 2 e 3: a busca não traz mais a edição, e ela é pedida mesmo assim, com um aviso a cada noite
    del site.pdfs["28011"]
    site.fora_da_janela = {"28011": grande}
    for _ in range(2):
        site.pedidos.clear()
        r = noite(site, monkeypatch, s3, banco)
        assert "28011" in pdfs_pedidos(site) and len(r["aviso"]) == 1 and "edição 28011" in r["aviso"][0]
    # a noite 4: o PDF veio, as decisões dela entram, e ela sai da lista
    site.fora_da_janela = {"28011": b"%PDF menor"}
    r = noite(site, monkeypatch, s3, banco)
    assert r["aviso"] == [] and r["decisoes"]["tce_mg"]["edicoes_lidas"] == 2
    assert estado_do_diario(s3) == {"tce_mg": HOJE.isoformat()}
    # a noite 5: ela não é pedida de novo
    site.pedidos.clear()
    noite(site, monkeypatch, s3, banco)
    assert pdfs_pedidos(site) == ["28010"]


def test_a_recusa_no_meio_dos_pdfs_guarda_as_que_faltaram_e_o_dia_nao_anda(semente, site, monkeypatch):  # noqa: F811
    site.pdfs["28011"] = b"%PDF outro"
    site.recusa = "/Busca/ViewDiario/28011"
    s3, banco = S3Falso(), Banco()
    r = noite(site, monkeypatch, s3, banco)
    assert len(r["aviso"]) == 1 and "HTTP 403" in r["aviso"][0]
    assert estado_do_diario(s3) == {an.EDICOES_QUE_FALTARAM: {"28011": "21/12/2026"}} and list(banco.marcas.filas["diario_do_tce_mg"]) == ["28011"]
    # a recusa já na busca não apaga a lista nem a marca
    site.recusa = "/"
    noite(site, monkeypatch, s3, banco)
    assert estado_do_diario(s3) == {an.EDICOES_QUE_FALTARAM: {"28011": "21/12/2026"}} and list(banco.marcas.filas["diario_do_tce_mg"]) == ["28011", da.item_da_busca(da.TERMOS_DE_CONTAGEM[0])]



def test_a_busca_recusada_em_tres_noites_nao_segura_as_outras_e_o_dia_lido_nao_anda_sem_ela(semente, site, monkeypatch):  # noqa: F811
    """26/12/2026: a leitura faz quatro buscas, e a recusa da primeira parava as outras e as edições de noites anteriores. Uma edição pode aparecer só
    na busca que não veio, e por isso o dia lido espera por ela."""
    buscar, recusa = da.doc.Cliente.busca, da.TERMOS_DE_CONTAGEM[:1]

    def busca(self, termo, *a, **k):
        if termo in recusa:
            raise da.doc.Bloqueio("HTTP 403 em https://doc.tce.mg.gov.br/Busca")
        yield from buscar(self, termo, *a, **k)

    monkeypatch.setattr(da.doc.Cliente, "busca", busca)
    s3, banco = S3Falso(), Banco()

    def rodada(dias: float = 1) -> dict:
        banco.marcas.passam_os_dias(dias)
        site.pedidos.clear()
        return noite(site, monkeypatch, s3, banco)

    r = rodada()
    assert r["decisoes"]["tce_mg"]["bloqueio"] and pdfs_pedidos(site) == []
    r = rodada()
    assert r["decisoes"]["tce_mg"]["bloqueio"] is None and r["decisoes"]["tce_mg"]["buscas_que_faltaram"] == list(recusa) and pdfs_pedidos(site) != []
    assert len(r["aviso"]) == 1 and f"busca {recusa[0]} (o portal recusou 2 vezes" in r["aviso"][0]
    # o dia lido não anda sem ela, e o começo do período fica guardado até ela voltar
    assert rodada()["aviso"] == [] and "decisoes/lido_ate.json" in s3.nomes() and list(estado_do_diario(s3)) == [an.BUSCA_QUE_FALTA_DESDE]
    recusa = ()
    r = rodada(7)
    assert r["decisoes"]["tce_mg"]["buscas_que_faltaram"] == [] and estado_do_diario(s3) == {"tce_mg": HOJE.isoformat()}


@pytest.mark.parametrize("sem_alarme", [False, True])
def test_a_primeira_edicao_recusada_em_tres_noites_nao_segura_as_mais_novas(semente, site, monkeypatch, sem_alarme):  # noqa: F811
    """25/12/2026: a mesma edição parava o diário toda noite, o dia lido não andava, e as mais novas nunca eram lidas."""
    monkeypatch.setitem(AMBIENTE, an.CHAVE_DIARIO_SEM_ALARME, "1" if sem_alarme else "")
    del site.pdfs["28010"]
    site.pdfs.update({"28009": b"%PDF recusado", "28012": b"%PDF novo"})
    site.recusa = "/Busca/ViewDiario/28009"
    s3, banco = S3Falso(), Banco()

    def rodada(dias: float = 1) -> tuple[list[str], dict]:
        banco.marcas.passam_os_dias(dias)
        site.pedidos.clear()
        r = noite(site, monkeypatch, s3, banco)
        return pdfs_pedidos(site), r

    pedidas, r = rodada()
    assert pedidas == ["28009"] and r["decisoes"]["tce_mg"]["bloqueio"] and "tce_mg" not in estado_do_diario(s3)
    guardado = {"tce_mg": HOJE.isoformat(), an.EDICOES_QUE_FALTARAM: {"28009": "21/12/2026"}}
    pedidas, r = rodada()
    assert pedidas == ["28012", "28009"] and r["decisoes"]["tce_mg"]["bloqueio"] is None and estado_do_diario(s3) == guardado
    da_recusa, outro = (r["nota"], r["aviso"]) if sem_alarme else (r["aviso"], r["nota"])     # a chave da Decisão 113 tira a recusa do e-mail
    assert outro == [] and len(da_recusa) == 1 and "1 item da fila foi para a lista dos recusados" in da_recusa[0] and "28009 (o portal recusou 2 vezes" in da_recusa[0]
    assert any("28012" in x["link"] for x in banco.decisoes) and not any("28009" in x["link"] for x in banco.decisoes)
    # na terceira noite ela descansa: fica na nota, sem alarme e sem pedido
    pedidas, r = rodada()
    assert pedidas == ["28012"] and r["aviso"] == [] and "esperam a vez" in r["nota"][0] and "28009" in r["nota"][0] and estado_do_diario(s3) == guardado
    # com 7 dias ela volta. Entregue, a marca e a nota saem
    site.recusa = None
    pedidas, r = rodada(7)
    assert pedidas[-1] == "28009" and r["aviso"] == r["nota"] == [] and estado_do_diario(s3) == {"tce_mg": HOJE.isoformat()}
    assert banco.marcas.filas["diario_do_tce_mg"] == {}


def test_a_edicao_que_o_tempo_nao_alcancou_tambem_avisa_e_fica_na_lista():
    aviso = an._aviso_das_edicoes_sem_leitura({28012: "21/12/2026"}, {"falhas": []})
    assert "edição 28012, de 21/12/2026: o tempo da etapa acabou antes do download" in aviso


def test_a_noite_em_que_a_funcao_caiu_avisa_e_o_tcu_segue(semente, monkeypatch):  # noqa: F811
    def caiu(evento):
        return {"ok": False, "erro": "a função de São Paulo falhou: Task timed out"}
    s3 = S3Falso()
    r = an.rodar(Banco(), AMBIENTE, hoje=HOJE, s3=s3, cliente_dos_decretos=cliente_dos_decretos(paginas_do_portal()),
                 cliente_do_diario=doc.Cliente(abre=rd.abre_por_sao_paulo(caiu), dorme=lambda s: None), abre_csv=CsvFalso())
    assert len(r["aviso"]) == 1 and "diário do TCE-MG falhou" in r["aviso"][0] and "Task timed out" in r["aviso"][0]
    assert r["decisoes"]["tcu"]["novas"] == 2 and "decisoes/lido_ate.json" not in s3.nomes()


# ---------- o Terraform ----------

def test_a_funcao_nasce_em_sao_paulo_sem_permissao_relogio_endereco_nem_log():
    assert re.findall(r'^resource "(\w+)"', FUNCAO_TF, flags=re.MULTILINE) == ["aws_iam_role", "aws_lambda_function"]
    assert 'regiao_sao_paulo     = "sa-east-1"' in FUNCAO_TF and "region        = local.regiao_sao_paulo" in FUNCAO_TF
    assert 'handler       = "contato.repasse_do_diario.handler"' in FUNCAO_TF and "memory_size   = 256" in FUNCAO_TF
    assert "permissions_boundary = local.teto_dos_servicos" in FUNCAO_TF
    tempo = int(re.search(r"timeout       = (\d+)", FUNCAO_TF).group(1))
    assert rd.TEMPO_MAXIMO_S < tempo < rd.ESPERA_DA_CHAMADA_S


def test_a_tarefa_da_noite_recebe_o_arn_e_so_chama_essa_funcao():
    assert f'name = "{rd.CHAVE_DA_FUNCAO}", value = var.diario_do_tce_mg_por_sao_paulo ? local.arn_diario_de_minas : ""' in LEITURA_TF
    regra = LEITURA_TF.split('"ChamaORepasseDoDiarioDeMinas"')[1].split("}")[0]
    assert "resources = [local.arn_diario_de_minas]" in regra and '["lambda:InvokeFunction"]' in regra


def test_a_publicacao_le_e_cria_em_sao_paulo_sem_chamar_nem_apagar():
    for sid, acoes in (("LeFuncaoEmSaoPaulo", {"lambda:Get*", "lambda:List*"}),
                       ("PublicaFuncaoEmSaoPaulo", {"lambda:CreateFunction", "lambda:UpdateFunctionCode",
                                                    "lambda:UpdateFunctionConfiguration", "lambda:TagResource"})):
        regra = PAPEL_TF.split(f'"{sid}"')[1].split("\n      },")[0]
        assert set(re.findall(r'"(lambda:[\w*]+)"', regra)) == acoes
        assert re.findall(r'"(arn:[^"]+)"', regra) == ["arn:aws:lambda:sa-east-1:${local.conta}:function:${var.prefixo}-compras-diario-de-minas"]
    assert 'nome_diario_de_minas = "${var.prefixo}-compras-diario-de-minas"' in FUNCAO_TF      # o mesmo nome da função que nasce
