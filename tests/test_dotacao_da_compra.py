"""A dotação mora num lugar só (contato/dotacao_da_compra.py, 28/12/2026).

O caso é o da prova no ar: a CCOAF responde que não há dinheiro, a secretaria troca o código da dotação numa parte da requisição, e a tabela que se assina continuava com o velho."""
from __future__ import annotations

import datetime as dt
import json

import pypdfium2 as pdfium
import pytest

from contato import acesso_do_piloto as acesso
from contato import codigo_da_dotacao, complemento_do_pedido, db, documento_em_pdf, dotacao_da_compra, etapas_da_compra, orcamento_da_prefeitura, previsao_de_recursos, processo_da_compra
from tests.test_compra_em_andamento import abrir, andar, banco, certo, chamar, piloto, quem  # noqa: F401
from tests.test_requisicao_e_liberacoes import ate_a_requisicao, com_precos, documento, escrever_o_edital, liberar  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

VELHA, NOVA, OUTRA_CASA = "1131.10.301.0016.2110.33903000", "1131.10.301.0016.2111.33903000", "1121.12.361.0014.2092.33903000"
# o mesmo código como cada pessoa o escreve, com 2110 na velha e 2111 na nova
ESCRITAS = ("1131.10.301.0016.{}.33903000", "1131 10 301 0016 {} 33903000", "1131-10-301-0016-{}-33903000", "1131.10.301.0016.{} - 33903000 - Fonte 1500", "1131.10.301.0016.{}",
            "1131.10.301.0016.{}.3.3.90.30.01600000", "1131.{}.33903000.1500")
# como os documentos publicados de Contagem também escrevem, com palavra, traço ou número que o leitor não junta ao código: (a velha, o que a pessoa troca, pelo quê)
NAO_LIDAS = {
    "a natureza depois de Codigo": ("1131.10.301.0016.2110 Codigo 33.90.30.00 Fonte: 01500000", "33.90.30.00", "44.90.52.00"),
    "a fonte depois de Codigo": ("1131.10.301.0016.2110 Codigo 33.90.30.00 Fonte: 01500000", "01500000", "01600000"),
    "a fonte depois do subelemento": ("1131.10.301.0016.2110.339030-01 Fonte: 01500000", "01500000", "01600000"),
    "a ação por extenso": ("1131.10.301.0016 Projeto Atividade 2110 Elemento 33903000 Fonte 01500000", "2110", "2111"),
    "a fonte depois da reduzida": ("1131.10.301.0016.2110.33903000; reduzida: 1059; fonte: 01500000", "01500000", "01600000"),
    "a natureza depois do nome": ("1131.10.301.0016.2110 - Atenção básica - 3.3.90.30.00 - Fonte 1500", "3.3.90.30.00", "4.4.90.52.00"),
    "a ação antes do nome": ("1131.10.301.0016.2110 - Atenção básica - 3.3.90.30.00 - Fonte 1500", "2110", "2111"),
    "a ação sem os zeros do programa": ("1131 10 301 16 2110 33903000", "2110", "2111"),
    "a ação sem os zeros, com hífen": ("1131-10-301-16-2110-33903000", "2110", "2111"),
    "a fonte entre parênteses": ("1131.10.301.0016.2110.33903000 (F. 1500)", "1500", "1600"),
    "a ficha": ("1131.10.301.0016.2110.33903000 ficha 245", "245", "300"),
}
SEM_DINHEIRO = {"motivo": "A dotação não tem saldo.", "numero": "12/2026"}


def confirma(a, usuario, compra, dotacao, por_que="Escrito por quem fez o pedido."):
    """A dotação e o dia da compra que a pessoa confirmou no Complete o pedido. Sem o dia, a requisição não sai em PDF."""
    complemento_do_pedido._gravar(a, usuario, compra, "motivo", None, {"motivo": "A unidade nova precisa.", "data": "2027-03-15", "prioridade": "alta", "vinculo": ""}, [], "Escrito por quem fez o pedido.", confirmado=True)
    complemento_do_pedido._gravar(a, usuario, compra, "dotacao", None, dotacao, [], por_que, confirmado=True)


