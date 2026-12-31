"""A dotação mora num lugar só (contato/dotacao_da_compra.py, 28/12/2026).

O caso é o da prova no ar: a CCOAF responde que não há dinheiro, a secretaria troca o código da dotação numa parte da requisição, e a tabela que se assina continuava com o velho."""
from __future__ import annotations

import datetime as dt
import json
import re

import pypdfium2 as pdfium
import pytest

from contato import acesso_do_piloto as acesso
from contato import codigo_da_dotacao, complemento_do_pedido, db, documento_em_pdf, dotacao_da_compra, etapas_da_compra, orcamento_da_prefeitura, previsao_de_recursos, processo_da_compra
from tests.test_compra_em_andamento import abrir, andar, banco, certo, chamar, piloto, quem  # noqa: F401
from tests.test_requisicao_e_liberacoes import ate_a_requisicao, com_precos, documento, escrever_o_edital, liberar  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

VELHA, NOVA, OUTRA_CASA = "1131.10.301.0016.2110.33903000", "1131.10.301.0016.2111.33903000", "1121.12.361.0014.2092.33903000"
INTEIRA, COM_FONTE = "1131.10.301.0016.{}.33903000", "1131.10.301.0016.{}.33903000.01500000"
# todas as escritas do código que apareceram no sistema, nas três conferências e nos documentos publicados de Contagem, com a ação no lugar das chaves: a escrita e a forma única que ela vira
FORMAS = {
    "com pontos": (INTEIRA, INTEIRA),
    "com espaços": ("1131 10 301 0016 {} 33903000", INTEIRA),
    "com hífen": ("1131-10-301-0016-{}-33903000", INTEIRA),
    "com barra": ("1131/10/301/0016/{}/33903000", INTEIRA),
    "com barra vertical": ("1131 | 10 | 301 | 0016 | {} | 33903000", INTEIRA),
    "tudo junto": ("1131103010016{}33903000", INTEIRA),
    "tudo junto, com a fonte": ("1131103010016{}3390300001500000", COM_FONTE),
    "meio junto": ("1131.10301.0016.{}/339030-00 Fonte: 01500000", COM_FONTE),
    "sem os zeros do programa, com barra": ("1131/10/301/16/{}/33903000", INTEIRA),
    "sem os zeros do programa, com espaços": ("1131 10 301 16 {} 33903000", INTEIRA),
    "sem os zeros do programa, com hífen": ("1131-10-301-16-{}-33903000", INTEIRA),
    "a natureza com pontos": ("1131.10.301.0016.{}.3.3.90.30.01500000", COM_FONTE),
    "a natureza com vírgula": ("1131.10.301.0016.{}.33,90.30-00 01500000", COM_FONTE),
    "a fonte pelo nome": ("1131.10.301.0016.{} - 33903000 - Fonte 1500", "1131.10.301.0016.{}.33903000.1500"),
    "a fonte entre parênteses": ("1131.10.301.0016.{}.33903000 (F. 1500)", "1131.10.301.0016.{}.33903000.1500"),
    "a fonte depois de FONTES": ("1131.10.301.0016.{} - 33903001 - FONTES: 31500000", "1131.10.301.0016.{}.33903001.31500000"),
    "a fonte de recurso": ("1131.10.301.0016.{} – 339030.62 – Fonte de Recurso: 01500000", "1131.10.301.0016.{}.33903062.01500000"),
    "o subelemento": ("1131.10.301.0016.{}.339030-01 Fonte: 01500000", "1131.10.301.0016.{}.33903001.01500000"),
    "sem a natureza": ("1131.10.301.0016.{}", "1131.10.301.0016.{}"),
    "só a unidade, a ação e a natureza": ("1131.{}.33903000.1500", "1131.{}.33903000.1500"),
    "a palavra Codigo": ("1131.10.301.0016.{} Codigo 33.90.30.00 Fonte: 01500000", COM_FONTE),
    "o nome de cada pedaço": ("1131.10.301.0016 Projeto Atividade {} Elemento 33903000 Fonte 01500000", COM_FONTE),
    "a unidade com pontos": ("1.13.1 10.301.0016.{}", "1131.10.301.0016.{}"),
    "a unidade com pontos e o subelemento": ("1.13.1 10.301.0016.{} 339030-25 01600000", "1131.10.301.0016.{}.33903025.01600000"),
    "a unidade com pontos, entre hifens": ("1.13.1 - 10.301.0016.{} - 339030 - 01500000", COM_FONTE),
    "a unidade depois do 1 da prefeitura": ("1.1131.10.301.0016.{} NATUREZA 339030-00 FONTE 01500000", COM_FONTE),
    "a unidade como 1113.1": ("1113.1 10.301.0016.{} 33903000", INTEIRA),
    "a unidade como 1.1.13.1": ("1.1.13.1 10.301.0016.{} 33903000", INTEIRA),
    "o quadro inteiro da prefeitura": ("Unidade Orçamentária: 1.13.1 Função programática: 10.301.0016.{} Natureza de Despesa: 339030 Fonte: 01500000", COM_FONTE),
    "sem a unidade": ("10.301.0016.{}.33903000", INTEIRA),
    "sem a unidade, com a fonte": ("10.301.0016.{}.33903000.01500000", COM_FONTE),
    "sem a unidade, com espaços": ("10 301 0016 {} 33903000", INTEIRA),
    "sem a unidade, com barra": ("10/301/0016/{}/33903000", INTEIRA),
    "sem a unidade nem a natureza": ("Programa de Trabalho: 10.301.0016.{}", "1131.10.301.0016.{}"),
    "sem a unidade e com o subelemento": ("10.301.0016.{} 339030-15", "1131.10.301.0016.{}.33903015"),
    "colado de uma linha da planilha": ("1131\t10.301.0016\t{}\t33903000\t01500000", COM_FONTE),
    "colado de uma coluna da planilha": ("1131\n10\n301\n0016\n{}\n33903000\n01500000", COM_FONTE),
    "colado do quadro do PDF": ("1.13.1 \n\n10.301.0016.{} \n\n339030-28 \n\n01500000", "1131.10.301.0016.{}.33903028.01500000"),
}
# com palavra da pessoa no meio: a escrita dela fica na parte que ela corrigiu, e os outros lugares recebem a forma única
COM_NOME = {
    "o nome da ação no meio": ("1131.10.301.0016.{} - Atenção básica - 3.3.90.30.00 - Fonte 1500", "1131.10.301.0016.{}.33903000.1500"),
    "o nome da unidade no meio": ("1131 - Fundo Municipal de Saúde, 10 301 0016 {}, 33903000, fonte 1500", "1131.10.301.0016.{}.33903000.1500"),
    "a sigla da unidade no meio": ("1131 (FMS) 10.301.0016.{} 33903000", INTEIRA),
    "a planilha com a coluna dos nomes": ("1131\tFundo Municipal de Saúde\t10.301.0016\t{}\tAtenção básica\t33903000\t01500000", COM_FONTE),
}
TODAS = {**FORMAS, **COM_NOME}
# o que sobra quando alguém escreve um número que não é de nenhum pedaço, ou só um pedaço do código: é recusado, e a página diz como escrever
NAO_LIDAS = {
    "a ficha": "1131.10.301.0016.2111.33903000 ficha 245",
    "o código reduzido": "1131.10.301.0016.2111.33903000.01500000 código reduzido 1023",
    "duas fontes": "1131.10.301.0016.2111 - 44903900 - FONTES: 22701000 E 31500000",
    "só a unidade e a ação": "1131.2111",
    "só a ação": "ação 2111 da unidade 1131",
    "o programa sem os zeros e sem a unidade": "10.301.16.2111",
}
# o que vem logo depois do código. A palavra do prazo ou o % apagava o código inteiro antes da leitura, e o papel saía com duas verbas (quarta conferência de 31/12/2026)
DEPOIS = ["ano corrente", "mês de março", "Mês de referência: março", "dia útil", "dias", "Dias de entrega: segunda a sexta", "horas de atendimento", "Horas de entrega: manhã", "%", "% do total", "por cento",
          "ano 2027", "exercício de 2027", "12 meses", "12 (doze) meses", "24\nmeses", "30 dias", "1 ano", "1.000 horas", "2000 horas", "10% do total", "5 de março", "15/03/2027", "R$ 10.000,00"]
