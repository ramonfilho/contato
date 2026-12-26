"""O texto do Word antigo e do RTF, só com a biblioteca do Python (contato/texto_do_doc.py, 25/12/2026).

Os dois arquivos de tests/fixtures/texto_do_doc são um edital de mentira escrito pelo textutil do Mac, que grava o .doc e o RTF de verdade do Word 97."""
from __future__ import annotations

import io
import struct
import zipfile
from pathlib import Path

import pytest

from contato import referencia_ao_plano as regra
from contato import texto_do_doc as doc

PASTA = Path(__file__).resolve().parent / "fixtures" / "texto_do_doc"
AVISO = (PASTA / "aviso.doc").read_bytes()
LINHAS = ["EDITAL DE PREGÃO ELETRÔNICO Nº 5/2026", "1. DO OBJETO", "Aquisição de café torrado e moído para as repartições, com entrega “no local” – conforme o Anexo I.",
          "Item", "Descrição", "1", "Café em pó, 500 g", "2. DA PARTICIPAÇÃO", "Podem participar as empresas do ramo. Ação, órgão, coração."]


@pytest.mark.parametrize("nome", ["aviso.doc", "aviso.rtf"])
def test_o_texto_sai_com_acento_e_uma_linha_por_paragrafo_e_por_celula(nome):
    assert [linha.strip() for linha in doc.texto((PASTA / nome).read_bytes()).splitlines() if linha.strip()] == LINHAS


class OleDeMentira:
    """Os dois fluxos de um .doc, com os pedaços dados: (texto, em 1 byte?). A tabela tem uma marca de formatação antes, como no Word."""

    def __init__(self, *pedacos, marcas=doc.NA_TABELA_1, versao=doc.NFIB_DO_97, a_mais=0):
        corpo, onde, limites = b"", [], [0]
        for texto, um_byte in pedacos:
            inicio = 0x400 + len(corpo)
            onde.append(2 * inicio + 0x40000000 if um_byte else inicio)
            corpo += texto.encode("cp1252" if um_byte else "utf-16-le")
            limites.append(limites[-1] + len(texto))
        tabela = struct.pack(f"<{len(limites)}I", *limites) + b"".join(struct.pack("<HIH", 0, o, 0) for o in onde)
        clx = b"\x01\x02\x00zz\x02" + struct.pack("<I", len(tabela)) + tabela
        cabeca = bytearray(0x400)
        struct.pack_into("<HH", cabeca, 0, 0xA5EC, versao)
        struct.pack_into("<H", cabeca, 0x0A, marcas)
        struct.pack_into("<I", cabeca, 0x4C, limites[-1] - a_mais)
        struct.pack_into("<II", cabeca, 0x01A2, 3, len(clx))
        self.fluxos = {"WordDocument": bytes(cabeca) + corpo, "0Table" if marcas == 0 else "1Table": b"xyz" + clx}

    def fluxo(self, nome):
        return self.fluxos[nome]


def test_os_pedacos_de_1_e_de_2_bytes_saem_em_ordem_e_o_rodape_fica_de_fora():
    """O texto do Word vem picado, e o cabeçalho, o rodapé e as notas ficam depois do corpo."""
    ole = OleDeMentira(("“Órgão” ", True), ("中 e ção", False), (" fim", True), ("rodapé", False), a_mais=6)
    assert doc._do_word(ole) == "“Órgão” 中 e ção fim"
    assert doc._do_word(OleDeMentira(("café", True), marcas=0)) == "café"


def test_as_letras_de_controle_viram_quebras_e_do_campo_so_fica_o_que_se_le():
    bruto = "1\x0bDO OBJETO\rItem\x07Café\x07\x07\x0cANEXO I\r\x13 HYPERLINK \"x\" \x14o edital\x15 e a página \x13 PAGE \x13 SOMA \x14 9 \x15 \x147\x15.\x01\x08 meia\x1fpalavra\x1ecomposta\xa0fim"
    assert doc._limpo(bruto) == "1\nDO OBJETO\nItem\nCafé\n\n\x0cANEXO I\no edital e a página 7. meiapalavra-composta fim"


