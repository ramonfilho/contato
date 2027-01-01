"""O que a pessoa escreve ao lado do código da verba, no texto de cada documento, nunca vira a fonte do dinheiro (31/12/2026).

A regra, a lista de escritas e a leitura dos PDFs estão em tests/test_fonte_do_dinheiro.py. Aqui cada escrita é posta na requisição, no termo de referência, no edital e na minuta, pela página, e a verba é
guardada como a página a traz, sem ninguém mexer em nada."""
from __future__ import annotations

import html
import re

import pytest

from contato import acesso_do_piloto as acesso
from tests.test_compra_em_andamento import abrir, banco, certo, escolher, escrever, piloto, quem  # noqa: F401
from tests.test_dotacao_da_compra import confirma, documento, envia_e_aprova, no_edital
from tests.test_fonte_do_dinheiro import DEPOIS, LEI, OUTRA, VARIAS, confere_as_fontes, do_formulario, guarda, na_requisicao, real  # noqa: F401
from tests.test_requisicao_e_liberacoes import com_precos  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401


def corrige_e_guarda(banco, site, quem, compra, tipo, chave, x, pessoa="saude", guardar=True):  # noqa: F811
    """A pessoa troca o código por ele mesmo com outra coisa do lado, salva, e guarda a verba como a página a traz."""
    partes = documento(quem[pessoa], compra, tipo)[1]
    p = partes[chave] if chave else next(q for q in partes.values() if VARIAS in (q["texto"] or ""))
    novo = re.sub(rf"{re.escape(VARIAS)}(?:\.\d{{8}})?", lambda _m: VARIAS + x, p["texto"])
    assert novo != p["texto"]
    r = site.abre(pessoa, "/documento", campos={"processo": str(compra), "tipo": tipo, "de": "compra", "acao": "corrigir", "ordem": str(p["ordem"]), "sobre": str(p["id"]), "texto_da_parte": novo})
    onde = r["headers"].get("location", "")
    if r["statusCode"] == 400:
        assert html.escape(x.strip()) in html.unescape(r["body"]) or x.strip() in html.unescape(r["body"]), "o que ela escreveu volta na caixa"
    elif "so=verba" in onde:
        corpo = site.pagina(pessoa, "/completar", onde.split("?", 1)[1])
        campos = do_formulario(corpo)
        for dita in filter(None, [*campos["dotacao_mais"].split("|"), campos["dotacao"] if campos["dotacao"] != "outra" else ""]):
            codigo, _, fonte = dita.partition("~") if "~" in dita else (dita[:30], "", dita[31:])
            assert fonte == "" or fonte in LEI[codigo], (x, dita)
        if guardar:
            assert guarda(site, compra, campos, pessoa)["statusCode"] == 303, (x, campos)
    confere_as_fontes(banco, site, compra, (tipo, chave, x))


@pytest.mark.parametrize("chave", ["dinheiro", "previsao"])
def test_no_texto_da_requisicao(banco, quem, real, site, chave):  # noqa: F811
    compra = na_requisicao(banco, quem, f"{VARIAS}.01500702")
    for x in DEPOIS:
        corrige_e_guarda(banco, site, quem, compra, "requisicao", chave, x)
        guarda(site, compra, {"dotacao": "outra", "dotacao_mais": f"{VARIAS}.01500702"})


def test_no_texto_do_termo(banco, quem, real, site):  # noqa: F811
    compra = abrir(quem["saude"])
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        confirma(a, quem["saude"], compra, {"codigo": f"{VARIAS}.01500702"})
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico", "O estoque acabou.")
    envia_e_aprova(quem, compra, "estudo-tecnico")
    certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)
    envia_e_aprova(quem, compra, "pesquisa-de-precos")
    escrever(quem["saude"], compra, "termo_de_referencia", f"A despesa corre pela dotação {VARIAS}. A vigência é de 12 meses.")
    for x in DEPOIS:
        corrige_e_guarda(banco, site, quem, compra, "termo_de_referencia", None, x)
        guarda(site, compra, {"dotacao": "outra", "dotacao_mais": f"{VARIAS}.01500702"})
    envia_e_aprova(quem, compra, "termo-de-referencia")
    assert confere_as_fontes(banco, site, compra, "a requisição que nasce deste termo") == ["01500702"]


@pytest.mark.parametrize("tipo,chave", [("edital", "disputa"), ("minuta_do_contrato", "clausulas")])
def test_no_texto_do_edital_e_da_minuta(banco, quem, real, site, tipo, chave):  # noqa: F811
    """A verba guardada aqui devolve a compra à requisição, e por isso só a última escrita é guardada."""
    compra = na_requisicao(banco, quem, f"{VARIAS}.01500702")
    no_edital(quem, compra, corpo=f"A despesa corre pela dotação {VARIAS}.")
    for x in DEPOIS:
        corrige_e_guarda(banco, site, quem, compra, tipo, chave, x, "central", guardar=False)
    corrige_e_guarda(banco, site, quem, compra, tipo, chave, f" e {OUTRA}", "central")
    assert len(confere_as_fontes(banco, site, compra, "depois de guardar")) == 2