@pytest.fixture
def compra(com_precos, banco, quem):  # noqa: F811
    """A requisição pronta, com a dotação que a pessoa confirmou no Complete o pedido. A lei do orçamento diz o nome da nova."""
    nova = abrir(quem["saude"])
    with db.escrever(banco):
        for acao, nome in (("2110", "Atenção básica"), ("2111", "Consultas Especializadas")):
            banco.execute("INSERT INTO dotacao_do_orcamento VALUES (2026, %s, '1131', 'Fundo Municipal de Saúde', '10.301.0016', %s, %s, '33903000', '01600000', 1000)", (int(acao), acao, nome))
    na_lei = dotacao_da_compra.da_lei(banco, VELHA)
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        confirma(a, quem["saude"], nova, na_lei[VELHA], "A ação da lei do orçamento fala do mesmo assunto do pedido.")
    return ate_a_requisicao(quem, termo=f"A despesa corre pela dotação {VELHA}. A vigência é de 12 meses.", compra=nova)


def envia_e_aprova(quem, compra, etapa="requisicao"):  # noqa: F811
    assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True
    assert andar(quem["central"], compra, etapa, "aprovou", "compras")["feito"] is True


def corrige(usuario, compra, chave, de, para, tipo="requisicao"):  # noqa: F811
    p = documento(usuario, compra, tipo)[1][chave]
    assert de in p["texto"]
    volta = certo("documento.corrigir_parte", usuario_id=usuario, processo_id=compra, tipo=tipo, ordem=p["ordem"], texto=p["texto"].replace(de, para), sobre=p["id"])
    assert "recusado" not in volta and volta["gravada"] is True, volta
    return volta


def texto_do_pdf(dados: bytes) -> str:
    """O texto do PDF numa linha só."""
    return " ".join(" ".join(p.get_textpage().get_text_range() for p in pdfium.PdfDocument(dados)).split())


def no_papel(usuario, compra, tipo="requisicao"):  # noqa: F811
    lido = {**documento(usuario, compra, tipo)[0], "compra": certo("compra.ler", usuario_id=usuario, processo_id=compra)}
    return texto_do_pdf(documento_em_pdf.pdf(lido, tipo))


@pytest.mark.parametrize("chave,a_outra", [("dinheiro", "previsao"), ("previsao", "dinheiro")])
def test_a_dotacao_trocada_numa_parte_muda_a_requisicao_inteira_a_tabela_e_o_papel(quem, compra, chave, a_outra):  # noqa: F811
    envia_e_aprova(quem, compra)
    assert liberar(quem, compra, "orcamento", "nao_ha_dinheiro", **SEM_DINHEIRO)["feito"] is True
    corrige(quem["saude"], compra, chave, VELHA, NOVA)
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
    assert diz in volta["resultado"]["recusado"] and documento(quem["saude"], compra)[1]["dinheiro"]["id"] == p["id"]
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["dotacao"]["codigo"] == VELHA


def test_o_termo_aprovado_com_a_dotacao_velha_volta_antes_do_edital(quem, compra):  # noqa: F811
    """O termo assinado com a verba antiga vai para o Anexo I como está. Ele não segue para a nova, e ninguém responde por ele que está certo assim."""
    corrige(quem["saude"], compra, "dinheiro", VELHA, NOVA)
    lida = documento(quem["saude"], compra)[0]["documento"]
    assert [(d["chave"], d["aqui"], d["agora"]) for d in lida["o_termo_diz"]] == [("dotacao", VELHA, NOVA)]
    envia_e_aprova(quem, compra)
    liberar(quem, compra, "orcamento", "ha_dinheiro", numero="14/2026")
    escrever_o_edital(quem, compra)
    do_edital = documento(quem["central"], compra, "edital")[0]["documento"]
    assert "dotação" in chamar("compra.andar", usuario_id=quem["central"], processo_id=compra, etapa="edital", acao="enviou", por="compras")["resultado"]["recusado"]
    assert "Devolva o termo" in chamar("documento.trocar_dado", usuario_id=quem["central"], processo_id=compra, tipo="edital", visto=do_edital["o_termo_visto"], escolhidas=[])["resultado"]["recusado"]
    assert certo("documento.devolver_o_termo", usuario_id=quem["central"], processo_id=compra)["feito"] is True
    chave = next(iter(documento(quem["saude"], compra, "termo_de_referencia")[1]))
    corrige(quem["saude"], compra, chave, VELHA, NOVA, "termo_de_referencia")
    envia_e_aprova(quem, compra, "termo-de-referencia")
    # a CCOAF já respondeu para a dotação nova, e a compra volta direto ao edital
    assert etapas_da_compra.situar(certo("compra.ler", usuario_id=quem["saude"], processo_id=compra))["etapa"] == "edital"


