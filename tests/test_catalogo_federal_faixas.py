"""O download por faixas de bytes (19/12/2026): nova tentativa com espera crescente, retomada no último byte bom e troca de versão no meio."""
from __future__ import annotations

import io
import urllib.error

import pytest

from contato import catalogo_federal_fonte as fonte
from contato import catalogo_federal_nuvem as nuvem_catalogo
from tests.test_catalogo_federal_nuvem import SABADO, corpo_de_material, corpo_de_servico, passada
from tests.test_catalogo_federal_nuvem import con, pedir, contar  # noqa: F401 - fixtures e ajuda


class Corpo:
    """O corpo de uma resposta que cai com ConnectionResetError depois de `cai_em` bytes (None: entrega tudo)."""

    def __init__(self, dados: bytes, cai_em: int | None):
        self._io, self._cai_em, self._lidos = io.BytesIO(dados), cai_em, 0

    def read(self, n=-1):
        if self._cai_em is not None and self._lidos >= self._cai_em:
            raise ConnectionResetError(104, "Connection reset by peer")
        if self._cai_em is not None:
            n = min(n, self._cai_em - self._lidos)
        pedaco = self._io.read(n)
        self._lidos += len(pedaco)
        return pedaco


class Resp:
    def __init__(self, corpo, cabecalhos, status=206):
        self._corpo, self.headers, self.status = corpo, cabecalhos, status

    def read(self, n=-1):
        return self._corpo.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Servidor:
    """Atende HEAD e GET com Range e If-Range. `quedas` é a lista de pontos de queda, um por pedido de faixa (None: sem queda)."""

    def __init__(self, dados: bytes, etag='"v1"', quedas=(), recusa=None):
        self.dados, self.etag, self.quedas, self.recusa = dados, etag, list(quedas), recusa
        self.faixas: list[tuple[int, int]] = []
        self.pedidos: list[str] = []
        self.antes_do_pedido = None   # gancho: roda no começo de cada pedido de faixa

    def __call__(self, pedido, timeout=None):
        self.pedidos.append(pedido.get_method())
        cab = {"ETag": self.etag, "Content-Length": str(len(self.dados)), "Accept-Ranges": "bytes",
               "Last-Modified": "Sat, 19 Dec 2026 09:02:21 GMT", "Server": "nginx"}
        if pedido.get_method() == "HEAD":
            return Resp(Corpo(b"", None), cab, 200)
        faixa = pedido.get_header("Range")
        if faixa is None:
            return Resp(Corpo(self.dados, None), cab, 200)
        assert pedido.get_header("User-agent") == fonte.AGENTE
        if self.antes_do_pedido:
            self.antes_do_pedido(self)
        if self.recusa:
            raise urllib.error.HTTPError(pedido.full_url, self.recusa, "Forbidden", {"Server": "nginx"}, io.BytesIO(b"acesso negado"))
        ini, fim = (int(x) for x in faixa.removeprefix("bytes=").split("-"))
        self.faixas.append((ini, fim))
        if pedido.get_header("If-range") != self.etag:   # a versão mudou: o servidor devolve o arquivo inteiro com 200
            return Resp(Corpo(self.dados, None), {**cab}, 200)
        queda = self.quedas.pop(0) if self.quedas else None
        cab = {**cab, "Content-Range": f"bytes {ini}-{fim}/{len(self.dados)}", "Content-Length": str(fim - ini + 1)}
        return Resp(Corpo(self.dados[ini:fim + 1], queda), cab, 206)


def leitor(servidor, **extra):
    esperas: list[float] = []
    logs: list[str] = []
    opcoes = dict(tamanho_da_faixa=100, dormir=esperas.append, log=logs.append)
    opcoes.update(extra)
    return fonte.LeitorPorFaixas("https://x/catmat.csv", servidor.etag, len(servidor.dados), servidor, **opcoes), esperas, logs


DADOS = bytes(range(256)) * 3   # 768 bytes


