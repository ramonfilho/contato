"""O nome do pregoeiro vem da última compra da mesma secretaria (31/12/2026): o Decreto 973/2023, artigo 11, I, pede a designação no processo, e não uma nova por compra."""
from __future__ import annotations

import re

from contato import publicacao_da_compra
from tests.test_compra_em_andamento import abrir, banco, certo, piloto, quem  # noqa: F401
from tests.test_requisicao_e_liberacoes import NUMEROS, ate_os_numeros, com_precos  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401


def _campo(site, compra):  # noqa: F811
    return re.search(r'name="pregoeiro"[^>]*? value="([^"]*)"', site.pagina("central", "/publicar", f"processo={compra}"))[1]


def test_o_pregoeiro_da_ultima_compra_da_secretaria_ja_vem_escrito(com_precos, site, quem):  # noqa: F811
    primeira = ate_os_numeros(quem)
    assert _campo(site, primeira) == ""                                    # sem compra de antes, ninguém inventa o nome
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=primeira, campos=NUMEROS)
    segunda = ate_os_numeros(quem)
    assert _campo(site, segunda) == NUMEROS["pregoeiro"]
    # vale o nome da mais nova, e ele só entra na compra quando a pessoa grava
    assert "pregoeiro" not in certo("compra.ler", usuario_id=quem["central"], processo_id=segunda)["campos"].get("pronto", {})
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=segunda, campos={**NUMEROS, "pregoeiro": "Outra Pessoa de Teste"})
    assert _campo(site, ate_os_numeros(quem)) == "Outra Pessoa de Teste"


def test_a_outra_secretaria_nao_recebe_o_nome(com_precos, banco, quem):  # noqa: F811
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=ate_os_numeros(quem), campos=NUMEROS)
    dela = {l["slug"]: l["id"] for l in banco.execute("SELECT id, slug FROM secretaria").fetchall()}
    outra = abrir(quem["central"], "obras")
    assert publicacao_da_compra.pregoeiro_de_antes(banco, outra, dela["obras"]) == ""
    assert publicacao_da_compra.pregoeiro_de_antes(banco, outra, dela["saude"]) == NUMEROS["pregoeiro"]
