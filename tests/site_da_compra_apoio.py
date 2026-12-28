"""O sistema inteiro rodando no computador, para um navegador de verdade abrir: um servidor em 127.0.0.1, o banco de teste e o redator de exemplo.
A tela é a mesma da nuvem (contato/tela_do_piloto.tratar). O que muda é a ligação com o banco, que aqui é direta, com uma conexão por linha de execução."""
from __future__ import annotations

import base64
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from contato import acesso_do_piloto as acesso
from contato import db, pesquisa_de_precos, redator_de_exemplo, tela_compras_parecidas
from contato import tela_do_documento as documento
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_compras_para_escolher import _compra, _juiz

SEGREDO, CHAVE = "s" * 40, "senha-de-teste-0001"
BASE = tela.BASE_PADRAO
SAUDE = "Secretaria Municipal de Saúde"


class Site:
    """`pausa_s` é quanto o redator de exemplo demora em cada passo de uma parte."""

    def __init__(self, url_do_banco: str, monkeypatch, pausa_s: float = 0.12):
        self.url, self.local, self.recusados = url_do_banco, threading.local(), []
        monkeypatch.setenv(documento.VARIAVEL_DO_EXEMPLO, "1")
        monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
        monkeypatch.setitem(redator_de_exemplo.LIGACAO, "chamar", self.chamar)
        monkeypatch.setitem(redator_de_exemplo.LIGACAO, "pausa_s", pausa_s)
        monkeypatch.setattr(pesquisa_de_precos, "pesquisar", redator_de_exemplo.precos_de_exemplo)
        # a busca das compras parecidas roda no banco de teste, só pelas palavras. O modelo da nuvem, que escolhe entre elas, aqui fica com a primeira
        monkeypatch.setattr(tela, "adiantar_a_busca", lambda objeto: None)
        self.fonte = tela.Fonte(self.chamar)
        self.fonte.tres_compras = self._parecidas
        dono = self

        self.perde, self.perdidos = 0, []      # quantas respostas de envio se perdem daqui para a frente, e o que elas diziam

        class Atende(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def _responde(self, metodo):
                partes, tamanho = urlsplit(self.path), int(self.headers.get("content-length") or 0)
                corpo = self.rfile.read(tamanho).decode() if tamanho else ""
                cookies = [c.strip() for c in (self.headers.get("cookie") or "").split(";") if c.strip()]
                try:
                    r = tela.tratar({"rawPath": partes.path, "rawQueryString": partes.query, "cookies": cookies, "body": corpo, "headers": dict(self.headers.items()),
                                     "requestContext": {"http": {"method": metodo}}}, dono.fonte, SEGREDO, BASE)
                except tela.FonteIndisponivel as erro:
                    r = {"statusCode": 503, "headers": {"content-type": "text/plain"}, "body": str(erro)}
                if r["statusCode"] >= 400:
                    dono.recusados.append((metodo, self.path, r["statusCode"], self.headers.get("referer", ""), self.headers.get("sec-fetch-dest", ""), self.headers.get("accept", "")[:30]))
                if metodo == "POST" and dono.perde:      # o envio foi atendido, e a resposta se perdeu no caminho
                    dono.perde -= 1
                    dono.perdidos.append(r["statusCode"])
                    self.close_connection = True
                    return
                dados = base64.b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"].encode()
                self.send_response(r["statusCode"])
                for nome, valor in r["headers"].items():
                    self.send_header(nome, valor)
                for cookie in r.get("cookies", []):
                    self.send_header("set-cookie", cookie.replace("; Secure", ""))      # o WebKit não guarda cookie seguro em 127.0.0.1
                self.send_header("content-length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

            def do_GET(self):
                self._responde("GET")

            def do_POST(self):
                self._responde("POST")

        self.trava, self.andando, self.fechou = threading.Lock(), 0, False
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Atende)
        self.raiz = f"http://127.0.0.1:{self.servidor.server_port}{BASE}"
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()

    def con(self):
        if not hasattr(self.local, "con"):
            self.local.con = db.conectar("compras", self.url, pasta_migracoes=compras_banco.PASTA)
        return self.local.con

    def chamar(self, op, argumentos, leitura_s=None):
        """Pela mesma porta da nuvem: o que volta passou por JSON, com os números como texto."""
        with self.trava:
            if self.fechou:
                raise tela.FonteIndisponivel("o site de teste já fechou")
            self.andando += 1
        try:
            return json.loads(json.dumps(compras_banco.executar(self.con(), op, argumentos), default=str))
        except acesso.AcessoNegado as erro:
            raise tela.SemAcesso(str(erro)) from None
        finally:
            with self.trava:
                self.andando -= 1

    def _parecidas(self, usuario_id, tipo, objeto, secretaria=None, forma=None, **_):
        return tela_compras_parecidas.listar(self.chamar, usuario_id, tipo=tipo, objeto=objeto, julgar=lambda o, c: _juiz(c[0]["chave_compra"] if c else None)(o, c), vetor=None,
                                             secretaria=secretaria, forma=forma)

    def fecha(self):
        """O pedido que a página fez antes de fechar termina aqui. Solto, ele lia o banco enquanto o teste o apagava, e o Postgres derrubava um dos dois."""
        self.servidor.shutdown()
        with self.trava:
            self.fechou = True
        ate = time.monotonic() + 10
        while self.andando and time.monotonic() < ate:
            time.sleep(0.02)


def cadastrar(con) -> None:
    for quem, papel, secretaria, nome in (("saude", "secretaria", "saude", "Sara Almeida"), ("central", "central", None, "Carlos Moura")):
        acesso.criar_usuario(con, prefeitura="contagem", email=f"{quem}@teste.invalid", nome=nome, papel=papel, senha_clara=CHAVE, **({"secretaria": secretaria} if secretaria else {}))
    for n, objeto in enumerate(("Aquisição de papel sulfite A4 para as unidades de saúde", "Aquisição de papel toalha interfolha e papel higiênico", "Aquisição de material de expediente e papel"), 1):
        _compra(con, n, objeto, tipos=("estudo_tecnico", "termo_de_referencia", "edital"))