def no_edital(quem, compra):  # noqa: F811
    """A CCOAF disse que há dinheiro, e o edital e a minuta estão escritos com a dotação que ela confirmou."""
    envia_e_aprova(quem, compra)
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="14/2026")["feito"] is True
    escrever_o_edital(quem, compra, corpo=f"A despesa corre pela dotação {VELHA}.")


def confere_a_volta(quem, compra):  # noqa: F811
    """A compra está na requisição, com o motivo na tela, a resposta de antes não vale, e todo papel que ainda muda diz a dotação nova."""
    agora = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    ponto = etapas_da_compra.situar(agora)
    assert (ponto["etapa"], ponto["momento"], ponto["vez"]) == ("requisicao", "corrigir", "secretaria") and etapas_da_compra.liberacoes(agora) == {}
    assert VELHA in ponto["motivo"] and NOVA in ponto["motivo"] and "CCOAF" in ponto["motivo"]
    papel = no_papel(quem["saude"], compra)
    assert NOVA in papel and VELHA not in papel and "2110" not in papel
    for tipo, chave in (("edital", "disputa"), ("minuta_do_contrato", "clausulas")):
        assert NOVA in documento(quem["central"], compra, tipo)[1][chave]["texto"], tipo
        assert VELHA not in no_papel(quem["central"], compra, tipo), tipo


def test_a_dotacao_trocada_depois_do_sim_da_ccoaf_volta_a_requisicao_com_o_motivo(quem, compra):  # noqa: F811
    no_edital(quem, compra)
    volta = corrige(quem["central"], compra, "clausulas", VELHA, NOVA, "minuta_do_contrato")
    assert volta["gravada"] is True and NOVA in volta["voltou"]
    confere_a_volta(quem, compra)
    # ninguém registra a resposta da CCOAF antes de a requisição nova ser enviada e aprovada, e o edital só anda depois dela
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="15/2026")["feito"] is False
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is False
    # o termo aprovado diz a velha, e volta à secretaria a partir da requisição
    assert [d["agora"] for d in documento(quem["saude"], compra)[0]["documento"]["o_termo_diz"]] == [NOVA]
    assert certo("documento.devolver_o_termo", usuario_id=quem["saude"], processo_id=compra)["feito"] is True
    corrige(quem["saude"], compra, next(iter(documento(quem["saude"], compra, "termo_de_referencia")[1])), VELHA, NOVA, "termo_de_referencia")
    envia_e_aprova(quem, compra, "termo-de-referencia")
    envia_e_aprova(quem, compra)
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="15/2026")["feito"] is True
    agora = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert etapas_da_compra.situar(agora)["etapa"] == "edital" and etapas_da_compra.liberacoes(agora)["orcamento"]["numero"] == "15/2026"
    assert "diz de outro jeito" not in str(chamar("compra.andar", usuario_id=quem["central"], processo_id=compra, etapa="edital", acao="enviou", por="compras"))


def test_sem_o_codigo_no_termo_a_compra_tambem_volta_a_requisicao(com_precos, banco, quem):  # noqa: F811
    nova = abrir(quem["saude"])
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        confirma(a, quem["saude"], nova, {"codigo": VELHA})
    ate_a_requisicao(quem, termo="A vigência é de 12 meses.", compra=nova)
    corrige(quem["saude"], nova, "previsao", "Declaro, nos termos", "Observação da secretaria.\n\nDeclaro, nos termos")      # a parte escrita pela secretaria muda também quando quem troca é outra pessoa
    no_edital(quem, nova)
    corrige(quem["central"], nova, "disputa", VELHA, NOVA, "edital")
    confere_a_volta(quem, nova)
    assert "Observação da secretaria." in documento(quem["saude"], nova)[1]["previsao"]["texto"]
    envia_e_aprova(quem, nova)
    assert liberar(quem, nova, "orcamento", "ha_dinheiro", numero="15/2026")["feito"] is True


