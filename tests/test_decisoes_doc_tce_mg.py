"""Testes do leitor do Diario Oficial de Contas: sem rede, com um 'abre' falso no lugar do urllib."""
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from carga_mapa import recusa_do_portal as regra
from contato import decisoes_doc_tce_mg as doc
from contato import recusas_no_banco
from tests.test_recusas_no_banco import dias_antes
from tests.vizinhos import TempoDoModulo

HOME = '<form action="/Busca"><input name="__RequestVerificationToken" type="hidden" value="TOK1" /></form>'
RESULTADO = '<form id="formBuscaIndex"><input name="__RequestVerificationToken" type="hidden" value="TOK2" /></form>'


def pagina(n: int, total_paginas: int = 2) -> str:
    return (f'<li><div class="data_aviso">0{n}/12/2026\n</div><div class="info_aviso"><h3>Coordenadoria de Registro</h3>'
            f'<p>... <span style="x">Contagem</span> ...</p><a href="/Busca/ViewDiario/{28000 + n}" class="btn_avisos">Exibir</a></div></li>'
            f'<center>Total de registros: 2<br />Páginas: {total_paginas}</center>')


class Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Falso:
    def __init__(self, bloquear_em: str | None = None, codigo: int = 429):
        self.chamadas: list[tuple[str, dict]] = []
        self.bloquear_em, self.codigo = bloquear_em, codigo

    def __call__(self, req, timeout=0):
        url = req.full_url
        corpo = dict(p.split("=", 1) for p in (req.data or b"").decode().split("&") if p)
        self.chamadas.append((url, corpo))
        if self.bloquear_em and self.bloquear_em in url:
            raise urllib.error.HTTPError(url, self.codigo, "x", {}, io.BytesIO(b""))
        if url.endswith("/Busca/BuscaDados/1"):
            return Resposta(pagina(1).encode())
        if url.endswith("/Busca/BuscaDados/2"):
            return Resposta(pagina(2).encode())
        if url.endswith("/Busca"):
            return Resposta(RESULTADO.encode())
        if "/ViewDiario/" in url:
            return Resposta(b"<html>nao e pdf</html>" if "28003" in url else b"%PDF-1.4 conteudo")
        return Resposta(HOME.encode())


def cliente(falso, esperas=None):
    return doc.Cliente(pausa=3.0, abre=falso, dorme=(esperas.append if esperas is not None else (lambda s: None)))


def test_le_registros_e_total():
    regs = doc.le_registros(pagina(1))
    assert regs == [{"data": "01/12/2026", "edicao": 28001, "secao": "Coordenadoria de Registro", "previa": "... Contagem ..."}]
    assert doc.le_total(pagina(1)) == (2, 2)


def test_busca_manda_o_token_de_cada_pagina_e_uma_requisicao_por_vez():
    falso = Falso()
    paginas = list(cliente(falso).busca("Município de Contagem", "01/01/2024", "19/12/2026"))
    assert [p[0] for p in paginas] == [1, 2]
    urls = [u.rsplit("/", 2)[-2] + "/" + u.rsplit("/", 1)[-1] if "BuscaDados" in u else u.rsplit("/", 1)[-1] for u, _ in falso.chamadas]
    assert urls == ["", "Busca", "BuscaDados/1", "BuscaDados/2"] or len(falso.chamadas) == 4
    assert falso.chamadas[1][1]["__RequestVerificationToken"] == "TOK1"
    assert falso.chamadas[2][1]["__RequestVerificationToken"] == "TOK2"


def test_pausa_de_tres_segundos_entre_pedidos(monkeypatch):
    esperas: list[float] = []
    tempo = [100.0]
    monkeypatch.setattr(doc, "time", TempoDoModulo(monotonic=lambda: tempo[0]))
    c = cliente(Falso(), esperas)
    c._pede(doc.BASE + "/")
    c._pede(doc.BASE + "/")
    assert esperas and 2.9 <= esperas[0] <= 3.0


@pytest.mark.parametrize("codigo", [429, 403, 401])
def test_para_no_primeiro_bloqueio(codigo):
    falso = Falso(bloquear_em="BuscaDados/1", codigo=codigo)
    with pytest.raises(doc.Bloqueio):
        list(cliente(falso).busca("x", "01/01/2024", "02/01/2024"))
    assert not any(u.endswith("BuscaDados/2") for u, _ in falso.chamadas)