SEPARA = [" ", ", ", ". ", "; ", " - ", " (", "\n", ".\n", "\n\n"]
NO_PAPEL = [", ano corrente", " mês de março", "\nMês de referência: março", "\n\nDias de entrega: segunda a sexta", " horas", " %"]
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


@pytest.mark.parametrize("nome", TODAS)
def test_toda_escrita_vira_os_mesmos_pedacos_e_a_mesma_forma(nome):
    """A lista inteira num lugar só. Quem achar outra escrita a põe aqui."""
    escrita, forma = TODAS[nome]
    velha, nova = escrita.format(2110), escrita.format(2111)
    [lida] = codigo_da_dotacao.achar(f"A despesa corre pela dotação {velha}.")
    com_unidade = lida.escrito if lida.unidade else f"1131.{lida.escrito}"
    assert com_unidade == forma.format(2110) and not codigo_da_dotacao.tem_sobra(velha)
    assert codigo_da_dotacao.iguais(velha, forma.format(2110)) and codigo_da_dotacao.iguais(forma.format(2110), velha) and codigo_da_dotacao.mesma(velha, forma.format(2110))
    assert not codigo_da_dotacao.iguais(velha, nova) and not codigo_da_dotacao.mesma(velha, forma.format(2111))
    assert codigo_da_dotacao.na_forma_unica(lida.escrito) == lida.escrito, "a forma única se lê e volta igual"
    assert len(codigo_da_dotacao.codigos(f"Dotação: {velha}.\nDotação: {forma.format(2110)}.")) == 1 and len(codigo_da_dotacao.codigos(f"Dotação: {velha}.\nDotação: {forma.format(2111)}.")) == 2