@pytest.mark.parametrize(("arquivo", "motivo"), [
    (b"%PDF-1.4", "nem um RTF"), (AVISO[:700], "nao e um documento do Word"), (AVISO[:512] + AVISO[1024:], "nao e um documento do Word|quebrado"), (doc.OLE2 + bytes(600), "setores de outro tamanho"), (b"{\\rtf1\\bin5 abcde}", "binario")])
def test_o_arquivo_que_nao_se_le_diz_por_que(arquivo, motivo):
    with pytest.raises(doc.NaoEDoc, match=motivo):
        doc.texto(arquivo)


@pytest.mark.parametrize(("ole", "motivo"), [
    (OleDeMentira(("x", True), marcas=doc.COM_SENHA + doc.NA_TABELA_1), "senha"), (OleDeMentira(("x", True), versao=0x68), "anterior ao 97")])
def test_o_word_com_senha_ou_antigo_demais_nao_sai_como_texto_trocado(ole, motivo):
    with pytest.raises(doc.NaoEDoc, match=motivo):
        doc._do_word(ole)


def test_a_pasta_que_da_a_volta_em_si_mesma_nao_prende_a_leitura():
    """O arquivo é de terceiro: a lista de setores pode apontar para trás."""
    for posicao in range(512, len(AVISO) - 4, 4):
        if AVISO[posicao:posicao + 4] == struct.pack("<I", 0xFFFFFFFE):
            try:
                doc.texto(AVISO[:posicao] + struct.pack("<I", 1) + AVISO[posicao + 4:])
            except doc.NaoEDoc:
                pass


def test_no_rtf_ficam_de_fora_a_fonte_a_figura_e_o_comando():
    rtf = (rb"{\rtf1\ansi{\fonttbl{\f0 Arial;}}{\*\generator Word;}{\pict 89504e47}{\header topo}\pard Caf\'e9 \uc1\u8220?bom\u8221? e {\b forte}\par\clwWidth466 A\cell B\cell\row\page ANEXO \{I\}\~fim"
           rb"{\field{\*\fldinst HYPERLINK x}{\fldrslt o site}}}")
    assert doc.texto(rtf) == "Café “bom” e forte\nA\nB\n\n\fANEXO {I} fimo site"


def test_a_leitura_comum_so_abre_o_word_antigo_para_quem_pede():
    """O leitor das compras de Contagem continua mandando o .doc para a leitura de imagem da noite."""
    assert regra.texto_do_arquivo(AVISO).situacao == regra.FORMATO_NAO_LIDO
    lido = regra.texto_do_arquivo(AVISO, doc=doc.texto)
    assert lido.situacao is None and "Café em pó" in lido.texto
    with pytest.raises(regra.ArquivoIlegivel, match="nao e um documento do Word"):
        regra.texto_do_arquivo(AVISO[:700], doc=doc.texto)


def _zip(**dentro):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, corpo in dentro.items():
            z.writestr(nome, corpo)
    return b.getvalue()


def test_no_zip_o_word_antigo_entra_uma_vez_e_o_quebrado_conta_como_nao_lido():
    rtf, docx = (PASTA / "aviso.rtf").read_bytes(), _zip(**{"word/document.xml": "<w:p>o novo</w:p>"})
    lido = regra.texto_do_arquivo(_zip(**{"a.doc": AVISO, "b.rtf": rtf, "c.doc": AVISO[:700], "d.zip": _zip(**{"e.DOC": AVISO}), "f.docx": docx, "f.doc": AVISO}), doc=doc.texto)
    assert lido.situacao is None and lido.texto.count("DO OBJETO") == 3 and "o novo" in lido.texto and lido.documentos_de_fora == 1
    sem = regra.texto_do_arquivo(_zip(**{"a.doc": AVISO, "f.docx": docx}))
    assert sem.texto.strip() == "o novo" and sem.documentos_de_fora == 1
