"""Os defeitos que o teste de ponta a ponta de 31/12/2026 achou no ar e que nenhum outro pacote consertava. Cada teste repete o que a pessoa fez quando o defeito apareceu."""
from __future__ import annotations

import re

from contato import publicacao_da_compra, tela_da_compra
from contato.compra_em_andamento import CAMPOS_DO_FIM, TAMANHO_DOS_CAMPOS
from tests.test_compra_em_andamento import abrir, andar, banco, certo, piloto, quem  # noqa: F401
from tests.test_requisicao_e_liberacoes import NUMEROS, ate_os_numeros, com_precos  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401


def test_o_historico_nao_mostra_o_campo_que_e_so_do_sistema(com_precos, site, quem):  # noqa: F811
    """A compra pronta para publicar mostrava a linha "ultima_parte_aprovada: 448"."""
    compra = ate_os_numeros(quem)
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos=NUMEROS)
    pagina = site.pagina("central", "/compra", f"processo={compra}")
    assert publicacao_da_compra.APROVADA not in pagina and f'Número do edital: {NUMEROS["numero_do_edital"]}' in pagina
    # e o campo que a pessoa preenche nunca some por falta de nome
    gravados = [{"etapa": "pronto", "campo": c, "valor": "2027-02-01", "usuario_id": quem["central"], "gravado_em": "2027-01-04T10:00:00-03:00"} for c in (*CAMPOS_DO_FIM, *TAMANHO_DOS_CAMPOS)]
    lida = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    ditos = [a["oque"] for a in tela_da_compra.acontecimentos({**lida, "campos_gravados": gravados})]
    assert len([d for d in ditos if d.endswith(": 01/02/2027") or d.endswith(": 2027-02-01")]) == len(gravados) and not [d for d in ditos if re.match(r"[a-z]+(_[a-z]+)+:", d)]
