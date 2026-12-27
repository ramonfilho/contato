"""Apagar uma conta de verdade (migração 0060): sai tudo o que diz quem é a pessoa, e o histórico das compras fica com o cargo e a secretaria."""
import json

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_registro_de_acesso import CHAVE, _pede, _id, con  # noqa: F401 - a mesma prefeitura de teste

NOME, EMAIL = "João d'Ávila Conceição", "joao.avila@teste.invalid"


@pytest.fixture
def pessoa(con):  # noqa: F811
    con.execute("ALTER TABLE usuario ADD COLUMN cargo TEXT, ADD COLUMN matricula TEXT NOT NULL DEFAULT ''")      # o pacote do cargo e da matrícula, que vem depois
    n = acesso.criar_usuario(con, prefeitura=acesso.carregar_cadastro()["prefeitura"]["slug"], email=EMAIL, nome=NOME, papel="secretaria", senha_clara=CHAVE, secretaria="saude")
    con.execute("UPDATE usuario SET cargo = 'Diretor de compras', matricula = '10.234' WHERE id = %s", (n,))
    return n


@pytest.fixture
def compra(con, pessoa):  # noqa: F811
    """Uma compra com o nome dele no título, no responsável, no texto e nas tabelas de um documento, e no motivo de uma devolução."""
    p = acesso.registrar_processo(con, sistema="plano-anual" if con.execute("SELECT 1 FROM sistema WHERE slug = 'plano-anual'").fetchone() else con.execute("SELECT slug FROM sistema LIMIT 1").fetchone()["slug"],
                                  secretaria="saude", referencia="DFD-1", titulo=f"Luvas pedidas por {NOME}")
    p = p if isinstance(p, int) else con.execute("SELECT max(id) AS id FROM processo").fetchone()["id"]
    con.execute("INSERT INTO campo_da_compra (processo_id, etapa, campo, valor, usuario_id, gravado_em) VALUES (%s, 'pedido', 'responsavel', 'JOAO D''AVILA CONCEICAO', %s, 'x')", (p, pessoa))
    con.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, motivo, usuario_id, feito_em) VALUES (%s, 'pedido', 'devolveu', 'compras', 'fale com joao.avila@teste.invalid', %s, 'x')", (p, pessoa))
    d = con.execute("INSERT INTO documento_do_processo (processo_id, tipo, versao, usuario_id, comecou_em, chamado_em) VALUES (%s, 'edital', 1, %s, 'x', 'x') RETURNING id", (p, pessoa)).fetchone()["id"]
    con.execute("INSERT INTO parte_do_documento (processo_id, documento_id, ordem, chave, titulo, estado, texto, quadros, por, usuario_id, gravada_em) VALUES (%s, %s, 1, 'a', 'A', 'pronta', %s, %s, 'sistema', %s, 'x')",
                (p, d, f"Assina:\n{NOME}, matrícula nº 10.234. Item 10.234, São João d'Ávila Conceiçãozinho.", json.dumps([{"linhas": [["Fiscal\nJoão  d'Ávila Conceição", 'aspas "e" barra \\']]}]), pessoa))
    return p


def _tudo(con):  # noqa: F811
    return " ".join(str(l["x"]) for t in ("usuario", "processo", "campo_da_compra", "andamento_da_compra", "parte_do_documento") for l in con.execute(f"SELECT to_jsonb(t)::text AS x FROM {t} t").fetchall())


