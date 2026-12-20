"""O anexo da cotação (contato/anexo_da_cotacao.py e anexo_da_cotacao_no_banco.py, migração 0037), num banco de teste e num S3 de mentira.
Nada vai à nuvem: o armazém é um dicionário em memória e os usuários e senhas são fictícios.

A prova que o desenho do cartão pede: o anexo é recusado a quem é de outra secretaria (envio e leitura), o envio sem o token da sessão dá 403
sem gravar, há limite de tamanho e de tipo, e o arquivo guardado volta igual ao enviado."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import io
import zipfile
from urllib.parse import urlencode

import pytest

from contato import acesso_do_piloto as acesso
from contato import anexo_da_cotacao as anexo
from contato import anexo_da_cotacao_no_banco as no_banco
from contato import db
from contato import tela_do_piloto as tela
from contato.lambdas import EventoInvalido, compras_banco

BASE = "/prefeituras/compras"
SEGREDO = "x" * 40
CHAVES = {"central": "central-teste-0001", "saude": "saude-teste-0002", "educacao": "educacao-teste-0003"}
LIMITE = anexo.TAMANHO_MAXIMO
HOJE = dt.datetime.now(db.FUSO).date()
PDF = b"%PDF-1.7\n" + bytes(range(256)) * 40 + b"\r\n--fim--\r\n%%EOF"  # com todos os bytes, inclusive os que parecem quebra de linha


class ArmazemDeMentira:
    def __init__(self):
        self.objetos: dict[str, bytes] = {}
        self.tipos: dict[str, str] = {}
        self.leituras: list[str] = []

    def gravar(self, chave, conteudo, tipo_de_conteudo):
        self.objetos[chave] = conteudo
        self.tipos[chave] = tipo_de_conteudo

    def ler(self, chave):
        self.leituras.append(chave)
        return self.objetos.get(chave)

    def apagar(self, chave):
        self.objetos.pop(chave, None)


@pytest.fixture
def armazem(monkeypatch):
    a = ArmazemDeMentira()
    monkeypatch.setattr(anexo, "_armazem", lambda: a)
    return a


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste", papel="central",
                         senha_clara=CHAVES["central"])
    for sec in ("saude", "educacao"):
        acesso.criar_usuario(conexao, prefeitura="contagem", email=f"{sec}@teste.invalid", nome=f"{sec} de teste", papel="secretaria",
                             secretaria=sec, senha_clara=CHAVES[sec])
    yield conexao
    conexao.close()


@pytest.fixture
def fonte(con):
    return tela.fonte_direta(con)


def pedido(rota, metodo="GET", sessao=None, consulta=None, corpo=None, tipo=None):
    evento = {"rawPath": BASE + rota, "requestContext": {"http": {"method": metodo}}, "cookies": [], "headers": {}}
    if consulta is not None:
        evento["rawQueryString"] = consulta
    if sessao:
        evento["cookies"].append(f"{tela.COOKIE}={sessao}")
    if corpo is not None:
        evento["body"] = base64.b64encode(corpo).decode()
        evento["isBase64Encoded"] = True
        evento["headers"]["content-type"] = tipo or "application/x-www-form-urlencoded"
    return evento


def tratar(fonte, *args, **kw):
    return tela.tratar(pedido(*args, **kw), fonte, SEGREDO, BASE)


def sessao_de(fonte, quem):
    corpo = urlencode({"email": f"{quem}@teste.invalid", "senha": CHAVES[quem]}).encode()
    r = tratar(fonte, "/entrar", "POST", corpo=corpo)
    cookie = next(c for c in r["cookies"] if c.startswith(tela.COOKIE + "="))
    return cookie.split(";")[0].split("=", 1)[1]


def multipart(campos: dict, arquivo: tuple[str, bytes] | None):
    f = "----limite-de-teste-7f3a"
    partes = b""
    for k, v in campos.items():
        partes += f'--{f}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    if arquivo:
        partes += (f'--{f}\r\nContent-Disposition: form-data; name="arquivo"; filename="{arquivo[0]}"\r\n'
                   "Content-Type: application/octet-stream\r\n\r\n").encode() + arquivo[1] + b"\r\n"
    return partes + f"--{f}--\r\n".encode(), f"multipart/form-data; boundary={f}"


def enviar(fonte, quem_sessao, processo, arquivo=("cotacao.pdf", PDF), data=None, token="certo"):
    """Manda o formulário de envio. token="certo" calcula o da sessão, e None tira o campo."""
    data = (HOJE - dt.timedelta(days=3)).isoformat() if data is None else data
    campos = {"data_da_cotacao": data}
    if token == "certo":
        campos["token"] = anexo.token_do_envio(SEGREDO, quem_sessao)
    elif token is not None:
        campos["token"] = token
    corpo, tipo = multipart(campos, arquivo)
    return tratar(fonte, "/anexos", "POST", sessao=quem_sessao, consulta=f"processo={processo}", corpo=corpo, tipo=tipo)


def abrir_processo(fonte, quem, secretaria, ref="2026/1"):
    r = fonte.abrir_processo(fonte_id(fonte, quem), {"sistema": "edital-com-ia", "secretaria": secretaria, "referencia": ref, "titulo": "Luvas"})
    assert r["aberto"] is True
    return r["id"]


def fonte_id(fonte, quem):
    return fonte.entrar(f"{quem}@teste.invalid", CHAVES[quem])["usuario"]["id"]


def linhas(con):
    return con.execute("SELECT * FROM anexo_da_cotacao ORDER BY id").fetchall()


@pytest.fixture
def processo_da_saude(fonte):
    return abrir_processo(fonte, "saude", "saude")


# ---------------------------------------------------------------------------------------------------------

def test_o_arquivo_guardado_volta_igual_ao_enviado(fonte, con, armazem, processo_da_saude):
    sessao = sessao_de(fonte, "saude")
    r = enviar(fonte, sessao, processo_da_saude)
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith(f"/anexos?processo={processo_da_saude}&enviado=1")
    (linha,) = linhas(con)
    assert linha["chave_do_arquivo"].startswith(f"anexos-da-cotacao/{processo_da_saude}/") and linha["chave_do_arquivo"].endswith(".pdf")
    assert armazem.objetos[linha["chave_do_arquivo"]] == PDF  # no S3 o arquivo está inteiro
    assert linha["sha256"] == hashlib.sha256(PDF).hexdigest() and linha["tamanho_em_bytes"] == len(PDF)
    assert linha["data_da_cotacao"] == HOJE - dt.timedelta(days=3) and linha["nome_do_arquivo"] == "cotacao.pdf"
    baixado = tratar(fonte, f"/anexos/{linha['id']}", sessao=sessao)
    assert baixado["statusCode"] == 200 and baixado["isBase64Encoded"] is True
    assert base64.b64decode(baixado["body"]) == PDF  # e na leitura ele volta byte a byte igual
    assert baixado["headers"]["content-type"] == "application/pdf" and baixado["headers"]["content-disposition"].startswith("attachment;")
    assert baixado["headers"]["x-content-type-options"] == "nosniff"


def test_a_pagina_mostra_o_anexo_e_o_formulario_com_o_token(fonte, armazem, processo_da_saude):
    sessao = sessao_de(fonte, "saude")
    vazia = tratar(fonte, "/anexos", sessao=sessao, consulta=f"processo={processo_da_saude}")
    assert vazia["statusCode"] == 200 and anexo.token_do_envio(SEGREDO, sessao) in vazia["body"] and "Nenhum anexo" in vazia["body"]
    enviar(fonte, sessao, processo_da_saude, arquivo=("preço <b>.pdf", PDF), data="2026-06-01")
    cheia = tratar(fonte, "/anexos", sessao=sessao, consulta=f"processo={processo_da_saude}&enviado=1")["body"]
    assert "preço &lt;b&gt;.pdf" in cheia and "01/06/2026" in cheia and "Anexo guardado" in cheia and "<b>.pdf" not in cheia


def test_o_anexo_e_recusado_a_quem_e_de_outra_secretaria_no_envio(fonte, con, armazem, processo_da_saude):
    outra = sessao_de(fonte, "educacao")
    r = enviar(fonte, outra, processo_da_saude)
    inexistente = enviar(fonte, outra, 999999)
    assert r["statusCode"] == 404 and r["body"] == inexistente["body"]  # igual ao processo que não existe
    assert linhas(con) == [] and armazem.objetos == {}  # nada foi ao S3 nem ao banco
    assert tratar(fonte, "/anexos", sessao=outra, consulta=f"processo={processo_da_saude}")["statusCode"] == 404


def test_o_anexo_e_recusado_a_quem_e_de_outra_secretaria_na_leitura(fonte, con, armazem, processo_da_saude):
    enviar(fonte, sessao_de(fonte, "saude"), processo_da_saude)
    (linha,) = linhas(con)
    armazem.leituras.clear()
    outra = sessao_de(fonte, "educacao")
    r = tratar(fonte, f"/anexos/{linha['id']}", sessao=outra)
    assert r["statusCode"] == 404 and r["body"] == tratar(fonte, "/anexos/999999", sessao=outra)["body"]
    assert armazem.leituras == []  # o S3 nem foi consultado
    assert tratar(fonte, f"/anexos/{linha['id']}")["statusCode"] == 303  # sem login vai à tela de entrada
    central = sessao_de(fonte, "central")  # o setor central vê todas as secretarias da prefeitura
    assert base64.b64decode(tratar(fonte, f"/anexos/{linha['id']}", sessao=central)["body"]) == PDF


@pytest.mark.parametrize("token", [None, "", "errado", "0" * 64])
def test_envio_sem_o_token_da_sessao_da_403_e_nao_grava(fonte, con, armazem, processo_da_saude, token):
    r = enviar(fonte, sessao_de(fonte, "saude"), processo_da_saude, token=token)
    assert r["statusCode"] == 403
    assert linhas(con) == [] and armazem.objetos == {}


def test_o_token_de_outra_sessao_nao_vale_e_sem_sessao_tambem_da_403(fonte, con, armazem, processo_da_saude):
    minha, outra = sessao_de(fonte, "saude"), sessao_de(fonte, "educacao")
    assert enviar(fonte, minha, processo_da_saude, token=anexo.token_do_envio(SEGREDO, outra))["statusCode"] == 403
    assert enviar(fonte, None, processo_da_saude, token=anexo.token_do_envio(SEGREDO, None))["statusCode"] == 403
    assert enviar(fonte, None, processo_da_saude, token=anexo.token_do_envio(SEGREDO, minha))["statusCode"] == 403
    assert linhas(con) == [] and armazem.objetos == {}


def test_o_envio_sem_token_nao_chega_a_perguntar_ao_banco(armazem):
    chamadas = []

    class Fonte:
        def _chamar(self, op, args):
            chamadas.append(op)
            raise AssertionError("o banco nao deveria ser chamado")

    corpo, tipo = multipart({"data_da_cotacao": "2026-01-01"}, ("c.pdf", PDF))
    r = tela.tratar(pedido("/anexos", "POST", sessao=tela.abrir_sessao(SEGREDO, 7), consulta="processo=1", corpo=corpo, tipo=tipo), Fonte(), SEGREDO, BASE)
    assert r["statusCode"] == 403 and chamadas == [] and armazem.objetos == {}


def test_o_limite_de_tamanho_vale_no_byte(fonte, con, armazem, processo_da_saude):
    sessao = sessao_de(fonte, "saude")
    no_limite = b"%PDF-" + b"a" * (LIMITE - 5)
    assert enviar(fonte, sessao, processo_da_saude, arquivo=("limite.pdf", no_limite))["statusCode"] == 303
    um_a_mais = b"%PDF-" + b"a" * (LIMITE - 4)
    r = enviar(fonte, sessao, processo_da_saude, arquivo=("grande.pdf", um_a_mais))
    assert r["statusCode"] == 413 and "4 MB" in r["body"]
    vazio = enviar(fonte, sessao, processo_da_saude, arquivo=("vazio.pdf", b""))
    assert vazio["statusCode"] == 400
    assert [l["nome_do_arquivo"] for l in linhas(con)] == ["limite.pdf"] and len(armazem.objetos) == 1


def _zip(*nomes):
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        for n in nomes:
            z.writestr(n, "x")
    return saida.getvalue()


@pytest.mark.parametrize("nome,conteudo,codigo", [
    ("virus.exe", b"MZ\x90\x00", 415), ("sem_extensao", PDF, 415), ("nota.txt", b"texto", 415), ("pagina.html", b"<script>", 415),
    ("falso.pdf", b"\x89PNG\r\n\x1a\n....", 415), ("falso.png", PDF, 415), ("falso.jpg", b"GIF89a", 415),
    ("falso.docx", b"nao e zip", 415), ("zip.docx", _zip("xl/sheet.xml"), 415), ("zip.xlsx", _zip("word/document.xml"), 415),
    ("duplo.pdf.exe", PDF, 415),
])
def test_tipo_fora_da_lista_ou_com_conteudo_diferente_do_nome_e_recusado(fonte, con, armazem, processo_da_saude, nome, conteudo, codigo):
    r = enviar(fonte, sessao_de(fonte, "saude"), processo_da_saude, arquivo=(nome, conteudo))
    assert r["statusCode"] == codigo
    assert linhas(con) == [] and armazem.objetos == {}


@pytest.mark.parametrize("nome,conteudo,tipo", [
    ("a.PDF", PDF, "pdf"), ("a.png", b"\x89PNG\r\n\x1a\n" + b"1", "png"), ("a.jpg", b"\xff\xd8\xff\xe0", "jpg"), ("a.JPEG", b"\xff\xd8\xff\xe0", "jpg"),
    ("a.docx", _zip("word/document.xml"), "docx"), ("a.xlsx", _zip("xl/workbook.xml"), "xlsx"),
])
def test_os_cinco_tipos_aceitos(fonte, con, armazem, processo_da_saude, nome, conteudo, tipo):
    assert enviar(fonte, sessao_de(fonte, "saude"), processo_da_saude, arquivo=(nome, conteudo))["statusCode"] == 303
    (linha,) = linhas(con)
    assert linha["tipo"] == tipo and armazem.tipos[linha["chave_do_arquivo"]] == anexo.TIPOS[tipo]


@pytest.mark.parametrize("data", ["", "ontem", "2026-13-40", "2999-01-01", "1999-12-31"])
def test_data_da_cotacao_invalida_ou_no_futuro_e_recusada(fonte, con, armazem, processo_da_saude, data):
    assert enviar(fonte, sessao_de(fonte, "saude"), processo_da_saude, data=data or " ")["statusCode"] == 400
    assert linhas(con) == [] and armazem.objetos == {}


def test_sem_arquivo_no_formulario_e_recusado(fonte, con, armazem, processo_da_saude):
    assert enviar(fonte, sessao_de(fonte, "saude"), processo_da_saude, arquivo=None)["statusCode"] == 400


def test_nome_com_pasta_e_controle_fica_so_com_o_nome(fonte, con, armazem, processo_da_saude):
    enviar(fonte, sessao_de(fonte, "saude"), processo_da_saude, arquivo=("..\\..\\etc/passwd\x01.pdf", PDF))
    (linha,) = linhas(con)
    assert linha["nome_do_arquivo"] == "passwd.pdf" and ".." not in linha["chave_do_arquivo"]


def test_registro_que_falha_tira_o_arquivo_do_s3(fonte, con, armazem, processo_da_saude, monkeypatch):
    real = compras_banco.executar

    def falha(con_, op, args):
        if op == "anexo_da_cotacao.registrar":
            return {"registrado": False, "texto": "motivo de teste"}
        return real(con_, op, args)

    monkeypatch.setattr(compras_banco, "executar", falha)
    r = enviar(fonte, sessao_de(fonte, "saude"), processo_da_saude)
    assert r["statusCode"] == 400 and "motivo de teste" in r["body"]
    assert armazem.objetos == {} and linhas(con) == []


def test_arquivo_adulterado_no_s3_nao_e_entregue(fonte, con, armazem, processo_da_saude):
    sessao = sessao_de(fonte, "saude")
    enviar(fonte, sessao, processo_da_saude)
    (linha,) = linhas(con)
    armazem.objetos[linha["chave_do_arquivo"]] = PDF + b"x"
    assert tratar(fonte, f"/anexos/{linha['id']}", sessao=sessao)["statusCode"] == 502
    del armazem.objetos[linha["chave_do_arquivo"]]
    assert tratar(fonte, f"/anexos/{linha['id']}", sessao=sessao)["statusCode"] == 502


def test_sem_balde_configurado_a_tela_responde_503_e_nao_grava(fonte, con, processo_da_saude, monkeypatch):
    monkeypatch.delenv(anexo.VARIAVEL_BALDE, raising=False)
    assert enviar(fonte, sessao_de(fonte, "saude"), processo_da_saude)["statusCode"] == 503 and linhas(con) == []


def test_rotas_que_nao_existem_dao_404(fonte):
    sessao = sessao_de(fonte, "saude")
    for rota in ("/anexos/abc", "/anexos/1/2", "/anexos/../x"):
        assert tratar(fonte, rota, sessao=sessao)["statusCode"] == 404
    assert tratar(fonte, "/anexos", sessao=sessao)["statusCode"] == 404  # sem ?processo
    assert tratar(fonte, "/anexos/1", "DELETE", sessao=sessao)["statusCode"] == 404
    assert tratar(fonte, "/anexos")["statusCode"] == 303  # sem login, a tela de entrada


# ---------------------------------------------------------------------------------------------------------
# O banco, sem passar pela tela.

def test_o_banco_nao_deixa_mudar_nem_apagar_anexo_e_a_regra_vale_mesmo_sem_a_tela(fonte, con, armazem, processo_da_saude):
    import psycopg

    enviar(fonte, sessao_de(fonte, "saude"), processo_da_saude)
    saude, educacao = fonte_id(fonte, "saude"), fonte_id(fonte, "educacao")
    assert len(no_banco.listar(con, saude, processo_da_saude)["anexos"]) == 1
    assert no_banco.listar(con, educacao, processo_da_saude) == {"visivel": False, "processo": None, "anexos": []}
    for sql in ("UPDATE anexo_da_cotacao SET nome_do_arquivo = 'x'", "DELETE FROM anexo_da_cotacao"):
        with acesso.acao_do_usuario(con, saude) as a, pytest.raises(psycopg.errors.InsufficientPrivilege):
            a.execute(sql)
    dados = {"chave_do_arquivo": f"anexos-da-cotacao/{processo_da_saude}/b.pdf", "nome_do_arquivo": "b.pdf", "tipo": "pdf", "tamanho_em_bytes": 5,
             "sha256": "0" * 64, "data_da_cotacao": "2026-01-01"}
    recusa = no_banco.registrar(con, educacao, processo_da_saude, dados)  # a regra de linha do Postgres vale sem a tela
    assert recusa["registrado"] is False and len(linhas(con)) == 1
    # a chave de um processo não pode apontar para a pasta de outro
    assert no_banco.registrar(con, saude, processo_da_saude, {**dados, "chave_do_arquivo": "anexos-da-cotacao/999/b.pdf"})["registrado"] is False
    # e o banco recusa o que a tela já tinha barrado
    for ruim in ({"tipo": "exe"}, {"tamanho_em_bytes": LIMITE + 1}, {"sha256": "z" * 64}, {"data_da_cotacao": "2999-01-01"}):
        assert no_banco.registrar(con, saude, processo_da_saude, {**dados, **ruim})["registrado"] is False
    assert len(linhas(con)) == 1


def test_as_operacoes_do_banco_recusam_campo_a_mais_ou_a_menos(con):
    for op, args in (("anexo_da_cotacao.autorizar", {"usuario_id": 1}), ("anexo_da_cotacao.autorizar", {"usuario_id": 1, "processo_id": 1, "x": 2}),
                     ("anexo_da_cotacao.ler", {"usuario_id": 1, "processo_id": 1}), ("anexo_da_cotacao.listar", {"usuario_id": True, "processo_id": 1}),
                     ("anexo_da_cotacao.registrar", {"usuario_id": 1, "processo_id": 1, "dados": {"tipo": "pdf"}}),
                     ("anexo_da_cotacao.apagar", {"usuario_id": 1})):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(con, op, args)
    assert set(no_banco.OPERACOES) <= set(compras_banco.OPERACOES)


# ---------------------------------------------------------------------------------------------------------
# O S3 de verdade (com um cliente de mentira) e o formulário.

def test_o_armazem_s3_so_mexe_na_pasta_dos_anexos():
    chamadas = []

    class Cliente:
        class exceptions:
            class NoSuchKey(Exception):
                pass

        def put_object(self, **kw):
            chamadas.append(("put", kw))

        def get_object(self, Bucket, Key):
            chamadas.append(("get", Key))
            raise self.exceptions.NoSuchKey()

        def delete_object(self, Bucket, Key):
            chamadas.append(("delete", Key))

    a = anexo.ArmazemS3("balde-de-teste", Cliente())
    a.gravar("anexos-da-cotacao/1/x.pdf", b"abc", "application/pdf")
    assert a.ler("anexos-da-cotacao/1/x.pdf") is None
    a.apagar("anexos-da-cotacao/1/x.pdf")
    assert chamadas[0] == ("put", {"Bucket": "balde-de-teste", "Key": "anexos-da-cotacao/1/x.pdf", "Body": b"abc", "ContentType": "application/pdf"})
    for fora in ("bruto/pncp/x.json", "estado/x.json", "../x"):
        with pytest.raises(ValueError):
            a.gravar(fora, b"x", "application/pdf")
        with pytest.raises(ValueError):
            a.ler(fora)
    assert [c[0] for c in chamadas] == ["put", "get", "delete"]


def test_o_formulario_multipart_entrega_todos_os_bytes():
    todos = bytes(range(256)) * 3 + b"\r\n--limite-de-teste-7f3a--\r\n"
    corpo, tipo = multipart({"data_da_cotacao": "2026-01-02", "token": "t"}, ("ç é.pdf", todos))
    evento = {"headers": {"Content-Type": tipo}, "body": base64.b64encode(corpo).decode(), "isBase64Encoded": True}
    campos, arquivo = anexo.ler_formulario(evento)
    assert campos == {"data_da_cotacao": "2026-01-02", "token": "t"} and arquivo == ("ç é.pdf", todos)
    for ruim in ({"headers": {"content-type": "text/plain"}, "body": ""},
                 {"headers": {"content-type": tipo}, "body": "A" * (anexo.TAMANHO_MAXIMO_DO_CORPO + 1), "isBase64Encoded": True},
                 {"headers": {"content-type": tipo}, "body": "***", "isBase64Encoded": True}):
        with pytest.raises(anexo.AnexoInvalido):
            anexo.ler_formulario(ruim)


def test_a_tela_nao_carrega_o_psycopg_so_por_causa_do_anexo():
    import subprocess
    import sys

    codigo = "import sys; from contato import anexo_da_cotacao; assert 'psycopg' not in sys.modules, 'o modulo da tela puxou o psycopg'"
    assert subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True).returncode == 0