def test_baixa_por_faixas_sem_falha_e_o_resultado_e_o_mesmo_arquivo():
    s = Servidor(DADOS)
    r, esperas, logs = leitor(s)
    assert r.read() == DADOS
    assert s.faixas == [(i, min(i + 99, 767)) for i in range(0, 768, 100)]
    assert esperas == [] and logs == []
    assert "768 de 768 bytes em 8 faixas, 0 falhas" in r.resumo()


def test_queda_no_meio_da_faixa_retoma_no_ultimo_byte_bom_com_espera_crescente():
    s = Servidor(DADOS, quedas=[30, 0, 0, None])   # cai em 30 bytes (avança), depois cai duas vezes sem avançar
    r, esperas, logs = leitor(s)
    assert r.read() == DADOS
    assert s.faixas[:4] == [(0, 99), (30, 99), (30, 99), (30, 99)]   # cada nova tentativa começa no primeiro byte que faltava
    assert esperas == [2.0, 4.0, 8.0]                                  # a espera dobra a cada queda seguida (a queda que avança volta a 2 s)
    assert "ConnectionResetError" in logs[0] and "faixa 0-99" in logs[0] and "arquivo em 30 de 768" in logs[0]


def test_desiste_depois_de_tentativas_seguidas_sem_avancar_e_diz_o_byte():
    s = Servidor(DADOS, quedas=[0] * 20)
    r, esperas, _ = leitor(s, tentativas=3)
    with pytest.raises(fonte.DownloadIncompleto, match="parou no byte 0 de 768 depois de 3"):
        r.read()
    assert esperas == [2.0, 4.0]


def test_espera_tem_teto():
    s = Servidor(DADOS, quedas=[0] * 7 + [None])
    r, esperas, _ = leitor(s, tentativas=9, espera_maxima=10)
    r.read()
    assert esperas == [2.0, 4.0, 8.0, 10, 10, 10, 10]


def test_versao_trocada_no_meio_levanta_fonte_mudou():
    s = Servidor(DADOS)

    def troca(servidor):
        if len(servidor.faixas) == 2:
            servidor.etag = '"v2"'   # o pedido seguinte leva If-Range "v1" e o servidor responde 200 com ETag novo no HEAD
    s.antes_do_pedido = troca
    r, _, _ = leitor(s)
    r.headers["ETag"] = '"v1"'
    r.etag = '"v1"'
    with pytest.raises(fonte.FonteMudou, match=r"mudou de \"v1\" para \"v2\" no byte 200"):
        r.read()


def test_servidor_que_ignora_faixa_nao_e_repetido():
    s = Servidor(DADOS)
    s.antes_do_pedido = lambda srv: None
    original = s.__call__

    def ignora(pedido, timeout=None):
        r = original(pedido, timeout)
        if pedido.get_method() == "GET":
            r.status = 200
        return r
    r = fonte.LeitorPorFaixas("https://x/catmat.csv", s.etag, len(DADOS), ignora, tamanho_da_faixa=100, dormir=lambda x: None, log=lambda m: None)
    with pytest.raises(fonte.FaixasIndisponiveis, match="arquivo inteiro"):
        r.read()


def test_recusa_do_servidor_fica_no_log_com_codigo_cabecalho_e_corpo():
    s = Servidor(DADOS, recusa=403)
    r, _, logs = leitor(s, tentativas=2)
    with pytest.raises(fonte.DownloadIncompleto, match="parou no byte 0 de 768.*HTTP 403"):
        r.read()
    assert "HTTP 403 Forbidden" in logs[0] and "Server='nginx'" in logs[0] and "acesso negado" in logs[0]


def test_abrir_fonte_so_usa_faixas_quando_o_head_anuncia():
    s = Servidor(DADOS)
    cab = {"ETag": '"v1"', "Content-Length": "768", "Accept-Ranges": "bytes"}
    assert isinstance(fonte.abrir_fonte("https://x/a.csv", cab, s), fonte.LeitorPorFaixas)
    sem = {"ETag": '"v1"', "Content-Length": "768", "Accept-Ranges": "none"}
    with fonte.abrir_fonte("https://x/a.csv", sem, s) as r:
        assert r.read() == DADOS