def test_a_dotacao_trocada_no_termo_que_voltou_do_edital_tambem_derruba_o_sim(banco, quem, compra):  # noqa: F811
    """O termo voltou do edital por outro motivo, e a secretaria trocou também a dotação. Aprovado, a compra para na requisição, com o motivo."""
    no_edital(quem, compra)
    with acesso.acao_do_usuario(banco, quem["central"]) as a:
        processo_da_compra._mover_em(a, quem["central"], compra, "devolucao", "termo-de-referencia", "O prazo mudou.")
    assert corrige(quem["saude"], compra, next(iter(documento(quem["saude"], compra, "termo_de_referencia")[1])), VELHA, NOVA, "termo_de_referencia")["voltou"] == ""
    envia_e_aprova(quem, compra, "termo-de-referencia")
    confere_a_volta(quem, compra)


def test_a_mesma_dotacao_e_o_registro_de_precos_nao_levam_a_compra_de_volta(com_precos, banco, quem):  # noqa: F811
    """No registro de preços a dotação só sai no contrato. O código escrito na minuta não é o da compra."""
    nova = abrir(quem["saude"])
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        confirma(a, quem["saude"], nova, {"registro_de_precos": True})
    ate_a_requisicao(quem, termo="A vigência é de 12 meses.", compra=nova)
    no_edital(quem, nova)
    assert corrige(quem["central"], nova, "clausulas", VELHA, NOVA, "minuta_do_contrato")["voltou"] == ""
    assert etapas_da_compra.situar(certo("compra.ler", usuario_id=quem["saude"], processo_id=nova))["etapa"] == "edital"


def test_a_tela_avisa_antes_e_mostra_o_motivo_depois(quem, compra, site):  # noqa: F811
    """O setor de compras lê o aviso na caixa de corrigir, troca o código, e as duas páginas da compra dizem por que ela voltou."""
    no_edital(quem, compra)
    p = documento(quem["central"], compra, "minuta_do_contrato")[1]
    antes = site.pagina("central", "/documento", f"processo={compra}&tipo=minuta_do_contrato&corrigir={p['clausulas']['ordem']}")
    assert antes.count("Se você trocar o código, a compra volta para a requisição") == 1, "só a parte que diz a dotação leva o aviso"
    r = site.abre("central", "/documento", campos={"processo": str(compra), "tipo": "minuta_do_contrato", "de": "compra", "acao": "corrigir", "ordem": str(p["clausulas"]["ordem"]), "sobre": str(p["clausulas"]["id"]),
                                                   "texto_da_parte": p["clausulas"]["texto"].replace(VELHA, NOVA)})
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith(f"/compra?processo={compra}&feito=dotacao_mudou")
    depois = {quem_le: site.pagina(quem_le, "/compra", f"processo={compra}&feito=dotacao_mudou") for quem_le in ("central", "saude")}
    assert "A dotação mudou, e a compra voltou para a requisição." in depois["central"] and "A compra está com a secretaria." in depois["central"]
    for pagina in depois.values():
        assert f"Motivo: A dotação mudou de {VELHA} para {NOVA} depois de a CCOAF responder que há dinheiro" in pagina
    assert "Corrigir e enviar" in depois["saude"]
    assert f"A dotação mudou de {VELHA} para {NOVA}" in site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao")
    assert "14/2026" not in site.pagina("central", "/liberacoes", f"processo={compra}"), "a resposta de antes não aparece como a que vale"


