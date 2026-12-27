"""O botão de baixar e os avisos de prazo no sistema inteiro, com o banco de teste: a pessoa entra, baixa os documentos e lê os avisos (27/12/2026)."""
from __future__ import annotations

import base64
import io
import re
import threading
import zipfile
from datetime import timedelta

import pytest

from contato import avisos_da_compra as avisos
from contato import documento_em_pdf
from contato.lambdas import compras_banco
from tests.test_compra_em_andamento import abrir, andar, ate, banco, piloto, quem  # noqa: F401
from tests.test_documento_em_pdf import DaTela, paginas
from tests.test_tela_da_compra import com_o_exemplo, site  # noqa: F401


@pytest.fixture(autouse=True)
def uma_conexao(monkeypatch):
    """Na nuvem cada leitura abre a sua conexão. Aqui há uma só, e as leituras do botão fazem fila nela."""
    fila, direta = threading.RLock(), compras_banco.executar

    def executar(*args, **mais):
        with fila:
            return direta(*args, **mais)
    monkeypatch.setattr(compras_banco, "executar", executar)


def texto_da_pagina(html: str) -> list[str]:
    leitor = DaTela()
    leitor.feed(re.search(r'<article class="texto">(.*?)</article>', html, re.DOTALL)[1])
    return "".join(leitor.texto).split()


def test_todos_os_documentos_da_compra_baixam_com_o_texto_da_pagina_de_cada_um(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "aprovacoes")
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Baixar todos os prontos" in pagina and "Documento do pedido, Estudo técnico, Termo de referência, Requisição, Edital e Minuta do contrato" in pagina
    r = site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=todos")
    assert r["statusCode"] == 200 and r["headers"]["content-type"] == "application/zip"
    tipos = [t for t in documento_em_pdf.NA_ORDEM if t != documento_em_pdf.MAPA]
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(r["body"]))) as z:
        assert [n.split(" ", 1)[1][:-4] for n in z.namelist()] == [documento_em_pdf.NO_PAPEL[t] for t in tipos]
        for tipo, nome in zip(tipos, z.namelist(), strict=True):
            papel = " ".join(paginas(z.read(nome)))
            # a compra já saiu da mão da secretaria, e por isso a página dela não tem os botões de cada parte
            na_tela = texto_da_pagina(site.abre("saude", "/documento", f"processo={compra}&tipo={tipo}")["body"])
            assert papel[papel.index("1. "):papel.rindex("Contagem, ____")].split() == na_tela, tipo
            assert "Rascunho" not in " ".join(paginas(z.read(nome), inteira=True))


def test_quem_e_de_outra_secretaria_nao_baixa_e_o_rascunho_sai_so_na_pagina_dele(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "termo-de-referencia")
    assert site.abre("obras", "/documento/baixar", f"processo={compra}&tipo=todos")["statusCode"] == 404
    assert site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=edital")["statusCode"] == 303
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    assert pagina.count("Baixar em PDF") == 2 and f"/documento/baixar?processo={compra}&tipo=estudo_tecnico" in pagina


def test_os_avisos_da_lista_seguem_a_compra(site, quem, monkeypatch):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "devolveu", "compras", motivo="Falta o preço do item 2")
    site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "anotar", "etapa": "pesquisa-de-precos", "responsavel": "Ana", "prazo": (avisos.hoje() + timedelta(days=1)).strftime("%d/%m/%Y")})
    assert "Passou do prazo" not in site.pagina("central", "/compras")
    hoje = avisos.hoje()
    monkeypatch.setattr(avisos, "hoje", lambda: hoje + timedelta(days=4))
    da_secretaria, do_setor = site.pagina("saude", "/compras"), site.pagina("central", "/compras")
    assert "Devolvido" in da_secretaria and "Está com você há 4 dias. Motivo: Falta o preço do item 2 O prazo da etapa Preços era" in da_secretaria and "e passou há 3 dias." in da_secretaria
    assert "Passou do prazo" in do_setor and "Está com a secretaria há 4 dias." in do_setor and "Motivo:" not in do_setor
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    assert "Devolvido" not in site.pagina("saude", "/compras")            # a compra andou, e o aviso some sozinho
