"""O envio que chega duas vezes ao banco grava uma vez só (contato/envio_unico.py, migração 0071). As operações rodam com o usuário do ar (compras_app)."""
from __future__ import annotations

import html
import re
import threading
import time
from urllib.parse import urlencode

import pytest

from contato import acesso_do_piloto, db, envio_unico, usuarios_na_tela
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_compra_em_andamento import SENHA, abrir, ate, banco, certo, escolher, escrever, piloto, quem  # noqa: F401
from tests.test_tela_do_piloto import BASE, SEGREDO, pedido

NUMERO, OUTRO = "3f1c9a52-7b0e-4f6d-9c1a-aa0000000001", "3f1c9a52-7b0e-4f6d-9c1a-aa0000000002"


def linhas(con, tabela):
    return con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0]


def cotacao(quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["item_id"]
    return "acao_na_pesquisa_de_precos", "precos.anotar", dict(usuario_id=quem["saude"], processo_id=compra, item_id=item, acao="cotou", empresa="Empresa A", valor="100",
                                                               dia=db.agora_iso()[:10], devolve=False)


def envio_da_secretaria(quem):  # noqa: F811
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    return "andamento_da_compra", "compra.andar", dict(usuario_id=quem["saude"], processo_id=compra, etapa="estudo-tecnico", acao="enviou", por="secretaria")


def cadastro(quem):  # noqa: F811
    return "usuario", "acesso.criar_usuario", dict(usuario_id=quem["central"], email="ana@x.example", nome="Ana", papel="central", secretaria="", **{"senha": SENHA})


def sem_modelo(quem):  # noqa: F811
    return "escolha_da_compra_parecida", "compras_para_escolher.escolher", dict(usuario_id=quem["saude"], processo_id=abrir(quem["saude"]), tipo="estudo_tecnico", origem="sem_modelo",
                                                                               mostradas=[], texto_buscado="cadeira de rodas")


@pytest.mark.parametrize("gravacao", [cotacao, envio_da_secretaria, cadastro, sem_modelo], ids=lambda f: f.__name__)
def test_o_mesmo_envio_grava_uma_vez_e_a_segunda_recebe_a_resposta_da_primeira(banco, quem, gravacao):  # noqa: F811
    tabela, op, dados = gravacao(quem)
    antes = linhas(banco, tabela)
    primeira = certo(op, **dados, envio=NUMERO)
    assert certo(op, **dados, envio=NUMERO) == primeira and linhas(banco, tabela) == antes + 1
    assert "recusado" not in primeira and primeira.get("feito", True) is True and primeira.get("criado", True) is True


def test_o_documento_repetido_nao_abre_outra_versao_nem_chama_o_redator_outra_vez(banco, quem):  # noqa: F811
    """O edital e a minuta são duas gravações do mesmo envio. Se a segunda cai, a primeira volta com chamar=False, e o texto não é escrito nem pago duas vezes."""
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    dados = dict(usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", de_novo=True)
    antes = linhas(banco, "documento_do_processo")
    primeira = certo("documento.comecar", **dados, envio=NUMERO)
    banco.execute("UPDATE documento_do_processo SET comecou_em = '2026-12-01T08:00:00-03:00'")      # o envio repetido chega muito depois do segundo clique
    assert primeira["chamar"] is True and certo("documento.comecar", **dados, envio=NUMERO) == {**primeira, "chamar": False}
    assert linhas(banco, "documento_do_processo") == antes + 1


def test_toda_gravacao_da_lista_marca_o_envio(banco, quem):  # noqa: F811
    """A marca nasce em acao_do_usuario. A gravação que entrasse na lista sem passar por lá gravaria duas vezes sem ninguém notar."""
    saude, central = quem["saude"], quem["central"]
    escrita = abrir(saude)
    escolher(saude, escrita)
    escrever(saude, escrita, "estudo_tecnico")
    parte = certo("documento.ler", usuario_id=saude, processo_id=escrita, tipo="estudo_tecnico")["partes"][0]
    ana = certo("acesso.criar_usuario", usuario_id=central, email="bia@x.example", nome="Bia", papel="secretaria", secretaria="saude", **{"senha": SENHA})["id"]
    _, _, precos = cotacao(quem)
    no_item = {k: precos[k] for k in ("usuario_id", "processo_id", "item_id")}
    feitas = dict([sem_modelo(quem)[1:], envio_da_secretaria(quem)[1:], cadastro(quem)[1:], ("precos.anotar", precos),
                   ("consultadas.anotar", {**no_item, "acao": "consultou", "empresa": "Empresa Z", "cnpj": "", "dia": precos["dia"]}),
                   ("precos.justificar_todas", dict(usuario_id=saude, processo_id=precos["processo_id"])),
                   ("compra.anotar", dict(usuario_id=saude, processo_id=escrita, etapa="pedido", campos={"processo_no_sei": "2026.1"})),
                   ("documento.corrigir_parte", dict(usuario_id=saude, processo_id=escrita, tipo="estudo_tecnico", ordem=parte["ordem"], texto="Outro texto.", sobre=parte["id"])),
                   ("documento.escrever_parte_de_novo", dict(usuario_id=saude, processo_id=escrita, tipo="estudo_tecnico", ordem=parte["ordem"])),
                   ("documento.comecar", dict(usuario_id=saude, processo_id=escrita, tipo="estudo_tecnico", de_novo=True)),
                   ("acesso.nomear_aprovador", dict(usuario_id=central, alvo_id=ana, tipos=[usuarios_na_tela.APROVA[0][1]], secretaria="saude")),
                   ("acesso.mudar_usuario", dict(usuario_id=central, alvo_id=ana, **usuarios_na_tela.MUDANCAS["bloquear"])),
                   ("acesso.apagar_conta", dict(usuario_id=central, alvo_id=ana))])
    assert set(feitas) == envio_unico.GRAVACOES
    for n, (op, dados) in enumerate(feitas.items(), 1):
        assert "recusado" not in certo(op, **dados, envio=NUMERO) and linhas(banco, "envio_da_tela") == n, op


def test_outro_numero_ou_outro_conteudo_e_outro_envio(banco, quem):  # noqa: F811
    tabela, op, dados = cotacao(quem)
    for mudanca, envio in (({}, NUMERO), ({}, OUTRO), ({"empresa": "Empresa B"}, NUMERO)):
        certo(op, **{**dados, **mudanca}, envio=envio)
    assert linhas(banco, tabela) == linhas(banco, "envio_da_tela") == 3


def test_o_envio_recusado_nao_fica_marcado_e_a_marca_nao_leva_o_que_foi_escrito(banco, quem):  # noqa: F811
    _, op, dados = cadastro(quem)
    assert certo(op, **{**dados, "secretaria": "nao-existe", "papel": "secretaria"}, envio=NUMERO)["criado"] is False and linhas(banco, "envio_da_tela") == 0
    assert certo(op, **dados, envio=NUMERO)["criado"] is True
    guardado = str(dict(banco.execute("SELECT chave, resposta FROM envio_da_tela").fetchone()))
    assert SENHA not in guardado and "ana@x.example" not in guardado and NUMERO not in guardado


def test_sem_a_resposta_guardada_o_repetido_diz_que_ja_foi_e_nao_grava(banco, quem):  # noqa: F811
    """A função morreu entre gravar e guardar a resposta."""
    tabela, op, dados = cotacao(quem)
    certo(op, **dados, envio=NUMERO)
    banco.execute("UPDATE envio_da_tela SET resposta = NULL")
    assert certo(op, **dados, envio=NUMERO) == {"repetido": True} and linhas(banco, tabela) == 1


def test_antes_da_migracao_a_gravacao_segue_sem_a_marca(banco, quem):  # noqa: F811
    """Nos minutos da publicação o código novo encontra o banco sem a tabela."""
    tabela, op, dados = cotacao(quem)
    banco.execute("DROP TABLE envio_da_tela")
    assert certo(op, **dados, envio=NUMERO) == {"feito": True} and linhas(banco, tabela) == 1


def test_os_dois_chegando_juntos_gravam_um(banco, piloto, quem, monkeypatch):  # noqa: F811
    """A primeira vez ainda está rodando quando a página manda de novo. A segunda espera, e recebe a mesma resposta."""
    tabela, op, dados = cotacao(quem)
    de_verdade, respostas, juntos = acesso_do_piloto.dizer_ao_banco_quem_e, [], threading.Barrier(2)
    monkeypatch.setattr(acesso_do_piloto, "dizer_ao_banco_quem_e", lambda con, usuario: (time.sleep(0.4), de_verdade(con, usuario))[1])

    conexoes = [db.conectar("compras", piloto[0], pasta_migracoes=compras_banco.PASTA) for _ in range(2)]
    for con in conexoes:
        compras_banco.executar(con, "ping", {})      # o usuário do ar do teste nasce aqui (tests/usuario_do_ar.py), antes de as duas linhas correrem

    def mandar(con):
        juntos.wait(20)
        respostas.append(compras_banco.executar(con, op, {**dados, "envio": NUMERO}))
        con.close()

    fios = [threading.Thread(target=mandar, args=(con,)) for con in conexoes]
    for fio in fios:
        fio.start()
    for fio in fios:
        fio.join(30)
    assert respostas == [{"feito": True}] * 2 and linhas(banco, tabela) == 1


@pytest.mark.parametrize("numero", ["", "curto", "x" * 65, "com espaço no meio dele", 7])
def test_numero_fora_da_forma_e_recusado(banco, quem, numero):  # noqa: F811
    _, op, dados = cadastro(quem)
    r = compras_banco.handler({"op": op, **dados, "envio": numero})
    assert r["ok"] is False and "envio tem de ser" in r["erro"] and linhas(banco, "envio_da_tela") == 0


def campos_guardados(corpo):
    para = re.search(r'<form id="reenvio" method="post" action="([^"]*)"', corpo)[1]
    return html.unescape(para), [(html.unescape(k), html.unescape(v)) for k, v in re.findall(r'<input type="hidden" name="([^"]*)" value="([^"]*)">', corpo)]


@pytest.fixture
def site(banco, monkeypatch):  # noqa: F811
    """A tela no ar com a função do banco de verdade. As operações de `caem` perdem a resposta uma vez, antes ou depois de gravar."""
    caem = []

    def chamar(op, argumentos, leitura_s=None):
        queda = next((c for c in caem if c[0] == op), None)
        if queda:
            caem.remove(queda)
        if queda and queda[1] == "antes de gravar":
            raise tela.FonteIndisponivel("a conexão caiu no meio")
        r = compras_banco.handler({"op": op, **argumentos})
        if queda:
            raise tela.FonteIndisponivel("a conexão caiu no meio")
        assert r["ok"], r
        return r["resultado"]

    for nome, valor in ((tela.VARIAVEL_FUNCAO, "f"), (tela.VARIAVEL_SEGREDO, SEGREDO), (tela.VARIAVEL_BASE, BASE)):
        monkeypatch.setenv(nome, valor)
    monkeypatch.setattr(tela, "repasse_confere", lambda evento, esperado: True)
    monkeypatch.setattr(tela, "_fonte_do_container", lambda funcao: tela.Fonte(chamar))
    return caem


@pytest.mark.parametrize("quando", ["antes de gravar", "depois de gravar"])
def test_a_devolucao_que_cai_no_meio_volta_na_pagina_e_grava_uma_vez(banco, quem, site, quando):  # noqa: F811
    _, op, dados = envio_da_secretaria(quem)
    certo(op, **dados)
    sessao, antes = tela.abrir_sessao(SEGREDO, quem["central"], None), linhas(banco, "andamento_da_compra")
    campos = {"processo": str(dados["processo_id"]), "acao": "devolveu", "por": "compras", "etapa": dados["etapa"], "motivo": 'Falta o tamanho.\r\nE a cor "azul" <escura>.',
              "token": tela.token_do_formulario(SEGREDO, sessao), "ui_envio": NUMERO}
    site.append((op, quando))
    r = tela.handler(pedido("/compra", "POST", campos, sessao))
    para, guardados = campos_guardados(r["body"])
    assert r["statusCode"] == 503 and para == f"{BASE}/compra" and dict(guardados) == {**tela._campos(urlencode(campos)), "reenvio": "1"}
    assert linhas(banco, "andamento_da_compra") == antes + (quando == "depois de gravar")
    r = tela.handler({**pedido("/compra", "POST", {}, sessao), "body": urlencode(guardados)})
    assert r["statusCode"] == 303 and "feito=devolveu" in r["headers"]["location"] and linhas(banco, "andamento_da_compra") == antes + 1


def test_o_cadastro_que_cai_entre_o_acesso_e_o_que_a_pessoa_aprova_termina_os_dois(banco, quem, site):  # noqa: F811
    """São duas gravações num formulário só. A segunda caiu, e o envio repetido não acha o e-mail repetido: ele segue de onde parou."""
    sessao = tela.abrir_sessao(SEGREDO, quem["central"], None)
    campos = {"nome": "Ana", "email": "ana@x.example", "papel": "secretaria", "secretaria": "saude", "senha": SENHA, "senha2": SENHA, "ui_envio": NUMERO,
              "token": tela.token_do_formulario(SEGREDO, sessao), **{campo: "1" for campo, _, _ in usuarios_na_tela.APROVA}}
    evento = {**pedido("/usuarios", "POST", campos, sessao), "headers": {"x-requested-with": "interface"}}
    site.append(("acesso.nomear_aprovador", "antes de gravar"))
    r = tela.handler(evento)
    assert r["statusCode"] == 503 and SENHA not in r["body"] and linhas(banco, "aprovador_do_documento") == 0
    r = tela.handler(evento)
    assert r["statusCode"] == 200 and "feito=criado" in r["body"]
    assert linhas(banco, "aprovador_do_documento") == len(usuarios_na_tela.APROVA) and len(banco.execute("SELECT 1 FROM usuario WHERE email = 'ana@x.example'").fetchall()) == 1
