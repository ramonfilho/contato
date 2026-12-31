"""O parecer que só pediu correções não volta ao jurídico depois do conserto (31/12/2026). O setor de compras confere as correções (Decreto 1.519/2025, artigo 23), o ordenador de despesas atesta
(Decreto 730/2018, artigos 3º, § 2º, 4º e 6º), e só depois vem a autorização de abrir a disputa. São três respostas, cada uma com o próprio clique."""
from __future__ import annotations

import base64

import pytest

from contato import etapas_da_compra
from tests.test_compra_em_andamento import andar, banco, certo, piloto, ponto, quem  # noqa: F401
from tests.test_requisicao_e_liberacoes import NUMEROS, PDF, ate_o_parecer, com_precos, liberar  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401


def _com_ressalva_corrigida(quem):  # noqa: F811
    compra = ate_o_parecer(quem)
    assert liberar(quem, compra, "juridico", "com_correcoes", motivo="Falta o índice que corrige o preço.", numero="12/2026", dia="2026-12-20")["feito"] is True
    assert ponto(quem["central"], compra)["falta"].endswith("voltaram para corrigir.")
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is True
    return compra


def momento(quem, compra):  # noqa: F811
    return ponto(quem["central"], compra)["momento"]


def ler(quem, compra):  # noqa: F811
    return certo("compra.ler", usuario_id=quem["central"], processo_id=compra)


def test_corrigida_a_ressalva_vem_a_conferencia_o_atestado_do_ordenador_e_so_entao_a_autorizacao(com_precos, site, quem):  # noqa: F811
    compra = _com_ressalva_corrigida(quem)
    assert momento(quem, compra) == "ressalvas"
    for por, resposta, mais in (("juridico", "favoravel", {"texto": "Sim."}), ("ordenador", "atestado", {"texto": "Fulano, secretário"}), ("autoridade", "autorizada", {})):
        assert liberar(quem, compra, por, resposta, **mais)["feito"] is False          # nenhuma passa na frente da conferência
    assert liberar(quem, compra, "ressalvas", "atendidas")["feito"] is True and momento(quem, compra) == "ordenador"
    assert liberar(quem, compra, "autoridade", "autorizada")["feito"] is False          # sem o atestado não há autorização
    pagina = site.pagina("saude", "/liberacoes", f"processo={compra}")
    assert "Atesto que foram seguidas as recomendações jurídicas dispostas no Parecer nº 12/2026" in pagina and "Decreto nº 730, de 2018" in pagina and "Copiar o atestado" in pagina and "Quem registra a resposta é o setor de compras" in pagina
    assert "Quem atesta é o ordenador de despesas da secretaria que pediu a compra" in pagina
    assert "quem assinou" in liberar(quem, compra, "ordenador", "atestado")["recusado"]
    assert liberar(quem, compra, "ordenador", "atestado", texto="Fulano de Tal, secretário da pasta", arquivo={"nome": "atestado.pdf", "base64": base64.b64encode(PDF).decode()})["feito"] is True
    assert momento(quem, compra) == "autoridade"
    lida = ler(quem, compra)
    sim = etapas_da_compra.da_ressalva(lida)
    texto = lida["papeis"][str(sim["ordenador"]["id"])]["texto"]
    assert texto.startswith("Processo: ") and "Referência/objeto: " in texto and texto.endswith("Assinado por Fulano de Tal, secretário da pasta.") and lida["papeis"][str(sim["ordenador"]["id"])]["arquivo"] == "atestado.pdf"
    assert sim["ressalvas"]["usuario_id"] == quem["central"] and sim["ressalvas"]["id"] < sim["ordenador"]["id"]
    assert liberar(quem, compra, "autoridade", "autorizada", numero="31/2026")["feito"] is True
    da_autoridade = etapas_da_compra.liberacoes(ler(quem, compra))["autoridade"]
    assert str(da_autoridade["id"]) not in ler(quem, compra)["papeis"]          # quem autoriza a disputa não atesta nada
    pagina = site.pagina("saude", "/liberacoes", f"processo={compra}")
    assert "Ver o atestado" in pagina and pagina.count("Registrada</span>") == 5
    assert certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos=NUMEROS)["situacao"]["momento"] == "pronto"


@pytest.mark.parametrize(("ate", "por", "nao"), [([], "ressalvas", "pendentes"), ([("ressalvas", "atendidas")], "ordenador", "nao_atestado")])
def test_a_conferencia_ou_o_ordenador_devolve_e_as_duas_sao_dadas_de_novo_sem_outro_parecer(com_precos, quem, ate, por, nao):  # noqa: F811
    compra = _com_ressalva_corrigida(quem)
    for quem_e, sim in ate:
        liberar(quem, compra, quem_e, sim)
    assert liberar(quem, compra, por, nao, motivo="Falta a cláusula do índice na minuta.")["feito"] is True
    s = ponto(quem["central"], compra)
    assert (s["etapa"], s["momento"], s["motivo"]) == ("edital", "corrigir", "Falta a cláusula do índice na minuta.") and etapas_da_compra.devolvida_por_quem_libera(ler(quem, compra))["por"] == por
    andar(quem["central"], compra, "edital", "enviou", "compras")
    assert momento(quem, compra) == "ressalvas" and etapas_da_compra.da_ressalva(ler(quem, compra)) == {}


def test_o_parecer_contrario_e_a_recusa_da_autoridade_continuam_pedindo_parecer_novo(com_precos, quem):  # noqa: F811
    contrario = ate_o_parecer(quem)
    liberar(quem, contrario, "juridico", "contrario", motivo="O objeto foi dividido para fugir do pregão.")
    andar(quem["central"], contrario, "edital", "enviou", "compras")
    assert momento(quem, contrario) == "juridico"
    # a autoridade devolve depois da ressalva: o edital muda por outro motivo, que o jurídico não leu
    recusada = _com_ressalva_corrigida(quem)
    liberar(quem, recusada, "ressalvas", "atendidas")
    liberar(quem, recusada, "ordenador", "atestado", texto="Fulano, secretário")
    liberar(quem, recusada, "autoridade", "nao_autorizada", motivo="Falta juntar a pesquisa.")
    andar(quem["central"], recusada, "edital", "enviou", "compras")
    assert momento(quem, recusada) == "juridico"


def test_sem_ressalva_nao_ha_conferencia_nem_atestado(com_precos, site, quem):  # noqa: F811
    compra = ate_o_parecer(quem)
    assert "O atestado do ordenador de despesas" not in site.pagina("central", "/liberacoes", f"processo={compra}")
    liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")
    assert momento(quem, compra) == "autoridade" and liberar(quem, compra, "ordenador", "atestado", texto="Fulano")["feito"] is False
    liberar(quem, compra, "autoridade", "autorizada")
    assert etapas_da_compra.da_ressalva(ler(quem, compra)) == {}


def test_so_o_setor_de_compras_registra(com_precos, quem):  # noqa: F811
    compra = _com_ressalva_corrigida(quem)
    for quem_e, resposta in (("ressalvas", "atendidas"), ("ordenador", "atestado")):
        assert "recusado" in certo("compra.andar", usuario_id=quem["saude"], processo_id=compra, etapa="aprovacoes", acao="aprovou", por=quem_e, liberacao={"resposta": resposta, "dia": "2026-12-20", "texto": "x"})
