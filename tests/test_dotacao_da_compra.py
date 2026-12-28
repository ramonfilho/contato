"""A dotação mora num lugar só (contato/dotacao_da_compra.py, 28/12/2026).

O caso é o da prova no ar: a CCOAF responde que não há dinheiro, a secretaria troca o código da dotação numa parte da requisição, e a tabela que se assina continuava com o velho."""
from __future__ import annotations

import subprocess

import pytest

from contato import acesso_do_piloto as acesso
from contato import complemento_do_pedido, documento_em_pdf, dotacao_da_compra, etapas_da_compra
from tests.test_compra_em_andamento import abrir, andar, banco, certo, chamar, piloto, quem  # noqa: F401
from tests.test_requisicao_e_liberacoes import ate_a_requisicao, com_precos, documento, escrever_o_edital, liberar  # noqa: F401

VELHA, NOVA, OUTRA_CASA = "1131.10.301.0016.2110.33903000", "1131.10.301.0016.2111.33903000", "1121.12.361.0014.2092.33903000"
SEM_DINHEIRO = {"motivo": "A dotação não tem saldo.", "numero": "12/2026"}


@pytest.fixture
def compra(com_precos, banco, quem):  # noqa: F811
    """A requisição pronta, com a dotação que a pessoa confirmou no Complete o pedido. A lei do orçamento diz o nome da nova."""
    nova = abrir(quem["saude"])
    for acao, nome in (("2110", "Atenção básica"), ("2111", "Consultas Especializadas")):
        banco.execute("INSERT INTO dotacao_do_orcamento VALUES (2026, %s, '1131', 'Fundo Municipal de Saúde', '10.301.0016', %s, %s, '33903000', '01600000', 1000)", (int(acao), acao, nome))
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        complemento_do_pedido._gravar(a, quem["saude"], nova, "dotacao", None, dotacao_da_compra._da_lei(a, VELHA), [], "A ação da lei do orçamento fala do mesmo assunto do pedido.", confirmado=True)
    return ate_a_requisicao(quem, termo=f"A despesa corre pela dotação {VELHA}. A vigência é de 12 meses.", compra=nova)


def envia_e_aprova(quem, compra, etapa="requisicao"):  # noqa: F811
    assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True
    assert andar(quem["central"], compra, etapa, "aprovou", "compras")["feito"] is True


def corrige(usuario, compra, chave, de, para, tipo="requisicao"):  # noqa: F811
    p = documento(usuario, compra, tipo)[1][chave]
    assert de in p["texto"]
    return certo("documento.corrigir_parte", usuario_id=usuario, processo_id=compra, tipo=tipo, ordem=p["ordem"], texto=p["texto"].replace(de, para), sobre=p["id"])


def no_papel(usuario, compra, tipo="requisicao"):  # noqa: F811
    """O texto do PDF, com as linhas juntas."""
    lido = {**documento(usuario, compra, tipo)[0], "compra": certo("compra.ler", usuario_id=usuario, processo_id=compra)}
    return " ".join(subprocess.run(["pdftotext", "-layout", "-", "-"], input=documento_em_pdf.pdf(lido, tipo), capture_output=True, check=True).stdout.decode().split())


@pytest.mark.parametrize("chave,a_outra", [("dinheiro", "previsao"), ("previsao", "dinheiro")])
def test_a_dotacao_trocada_numa_parte_muda_a_requisicao_inteira_a_tabela_e_o_papel(quem, compra, chave, a_outra):  # noqa: F811
    envia_e_aprova(quem, compra)
    assert liberar(quem, compra, "orcamento", "nao_ha_dinheiro", **SEM_DINHEIRO)["feito"] is True
    assert "recusado" not in corrige(quem["saude"], compra, chave, VELHA, NOVA)
    partes = documento(quem["saude"], compra)[1]
    for c in (chave, a_outra):
        assert NOVA in partes[c]["texto"] and VELHA not in partes[c]["texto"] and "Atenção básica" not in partes[c]["texto"], c
    assert "(Consultas Especializadas" in partes["dinheiro"]["texto"]
    tabela = next(q for q in partes["previsao"]["quadros"] if q["titulo"] == "Dotação orçamentária")
    assert tabela["linhas"][0][:2] == ["Fundo Municipal de Saúde", "2111 Consultas Especializadas"] and tabela["linhas"][0][3] == "01600000"
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["dotacao"]["codigo"] == NOVA
    papel = no_papel(quem["saude"], compra)
    assert NOVA in papel and VELHA not in papel and "2110" not in papel
    # a aprovação e a resposta de antes não valem para a dotação nova
    agora = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert etapas_da_compra.liberacoes(agora) == {} and etapas_da_compra.situar(agora)["momento"] == "corrigir"
    assert not chamar("compra.andar", usuario_id=quem["central"], processo_id=compra, etapa="requisicao", acao="aprovou", por="orcamento",
                      liberacao={"resposta": "ha_dinheiro", "dia": agora["processo"]["criado_em"][:10], "numero": "13/2026"}).get("feito")
    envia_e_aprova(quem, compra)
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="14/2026")["feito"] is True


def test_a_parte_que_ela_ja_tinha_corrigido_fica_como_ela_escreveu_e_recebe_a_dotacao_nova(quem, compra):  # noqa: F811
    corrige(quem["saude"], compra, "previsao", "Declaro, nos termos", "Observação da secretaria.\n\nDeclaro, nos termos")
    corrige(quem["saude"], compra, "dinheiro", VELHA, NOVA)
    dela = documento(quem["saude"], compra)[1]["previsao"]
    assert dela["por"] == "pessoa" and "Observação da secretaria." in dela["texto"] and NOVA in dela["texto"] and VELHA not in dela["texto"]
    assert dela["quadros"][0]["linhas"][0][1].startswith("2111")


