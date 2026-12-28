"""A saída das contas do teste (Decisão 302): só com o aviso, sete dias depois dele, só com a confirmação, só do trigésimo dia em diante e nunca com contrato assinado."""
import datetime as dt
import html
import re

import psycopg
import pytest

from contato import dados_do_teste, db, tela_dos_dados_do_teste
from contato import tela_do_piloto as tela
from contato.lambdas import EventoInvalido, compras_banco, confere_agendados
from tests.test_apagar_conta import NOME, _outra_conta, _tudo, compra, pessoa  # noqa: F401 - a compra com o nome da pessoa em todo lugar
from tests.test_registro_de_acesso import _id, _pede, con  # noqa: F401 - a mesma prefeitura de teste

HOJE = dt.datetime.now(tela.FUSO_DO_BRASIL).date()


@pytest.fixture
def bring(con):  # noqa: F811
    con.execute("UPDATE usuario SET ve_custo = TRUE WHERE id = %s", (_id(con, "central"),))
    return con


def _grava(con, acao, dias=0, **mais):  # noqa: F811
    return _pede(con, "/dados-do-teste", "central", "POST", {"acao": acao, "dia": (HOJE - dt.timedelta(days=dias)).strftime("%d/%m/%Y"), **mais})


def _rotina(con, emails):  # noqa: F811
    return confere_agendados.do_dia_do_piloto("banco", lambda a, c: emails.append((a, c)) or {"MessageId": f"mensagem-{len(emails)}"}, lambda f, e: {"ok": True, "resultado": compras_banco.executar(con, e.pop("op"), e)})


def _aviso_saiu(con, ha_dias=7):  # noqa: F811
    """O aviso sai de verdade, pela rotina do dia, e a data dele anda para trás."""
    emails = []
    assert _rotina(con, emails)["avisos_do_teste"] == len(emails) == 1
    con.execute("UPDATE fim_do_teste SET avisado_em = avisado_em - make_interval(days => %s)", (ha_dias,))
    return emails[0]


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
    _aviso_saiu(bring)
    assert "ainda não chegou o dia" in _grava(bring, "apagar", palavra="APAGAR")["body"] and "t-palavra" not in _pede(bring, "/dados-do-teste", "central")["body"]
    _grava(bring, "terminou", dias=30)
    _aviso_saiu(bring)
    assert "escreva APAGAR" in _grava(bring, "apagar", palavra="sim")["body"] and _contas_vivas(bring) > 1
    assert _grava(bring, "apagar", palavra="apagar")["statusCode"] == 303
    assert [l["id"] for l in bring.execute("SELECT id FROM usuario WHERE apagada_em IS NULL").fetchall()] == [_id(bring, "central")]
    assert "Diretor de compras, Secretaria" in bring.execute("SELECT texto FROM parte_do_documento").fetchone()["texto"]      # o documento fica, com o cargo no lugar do nome
    tudo = _tudo(bring).replace("Conceiçãozinho", "")
    assert NOME not in tudo and "JOAO" not in tudo and "Rita" not in tudo and "teste.invalid" not in tudo.replace("central@teste.invalid", "")
    assert bring.execute("SELECT count(*) AS n FROM parte_do_documento").fetchone()["n"] == 1 and bring.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 1
    assert "saíram em" in _pede(bring, "/dados-do-teste", "central")["body"] and "já saíram" in _grava(bring, "apagar", palavra="APAGAR")["body"]


@pytest.mark.parametrize("dias, avisado", [(30, None), (400, None), (30, 0), (400, 0), (30, 6), (400, 6)])
def test_sem_o_aviso_ou_antes_dos_sete_dias_dele_nada_sai_por_nenhum_caminho(bring, pessoa, compra, dias, avisado):  # noqa: F811
    """O fim do teste gravado com atraso, ou a rotina do dia parada, deixava a saída aberta sem ninguém ter sido avisado."""
    _grava(bring, "terminou", dias=dias)
    if avisado is not None:
        _aviso_saiu(bring, avisado)
    antes, central = _tudo(bring), _id(bring, "central")
    por_que = "sem ele nada sai" if avisado is None else "ainda não chegou o dia"
    assert "t-palavra" not in _pede(bring, "/dados-do-teste", "central")["body"]                                       # a página não oferece
    r = _grava(bring, "apagar", palavra="APAGAR")                                                                      # o envio direto, sem a página ter oferecido
    assert r["statusCode"] == 400 and por_que in r["body"]
    assert por_que in compras_banco.executar(bring, "teste.apagar", {"usuario_id": central, "palavra": "APAGAR"})["recusado"]      # a operação do banco, sem a tela
    with pytest.raises(psycopg.errors.RaiseException, match="falta o fim do teste, o aviso"):                          # a função, chamada direto no banco
        bring.execute("SELECT apagar_dados_do_teste(%s, %s, 'x')", (bring.execute("SELECT prefeitura_id FROM fim_do_teste").fetchone()["prefeitura_id"], central))
    assert _tudo(bring) == antes and bring.execute("SELECT apagado_em FROM fim_do_teste").fetchone()["apagado_em"] is None
    if avisado is None:
        with pytest.raises(psycopg.errors.CheckViolation):                                                             # e a tabela não aceita dizer que saiu
            bring.execute("UPDATE fim_do_teste SET apagado_em = now()")


