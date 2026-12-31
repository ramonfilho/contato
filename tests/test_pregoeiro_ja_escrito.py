"""O nome do pregoeiro vem da última compra de quem licita (31/12/2026): o Decreto 973/2023, artigo 11, I, pede a designação no processo, e não uma nova por compra. A pessoa troca quando quiser."""
from __future__ import annotations

import re

from contato import acesso_do_piloto, publicacao_da_compra
from tests.test_compra_em_andamento import abrir, banco, certo, piloto, quem  # noqa: F401
from tests.test_requisicao_e_liberacoes import NUMEROS, ate_os_numeros, com_precos  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

DE_ONDE = "O nome veio da última compra. Troque se for outra pessoa."


def _campo(site, compra):  # noqa: F811
    pagina = site.pagina("central", "/publicar", f"processo={compra}")
    return re.search(r'name="pregoeiro"[^>]*? value="([^"]*)"', pagina)[1], DE_ONDE in pagina


def test_o_pregoeiro_da_ultima_compra_ja_vem_escrito_e_a_tela_diz_de_onde(com_precos, site, quem):  # noqa: F811
    primeira = ate_os_numeros(quem)
    assert _campo(site, primeira) == ("", False)                                    # sem compra de antes, ninguém inventa o nome
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=primeira, campos=NUMEROS)
    segunda = ate_os_numeros(quem)
    assert _campo(site, segunda) == (NUMEROS["pregoeiro"], True)
    # vale o nome da mais nova, e ele só entra na compra quando a pessoa grava
    assert "pregoeiro" not in certo("compra.ler", usuario_id=quem["central"], processo_id=segunda)["campos"].get("pronto", {})
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=segunda, campos={**NUMEROS, "pregoeiro": "Outra Pessoa de Teste"})
    assert not _campo(site, segunda)[1]                                             # o que a pessoa gravou é dela
    assert _campo(site, ate_os_numeros(quem)) == ("Outra Pessoa de Teste", True)


def test_a_busca_e_por_quem_licita_e_nao_por_quem_pede(com_precos, banco, quem):  # noqa: F811
    """A Saúde e Obras licitam as próprias compras (Decreto 973/2023, artigo 3º, II). As da Educação e as da Cultura são do mesmo setor de compras."""
    dela = {l["slug"]: l["id"] for l in banco.execute("SELECT id, slug FROM secretaria").fetchall()}
    assert {x for c in publicacao_da_compra.LICITAM_AS_PROPRIAS for x in c} <= set(dela)

    def gravou(secretaria, nome):
        compra = abrir(quem["central"], secretaria)
        with acesso_do_piloto.acao_do_usuario(banco, quem["central"]) as a:
            a.execute("INSERT INTO campo_da_compra (processo_id, etapa, campo, valor, usuario_id, gravado_em) VALUES (%s, 'pronto', 'pregoeiro', %s, %s, '2026-12-31T10:00:00-03:00')", (compra, nome, quem["central"]))
    antes = lambda secretaria: publicacao_da_compra.pregoeiro_de_antes(banco, 0, secretaria)  # noqa: E731
    gravou("educacao", "Pregoeira do setor de compras")
    assert (antes("cultura"), antes("educacao"), antes("saude"), antes("obras")) == ("Pregoeira do setor de compras", "Pregoeira do setor de compras", "", "")
    gravou("saude", "Pregoeira da Saúde")
    assert (antes("cultura"), antes("saude"), antes("obras")) == ("Pregoeira do setor de compras", "Pregoeira da Saúde", "")