def test_o_que_o_redator_grava_depois_da_troca_sai_com_a_dotacao_nova(quem, compra):  # noqa: F811
    """O edital ainda está sendo escrito quando a dotação muda na minuta. A parte que chega depois traz o código que o redator leu no começo."""
    no_edital(quem, compra)
    central, p = quem["central"], documento(quem["central"], compra, "edital")
    assert certo("documento.escrever_parte_de_novo", usuario_id=central, processo_id=compra, tipo="edital", ordem=2, sobre=p[1]["disputa"]["id"]).get("recusado") is None
    corrige(central, compra, "clausulas", VELHA, NOVA, "minuta_do_contrato")
    certo("documento.gravar_parte", usuario_id=central, documento_id=p[0]["documento"]["id"], ordem=2, estado="escrevendo")
    certo("documento.gravar_parte", usuario_id=central, documento_id=p[0]["documento"]["id"], ordem=2, estado="pronta", texto=f"A despesa corre pela dotação {VELHA}.")
    assert documento(central, compra, "edital")[1]["disputa"]["texto"] == f"A despesa corre pela dotação {NOVA}."


def test_o_termo_que_voltou_e_foi_aprovado_ainda_com_a_velha_nao_segue(quem, compra, monkeypatch):  # noqa: F811
    """A secretaria enviou o termo de novo sem trocar o código. A hora da aprovação nova vem depois da troca, e mesmo assim o edital não anda com a verba de antes."""
    no_edital(quem, compra)
    corrige(quem["central"], compra, "clausulas", VELHA, NOVA, "minuta_do_contrato")
    certo("documento.devolver_o_termo", usuario_id=quem["saude"], processo_id=compra)
    depois = (dt.datetime.fromisoformat(db.agora_iso()) + dt.timedelta(minutes=5)).isoformat()
    monkeypatch.setattr(db, "agora_iso", lambda: depois)
    envia_e_aprova(quem, compra, "termo-de-referencia")
    envia_e_aprova(quem, compra)
    liberar(quem, compra, "orcamento", "ha_dinheiro", numero="15/2026")
    assert "dotação" in chamar("compra.andar", usuario_id=quem["central"], processo_id=compra, etapa="edital", acao="enviou", por="compras")["resultado"]["recusado"]


@pytest.mark.parametrize("agora,antes,depois,novo", [
    (VELHA, f"é a {VELHA}.", f"é a {NOVA}.", NOVA), (VELHA, f"é a {VELHA}.", "sem o código", None), (VELHA, f"{VELHA} e outra vez {VELHA}", f"{NOVA} e outra vez {VELHA}", NOVA),
    (VELHA, f"é a {VELHA} {dotacao_da_compra.SEM_CONFIRMAR}", f"é a {VELHA}", VELHA), (VELHA, "nada", "nada mudou", None), ("", "[FALTA: a dotação orçamentária]", NOVA, NOVA),
    (NOVA, f"é a {VELHA}.", f"é a {NOVA}.", NOVA)])
def test_qual_codigo_a_correcao_pos(agora, antes, depois, novo):
    assert dotacao_da_compra._codigo_novo(agora, antes, depois) == novo


def com_a_dotacao(banco, quem, codigo, termo="A vigência é de 12 meses."):  # noqa: F811
    nova = abrir(quem["saude"])
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        confirma(a, quem["saude"], nova, {"codigo": codigo})
    return ate_a_requisicao(quem, termo=termo, compra=nova)


@pytest.mark.parametrize("chave", ["dinheiro", "previsao"])
@pytest.mark.parametrize("de,para", [(e, e) for e in ESCRITAS] + [(ESCRITAS[0], e) for e in ESCRITAS[1:]] + [(e, ESCRITAS[0]) for e in ESCRITAS[1:]])
def test_o_codigo_em_qualquer_escrita_muda_a_requisicao_inteira(com_precos, banco, quem, de, para, chave):  # noqa: F811
    """Só o código todo ligado por pontos era reconhecido, e o papel saía com duas verbas (conferência de 31/12/2026)."""
    velha, nova = de.format(2110), para.format(2111)
    compra = com_a_dotacao(banco, quem, velha)
    envia_e_aprova(quem, compra)
    liberar(quem, compra, "orcamento", "nao_ha_dinheiro", **SEM_DINHEIRO)
    corrige(quem["saude"], compra, chave, velha, nova)
    partes, papel = documento(quem["saude"], compra)[1], no_papel(quem["saude"], compra)
    assert papel.count(nova) == 2 and "2110" not in papel
    tabela = next(q for q in partes["previsao"]["quadros"] if q["titulo"] == "Dotação orçamentária")
    assert tabela["linhas"][0][:2] == ["1131", "2111"]
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["dotacao"]["codigo"] == nova


