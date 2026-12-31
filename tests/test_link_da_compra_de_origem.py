"""Cada preço leva à compra de onde ele veio (28/12/2026): na página, na tabela para o processo e no mapa de preços em PDF."""
import datetime as dt
import re

import pypdfium2 as pdfium
import pytest

from contato import documento_em_pdf, tabela_dos_precos, tela_dos_precos
from contato.escrita_em_pdf import Escrita
from contato.pesquisa_de_precos import PORTAL, TRIBUNAL

ENDERECO = "https://pncp.gov.br/app/editais/60747318000162/2025/994"
DO_PORTAL = {"id": -1, "compra": "60747318000162-1-000994/2025", "fonte": PORTAL, "orgao": "Instituto de Assistência", "cidade": "São Paulo", "uf": "SP", "descricao": "Agulha"}
DO_TRIBUNAL = {**DO_PORTAL, "id": 1, "compra": "contrato 1/2022", "fonte": TRIBUNAL, "cidade": "Areado", "uf": "MG"}


def test_o_portal_tem_a_pagina_da_compra_e_o_tribunal_diz_onde_consultar():
    onde = tabela_dos_precos.onde_conferir
    assert onde(DO_PORTAL) == ENDERECO
    assert onde(DO_TRIBUNAL) == "dadosabertos.tce.mg.gov.br, contrato 1/2022"      # sem página por contrato, e sem endereço inventado
    assert onde({"anexo": "proposta.pdf", "fonte": "Resposta da empresa"}) == onde({**DO_PORTAL, "compra": None}) == onde({**DO_PORTAL, "compra": "123/2025"}) == ""


def test_na_pagina_o_link_abre_em_outra_aba():
    do_portal, do_tribunal = (tela_dos_precos._origem("", {}, p) for p in (DO_PORTAL, DO_TRIBUNAL))
    assert f'<a href="{ENDERECO}" target="_blank" rel="noopener noreferrer">' in do_portal and "Abrir a compra no portal nacional" in do_portal
    assert "<a " not in do_tribunal and "Onde consultar: dadosabertos.tce.mg.gov.br, contrato 1/2022" in do_tribunal
    assert tabela_dos_precos._na_pagina(ENDERECO).startswith(f'<a href="{ENDERECO}" target="_blank"') and tabela_dos_precos._na_pagina("<b>") == "&lt;b&gt;"


def test_no_mapa_em_pdf_o_endereco_partido_em_linhas_leva_inteiro():
    colunas = ["Item", "Nome", "Produto como foi vendido", "Compra de origem", "Empresa", "CNPJ", "Data", "Fonte", "Onde conferir", "Preço", "Vale", "Motivo"]
    linhas = [[1, "Agulha", "Agulha " * 30, tabela_dos_precos._origem(p), "Empresa " * 9, "", "17/07/2025", p["fonte"], tabela_dos_precos.onde_conferir(p), "R$ 1,00", "Sim", "Motivo " * 30] for p in (DO_PORTAL, DO_TRIBUNAL)]
    papel, quadro = Escrita(linhas_do_alto=["PREFEITURA"], deitado=True), documento_em_pdf._no_papel("", colunas, linhas, False)
    papel.quadro(quadro["titulo"], quadro["cabeca"], quadro["linhas"], quadro["grupos"])
    pdf = papel.bytes("Mapa", "Prefeitura", dt.datetime(2026, 12, 28, 11, 0))
    ligados = re.findall(rb"/URI \(([^)]+)\)", pdf)
    assert ligados and set(ligados) == {ENDERECO.encode()} and b"/Annots [" in pdf


def _links_da_celula(celula: str) -> list[str]:
    """Os endereços para onde a célula leva, lidos por um leitor de PDF, que também recusa o arquivo com erro de formato."""
    papel = Escrita(linhas_do_alto=["PREFEITURA"])
    papel.quadro("", ["Item", "Fonte", "Motivo"], [["1", celula, "Motivo " * 60]])
    dados = papel.bytes("Mapa", "Prefeitura", dt.datetime(2026, 12, 28, 11, 0))
    crus = re.findall(rb"/A << /S /URI /URI \(((?:\\.|[^\\()])*)\) >> >>\n", dados)
    assert len(crus) == dados.count(b"/URI /URI")           # nenhum endereço fecha o parêntese antes da hora
    assert len(pdfium.PdfDocument(dados)) >= 1
    return [re.sub(rb"\\(.)", rb"\1", c).decode("ascii") for c in crus]


@pytest.mark.parametrize("celula, leva", [
    ("https://exemplo.com.br/cadeira-dobravel…", "https://exemplo.com.br/cadeira-dobravel"),
    ("https://exemplo.com.br/cadeira–dobravel", "https://exemplo.com.br/cadeira%E2%80%93dobravel"),
    ("https://exemplo.com.br/licitação?p=1%20", "https://exemplo.com.br/licita%C3%A7%C3%A3o?p=1%20"),
    ("https://exemplo.com.br/a)b", "https://exemplo.com.br/a)b"),
    ("https://exemplo.com.br/a(b", "https://exemplo.com.br/a(b"),
    ("https://exemplo.com.br/item_(1)", "https://exemplo.com.br/item_(1)"),
    ("https://exemplo.com.br/item\\", "https://exemplo.com.br/item%5C"),
    ("https://exemplo.com.br/“preço”", "https://exemplo.com.br/"),
    ("Fora do mercado (veja em https://exemplo.com.br/" + "cadeira-de-rodas/" * 8 + "fim).", "https://exemplo.com.br/" + "cadeira-de-rodas/" * 8 + "fim"),
    ("https://exemplo.com.br/" + "cadeira-de-rodas/" * 8 + "fim Empresa", "https://exemplo.com.br/" + "cadeira-de-rodas/" * 8 + "fim"),
    ("https://exemplo.com.br/" + "relatorio-de-precos/" * 3 + " Empresa", "https://exemplo.com.br/" + "relatorio-de-precos/" * 3),
    ("https://um.com.br/" + "relatorio/" * 8 + " https://dois.com.br/" + "relatorio/" * 8, "https://um.com.br/" + "relatorio/" * 8 + " https://dois.com.br/" + "relatorio/" * 8),
    ("https://", ""), ("https://…", ""), ("https://)", "")])
def test_o_pdf_sai_com_qualquer_endereco_e_o_link_leva_so_ao_endereco(celula, leva):
    assert list(dict.fromkeys(_links_da_celula(celula))) == leva.split()
