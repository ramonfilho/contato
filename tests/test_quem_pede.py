"""O campo Quem pede, no banco de teste: a secretaria só vê e só escolhe as pessoas dela, e a de outra secretaria não muda a compra (02/01/2027)."""
from __future__ import annotations

import html
import re

from tests.test_complemento_pela_tela import _campos, pedido, saude  # noqa: F401 - as peças de teste de lá
from tests.test_pedido_pelo_catalogo import con, fonte, sessao_de, tok, tratar  # noqa: F401


def _gravados(con, pedido):  # noqa: F811
    return {l["campo"]: l["valor"] for l in con.execute("SELECT campo, valor FROM campo_da_compra WHERE processo_id = %s AND starts_with(campo, 'quem_pede') ORDER BY id", (int(pedido),)).fetchall()}


def test_a_pessoa_de_outra_secretaria_nao_aparece_e_e_recusada(con, fonte, saude, pedido):  # noqa: F811
    de_fora = con.execute("SELECT id, nome FROM usuario WHERE papel = 'secretaria' AND secretaria_id = (SELECT id FROM secretaria WHERE slug = 'educacao') ORDER BY id LIMIT 1").fetchone()
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    lista = corpo.split('<select id="quem_pede"')[1].split("</select>")[0]
    assert f'value="{de_fora["id"]}"' not in lista and de_fora["nome"] not in html.unescape(lista)
    envia = _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "seguir", "endereco": "Rua Dois, 225"}
    for quem in (str(de_fora["id"]), "999999"):
        r = tratar(fonte, "/completar", "POST", envia | {"quem_pede": quem}, sessao=saude)
        assert r["statusCode"] == 400 and "não está cadastrada na secretaria que pede" in html.unescape(r["body"])
    assert _gravados(con, pedido) == {}


def test_a_outra_secretaria_nao_escolhe_quem_pede_nesta_compra(con, fonte, saude, pedido):  # noqa: F811
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    fora = {"quem_pede": "fora", "quem_pede_nome": "Ana Teste", "quem_pede_cargo": "Gerente", "quem_pede_matricula": "77"}
    envia = lambda quem: tratar(fonte, "/completar", "POST", _campos(corpo) | {"token": tok(quem), "processo": pedido, "acao": "seguir", "endereco": "Rua Dois, 225"} | fora, sessao=quem)
    assert envia(sessao_de(fonte, "educacao"))["statusCode"] in (400, 403, 404) and _gravados(con, pedido) == {}
    assert envia(saude)["statusCode"] == 303 and _gravados(con, pedido) == fora
    r = tratar(fonte, "/documento", consulta=f"processo={pedido}&tipo=pedido", sessao=saude)
    papel = tratar(fonte, r["headers"]["location"].split("/compras", 1)[1].split("?")[0], consulta=r["headers"]["location"].split("?", 1)[1].split("#")[0], sessao=saude)["body"] if r["statusCode"] == 303 else r["body"]
    assert "Ana Teste" in papel and "Gerente" in papel


def _lista(corpo):
    return html.unescape(corpo.split('<select id="quem_pede"')[1].split("</select>")[0])


def test_quem_pode_cadastrar_vai_e_volta_com_a_pessoa_nova_escolhida_e_sem_perder_o_que_escreveu(con, fonte, pedido):  # noqa: F811
    """Ramon, 02/01/2027, às 08:33: a linha da lista leva ao cadastro, só para quem cuida dos acessos da secretaria."""
    sem_o_poder = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=sessao_de(fonte, "saude"))["body"]
    assert "Cadastrar uma pessoa" not in sem_o_poder and "Seguir com um responsável não cadastrado" in _lista(sem_o_poder)
    con.execute("UPDATE usuario SET cria_acessos = true WHERE papel = 'secretaria'")
    fonte.esquecer_cascata(con.execute("SELECT aberto_por FROM processo WHERE id = %s", (int(pedido),)).fetchone()["aberto_por"])
    saude = sessao_de(fonte, "saude")  # noqa: F811
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert re.search(r'value="cadastrar" data-ui-sempre data-leva="[^"]*/usuarios\?compra=' + pedido + r'">Cadastrar uma pessoa</option><option value="fora"', corpo) and corpo.count("Cadastrar uma pessoa") == 1
    assert tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "rascunho", "endereco": "Rua das Flores, 9"}, sessao=saude)["statusCode"] == 200
    cadastro = tratar(fonte, "/usuarios", consulta=f"compra={pedido}", sessao=saude)["body"]
    assert f'name="compra" value="{pedido}"' in cadastro and "Voltar ao pedido" in cadastro
    nova = {"token": tok(saude), "compra": pedido, "nome": "Bia Nova", "email": "bia@teste.invalid", "cargo": "Gerente", "matricula": "88", "senha": "uma senha comprida 1", "senha2": "uma senha comprida 1", "secretaria": "educacao"}
    r = tratar(fonte, "/usuarios", "POST", nova, sessao=saude)
    dela = con.execute("SELECT u.id, s.slug FROM usuario u JOIN secretaria s ON s.id = u.secretaria_id WHERE u.email = 'bia@teste.invalid'").fetchone()
    assert dela["slug"] == "saude", "a secretaria vem do acesso, e nunca do formulário"
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith(f"/completar?processo={pedido}&cadastrada={dela['id']}")
    volta = tratar(fonte, "/completar", consulta=f"processo={pedido}&cadastrada={dela['id']}", sessao=saude)["body"]
    assert re.search(rf'<option value="{dela["id"]}"[^>]* selected>Bia Nova, Gerente', volta) and "Rua das Flores, 9" in volta and _lista(volta).count(" selected") == 1


