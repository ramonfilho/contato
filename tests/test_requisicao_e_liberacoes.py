"""A requisição montada por regra, as três liberações que vêm de fora e o Pronto para publicar (migração 0063), pela função do banco, com o usuário restrito, como na nuvem."""
from __future__ import annotations

import base64
import html
import re
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import (
    etapas_da_compra,
    liberacoes_da_compra,
    pesquisa_de_precos,
    previsao_de_recursos,
    redator_de_exemplo,
    regras_da_publicacao,
    regras_do_edital,
    requisicao_da_compra,
    verba_da_compra,
)
from tests.test_compra_em_andamento import SENHA, abrir, andar, ate, banco, certo, chamar, escolher, escrever, ponto, quem  # noqa: F401
from tests.test_compras_piloto import piloto  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

HOJE = liberacoes_da_compra.hoje
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer<<>>\n%%EOF"
CAPA = ("EDITAL DE LICITAÇÃO Nº [FALTA: o número do edital]\nPROCESSO LICITATÓRIO Nº [FALTA: o número do processo]\nPREGÃO ELETRÔNICO Nº [FALTA: o número do pregão]\n"
        "Pregoeiro(a): [FALTA: o nome do pregoeiro]\n\nO Município torna pública a abertura, no dia 01/02/2027, às 09h30min, da licitação na modalidade pregão eletrônico.")
CALENDARIO = [["Critério de julgamento", "Menor preço"], *regras_do_edital.linhas_do_calendario(regras_do_edital.calendario(date(2026, 12, 28), "material"))]
NUMEROS = {"numero_do_edital": "15/2027", "numero_do_processo": "201/2027", "numero_do_pregao": "9/2027", "processo_no_sei": "26.0.000001234-5", "pregoeiro": "Pregoeira de Teste"}


@pytest.fixture
def com_precos(monkeypatch):
    monkeypatch.setattr(pesquisa_de_precos, "pesquisar", redator_de_exemplo.precos_de_exemplo)


def documento(usuario, compra, tipo="requisicao"):
    lido = certo("documento.ler", usuario_id=usuario, processo_id=compra, tipo=tipo)
    return lido, {p["chave"]: p for p in lido["partes"]}


def ate_a_requisicao(quem, termo="A despesa corre pela dotação 1.13.1.10.301.0016.2110.33903000.0101 do orçamento.", compra=None):  # noqa: F811
    compra = compra or abrir(quem["saude"])
    escolher(quem["saude"], compra)
    for etapa, tipo, texto in (("estudo-tecnico", "estudo_tecnico", "O estoque de cadeiras acabou.\n\nSem elas, o paciente não sai do leito."), ("pesquisa-de-precos", None, ""),
                               ("termo-de-referencia", "termo_de_referencia", termo)):
        if tipo:
            escrever(quem["saude"], compra, tipo, texto)
        else:
            certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)      # abrir a página dos preços é o que pesquisa cada item
        assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True
        assert andar(quem["central"], compra, etapa, "aprovou", "compras")["feito"] is True
    return compra


def ate_a_ccoaf(quem):  # noqa: F811
    compra = ate_a_requisicao(quem)
    assert andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")["feito"] is True
    assert andar(quem["central"], compra, "requisicao", "aprovou", "compras")["feito"] is True
    return compra


def liberar(quem, compra, de, resposta, **mais):  # noqa: F811
    acao = liberacoes_da_compra.RESPOSTAS[de][resposta]
    motivo = {"motivo": mais.pop("motivo")} if "motivo" in mais else {}
    return andar(quem["central"], compra, "requisicao" if de == "orcamento" else "aprovacoes", acao, de, **motivo,
                 liberacao={"resposta": resposta, "dia": mais.pop("dia", HOJE().isoformat()), **mais})


def escrever_o_edital(quem, compra, capa=CAPA, corpo="O pregão é pelo menor preço.", minuta="Contrato do processo licitatório nº [FALTA: o número do processo]."):  # noqa: F811
    central = quem["central"]
    for tipo, partes in (("edital", [("capa", "Capa", capa, [{"titulo": "Resumo", "cabeca": ["Item", "Regra"], "linhas": CALENDARIO}]), ("disputa", "A disputa", corpo, [])]),
                         ("minuta_do_contrato", [("capa", "Capa", minuta, []), ("clausulas", "As cláusulas", corpo, [])])):
        d = certo("documento.comecar", usuario_id=central, processo_id=compra, tipo=tipo)
        certo("documento.partes", usuario_id=central, documento_id=d["documento_id"], redator="Redator de teste", partes=[{"ordem": n, "chave": c, "titulo": t} for n, (c, t, _, _) in enumerate(partes, 1)])
        for n, (_, _, texto, quadros) in enumerate(partes, 1):
            certo("documento.gravar_parte", usuario_id=central, documento_id=d["documento_id"], ordem=n, estado="pronta", texto=texto, quadros=quadros)
        certo("documento.terminar", usuario_id=central, documento_id=d["documento_id"])


def ate_o_parecer(quem, **textos):  # noqa: F811
    compra = ate_a_ccoaf(quem)
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="77/2026")["feito"] is True
    escrever_o_edital(quem, compra, **textos)
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is True
    return compra


def ate_os_numeros(quem, **textos):  # noqa: F811
    compra = ate_o_parecer(quem, **textos)
    assert liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")["feito"] is True
    assert liberar(quem, compra, "autoridade", "autorizada", numero="31/2026")["feito"] is True
    return compra


# ---- a requisição

