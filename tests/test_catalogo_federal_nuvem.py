"""A rotina semanal do catálogo federal (19/12/2026): baixa em fluxo, repartida em lotes, e grava pela função do banco do piloto.

A rede é trocada por uma fonte de mentira (a mesma forma do teste do download), e a função do banco do piloto é a de verdade
(compras_banco.executar) sobre o Postgres de teste, com cada pedido passando por JSON como passaria pelo aws lambda invoke. Os arquivos são
trechos inventados. A medida com o arquivo real (347.425 materiais em 33 lotes de até 4 MB) está na descrição da PR."""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json

import pytest

from contato import catalogo_federal_fonte as fonte
from contato import catalogo_federal_nuvem as nuvem_catalogo
from contato import db
from contato.lambdas import compras_banco, compras_catalogo
from tests.test_catalogo_federal_fonte import CABECALHO_MAT, CABECALHO_SER, Resposta

PASTA_PILOTO = db.PASTA_MIGRACOES.parent / "migracoes_compras"
SABADO = dt.datetime(2026, 12, 19, 12, 0, tzinfo=dt.timezone.utc)


def corpo_de_material(n: int) -> str:
    linhas = [f'"59";"COMPONENTES";"5905";"RESISTORES";"1";"RESISTOR";"{1000 + i}";"RESISTOR NUMERO {i} ÇÃO";"";"";"2021-10-16";"{"True" if i % 3 else "False"}"\n'
              for i in range(n)]
    return CABECALHO_MAT + "".join(linhas)


def corpo_de_servico(n: int) -> str:
    return CABECALHO_SER + "".join(f'"13";"LIMPEZA";"1301";"PREDIAL";"{2000 + i}";"SERVICO {i}";"True"\n' for i in range(n))


class Fontes:
    """Os dois endereços da fonte. Cada um tem corpo e ETag, e o teste muda o que quiser entre uma passada e outra."""

    def __init__(self, materiais: str, servicos: str):
        self.corpos = {fonte.URL_MATERIAIS: materiais.encode(), fonte.URL_SERVICOS: servicos.encode()}
        self.etags = {fonte.URL_MATERIAIS: '"m1"', fonte.URL_SERVICOS: '"s1"'}
        self.pedidos: list[tuple[str, str]] = []
        self.corta: set[str] = set()
        self.troca_no_ultimo_head: set[str] = set()

    def __call__(self, pedido, timeout=None):
        url, metodo = pedido.full_url, pedido.get_method()
        self.pedidos.append((metodo, url))
        etag = self.etags[url]
        gets_antes = sum(1 for m, u in self.pedidos if m == "GET" and u == url)
        if metodo == "HEAD" and url in self.troca_no_ultimo_head and gets_antes:
            etag = '"trocado"'
        cab = {"ETag": etag, "Last-Modified": "Sat, 19 Dec 2026 09:02:21 GMT", "Content-Length": str(len(self.corpos[url]))}
        if metodo == "HEAD":
            return Resposta(b"", cab)
        return Resposta(self.corpos[url], cab, len(self.corpos[url]) // 2 if url in self.corta else None)

    def gets(self, url=None):
        return [(m, u) for m, u in self.pedidos if m == "GET" and (url is None or u == url)]


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=PASTA_PILOTO)
    yield conexao
    conexao.close()


@pytest.fixture
def pedir(con):
    """A função do banco do piloto de verdade, com o pedido e a resposta passando por JSON, como na invocação."""
    chamadas: list[str] = []

    def pedir(op: str, argumentos: dict):
        chamadas.append(op)
        argumentos = json.loads(json.dumps(argumentos))
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))

    pedir.chamadas = chamadas
    return pedir


def passada(fontes, pedir, **extra):
    return nuvem_catalogo.rotina(pedir=pedir, abrir_url=fontes, agora=SABADO, restante_s=extra.pop("restante_s", lambda: 800),
                                 bytes_por_lote=extra.pop("bytes_por_lote", 600), **extra)


def contar(con, tipo):
    return con.execute("SELECT count(*) FROM item_do_catalogo_federal WHERE tipo = %s", (tipo,)).fetchone()[0]


def test_carrega_os_dois_catalogos_em_varios_lotes_e_confere_o_sha_do_csv_convertido(con, pedir):
    fontes = Fontes(corpo_de_material(40), corpo_de_servico(5))
    r = passada(fontes, pedir)
    assert (r["material"]["situacao"], r["material"]["linhas_no_arquivo"], r["material"]["novos"]) == ("carregada", 40, 40)
    assert r["material"]["lotes_mandados"] >= 3 and r["servico"]["linhas_no_arquivo"] == 5
    assert (contar(con, "material"), contar(con, "servico")) == (40, 5)
    convertido = io.StringIO(newline="")
    fonte.converter(io.StringIO(corpo_de_material(40), newline=""), convertido, "material")
    sha = con.execute("SELECT sha256 FROM carga_do_catalogo_federal WHERE tipo = 'material'").fetchone()[0]
    assert sha == hashlib.sha256(convertido.getvalue().encode("utf-8")).hexdigest()
    assert pedir.chamadas.count("catalogo.fechar") == 2
    assert r["material"]["bytes_lidos"] == len(fontes.corpos[fonte.URL_MATERIAIS])


def test_a_mesma_versao_da_fonte_nao_baixa_de_novo(con, pedir):
    fontes = Fontes(corpo_de_material(10), corpo_de_servico(3))
    passada(fontes, pedir)
    gets = len(fontes.gets())
    segunda = passada(fontes, pedir)
    assert {k: v["situacao"] for k, v in segunda.items()} == {"material": "ja_carregada", "servico": "ja_carregada"}
    assert len(fontes.gets()) == gets