@pytest.mark.parametrize("nome", TODAS)
def test_o_que_vem_depois_do_codigo_nunca_come_um_pedaco_dele(nome):
    """Cada escrita com cada palavra e cada número de prazo, valor ou dia logo depois: ou o código novo é lido inteiro, ou a correção é recusada. Calada, nunca."""
    escrita, forma = (x.format(2111) for x in TODAS[nome])
    antes, recusadas = f"A despesa corre pela dotação {VELHA}.", 0
    for palavra in DEPOIS:
        for separa in SEPARA:
            depois = f"A despesa corre pela dotação {escrita}{separa}{palavra}."
            try:
                novo = dotacao_da_compra._codigo_novo(VELHA, antes, depois)
                dotacao_da_compra._conferir_o_que_sobra(VELHA, antes, depois, novo)
            except dotacao_da_compra.DotacaoInvalida:
                recusadas += 1
                continue
            assert novo and novo in (forma, forma.removeprefix("1131.")), depois
    assert recusadas == 0


@pytest.mark.parametrize("texto,lido", [
    ("1131 10 301 0016 2111 dias de entrega", "1131.10.301.0016.2111"), ("1131.10.301.0016.2111 - Fonte 1500 dias úteis", "1131.10.301.0016.2111 - Fonte 1500"), ("1131.10.301.0016.2111 3 3 90 30 dias", "1131.10.301.0016.2111.33903000"),
    ("1131.10.301.0016.2111.3.3.90.30 de março", "1131.10.301.0016.2111.33903000"), ("1131.10.301.0016.2111.339030-25\nDias úteis", "1131.10.301.0016.2111.33903025"), ("1131.10.301.0016.2111.33903000.1500 horas", "1131.10.301.0016.2111.33903000.1500"),
    ("1131.10.301.0016.2111.33903000 - 1500 horas de serviço", "1131.10.301.0016.2111.33903000"), ("R$ 1131.10.301.0016.2111.33903000", "1131.10.301.0016.2111.33903000"), ("1131.10.301.0016.2111.339030 - 12 meses", "1131.10.301.0016.2111.33903000"), ("1131.10.301.0016.2111.339030 - 12\nmeses", "1131.10.301.0016.2111.33903000")])
def test_o_prazo_e_o_valor_nao_se_confundem_com_um_pedaco(texto, lido):
    assert codigo_da_dotacao.codigos(texto) == [lido]


@pytest.mark.parametrize("depois", ["Dotação: item 1131.10.301.2111.33903000.", f"Dotação: {NOVA} 1500 ano corrente."])
def test_o_numero_que_pode_ser_da_dotacao_e_recusado(depois):
    antes = f"Dotação: {VELHA}."
    with pytest.raises(dotacao_da_compra.DotacaoInvalida, match="não reconheceu"):
        dotacao_da_compra._conferir_o_que_sobra(VELHA, antes, depois, dotacao_da_compra._codigo_novo(VELHA, antes, depois))