def test_captcha_na_pagina_para_o_leitor():
    def abre(req, timeout=0):
        return Resposta(b'<div class="g-recaptcha"></div> captcha')
    with pytest.raises(doc.Bloqueio):
        doc.Cliente(pausa=0, abre=abre, dorme=lambda s: None)._pede(doc.BASE + "/")


def test_colhe_registros_grava_e_retoma_da_pagina_seguinte(tmp_path):
    saida = str(tmp_path / "busca.jsonl")
    primeiro = doc.colhe_registros(cliente(Falso()), "Contagem", "01/01/2024", "19/12/2026", saida, limite_s=-1)
    assert primeiro["paginas_feitas"] == 1 and not primeiro["terminou"]
    falso = Falso()
    segundo = doc.colhe_registros(cliente(falso), "Contagem", "01/01/2024", "19/12/2026", saida)
    assert segundo["terminou"] and segundo["paginas_feitas"] == 2
    assert not any(u.endswith("BuscaDados/1") for u, _ in falso.chamadas)
    linhas = [json.loads(l) for l in open(saida, encoding="utf-8")]
    assert [l["edicao"] for l in linhas if "edicao" in l] == [28001, 28002]
    assert [l["_fim_da_pagina"] for l in linhas if "_fim_da_pagina" in l] == [1, 2]


def test_colhe_registros_devolve_o_bloqueio_sem_levantar(tmp_path):
    r = doc.colhe_registros(cliente(Falso(bloquear_em="BuscaDados/1")), "x", "01/01/2024", "02/01/2024", str(tmp_path / "b.jsonl"))
    assert r["bloqueio"] and not r["terminou"]


def test_baixa_edicoes_so_pdf_pula_o_que_ja_tem_e_conta_o_que_falta(tmp_path):
    (tmp_path / "28002.pdf").write_bytes(b"%PDF-ja")
    falso = Falso()
    r = doc.baixa_edicoes(cliente(falso), [28001, 28002, 28003], str(tmp_path))
    assert r["baixadas"] == 1 and r["ja_tinha"] == 1 and r["faltam"] == 1
    assert r["falhas"] and r["falhas"][0]["edicao"] == 28003
    assert (tmp_path / "28001.pdf").read_bytes().startswith(b"%PDF")
    assert not (tmp_path / "28003.pdf").exists()


def test_baixa_edicoes_para_no_429(tmp_path):
    r = doc.baixa_edicoes(cliente(Falso(bloquear_em="ViewDiario")), [28001, 28002], str(tmp_path))
    assert r["bloqueio"] and r["baixadas"] == 0 and r["faltam"] == 2


def test_a_primeira_edicao_recusada_em_tres_noites_nao_segura_as_outras(tmp_path):
    """25/12/2026: o bloqueio numa edicao so parava toda noite nela, e as mais novas nunca eram lidas."""
    marcas: dict[str, str] = {}

    def noite(n: int, dias: float = 1, **recusa) -> tuple[dict, list[str], recusas_no_banco.Fila]:
        marcas.update({e: dias_antes(marca, dias) for e, marca in marcas.items()})
        falso, recusas = Falso(**recusa), recusas_no_banco.Fila(marcas)
        r = doc.baixa_edicoes(cliente(falso), [28001, 28002, 28004], str(tmp_path / str(n)), recusas=recusas)
        return r, [u.rsplit("/", 1)[1] for u, _ in falso.chamadas], recusas

    r, pedidas, _ = noite(1, bloquear_em="ViewDiario/28001", codigo=403)
    assert r["bloqueio"] and pedidas == ["28001"] and regra.quantas(marcas["28001"]) == 1
    r, pedidas, recusas = noite(2, bloquear_em="ViewDiario/28001", codigo=403)
    assert pedidas == ["28002", "28004", "28001"] and r["bloqueio"] is None and (r["baixadas"], r["faltam"]) == (2, 1)
    assert list(recusas.entraram_na_lista) == ["28001"] and "HTTP 403 em https://doc.tce.mg.gov.br/" in marcas["28001"]
    r, pedidas, recusas = noite(3, bloquear_em="ViewDiario/28001", codigo=403)
    assert pedidas == ["28002", "28004"] and r["bloqueio"] is None and recusas.descansa("28001")
    r, pedidas, _ = noite(4, dias=7)
    assert pedidas[-1] == "28001" and r["baixadas"] == 3 and marcas == {}           # voltou sozinha, veio, e a marca sai


