"""O texto da compra de fora guardado para o próximo servidor (contato/texto_de_fora.py, migração 0036 do piloto, Decisão 66 de 21/12/2026).

Cobre as três operações da função do banco do piloto (texto_de_fora.gravar_do_navegador, texto_de_fora.gravar_da_noite e
texto_de_fora.quais_tem), a limpeza do texto que vem do navegador, o limite por usuário, a regra de que o navegador nunca grava por cima e a
noite sim, as checagens da tabela e a leitura do texto guardado por compra_de_fora.estado, que a tela usa para mostrar o começo dele."""
from __future__ import annotations

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato import texto_de_fora as tf
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_busca_fora_de_contagem import OUTRO

CHAVE = f"{OUTRO}-1-000001/2026"
OUTRA = f"{OUTRO}-1-000002/2026"
TEXTO = "Termo de referência para contratação de empresa especializada em limpeza e manutenção de piscina. " * 4


@pytest.fixture
def piloto(novo_banco_url):
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    yield con
    con.close()


@pytest.fixture
def usuario(piloto):
    return acesso.criar_usuario(piloto, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central",
                                senha_clara="c" * 20)


def campos(chave: str = CHAVE, seq: int = 1, texto: str = TEXTO, **troca) -> dict:
    return {"chave_compra": chave, "sequencial_documento": seq, "tipo_documento_id": 4, "tipo_documento_nome": "Termo de Referência",
            "titulo": "TR", "paginas": 3, "bytes_do_arquivo": 2048, "texto": texto, **troca}


def do_navegador(piloto, usuario_id: int, **troca) -> dict:
    return compras_banco.executar(piloto, "texto_de_fora.gravar_do_navegador", {"usuario_id": usuario_id, **campos(**troca)})


def da_noite(piloto, metodo: str = "pdftotext", **troca) -> dict:
    return compras_banco.executar(piloto, "texto_de_fora.gravar_da_noite", {"metodo": metodo, **campos(**troca)})


def linha(piloto, chave: str = CHAVE, seq: int = 1) -> dict:
    return piloto.execute("SELECT * FROM texto_da_compra_de_fora WHERE chave_compra = %s AND sequencial_documento = %s", (chave, seq)).fetchone()


def test_o_navegador_nunca_grava_por_cima_e_cada_arquivo_e_uma_linha(piloto, usuario):
    assert do_navegador(piloto, usuario) == {"gravou": True, "motivo": None}
    assert do_navegador(piloto, usuario, texto="Outro texto, de outra pessoa, para o mesmo arquivo da mesma compra. " * 5) == {
        "gravou": False, "motivo": "ja_tem_texto"}
    gravada = linha(piloto)
    assert gravada["texto"] == TEXTO and gravada["origem"] == "navegador" and gravada["metodo"] == "pdfjs" and gravada["enviado_por"] == usuario
    assert do_navegador(piloto, usuario, seq=2)["gravou"] is True   # outro arquivo da mesma compra é outra linha


def test_o_texto_curto_nao_grava(piloto, usuario):
    assert do_navegador(piloto, usuario, texto="  " + "x" * (tf.TEXTO_MINIMO - 1) + "\n\n  ") == {"gravou": False, "motivo": "texto_curto"}
    assert linha(piloto) is None


def test_cada_usuario_grava_no_maximo_o_limite_por_hora(piloto, usuario, monkeypatch):
    monkeypatch.setattr(tf, "LIMITE_POR_HORA", 2)
    outro = acesso.criar_usuario(piloto, prefeitura="contagem", email="outro@teste.invalid", nome="Outro", papel="central",
                                 senha_clara="o" * 20)
    assert [do_navegador(piloto, usuario, seq=s)["motivo"] for s in (1, 2, 3)] == [None, None, "limite_do_usuario"]
    assert do_navegador(piloto, outro, seq=3)["gravou"] is True   # o limite é de cada usuário
    piloto.execute("UPDATE texto_da_compra_de_fora SET gravado_em = now() - interval '61 minutes' WHERE enviado_por = %s", (usuario,))
    assert do_navegador(piloto, usuario, seq=4)["gravou"] is True   # o que passou de uma hora não conta


def test_a_limpeza_tira_controle_e_meio_de_par_e_guarda_a_quebra_de_pagina():
    sujo = "a\x00b\x07c\x1b[31md\x7fe\x85f\ud800g\th\ni\fj\r\nk\rl"
    assert tf.limpar_texto(sujo) == "abc[31mdefg\th\ni\fj\nk\nl"
    c = tf.campos_do_texto(campos(titulo="  Termo\x00 de\n\nReferência  ", tipo_documento_nome=""))
    assert c["titulo"] == "Termo de Referência" and c["tipo_documento_nome"] is None


def test_a_noite_grava_por_cima_do_navegador_e_por_cima_da_propria_so_quando_o_texto_muda(piloto, usuario):
    do_navegador(piloto, usuario)
    assert da_noite(piloto, texto=TEXTO + " conferido") == {"gravou": True, "motivo": None}
    lida = linha(piloto)
    assert (lida["origem"], lida["metodo"], lida["enviado_por"]) == ("noite", "pdftotext", None) and lida["texto"].endswith("conferido")
    assert da_noite(piloto, texto=TEXTO + " conferido") == {"gravou": False, "motivo": "igual"}
    assert da_noite(piloto, texto=TEXTO + " relido")["gravou"] is True
    assert do_navegador(piloto, usuario) == {"gravou": False, "motivo": "ja_tem_texto"}   # o navegador não desfaz a leitura da noite
    with pytest.raises(EventoInvalido, match="ao menos 200"):
        da_noite(piloto, seq=2, texto="curto")