def test_o_fim_gravado_com_atraso_ganha_sete_dias_inteiros_e_o_email_diz_o_dia_certo(bring, pessoa):  # noqa: F811
    _grava(bring, "terminou", dias=60)
    em_sete = (HOJE + dt.timedelta(days=7)).strftime("%d/%m/%Y")
    pagina = _pede(bring, "/dados-do-teste", "central")["body"]
    assert "O aviso chega em ramon@bring-data.com pela rotina do dia" in pagina and f"não antes de {em_sete}" in pagina
    assunto, corpo = _aviso_saiu(bring, 0)
    assert em_sete in assunto and f"A partir de {em_sete}" in corpo
    assert f"O aviso chegou em ramon@bring-data.com em {HOJE:%d/%m/%Y}, e as contas podem sair a partir de {em_sete}" in _pede(bring, "/dados-do-teste", "central")["body"]


@pytest.mark.parametrize("quando, sai", [("23:59:59", True), ("00:00:00", False)])
def test_os_sete_dias_contam_pelo_dia_de_brasilia(bring, pessoa, quando, sai):  # noqa: F811
    """23:59 de sete dias atrás vale, e o minuto seguinte já é do dia que ainda não fez sete."""
    _grava(bring, "terminou", dias=60)
    _aviso_saiu(bring, 0)
    dia = HOJE - dt.timedelta(days=7 if sai else 6)
    bring.execute("UPDATE fim_do_teste SET avisado_em = (%s::date + %s::time) AT TIME ZONE 'America/Sao_Paulo'", (dia, quando))
    assert ("t-palavra" in _pede(bring, "/dados-do-teste", "central")["body"]) is sai
    assert _grava(bring, "apagar", palavra="APAGAR")["statusCode"] == (303 if sai else 400) and (_contas_vivas(bring) == 1) is sai


def test_mudar_o_fim_do_teste_pede_outro_aviso_e_o_do_dia_velho_nao_conta(bring, pessoa):  # noqa: F811
    _grava(bring, "terminou", dias=60)
    _aviso_saiu(bring)
    velho = bring.execute("SELECT prefeitura_id, terminou_em FROM fim_do_teste").fetchone()
    _grava(bring, "terminou", dias=40)
    # o e-mail do dia velho estava saindo quando o dia mudou: a anotação dele chega depois e não vale para o dia novo
    assert compras_banco.executar(bring, "teste.avisado", {"prefeitura_id": velho["prefeitura_id"], "terminou_em": velho["terminou_em"].isoformat(),
                                                           "codigo": "codigo-do-dia-velho", "mensagem": "mensagem-1"}) == {"marcou": False}
    assert "sem ele nada sai" in _grava(bring, "apagar", palavra="APAGAR")["body"] and _contas_vivas(bring) > 1
    assert _rotina(bring, [])["avisos_do_teste"] == 1


def test_com_contrato_nada_sai_nem_pela_funcao_do_banco(bring, pessoa):  # noqa: F811
    antes = _contas_vivas(bring)
    _grava(bring, "terminou", dias=60)
    _aviso_saiu(bring)
    assert _grava(bring, "contratou")["statusCode"] == 303
    assert "assinou contrato" in _grava(bring, "apagar", palavra="APAGAR")["body"] and _rotina(bring, [])["avisos_do_teste"] == 0
    with pytest.raises(psycopg.errors.RaiseException):
        bring.execute("SELECT apagar_dados_do_teste(1, %s, 'x')", (_id(bring, "central"),))
    assert _contas_vivas(bring) == antes and "Nada sai." in _pede(bring, "/dados-do-teste", "central")["body"]


def test_a_pagina_so_existe_para_quem_e_da_bring(con):  # noqa: F811
    assert _pede(con, "/dados-do-teste", "central")["statusCode"] == 404 and _grava(con, "terminou")["statusCode"] == 404
    with pytest.raises(Exception, match="so quem e da Bring"):
        compras_banco.executar(con, "teste.apagar", {"usuario_id": _id(con, "central"), "palavra": "APAGAR"})
    assert tela_dos_dados_do_teste.PALAVRA == dados_do_teste.PALAVRA