def test_a_requisicao_nasce_pronta_quando_o_termo_e_aprovado(com_precos, quem):  # noqa: F811
    compra = ate_a_requisicao(quem)
    agora = ponto(quem["saude"], compra)
    assert (agora["etapa"], agora["momento"], agora["vez"]) == ("requisicao", "conferir", "secretaria")
    lido, partes = documento(quem["saude"], compra)
    assert lido["documento"]["estado"] == "pronto" and lido["documento"]["faltas"] == 2                # só o prazo da compra e o do contrato, que ninguém preencheu
    assert list(partes) == ["pedido", "motivo", "itens", "dinheiro", "responsavel", "junto", "previsao"]
    assert "Secretaria Municipal de Saúde" in partes["pedido"]["texto"] and "Lei 14.133/2021" in partes["pedido"]["texto"]
    assert partes["motivo"]["texto"].startswith("O estoque de cadeiras acabou.\n\nSem elas, o paciente não sai do leito.")
    assert "Valor total estimado: R$ 21,00 (vinte e um reais)" in partes["itens"]["texto"]
    assert partes["itens"]["quadros"][0]["linhas"] == [["1", "cadeira de rodas", "Sem código", "2", "unidade", "R$ 10,50", "R$ 21,00"]]
    # 0101, que o termo diz, não está na lista oficial de fontes: a verba entra sem ela (contato/fonte_do_dinheiro.py)
    assert "1131.10.301.0016.2110.33903000, a confirmar" in partes["dinheiro"]["texto"] and "0101" not in partes["dinheiro"]["texto"] and "a confirmar pela CCOAF" in partes["dinheiro"]["texto"]
    assert partes["responsavel"]["texto"] == "Responsável: Sara Saúde.\n\nPrazo: [FALTA: o prazo da compra]."


def test_as_exigencias_da_requisicao_estao_no_texto(com_precos, quem):  # noqa: F811
    _, partes = documento(quem["saude"], ate_a_requisicao(quem))
    aplicadas = {x["id"] for p in partes.values() for x in p["exigencias"]}
    assert len(aplicadas) == 8 and all(x["texto"] and x["fonte"].startswith("Decreto ") for p in partes.values() for x in p["exigencias"])
    for dito in ("mapa de preços", "termo de referência aprovado", "previsão de recursos", "checklist", "vai à CCOAF, preenchida por completo e assinada"):
        assert dito in partes["junto"]["texto"]
    compra = {"processo": {"secretaria": "S", "titulo": "Passagens aéreas", "referencia": "P-1", "criado_em": "2026-12-27T10:00:00", "aberta_pelo_central": False}, "campos": {}, "precos": None,
              "itens": [{"id": 1, "texto": "passagem aérea nacional", "codigo": None, "quantidade": "3", "unidade": "unidade"}]}
    viagem = requisicao_da_compra.partes(compra, [], [])
    assert sum(len(p["exigencias"]) for p in viagem) == 12 and "autoridade máxima do órgão" in viagem[-2]["texto"]
    assert "[FALTA: o motivo da compra]" in viagem[1]["texto"] and "[FALTA: o valor estimado da compra" in viagem[2]["texto"]


def test_o_responsavel_e_o_prazo_da_pagina_entram_na_requisicao_e_a_correcao_da_pessoa_fica(com_precos, quem):  # noqa: F811
    compra = ate_a_requisicao(quem)
    _, partes = documento(quem["saude"], compra)
    certo("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo="requisicao", ordem=2, texto="O motivo escrito pela pessoa.", sobre=partes["motivo"]["id"])
    certo("compra.anotar", usuario_id=quem["saude"], processo_id=compra, etapa="requisicao", campos={"responsavel": "Rita Responsável", "prazo": "2027-02-10"})
    lido, partes = documento(quem["saude"], compra)
    assert partes["responsavel"]["texto"] == "Responsável: Rita Responsável.\n\nPrazo: 10/02/2027." and lido["documento"]["faltas"] == 1      # só o prazo do contrato, que o termo deste teste não diz
    assert partes["motivo"]["texto"] == "O motivo escrito pela pessoa."
    assert andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")["feito"] is True
    certo("compra.anotar", usuario_id=quem["saude"], processo_id=compra, etapa="requisicao", campos={"responsavel": "Outra Pessoa"})
    assert "Rita" in documento(quem["saude"], compra)[1]["responsavel"]["texto"]                          # depois do envio o texto não muda


def test_o_botao_de_escrever_de_novo_monta_a_requisicao_na_hora(com_precos, quem):  # noqa: F811
    compra = ate_a_requisicao(quem)
    novo = certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="requisicao", de_novo=True)
    assert novo["chamar"] is True and novo["versao"] == 2
    requisicao_da_compra.escrever({"usuario_id": quem["saude"], "documento_id": novo["documento_id"]}, lambda op, campos: certo(op, **campos))
    lido, partes = documento(quem["saude"], compra)
    assert lido["documento"]["versao"] == 2 and lido["documento"]["estado"] == "pronto" and len(partes) == 7
    de_novo = certo("documento.escrever_parte_de_novo", usuario_id=quem["saude"], processo_id=compra, tipo="requisicao", ordem=3, sobre=next(p["id"] for p in partes.values() if p["ordem"] == 3))
    assert de_novo["chamar"] is True and documento(quem["saude"], compra)[0]["documento"]["estado"] == "escrevendo"
    assert certo("documento.montar", usuario_id=quem["saude"], documento_id=novo["documento_id"]) == {"terminou": True, "parar": False}
    assert documento(quem["saude"], compra)[0]["documento"]["estado"] == "pronto"


