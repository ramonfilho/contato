"""O texto da compra de fora guardado no banco do piloto (contato/texto_de_fora.py, migração 0036 do piloto, Decisão 66 de 21/12/2026).

Cobre as três operações da função do banco do piloto (texto_de_fora.gravar_do_navegador, texto_de_fora.gravar_da_noite e
texto_de_fora.quais_tem), a limpeza do texto que vem do navegador, o limite por usuário, as checagens da tabela e quem lê o quê (conferência
de 21/12/2026, porque o servidor não confere o PDF e um usuário logado pode mandar texto falso): o texto do navegador é uma linha de quem o
mandou e só volta a ele, o texto da noite vale para todos e passa na frente, o navegador não grava o arquivo que a noite já leu, a noite
conta como lida só a chave que ela mesma leu, e o leitor de fora da tela (o redator e o que vier) lê só pelo texto_conferido, que devolve
só o texto da noite. A leitura da tela passa por compra_de_fora.estado, com o usuario_id de quem pergunta."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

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
FALSO = "Texto inventado por um usuário logado, que o servidor não tem como conferir contra o PDF do portal. " * 4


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


@pytest.fixture
def outro(piloto):
    return acesso.criar_usuario(piloto, prefeitura="contagem", email="outro@teste.invalid", nome="Outro", papel="central",
                                senha_clara="o" * 20)


def campos(chave: str = CHAVE, seq: int = 1, texto: str = TEXTO, **troca) -> dict:
    return {"chave_compra": chave, "sequencial_documento": seq, "tipo_documento_id": 4, "tipo_documento_nome": "Termo de Referência",
            "titulo": "TR", "paginas": 3, "bytes_do_arquivo": 2048, "texto": texto, **troca}


def do_navegador(piloto, usuario_id: int, **troca) -> dict:
    return compras_banco.executar(piloto, "texto_de_fora.gravar_do_navegador", {"usuario_id": usuario_id, **campos(**troca)})


def da_noite(piloto, metodo: str = "pdftotext", **troca) -> dict:
    return compras_banco.executar(piloto, "texto_de_fora.gravar_da_noite", {"metodo": metodo, **campos(**troca)})


def linhas(piloto, chave: str = CHAVE, seq: int = 1) -> list[dict]:
    return piloto.execute("SELECT * FROM texto_da_compra_de_fora WHERE chave_compra = %s AND sequencial_documento = %s ORDER BY id",
                          (chave, seq)).fetchall()


def estado(piloto, usuario_id: int | None, chaves=(CHAVE,), com_trecho: bool = True) -> dict:
    pedido = {"compras": [{"chave": k, "cnpj": OUTRO} for k in chaves], "tipo": "termo_de_referencia", "com_trecho": com_trecho}
    if usuario_id is not None:
        pedido["usuario_id"] = usuario_id
    return compras_banco.executar(piloto, "compra_de_fora.estado", pedido)


# ------------------------------------------------------------------------------------------------ a gravação

def test_o_navegador_nunca_grava_por_cima_e_cada_arquivo_e_uma_linha_de_cada_usuario(piloto, usuario, outro):
    assert do_navegador(piloto, usuario) == {"gravou": True, "motivo": None}
    assert do_navegador(piloto, usuario, texto="Outro texto do mesmo usuário para o mesmo arquivo da mesma compra. " * 5) == {
        "gravou": False, "motivo": "ja_tem_texto"}
    (gravada,) = linhas(piloto)
    assert gravada["texto"] == TEXTO and gravada["origem"] == "navegador" and gravada["metodo"] == "pdfjs" and gravada["enviado_por"] == usuario
    assert do_navegador(piloto, usuario, seq=2)["gravou"] is True   # outro arquivo da mesma compra é outra linha
    # o outro usuário guarda a própria linha do mesmo arquivo, e a do primeiro fica como estava
    assert do_navegador(piloto, outro, texto=FALSO) == {"gravou": True, "motivo": None}
    assert [(r["enviado_por"], r["texto"]) for r in linhas(piloto)] == [(usuario, TEXTO), (outro, FALSO)]


def test_o_texto_curto_nao_grava(piloto, usuario):
    assert do_navegador(piloto, usuario, texto="  " + "x" * (tf.TEXTO_MINIMO - 1) + "\n\n  ") == {"gravou": False, "motivo": "texto_curto"}
    assert linhas(piloto) == []


def test_cada_usuario_grava_no_maximo_o_limite_por_hora(piloto, usuario, outro, monkeypatch):
    monkeypatch.setattr(tf, "LIMITE_POR_HORA", 2)
    assert [do_navegador(piloto, usuario, seq=s)["motivo"] for s in (1, 2, 3)] == [None, None, "limite_do_usuario"]
    assert do_navegador(piloto, outro, seq=3)["gravou"] is True   # o limite é de cada usuário
    piloto.execute("UPDATE texto_da_compra_de_fora SET gravado_em = now() - interval '61 minutes' WHERE enviado_por = %s", (usuario,))
    assert do_navegador(piloto, usuario, seq=4)["gravou"] is True   # o que passou de uma hora não conta


def test_a_limpeza_tira_controle_e_meio_de_par_e_guarda_a_quebra_de_pagina():
    sujo = "a\x00b\x07c\x1b[31md\x7fe\x85f\ud800g\th\ni\fj\r\nk\rl"
    assert tf.limpar_texto(sujo) == "abc[31mdefg\th\ni\fj\nk\nl"
    c = tf.campos_do_texto(campos(titulo="  Termo\x00 de\n\nReferência  ", tipo_documento_nome=""))
    assert c["titulo"] == "Termo de Referência" and c["tipo_documento_nome"] is None


def test_a_noite_grava_a_propria_linha_ao_lado_da_do_navegador_e_por_cima_da_propria_so_quando_o_texto_muda(piloto, usuario, outro):
    do_navegador(piloto, usuario, texto=FALSO)
    assert da_noite(piloto, texto=TEXTO + " conferido") == {"gravou": True, "motivo": None}
    navegador, noite = linhas(piloto)
    assert (navegador["origem"], navegador["enviado_por"], navegador["texto"]) == ("navegador", usuario, FALSO)
    assert (noite["origem"], noite["metodo"], noite["enviado_por"]) == ("noite", "pdftotext", None) and noite["texto"].endswith("conferido")
    assert da_noite(piloto, texto=TEXTO + " conferido") == {"gravou": False, "motivo": "igual"}
    assert da_noite(piloto, texto=TEXTO + " relido")["gravou"] is True
    assert [r["origem"] for r in linhas(piloto)] == ["navegador", "noite"]   # uma linha da noite por arquivo, sempre
    # o navegador não grava o arquivo que a noite já leu, nem o usuário que nunca mandou nada
    assert do_navegador(piloto, outro) == {"gravou": False, "motivo": "lido_pela_noite"}
    assert do_navegador(piloto, outro, seq=2)["gravou"] is True   # o arquivo que a noite não leu continua aberto
    with pytest.raises(EventoInvalido, match="ao menos 200"):
        da_noite(piloto, seq=2, texto="curto")


def test_quais_tem_conta_como_lida_so_a_chave_que_a_noite_leu_e_diz_quem_pediu_as_outras(piloto, usuario, outro):
    do_navegador(piloto, usuario, seq=3)
    do_navegador(piloto, usuario, seq=1)
    do_navegador(piloto, outro, seq=1, texto=FALSO)
    do_navegador(piloto, usuario, chave=OUTRA)
    da_noite(piloto, chave=OUTRA, seq=2)
    r = compras_banco.executar(piloto, "texto_de_fora.quais_tem", {"chaves": [CHAVE, OUTRA, f"{OUTRO}-1-000009/2026"]})
    assert r["tem"] == {OUTRA: {"origem": "noite", "sequenciais": [2]}}   # o arquivo 1 da OUTRA veio de navegador e não conta
    assert set(r["pedidas"]) == {CHAVE}
    assert {k: v for k, v in r["pedidas"][CHAVE].items() if k != "ultimo_envio"} == {"usuarios": 2, "sequenciais": [1, 3]}
    assert datetime.fromisoformat(r["pedidas"][CHAVE]["ultimo_envio"])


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
    ("compra_de_fora.estado", {"compras": [], "usuario_id": "1"}),
    ("compra_de_fora.estado", {"compras": [], "usuario_id": True}),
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
    # uma linha da noite por arquivo, e uma linha de navegador por arquivo e por usuário
    piloto.execute(inserir, (CHAVE, TEXTO, "noite", None))
    piloto.execute(inserir, (CHAVE, TEXTO, "navegador", usuario))
    for valores in ((CHAVE, TEXTO, "noite", None), (CHAVE, TEXTO, "navegador", usuario)):
        with pytest.raises(psycopg.errors.UniqueViolation):
            piloto.execute(inserir, valores)


# ------------------------------------------------------------------------------------------------ quem lê o quê

def test_o_texto_do_navegador_so_volta_a_quem_o_mandou(piloto, usuario, outro):
    do_navegador(piloto, usuario, texto="Texto do navegador sobre a piscina. " * 10)
    meu = estado(piloto, usuario, chaves=(OUTRA, CHAVE))
    assert meu["compras"][CHAVE]["tem_arquivo_lido"] and not meu["compras"][OUTRA]["tem_arquivo_lido"]
    assert meu["trecho"] == {"chave_compra": CHAVE, "tipo": None, "titulo": "Termo de Referência · TR", "paginas": None,
                             "paginas_do_arquivo": 3, "texto": " ".join(("Texto do navegador sobre a piscina. " * 10).split()),
                             "origem": "navegador"}
    for quem in (outro, None):   # o outro servidor, e quem pergunta sem dizer quem é, não recebem o texto do navegador
        dele = estado(piloto, quem)
        assert not dele["compras"][CHAVE]["tem_arquivo_lido"] and dele["trecho"] is None
    assert tf.chaves_com_texto(piloto, chaves=[CHAVE, OUTRA], usuario_id=usuario) == {CHAVE}
    assert tf.chaves_com_texto(piloto, chaves=[CHAVE, OUTRA], usuario_id=outro) == set()
    assert tf.trecho_da_tela(piloto, chave_compra=CHAVE, usuario_id=outro, tamanho=100) is None
    # o texto falso que o outro manda do mesmo arquivo volta só a ele, e o primeiro continua vendo o próprio
    do_navegador(piloto, outro, texto=FALSO)
    assert estado(piloto, outro)["trecho"]["texto"].startswith("Texto inventado")
    assert estado(piloto, usuario)["trecho"]["texto"].startswith("Texto do navegador")


def test_o_texto_da_noite_chega_a_todos_e_passa_na_frente_do_navegador(piloto, usuario, outro):
    do_navegador(piloto, usuario, seq=1, texto=FALSO)
    da_noite(piloto, seq=2, texto="Texto que a noite leu sobre a piscina. " * 10)
    for quem in (usuario, outro, None):
        r = estado(piloto, quem)
        assert r["compras"][CHAVE]["tem_arquivo_lido"], quem
        assert r["trecho"]["origem"] == "noite" and r["trecho"]["texto"].startswith("Texto que a noite leu"), quem
    longo = estado(piloto, usuario)
    assert len(longo["trecho"]["texto"]) <= 1200
    sem = estado(piloto, outro, com_trecho=False)
    assert sem["trecho"] is None and sem["compras"][CHAVE]["tem_arquivo_lido"]


def test_o_leitor_de_fora_da_tela_recebe_so_o_texto_da_noite(piloto, usuario, outro):
    do_navegador(piloto, usuario, seq=1, texto=FALSO)
    do_navegador(piloto, outro, seq=3, texto=FALSO)
    assert tf.texto_conferido(piloto, chave_compra=CHAVE) == []   # só texto de navegador: nada conferido
    da_noite(piloto, seq=2, texto="Texto que a noite leu sobre a piscina. " * 10)
    da_noite(piloto, seq=1, texto=TEXTO)
    conferido = tf.texto_conferido(piloto, chave_compra=CHAVE)
    assert [(c["sequencial_documento"], c["metodo"]) for c in conferido] == [(1, "pdftotext"), (2, "pdftotext")]
    assert conferido[0]["texto"] == TEXTO and all("Texto inventado" not in c["texto"] for c in conferido)
    assert "enviado_por" not in conferido[0]
    for ruim in ("TCE-1", None, 1):
        with pytest.raises(tf.EntradaInvalida):
            tf.texto_conferido(piloto, chave_compra=ruim)


def test_so_o_modulo_do_texto_le_a_tabela():
    """A regra de quem lê o quê mora num lugar só: nenhum outro módulo do sistema (nem script) monta SQL na tabela do texto, e o leitor que
    vier (o redator) tem de passar pelo texto_conferido, que devolve só o texto da noite."""
    raiz = Path(tf.__file__).resolve().parent.parent
    sql = re.compile(r"\b(FROM|JOIN|INTO|UPDATE|TABLE)\s+texto_da_compra_de_fora\b", re.IGNORECASE)
    fora = [str(p.relative_to(raiz)) for pasta in ("contato", "scripts") for p in (raiz / pasta).rglob("*.py")
            if p.name != "texto_de_fora.py" and sql.search(p.read_text(encoding="utf-8"))]
    assert fora == []
