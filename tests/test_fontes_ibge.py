"""A lista de municípios (contato/fontes/ibge.py): IBGE mais Siconfi, gravada em municipio sem apagar o que outras tarefas escrevem."""
import json

import pytest

from contato import db
from contato.fontes import ibge


def test_ler_municipios_junta_localidades_e_siconfi(pasta_dados):
    municipios = ibge.ler_municipios("MG", pasta_dados)
    assert [m["ibge"] for m in municipios] == ["3100104", "3100203", "3106200", "3122355"]
    abadia = municipios[0]
    assert abadia == {"ibge": "3100104", "nome": "Abadia dos Dourados", "uf": "MG", "populacao": 1000,
                      "regiao_imediata": "Regiao Teste", "cnpj_prefeitura": "18000001000101"}


def test_ler_municipios_ignora_ente_estadual_e_de_outra_uf(pasta_dados):
    # o Siconfi sintético tem um ente estadual de MG e um município de SP: nenhum entra
    assert {m["ibge"] for m in ibge.ler_municipios("MG", pasta_dados)}.isdisjoint({"3100000", "3500000"})


def test_municipio_do_ibge_fora_do_siconfi_e_erro(tmp_path):
    (tmp_path / "ibge").mkdir()
    (tmp_path / "ibge" / "municipios_MG.json").write_text(json.dumps([{"id": 3100104, "nome": "Abadia dos Dourados"}]))
    (tmp_path / "ibge" / "siconfi_entes.json").write_text(json.dumps({"items": []}))
    with pytest.raises(ValueError, match="3100104"):
        ibge.ler_municipios("MG", tmp_path)


def test_carregar_grava_e_nao_apaga_o_que_outras_tarefas_escrevem(novo_banco_url, pasta_dados, tmp_path):
    con = db.conectar("venda", novo_banco_url())
    municipios = ibge.ler_municipios("MG", pasta_dados)
    assert ibge.carregar(con, municipios) == 4
    with db.escrever(con):
        con.execute("UPDATE municipio SET sg_ue_tse = '10015', nota = 7.5, onda = 2 WHERE ibge = '3100104'")
    municipios[0]["populacao"] = 7777
    ibge.carregar(con, municipios)
    linha = con.execute("SELECT populacao, sg_ue_tse, nota, onda FROM municipio WHERE ibge = '3100104'").fetchone()
    assert tuple(linha) == (7777, "10015", 7.5, 2)
    assert con.execute("SELECT COUNT(*) FROM municipio").fetchone()[0] == 4
    assert con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'ibge.municipios_lidos'").fetchone()[0] == "4"
    con.close()


# ---------- a DTB do geoftp, quando a API de localidades não responde (a carga do mapa roda na Virgínia) ----------