def test_o_cadastro_nao_leva_a_compra_nem_a_pessoa_de_outra_secretaria(con, fonte, saude, pedido):  # noqa: F811
    con.execute("UPDATE usuario SET cria_acessos = true WHERE papel = 'secretaria'")
    educacao = sessao_de(fonte, "educacao")
    de_fora = con.execute("SELECT id FROM usuario WHERE papel = 'secretaria' AND secretaria_id = (SELECT id FROM secretaria WHERE slug = 'educacao') ORDER BY id LIMIT 1").fetchone()["id"]
    pagina = tratar(fonte, "/usuarios", consulta=f"compra={pedido}", sessao=educacao)["body"]
    assert 'name="compra"' not in pagina and "Voltar ao pedido" not in pagina
    r = tratar(fonte, "/usuarios", "POST", {"token": tok(educacao), "compra": pedido, "nome": "Caio Novo", "email": "caio@teste.invalid", "senha": "uma senha comprida 1", "senha2": "uma senha comprida 1", "secretaria": "saude"}, sessao=educacao)
    assert r["statusCode"] == 303 and "/usuarios?feito=criado" in r["headers"]["location"] and "compra=" not in r["headers"]["location"]
    assert con.execute("SELECT s.slug FROM usuario u JOIN secretaria s ON s.id = u.secretaria_id WHERE u.email = 'caio@teste.invalid'").fetchone()["slug"] == "educacao"
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}&cadastrada={de_fora}", sessao=saude)["body"]
    assert f'value="{de_fora}"' not in _lista(corpo)


def test_quem_abriu_aparece_mesmo_sendo_do_setor_de_compras_e_mais_ninguem_de_fora(con, fonte, saude, pedido):  # noqa: F811
    """Ramon, 02/01/2027: "quando tentei escrever meu nome como responsável do pedido, não apareceu." O pedido que o setor de compras abriu para a secretaria traz quem o abriu na lista."""
    da_casa = {l["id"] for l in con.execute("SELECT id FROM usuario WHERE papel = 'secretaria' AND secretaria_id = (SELECT secretaria_id FROM processo WHERE id = %s)", (int(pedido),)).fetchall()}
    abriu = con.execute("SELECT id, nome FROM usuario WHERE papel = 'central' ORDER BY id LIMIT 1").fetchone()
    outro = con.execute("INSERT INTO usuario (prefeitura_id, papel, nome, email, senha_hash) SELECT prefeitura_id, 'central', 'Outro do Setor', 'outro-setor@teste.invalid', senha_hash FROM usuario WHERE id = %s RETURNING id", (abriu["id"],)).fetchone()["id"]
    con.execute("ALTER TABLE processo DISABLE TRIGGER USER")
    con.execute("UPDATE processo SET aberto_por = %s WHERE id = %s", (abriu["id"], int(pedido)))
    con.execute("ALTER TABLE processo ENABLE TRIGGER USER")
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert {int(x) for x in re.findall(r'value="(\d+)"', _lista(corpo))} == da_casa | {abriu["id"]} and abriu["nome"] in _lista(corpo)
    envia = _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "seguir", "endereco": "Rua Dois, 225"}
    r = tratar(fonte, "/completar", "POST", envia | {"quem_pede": str(outro)}, sessao=saude)
    assert r["statusCode"] == 400 and "não está cadastrada na secretaria que pede" in html.unescape(r["body"]) and _gravados(con, pedido) == {}
    era = con.execute("SELECT cargo, matricula FROM usuario WHERE id = %s", (abriu["id"],)).fetchone()
    con.execute("UPDATE usuario SET cria_acessos = true WHERE papel = 'secretaria'")
    assert tratar(fonte, "/completar", "POST", envia | {"quem_pede": str(abriu["id"]), "quem_pede_cargo": "Chefe", "quem_pede_matricula": "9"}, sessao=saude)["statusCode"] == 303
    assert _gravados(con, pedido)["quem_pede"] == str(abriu["id"])
    assert con.execute("SELECT cargo, matricula FROM usuario WHERE id = %s", (abriu["id"],)).fetchone() == era, "a secretaria não mexe no cadastro de quem é de outro setor"