@pytest.mark.parametrize("de,para,diz", [(VELHA, OUTRA_CASA, "outra secretaria"), (VELHA, f"{VELHA} e {NOVA}", "uma dotação só")])
def test_a_dotacao_que_nao_serve_e_recusada_e_nada_muda(quem, compra, de, para, diz):  # noqa: F811
    p = documento(quem["saude"], compra)[1]["dinheiro"]
    volta = chamar("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo="requisicao", ordem=p["ordem"], texto=p["texto"].replace(de, para), sobre=p["id"])
    assert diz in volta["recusado"] and documento(quem["saude"], compra)[1]["dinheiro"]["id"] == p["id"]
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["dotacao"]["codigo"] == VELHA


def test_o_termo_aprovado_com_a_dotacao_velha_volta_antes_do_edital(quem, compra):  # noqa: F811
    """O termo assinado com a verba antiga vai para o Anexo I como está. Ele não segue para a nova, e ninguém responde por ele que está certo assim."""
    corrige(quem["saude"], compra, "dinheiro", VELHA, NOVA)
    lida = documento(quem["saude"], compra)[0]
    assert [(d["chave"], d["aqui"], d["agora"]) for d in lida["o_termo_diz"]] == [("dotacao", VELHA, NOVA)]
    envia_e_aprova(quem, compra)
    liberar(quem, compra, "orcamento", "ha_dinheiro", numero="14/2026")
    escrever_o_edital(quem, compra)
    no_edital = documento(quem["central"], compra, "edital")[0]
    assert "dotação" in chamar("compra.andar", usuario_id=quem["central"], processo_id=compra, etapa="edital", acao="enviou", por="compras")["recusado"]
    assert "Devolva o termo" in chamar("documento.trocar_dado", usuario_id=quem["central"], processo_id=compra, tipo="edital", visto=no_edital["o_termo_visto"], escolhidas=[])["recusado"]
    assert certo("documento.devolver_o_termo", usuario_id=quem["central"], processo_id=compra)["feito"] is True
    chave = next(iter(documento(quem["saude"], compra, "termo_de_referencia")[1]))
    corrige(quem["saude"], compra, chave, VELHA, NOVA, "termo_de_referencia")
    envia_e_aprova(quem, compra, "termo-de-referencia")
    # a CCOAF já respondeu para a dotação nova, e a compra volta direto ao edital
    assert etapas_da_compra.situar(certo("compra.ler", usuario_id=quem["saude"], processo_id=compra))["etapa"] == "edital"


def test_a_dotacao_trocada_depois_do_sim_da_ccoaf_leva_a_requisicao_de_novo_a_ela(quem, compra):  # noqa: F811
    envia_e_aprova(quem, compra)
    liberar(quem, compra, "orcamento", "ha_dinheiro", numero="14/2026")
    escrever_o_edital(quem, compra, corpo=f"A despesa corre pela dotação {VELHA}.")
    corrige(quem["central"], compra, "clausulas", VELHA, NOVA, "minuta_do_contrato")
    assert certo("documento.devolver_o_termo", usuario_id=quem["central"], processo_id=compra)["feito"] is True
    chave = next(iter(documento(quem["saude"], compra, "termo_de_referencia")[1]))
    corrige(quem["saude"], compra, chave, VELHA, NOVA, "termo_de_referencia")
    envia_e_aprova(quem, compra, "termo-de-referencia")
    agora = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert etapas_da_compra.situar(agora)["etapa"] == "requisicao" and etapas_da_compra.liberacoes(agora) == {}
    papel = no_papel(quem["saude"], compra)
    assert NOVA in papel and VELHA not in papel


def test_sem_o_codigo_no_termo_o_edital_nao_troca_a_dotacao_que_a_ccoaf_confirmou(com_precos, banco, quem):  # noqa: F811
    nova = abrir(quem["saude"])
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        complemento_do_pedido._gravar(a, quem["saude"], nova, "dotacao", None, {"codigo": VELHA}, [], "Escrito por quem fez o pedido.", confirmado=True)
    ate_a_requisicao(quem, termo="A vigência é de 12 meses.", compra=nova)
    envia_e_aprova(quem, nova)
    liberar(quem, nova, "orcamento", "ha_dinheiro", numero="14/2026")
    escrever_o_edital(quem, nova, corpo=f"A despesa corre pela dotação {VELHA}.")
    p = documento(quem["central"], nova, "minuta_do_contrato")[1]["clausulas"]
    volta = chamar("documento.corrigir_parte", usuario_id=quem["central"], processo_id=nova, tipo="minuta_do_contrato", ordem=p["ordem"], texto=p["texto"].replace(VELHA, NOVA), sobre=p["id"])
    assert "a CCOAF confirmou o dinheiro para a dotação" in volta["recusado"]


@pytest.mark.parametrize("agora,antes,depois,novo", [
    (VELHA, f"é a {VELHA}.", f"é a {NOVA}.", NOVA), (VELHA, f"é a {VELHA}.", "sem o código", None), (VELHA, f"{VELHA} e outra vez {VELHA}", f"{NOVA} e outra vez {VELHA}", NOVA),
    (VELHA, f"é a {VELHA} {dotacao_da_compra.SEM_CONFIRMAR}", f"é a {VELHA}", VELHA), (VELHA, "nada", "nada mudou", None), ("", "[FALTA: a dotação orçamentária]", NOVA, NOVA)])
def test_qual_codigo_a_correcao_pos(agora, antes, depois, novo):
    assert dotacao_da_compra._codigo_novo(agora, antes, depois) == novo