def test_semana_seguinte_com_um_item_a_menos_marca_so_no_fechamento(con, pedir):
    fontes = Fontes(corpo_de_material(40), corpo_de_servico(5))
    passada(fontes, pedir)
    fontes.corpos[fonte.URL_MATERIAIS] = corpo_de_material(39).encode()   # o último item sumiu
    fontes.etags[fonte.URL_MATERIAIS] = '"m2"'
    r = passada(fontes, pedir)
    assert (r["material"]["novos"], r["material"]["sem_mudanca"], r["material"]["fora_do_arquivo"]) == (0, 39, 1)
    assert r["servico"]["situacao"] == "ja_carregada"
    assert con.execute("SELECT codigo FROM item_do_catalogo_federal WHERE fora_do_arquivo_em IS NOT NULL").fetchone()[0] == 1039


def test_tempo_acabando_para_sem_fechar_e_a_passada_seguinte_continua_sem_repetir_lote(con, pedir):
    fontes = Fontes(corpo_de_material(40), corpo_de_servico(5))
    tempos = iter([800, 800, 10])   # o 1º lote passa, o 2º pergunta e o tempo já acabou
    parcial = passada(fontes, pedir, restante_s=lambda: next(tempos, 10))
    assert parcial["material"]["situacao"] == "parcial" and parcial["servico"]["situacao"] == "carregada"
    assert con.execute("SELECT estado FROM carga_do_catalogo_federal WHERE tipo = 'material'").fetchone()[0] == "aberta"
    gravados = con.execute("SELECT count(*) FROM lote_da_carga_do_catalogo_federal").fetchone()[0]
    antes_dos_gravar = pedir.chamadas.count("catalogo.gravar")
    final = passada(fontes, pedir)
    assert final["material"]["situacao"] == "carregada" and final["material"]["lotes_pulados"] >= 1
    assert pedir.chamadas.count("catalogo.gravar") - antes_dos_gravar == final["material"]["lotes_mandados"]
    assert final["material"]["lotes_pulados"] + final["material"]["lotes_mandados"] > gravados
    assert contar(con, "material") == 40
    assert con.execute("SELECT estado, linhas_no_arquivo, novos FROM carga_do_catalogo_federal WHERE tipo = 'material'").fetchone()[0:3] == ("fechada", 40, 40)


def test_download_cortado_nao_fecha_nem_marca_nada_e_sobe_o_erro(con, pedir):
    fontes = Fontes(corpo_de_material(40), corpo_de_servico(5))
    passada(fontes, pedir)
    fontes.etags[fonte.URL_MATERIAIS] = '"m2"'
    fontes.corpos[fonte.URL_MATERIAIS] = corpo_de_material(20).encode()
    fontes.corta.add(fonte.URL_MATERIAIS)
    with pytest.raises(nuvem_catalogo.CargaFalhou, match="catalogos que falharam: material.*cortado"):
        passada(fontes, pedir)
    assert con.execute("SELECT count(*) FROM item_do_catalogo_federal WHERE fora_do_arquivo_em IS NOT NULL").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM carga_do_catalogo_federal WHERE estado = 'aberta'").fetchone()[0] == 1


def test_fonte_que_troca_a_versao_durante_a_leitura_nao_fecha(con, pedir):
    fontes = Fontes(corpo_de_material(10), corpo_de_servico(3))
    fontes.troca_no_ultimo_head.add(fonte.URL_MATERIAIS)
    with pytest.raises(nuvem_catalogo.CargaFalhou, match="trocou o arquivo durante a leitura"):
        passada(fontes, pedir)
    assert con.execute("SELECT estado FROM carga_do_catalogo_federal WHERE tipo = 'material'").fetchone()[0] == "aberta"
    assert contar(con, "servico") == 3   # o outro catálogo foi carregado mesmo assim


def test_arquivo_ruim_na_fonte_falha_com_o_motivo_e_nada_fecha(con, pedir):
    fontes = Fontes(corpo_de_material(10).replace('"True"', '"talvez"', 1), corpo_de_servico(3))
    with pytest.raises(nuvem_catalogo.CargaFalhou, match="status"):
        passada(fontes, pedir)
    assert con.execute("SELECT count(*) FROM carga_do_catalogo_federal WHERE estado = 'fechada'").fetchone()[0] == 1   # só o serviço


def test_aviso_quando_a_fonte_esta_mais_velha_que_a_ultima_troca(con, pedir):
    fontes = Fontes(corpo_de_material(3), corpo_de_servico(3))
    domingo_de_outra_semana = dt.datetime(2026, 12, 30, 12, 0, tzinfo=dt.timezone.utc)   # a última troca foi 26/12, e a fonte é de 19/12
    r = nuvem_catalogo.rotina(pedir=pedir, abrir_url=fontes, agora=domingo_de_outra_semana, restante_s=lambda: 800)
    assert "anterior à última troca" in r["material"]["aviso"]


def test_a_funcao_do_relogio_devolve_o_resultado_ou_sobe_o_erro(monkeypatch):
    monkeypatch.setattr(nuvem_catalogo, "rotina", lambda **k: {"servico": {"situacao": "ja_carregada"}})
    assert compras_catalogo.handler({"op": "catalogo.carregar"}) == {"ok": True, "op": "catalogo.carregar",
                                                                    "resultado": {"servico": {"situacao": "ja_carregada"}}}
    with pytest.raises(RuntimeError, match="fora de"):
        compras_catalogo.handler({"op": "outra"})

    def quebra(**k):
        raise nuvem_catalogo.CargaFalhou("fonte fora do ar")
    monkeypatch.setattr(nuvem_catalogo, "rotina", quebra)
    with pytest.raises(RuntimeError, match="fonte fora do ar"):
        compras_catalogo.handler({"op": "catalogo.carregar"})