def test_o_texto_para_colar_no_sigma_traz_tudo_sem_tabela(com_precos, quem):  # noqa: F811
    texto = requisicao_da_compra.texto_corrido(list(documento(quem["saude"], ate_a_requisicao(quem))[1].values()))
    assert texto.startswith("REQUISIÇÃO DE COMPRA\n\n1. O PEDIDO\n") and "1 | cadeira de rodas | Sem código | 2 | unidade | R$ 10,50 | R$ 21,00" in texto
    assert "[FALTA" not in texto and "(falta o prazo da compra)" in texto


# ---- há dinheiro

def test_o_edital_so_comeca_depois_do_sim_da_ccoaf_com_dia_e_numero(com_precos, quem):  # noqa: F811
    compra = ate_a_ccoaf(quem)
    assert ponto(quem["central"], compra)["falta"] == "Falta a CCOAF dizer se há dinheiro para a compra."
    assert "recusado" in certo("documento.comecar", usuario_id=quem["central"], processo_id=compra, tipo="edital")
    assert "número da resposta da CCOAF" in liberar(quem, compra, "orcamento", "ha_dinheiro")["recusado"]
    amanha = date.fromordinal(HOJE().toordinal() + 1).isoformat()
    assert "ainda não chegou" in liberar(quem, compra, "orcamento", "ha_dinheiro", numero="77/2026", dia=amanha)["recusado"]
    assert "recusado" in andar(quem["saude"], compra, "requisicao", "aprovou", "orcamento")                       # quem registra é o setor de compras
    assert ponto(quem["central"], compra)["momento"] == "orcamento"
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero=" 77/2026 ", dia="2026-12-20")["feito"] is True
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    sim = etapas_da_compra.liberacoes(lida)["orcamento"]
    assert (sim["resposta"], sim["numero"], sim["dia"]) == ("ha_dinheiro", "77/2026", "2026-12-20") and etapas_da_compra.situar(lida)["etapa"] == "edital"
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="77/2026")["feito"] is False                  # o segundo clique


def test_sem_dinheiro_a_requisicao_volta_para_a_secretaria_com_o_motivo(com_precos, quem):  # noqa: F811
    compra = ate_a_ccoaf(quem)
    assert "motivo" in liberar(quem, compra, "orcamento", "nao_ha_dinheiro")["recusado"]
    assert liberar(quem, compra, "orcamento", "nao_ha_dinheiro", motivo="A dotação não tem saldo.", numero="12/2026")["feito"] is True
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    volta = etapas_da_compra.situar(lida)
    assert (volta["etapa"], volta["momento"], volta["vez"], volta["motivo"]) == ("requisicao", "corrigir", "secretaria", "A dotação não tem saldo.")
    assert etapas_da_compra.devolvida_por_quem_libera(lida)["numero"] == "12/2026" and etapas_da_compra.liberacoes(lida) == {}
    assert andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")["feito"] is True


# ---- o parecer e a autorização

def test_o_parecer_com_correcoes_volta_ao_edital_com_o_motivo_e_o_arquivo(com_precos, quem):  # noqa: F811
    compra = ate_o_parecer(quem)
    anexo = {"nome": "parecer 12.pdf", "base64": base64.b64encode(PDF).decode()}
    assert "anexe o parecer" in liberar(quem, compra, "juridico", "favoravel")["recusado"]
    assert liberar(quem, compra, "juridico", "com_correcoes", motivo="Falta o índice que corrige o preço.", numero="12/2026", arquivo=anexo)["feito"] is True
    lida = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    volta, papel = etapas_da_compra.situar(lida), etapas_da_compra.devolvida_por_quem_libera(lida)
    assert (volta["etapa"], volta["momento"], volta["motivo"]) == ("edital", "corrigir", "Falta o índice que corrige o preço.")
    assert lida["papeis"][str(papel["id"])]["arquivo"] == "parecer 12.pdf" and "orcamento" in etapas_da_compra.liberacoes(lida)
    baixado = certo("compra.arquivo", usuario_id=quem["saude"], processo_id=compra, andamento_id=papel["id"])
    assert base64.b64decode(baixado["base64"]) == PDF and baixado["tipo"] == "application/pdf"
    assert certo("compra.arquivo", usuario_id=quem["obras"], processo_id=compra, andamento_id=papel["id"]) is None      # a compra é de outra secretaria
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is True
    assert liberar(quem, compra, "autoridade", "autorizada")["feito"] is False                                       # o parecer novo vem antes
    assert liberar(quem, compra, "juridico", "favoravel", arquivo=anexo)["feito"] is True
    assert ponto(quem["central"], compra)["momento"] == "autoridade"


def test_o_parecer_contrario_tambem_nao_deixa_seguir(com_precos, quem):  # noqa: F811
    compra = ate_o_parecer(quem)
    assert liberar(quem, compra, "juridico", "contrario", motivo="O objeto foi dividido para fugir do pregão.")["feito"] is True
    lida = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    assert etapas_da_compra.situar(lida)["etapa"] == "edital" and etapas_da_compra.devolvida_por_quem_libera(lida)["resposta"] == "contrario"


@pytest.mark.parametrize(("arquivo", "frase"), [
    ({"nome": "parecer.pdf", "base64": base64.b64encode(b"MZ programa").decode()}, "PDF ou uma foto"), ({"nome": "parecer.pdf", "base64": "@@"}, "não chegou inteiro"),
    ({"nome": "", "base64": base64.b64encode(PDF).decode()}, "PDF ou uma foto"), ({"nome": "p.pdf", "base64": base64.b64encode(PDF + b"0" * 4_000_000).decode()}, "4 MB")])