@pytest.mark.parametrize("para", ESCRITAS[1:])
def test_a_troca_em_qualquer_escrita_depois_do_sim_volta_a_requisicao(quem, compra, para):  # noqa: F811
    no_edital(quem, compra)
    corrige(quem["central"], compra, "clausulas", VELHA, para.format(2111), "minuta_do_contrato")
    agora = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert etapas_da_compra.situar(agora)["etapa"] == "requisicao" and etapas_da_compra.liberacoes(agora) == {}
    assert "2110" not in no_papel(quem["saude"], compra) and "2110" not in no_papel(quem["central"], compra, "edital")
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is False


def test_escrever_a_mesma_dotacao_de_outro_jeito_nao_derruba_o_sim(quem, compra):  # noqa: F811
    no_edital(quem, compra)
    assert corrige(quem["central"], compra, "clausulas", VELHA, ESCRITAS[1].format(2110), "minuta_do_contrato")["voltou"] == ""
    agora = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert etapas_da_compra.situar(agora)["etapa"] == "edital" and "orcamento" in etapas_da_compra.liberacoes(agora)


@pytest.mark.parametrize("no_termo", ESCRITAS)
def test_o_termo_que_diz_a_velha_em_outra_escrita_tambem_segura_o_edital(com_precos, banco, quem, no_termo):  # noqa: F811
    compra = com_a_dotacao(banco, quem, VELHA, termo=f"A despesa corre pela dotação {no_termo.format(2110)}. A vigência é de 12 meses.")
    corrige(quem["saude"], compra, "dinheiro", VELHA, NOVA)
    [diz_outra] = documento(quem["saude"], compra)[0]["documento"]["o_termo_diz"]
    assert (diz_outra["chave"], diz_outra["agora"]) == ("dotacao", NOVA) and codigo_da_dotacao.mesma(diz_outra["aqui"], VELHA)


@pytest.mark.parametrize("escrito,serve", [
    *((e.format(2110), True) for e in ESCRITAS), ("1131.10.301", True), ("1131103010016211033903000", True), ("1131.10.301.0016.2110.33903000 (material de consumo)", True),
    ("1131 dotação da saúde", False), (f"{VELHA} e {NOVA}", False), ("1131.33903000", False),
    *((x, False) for x in dict.fromkeys(e for e, _, _ in NAO_LIDAS.values())), ("1131.10.301.0016.2110 - 33903001 - FONTES: 31500000", True), ("1131-10-301", False), (f"{VELHA} {'de consumo ' * 6}1500", False)])
def test_o_complete_o_pedido_so_aceita_o_codigo_que_o_sistema_le(escrito, serve):
    if serve:
        assert complemento_do_pedido._codigo_conferido(escrito, "saude") == escrito
        return
    with pytest.raises(complemento_do_pedido.ComplementoInvalido, match="uma dotação só" if " e " in escrito else "não reconheceu.*Escreva a dotação só com números e pontos"):
        complemento_do_pedido._codigo_conferido(escrito, "saude")


@pytest.mark.parametrize("texto", ["dia 01.10.2026 a 31.12.2026", "CNPJ 12.345.678/0001-90", "R$ 1.131.103,00", "telefone 3391 10 301", "processo 1131.123456/2026-10", "2069", "1.131 unidades em 10.301 metros",
                                   "Medidas: 1200 10 150 mm.", "Protocolo 1131.10.301/2026.", "Lote 1131-20-120."])
def test_o_que_nao_e_dotacao_nao_e_lido_como_uma(texto):
    assert codigo_da_dotacao.codigos(texto) == []


