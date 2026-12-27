"""O botão de baixar e os avisos de prazo no sistema inteiro, com o banco de teste: a pessoa entra, baixa os documentos e lê os avisos (27/12/2026)."""
from __future__ import annotations

import base64
import io
import re
import threading
import zipfile
from datetime import date, timedelta

import pytest

from contato import avisos_da_compra as avisos
from contato import documento_em_pdf
from contato.lambdas import compras_banco
from tests.test_compra_em_andamento import abrir, andar, ate, banco, com_precos, piloto, quem  # noqa: F401
from tests.test_documento_em_pdf import DaTela, NO_PAPEL_OS_PRECOS, do_documento, paginas, sem_os_precos
from tests.test_tela_da_compra import com_o_exemplo, site  # noqa: F401


@pytest.fixture(autouse=True)
def uma_conexao(monkeypatch):
    """Na nuvem cada leitura abre a sua conexão. Aqui há uma só, e as leituras do botão fazem fila nela."""
    fila, direta = threading.RLock(), compras_banco.executar

    def executar(*args, **mais):
        with fila:
            return direta(*args, **mais)
    monkeypatch.setattr(compras_banco, "executar", executar)


def texto_da_pagina(site, compra: int, tipo: str) -> tuple[list[str], list[list[str]]]:  # noqa: F811
    """As palavras da página e a cabeça de cada tabela dela."""
    leitor = DaTela()
    if tipo == documento_em_pdf.MAPA:
        html = site.abre("saude", "/precos", f"processo={compra}&tabela=1")["body"]
        html = re.search(r'<section class="tabela-do-processo".*?</h2>(.*?)</section>', html, re.DOTALL)[1].replace("h3>", "h2>")
    else:
        html = site.abre("saude", "/documento", f"processo={compra}&tipo={tipo}")["body"]
        html = re.search(r'<article class="texto">(.*?)</article>', html, re.DOTALL)[1]
    leitor.feed(html)
    return "".join(leitor.texto).split(), [re.findall(r"<th[^>]*>(.*?)</th>", t) for t in re.findall(r"<thead>(.*?)</thead>", html, re.DOTALL)]


def test_todos_os_documentos_da_compra_baixam_com_o_texto_da_pagina_de_cada_um(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "aprovacoes")
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Baixar todos os prontos" in pagina and "Documento do pedido, Estudo técnico, Mapa de preços, Termo de referência, Requisição, Edital e Minuta do contrato" in pagina
    r = site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=todos")
    assert r["statusCode"] == 200 and r["headers"]["content-type"] == "application/zip"
    tipos = documento_em_pdf.NA_ORDEM
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(r["body"]))) as z:
        assert [n.split(" ", 1)[1][:-4] for n in z.namelist()] == [documento_em_pdf.NO_PAPEL[t] for t in tipos]
        for tipo, nome in zip(tipos, z.namelist(), strict=True):
            # a compra já saiu da mão da secretaria, e por isso a página dela não tem os botões de cada parte
            na_tela, cabecas = texto_da_pagina(site, compra, tipo)
            if tipo == "pedido":            # o modelo dos documentos é assunto do sistema, e não vai para o processo
                na_tela = na_tela[:na_tela.index("Modelo") - 1]
            if tipo == documento_em_pdf.MAPA:
                no_papel = do_documento(z.read(nome), [NO_PAPEL_OS_PRECOS if "Motivo" in c else [x for x in c if x != "Descrição"] for c in cabecas])
                assert sem_os_precos(no_papel).replace("sem preço", "") .split() == sem_os_precos(" ".join(na_tela).replace(" Descrição ", " ")).split(), tipo
            else:
                # no termo de referência, a aprovação do secretário vem com outra data, depois da assinatura de quem fez
                no_papel = " ".join(do_documento(z.read(nome), cabecas).split()).split(" Contagem, ____ de ")[0]
                assert no_papel.split() == na_tela and "None" not in na_tela, tipo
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
    assert "/documento/baixar" not in site.pagina("saude", "/precos", f"processo={compra}")          # sem preço ainda não há mapa para baixar
    com_precos(quem["saude"], compra)
    for endereco in (f"processo={compra}&procura=1", f"processo={compra}&tabela=1"):
        assert f"/documento/baixar?processo={compra}&tipo=mapa_de_precos" in site.pagina("saude", "/precos", endereco).replace("&amp;", "&")
    rascunho = site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=mapa_de_precos")
    assert rascunho["headers"]["content-disposition"].count("rascunho") == 2 and "Rascunho" in " ".join(paginas(base64.b64decode(rascunho["body"]), inteira=True))
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "devolveu", "compras", motivo="Falta o preço do item 2")
    site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "anotar", "etapa": "pesquisa-de-precos", "responsavel": "Ana", "prazo": (avisos.hoje() + timedelta(days=1)).strftime("%d/%m/%Y")})
    assert "Passou do prazo" not in site.pagina("central", "/compras")
    hoje = avisos.hoje()
    monkeypatch.setattr(avisos, "hoje", lambda: hoje + timedelta(days=15))        # duas semanas depois já houve um dia útil, seja qual for o dia em que o teste roda
    da_secretaria, do_setor = site.pagina("saude", "/compras"), site.pagina("central", "/compras")
    assert "Devolvido" in da_secretaria and "Está com você há 15 dias. Motivo: Falta o preço do item 2. O prazo da etapa Preços era" in da_secretaria and "e passou há 14 dias." in da_secretaria
    assert "Passou do prazo" in do_setor and "Está com a secretaria há 15 dias." in do_setor and "Motivo:" not in do_setor
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    assert "Devolvido" not in site.pagina("saude", "/compras")            # a compra andou, e o aviso some sozinho


