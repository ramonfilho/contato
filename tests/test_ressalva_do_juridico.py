"""O parecer que só pediu correções não volta ao jurídico depois do conserto (31/12/2026). Decreto 730/2018, artigo 6º: quem autoriza atesta que as recomendações foram atendidas."""
from __future__ import annotations

from contato import etapas_da_compra
from tests.test_compra_em_andamento import andar, banco, certo, piloto, ponto, quem  # noqa: F401
from tests.test_requisicao_e_liberacoes import NUMEROS, ate_o_parecer, com_precos, liberar  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401


def _com_ressalva_corrigida(quem):  # noqa: F811
    compra = ate_o_parecer(quem)
    assert liberar(quem, compra, "juridico", "com_correcoes", motivo="Falta o índice que corrige o preço.", numero="12/2026", dia="2026-12-20")["feito"] is True
    assert ponto(quem["central"], compra)["falta"].endswith("voltaram para corrigir.")
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is True
    return compra


def test_corrigida_a_ressalva_a_compra_vai_direto_para_a_autorizacao_com_o_atestado(com_precos, site, quem):  # noqa: F811
    compra = _com_ressalva_corrigida(quem)
    assert ponto(quem["central"], compra)["momento"] == "autoridade"
    formulario = site.pagina("central", "/liberacoes", f"processo={compra}")
    assert "Registrar o parecer" not in formulario and "Atesto que foram seguidas as recomendações do parecer jurídico nº 12/2026, de 20/12/2026" in formulario
    assert liberar(quem, compra, "autoridade", "autorizada", numero="31/2026")["feito"] is True
    lida = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    sim = etapas_da_compra.liberacoes(lida)["autoridade"]
    assert lida["papeis"][str(sim["id"])]["texto"].startswith("Atesto que foram seguidas as recomendações") and "Decreto nº 730/2018" in lida["papeis"][str(sim["id"])]["texto"]
    assert "Ver o atestado" in site.pagina("saude", "/liberacoes", f"processo={compra}")
    assert certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos=NUMEROS)["situacao"]["momento"] == "pronto"


def test_o_parecer_contrario_e_a_recusa_da_autoridade_continuam_pedindo_parecer_novo(com_precos, quem):  # noqa: F811
    contrario = ate_o_parecer(quem)
    liberar(quem, contrario, "juridico", "contrario", motivo="O objeto foi dividido para fugir do pregão.")
    andar(quem["central"], contrario, "edital", "enviou", "compras")
    assert ponto(quem["central"], contrario)["momento"] == "juridico"
    # a autoridade devolve depois da ressalva: o edital muda por outro motivo, que o jurídico não leu
    recusada = _com_ressalva_corrigida(quem)
    liberar(quem, recusada, "autoridade", "nao_autorizada", motivo="Falta juntar a pesquisa.")
    andar(quem["central"], recusada, "edital", "enviou", "compras")
    assert ponto(quem["central"], recusada)["momento"] == "juridico"


def test_sem_ressalva_a_autorizacao_nao_leva_atestado(com_precos, quem):  # noqa: F811
    compra = ate_o_parecer(quem)
    liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")
    liberar(quem, compra, "autoridade", "autorizada")
    lida = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    assert str(etapas_da_compra.liberacoes(lida)["autoridade"]["id"]) not in lida["papeis"]
