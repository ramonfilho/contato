"""A saída das contas do teste (Decisão 302): aviso sete dias antes, só com a confirmação, só do trigésimo dia em diante e nunca com contrato assinado."""
import datetime as dt

import psycopg
import pytest

from contato import dados_do_teste, tela_dos_dados_do_teste
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco, confere_agendados
from tests.test_apagar_conta import NOME, _tudo, compra, pessoa  # noqa: F401 - a compra com o nome da pessoa em todo lugar
from tests.test_registro_de_acesso import _id, _pede, con  # noqa: F401 - a mesma prefeitura de teste

HOJE = dt.datetime.now(tela.FUSO_DO_BRASIL).date()


@pytest.fixture
def bring(con):  # noqa: F811
    con.execute("UPDATE usuario SET ve_custo = TRUE WHERE id = %s", (_id(con, "central"),))
    return con


def _grava(con, acao, dias=0, **mais):  # noqa: F811
    return _pede(con, "/dados-do-teste", "central", "POST", {"acao": acao, "dia": (HOJE - dt.timedelta(days=dias)).strftime("%d/%m/%Y"), **mais})


def _rotina(con, emails):  # noqa: F811
    return confere_agendados.do_dia_do_piloto("banco", lambda a, c: emails.append((a, c)), lambda f, e: {"ok": True, "resultado": compras_banco.executar(con, e.pop("op"), e)})


def _contas_vivas(con):  # noqa: F811
    return con.execute("SELECT count(*) AS n FROM usuario WHERE apagada_em IS NULL").fetchone()["n"]


def test_o_aviso_sai_uma_vez_so_sete_dias_antes_com_a_lista_e_nada_sai_sozinho(bring, pessoa, compra):  # noqa: F811
    emails, antes = [], _contas_vivas(bring)
    assert _grava(bring, "terminou", dias=22)["statusCode"] == 303 and _rotina(bring, emails)["avisos_do_teste"] == 0
    assert _grava(bring, "terminou", dias=23)["statusCode"] == 303 and _rotina(bring, emails)["avisos_do_teste"] == 1
    assert _rotina(bring, emails)["avisos_do_teste"] == 0 and len(emails) == 1
    assunto, corpo = emails[0]
    assert (HOJE + dt.timedelta(days=7)).strftime("%d/%m/%Y") in assunto and NOME in corpo and "central" not in corpo and "Nada sai sozinho" in corpo
    assert _contas_vivas(bring) == antes


def test_com_a_palavra_e_no_dia_certo_saem_as_contas_e_os_nomes_e_as_compras_ficam(bring, pessoa, compra):  # noqa: F811
    bring.execute("INSERT INTO campo_da_compra (processo_id, etapa, campo, valor, usuario_id, gravado_em) VALUES (%s, 'edital', 'responsavel', 'Rita', %s, 'x'), (%s, 'requisicao', 'responsavel', 'Secretaria Municipal de Saúde', %s, 'x')", (compra, pessoa, compra, pessoa))
    _grava(bring, "terminou", dias=29)
    assert "ainda não chegou o dia" in _grava(bring, "apagar", palavra="APAGAR")["body"] and "t-palavra" not in _pede(bring, "/dados-do-teste", "central")["body"]
    _grava(bring, "terminou", dias=30)
    assert "escreva APAGAR" in _grava(bring, "apagar", palavra="sim")["body"] and _contas_vivas(bring) > 1
    assert _grava(bring, "apagar", palavra="apagar")["statusCode"] == 303
    assert [l["id"] for l in bring.execute("SELECT id FROM usuario WHERE apagada_em IS NULL").fetchall()] == [_id(bring, "central")]
    assert "Diretor de compras, Secretaria" in bring.execute("SELECT texto FROM parte_do_documento").fetchone()["texto"]      # o documento fica, com o cargo no lugar do nome
    tudo = _tudo(bring).replace("Conceiçãozinho", "")
    assert NOME not in tudo and "JOAO" not in tudo and "Rita" not in tudo and "teste.invalid" not in tudo.replace("central@teste.invalid", "")
    assert bring.execute("SELECT count(*) AS n FROM parte_do_documento").fetchone()["n"] == 1 and bring.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 1
    assert "saíram em" in _pede(bring, "/dados-do-teste", "central")["body"] and "já saíram" in _grava(bring, "apagar", palavra="APAGAR")["body"]


def test_com_contrato_nada_sai_nem_pela_funcao_do_banco(bring, pessoa):  # noqa: F811
    antes = _contas_vivas(bring)
    _grava(bring, "terminou", dias=60)
    assert _grava(bring, "contratou")["statusCode"] == 303
    assert "assinou contrato" in _grava(bring, "apagar", palavra="APAGAR")["body"] and _rotina(bring, [])["avisos_do_teste"] == 0
    bring.execute("UPDATE fim_do_teste SET confirmado_por = 1, confirmado_em = now()")
    with pytest.raises(psycopg.errors.RaiseException):
        bring.execute("SELECT apagar_dados_do_teste(1, 'x')")
    assert _contas_vivas(bring) == antes and "Nada sai." in _pede(bring, "/dados-do-teste", "central")["body"]


def test_a_pagina_so_existe_para_quem_e_da_bring(con):  # noqa: F811
    assert _pede(con, "/dados-do-teste", "central")["statusCode"] == 404 and _grava(con, "terminou")["statusCode"] == 404
    with pytest.raises(Exception, match="so quem e da Bring"):
        compras_banco.executar(con, "teste.apagar", {"usuario_id": _id(con, "central"), "palavra": "APAGAR"})
    assert tela_dos_dados_do_teste.PALAVRA == dados_do_teste.PALAVRA