@pytest.mark.parametrize("chave", ["dinheiro", "previsao"])
@pytest.mark.parametrize("extra", NO_PAPEL)
def test_a_palavra_do_prazo_depois_do_codigo_troca_nos_dois_lugares(quem, compra, extra, chave):  # noqa: F811
    corrige(quem["saude"], compra, chave, VELHA, NOVA + extra)
    papel = no_papel(quem["saude"], compra)
    assert "2110" not in papel and papel.count(NOVA) == 2
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["dotacao"]["codigo"] == NOVA


@pytest.mark.parametrize("extra", NO_PAPEL)
def test_a_palavra_do_prazo_depois_do_codigo_velho_nao_o_deixa_para_tras(quem, compra, extra):  # noqa: F811
    corrige(quem["saude"], compra, "previsao", VELHA, VELHA + extra)
    corrige(quem["saude"], compra, "dinheiro", VELHA, NOVA)
    papel = no_papel(quem["saude"], compra)
    assert "2110" not in papel and papel.count(NOVA) == 2


@pytest.mark.parametrize("extra", NO_PAPEL)
def test_a_palavra_do_prazo_na_minuta_depois_do_sim_volta_a_requisicao(quem, compra, extra):  # noqa: F811
    """A minuta dizia a nova, o edital a velha, e a compra seguia ao parecer com o sim dado à velha."""
    no_edital(quem, compra)
    corrige(quem["central"], compra, "clausulas", VELHA, NOVA + extra, "minuta_do_contrato")
    confere_a_volta(quem, compra)


def test_as_escritas_dizem_a_mesma_dotacao_entre_si():
    """Cada escrita contra todas as outras: as que têm os mesmos pedaços são iguais, e a ação trocada nunca é."""
    for escrita, forma in TODAS.values():
        for outra, dela in TODAS.values():
            assert codigo_da_dotacao.iguais(escrita.format(2110), outra.format(2110)) == codigo_da_dotacao.iguais(forma.format(2110), dela.format(2110)), (escrita, outra)
            assert not codigo_da_dotacao.mesma(escrita.format(2110), outra.format(2111)), (escrita, outra)


@pytest.mark.parametrize("nome,chave", [(n, ("previsao", "dinheiro")[i % 2]) for i, n in enumerate(TODAS)])
def test_a_dotacao_nova_em_qualquer_escrita_muda_a_requisicao_inteira_a_tabela_e_o_papel(quem, compra, nome, chave):  # noqa: F811
    """O papel saía com duas verbas a cada escrita que ninguém tinha previsto (três conferências de 31/12/2026)."""
    escrita, forma = (x.format(2111) for x in TODAS[nome])
    envia_e_aprova(quem, compra)
    liberar(quem, compra, "orcamento", "nao_ha_dinheiro", **SEM_DINHEIRO)
    corrige(quem["saude"], compra, chave, VELHA, escrita)
    partes, papel = documento(quem["saude"], compra)[1], no_papel(quem["saude"], compra)
    assert "2110" not in papel and papel.count(forma) == (1 if nome in COM_NOME else 2)
    for c in ("dinheiro", "previsao"):
        assert [codigo_da_dotacao.iguais(x, forma) for x in codigo_da_dotacao.codigos(partes[c]["texto"])] == [True], c
    [tabela] = [q["linhas"][0] for q in partes["previsao"]["quadros"] if q["titulo"] == "Dotação orçamentária"]
    assert tabela[1].startswith("2111")
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["dotacao"]["codigo"] == forma


@pytest.mark.parametrize("nome", [*list(FORMAS)[::3], *COM_NOME])
def test_a_compra_gravada_em_qualquer_escrita_troca_nos_dois_lugares(com_precos, banco, quem, nome):  # noqa: F811
    """O pedido confirmado antes desta regra guarda o texto como a pessoa o digitou."""
    escrita, _ = TODAS[nome]
    velha = " ".join(re.sub(r"\s*[\t\n]\s*", " - ", escrita.format(2110)).split())
    compra = com_a_dotacao(banco, quem, velha)
    corrige(quem["saude"], compra, "previsao", velha, f"{NOVA}.01600000")
    papel = no_papel(quem["saude"], compra)
    assert papel.count(f"{NOVA}.01600000") == 2 and "2110" not in papel and "1500" not in papel