def test_tres_compras_com_prazos_diferentes_avisam_uma_vez_cada_no_primeiro_dia_util_depois(site, quem, monkeypatch):  # noqa: F811
    """O prazo da terça avisa na quarta, o da sexta avisa na segunda, e o do sábado vale até a segunda e avisa na terça. A lista é aberta em cada um dos 14 dias, pela secretaria e pelo setor de compras."""
    dia, compras, avisadas = [date(2027, 1, 11)], {}, {"saude": {}, "central": {}}
    monkeypatch.setattr(avisos, "hoje", lambda: dia[0])
    for prazo in ("12/01/2027", "15/01/2027", "16/01/2027"):
        compras[prazo] = compra = abrir(quem["saude"])
        ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
        assert site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "anotar", "etapa": "pesquisa-de-precos", "responsavel": "Ana", "prazo": prazo})["statusCode"] == 303
    com_precos(quem["saude"], compras["12/01/2027"])
    for n in range(14):
        dia[0] = date(2027, 1, 11) + timedelta(days=n)
        if n == 9:                                              # na quarta, 20/01, a etapa da primeira acaba, e o aviso dela some e não volta
            andar(quem["saude"], compras["12/01/2027"], "pesquisa-de-precos", "enviou", "secretaria")
            andar(quem["central"], compras["12/01/2027"], "pesquisa-de-precos", "aprovou", "compras")
        for pessoa, vistas in avisadas.items():
            bloco = re.search(r'<section class="bloco avisos-de-prazo".*?</section>', site.pagina(pessoa, "/compras"), re.DOTALL)
            abre = re.findall(r"/compra\?processo=(\d+)", bloco[0] if bloco else "")
            assert len(abre) == len(set(abre)), (pessoa, dia[0])
            for prazo, compra in compras.items():
                if str(compra) in abre:
                    vistas.setdefault(prazo, []).append(dia[0].day)
                # a página da compra e a tabela das etapas dizem o mesmo que a lista
                assert ("(passou)" in site.pagina(pessoa, "/compra", f"processo={compra}")) == (str(compra) in abre), (pessoa, prazo, dia[0])
    for vistas in avisadas.values():
        assert vistas == {"12/01/2027": [13, 14, 15, 16, 17, 18, 19], "15/01/2027": list(range(18, 25)), "16/01/2027": list(range(19, 25))}