def test_o_arquivo_que_nao_serve_e_recusado(arquivo, frase):
    with pytest.raises(liberacoes_da_compra.LiberacaoInvalida, match=frase):
        liberacoes_da_compra.ler_arquivo(arquivo)


# ---- o pronto para publicar

def test_o_fim_pede_so_os_numeros_e_refaz_a_data_da_disputa(com_precos, quem):  # noqa: F811
    compra = ate_o_parecer(quem)
    assert "ainda não saíram" in certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos=NUMEROS)["recusado"]
    assert liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")["feito"] and liberar(quem, compra, "autoridade", "autorizada")["feito"]
    agora = ponto(quem["central"], compra)
    assert (agora["etapa"], agora["numero"], agora["momento"], agora["vez"]) == ("pronto", 9, "numeros", "compras")
    assert "compras" in certo("compra.deixar_pronta", usuario_id=quem["saude"], processo_id=compra, campos=NUMEROS)["recusado"]
    falta = certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos={k: v for k, v in NUMEROS.items() if k not in ("processo_no_sei", "numero_do_pregao")})
    assert falta["recusado"] == "falta preencher o número do pregão, o número do processo no SEI"
    assert "o nome do pregoeiro" in certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos={**NUMEROS, "pregoeiro": ""})["recusado"]
    r = certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos=NUMEROS)
    disputa = regras_do_edital.calendario(HOJE(), "material").disputa
    assert r["feito"] is True and r["dia_da_disputa"] == disputa.isoformat() and r["situacao"]["momento"] == "pronto"
    capa = documento(quem["central"], compra, "edital")[1]["capa"]
    assert "EDITAL DE LICITAÇÃO Nº 15/2027\nPROCESSO LICITATÓRIO Nº 201/2027\nPREGÃO ELETRÔNICO Nº 9/2027\nPregoeiro(a): Pregoeira de Teste" in capa["texto"]
    assert f"no dia {disputa:%d/%m/%Y}, às" in capa["texto"] and "[FALTA" not in capa["texto"]
    linhas = dict(capa["quadros"][0]["linhas"])
    assert linhas["Abertura das propostas e sessão de lances"].startswith(f"{disputa:%d/%m/%Y}") and "prevista" not in linhas["Divulgação no Portal Nacional de Contratações Públicas"]
    assert "nº 201/2027" in documento(quem["central"], compra, "minuta_do_contrato")[1]["capa"]["texto"]
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert lida["campos"]["pedido"]["processo_no_sei"] == NUMEROS["processo_no_sei"] and lida["campos"]["pronto"]["numero_do_edital"] == "15/2027"


def test_mudar_um_numero_depois_troca_so_as_linhas_dele(com_precos, quem):  # noqa: F811
    compra, central = ate_os_numeros(quem), quem["central"]
    certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos=NUMEROS)
    assert certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos=NUMEROS)["feito"] is False          # nada mudou
    minimo = regras_do_edital.calendario(HOJE(), "material").disputa
    cedo = regras_do_edital.somar_dias_uteis(minimo, -1).isoformat()
    assert "não pode abrir antes" in certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos={**NUMEROS, "dia_da_disputa": cedo})["recusado"]
    depois = regras_do_edital.somar_dias_uteis(minimo, 3)
    assert certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos={**NUMEROS, "numero_do_processo": "202/2027", "dia_da_disputa": depois.isoformat()})["feito"] is True
    capa = documento(central, compra, "edital")[1]["capa"]
    assert "PROCESSO LICITATÓRIO Nº 202/2027" in capa["texto"] and "EDITAL DE LICITAÇÃO Nº 15/2027" in capa["texto"] and f"{depois:%d/%m/%Y}" in capa["texto"]
    assert "nº 202/2027" in documento(central, compra, "minuta_do_contrato")[1]["capa"]["texto"]


def test_trocar_um_numero_nao_muda_o_texto_aprovado(com_precos, quem):  # noqa: F811
    """Os números cabem por acaso dentro do decreto, do valor e do prazo, e o dia da disputa é igual a outro dia do texto. Só os lugares reservados mudam (Decisões 328 e 329)."""
    central, minimo = quem["central"], regras_do_edital.calendario(HOJE(), "material").disputa
    corpo = (f"Este edital segue o Decreto Municipal 11/2027 e a Portaria 21/2027. O valor estimado deste processo é de R$ 1.100,00 e a entrega no processo leva 10 dias.\n"
             f"O pregão segue a Lei 14.133/2021, artigo 3, e a visita ao local é até {minimo:%d/%m/%Y}. O SEI guarda o processo por 26 anos.")
    capa = CAPA + f"\n\nEste edital segue o Decreto Municipal 11/2027, e o processo leva 10 dias. A visita ao local é até {minimo:%d/%m/%Y}."
    compra = ate_os_numeros(quem, capa=capa, corpo=corpo, minuta="Contrato do processo nº [FALTA: o número do processo], com entrega em [FALTA: o endereço da entrega], até 10 dias depois do pedido no processo.")
    antes = {"numero_do_edital": "1/2027", "numero_do_processo": "10", "numero_do_pregao": "3", "processo_no_sei": "26", "pregoeiro": "Ana"}
    assert certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos=antes, faltas={"o endereço da entrega": "Rua 10, edital 1/2027"})["feito"] is True
    outro_dia = regras_do_edital.somar_dias_uteis(minimo, 3)
    for edital, processo in (("2/2027", "12"), ("3/2027", "2027")):
        depois = {"numero_do_edital": edital, "numero_do_processo": processo, "numero_do_pregao": "4", "processo_no_sei": "27", "pregoeiro": "Bia", "dia_da_disputa": outro_dia.isoformat()}
        assert certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos=depois)["feito"] is True
        do_edital, da_minuta = documento(central, compra, "edital")[1], documento(central, compra, "minuta_do_contrato")[1]
        assert do_edital["disputa"]["texto"] == corpo and da_minuta["clausulas"]["texto"] == corpo
        assert da_minuta["capa"]["texto"] == f"Contrato do processo nº {processo}, com entrega em Rua 10, edital 1/2027, até 10 dias depois do pedido no processo."
        assert do_edital["capa"]["texto"] == (f"EDITAL DE LICITAÇÃO Nº {edital}\nPROCESSO LICITATÓRIO Nº {processo}\nPREGÃO ELETRÔNICO Nº 4\nPregoeiro(a): Bia\n\nO Município torna pública a abertura, no dia "
                                              f"{outro_dia:%d/%m/%Y}, às 09h30min, da licitação na modalidade pregão eletrônico.\n\nEste edital segue o Decreto Municipal 11/2027, e o processo leva 10 dias. "
                                              f"A visita ao local é até {minimo:%d/%m/%Y}.")
        assert dict(do_edital["capa"]["quadros"][0]["linhas"])["Abertura das propostas e sessão de lances"].startswith(f"{outro_dia:%d/%m/%Y}")
        assert ponto(central, compra)["momento"] == "pronto"
    assert certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos=depois)["feito"] is False


