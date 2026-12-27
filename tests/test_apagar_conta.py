"""Apagar uma conta de verdade (migração 0060): sai tudo o que diz quem é a pessoa, e o histórico das compras fica com o cargo e a secretaria."""
import json

import pytest

from contato import acesso_do_piloto as acesso
from contato import db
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
    assert "Procure por ele na Busca" in _pede(con, "/usuarios", "central", consulta="feito=apagou-menos-textos")["body"]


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
    # a do nome maior sai com o cargo dela, porque o nome inteiro é só dela
    assert _apaga(con, maior)["nos_textos"] is True and "Confere: Professor, Secretaria" in _texto(con) and "Prado" not in _texto(con)


def test_a_pessoa_de_mesmo_nome_em_outra_prefeitura_nao_segura_o_nome(con, pessoa, compra):  # noqa: F811
    fora = con.execute("INSERT INTO prefeitura (slug, nome) VALUES ('outra', 'Outra') RETURNING id").fetchone()["id"]
    _outra_conta(con, NOME, "fora@teste.invalid", prefeitura=fora)
    assert _apaga(con, pessoa)["nos_textos"] is True and NOME not in _texto(con) and "Diretor de compras, Secretaria" in _texto(con)