def test_o_arquivo_baixado_por_faixas_e_igual_ao_baixado_de_uma_vez(tmp_path):
    corpo = corpo_de_material(500).encode()
    a, b = Servidor(corpo, quedas=[None, 5000, None, 0, None]), Servidor(corpo)
    esperas: list = []
    faixas = fonte.baixar("https://x/catmat.csv", tmp_path / "f.csv", "material", abrir_url=a, espera=0,
                          opcoes_de_faixa=dict(tamanho_da_faixa=4096, dormir=esperas.append, log=lambda m: None))
    b_sem = {"Content-Length": str(len(corpo)), "ETag": '"v1"'}   # sem Accept-Ranges: o GET único de antes

    def sem_faixas(pedido, timeout=None):
        r = b(pedido, timeout)
        r.headers.pop("Accept-Ranges", None)
        return r
    inteiro = fonte.baixar("https://x/catmat.csv", tmp_path / "i.csv", "material", abrir_url=sem_faixas, espera=0)
    assert (tmp_path / "f.csv").read_bytes() == (tmp_path / "i.csv").read_bytes()
    assert faixas.conversao.linhas == inteiro.conversao.linhas == 500 and esperas and b_sem


def test_carga_do_servico_grava_mesmo_quando_o_material_cai_e_a_resposta_diz_o_estado_de_cada_um(con, pedir):   # noqa: F811
    material = Servidor(corpo_de_material(40).encode(), quedas=[0] * 50)
    servico = Servidor(corpo_de_servico(5).encode())

    def fontes(pedido, timeout=None):
        return (material if pedido.full_url == fonte.URL_MATERIAIS else servico)(pedido, timeout)
    with pytest.raises(nuvem_catalogo.CargaFalhou) as erro:
        nuvem_catalogo.rotina(pedir=pedir, abrir_url=fontes, agora=SABADO, restante_s=lambda: 800,
                              opcoes_de_faixa=dict(tamanho_da_faixa=1000, dormir=lambda x: None, log=lambda m: None))
    texto = str(erro.value)
    assert "catalogos que falharam: material" in texto and "parou no byte 0" in texto
    assert '"servico": "carregada"' in texto and '"material": "falhou"' in texto
    assert contar(con, "servico") == 5


def test_carga_de_material_por_faixas_com_quedas_fecha_e_confere_o_tamanho(con, pedir):   # noqa: F811
    material = Servidor(corpo_de_material(60).encode(), quedas=[None, 300, None, 0, None, None])
    servico = Servidor(corpo_de_servico(5).encode())

    def fontes(pedido, timeout=None):
        return (material if pedido.full_url == fonte.URL_MATERIAIS else servico)(pedido, timeout)
    r = nuvem_catalogo.rotina(pedir=pedir, abrir_url=fontes, agora=SABADO, restante_s=lambda: 800,
                              opcoes_de_faixa=dict(tamanho_da_faixa=1000, dormir=lambda x: None, log=lambda m: None))
    assert r["material"]["situacao"] == "carregada" and r["material"]["bytes_lidos"] == len(material.dados)
    assert contar(con, "material") == 60


def test_troca_de_versao_no_meio_recomeca_a_leitura_com_o_etag_novo(con, pedir):   # noqa: F811
    material = Servidor(corpo_de_material(60).encode())
    servico = Servidor(corpo_de_servico(5).encode())
    novo = corpo_de_material(30).encode()

    def troca(srv):
        if len(srv.faixas) == 2 and srv.etag == '"v1"':
            srv.etag, srv.dados = '"v2"', novo
    material.antes_do_pedido = troca

    def fontes(pedido, timeout=None):
        return (material if pedido.full_url == fonte.URL_MATERIAIS else servico)(pedido, timeout)
    r = nuvem_catalogo.rotina(pedir=pedir, abrir_url=fontes, agora=SABADO, restante_s=lambda: 800,
                              opcoes_de_faixa=dict(tamanho_da_faixa=1000, dormir=lambda x: None, log=lambda m: None))
    assert r["material"]["situacao"] == "carregada" and contar(con, "material") == 30