def test_o_numero_ja_escrito_na_capa_muda_so_na_linha_dele(com_precos, quem):  # noqa: F811
    """A pessoa pode escrever o número na capa antes do parecer. A linha da capa é o lugar do número, e quem cita o número no meio do texto fica como foi aprovado."""
    capa = CAPA.replace("[FALTA: o número do edital]", "88/2027") + "\n\nEste edital troca o Edital 88/2027."
    compra, central = ate_os_numeros(quem, capa=capa, corpo="Este edital segue o anexo do Edital 88/2027."), quem["central"]
    certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos={**NUMEROS, "numero_do_edital": "89/2027"})
    do_edital = documento(central, compra, "edital")[1]
    assert do_edital["capa"]["texto"].startswith("EDITAL DE LICITAÇÃO Nº 89/2027\n") and do_edital["capa"]["texto"].endswith("Este edital troca o Edital 88/2027.")
    assert do_edital["disputa"]["texto"] == "Este edital segue o anexo do Edital 88/2027."


DO_EDITAL, DO_PROCESSO, DO_PREGAO = CAPA.split("\n")[:3]
JEITOS_DE_ESCREVER = [          # o campo, a linha da capa que o programa escreveu, e como a pessoa a escreveu antes do parecer
    ("numero_do_edital", DO_EDITAL, "EDITAL DE LICITAÇÃO Nº 10/2027, conforme o processo do SEI"),
    ("numero_do_edital", DO_EDITAL, "EDITAL DE LICITAÇÃO Nº 10/2027 da Secretaria Municipal de Saúde"),
    ("numero_do_edital", DO_EDITAL, "EDITAL NÚMERO 10/2027"),
    ("numero_do_edital", DO_EDITAL, "EDITAL DE LICITAÇÃO: 10/2027"),
    ("numero_do_edital", DO_EDITAL, "EDITAL DE LICITAÇÃO Nº 10/2027 – NA MODALIDADE PREGÃO"),
    ("numero_do_processo", DO_PROCESSO, "PROCESSO LICITATÓRIO Nº 10/2027, PAC 5/2027"),
    ("numero_do_processo", DO_PROCESSO, "PROCESSO ADMINISTRATIVO Nº 10/2027"),
    ("numero_do_pregao", DO_PREGAO, "PREGÃO ELETRÔNICO SRP Nº 10/2027"),
    ("numero_do_pregao", DO_PREGAO, "PREGÃO ELETRÔNICO PARA REGISTRO DE PREÇOS Nº 10/2027"),
    ("numero_do_pregao", DO_PREGAO, "PREGÃO ELETRÔNICO Nº 90.010/2027"),
    ("numero_do_pregao", f"{DO_PROCESSO}\n{DO_PREGAO}", "PROCESSO LICITATÓRIO Nº 77/2027 - PREGÃO ELETRÔNICO Nº 10/2027"),
    ("numero_do_pregao", DO_PREGAO, "PREGÃO ELETRÔNICO – ABERTURA: 01/02/2027\nPREGÃO ELETRÔNICO Nº 10/2027"),
]


@pytest.mark.parametrize("campo, de, para", JEITOS_DE_ESCREVER, ids=[p[:44] for _, _, p in JEITOS_DE_ESCREVER])
def test_o_numero_da_capa_muda_do_jeito_que_a_pessoa_o_escreveu(campo, de, para):
    """A tela dizia "O edital está pronto para publicar" com o número novo, e a capa ficava com o velho. Só o número muda: o resto da linha é da pessoa."""
    corpo = "\n\nObjeto: compra de cadeiras, no lugar do Edital 10/2027 e do Pregão Eletrônico nº 10/2027."
    capa, velho = {"chave": "capa", "texto": CAPA.replace(de, para) + corpo, "quadros": []}, "90.010/2027" if "90.010" in para else "10/2027"
    assert regras_da_publicacao.ja_digitados([capa])[campo] == velho, "o campo vem preenchido com o que ela já escreveu"
    contado = regras_do_edital.calendario(date(2026, 12, 28), "material")
    pronta = regras_da_publicacao.preencher(capa, {campo: "55/2027"}, contado)["texto"]
    como_ela_escreveu = para if velho not in para else para[:para.rindex(velho)] + "55/2027" + para[para.rindex(velho) + len(velho):]
    assert como_ela_escreveu in pronta and pronta.endswith(corpo)
    assert regras_da_publicacao.preencher({**capa, "texto": pronta}, {campo: "56/2027"}, contado)["texto"] == pronta.replace("55/2027", "56/2027"), "trocar de novo também vale"


