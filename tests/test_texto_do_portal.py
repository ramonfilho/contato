"""Texto dos documentos do portal (scripts/texto_do_portal.py). Nenhum teste usa rede, aws nem tesseract: o pedido, o
processo de fora e o relógio são objetos de mentira, e o PDF de amostra tem poucas linhas."""
import io
import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import texto_do_portal as tp  # noqa: E402

BOM = "O prazo de entrega da proposta para a compra de material de limpeza é de cinco dias com o aviso da prefeitura. " * 5
LIXO = "ejed sopiqsoas sogãeojadso soageyjuenb sop Jjued ejusuipusje eJed epenbape sieuw sjusueoltouods jeuojoeJsdo " * 5  # página de cabeça para baixo


class Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def abre_com(*respostas):
    fila = list(respostas)
    chamadas = []

    def abrir(pedido):
        chamadas.append(pedido)
        r = fila.pop(0)
        if isinstance(r, Exception):
            raise r
        return Resposta(r)
    abrir.chamadas = chamadas
    return abrir


def erro_http(codigo):
    return urllib.error.HTTPError("http://x", codigo, "x", {}, None)


def test_legibilidade_separa_edital_de_lixo():
    assert tp.legibilidade(BOM) > 0.25
    assert tp.legibilidade(LIXO) < 0.1


