"""O que as quatro fontes repartem (contato/fontes/comum.py): chave de nome, pasta de dados, download com retomada e marcas em meta."""
import functools
import http.server
import threading

import pytest

from contato import db
from contato.fontes import comum


def test_sem_acento_uniformiza_o_nome_da_cidade():
    assert comum.sem_acento("São Tomé das  Letras") == "SAO TOME DAS LETRAS"
    assert comum.sem_acento("Barão d'Água-Viva") == "BARAO D AGUA VIVA"


def test_pasta_dados_usa_o_argumento_depois_a_variavel(monkeypatch, tmp_path):
    monkeypatch.setenv("CONTATO_DADOS", str(tmp_path / "da_variavel"))
    assert comum.pasta_dados(tmp_path / "do_argumento") == tmp_path / "do_argumento"
    assert comum.pasta_dados() == tmp_path / "da_variavel"
    monkeypatch.delenv("CONTATO_DADOS")
    assert comum.pasta_dados().name == "dados_fontes"


def test_marca_e_contagem_vao_para_meta_e_atualizam(novo_banco_url, tmp_path):
    con = db.conectar("venda", novo_banco_url())
    with db.escrever(con):
        comum.gravar_marca(con, "tse", "2026-10-28")
        comum.gravar_contagem(con, "tse.links_lidos", 10)
        comum.gravar_contagem(con, "tse.links_lidos", 12)
    meta = dict(con.execute("SELECT chave, valor FROM meta WHERE chave LIKE 'tse%'").fetchall())
    assert meta == {"tse.ultima_data": "2026-10-28", "tse.links_lidos": "12"}
    con.close()


class _ServidorComRange(http.server.SimpleHTTPRequestHandler):
    """Serve a pasta e entende Range: bytes=N- como o servidor da Receita."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        corpo = (self.directory_path / self.path.lstrip("/")).read_bytes()
        inicio = 0
        cabecalho = self.headers.get("Range")
        if cabecalho:
            inicio = int(cabecalho.split("=")[1].rstrip("-"))
            if inicio >= len(corpo):
                self.send_response(416)
                self.end_headers()
                return
            self.send_response(206)
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(corpo) - inicio))
        self.end_headers()
        self.wfile.write(corpo[inicio:])


@pytest.fixture
def servidor(tmp_path):
    pasta = tmp_path / "servido"
    pasta.mkdir()
    classe = type("Local", (_ServidorComRange,), {"directory_path": pasta})
    http_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(classe))
    fio = threading.Thread(target=http_server.serve_forever, daemon=True)
    fio.start()
    yield pasta, f"http://127.0.0.1:{http_server.server_address[1]}"
    http_server.shutdown()
    http_server.server_close()


def test_baixar_retoma_o_arquivo_parcial_e_nao_baixa_o_completo(servidor, tmp_path):
    pasta, url = servidor
    conteudo = bytes(range(256)) * 40
    (pasta / "dado.bin").write_bytes(conteudo)
    destino = tmp_path / "saida" / "dado.bin"
    destino.parent.mkdir()
    destino.write_bytes(conteudo[:3000])  # o download que caiu no meio
    assert comum.baixar(f"{url}/dado.bin", destino) == len(conteudo)
    assert destino.read_bytes() == conteudo
    assert comum.baixar(f"{url}/dado.bin", destino) == len(conteudo)  # 416: já completo
    assert destino.read_bytes() == conteudo


def test_baixar_do_zero_cria_a_pasta(servidor, tmp_path):
    pasta, url = servidor
    (pasta / "a.txt").write_bytes(b"ola")
    assert comum.baixar(f"{url}/a.txt", tmp_path / "x" / "y" / "a.txt") == 3
    assert (tmp_path / "x" / "y" / "a.txt").read_bytes() == b"ola"