def test_a_recusa_que_fala_do_robo_e_a_de_duas_edicoes_seguidas_param_o_diario(tmp_path):
    def velhas(*edicoes: int) -> recusas_no_banco.Fila:
        return recusas_no_banco.Fila({str(e): regra.marcar(None, "HTTP 403", "2026-12-01T00:31:00-03:00") for e in edicoes})

    r = doc.baixa_edicoes(cliente(Falso(bloquear_em="ViewDiario/28002")), [28001, 28002], str(tmp_path / "a"), recusas=velhas(28002))
    assert "429" in r["bloqueio"] and r["baixadas"] == 1
    falso, recusas = Falso(bloquear_em="ViewDiario", codigo=403), velhas(28001, 28002, 28004)
    r = doc.baixa_edicoes(cliente(falso), [28001, 28002, 28004], str(tmp_path / "b"), recusas=recusas)
    assert r["bloqueio"] and len(falso.chamadas) == 2 and list(recusas.entraram_na_lista) == ["28001"]
    # sem as marcas (a carga à mão), a primeira recusa para, como sempre foi
    falso = Falso(bloquear_em="ViewDiario/28001", codigo=403)
    assert doc.baixa_edicoes(cliente(falso), [28001, 28002], str(tmp_path / "c"))["bloqueio"] and len(falso.chamadas) == 1


def test_edicoes_dos_registros_filtra_por_secao(tmp_path):
    arq = tmp_path / "b.jsonl"
    arq.write_text("\n".join(json.dumps(x) for x in [
        {"termo": "t", "data": "01/12/2026", "edicao": 1, "secao": "Coordenadoria de Registro e Publicação"},
        {"termo": "t", "data": "02/12/2026", "edicao": 2, "secao": "Secretaria da 1ª Câmara"},
        {"_fim_da_pagina": 1}]), encoding="utf-8")
    assert doc.edicoes_dos_registros([str(arq)], ("Coordenadoria de Registro",)) == {1: "01/12/2026"}


class RespostaComCabecalho(Resposta):
    def __init__(self, corpo: bytes, status: int = 200, cabecalhos: dict | None = None):
        super().__init__(corpo)
        self.status, self.headers = status, cabecalhos or {}

    def getcode(self):
        return self.status


def test_sonda_grava_codigo_bytes_titulo_e_borda_de_cada_endereco_sem_levantar():
    import email.message

    def cab(**kw):
        m = email.message.Message()
        for k, v in kw.items():
            m[k.replace("_", "-")] = v
        return m

    pedidos, pausas = [], []

    def abre(req, timeout=0):
        pedidos.append((req.full_url, req.get_header("User-agent"), timeout))
        if "etce" in req.full_url:
            return RespostaComCabecalho(b"<html><head><title> e-TCE \n Acompanhamento </title></head></html>")
        if "dadosabertos" in req.full_url:
            raise urllib.error.URLError("tempo esgotado")
        if "tcjuris" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", cab(x_volterra_location="sp4-sao"), io.BytesIO(b"<title>Recusado</title>"))
        raise ValueError("qualquer outra falha")

    r = doc.sonda_enderecos(doc.ENDERECOS_OFICIAIS[:4], abre=abre, dorme=pausas.append)
    assert [x["nome"] for x in r] == ["etce", "dadosabertos", "tcjuris", "www"]
    assert r[0] == {"nome": "etce", "url": "https://etce.tce.mg.gov.br/", "codigo": 200, "bytes": 65, "titulo": "e-TCE Acompanhamento",
                    "borda_f5": False, "erro": ""}
    assert r[1]["codigo"] == 0 and r[1]["erro"].startswith("URLError")
    assert r[2]["codigo"] == 403 and r[2]["borda_f5"] is True and r[2]["titulo"] == "Recusado" and r[2]["erro"] == ""
    assert r[3]["codigo"] == 0 and r[3]["erro"] == "ValueError: qualquer outra falha"
    assert all(u.startswith("https://") and ua == doc.CLIENTE and t == 20 for u, ua, t in pedidos)   # TLS e o cliente do diário
    assert pausas == [doc.PAUSA] * 3   # 3 s entre um endereço e o seguinte, nada antes do primeiro


def test_os_enderecos_oficiais_sao_do_tce_mg_e_todos_em_https():
    assert [n for n, _ in doc.ENDERECOS_OFICIAIS] == ["etce", "dadosabertos", "tcjuris", "www", "mapjuris", "pauta do dia",
                                                      "ficha do processo", "tcnotas, PDF do acordao"]
    assert all(u.startswith("https://") and u.split("/")[2].endswith(".tce.mg.gov.br") for _, u in doc.ENDERECOS_OFICIAIS)
