"""As peças da escrita nova juntas: a compra vai do pedido ao termo aprovado, com o texto que nasce sozinho, a entrada do sistema, a resposta que entra no texto e a forma que muda (31/12/2026).

Quem escreve aqui é inventado, e faz só o que contato/escrita_da_compra.py pede a QUEM GRAVA. Por isso a prova vale para as duas versões do programa que escreve. O navegador fica em
tests/test_perguntas_no_navegador.py."""
from __future__ import annotations

import pytest

from contato import escrita_da_compra as escrita
from contato import tela_do_documento
from contato.escrita_da_compra import ESTUDO, TERMO
from tests.test_compra_em_andamento import abrir, banco, certo, escolher, piloto, quem  # noqa: F401
from tests.test_entrada_da_escrita import completa
from tests.test_forma_da_compra import _banco_do_teste, mudar, onde  # noqa: F401
from tests.test_nascimento_do_documento import DELA, conferir_precos, corrigir, documento, enviar_e_aprovar, ligada, no_estudo, no_termo, quantos, uma_ligada  # noqa: F401
from tests.test_nascimento_do_documento import gravar as gravar_simples
from tests.test_resposta_no_documento import responde

TEXTO = """1. OBJETO

1.1. A compra é por {forma}. A troca do produto sai em até 5 (cinco) dias úteis (sugestão: é o prazo mais comum em compras de Contagem).

2. CONTA DA QUANTIDADE

2.1. A unidade usa [ABERTO 1: cadeiras por mês] por mês.

3. PRAZO

3.1. O prazo é de 30 dias.
"""
DO_TERMO = "\n4. GESTÃO DO CONTRATO\n\n4.1. Fiscal: [ABERTO 2: nome do fiscal].\n"
LISTA = "1. Quantas cadeiras por mês? (a) 40 {cadeiras por mês = 40} (b) outra quantidade\n"
LISTA_DO_TERMO = LISTA + "2. Quem é o fiscal do contrato?\n"


def escrever(usuario, compra, novo):
    """O caminho de quem escreve, da entrada do sistema ao documento terminado."""
    tipo, dele = novo["tipo"], {"usuario_id": usuario, "documento_id": novo["documento_id"]}
    pacote = certo("documento.entrada", usuario_id=usuario, processo_id=compra, tipo=tipo)
    texto = TEXTO.format(forma=pacote["entrada"]["forma_da_compra"].partition(" [")[0]) + (DO_TERMO if tipo == TERMO else "")
    feitas = pacote["perguntas_do_estudo"] if tipo == TERMO else []
    e = escrita.converter({tipo: texto}, LISTA_DO_TERMO if tipo == TERMO else LISTA, ja_feitas=feitas)[tipo]
    e = escrita.com_respostas(escrita.no_limite(e, ja_na_compra=len(feitas)), pacote["respostas"])
    certo("documento.partes", **dele, redator="Versão de teste", partes=escrita.lista_das_partes(e))
    for p in escrita.partes_prontas(e):
        certo("documento.gravar_parte", **dele, ordem=p["ordem"], estado="escrevendo")
        certo("documento.gravar_parte", **dele, **p)
    certo("documento.guardar_ficha", **dele, ficha=escrita.na_ficha(certo("documento.ler_ficha", usuario_id=usuario, processo_id=compra)["ficha"], tipo, e))
    assert certo("documento.terminar", **dele)["terminou"] is True


def faltam(lido):
    return [p["texto"] for p in lido["documento"]["escrita"]["perguntas"] if not p["respondida"]]