@pytest.mark.parametrize("nome", [*list(FORMAS)[1::3], *COM_NOME])
def test_a_troca_em_qualquer_escrita_depois_do_sim_volta_a_requisicao(quem, compra, nome):  # noqa: F811
    no_edital(quem, compra)
    corrige(quem["central"], compra, "clausulas", VELHA, TODAS[nome][0].format(2111), "minuta_do_contrato")
    agora = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert etapas_da_compra.situar(agora)["etapa"] == "requisicao" and etapas_da_compra.liberacoes(agora) == {}
    assert "2110" not in no_papel(quem["saude"], compra) and "2110" not in no_papel(quem["central"], compra, "edital") and "2110" not in no_papel(quem["central"], compra, "minuta_do_contrato")
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is False


def test_sem_a_unidade_vale_a_que_a_lei_da_para_a_acao(banco, quem, compra):  # noqa: F811
    """A lei diz que a ação 2151 é da unidade 1132. O código sem a unidade não pode ganhar a 1131 da dotação de antes."""
    with db.escrever(banco):
        banco.execute("INSERT INTO dotacao_do_orcamento VALUES (2026, 2151, '1132', 'Fundo de prova', '10.302.0016', '2151', 'Urgência', '33903000', '01600000', 1000)")
    corrige(quem["saude"], compra, "previsao", VELHA, "10.302.0016.2151 339030-25")
    assert no_papel(quem["saude"], compra).count("1132.10.302.0016.2151.33903025") == 2


def test_na_lei_do_orcamento_cada_acao_e_de_uma_unidade_so():
    """É por isso que o código sem a unidade é o mesmo do que a tem. A lei nova que mudar isso para aqui."""
    lei, donas = json.loads(orcamento_da_prefeitura.ARQUIVO.read_text()), {}
    for ano, linhas in lei["anos"].items():
        for l in (dict(zip(lei["campos"], x, strict=True)) for x in linhas):
            donas.setdefault((ano, l["funcional"], l["acao"]), set()).add(l["unidade"])
    assert len(donas) > 200 and [k for k, v in donas.items() if len(v) > 1] == []


@pytest.mark.parametrize("escrita", [n for n, (_, forma) in FORMAS.items() if forma == INTEIRA and n != "com pontos"][::3])
def test_escrever_a_mesma_dotacao_de_outro_jeito_nao_derruba_o_sim(quem, compra, escrita):  # noqa: F811
    no_edital(quem, compra)
    assert corrige(quem["central"], compra, "clausulas", VELHA, FORMAS[escrita][0].format(2110), "minuta_do_contrato")["voltou"] == ""
    agora = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert etapas_da_compra.situar(agora)["etapa"] == "edital" and "orcamento" in etapas_da_compra.liberacoes(agora)


@pytest.mark.parametrize("no_termo", [e for e, _ in TODAS.values()][2::3])
def test_o_termo_que_diz_a_velha_em_outra_escrita_tambem_segura_o_edital(com_precos, banco, quem, no_termo):  # noqa: F811
    compra = com_a_dotacao(banco, quem, VELHA, termo=f"A despesa corre pela dotação {no_termo.format(2110)}. A vigência é de 12 meses.")
    corrige(quem["saude"], compra, "dinheiro", VELHA, NOVA)
    [diz_outra] = documento(quem["saude"], compra)[0]["documento"]["o_termo_diz"]
    assert (diz_outra["chave"], diz_outra["agora"]) == ("dotacao", NOVA) and codigo_da_dotacao.mesma(diz_outra["aqui"], VELHA)


@pytest.mark.parametrize("escrito,gravado", [
    *((e.format(2110), f.format(2110)) for n, (e, f) in TODAS.items() if not n.startswith("sem a unidade")), ("1131.10.301", "1131.10.301"),
    ("1131.10.301.0016.2110.33903000 (material de consumo)", "1131.10.301.0016.2110.33903000 (material de consumo)"), ("Dotação: 1131 10 301 16 2110", "1131.10.301.0016.2110")])
def test_o_complete_o_pedido_grava_a_forma_unica(escrito, gravado):
    assert complemento_do_pedido._codigo_conferido(escrito, "saude") == gravado


