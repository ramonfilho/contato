"""O que as quatro fontes repartem (contato/fontes/comum.py): chave de nome, pasta de dados, download com retomada e
conferência (arquivo vazio ou zip que não abre tenta de novo e depois falha), e marcas em meta."""
import functools
import http.server
import io
import threading
import zipfile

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
    meta = dict(con.execute("SELECT chave, valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave LIKE 'tse%'").fetchall())
    assert meta == {"tse.ultima_data": "2026-10-28", "tse.links_lidos": "12"}
    con.close()


def test_fila_poe_no_fim_quem_ficou_sem_pessoa_da_tentativa_mais_antiga_para_a_mais_nova():
    tentativas = {"03": "2026-11-17 sem_edital", "01": "2026-11-18 dns", "05": "2026-11-17 sem_assinatura"}
    assert comum.fila({"05", "04", "03", "02", "01"}, tentativas) == ["02", "04", "03", "05", "01"]
    assert comum.fila(["02", "01"], {}) == ["01", "02"]  # sem tentativa nenhuma, a ordem é a do CNPJ, como antes


def test_tentativa_sem_pessoa_guarda_o_dia_e_o_motivo_e_o_ok_tira_do_fim_da_fila(novo_banco_url):
    con = db.conectar("venda", novo_banco_url())
    comum.gravar_tentativa(con, "pncp_assinatura", "18000001000101", "sem_edital")
    comum.gravar_tentativa(con, "pncp_assinatura", "18000002000102", "falha_rede")
    comum.gravar_tentativa(con, "pncp_assinatura", "18000002000102", "sem_assinatura")  # a segunda tentativa troca a linha
    comum.gravar_tentativa(con, "portal_prefeitura", "18000003000103", "dns")
    hoje = comum.hoje()
    assert comum.tentativas_sem_pessoa(con, "pncp_assinatura") == {
        "18000001000101": f"{hoje} sem_edital", "18000002000102": f"{hoje} sem_assinatura"}
    assert comum.tentativas_sem_pessoa(con, "portal_prefeitura") == {"18000003000103": f"{hoje} dns"}  # uma fila por leitor
    comum.gravar_tentativa(con, "pncp_assinatura", "18000001000101", comum.TENTATIVA_OK)
    assert set(comum.tentativas_sem_pessoa(con, "pncp_assinatura")) == {"18000002000102"}
    # a linha do ok fica no banco, trocada e não apagada (o usuário restrito da nuvem não apaga linha)
    assert con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'pncp_assinatura.tentativa.18000001000101'"
                       ).fetchone()[0] == f"{hoje} ok"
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