def test_o_numero_da_capa_escrito_de_outro_jeito_muda_no_edital_guardado(com_precos, quem):  # noqa: F811
    capa = CAPA.replace(DO_EDITAL, "EDITAL NÚMERO 10/2027 da Secretaria Municipal de Saúde").replace(f"{DO_PROCESSO}\n{DO_PREGAO}", "PROCESSO ADMINISTRATIVO Nº 77/2027 - PREGÃO ELETRÔNICO SRP Nº 10/2027")
    compra, central = ate_os_numeros(quem, capa=capa), quem["central"]
    certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos=NUMEROS)
    texto = documento(central, compra, "edital")[1]["capa"]["texto"]
    assert texto.startswith("EDITAL NÚMERO 15/2027 da Secretaria Municipal de Saúde\nPROCESSO ADMINISTRATIVO Nº 201/2027 - PREGÃO ELETRÔNICO SRP Nº 9/2027\n") and "10/2027" not in texto


@pytest.mark.parametrize("de, etapa", [("orcamento", "requisicao"), ("juridico", "aprovacoes"), ("autoridade", "aprovacoes")])
def test_nenhuma_liberacao_entra_sem_o_que_veio_no_papel(com_precos, quem, de, etapa):  # noqa: F811
    """O envio direto pela página da compra registrava o sim, com o dia de hoje, sem número, texto nem arquivo."""
    compra = ate_a_ccoaf(quem) if de == "orcamento" else ate_o_parecer(quem)
    if de == "autoridade":
        liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")
    antes = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    for acao, motivo in (("aprovou", {}), ("devolveu", {"motivo": "Falta algo."})):
        assert "página das três liberações" in andar(quem["central"], compra, etapa, acao, de, **motivo)["recusado"]
        assert "recusado" in andar(quem["central"], compra, etapa, acao, de, **motivo, liberacao={})
    sim = next(r for r, a in liberacoes_da_compra.RESPOSTAS[de].items() if a == "aprovou")
    assert "o dia da resposta" in andar(quem["central"], compra, etapa, "aprovou", de, liberacao={"resposta": sim})["recusado"]
    depois = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    assert depois["andamentos"] == antes["andamentos"] and ponto(quem["central"], compra)["momento"] == de


def test_sem_os_numeros_a_compra_nao_sai_do_pronto_para_publicar(com_precos, quem):  # noqa: F811
    """Um movimento solto levava a compra para a etapa seguinte sem os números, e apagar o do SEI deixava pronta uma compra sem ele."""
    compra, central = ate_os_numeros(quem), quem["central"]
    r = chamar("processo.avancar", usuario_id=central, processo_id=compra, para_etapa="vencedor")
    assert r["ok"] is False and "numeros do edital" in r["erro"] and ponto(central, compra)["momento"] == "numeros"
    certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos=NUMEROS)
    for valor in ("", "27.0.1"):
        assert "Pronto para publicar" in certo("compra.anotar", usuario_id=quem["saude"], processo_id=compra, etapa="pedido", campos={"processo_no_sei": valor})["recusado"]
    assert certo("compra.ler", usuario_id=central, processo_id=compra)["campos"]["pedido"]["processo_no_sei"] == NUMEROS["processo_no_sei"]
    assert certo("processo.avancar", usuario_id=central, processo_id=compra, para_etapa="vencedor")["etapa"] == "vencedor"


def test_a_falta_de_cada_nome_vai_para_o_campo_dela():
    nomes = {"o número do edital": "numero_do_edital", "o número do processo": "numero_do_processo", "o número da concorrência": "numero_do_pregao", "o número do processo no SEI": "processo_no_sei",
             "o nome do pregoeiro": "pregoeiro", "a data da sessão": "dia_da_disputa", "o endereço da entrega": None}
    assert {n: regras_da_publicacao.campo_da_falta(n) for n in nomes} == nomes
    escrita = [{"chave": "capa", "texto": CAPA.replace("[FALTA: o número do edital]", "88/2027").replace("[FALTA: o nome do pregoeiro]", "Ana")}]
    assert regras_da_publicacao.ja_digitados(escrita) == {"numero_do_edital": "88/2027", "pregoeiro": "Ana"}


def test_quem_registrou_e_em_nome_de_quem_fica_em_cada_passo(com_precos, quem):  # noqa: F811
    compra = ate_os_numeros(quem)
    lida = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    ditos = [(a["por"], a["acao"], lida["pessoas"][str(a["usuario_id"])]["nome"], bool(re.fullmatch(r"\d{4}-\d\d-\d\d", a["dia"] or ""))) for a in lida["andamentos"]]
    assert ditos[-6:] == [("secretaria", "enviou", "Sara Saúde", False), ("compras", "aprovou", "Carla Central", False), ("orcamento", "aprovou", "Carla Central", True),
                          ("compras", "enviou", "Carla Central", False), ("juridico", "aprovou", "Carla Central", True), ("autoridade", "aprovou", "Carla Central", True)]