@pytest.mark.parametrize("escrito,diz", [
    *((x, "não reconheceu.*Escreva a dotação só com números e pontos") for n, x in NAO_LIDAS.items() if n not in ("só a ação", "o programa sem os zeros e sem a unidade")),
    ("1131 dotação da saúde", "não reconheceu"), ("1131.33903000", "não reconheceu"), ("1131-10-301", "não reconheceu"), (f"{VELHA} {'de consumo ' * 6}1500", "não reconheceu"),
    (f"{VELHA} e {NOVA}", "uma dotação só"), *((e.format(2110), "começa pelo número da unidade") for n, (e, _) in FORMAS.items() if n.startswith("sem a unidade")), ("ação 2111 da unidade 1131", "começa pelo número da unidade")])
def test_o_complete_o_pedido_recusa_o_que_o_sistema_nao_le(escrito, diz):
    with pytest.raises(complemento_do_pedido.ComplementoInvalido, match=diz):
        complemento_do_pedido._codigo_conferido(escrito, "saude")


@pytest.mark.parametrize("texto", ["dia 01.10.2026 a 31.12.2026", "CNPJ 12.345.678/0001-90", "R$ 1.131.103,00", "telefone 3391 10 301", "processo 1131.123456/2026-10", "2069", "1.131 unidades em 10.301 metros",
                                   "Medidas: 1200 10 150 mm.", "Protocolo 1131.10.301/2026.", "Lote 1131-20-120.", "telefones 3393-7338/339437 90 3393", "processo SEI 1250.01.0001904/2023-40", "CNPJ 17.194.994/0001-27", "3 1.327,50 709,68 1.419,36"])
def test_o_que_nao_e_dotacao_nao_e_lido_como_uma(texto):
    assert codigo_da_dotacao.codigos(texto) == []


@pytest.mark.parametrize("a,b,iguais,mesma", [
    (VELHA, FORMAS['com espaços'][0].format(2110), True, True), (VELHA, "1131.10.301.0016.2110.339030", True, True), (VELHA, FORMAS['sem a natureza'][0].format(2110), False, True), (VELHA, NOVA, False, False),
    (f"{VELHA} - Fonte 1500", f"{VELHA}.01500000", True, True), (f"{VELHA} - Fonte 1500", f"{VELHA} - Fonte 1600", False, False), (f"{VELHA} - Fonte 1500", f"{VELHA} - Fonte 150", False, False), (f"{VELHA} - Fonte 1500", f"{VELHA} - Fonte 15000", False, False), ("1131.10.301", VELHA, False, True), ("", VELHA, False, False)])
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


@pytest.mark.parametrize("nome,chave", [(n, ("previsao", "dinheiro")[i % 2]) for i, n in enumerate(NAO_LIDAS)])
def test_o_que_o_sistema_nao_le_nunca_troca_calado(quem, compra, nome, chave):  # noqa: F811
    """O código da compra sai da parte, nenhum entra no lugar, e a página dizia que corrigiu (terceira conferência de 31/12/2026)."""
    recusa(quem["saude"], compra, chave, lambda t: t.replace(VELHA, NAO_LIDAS[nome]))
    papel = no_papel(quem["saude"], compra)
    assert papel.count(VELHA) == 2 and NAO_LIDAS[nome] not in papel
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["dotacao"]["codigo"] == VELHA


@pytest.mark.parametrize("nome", ["a ficha", "só a unidade e a ação", "o programa sem os zeros e sem a unidade"])
def test_depois_do_sim_o_que_nao_se_le_e_recusado_na_minuta(quem, compra, nome):  # noqa: F811
    """A troca passava calada, e o edital seguia ao parecer com o sim que a CCOAF deu para a verba velha."""
    no_edital(quem, compra)
    recusa(quem["central"], compra, "clausulas", lambda t: t.replace(VELHA, NAO_LIDAS[nome]), "minuta_do_contrato")
    assert no_papel(quem["central"], compra, "minuta_do_contrato").count(VELHA) == 1