def test_o_nome_de_uma_palavra_so_e_o_igual_ao_da_conta_que_fica_vem_para_conferir_antes(bring, pessoa, compra):  # noqa: F811
    """Rosa é nome e é cor. Quem confirma vê cada trecho, desmarca o que não é de pessoa, e só o marcado sai, com a letra maiúscula valendo."""
    bring.execute("UPDATE usuario SET nome = 'Rosa' WHERE id = %s", (_id(bring, "comum"),))
    bring.execute("UPDATE usuario SET nome = 'Marcos Teles' WHERE id IN (%s, %s)", (_id(bring, "central"), _id(bring, "educacao")))
    bring.execute("INSERT INTO campo_da_compra (processo_id, etapa, campo, valor, usuario_id, gravado_em) VALUES (%s, 'edital', 'responsavel', 'Lima', %s, 'x')", (compra, _id(bring, "comum")))
    bring.execute("UPDATE parte_do_documento SET texto = texto || %s", ("\nPapel rosa, da cidade de Lima. Assinam ROSA e Marcos Teles.\nConfere: Rosa.",))
    _grava(bring, "terminou", dias=30)
    _aviso_saiu(bring)
    corpo = html.unescape(_pede(bring, "/dados-do-teste", "central")["body"])
    nomes = re.findall(r'name="tirar_\d+" type="checkbox" value="([^"]+)" checked', corpo)
    assert nomes == ["Lima", "Marcos Teles", "Rosa"] and "da cidade de Lima. Assinam ROSA" in corpo and "Papel rosa, da cidade" in corpo
    # sem a lista na frente, a saída espera
    r = _grava(bring, "apagar", palavra="APAGAR")
    assert r["statusCode"] == 400 and "falta conferir os nomes" in r["body"] and _contas_vivas(bring) > 1
    vistos = {f"visto_{n}": nome for n, nome in enumerate(nomes)}
    # a cidade foi desmarcada, e um nome fora da lista não vale
    assert _grava(bring, "apagar", palavra="APAGAR", **vistos, tirar_1="Marcos Teles", tirar_2="Rosa", tirar_9="Papel")["statusCode"] == 303
    texto = bring.execute("SELECT texto FROM parte_do_documento").fetchone()["texto"]
    assert texto.endswith("Papel rosa, da cidade de Lima. Assinam [nome retirado] e [nome retirado].\nConfere: [nome retirado].")
    assert bring.execute("SELECT valor FROM campo_da_compra WHERE campo = 'responsavel' AND etapa = 'edital'").fetchone()["valor"] == "[nome retirado]"
    assert bring.execute("SELECT apagou FROM fim_do_teste").fetchone()["apagou"]["nomes_conferidos"] == 2 and _contas_vivas(bring) == 1


def test_na_saida_o_nome_de_duas_pessoas_sai_sem_cargo_e_o_mais_comprido_sai_inteiro(bring, pessoa, compra):  # noqa: F811
    for nome, email in ((NOME, "xara@teste.invalid"), (NOME + " Prado", "prado@teste.invalid")):
        _outra_conta(bring, nome, email)
    bring.execute("UPDATE parte_do_documento SET texto = texto || %s", (f" Confere: {NOME} Prado.",))
    _grava(bring, "terminou", dias=30)
    _aviso_saiu(bring)
    assert _grava(bring, "apagar", palavra="APAGAR")["statusCode"] == 303
    texto = bring.execute("SELECT texto FROM parte_do_documento").fetchone()["texto"].replace("Conceiçãozinho", "")
    assert NOME not in texto and "Prado" not in texto and "Diretor de compras" not in texto and "Assina:\n[nome retirado]" in texto and "Confere: Professor, Secretaria" in texto


def test_o_digitado_igual_ao_da_bring_so_sai_dos_textos_se_foi_marcado(bring, pessoa, compra):  # noqa: F811
    bring.execute("UPDATE usuario SET nome = 'Marcos Teles Lima' WHERE id = %s", (_id(bring, "central"),))
    bring.execute("INSERT INTO campo_da_compra (processo_id, etapa, campo, valor, usuario_id, gravado_em) VALUES (%s, 'edital', 'responsavel', 'Marcos Teles', %s, 'x')", (compra, pessoa))
    bring.execute("UPDATE parte_do_documento SET texto = texto || ' Praça Marcos Teles.'")
    _grava(bring, "terminou", dias=30)
    _aviso_saiu(bring)
    assert 'value="Marcos Teles" checked' in _pede(bring, "/dados-do-teste", "central")["body"]
    assert _grava(bring, "apagar", palavra="APAGAR", visto_0="Marcos Teles")["statusCode"] == 303
    assert "Praça Marcos Teles." in bring.execute("SELECT texto FROM parte_do_documento").fetchone()["texto"]
    assert bring.execute("SELECT valor FROM campo_da_compra WHERE campo = 'responsavel' AND etapa = 'edital'").fetchone()["valor"] == "[nome retirado]"