def test_o_banco_so_deixa_anexar_na_liberacao_que_a_pessoa_registrou(com_precos, banco, quem):  # noqa: F811
    compra = ate_o_parecer(quem)
    liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")
    qual = etapas_da_compra.liberacoes(certo("compra.ler", usuario_id=quem["central"], processo_id=compra))["juridico"]["id"]
    anexa = "INSERT INTO arquivo_da_liberacao (andamento_id, processo_id, nome, tipo, arquivo) VALUES (%s, %s, 'parecer.pdf', 'application/pdf', %s)"
    for pessoa in ("saude", "obras"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), acesso.acao_do_usuario(banco, quem[pessoa]) as a:
            a.execute(anexa, (qual, compra, PDF))
    with acesso.acao_do_usuario(banco, quem["central"]) as a:
        a.execute(anexa, (qual, compra, PDF))
    with acesso.visao_do_usuario(banco, quem["obras"]) as v:
        assert v.execute("SELECT count(*) AS n FROM arquivo_da_liberacao").fetchone()["n"] == 0
    with pytest.raises(psycopg.errors.CheckViolation), acesso.acao_do_usuario(banco, quem["central"]) as a:        # a resposta tem de ser de quem libera
        a.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, resposta, dia, usuario_id, feito_em) VALUES (%s, 'aprovacoes', 'aprovou', 'juridico', 'ha_dinheiro', '2026-12-27', %s, 'x')",
                  (compra, quem["central"]))


def test_a_limpeza_do_dado_de_teste_leva_o_arquivo_do_parecer(com_precos, banco, quem, monkeypatch):  # noqa: F811
    acesso.criar_usuario(banco, prefeitura="contagem", email="prova@teste.invalid", nome="Prova", papel="central", senha_clara=SENHA)
    prova = certo("acesso.entrar", email="prova@teste.invalid", chave=SENHA)["usuario"]["id"]
    da_prova = {"saude": prova, "central": prova, "obras": quem["obras"]}
    compra = ate_o_parecer(da_prova)
    liberar(da_prova, compra, "juridico", "favoravel", arquivo={"nome": "parecer.pdf", "base64": base64.b64encode(PDF).decode()})
    assert banco.execute("SELECT count(*) AS n FROM arquivo_da_liberacao").fetchone()["n"] == 1
    certo("dado_de_teste.apagar")
    assert banco.execute("SELECT count(*) AS n FROM arquivo_da_liberacao").fetchone()["n"] == 0


def _para_a_previsao(total="1200.00", **pedido):
    return {"processo": {"secretaria": "Secretaria Municipal de Saúde", "titulo": "Pedido de papel A4", "referencia": "PED-2027-1", "criado_em": "2027-01-04T10:00:00", "aberta_pelo_central": False,
                         "aberta_por": "Sara Saúde"}, "campos": {}, "precos": {"total": total, "itens": []}, "itens": [], "pedido": pedido}


@pytest.mark.parametrize("no_termo, meses", [("O contrato terá vigência de 12 (doze) meses, contados da assinatura.", 12), ("O prazo do contrato é de 90 dias.", 3), ("A vigência será de 1 ano.", 12),
                                             ("A garantia é de 12 meses.", None), ("", None)])
def test_o_prazo_do_contrato_sai_do_termo(no_termo, meses):
    assert previsao_de_recursos.meses_do_contrato([{"texto": "Objeto."}, {"texto": no_termo}]) == meses


def test_a_previsao_usa_o_formulario_do_ano_so_ou_o_de_mais_de_um_ano():
    termo = lambda t: [{"texto": f"{t} A despesa corre pela dotação 1113.10.302.0039.2054.33903000 - fonte 1500000."}]  # noqa: E731
    compra, hoje = _para_a_previsao(), date(2027, 1, 4)
    texto, quadros = previsao_de_recursos.montar(compra, termo(""), verba_da_compra.MARCA, "Sara Saúde", hoje)
    assert "anexo III do decreto" in texto and "[FALTA: o prazo do contrato" in texto and quadros == [] and f"Dotação orçamentária: {verba_da_compra.MARCA}." in texto
    # três meses a partir de fevereiro acabam no mesmo ano
    texto, quadros = previsao_de_recursos.montar(compra, termo("A vigência é de 3 meses."), verba_da_compra.MARCA, "Sara Saúde", hoje)
    assert "anexo III do decreto" in texto and "FALTA" not in texto and quadros == [] and "sem impacto nos exercícios seguintes" in texto and "R$ 1.200,00 (mil e duzentos reais)" in texto
    # doze meses passam de 31 de dezembro: o valor se divide pelos meses, e a soma dos anos é o total
    texto, quadros = previsao_de_recursos.montar(compra, termo("A vigência é de 12 meses."), verba_da_compra.MARCA, "Sara Saúde", hoje)
    assert "anexo IV do decreto" in texto and "começa em fevereiro de 2027" in texto and "São 11 meses em 2027 e 1 mês em 2028" in texto and "artigos 16 e 17 da Lei Complementar 101/2000" in texto
    assert quadros[0]["linhas"] == [["Exercício corrente", "2027", "R$ 1.100,00"], ["1º exercício seguinte", "2028", "R$ 100,00"]]
    # em dezembro, o contrato só começa no ano seguinte
    assert "anexo IV do decreto" in previsao_de_recursos.montar(compra, termo("A vigência é de 3 meses."), "", "Sara Saúde", date(2026, 12, 27))[0]
    assert sum(v for _, _, v in previsao_de_recursos.por_ano(Decimal("100.01"), 25, hoje)) == Decimal("100.01")