def _ods(linhas):
    """Um .ods mínimo: só o content.xml com uma tabela, como o LibreOffice grava (célula repetida no fim da linha)."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    def celula(texto):
        return f'<table:table-cell><text:p>{escape(texto)}</text:p></table:table-cell>'

    corpo = "".join(
        "<table:table-row>" + "".join(celula(t) for t in linha)
        + '<table:table-cell table:number-columns-repeated="1000"/></table:table-row>'
        for linha in linhas
    )
    xml = ('<?xml version="1.0" encoding="UTF-8"?><office:document-content '
           'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
           'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
           'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:spreadsheet>'
           f'<table:table table:name="DTB">{corpo}</table:table></office:spreadsheet></office:body></office:document-content>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as ods:
        ods.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        ods.writestr("content.xml", xml)
    return buffer.getvalue()


CABECALHO_DTB = ["UF", "Nome_UF", "Região Geográfica Intermediária", "Nome Região Geográfica Intermediária",
                 "Região Geográfica Imediata", "Nome Região Geográfica Imediata", "Município",
                 "Código Município Completo", "Nome_Município"]


def _zip_dtb(destino):
    import zipfile

    linhas = [["TÍTULO : BET - BANCO DE ESTRUTURAS TERRITORIAIS"], ["UF: 99 - BRASIL"], [], CABECALHO_DTB,
              ["31", "Minas Gerais", "3101", "Belo Horizonte", "310001", "Belo Horizonte", "06200", "3106200", "Belo Horizonte"],
              ["31", "Minas Gerais", "3105", "Patos de Minas", "310026", "Patos de Minas", "00104", "3100104", "Abadia dos Dourados"],
              ["35", "São Paulo", "3501", "São Paulo", "350001", "São Paulo", "50308", "3550308", "São Paulo"]]
    with zipfile.ZipFile(destino, "w") as externo:
        externo.writestr("RELATORIO_DTB_BRASIL_2025_MUNICIPIOS.ods", _ods(linhas))
        externo.writestr("RELATORIO_DTB_BRASIL_2025_DISTRITOS.ods", b"outro")


def _baixar_falso(pedidos):
    import urllib.error

    def baixar(url, destino, **kwargs):
        pedidos.append(url)
        destino.parent.mkdir(parents=True, exist_ok=True)
        if url.startswith("https://servicodados.ibge.gov.br"):
            raise urllib.error.URLError(TimeoutError(110, "Connection timed out"))
        if "DTB_2026" in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if "DTB_2025" in url:
            _zip_dtb(destino)
            return destino.stat().st_size
        destino.write_text(json.dumps({"items": [
            {"cod_ibge": 3106200, "uf": "MG", "esfera": "M", "populacao": 2300000, "cnpj": "18715383000140"},
            {"cod_ibge": 3100104, "uf": "MG", "esfera": "M", "populacao": 7000, "cnpj": None},
        ]}), encoding="utf-8")
        return 1

    return baixar


def test_sem_a_api_os_municipios_vem_da_dtb_mais_nova(tmp_path, monkeypatch):
    from datetime import date

    pedidos: list[str] = []
    monkeypatch.setattr(ibge.comum, "baixar", _baixar_falso(pedidos))
    monkeypatch.setattr(ibge, "date", type("Hoje", (), {"today": staticmethod(lambda: date(2026, 11, 13))}))
    assert ibge.baixar("MG", tmp_path) == "dtb"
    assert [p.split("/")[-1] for p in pedidos] == ["municipios", "DTB_2026.zip", "DTB_2025.zip", "entes"]
    localidades = json.loads((tmp_path / "ibge" / "municipios_MG.json").read_text(encoding="utf-8"))
    assert localidades == [
        {"id": 3106200, "nome": "Belo Horizonte", "regiao-imediata": {"nome": "Belo Horizonte"}},
        {"id": 3100104, "nome": "Abadia dos Dourados", "regiao-imediata": {"nome": "Patos de Minas"}},
    ]
    municipios = ibge.ler_municipios("MG", tmp_path)
    assert [(m["ibge"], m["regiao_imediata"], m["populacao"]) for m in municipios] == [
        ("3100104", "Patos de Minas", 7000), ("3106200", "Belo Horizonte", 2300000)]


def test_com_a_variavel_dtb_a_api_nem_e_chamada_e_o_zip_e_reaproveitado(tmp_path, monkeypatch):
    from datetime import date

    pedidos: list[str] = []
    monkeypatch.setattr(ibge.comum, "baixar", _baixar_falso(pedidos))
    monkeypatch.setenv(ibge.VARIAVEL_ORIGEM, "dtb")
    _zip_dtb(tmp_path / "DTB.zip")
    (tmp_path / "ibge").mkdir()
    (tmp_path / "DTB.zip").rename(tmp_path / "ibge" / "DTB_2026.zip")
    monkeypatch.setattr(ibge, "date", type("Hoje", (), {"today": staticmethod(lambda: date(2026, 11, 13))}))
    assert ibge.baixar("MG", tmp_path) == "dtb"
    assert [p.split("/")[-1] for p in pedidos] == ["entes"]


def test_api_vazia_vai_para_a_dtb_sem_esperar_e_dtb_que_nao_abre_passa_ao_ano_anterior(tmp_path, monkeypatch):
    """A API do IBGE tem a DTB como segunda via, então ela tenta uma vez só (esperas_s vazio). A DTB de um ano que vem
    ruim depois das tentativas (DownloadInvalido) cede a vez ao ano anterior, como o 404."""
    from datetime import date

    pedidos: list[tuple[str, tuple | None]] = []
    falso = _baixar_falso([])

    def baixar(url, destino, **kwargs):
        pedidos.append((url.split("/")[-1], kwargs.get("esperas_s")))
        if url.startswith("https://servicodados.ibge.gov.br"):
            raise ibge.comum.DownloadInvalido("municipios chegou com 0 bytes em 1 tentativas")
        if "DTB_2026" in url:
            raise ibge.comum.DownloadInvalido("DTB_2026.zip chegou com 9 bytes e não abre como zip em 5 tentativas")
        return falso(url, destino, **kwargs)

    monkeypatch.setattr(ibge.comum, "baixar", baixar)
    monkeypatch.setattr(ibge, "date", type("Hoje", (), {"today": staticmethod(lambda: date(2026, 11, 13))}))
    assert ibge.baixar("MG", tmp_path) == "dtb"
    assert pedidos == [("municipios", ()), ("DTB_2026.zip", None), ("DTB_2025.zip", None), ("entes", None)]
    assert (tmp_path / "ibge" / "DTB_2025.zip").exists() and not (tmp_path / "ibge" / "DTB_2026.zip").exists()


def test_dtb_sem_municipio_da_uf_e_erro(tmp_path):
    _zip_dtb(tmp_path / "DTB_2025.zip")
    with pytest.raises(ValueError, match="AC"):
        ibge.municipios_da_dtb(tmp_path / "DTB_2025.zip", "AC")


def test_fernando_de_noronha_entra_sem_prefeitura_e_outro_codigo_continua_erro(tmp_path):
    (tmp_path / "ibge").mkdir()
    (tmp_path / "ibge" / "municipios_PE.json").write_text(json.dumps([
        {"id": 2605459, "nome": "Fernando de Noronha", "regiao-imediata": {"nome": "Recife"}},
        {"id": 2611606, "nome": "Recife", "regiao-imediata": {"nome": "Recife"}},
    ]))
    (tmp_path / "ibge" / "siconfi_entes.json").write_text(json.dumps({"items": [
        {"cod_ibge": 2611606, "uf": "PE", "esfera": "M", "populacao": 1500000, "cnpj": "10565000000192"}]}))
    noronha, recife = ibge.ler_municipios("PE", tmp_path)
    assert (noronha["ibge"], noronha["populacao"], noronha["cnpj_prefeitura"]) == ("2605459", None, None)
    assert recife["cnpj_prefeitura"] == "10565000000192"
    (tmp_path / "ibge" / "siconfi_entes.json").write_text(json.dumps({"items": []}))
    with pytest.raises(ValueError, match="2611606"):
        ibge.ler_municipios("PE", tmp_path)