@pytest.mark.parametrize("a,b,iguais,mesma", [
    (VELHA, ESCRITAS[1].format(2110), True, True), (VELHA, "1131.10.301.0016.2110.339030", True, True), (VELHA, ESCRITAS[4].format(2110), False, True), (VELHA, NOVA, False, False),
    (f"{VELHA} - Fonte 1500", f"{VELHA}.01500000", True, True), (f"{VELHA} - Fonte 1500", f"{VELHA} - Fonte 1600", False, False), (f"{VELHA} - Fonte 1500", f"{VELHA} - Fonte 150", False, False), ("1131.10.301", VELHA, False, True), ("", VELHA, False, False)])
def test_quando_dois_codigos_dizem_a_mesma_dotacao(a, b, iguais, mesma):
    assert (codigo_da_dotacao.iguais(a, b), codigo_da_dotacao.mesma(a, b)) == (codigo_da_dotacao.iguais(b, a), codigo_da_dotacao.mesma(b, a)) == (iguais, mesma)


def test_a_tabela_deixa_em_branco_o_pedaco_que_a_pessoa_nao_escreveu():
    assert previsao_de_recursos.quadro_da_dotacao({"codigo": "1131.10.301.0016.2110"})[0]["linhas"] == [["1131", "2110", "", ""]]
    assert previsao_de_recursos.quadro_da_dotacao({"codigo": "1131.10.301"}) == []


def recusa(usuario, compra, chave, texto, tipo="requisicao"):  # noqa: F811
    """A correção é recusada com a frase que diz o que escrever, e a parte fica como estava."""
    p = documento(usuario, compra, tipo)[1][chave]
    volta = chamar("documento.corrigir_parte", usuario_id=usuario, processo_id=compra, tipo=tipo, ordem=p["ordem"], texto=texto(p["texto"]), sobre=p["id"])
    assert "Escreva a dotação só com números e pontos" in volta["resultado"].get("recusado", ""), volta
    assert documento(usuario, compra, tipo)[1][chave]["id"] == p["id"]


@pytest.mark.parametrize("chave", ["dinheiro", "previsao"])
@pytest.mark.parametrize("nome", NAO_LIDAS)
def test_o_pedaco_que_o_sistema_nao_le_nunca_troca_calado(quem, compra, nome, chave):  # noqa: F811
    """O sistema lia o começo do código e ignorava o resto. A página dizia que corrigiu, e o papel saía com duas verbas (segunda conferência de 31/12/2026)."""
    velha, de, para = NAO_LIDAS[nome]
    recusa(quem["saude"], compra, chave, lambda t: t.replace(VELHA, velha.replace(de, para)))
    papel = no_papel(quem["saude"], compra)
    assert papel.count(VELHA) == 2 and velha.replace(de, para) not in papel
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["dotacao"]["codigo"] == VELHA


@pytest.mark.parametrize("nome", NAO_LIDAS)
def test_a_compra_gravada_antes_com_essa_escrita_tambem_nao_sai_com_duas_verbas(com_precos, banco, quem, nome):  # noqa: F811
    """O pedido confirmado antes desta regra guarda o texto inteiro. Trocar um pedaço dele é recusado, e o código escrito só com números e pontos conserta os dois lugares."""
    velha, de, para = NAO_LIDAS[nome]
    compra = com_a_dotacao(banco, quem, velha)
    recusa(quem["saude"], compra, "previsao", lambda t: t.replace(velha, velha.replace(de, para)))
    corrige(quem["saude"], compra, "previsao", velha, f"{NOVA}.01600000")
    papel = no_papel(quem["saude"], compra)
    assert papel.count(f"{NOVA}.01600000") == 2 and "2110" not in papel and "1500" not in papel


@pytest.mark.parametrize("nome", NAO_LIDAS)
def test_depois_do_sim_o_pedaco_que_nao_se_le_e_recusado_na_minuta(quem, compra, nome):  # noqa: F811
    """A troca passava calada, e o edital seguia ao parecer com o sim que a CCOAF deu para a verba velha."""
    no_edital(quem, compra)
    velha, de, para = NAO_LIDAS[nome]
    recusa(quem["central"], compra, "clausulas", lambda t: t.replace(VELHA, velha.replace(de, para)), "minuta_do_contrato")
    assert no_papel(quem["central"], compra, "minuta_do_contrato").count(VELHA) == 1