def test_a_dotacao_do_pedido_entra_na_previsao_e_o_que_ninguem_confirmou_sai_marcado():
    valor = {"codigo": "1131.10.301.0016.2054.33903000", "unidade": "Fundo de Saúde", "acao": "2054", "nome_da_acao": "Atenção básica", "natureza": "material de consumo", "fonte": "1500", "ano": 2027}
    entrega = {"texto": "A entrega será de uma vez.", "origem": "Pedido", "confirmado": True, "por": 3}
    guardadas = requisicao_da_compra.partes(_para_a_previsao(dotacao={**valor, "texto": "x", "confirmado": False}, entrega=entrega), [], [{"texto": "A vigência é de 12 meses."}])
    assert "2054" not in str(guardadas), "a requisição guarda a marca, e nunca o código"
    partes = {p["chave"]: verba_da_compra.parte_na_tela(p, {"valor": valor, "confirmado": False}) for p in guardadas}
    assert partes["previsao"]["quadros"][0]["linhas"] == [["Fundo de Saúde", "2054 Atenção básica", "material de consumo", "1500"]]
    assert "A dotação sugerida pelo sistema para a despesa é a 1131.10.301.0016.2054.33903000.1500 (Atenção básica, material de consumo). A secretaria ainda não confirmou. [FALTA: confirmar a dotação]" in partes["dinheiro"]["texto"]
    assert partes["responsavel"]["texto"].endswith("Entrega: A entrega será de uma vez.")
    prontas = list(partes.values())
    assert "PREVISÃO" not in requisicao_da_compra.texto_corrido(prontas) and requisicao_da_compra.previsao_corrida(prontas).startswith("PREVISÃO DE RECURSOS ORÇAMENTÁRIOS\n\nFormulário do anexo IV")
    previsao = verba_da_compra.parte_na_tela(guardadas[-1], {"valor": {"registro_de_precos": True}, "confirmado": True})
    assert "Dotação orçamentária: a ser indicada na formalização de cada contrato (Decreto Municipal 846/2023, artigo 18)." in previsao["texto"] and "FALTA" not in previsao["texto"] and len(previsao["quadros"]) == 1


def test_o_nome_que_a_aprovacao_gravou_nao_vira_o_responsavel_da_requisicao(quem):
    """A compra aberta pelo setor de compras não tem responsável da secretaria, e a requisição tem de dizer isso. A aprovação do estudo, dos preços e do termo grava em cada etapa o nome
    de quem enviou, para o documento aprovado não mudar, e esse nome não é o que a requisição pede."""
    central = quem["central"]
    compra = abrir(central, "saude")
    ate(central, central, compra, "requisicao")
    lida = certo("compra.ler", usuario_id=central, processo_id=compra)
    do_termo = lida["campos"]["termo-de-referencia"]["responsavel"]

    def texto():
        partes = certo("documento.ler", usuario_id=central, processo_id=compra, tipo="requisicao")["partes"]
        return " ".join(p["texto"] or "" for p in partes)
    assert do_termo and "Responsável: [FALTA: o responsável na secretaria]" in texto() and f"Responsável: {do_termo}" not in texto()
    certo("compra.anotar", usuario_id=central, processo_id=compra, etapa="requisicao", campos={"responsavel": "Rosa da Saúde"})
    assert "Responsável: Rosa da Saúde" in texto()


def test_a_ultima_etapa_recebe_responsavel_e_prazo_ate_os_numeros_serem_gravados(quem):
    central = quem["central"]
    compra = abrir(quem["saude"])
    ate(quem["saude"], central, compra, "pronto")
    anotar = lambda **campos: certo("compra.anotar", usuario_id=central, processo_id=compra, etapa="pronto", campos=campos)  # noqa: E731
    assert ponto(central, compra)["momento"] == "numeros"
    assert sorted(anotar(responsavel="Carla", prazo="2027-02-01")["mudaram"]) == ["prazo", "responsavel"]
    assert "já acabou" in certo("compra.anotar", usuario_id=central, processo_id=compra, etapa="edital", campos={"prazo": "2027-02-01"})["recusado"]
    certo("compra.deixar_pronta", usuario_id=central, processo_id=compra, campos=NUMEROS)
    assert ponto(central, compra)["momento"] == "pronto"
    assert "já acabou" in anotar(responsavel="Outra")["recusado"] and "já acabou" in anotar(prazo="2027-03-01")["recusado"]


def test_a_etapa_que_acabou_recusa_o_responsavel_e_o_prazo_da_pagina_que_ficou_aberta(com_precos, quem, site):  # noqa: F811
    """A página ficou aberta, outra pessoa aprovou o estudo, e o Salvar trocava o nome da etapa que já tinha acabado."""
    compra = ate_a_ccoaf(quem)
    antes = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)["campos"]
    for pessoa in ("saude", "central"):
        r = site.abre(pessoa, "/compra", campos={"processo": str(compra), "acao": "anotar", "etapa": "estudo-tecnico", "responsavel": "Outro Nome", "prazo": "15/01/2027"})
        assert r["statusCode"] == 400 and "a etapa Estudo técnico já acabou" in html.unescape(r["body"])
    r = site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "anotar", "etapa": "requisicao", "responsavel": "Outro Nome"})
    assert r["statusCode"] == 400 and "a requisição já foi aprovada" in html.unescape(r["body"])
    assert certo("compra.ler", usuario_id=quem["central"], processo_id=compra)["campos"] == antes, "nada foi gravado"
    for etapa, campos in (("requisicao", {"prazo": "15/01/2027"}), ("edital", {"responsavel": "Otto", "prazo": "20/01/2027"}), ("pedido", {"processo_no_sei": "26.0.1"})):
        assert site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "anotar", "etapa": etapa, **campos})["statusCode"] == 303, etapa