def _como_o_aplicativo(con, sql_, *valores):  # noqa: F811
    """O mesmo comando com o usuário da função do banco, que não é o dono das tabelas."""
    con.execute("DO $$ BEGIN CREATE ROLE app_do_fim_do_teste; EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$")
    with db.escrever(con):
        esquema = con.execute("SELECT quote_ident(current_schema()) AS e").fetchone()["e"]
        con.execute(f"GRANT USAGE ON SCHEMA {esquema} TO app_do_fim_do_teste; GRANT SELECT, INSERT, UPDATE ON fim_do_teste TO app_do_fim_do_teste; GRANT SELECT ON prefeitura TO app_do_fim_do_teste")
        con.execute("SET LOCAL ROLE app_do_fim_do_teste")
        return con.execute(sql_, valores).rowcount


@pytest.mark.parametrize("campos", ["avisado_em = now(), aviso_mensagem = 'inventada-1'", "aviso_codigo = 'x'", "confirmado_por = 1, confirmado_em = now()", "apagou = '{}'"])
def test_o_usuario_do_aplicativo_nao_escreve_o_aviso_nem_a_confirmacao_na_tabela(bring, campos):
    _grava(bring, "terminou", dias=40)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="funcoes do dono"):
        _como_o_aplicativo(bring, f"UPDATE fim_do_teste SET {campos}")      # noqa: S608 - texto fixo deste teste
    assert _como_o_aplicativo(bring, "UPDATE fim_do_teste SET contratou_em = current_date") == 1      # o que é dele ele escreve


def test_o_aviso_so_conta_com_o_codigo_da_rodada_e_o_numero_do_email(bring, pessoa):  # noqa: F811
    _grava(bring, "terminou", dias=40)
    e = compras_banco.executar(bring, "teste.do_dia", {})["avisar"][0]
    pedido = {"prefeitura_id": e["prefeitura_id"], "terminou_em": e["terminou_em"], "codigo": e["codigo"], "mensagem": "mensagem-1"}
    for falta in ("codigo", "mensagem"):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(bring, "teste.avisado", {k: v for k, v in pedido.items() if k != falta})
        with pytest.raises(EventoInvalido):
            compras_banco.executar(bring, "teste.avisado", {**pedido, falta: "  "})
    assert compras_banco.executar(bring, "teste.avisado", {**pedido, "codigo": "um-codigo-inventado"}) == {"marcou": False}
    guardado = bring.execute("SELECT aviso_codigo, avisado_em FROM fim_do_teste").fetchone()
    assert guardado["avisado_em"] is None and e["codigo"] not in guardado["aviso_codigo"]      # o banco só guarda o resumo
    assert compras_banco.executar(bring, "teste.avisado", pedido) == {"marcou": True}
    assert compras_banco.executar(bring, "teste.avisado", pedido) == {"marcou": False} and compras_banco.executar(bring, "teste.do_dia", {})["avisar"] == []


def test_o_email_que_nao_saiu_nao_vira_aviso(bring):
    _grava(bring, "terminou", dias=40)
    chama = lambda f, e: {"ok": True, "resultado": compras_banco.executar(bring, e.pop("op"), e)}  # noqa: E731
    for resposta in (None, {}, {"MessageId": ""}):
        with pytest.raises(RuntimeError, match="nao devolveu o numero"):
            confere_agendados.do_dia_do_piloto("banco", lambda a, c, r=resposta: r, chama)
    assert bring.execute("SELECT avisado_em FROM fim_do_teste").fetchone()["avisado_em"] is None


def test_antes_do_dia_do_aviso_e_com_contrato_ninguem_ganha_codigo(bring):
    _grava(bring, "terminou", dias=22)
    prefeitura = bring.execute("SELECT prefeitura_id FROM fim_do_teste").fetchone()["prefeitura_id"]
    assert bring.execute("SELECT abrir_aviso_do_teste(%s) AS c", (prefeitura,)).fetchone()["c"] is None
    bring.execute("UPDATE fim_do_teste SET terminou_em = terminou_em - 1")
    assert bring.execute("SELECT abrir_aviso_do_teste(%s) AS c", (prefeitura,)).fetchone()["c"]
    bring.execute("UPDATE fim_do_teste SET contratou_em = current_date")
    assert bring.execute("SELECT abrir_aviso_do_teste(%s) AS c", (prefeitura,)).fetchone()["c"] is None