def test_do_pedido_ao_termo_aprovado_a_resposta_atravessa_os_documentos_e_a_troca_da_forma(quem, ligada):  # noqa: F811
    compra, estudo = no_estudo(quem)
    escrever(quem["saude"], compra, estudo)
    lido = documento(quem["saude"], compra, ESTUDO)
    assert "A compra é por pregão eletrônico" in lido["partes"][0]["texto"] and "sugest" not in lido["partes"][0]["texto"] and faltam(lido) == ["Quantas cadeiras por mês?"]
    responde(quem, compra, lido["documento"]["escrita"]["perguntas"][0]["id"], opcao=0)
    enviar_e_aprovar(quem, compra, "estudo-tecnico")
    termo = enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"]
    escrever(quem["central"], compra, termo)
    lido = documento(quem["saude"], compra, TERMO)
    # o que foi respondido no estudo já está no termo, e só a pergunta nova aparece
    assert lido["partes"][1]["texto"] == "2.1. A unidade usa 40 por mês." and faltam(lido) == ["Quem é o fiscal do contrato?"]
    fiscal = lido["documento"]["escrita"]["perguntas"][-1]
    responde(quem, compra, fiscal["id"], {fiscal["campos"][0]["id"]: "Pessoa de Teste"}, tipo=TERMO)
    corrigir(quem["saude"], compra, TERMO, 3)
    # a forma muda, e o texto acompanha: a resposta e a parte corrigida à mão continuam, e nada é perguntado de novo
    novo = mudar(quem["saude"], compra, "compra_por_ata", "Ata 12/2026")["escrever"]
    escrever(quem["saude"], compra, novo)
    lido = documento(quem["saude"], compra, TERMO)
    textos = [p["texto"] for p in lido["partes"]]
    assert "A compra é por compra por ata de registro de preços" in textos[0] and textos[1:] == ["2.1. A unidade usa 40 por mês.", DELA, "4.1. Fiscal: Pessoa de Teste."] and not faltam(lido)
    # e a resposta que veio do estudo ainda muda no termo
    cadeiras = next(p for p in lido["documento"]["escrita"]["perguntas"] if p["texto"] == "Quantas cadeiras por mês?")
    responde(quem, compra, cadeiras["id"], {cadeiras["campos"][0]["id"]: "55"}, opcao=1, tipo=TERMO)
    assert documento(quem["saude"], compra, TERMO)["partes"][1]["texto"] == "2.1. A unidade usa 55 por mês."
    aviso = tela_do_documento._reescrito(lido["documento"], lido["partes"], "pronto")
    assert "escreveu este documento de novo, porque a forma da compra mudou." in aviso and "O que foi corrigido à mão continua" in aviso
    enviar_e_aprovar(quem, compra, "termo-de-referencia")
    assert onde(quem["saude"], compra) == ("requisicao", "conferir")


def test_quem_so_confirma_a_forma_que_ja_valia_nao_faz_o_termo_aprovado_voltar(quem, uma_ligada, banco):  # noqa: F811
    compra, termo = no_termo(quem)
    gravar_simples(quem["central"], termo)
    enviar_e_aprovar(quem, compra, "termo-de-referencia")
    # a forma estava gravada pelo sistema, e não por uma pessoa
    banco.execute("UPDATE campo_da_compra SET campo = 'forma_do_sistema' WHERE processo_id = %s AND campo = 'forma_da_compra'", (compra,))
    banco.commit()
    antes, versoes = onde(quem["saude"], compra), quantos(banco)
    assert "escrever" not in mudar(quem["saude"], compra, "licitacao") and (onde(quem["saude"], compra), quantos(banco)) == (antes, versoes)


@pytest.mark.parametrize("estado,fora,diz,cala", [
    ("pronto", [], "porque o pedido mudou.", "corrigi"), ("devolvido", [], "", "mudou"),
    ("devolvido", [{"titulo": "Sanções", "texto": "O que ela <escreveu>."}], "O que ela &lt;escreveu&gt;.", "continua")])
def test_a_pagina_avisa_que_o_texto_e_novo_e_mostra_a_parte_da_pessoa_que_saiu(estado, fora, diz, cala):
    aviso = tela_do_documento._reescrito({"reescrito": {"porque": "o pedido mudou", "fora": fora}}, [{"por": "sistema"}], estado)
    assert diz in aviso and cala not in aviso and bool(aviso) is bool(diz)
    assert tela_do_documento._reescrito({}, [], estado) == ""


def test_na_emergencia_o_termo_nasce_sem_estudo_e_sem_pedir_a_aprovacao_da_justificativa(quem, uma_ligada, banco):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    mudar(quem["saude"], compra, "emergencia", "A chuva derrubou o telhado da unidade.")
    completa(banco, quem["saude"], compra)
    conferir_precos(quem["saude"], compra)
    escolher(quem["saude"], compra)
    assert onde(quem["saude"], compra)[0] == "pesquisa-de-precos"
    termo = enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"]
    assert termo["tipo"] == TERMO and termo["porque"] == ""
    entrada = certo("documento.entrada", usuario_id=quem["saude"], processo_id=compra, tipo=TERMO)["entrada"]
    assert "não feito, porque a compra é de emergência. A aprovação da justificativa não se aplica" in str(entrada) and entrada["documento_pedido"] == "termo"