def test_o_codigo_sem_a_unidade_numa_frase_nova_com_o_velho_no_lugar_e_recusado(quem, compra):  # noqa: F811
    p = documento(quem["saude"], compra)[1]["dinheiro"]
    volta = chamar("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo="requisicao", ordem=p["ordem"], texto=p["texto"] + "\n\nA verba nova é a 10.301.0016.2111.33903000.", sobre=p["id"])
    assert "uma dotação só" in volta["resultado"]["recusado"]


def test_apagar_a_frase_da_dotacao_sem_por_outra_continua_podendo():
    antes = f"A despesa corre pela dotação {VELHA}.\nEntrega em 30 dias, com 100 unidades."
    for depois in ("Entrega em 30 dias, com 100 unidades.", "A despesa corre pela dotação da saúde.\nEntrega em 30 dias, com 100 unidades."):
        assert dotacao_da_compra._codigo_novo(VELHA, antes, depois) is None
        dotacao_da_compra._conferir_o_que_sobra(VELHA, antes, depois, None)


@pytest.mark.parametrize("depois", [
    f"Dotação: {VELHA}, 44905200.", f"Dotação: 44905200 - {VELHA}.", "Dotação: 1131-10-301.",
    f"Dotação: {VELHA}.\nFicha: 245", f"Dotação: {VELHA}.\nE também a 1131.2111."])
def test_o_numero_solto_perto_da_dotacao_e_recusado(depois):
    antes = f"Dotação: {VELHA}."
    with pytest.raises(dotacao_da_compra.DotacaoInvalida, match="não reconheceu"):
        dotacao_da_compra._conferir_o_que_sobra(VELHA, antes, depois, dotacao_da_compra._codigo_novo(VELHA, antes, depois))


@pytest.mark.parametrize("depois,novo", [(f"Dotação: {VELHA}.\nFonte: 1600", f"{VELHA}.1600"), ("Dotação: 1131.10.301.0016.2110\nNatureza: 44905200\nFonte: 1600", "1131.10.301.0016.2110.44905200.1600")])
def test_o_pedaco_escrito_na_linha_de_baixo_e_do_codigo(depois, novo):
    antes = f"Dotação: {VELHA}."
    assert dotacao_da_compra._codigo_novo(VELHA, antes, depois) == novo
    dotacao_da_compra._conferir_o_que_sobra(VELHA, antes, depois, novo)


@pytest.mark.parametrize("depois", [
    "5.1. A despesa corre pela dotação {}, do exercício financeiro de 2027, no valor de R$ 10.000,00, por 12 (doze) meses.", "A dotação é a {}, conforme o art. 18 da Lei 14.133/2021 e o processo 1131.123456/2026-10.",
    "A despesa corre pela dotação {}. Medidas: 1200 10 150 mm.", "A despesa corre pela dotação {}. Protocolo 1131.10.301/2026.", "A despesa corre pela dotação {}.\nLote 1131-20-120, com 300 unidades.",
    "A dotação é a {}, do orçamento de 2027, conforme a Lei Orçamentária 5.500/2026 e a reserva nº 14/2026.", "A dotação é a {}, para a compra de 300 cadeiras, do Fundo Municipal de Saúde, CNPJ 12.345.678/0001-90."])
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
    assert dotacao_da_compra._codigo_novo(VELHA, antes, antes.replace(VELHA, f"{VELHA} (F. 1600)")) == f"{VELHA}.1600"
    depois = antes.replace(VELHA, f"{VELHA} ficha 1600")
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


def test_o_subelemento_que_so_uma_escrita_diz_e_da_mesma_verba():
    """O termo que diz 339030-25 fala da verba 33903000, e segura o edital quando ela é trocada. Quem escreve o subelemento numa parte o leva para as outras."""
    com, outro = "1131.10.301.0016.2110.339030-25", "1131.10.301.0016.2110.339030-15"
    assert codigo_da_dotacao.mesma(VELHA, com) and codigo_da_dotacao.mesma(com, VELHA) and not codigo_da_dotacao.mesma(com, outro)
    assert not codigo_da_dotacao.mesma(com, "1131.10.301.0016.2110.339039-25")
    assert dotacao_da_compra._codigo_novo(VELHA, f"Dotação: {VELHA}.", f"Dotação: {com}.") == "1131.10.301.0016.2110.33903025"
    assert dotacao_da_compra._com_a_de_agora(f"É a {VELHA}.", {"codigo": "1131.10.301.0016.2110.33903025"}, {VELHA}, set()) == "É a 1131.10.301.0016.2110.33903025."


def test_a_parte_que_diz_a_verba_duas_vezes_nao_fica_com_um_pedaco_que_nao_se_le():
    antes, depois = f"Dotação: {VELHA}.\nO dinheiro sai da {VELHA}.", f"Dotação: {NOVA}.\nO dinheiro sai da 1131.2111."
    with pytest.raises(dotacao_da_compra.DotacaoInvalida, match="não reconheceu"):
        dotacao_da_compra._conferir_o_que_sobra(VELHA, antes, depois, dotacao_da_compra._codigo_novo(VELHA, antes, depois))