class _ServidorRoteiro(http.server.BaseHTTPRequestHandler):
    """Responde cada GET com o próximo corpo do roteiro, com 200 e sem Content-Length, como a Receita em 16/11/2026.

    Sem Content-Length, o corpo acaba quando a conexão fecha (HTTP/1.0), então o cliente não tem tamanho para conferir."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.pedidos.append(self.headers.get("Range"))
        corpo = self.roteiro.pop(0) if len(self.roteiro) > 1 else self.roteiro[0]
        self.send_response(200)
        self.end_headers()
        self.wfile.write(corpo)


@pytest.fixture
def roteiro():
    """Devolve (iniciar, pedidos): iniciar(lista de corpos) sobe o servidor e devolve a URL. O último corpo se repete."""
    servidores = []
    pedidos: list = []

    def iniciar(corpos: list[bytes]) -> str:
        classe = type("Roteiro", (_ServidorRoteiro,), {"roteiro": list(corpos), "pedidos": pedidos})
        http_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), classe)
        threading.Thread(target=http_server.serve_forever, daemon=True).start()
        servidores.append(http_server)
        return f"http://127.0.0.1:{http_server.server_address[1]}"

    yield iniciar, pedidos
    for http_server in servidores:
        http_server.shutdown()
        http_server.server_close()


def _zip_bytes(nome: str = "K3241.K03200Y6.D51108.ESTABELE", conteudo: bytes = b'"1";"2"\n' * 50) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(nome, conteudo)
    return buffer.getvalue()


def test_as_esperas_padrao_crescem_a_cada_tentativa():
    assert len(comum.ESPERAS_S) >= 3
    assert all(depois > antes > 0 for antes, depois in zip(comum.ESPERAS_S, comum.ESPERAS_S[1:]))


def test_zip_vazio_sem_content_length_tenta_de_novo_e_fica_com_o_inteiro(roteiro, tmp_path):
    """O caso de 16/11/2026: o Estabelecimentos6.zip veio com 0 bytes e sem Content-Length, e passava como baixado."""
    iniciar, pedidos = roteiro
    inteiro = _zip_bytes()
    url = iniciar([b"", b"", inteiro])
    destino = tmp_path / "receita" / "Estabelecimentos6.zip"
    dormidas: list[float] = []
    assert comum.baixar(f"{url}/Estabelecimentos6.zip", destino, esperas_s=(1, 2, 4), dormir=dormidas.append) == len(inteiro)
    assert destino.read_bytes() == inteiro and zipfile.is_zipfile(destino)
    assert dormidas == [1, 2]  # duas respostas vazias, duas esperas, e a terceira tentativa veio inteira
    assert pedidos == [None, None, None]  # o arquivo vazio nunca vira pedido com Range


def test_zip_que_nao_abre_tenta_de_novo_do_zero(roteiro, tmp_path):
    iniciar, pedidos = roteiro
    inteiro = _zip_bytes()
    url = iniciar([b"<html>manutencao</html>", inteiro])
    destino = tmp_path / "Empresas0.zip"
    dormidas: list[float] = []
    assert comum.baixar(f"{url}/Empresas0.zip", destino, esperas_s=(5, 10), dormir=dormidas.append) == len(inteiro)
    assert destino.read_bytes() == inteiro
    assert dormidas == [5]
    assert pedidos == [None, None]  # o HTML ruim saiu do disco, e a segunda tentativa pediu o arquivo inteiro


def test_vazio_em_todas_as_tentativas_falha_antes_da_extracao_e_nao_deixa_arquivo(roteiro, tmp_path):
    iniciar, pedidos = roteiro
    url = iniciar([b""])
    destino = tmp_path / "receita" / "Estabelecimentos7.zip"
    dormidas: list[float] = []
    with pytest.raises(comum.DownloadInvalido) as erro:
        comum.baixar(f"{url}/Estabelecimentos7.zip", destino, esperas_s=(1, 2, 4, 8), dormir=dormidas.append)
    assert dormidas == [1, 2, 4, 8] and len(pedidos) == 5
    assert "Estabelecimentos7.zip chegou com 0 bytes em 5 tentativas" in str(erro.value)
    assert "nada foi extraído" in str(erro.value)
    assert not destino.exists()  # nenhum zip vazio fica para a extração achar


def test_zip_que_nunca_abre_falha_com_o_tamanho_na_mensagem(roteiro, tmp_path):
    iniciar, _ = roteiro
    url = iniciar([b"nao sou zip"])
    with pytest.raises(comum.DownloadInvalido, match="chegou com 11 bytes e não abre como zip em 2 tentativas"):
        comum.baixar(f"{url}/Municipios.zip", tmp_path / "Municipios.zip", esperas_s=(0,), dormir=lambda s: None)
    assert not (tmp_path / "Municipios.zip").exists()


def test_arquivo_que_nao_e_zip_pode_ter_qualquer_conteudo_mas_nao_vazio(roteiro, tmp_path):
    iniciar, _ = roteiro
    url = iniciar([b"", b'{"items": []}'])
    dormidas: list[float] = []
    assert comum.baixar(f"{url}/entes", tmp_path / "siconfi.json", esperas_s=(3,), dormir=dormidas.append) == 13
    assert dormidas == [3]


def test_zip_local_estragado_e_completo_e_baixado_de_novo(servidor, tmp_path):
    """Um zip local do tamanho certo que não abre: o 416 dizia 'já completo' e o arquivo ruim seguia para a extração."""
    pasta, url = servidor
    inteiro = _zip_bytes()
    (pasta / "Empresas1.zip").write_bytes(inteiro)
    destino = tmp_path / "Empresas1.zip"
    destino.write_bytes(b"\0" * len(inteiro))
    dormidas: list[float] = []
    assert comum.baixar(f"{url}/Empresas1.zip", destino, esperas_s=(7,), dormir=dormidas.append) == len(inteiro)
    assert destino.read_bytes() == inteiro and dormidas == [7]


def test_zip_inteiro_passa_na_primeira_sem_esperar(servidor, tmp_path):
    pasta, url = servidor
    inteiro = _zip_bytes()
    (pasta / "Empresas2.zip").write_bytes(inteiro)
    dormidas: list[float] = []
    assert comum.baixar(f"{url}/Empresas2.zip", tmp_path / "Empresas2.zip", dormir=dormidas.append) == len(inteiro)
    assert dormidas == []


def test_conexao_cortada_continua_sendo_retomada_e_nao_conta_como_arquivo_ruim(tmp_path, monkeypatch):
    """O DownloadIncompleto sai na hora e o pedaço fica no disco, para a próxima rodada retomar com Range."""
    destino = tmp_path / "Estabelecimentos0.zip"

    def cortada(url, destino_, cabecalhos, limite_s):
        destino_.write_bytes(b"PK\x03\x04 metade")
        raise comum.DownloadIncompleto("vieram 10 de 100 bytes")

    monkeypatch.setattr(comum, "_baixar_uma_vez", cortada)
    dormidas: list[float] = []
    with pytest.raises(comum.DownloadIncompleto):
        comum.baixar("http://x/Estabelecimentos0.zip", destino, dormir=dormidas.append)
    assert dormidas == [] and destino.read_bytes() == b"PK\x03\x04 metade"
