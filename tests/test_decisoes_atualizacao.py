"""A atualização das decisões dos tribunais (contato/decisoes_atualizacao.py, item 0.1.11), sem rede e sem pdftotext.

Entrada: a edição de amostra do diário do TCE-MG (tests/fixtures/doc_tce_mg_amostra.txt), linhas escritas aqui, um cliente falso
do diário e a amostra do CSV do informativo do TCU (tests/test_decisoes_tcu.py).
O que acontece: os testes conferem a janela de datas, as buscas com a escolha de seções da carga, a comparação com o que está
guardado (nova, mudada, republicada, igual), o descarte do item de ata de processo já conhecido e o pedido condicional do CSV.
Saída: um teste reprova quando a atualização regrava o que já está guardado, deixa de achar a linha nova ou baixa o CSV sem mudança.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import urllib.error
from pathlib import Path

import pytest

from contato import decisoes_atualizacao as da
from contato import decisoes_doc_tce_mg as doc
from contato.decisoes_no_banco import CAMPOS_DO_ARQUIVO
from tests.test_decisoes_tcu import AMOSTRA as CSV_TCU

AMOSTRA = (Path(__file__).parent / "fixtures" / "doc_tce_mg_amostra.txt").read_text(encoding="utf-8")


def linhas_da_amostra(tmp_path) -> list[dict]:
    pasta = tmp_path / "txt"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "28000.txt").write_text(AMOSTRA, encoding="utf-8")
    linhas, _ = da.linhas_da_pasta(pasta, {28000: "01/12/2026"}, [])
    return linhas


def linha(**kw) -> dict:
    base = {c: "" for c in CAMPOS_DO_ARQUIVO}
    base.update(tribunal="TCE-MG", numero="Denúncia 1000001", chave="a", data="2026-12-01", de_contagem=False, causas=[],
                grupo="improcedente", resultado="improcedente")
    base.update(kw)
    return base


class DiarioFalso:
    """O cliente do diário com as buscas programadas: termo -> registros (secao, edicao, data)."""

    def __init__(self, registros: dict[str, list[dict]], bloquear_no_termo: str | None = None):
        self.registros, self.bloquear_no_termo = registros, bloquear_no_termo
        self.buscas: list[tuple[str, str, str]] = []

    def busca(self, termo, inicio, fim):
        self.buscas.append((termo, inicio, fim))
        if termo == self.bloquear_no_termo:
            raise doc.Bloqueio("HTTP 429")
        yield 1, len(self.registros.get(termo, [])), 1, self.registros.get(termo, [])


# ---------------------------------------------------------------------------------------------------------------------------------
# Janela e buscas
# ---------------------------------------------------------------------------------------------------------------------------------
def test_janela_vai_da_linha_mais_nova_menos_a_folga_ate_hoje():
    guardadas = [linha(data="2026-12-15"), linha(data="2026-11-01"), linha(tribunal="TCU", data="2026")]
    assert da.janela(guardadas, dt.date(2026, 12, 22)) == ("08/12/2026", "22/12/2026")
    assert da.janela([], dt.date(2026, 12, 22)) == ("22/11/2026", "22/12/2026")


def test_buscas_usam_a_escolha_de_secoes_da_carga():
    reg = lambda secao, edicao: {"secao": secao, "edicao": edicao, "data": "10/12/2026"}  # noqa: E731
    falso = DiarioFalso({
        "Prefeitura Municipal de Contagem": [reg("Ministério Público de Contas", 1), reg("Secretaria Geral", 2)],
        "Município de Contagem": [reg("Coordenadoria de Registro e Publicação", 3)],
        "Denúncia": [reg("Ministério Público de Contas", 4), reg("Coordenadoria de Registro e Publicação", 5)],
        "Representação": [],
    })
    edicoes, contagem = da.edicoes_da_janela(falso, "08/12/2026", "22/12/2026")
    assert sorted(edicoes) == [1, 3, 5]
    assert contagem["por_termo"] == {"Prefeitura Municipal de Contagem": 2, "Município de Contagem": 1, "Denúncia": 2, "Representação": 0}
    assert [b[0] for b in falso.buscas] == list(da.TERMOS_DE_CONTAGEM + da.TERMOS_DO_RESTO_DE_MINAS)


def test_bloqueio_na_busca_para_sem_baixar_nada(tmp_path, monkeypatch):
    monkeypatch.setattr(da, "textos_das_edicoes", lambda *a, **k: pytest.fail("não devia baixar depois do bloqueio"))
    rel = da.atualiza_tce_mg(DiarioFalso({}, bloquear_no_termo="Denúncia"), [linha()], [], tmp_path, dt.date(2026, 12, 22))
    assert rel["bloqueio"] == "HTTP 429" and rel["a_gravar"] == []


def test_sem_pdftotext_nada_e_lido(tmp_path, monkeypatch):
    monkeypatch.setattr(da.shutil, "which", lambda nome: None)
    with pytest.raises(da.SemExtrator):
        da.textos_das_edicoes(DiarioFalso({}), [1], tmp_path)


def test_cada_pdf_vira_o_txt_e_o_raw(tmp_path, monkeypatch):
    def baixa(cliente, edicoes, pasta, limite_s, recusadas=None):
        Path(pasta).mkdir(parents=True, exist_ok=True)
        (Path(pasta) / "28000.pdf").write_bytes(b"%PDF")
        return {"baixadas": 1, "bloqueio": None}

    chamadas = []
    monkeypatch.setattr(da.shutil, "which", lambda nome: "/bin/pdftotext")
    monkeypatch.setattr(da.doc, "baixa_edicoes", baixa)
    monkeypatch.setattr(da.subprocess, "run", lambda cmd, **k: chamadas.append(cmd) or type("R", (), {"stdout": "raw" if "-raw" in cmd else "txt"})())
    assert da.textos_das_edicoes(DiarioFalso({}), [28000], tmp_path)["convertidas"] == 1
    assert (tmp_path / "txt" / "28000.txt").read_text() == "txt" and (tmp_path / "txt" / "28000.raw").read_text() == "raw"
    assert [c[1] for c in chamadas] == ["-raw", str(tmp_path / "pdf" / "28000.pdf")]


# ---------------------------------------------------------------------------------------------------------------------------------
# Comparação com o que está guardado
# ---------------------------------------------------------------------------------------------------------------------------------
def test_edicao_ja_lida_pela_carga_da_zero_novas(tmp_path):
    linhas = linhas_da_amostra(tmp_path)
    assert linhas, "a amostra devia dar ao menos uma linha"
    c = da.compara(linhas, linhas)
    assert c["novas"] == c["mudadas"] == c["republicadas"] == [] and c["iguais"] == len(linhas)


def test_compara_separa_nova_mudada_republicada_e_igual():
    guardadas = [linha(numero="Denúncia 1", chave="k1", decisao="d1"), linha(numero="Denúncia 2", chave="k2", decisao="d2"),
                 linha(numero="Denúncia 3", chave="k3", decisao="d3")]
    novas = [linha(numero="Denúncia 1", chave="k1", decisao="d1"),
             linha(numero="Denúncia 2", chave="k2", decisao="d2", grupo="com_causa"),
             linha(numero="Denúncia 3", chave="outra", decisao="d3"),
             linha(numero="Denúncia 4", chave="k4", decisao="d4")]
    c = da.compara(novas, guardadas)
    assert c["iguais"] == 1
    assert [(x["numero"], x["_campos_mudados"]) for x in c["mudadas"]] == [("Denúncia 2", ["grupo"])]
    assert c["republicadas"] == [{"numero": "Denúncia 3", "chave": "outra", "chave_guardada": "k3"}]
    assert [x["numero"] for x in c["novas"]] == ["Denúncia 4"]


def test_para_gravar_fica_so_com_os_campos_da_gravacao():
    x = da.para_gravar([{**linha(), "ementa": "texto", "tipo": "denuncia", "_campos_mudados": ["grupo"]}])[0]
    assert list(x) == list(CAMPOS_DO_ARQUIVO)


def test_leitura_de_outra_edicao_fica_de_fora():
    leituras = [{"processo": "1", "edicao": 28000}, {"processo": "2", "edicao": "27000"}]
    assert da.leituras_das_edicoes(leituras, {28000}) == [leituras[0]]


def test_item_de_ata_de_processo_com_ementa_anterior_e_descartado(tmp_path):
    ata = linha(numero="Representação 1107644", resultado="multa ao responsável, causa nas razões do voto (ata, sem ementa publicada)")
    ementa = linha(numero="Representação 1107644", resultado="procedente")
    outra = linha(numero="Denúncia 1200000", resultado="a ler (ata sem ementa)")
    conhecidos = da.processos_conhecidos([linha(numero="Denúncia 999999")], [{"processo": "1107644", "edicao": 27781}], tmp_path)
    assert conhecidos == {"999999", "1107644"}
    seguem, fora = da.separa_atas_de_processo_conhecido([ata, ementa, outra], conhecidos)
    assert fora == [ata] and seguem == [ementa, outra]
    (tmp_path / da.ARQUIVO_DOS_PROCESSOS).write_text(json.dumps(["1200000"]), encoding="utf-8")
    assert "1200000" in da.processos_conhecidos([], [], tmp_path)


def test_rodada_inteira_com_edicao_ja_guardada_e_uma_nova(tmp_path, monkeypatch):
    guardadas = linhas_da_amostra(tmp_path / "carga")

    def textos(cliente, edicoes, pasta, limite_s=0, recusadas=None):
        (pasta / "txt").mkdir(parents=True, exist_ok=True)
        (pasta / "txt" / "28000.txt").write_text(AMOSTRA, encoding="utf-8")
        (pasta / "txt" / "28010.txt").write_text(AMOSTRA.replace("1000001", "1000901"), encoding="utf-8")
        return {"baixadas": 2, "bloqueio": None}

    monkeypatch.setattr(da, "textos_das_edicoes", textos)
    reg = [{"secao": "Coordenadoria de Registro", "edicao": 28000, "data": "01/12/2026"},
           {"secao": "Coordenadoria de Registro", "edicao": 28010, "data": "11/12/2026"}]
    rel = da.atualiza_tce_mg(DiarioFalso({"Denúncia": reg}), guardadas, [], tmp_path / "trabalho", dt.date(2026, 12, 22))
    assert rel["janela"] == ["24/11/2026", "22/12/2026"] and rel["edicoes_achadas"] == 2
    assert rel["iguais"] == len(guardadas) and rel["mudadas"] == 0
    assert rel["novas"] >= 1 and all("1000901" in x["numero"] for x in rel["a_gravar"])
    assert (tmp_path / "trabalho" / da.ARQUIVO_DOS_PROCESSOS).exists()


# ---------------------------------------------------------------------------------------------------------------------------------
# TCU
# ---------------------------------------------------------------------------------------------------------------------------------
class RespostaCsv:
    def __init__(self, corpo: bytes, headers: dict):
        self._corpo, self.headers = corpo, headers

    def read(self):
        return self._corpo

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_csv_pede_com_etag_e_304_nao_baixa():
    pedidos = []

    def abre(req, timeout=0):
        pedidos.append(dict(req.header_items()))
        if req.get_header("If-none-match") == '"v1"':
            raise urllib.error.HTTPError(req.full_url, 304, "Not Modified", {}, io.BytesIO(b""))
        return RespostaCsv(("\ufeff" + CSV_TCU).encode("utf-8"), {"ETag": '"v1"', "Last-Modified": "Fri, 18 Dec 2026 18:13:58 GMT"})

    texto, estado = da.baixa_csv_se_mudou({}, abre)
    assert texto.startswith('"KEY"') and estado == {"etag": '"v1"', "last_modified": "Fri, 18 Dec 2026 18:13:58 GMT"}
    texto2, estado2 = da.baixa_csv_se_mudou(estado, abre)
    assert texto2 is None and estado2 == estado
    assert pedidos[1]["If-none-match"] == '"v1"' and pedidos[1]["If-modified-since"].startswith("Fri")


def test_csv_bloqueado_levanta():
    def abre(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(b""))
    with pytest.raises(doc.Bloqueio):
        da.baixa_csv_se_mudou({}, abre)


def test_tcu_item_novo_com_leitura_vira_linha_e_sem_leitura_vai_para_a_ler():
    leituras = {"INFORMATIVO-LC-3-0": {"grupo": "sem_causa_escrita"}}
    r = da.atualiza_tcu(CSV_TCU, [], leituras)
    assert r["itens"] == 2 and r["novas"] == 1 and r["a_ler"] == ["INFORMATIVO-LC-1-0"]
    de_novo = da.atualiza_tcu(CSV_TCU, [{**x, "tribunal": "TCU"} for x in r["a_gravar"]], leituras)
    assert de_novo["novas"] == 0 and de_novo["iguais"] == 1 and de_novo["a_gravar"] == []


def test_linha_de_comando_do_tcu_sem_mudanca(tmp_path, monkeypatch):
    monkeypatch.setattr(da, "baixa_csv_se_mudou", lambda estado: (None, estado))
    vazio = tmp_path / "v.jsonl"
    vazio.write_text("", encoding="utf-8")
    estado, saida = tmp_path / "estado.json", tmp_path / "novas.jsonl"
    estado.write_text(json.dumps({"etag": '"v1"'}), encoding="utf-8")
    assert da.main(["tcu", "--guardadas", str(vazio), "--leituras", str(vazio), "--estado", str(estado), "--saida", str(saida)]) == 0
    assert saida.read_text(encoding="utf-8") == "" and json.loads(estado.read_text(encoding="utf-8")) == {"etag": '"v1"'}



# ---------------------------------------------------------------------------------------------------------------------------------
# A rodada da noite (so_novas, Decisões 98 e 101 de 22/12/2026)
# ---------------------------------------------------------------------------------------------------------------------------------
def test_so_novas_com_guardadas_so_de_chave_nao_acha_mudada():
    guardada = {"tribunal": "TCE-MG", "numero": "Denúncia 1000001", "chave": "a", "data": "2026-12-01", "decisao": "", "resultado": "x"}
    nova = linha(chave="b", numero="Denúncia 1000002", decisao="outra")
    comp = da.compara([linha(resultado="mudou"), nova], [guardada], comparar_campos=False)
    assert comp["iguais"] == 1 and comp["mudadas"] == [] and [x["chave"] for x in comp["novas"]] == ["b"]


def test_janela_usa_o_ultimo_dia_lido_quando_e_mais_novo():
    guardadas = [linha(data="2026-11-01")]
    assert da.janela(guardadas, dt.date(2026, 12, 22)) == ("25/10/2026", "22/12/2026")
    assert da.janela(guardadas, dt.date(2026, 12, 22), lido_ate="2026-12-21") == ("14/12/2026", "22/12/2026")


def test_tcu_na_noite_poe_o_item_sem_leitura_como_a_ler():
    leituras = {"INFORMATIVO-LC-3-0": {"grupo": "sem_causa_escrita"}}
    r = da.atualiza_tcu(CSV_TCU, [], leituras, so_novas=True)
    assert r["novas"] == 2 and {x["grupo"] for x in r["novas_inteiras"]} == {"sem_causa_escrita", "a_ler"}
    a_ler = next(x for x in r["novas_inteiras"] if x["grupo"] == "a_ler")
    assert a_ler["chave"] == "INFORMATIVO-LC-1-0" and a_ler["causa"] == "" and a_ler["como_causa"] == ""
    guardadas = [{"tribunal": "TCU", "numero": x["numero"], "chave": x["chave"], "data": x["data"], "decisao": x["decisao"], "resultado": ""}
                 for x in r["novas_inteiras"]]
    de_novo = da.atualiza_tcu(CSV_TCU, guardadas, leituras, so_novas=True)
    assert de_novo["novas"] == 0 and de_novo["novas_inteiras"] == [] and de_novo["a_ler"] == []