def test_apagar_tira_o_nome_o_email_e_a_matricula_de_todo_lugar_e_o_historico_fica(con, pessoa, compra):  # noqa: F811
    r = _pede(con, "/usuarios", "central", "POST", {"acao": "mudar", "muda": "apagar", "alvo": str(pessoa), "palavra": "apagar"})
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith("feito=apagou")
    u = con.execute("SELECT * FROM usuario WHERE id = %s", (pessoa,)).fetchone()
    assert u["nome"].startswith("Diretor de compras, Secretaria") and u["email"] == f"conta-{pessoa}@apagada.invalid" and u["cargo"] is None and u["matricula"] == ""
    parte = con.execute("SELECT texto, quadros FROM parte_do_documento").fetchone()
    assert parte["texto"] == f"Assina:\n{u['nome']}, matrícula nº [retirada]. Item 10.234, São João d'Ávila Conceiçãozinho."
    assert parte["quadros"] == [{"linhas": [[f"Fiscal\n{u['nome']}", 'aspas "e" barra \\']]}]
    assert con.execute("SELECT valor FROM campo_da_compra").fetchone()["valor"] == u["nome"] and "joao.avila" not in _tudo(con)
    assert con.execute("SELECT usuario_id FROM andamento_da_compra").fetchone()["usuario_id"] == pessoa      # o histórico continua apontando para a conta
    pagina = _pede(con, "/usuarios", "central", consulta="feito=apagou")["body"]
    assert "A conta foi apagada" in pagina and "Diretor de compras" not in pagina and EMAIL not in pagina
    assert "Apagou a conta de Diretor de compras" in _pede(con, "/acessos", "central")["body"]


def test_a_conta_apagada_nao_entra_nem_com_a_sessao_aberta_e_o_email_fica_livre(con, pessoa):  # noqa: F811
    aberta = tela.abrir_sessao("s" * 40, pessoa)
    assert compras_banco.executar(con, "acesso.apagar_conta", {"usuario_id": _id(con, "central"), "alvo_id": pessoa})["mudou"] is True
    assert compras_banco.executar(con, "acesso.entrar", {"email": EMAIL, "chave": CHAVE})["entrou"] is False
    assert compras_banco.executar(con, "acesso.entrar", {"email": f"conta-{pessoa}@apagada.invalid", "chave": "conta-apagada"})["entrou"] is False
    r = tela.tratar({"requestContext": {"http": {"method": "GET"}}, "rawPath": "/prefeituras/compras/compras", "headers": {}, "cookies": [f"{tela.COOKIE}={aberta}"]}, tela.fonte_direta(con), "s" * 40)
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith("/entrar")
    acesso.criar_usuario(con, prefeitura=acesso.carregar_cadastro()["prefeitura"]["slug"], email=EMAIL, nome="Outra", papel="secretaria", senha_clara=CHAVE, secretaria="saude")
    assert compras_banco.executar(con, "acesso.apagar_conta", {"usuario_id": _id(con, "central"), "alvo_id": pessoa}) == {"mudou": False, "motivo": "negado"}


def test_so_apaga_quem_cuida_dela_e_so_com_a_palavra(con, pessoa):  # noqa: F811
    for quem, alvo in (("comum", pessoa), ("ana", _id(con, "educacao")), ("ana", _id(con, "ana")), ("central", _id(con, "central"))):
        assert compras_banco.executar(con, "acesso.apagar_conta", {"usuario_id": _id(con, quem), "alvo_id": alvo}) == {"mudou": False, "motivo": "negado"}
    r = _pede(con, "/usuarios", "central", "POST", {"acao": "mudar", "muda": "apagar", "alvo": str(pessoa), "palavra": "sim"})
    assert r["statusCode"] == 400 and "Escreva APAGAR" in r["body"] and con.execute("SELECT count(*) AS n FROM usuario WHERE apagada_em IS NOT NULL").fetchone()["n"] == 0
    assert compras_banco.executar(con, "acesso.apagar_conta", {"usuario_id": _id(con, "ana"), "alvo_id": pessoa})["mudou"] is True


def test_o_nome_igual_ao_de_outra_conta_viva_fica_nos_textos_e_a_tela_avisa(con, pessoa, compra):  # noqa: F811
    acesso.criar_usuario(con, prefeitura=acesso.carregar_cadastro()["prefeitura"]["slug"], email="xara@teste.invalid", nome=NOME, papel="secretaria", senha_clara=CHAVE, secretaria="educacao")
    r = _pede(con, "/usuarios", "central", "POST", {"acao": "mudar", "muda": "apagar", "alvo": str(pessoa), "palavra": "APAGAR"})
    assert r["headers"]["location"].endswith("feito=apagou-menos-textos") and NOME in con.execute("SELECT texto FROM parte_do_documento").fetchone()["texto"]
    aviso = _pede(con, "/usuarios", "central", consulta="feito=apagou-menos-textos")["body"]
    assert "O setor de compras confere os trechos" in aviso and "O nome de 1 conta apagada continua" in aviso and "conferir=1" in aviso