def test_envio_nao_troca_texto_bom_por_pior():
    assert tp.deve_enviar(BOM, LIXO)[0] is False
    assert tp.deve_enviar(BOM, BOM[: len(BOM) // 2])[0] is False
    assert tp.deve_enviar(LIXO, BOM)[0] is True
    assert tp.deve_enviar(None, BOM)[0] is True
    assert tp.deve_enviar(BOM, "  ")[0] is False


def test_texto_antigo_ilegivel_e_trocado_mesmo_sendo_maior():
    lixo = "6\n 789 401\x02 464 6\x11\x02\x12\x13\x14\x15\x16\x15\x17\x16\x13 " * 40  # fonte Type 3, texto longo e sem sentido
    assert tp.medida(lixo)["ilegivel"] is True and tp.medida(BOM)["ilegivel"] is False
    assert len(lixo) > len(BOM)
    assert tp.deve_enviar(lixo, BOM)[0] is True


def test_medida_conta_paginas_e_paginas_ruins():
    m = tp.medida("\f".join([BOM, BOM, "(cid:12)(cid:40) " * 20]))
    assert m["paginas"] == 3 and m["paginas_ruins"] == 1 and m["ilegivel"] is False


def test_envio_aceita_texto_maior_mesmo_um_pouco_menos_legivel():
    maior = BOM + (LIXO * 3)
    assert tp.deve_enviar(BOM, maior)[0] is True


def test_chave_e_endereco_usam_o_host_com_www():
    assert tp.chave_da_compra("18715508000131", 2026, 184) == "18715508000131-1-000184/2026"
    assert tp.url_do_arquivo("18715508000131", 2026, 184, 2) == \
        "https://www.pncp.gov.br/api/pncp/v1/orgaos/18715508000131/compras/2026/184/arquivos/2"


def test_lista_le_json_e_compra_sem_arquivo_devolve_vazio():
    abrir = abre_com(json.dumps([{"sequencialDocumento": 1}]).encode(), b"")
    esperas = []
    assert tp.lista_de_arquivos("1", 2026, 1, abrir, dormir=esperas.append) == [{"sequencialDocumento": 1}]
    assert tp.lista_de_arquivos("1", 2026, 2, abrir, dormir=esperas.append) == []
    assert esperas == [tp.PAUSA, tp.PAUSA]
    assert abrir.chamadas[0].get_header("User-agent") == "carga-mapa/1.0"


@pytest.mark.parametrize("codigo", [429, 403])
def test_primeiro_429_ou_bloqueio_para_sem_tentar_de_novo(codigo):
    abrir = abre_com(erro_http(codigo), b"nao deve ser lido")
    with pytest.raises(tp.Bloqueio):
        tp.lista_de_arquivos("1", 2026, 1, abrir, dormir=lambda s: None)
    assert len(abrir.chamadas) == 1


def test_pagina_html_no_lugar_do_arquivo_e_bloqueio(tmp_path):
    with pytest.raises(tp.Bloqueio):
        tp.baixa("1", 2026, 1, 1, tmp_path, abre_com(b"<!DOCTYPE html><html>captcha"), dormir=lambda s: None)


def test_falha_de_rede_tenta_tres_vezes_e_depois_levanta():
    abrir = abre_com(urllib.error.URLError("fora"), urllib.error.URLError("fora"), urllib.error.URLError("fora"))
    with pytest.raises(urllib.error.URLError):
        tp.lista_de_arquivos("1", 2026, 1, abrir, dormir=lambda s: None)
    assert len(abrir.chamadas) == 3


def test_baixa_grava_o_arquivo_inteiro(tmp_path):
    f = tp.baixa("1", 2026, 1, 3, tmp_path, abre_com(b"%PDF-" + b"x" * 100), dormir=lambda s: None)
    assert f.name == "1_2026_1_3.bin" and f.stat().st_size == 105


def processo_de_mentira(paginas_de_cabeca_para_baixo=()):
    """Faz de conta de pdfinfo, pdftoppm, tesseract e sips: a página 2 só sai legível depois do giro de 180 graus."""
    visto = {"comandos": []}

    def roda(comando, **kw):
        visto["comandos"].append(comando[0])
        saida = ""
        if comando[0] == "pdfinfo":
            saida = "Pages:           3\n"
        elif comando[0] == "tesseract":
            img = comando[1]
            saida = LIXO if (("p2.png" in img) and img.endswith("p2.png")) else BOM
        elif comando[0] == "pdftotext":
            saida = ""
        return subprocess.CompletedProcess(comando, 0, saida, "")
    return roda, visto


def test_ocr_gira_so_a_pagina_ruim_e_separa_por_quebra_de_pagina(tmp_path):
    roda, visto = processo_de_mentira()
    texto, n = tp.ocr_do_pdf(tmp_path / "a.pdf", processos=1, roda=roda)
    assert n == 3 and texto.count("\f") == 2
    # só a página 2 saiu ilegível sem girar, então só ela chamou o sips e foi lida duas vezes
    assert visto["comandos"].count("sips") == 1 and visto["comandos"].count("tesseract") == 4
    assert tp.legibilidade(texto.split("\f")[0]) > 0.25


def test_ocr_tenta_90_e_270_quando_180_nao_resolve(tmp_path):
    imagens = []

    def roda(comando, **kw):
        saida = ""
        if comando[0] == "sips":
            imagens.append(comando[5])
        if comando[0] == "tesseract":
            saida = BOM if comando[1].endswith("_270.png") else LIXO
        return subprocess.CompletedProcess(comando, 0, saida, "")
    texto = tp.ocr_da_pagina(tmp_path / "a.pdf", 1, tmp_path, roda)
    assert [Path(i).name for i in imagens] == ["p1_180.png", "p1_90.png", "p1_270.png"] and tp.legibilidade(texto) > 0.25


def _com_nota(centesimos, marca):
    """95 palavras com a legibilidade pedida, em centésimos, e uma marca que diz qual leitura é."""
    return " ".join(["de"] * centesimos + [marca] * (95 - centesimos))


@pytest.mark.parametrize("notas, fica", [
    ((23, 10, 26, 10), "empe"),        # ganho de 0,03: não troca
    ((20, 23, 10, 23), "empe"),        # dois ganhos de 0,03 também não: a conta sai sempre da leitura em pé
    ((10, 13, 15, 12), "noventa"),     # ganho de 0,05: troca
    ((22, 24, 30, 10), "noventa"),     # a de 180 não alcança o ganho, a de 90 alcança
])
def test_a_leitura_girada_do_mac_so_troca_a_em_pe_com_ganho_de_4_centesimos(tmp_path, notas, fica):
    leituras = iter([_com_nota(n, m) for n, m in zip(notas, ("empe", "oitenta", "noventa", "duzentos"))])

    def roda(comando, **kw):
        return subprocess.CompletedProcess(comando, 0, next(leituras) if comando[0] == "tesseract" else "", "")

    assert fica in tp.ocr_da_pagina(tmp_path / "a.pdf", 1, tmp_path, roda).split()


def test_pagina_de_lixo_do_pdftotext_vai_para_o_ocr_e_as_boas_ficam(tmp_path):
    ruim = "\x02\x11\x12\x13 6 789 401\x02 464 " * 15

    def roda(comando, **kw):
        if comando[0] == "pdftotext":
            return subprocess.CompletedProcess(comando, 0, "\f".join([BOM, ruim, BOM]) + "\f", "")
        return subprocess.CompletedProcess(comando, 0, BOM if comando[0] == "tesseract" else "", "")
    texto, metodo = tp.texto_do_pdf(tmp_path / "a.pdf", roda, 1)
    assert metodo == "pdftotext+ocr_das_paginas_ilegiveis" and texto.count("\f") == 2
    assert all(tp.legibilidade(p) > 0.25 for p in texto.split("\f"))


def test_pdf_sem_texto_vai_para_ocr_e_pdf_com_texto_fica_no_pdftotext(tmp_path):
    roda, _ = processo_de_mentira()
    assert tp.texto_do_pdf(tmp_path / "a.pdf", roda, 1)[1] == "tesseract_por_0_90_180_270"

    def com_texto(comando, **kw):
        return subprocess.CompletedProcess(comando, 0, "\f".join([BOM] * 3) + "\f", "")
    texto, metodo = tp.texto_do_pdf(tmp_path / "a.pdf", com_texto, 1)
    assert metodo == "pdftotext" and texto.count("\f") == 2


def test_envia_nao_chama_a_nuvem_quando_o_novo_e_pior():
    chamadas = []
    r = tp.envia("1-1-000001/2026", 1, LIXO, antigo=BOM, roda=lambda c, **k: chamadas.append(c))
    assert r["enviado"] is False and chamadas == []


def test_envia_manda_o_texto_em_arquivo_e_le_a_resposta():
    def roda(comando, **kw):
        entrada = Path(comando[comando.index("--payload") + 1].removeprefix("fileb://"))
        pedido = json.loads(entrada.read_text())
        assert pedido["op"] == "documentos_da_compra.gravar_texto" and pedido["texto"] == BOM
        Path(comando[-1]).write_text(json.dumps({"ok": True, "resultado": {"caracteres": len(BOM)}}))
        return subprocess.CompletedProcess(comando, 0, "", "")
    r = tp.envia("1-1-000001/2026", 2, BOM, antigo=None, roda=roda)
    assert r["enviado"] is True and r["resposta"] == {"caracteres": len(BOM)}