@pytest.mark.parametrize("depois", [
    f"Dotação: {VELHA}.\nFonte: 1600", "Dotação: 1131.10.301.0016.2110\nNatureza: 44905200\nFonte: 1600", f"Dotação: {VELHA}, 44905200.", f"Dotação: 44905200 - {VELHA}.", "Dotação: 1131-10-301.",
    f"Dotação: {VELHA}.\nE também a 1131 10 301 16 2111 33903000."])
def test_o_numero_solto_perto_da_dotacao_e_recusado(depois):
    antes = f"Dotação: {VELHA}."
    with pytest.raises(dotacao_da_compra.DotacaoInvalida, match="não reconheceu"):
        dotacao_da_compra._conferir_o_que_sobra(VELHA, antes, depois, dotacao_da_compra._codigo_novo(VELHA, antes, depois))


@pytest.mark.parametrize("depois", [
    "5.1. A despesa corre pela dotação {}, do exercício financeiro de 2027, no valor de R$ 10.000,00, por 12 (doze) meses.", "A dotação é a {}, conforme o art. 18 da Lei 14.133/2021 e o processo 1131.123456/2026-10.",
    "A despesa corre pela dotação {}. Medidas: 1200 10 150 mm.", "A despesa corre pela dotação {}. Protocolo 1131.10.301/2026.", "A despesa corre pela dotação {}.\nLote 1131-20-120, com 300 unidades."])
@pytest.mark.parametrize("codigo", [VELHA, NOVA])
def test_o_numero_que_nao_e_da_dotacao_passa(codigo, depois):
    antes, depois = f"A despesa corre pela dotação {VELHA}.", depois.format(codigo)
    dotacao_da_compra._conferir_o_que_sobra(VELHA, antes, depois, dotacao_da_compra._codigo_novo(VELHA, antes, depois))


@pytest.mark.parametrize("numero", ["339015", "44905200", "33903A", "150000", "12F150"])
@pytest.mark.parametrize("objeto", ["1500 cadeiras de banho", "fonte 1200 W", "33903000", "Fonte: 1500 volts", "código 350539 do catálogo"])
def test_o_numero_do_pedido_e_o_nome_da_compra_nao_seguram_a_troca(numero, objeto):
    """O número do pedido tem seis letras ou algarismos do acaso, e PED-2026-339015 tem cara de natureza da despesa."""
    compra = {"processo": {"titulo": f"Pedido de {objeto}", "secretaria": "Saúde", "referencia": f"PED-2026-{numero}"}, "precos": {"total": 339030.0}}
    antes, _ = previsao_de_recursos.montar(compra, [], {"codigo": VELHA}, "Maria")
    for novo in (NOVA, f"{NOVA} - Fonte 1500", "1131 10 301 0016 2111 33903000"):
        depois = antes.replace(VELHA, novo)
        dotacao_da_compra._conferir_o_que_sobra(VELHA, antes, depois, dotacao_da_compra._codigo_novo(VELHA, antes, depois))
    depois = antes.replace(VELHA, f"{VELHA} (F. 1600)")
    with pytest.raises(dotacao_da_compra.DotacaoInvalida):
        dotacao_da_compra._conferir_o_que_sobra(VELHA, antes, depois, dotacao_da_compra._codigo_novo(VELHA, antes, depois))


def test_o_numero_no_nome_da_acao_nao_segura_a_troca():
    nome = " (Manutenção do SAMU 192, material de consumo)"
    dotacao_da_compra._conferir_o_que_sobra(VELHA, f"{VELHA}{nome}", f"{NOVA}{nome}", NOVA, {nome})


def test_todo_codigo_da_lei_do_orcamento_e_aceito_inteiro():
    """A lista do Complete o pedido sai da lei, e nenhum código dela pode ser recusado."""
    lei = json.loads(orcamento_da_prefeitura.ARQUIVO.read_text())
    codigos = {orcamento_da_prefeitura.codigo(dict(zip(lei["campos"], l, strict=True))) for linhas in lei["anos"].values() for l in linhas}
    assert len(codigos) > 1000 and [c for c in codigos if codigo_da_dotacao.tem_sobra(c) or len(codigo_da_dotacao.codigos(c)) != 1] == []