def test_quais_tem_diz_a_origem_e_os_arquivos_de_cada_chave(piloto, usuario):
    do_navegador(piloto, usuario, seq=3)
    do_navegador(piloto, usuario, seq=1)
    do_navegador(piloto, usuario, chave=OUTRA)
    da_noite(piloto, chave=OUTRA, seq=2)
    r = compras_banco.executar(piloto, "texto_de_fora.quais_tem", {"chaves": [CHAVE, OUTRA, f"{OUTRO}-1-000009/2026"]})
    assert r == {"tem": {CHAVE: {"origem": "navegador", "sequenciais": [1, 3]}, OUTRA: {"origem": "noite", "sequenciais": [1, 2]}}}


@pytest.mark.parametrize("op, argumentos", [
    ("texto_de_fora.gravar_do_navegador", {"usuario_id": 1, **campos(), "x": 1}),
    ("texto_de_fora.gravar_do_navegador", {k: v for k, v in {"usuario_id": 1, **campos()}.items() if k != "titulo"}),
    ("texto_de_fora.gravar_do_navegador", {"usuario_id": 99999, **campos()}),
    ("texto_de_fora.gravar_do_navegador", {"usuario_id": True, **campos()}),
    ("texto_de_fora.gravar_da_noite", {"metodo": "", **campos()}),
    ("texto_de_fora.gravar_da_noite", {"metodo": "m" * 41, **campos()}),
    ("texto_de_fora.gravar_da_noite", {"metodo": "pdftotext", **campos(chave="TCE-1")}),
    ("texto_de_fora.gravar_da_noite", {"metodo": "pdftotext", **campos(seq=0)}),
    ("texto_de_fora.gravar_da_noite", {"metodo": "pdftotext", **campos(tipo_documento_id="4")}),
    ("texto_de_fora.gravar_da_noite", {"metodo": "pdftotext", **campos(paginas=tf.PAGINAS_MAXIMO + 1)}),
    ("texto_de_fora.gravar_da_noite", {"metodo": "pdftotext", **campos(bytes_do_arquivo=0)}),
    ("texto_de_fora.gravar_da_noite", {"metodo": "pdftotext", **campos(texto=None)}),
    ("texto_de_fora.gravar_da_noite", {"metodo": "pdftotext", **campos(texto="x" * (tf.TEXTO_MAXIMO + 1))}),
    ("texto_de_fora.quais_tem", {"chaves": []}),
    ("texto_de_fora.quais_tem", {"chaves": CHAVE}),
    ("texto_de_fora.quais_tem", {"chaves": [CHAVE] * (tf.MAXIMO_DE_CHAVES + 1)}),
    ("texto_de_fora.quais_tem", {"chaves": [1]}),
])
def test_entrada_fora_do_formato_e_recusada(piloto, op, argumentos):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(piloto, op, argumentos)


def test_a_tabela_recusa_o_que_a_operacao_nunca_manda(piloto, usuario):
    inserir = ("INSERT INTO texto_da_compra_de_fora (chave_compra, sequencial_documento, texto, paginas, origem, metodo, enviado_por) "
               "VALUES (%s, 1, %s, 1, %s, 'm', %s)")
    for valores, erro in (((CHAVE, TEXTO, "navegador", None), psycopg.errors.CheckViolation),   # texto de navegador sem quem mandou
                          ((CHAVE, TEXTO, "noite", usuario), psycopg.errors.CheckViolation),     # texto da noite com usuário
                          (("chave-solta", TEXTO, "noite", None), psycopg.errors.CheckViolation),
                          ((CHAVE, "curto", "noite", None), psycopg.errors.CheckViolation),
                          ((CHAVE, TEXTO, "outra", None), psycopg.errors.CheckViolation),
                          ((CHAVE, TEXTO, "navegador", 99999), psycopg.errors.ForeignKeyViolation)):
        with pytest.raises(erro):
            piloto.execute(inserir, valores)


def test_o_estado_le_o_texto_guardado_com_a_noite_antes_do_navegador(piloto, usuario):
    do_navegador(piloto, usuario, seq=1, texto="Texto do navegador sobre a piscina. " * 10)
    pedido = {"compras": [{"chave": OUTRA, "cnpj": OUTRO}, {"chave": CHAVE, "cnpj": OUTRO}], "tipo": "termo_de_referencia", "com_trecho": True}
    r = compras_banco.executar(piloto, "compra_de_fora.estado", pedido)
    assert r["compras"][CHAVE]["tem_arquivo_lido"] and not r["compras"][OUTRA]["tem_arquivo_lido"]
    assert r["trecho"] == {"chave_compra": CHAVE, "tipo": None, "titulo": "Termo de Referência · TR", "paginas": None, "paginas_do_arquivo": 3,
                           "texto": " ".join(("Texto do navegador sobre a piscina. " * 10).split()), "origem": "navegador"}
    da_noite(piloto, seq=2, texto="Texto que a noite leu sobre a piscina. " * 10)
    r = compras_banco.executar(piloto, "compra_de_fora.estado", pedido)
    assert r["trecho"]["origem"] == "noite" and r["trecho"]["texto"].startswith("Texto que a noite leu")
    longo = compras_banco.executar(piloto, "compra_de_fora.estado", {**pedido, "compras": [{"chave": CHAVE, "cnpj": OUTRO}]})
    assert len(longo["trecho"]["texto"]) <= 1200
    sem = compras_banco.executar(piloto, "compra_de_fora.estado", {**pedido, "com_trecho": False})
    assert sem["trecho"] is None and sem["compras"][CHAVE]["tem_arquivo_lido"]