def _outra_conta(con, nome, email, secretaria="educacao", prefeitura=None):  # noqa: F811
    n = acesso.criar_usuario(con, prefeitura=acesso.carregar_cadastro()["prefeitura"]["slug"], email=email, nome=nome, papel="secretaria", senha_clara=CHAVE, secretaria=secretaria)
    con.execute("UPDATE usuario SET cargo = 'Professor' WHERE id = %s", (n,))
    if prefeitura:
        con.execute("UPDATE usuario SET prefeitura_id = %s, secretaria_id = NULL, papel = 'central' WHERE id = %s", (prefeitura, n))
    return n


def _apaga(con, conta):  # noqa: F811
    return con.execute("SELECT apagar_conta(%s, 'x') AS r", (conta,)).fetchone()["r"]


def _texto(con):  # noqa: F811
    return con.execute("SELECT texto FROM parte_do_documento").fetchone()["texto"].replace("João d'Ávila Conceiçãozinho", "OUTRO")      # é outra palavra, e fica


@pytest.mark.parametrize("nome", ["João d'Ávila Conceição", "JOAO  D'AVILA CONCEICAO"])
def test_o_texto_de_uma_pessoa_nao_vai_para_o_cargo_da_que_tem_o_mesmo_nome(con, pessoa, compra, nome):  # noqa: F811
    """Com as duas vivas o nome fica, e quando a última sai ele sai sem cargo no lugar: o texto pode ser da que saiu antes."""
    outra = _outra_conta(con, nome, "outro@teste.invalid")
    assert _apaga(con, pessoa)["nos_textos"] is False and NOME in _texto(con)
    assert _apaga(con, outra)["nos_textos"] is True
    texto = _texto(con)
    assert NOME not in texto and "[nome retirado]" in texto and "Professor" not in texto and "São OUTRO" in texto


def test_o_nome_que_esta_dentro_do_de_outra_pessoa_nao_estraga_o_dela(con, pessoa, compra):  # noqa: F811
    maior = _outra_conta(con, NOME + " Prado", "prado@teste.invalid")
    con.execute("UPDATE parte_do_documento SET texto = texto || %s", (f" Confere: {NOME} Prado.",))
    assert _apaga(con, pessoa)["nos_textos"] is False and f"{NOME} Prado." in _texto(con)
    lista = acesso.nomes_que_ficaram(con, _id(con, "central"))      # só os trechos dele, e nunca o nome inteiro da outra
    assert [n["nome"] for n in lista] == [NOME] and lista[0]["trechos"]
    # a do nome maior sai com o cargo dela, porque o nome inteiro é só dela
    assert _apaga(con, maior)["nos_textos"] is True and "Confere: Professor, Secretaria" in _texto(con) and "Prado" not in _texto(con)


def test_a_pessoa_de_mesmo_nome_em_outra_prefeitura_nao_segura_o_nome(con, pessoa, compra):  # noqa: F811
    fora = con.execute("INSERT INTO prefeitura (slug, nome) VALUES ('outra', 'Outra') RETURNING id").fetchone()["id"]
    _outra_conta(con, NOME, "fora@teste.invalid", prefeitura=fora)
    assert _apaga(con, pessoa)["nos_textos"] is True and NOME not in _texto(con) and "Diretor de compras, Secretaria" in _texto(con)


def _decide(con, conta, decisao, quantos=None, quem="central"):  # noqa: F811
    lista = {n["conta"]: n for n in acesso.nomes_que_ficaram(con, _id(con, "central"))}
    quantos = len(lista[conta]["trechos"]) if quantos is None else quantos
    return _pede(con, "/usuarios", quem, "POST", {"acao": "nome", "alvo": str(conta), "quantos": str(quantos), "decisao": decisao})


def test_o_nome_que_ficou_aparece_com_os_trechos_e_so_sai_quando_a_pessoa_tira(con, pessoa, compra):  # noqa: F811
    """Com a conta do nome maior viva, ou depois de ela sair, o nome de quem saiu antes não fica escondido nos textos."""
    maior = _outra_conta(con, NOME + " Prado", "prado@teste.invalid")
    con.execute("UPDATE parte_do_documento SET texto = texto || %s", (f" Confere: {NOME} Prado.",))
    _apaga(con, pessoa)
    pagina = _pede(con, "/usuarios", "central", consulta="conferir=1")["body"]
    assert "Tirar destes trechos" in pagina and "Assina:" in pagina and NOME in _texto(con)      # ver não tira nada
    r = _decide(con, pessoa, "tirar")
    assert r["statusCode"] == 303
    texto = _texto(con)
    assert "[nome retirado], matrícula" in texto and f"Confere: {NOME} Prado." in texto and "São OUTRO" in texto      # o da outra pessoa continua inteiro
    assert acesso.nomes_que_ficaram(con, _id(con, "central")) == [] and "Nenhum nome para conferir" in _pede(con, "/usuarios", "central", consulta="conferir=1&feito=tirou")["body"]
    _apaga(con, maior)
    assert "Prado" not in _texto(con)


def test_o_nome_menor_continua_na_lista_depois_que_a_conta_maior_sai(con, pessoa, compra):  # noqa: F811
    maior = _outra_conta(con, NOME + " Prado", "prado@teste.invalid")
    _apaga(con, pessoa)
    _apaga(con, maior)
    assert NOME in _texto(con) and [n["conta"] for n in acesso.nomes_que_ficaram(con, _id(con, "central"))] == [pessoa]
    assert _decide(con, pessoa, "deixar")["statusCode"] == 303 and NOME in _texto(con)
    assert acesso.quantos_nomes_ficaram(con, _id(con, "central")) == 0


def test_o_trecho_que_mudou_depois_que_a_pagina_abriu_segura_a_decisao(con, pessoa, compra):  # noqa: F811
    _outra_conta(con, NOME, "outro@teste.invalid")
    _apaga(con, pessoa)
    antes = _texto(con)
    r = _decide(con, pessoa, "tirar", quantos=1)
    assert r["statusCode"] == 409 and "Os trechos mudaram" in r["body"] and _texto(con) == antes


def test_quem_nao_e_do_setor_de_compras_nao_ve_nem_decide(con, pessoa, compra):  # noqa: F811
    _outra_conta(con, NOME, "outro@teste.invalid")
    _apaga(con, pessoa)
    antes = _texto(con)
    for quem in ("ana", "comum"):
        assert _pede(con, "/usuarios", quem, consulta="conferir=1")["statusCode"] == 404 and _decide(con, pessoa, "tirar", quem=quem)["statusCode"] in (400, 403, 404)
        assert compras_banco.executar(con, "acesso.nomes_que_ficaram", {"usuario_id": _id(con, quem)}) == {"listou": False, "motivo": "negado"}
        assert compras_banco.executar(con, "acesso.decidir_o_que_ficou", {"usuario_id": _id(con, quem), "conta_id": pessoa, "quantos": 1, "sai": True}) == {"mudou": False, "motivo": "negado"}
    assert "conferir=1" not in _pede(con, "/usuarios", "ana")["body"] and _texto(con) == antes


def test_o_nome_que_nao_aparece_em_texto_nenhum_nao_fica_guardado(con, pessoa):  # noqa: F811
    _outra_conta(con, NOME, "outro@teste.invalid")
    assert _apaga(con, pessoa)["nos_textos"] is True and con.execute("SELECT count(*) AS n FROM usuario WHERE nome_que_ficou IS NOT NULL").fetchone()["n"] == 0


def test_o_banco_recusa_reabrir_a_conta_apagada(con, pessoa):  # noqa: F811
    _apaga(con, pessoa)
    for campos in ("acesso_bloqueado_em = NULL", "senha_hash = 'outra'"):
        with pytest.raises(psycopg.errors.CheckViolation):
            con.execute(f"UPDATE usuario SET {campos} WHERE id = %s", (pessoa,))      # noqa: S608 - texto fixo deste teste
