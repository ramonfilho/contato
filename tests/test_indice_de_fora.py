"""A busca de compras de outros órgãos lida do arquivo (contato/indice_de_fora.py) e o programa que o monta (contato/montagem_do_indice_de_fora.py).

A prova principal: sobre o mesmo banco de teste, a lista inteira que sai do arquivo é igual à da busca do banco, campo por campo. As linhas são
inventadas. O depósito é um S3 de mentira, e nada sai da máquina."""
from __future__ import annotations

import io
import json
import random
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import psycopg
import pytest

from contato import compra_parecida_na_captacao as parecida
from contato import db
from contato import entrega_do_edital_de_fora as entrega
from contato import indice_de_fora as ind
from contato import montagem_do_indice_de_fora as montagem

PALAVRAS = ("limpeza limpezas piscina piscinas manutenção manutenções predial prediais aquisição café cafés gourmet vigilância armada armado "
            "computador computadores notebook ar-condicionado escola escolar escolares transporte ônibus chafariz fonte e/ou Betim/MG "
            "serviço serviços de para com água material materiais hospital hospitalar 500g").split()


@pytest.fixture
def con(banco_url):
    conexao = db.conectar("venda", banco_url)
    yield conexao
    conexao.close()


@pytest.fixture
def cru(banco_url, con):
    with psycopg.connect(banco_url, autocommit=True) as c:
        c.execute("SELECT set_config('search_path', %s, false)", (con.execute("SELECT current_setting('search_path') AS s").fetchone()["s"],))
        yield c


def _grava(con, linhas):
    for n, linha in enumerate(linhas):
        c = {"fonte": "pncp", "etapa": "compra", "esfera": "M", "uf": "MG", "municipio": "Betim", "cancelada": 0, "publicada_em": "2026-06-01T10:00:00-03:00",
             "assinada_em": None, "chave_compra": None, "valor_estimado": 10.5, "valor_final": None, "modalidade": 6, "registro_preco": 1,
             "chave_origem": f"18457226000181-1-{n:06d}/2026", "orgao": "Prefeitura", "cnpj_orgao": "18457226000181", "situacao": "Divulgada",
             "lido_em": "2026-12-20T10:00:00-03:00", "atualizado_em": "2026-12-20T10:00:00-03:00", **linha}
        con.execute(f"INSERT INTO publicacao ({', '.join(c)}) VALUES ({', '.join(['%s'] * len(c))})", tuple(c.values()))
    con.execute("ANALYZE publicacao")


def _sorteadas(quantas, semente=3):
    r = random.Random(semente)
    for n in range(quantas):
        contrato, fonte = r.random() < 0.5, r.choice(["pncp", "pncp", "pncp", "tce_mg"])
        dia = f"{r.choice([2022, 2024, 2025, 2026])}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}"
        yield {"objeto": " ".join(r.sample(PALAVRAS, r.randint(2, 9))), "fonte": fonte, "etapa": "contrato" if contrato else "compra",
               "esfera": r.choice(["M", "M", "F", "E"]), "uf": r.choice(["MG", "SP", None]), "cancelada": int(r.random() < 0.05),
               "publicada_em": None if r.random() < 0.1 else dia + f"T{r.randint(0, 23):02d}:00:00-03:00", "assinada_em": dia,
               "chave_origem": f"18457226000181-{2 if contrato else 1}-{n:06d}/2026",
               "chave_compra": f"18457226000181-1-{r.randint(0, quantas):06d}/2026" if contrato and r.random() < 0.8 else None}


def _monta(cru, pasta, **mais):
    resumo = montagem.montar(cru, pasta, dormir=lambda s: None, **mais)
    return ind.Indice(ind.FonteEmPasta(pasta)), resumo


def test_a_lista_do_arquivo_e_a_do_banco_campo_por_campo(con, cru, tmp_path):
    _grava(con, _sorteadas(900))
    ix, resumo = _monta(cru, tmp_path)
    assert resumo["linhas_lidas"] == 900 and 0 < resumo["publicacoes"] < 900
    r, com_resposta = random.Random(8), 0
    for n in range(60):
        objeto = " ".join(r.sample(PALAVRAS, r.randint(1, 6))) + " de coisa"
        pedido = {"objeto": objeto, "limite": r.choice([1, 5, 20]), "registro": [None, "compra", "contrato"][n % 3], "primeiro_ano": r.choice([2024, 2026])}
        do_banco, do_arquivo = parecida.buscar(con, **pedido), ind.buscar(ix, **pedido)
        assert do_arquivo["compras"] == do_banco["compras"], pedido
        assert do_arquivo["palavras_do_pedido"] == do_banco["palavras_do_pedido"]
        com_resposta += bool(do_banco["compras"])
    assert com_resposta > 30


def test_so_as_candidatas_mais_novas_entram_como_no_banco(con, cru, tmp_path, monkeypatch):
    monkeypatch.setattr(parecida, "MAXIMO_DE_CANDIDATAS", 25)
    _grava(con, _sorteadas(400, 5))
    ix, _ = _monta(cru, tmp_path)
    for objeto in ("limpeza de piscina", "serviço de transporte escolar", "vigilância armada e/ou predial"):
        a, b = parecida.buscar(con, objeto=objeto, limite=20), ind.buscar(ix, objeto=objeto, limite=20)
        assert a["compras"] == b["compras"] and a["candidatas_cortadas"] == b["candidatas_cortadas"]


def test_pedido_sem_nada_no_arquivo_devolve_vazio_e_o_invalido_e_recusado(con, cru, tmp_path):
    _grava(con, [{"objeto": "limpeza de piscina"}, {"objeto": "avião", "cancelada": 1}])
    ix, _ = _monta(cru, tmp_path)
    assert ind.buscar(ix, objeto="xilofone barroco")["compras"] == []
    assert ind.buscar(ix, objeto="avião")["compras"] == []      # a palavra só existe em linha cancelada: a ficha dela é vazia
    for ruim in ({"objeto": "ab"}, {"objeto": "123 45 6"}, {"objeto": "limpeza", "limite": 0}, {"objeto": "limpeza", "registro": "x"},
                 {"objeto": "limpeza", "primeiro_ano": 2023}):   # o arquivo só guarda de 2024 em diante
        with pytest.raises(parecida.EntradaInvalida):
            ind.buscar(ix, **ruim)


@pytest.mark.parametrize("quantos, blocos", [(0, 3), (5, 3), (6, 3), (7, 3), (5000, 3)])
def test_a_ficha_volta_igual_nos_dois_jeitos_de_guardar(quantos, blocos):
    numeros = np.sort(np.random.default_rng(1).choice(blocos * ind.BLOCO, quantos, replace=False))
    outra = np.array([1, 70_000])
    f = ind.ficha(ind.ficha_em_bytes([("água", numeros), ("-", outra)], blocos), blocos)
    assert f["água"].entre(0, blocos).tolist() == numeros.tolist() and f["-"].entre(1, 2).tolist() == [70_000]
    assert f["água"].entre(1, 2).tolist() == [n for n in numeros.tolist() if ind.BLOCO <= n < 2 * ind.BLOCO]


def test_a_leitura_do_banco_respeita_o_ritmo_e_descansa_mais_quando_o_disco_esta_lento():
    class Banco:
        def execute(self, sql):
            self.sql = sql
            return self
        def fetchone(self):
            return (3 * montagem.PAGINAS_POR_PEDACO,)
        def fetchall(self):
            relogio[0] += demora
            return []
    esperas, relogio = [], [0.0]
    def dorme(s):
        esperas.append(s)
        relogio[0] += s
    for demora, espera in ((0.1, 5.24288 / 5 - 0.1), (4.0, 4.0)):   # 5,24 MB a 5 MB por segundo, e a leitura lenta descansa o tempo que levou
        esperas.clear()
        medida: dict = {}
        assert len(list(montagem.ler_a_tabela(Banco(), dormir=dorme, relogio=lambda: relogio[0], medida=medida))) == 3
        assert esperas == [pytest.approx(espera)] * 2 and medida["pedacos"] == 3


# ---------- o depósito ----------

class S3Falso:
    def __init__(self):
        self.objetos, self.ordem = {}, []
    def list_objects_v2(self, Bucket, Prefix, MaxKeys):
        return {"Contents": [{"Key": k} for k in sorted(self.objetos) if k.startswith(Prefix)]}
    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objetos[Key])}
    def upload_file(self, caminho, balde, chave):
        self.objetos[chave] = open(caminho, "rb").read()
        self.ordem.append(chave)
    def put_object(self, Bucket, Key, Body, ContentType):
        self.objetos[Key] = Body
        self.ordem.append(Key)
    def delete_object(self, Bucket, Key):
        self.objetos.pop(Key, None)


@pytest.fixture
def montado(con, cru, tmp_path):
    _grava(con, [{"objeto": f"contratação de empresa para manutenção predial {i}"} for i in range(80)])
    montagem.montar(cru, tmp_path, dormir=lambda s: None)
    return tmp_path


def _versao(pasta, nova):
    p = json.loads((pasta / ind.PONTEIRO).read_text())
    (pasta / p["versao"]).rename(pasta / nova)
    (pasta / ind.PONTEIRO).write_text(json.dumps({**p, "versao": nova}))


def test_o_ponteiro_sobe_por_ultimo_e_so_as_duas_versoes_anteriores_ficam(montado):
    s3 = S3Falso()
    for dia in ("20260101", "20260102", "20260103", "20260104"):
        _versao(montado, dia)
        r = montagem.publicar(s3, "balde", montado)
        assert s3.ordem[-1] == "indice_de_fora/atual.json"
    assert r == {"no_ar": "20260104", "anterior": "20260103", "apagadas": ["20260101"]}
    assert {k.split("/")[1] for k in s3.objetos} == {"atual.json", "20260102", "20260103", "20260104"}


def test_o_indice_que_encolheu_nao_troca_o_que_esta_no_ar(montado):
    s3 = S3Falso()
    montagem.publicar(s3, "balde", montado)
    antes = dict(s3.objetos)
    s3.objetos["indice_de_fora/atual.json"] = json.dumps({"versao": "x", "publicacoes": 1000}).encode()
    with pytest.raises(montagem.MontagemRecusada):
        montagem.publicar(s3, "balde", montado)
    assert set(s3.objetos) == set(antes)


@pytest.fixture
def deposito(montado):
    """Um servidor que responde como o S3 aos pedidos por trecho, para a leitura assinada de verdade."""
    class Responde(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def do_GET(self):
            pedidos.append((self.path, dict(self.headers)))
            caminho = montado / self.path.removeprefix("/indice_de_fora/")
            corpo = caminho.read_bytes() if caminho.is_file() else b""
            faixa = self.headers.get("range")
            if faixa:
                a, z = faixa.removeprefix("bytes=").split("-")
                corpo = corpo[int(a):int(z) + 1]
            self.send_response((206 if faixa else 200) if caminho.is_file() else 403)
            self.send_header("content-length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
        def log_message(self, *a):
            pass
    pedidos: list = []
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Responde)
    servidor.daemon_threads = True
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    import http.client
    fonte = ind.FonteNoS3("balde", ind.PASTA_NO_BALDE, ambiente={"AWS_ACCESS_KEY_ID": "a", "AWS_SECRET_ACCESS_KEY": "b"},
                          abrir=lambda host: http.client.HTTPConnection("127.0.0.1", servidor.server_port))
    yield fonte, pedidos
    servidor.shutdown()
    servidor.server_close()


def test_a_leitura_por_trecho_do_deposito_da_a_mesma_lista_e_vai_assinada(deposito, montado):
    fonte, pedidos = deposito
    r = ind.buscar(ind.Indice(fonte), objeto="manutenção predial")
    assert len(r["compras"]) == 5 and r["compras"] == ind.buscar(ind.Indice(ind.FonteEmPasta(montado)), objeto="manutenção predial")["compras"]
    assert pedidos[0][0] == "/indice_de_fora/atual.json"
    cab = {k.lower(): v for k, v in pedidos[1][1].items()}
    assert "/s3/aws4_request" in cab["authorization"] and "range" in cab["authorization"]


def test_a_assinatura_do_pedido_e_a_que_a_aws_espera():
    botocore = pytest.importorskip("botocore")
    from botocore.auth import S3SigV4Auth
    from botocore.awsrequest import AWSRequest
    from botocore.credentials import Credentials
    from contato import nuvem
    import datetime as dt
    url = "https://b.s3.us-east-1.amazonaws.com/indice_de_fora/20260101T000000Z/indice.bin"
    pedido = AWSRequest("GET", url, headers={"range": "bytes=0-9"})
    S3SigV4Auth(Credentials("a", "b"), "s3", "us-east-1").add_auth(pedido)
    quando = dt.datetime.strptime(pedido.context["timestamp"], "%Y%m%dT%H%M%SZ")
    vazio = pedido.headers["X-Amz-Content-SHA256"]
    meu = nuvem._assinar("a", "b", None, "us-east-1", "b.s3.us-east-1.amazonaws.com", "/indice_de_fora/20260101T000000Z/indice.bin", b"", quando,
                         {"x-amz-content-sha256": vazio, "range": "bytes=0-9"}, servico="s3", metodo="GET")
    assert botocore and meu["authorization"] == pedido.headers["Authorization"]


def test_o_indice_aberto_troca_de_versao_sozinho_e_continua_no_antigo_quando_o_deposito_falha(montado):
    hora = [0.0]
    aberto = ind.Aberto(ind.FonteEmPasta(montado), lambda: hora[0])
    _versao(montado, "v1")
    assert aberto.indice().pasta == "v1"
    _versao(montado, "v2")
    assert aberto.indice().pasta == "v1"          # ainda dentro dos 10 minutos
    hora[0] = 601
    assert aberto.indice().pasta == "v2"
    ponteiro = (montado / ind.PONTEIRO).read_bytes()
    (montado / ind.PONTEIRO).unlink()
    hora[0] = 1300
    assert aberto.indice().pasta == "v2"
    (montado / ind.PONTEIRO).write_bytes(ponteiro)


# ---------- a função de entrega ----------

def test_a_entrega_usa_o_arquivo_pela_interface_dela(montado):
    ix = ind.Indice(ind.FonteEmPasta(montado))
    achadas = entrega.procura_no_arquivo(["manutenção predial"], indice=lambda: ix)
    assert len([c for c in achadas if "a_mais" not in c]) == entrega.LIMITE_POR_GRUPO
    assert set(achadas[0]) == {"chave", "objeto", "orgao", "municipio", "uf", "semelhanca", "forma", "acima_da_dispensa", "grupo"}
    assert achadas[0]["grupo"] in entrega.GRUPOS and achadas[0]["forma"] == "pregao_eletronico_registro_de_precos" and achadas[0]["chave"].startswith("18457226000181-1-")
    assert entrega.procura_no_arquivo(["manutenção predial"], None, "contrato", indice=lambda: ix) == []


def test_a_busca_com_varios_nomes_e_a_mesma_de_um_so_e_le_o_arquivo_uma_vez(con, cru, tmp_path):
    """25/12/2026: uma busca para cada nome fazia quatro vezes as leituras da busca do ar, e somava 0,3 s a ela (Decisão 238)."""
    _grava(con, _sorteadas(900, 5))
    ix, _ = _monta(cru, tmp_path)
    um = lambda objeto, **mais: ind.buscar(ix, objeto=objeto, limite=20, registro="compra", compra_pelo_contrato=True, **mais)["compras"]  # noqa: E731
    varios = lambda *textos, **mais: ind.buscar_por_nomes(ix, list(textos), limite=20, registro="compra", compra_pelo_contrato=True, **mais)  # noqa: E731
    federais = 0
    for objeto in ("limpeza de piscina escolar", "serviço de transporte", "vigilância armada predial", "aquisição de café gourmet", "chafariz"):
        esperadas = um(objeto)
        por_grupo = [sum(c["grupo"] == g for c in esperadas) for g in parecida.GRUPOS]
        achadas = varios(objeto)["compras"]
        assert achadas == esperadas[:len(achadas)] and len(achadas) >= sum(por_grupo[:2])      # os federais saem quando os outros dois grupos enchem
        federais += len(achadas) == len(esperadas)
    assert federais
    juntas = varios("limpeza de piscina escolar", "serviço de transporte", "x")["compras"]      # o nome que a busca não entende não derruba os outros
    de_cada = {c["chave_origem"]: max(d["semelhanca"] for o in ("limpeza de piscina escolar", "serviço de transporte") for d in um(o) if d["chave_origem"] == c["chave_origem"])
               for c in juntas if any(c["chave_origem"] == d["chave_origem"] for o in ("limpeza de piscina escolar", "serviço de transporte") for d in um(o))}
    assert len(de_cada) > 20 and all(c["semelhanca"] >= de_cada.get(c["chave_origem"], 0) for c in juntas)
    minas = [c["semelhanca"] for c in juntas if c["grupo"] == "minas"]
    assert minas == sorted(minas, reverse=True)
    with pytest.raises(parecida.EntradaInvalida):
        varios("12 34", "limpeza")

    class Conta(ind.FonteEmPasta):
        levas = 0

        def trechos(self, pedidos):
            Conta.levas += bool(pedidos)
            return super().trechos(pedidos)
    contado = ind.Indice(Conta(tmp_path))
    Conta.levas = 0
    ind.buscar_por_nomes(contado, ["limpeza de piscina escolar", "serviço de transporte", "vigilância armada", "café"], limite=5, registro="compra", compra_pelo_contrato=True, comum="água",
                         proprias=5, comuns=3)
    assert Conta.levas <= 1 + ind.LEVAS_DE_TEXTO      # as fichas de todos os textos numa leva só, e as das compras


def test_as_que_vem_a_mais_nao_estao_entre_as_primeiras_e_as_comuns_sao_so_do_nome_mais_comum(con, cru, tmp_path):
    linha = lambda n, objeto, **mais: {"objeto": objeto, "chave_origem": f"18457226000181-1-{n:06d}/2026", **mais}  # noqa: E731
    _grava(con, [*(linha(n, "robô que limpa vidro", publicada_em=f"2026-06-{n + 1:02d}T10:00:00-03:00") for n in range(12)),
                 *(_contrato(n, "robô que limpa vidro", f"33000000000133-1-{n:06d}/2025") for n in range(20, 24)),
                 *(linha(n, "limpeza de fachadas do prédio") for n in range(40, 44)), linha(50, "robô que limpa vidro e limpeza de fachadas", publicada_em="2026-01-01T10:00:00-03:00")])
    ix, _ = _monta(cru, tmp_path)
    r = ind.buscar_por_nomes(ix, ["robô que limpa vidro"], limite=5, registro="compra", compra_pelo_contrato=True, comum="limpeza de fachadas", proprias=4, comuns=2)
    chaves = lambda nome: [c["baixar"]["compra"]["chave"] for c in r[nome]]  # noqa: E731
    assert len(chaves("compras")) == 5 and len(chaves("proprias")) == 4 and all(k.startswith("18457226000181") for k in chaves("proprias"))
    assert not set(chaves("compras")).intersection(chaves("proprias")) and len(chaves("comuns")) == 2
    assert all("fachadas" in c["objeto"] and "robô" not in c["objeto"] for c in r["comuns"])      # a que o pedido já acha com a mesma nota não conta como da coisa mais comum
    achadas = entrega.procura_no_arquivo(["robô que limpa vidro"], "limpeza de fachadas", indice=lambda: ix)
    assert {c.get("a_mais") for c in achadas} == {None, "comum"} and len({c["chave"] for c in achadas}) == len(achadas)      # com 20 por grupo, as próprias já couberam


def test_os_nomes_menos_ditos_so_acrescentam_compras_e_nao_mexem_na_lista(con, cru, tmp_path):
    """25/12/2026: num pedido da medida um dos 3 nomes mudou de uma rodada para a outra, e 2 das 3 compras certas nem entraram na lista que o modelo lê."""
    linha = lambda n, objeto, **mais: {"objeto": objeto, "chave_origem": f"18457226000181-1-{n:06d}/2026", **mais}  # noqa: E731
    _grava(con, [*(linha(n, "robô que limpa vidro") for n in range(1, 9)), *(linha(n, "limpador de janela") for n in range(20, 24)), *(linha(n, "autômato limpador de janela e vidraça") for n in range(30, 33)),
                 *(linha(n, "limpeza de fachadas") for n in range(40, 43))])
    ix, _ = _monta(cru, tmp_path)
    procura = lambda **mais: ind.buscar_por_nomes(ix, ["robô que limpa vidro"], limite=5, registro="compra", compra_pelo_contrato=True, comum="limpeza de fachadas", proprias=4, comuns=2, **mais)  # noqa: E731
    sem, com = procura(), procura(outros=["limpador de janela", "autômato limpador", "12 34", "robô que limpa vidro"], dos_outros=5)
    assert {k: v for k, v in com.items() if k != "dos_outros"} == {k: v for k, v in sem.items() if k != "dos_outros"} and sem["dos_outros"] == []
    numeros = [int(c["baixar"]["compra"]["chave"][17:23]) for c in com["dos_outros"]]
    assert set(numeros[:3]) == {30, 31, 32} and set(numeros[3:]) <= {20, 21, 22, 23} and len(numeros) == 5      # antes a que mais de um dos nomes acha
    achadas = entrega.procura_no_arquivo(["robô que limpa vidro"], "limpador de janela", "compra", ["limpador de janela"], indice=lambda: ix)
    assert len({c["chave"] for c in achadas}) == len(achadas) and {c.get("a_mais") for c in achadas} == {None, "comum"}      # a compra que duas listas trazem entra uma vez


def test_a_mesma_compra_por_duas_publicacoes_entra_uma_vez_na_lista(con, cru, tmp_path):
    chave = "18457226000181-1-000001/2026"
    _grava(con, [{"objeto": "robô que limpa vidro e mais dez equipamentos de apoio", "chave_origem": chave}, _contrato(9, "limpador de janela", chave)])
    ix, _ = _monta(cru, tmp_path)
    assert [c["chave"] for c in entrega.procura_no_arquivo(["robô vidro"], None, "compra", ["limpador de janela"], indice=lambda: ix)] == [chave]


def _contrato(n, objeto, compra, **mais):
    return {"etapa": "contrato", "chave_origem": f"33000000000133-2-{n:06d}/2025", "chave_compra": compra, "objeto": objeto, "modalidade": None,
            "registro_preco": None, "publicada_em": "2025-03-01T10:00:00-03:00", **mais}


def test_o_pedido_de_edital_traz_a_compra_que_so_aparece_pelo_contrato_com_a_chave_da_compra(con, cru, tmp_path):
    so_no_contrato, com_linha = "33000000000133-1-000007/2025", "18457226000181-1-000001/2026"
    _grava(con, [
        {"objeto": "manutenção de chafariz da praça", "chave_origem": com_linha},
        _contrato(1, "manutenção de chafariz", so_no_contrato), _contrato(2, "manutenção de chafariz e fonte", so_no_contrato),
        _contrato(3, "manutenção de chafariz", com_linha),
        _contrato(4, "manutenção de chafariz", None),                                             # o contrato não diz a compra
        _contrato(5, "manutenção de chafariz", None, fonte="tce_mg", chave_origem="4055"),        # o do Tribunal de Minas também não
    ])
    ix, _ = _monta(cru, tmp_path)
    achadas = entrega.procura_no_arquivo(["manutenção de chafariz"], indice=lambda: ix)
    assert {c["chave"]: c["forma"] for c in achadas} == {so_no_contrato: None, com_linha: "pregao_eletronico_registro_de_precos"}
    assert next(c for c in achadas if c["chave"] == com_linha)["objeto"] == "manutenção de chafariz da praça"   # a linha da compra vale mais
    contratos = entrega.procura_no_arquivo(["manutenção de chafariz"], None, "contrato", indice=lambda: ix)
    assert contratos and all(c["chave"][14:17] == "-2-" for c in contratos)      # o pedido de contrato continua com o contrato


def test_o_contrato_que_nao_diz_a_compra_nao_toma_lugar_na_lista(con, cru, tmp_path):
    tribunal = [_contrato(n, "manutenção de chafariz", None, fonte="tce_mg", chave_origem=str(4000 + n), publicada_em="2026-08-01T00:00:00-03:00")
                for n in range(60)]
    _grava(con, [*tribunal, *(_contrato(100 + n, "manutenção de chafariz", f"33000000000133-1-{n:06d}/2025") for n in range(30))])
    ix, _ = _monta(cru, tmp_path)
    achadas = entrega.procura_no_arquivo(["manutenção de chafariz"], indice=lambda: ix)
    assert len({c["chave"] for c in achadas}) == len(achadas) == entrega.LIMITE_POR_GRUPO


def test_a_compra_com_linha_propria_sai_como_antes(con, cru, tmp_path):
    _grava(con, _sorteadas(900, 21))
    ix, _ = _monta(cru, tmp_path)
    comparadas = 0
    for objeto in ("limpeza de piscina escolar", "serviço de transporte", "vigilância armada predial", "aquisição de café gourmet"):
        antes = {c["chave_origem"]: c for c in ind.buscar(ix, objeto=objeto, limite=20, registro="compra")["compras"] if c["baixar"]}
        depois = {c["chave_origem"]: c for c in ind.buscar(ix, objeto=objeto, limite=20, registro="compra", compra_pelo_contrato=True)["compras"]}
        for chave in antes.keys() & depois.keys():
            assert {**depois[chave], "contratos_da_compra": 0} == {**antes[chave], "contratos_da_compra": 0}
            comparadas += 1
        assert all(c["baixar"]["compra"]["chave"][14:17] == "-1-" for c in depois.values()) and len(depois) >= len(antes)
    assert comparadas > 20


def test_sem_o_arquivo_a_entrega_diz_que_a_busca_falhou(tmp_path):
    sem_o_arquivo = lambda textos, comum, registro, outros: entrega.procura_no_arquivo(textos, comum, registro, outros, indice=lambda: ind.Indice(ind.FonteEmPasta(tmp_path)))  # noqa: E731
    r = entrega.sugerir("manutenção predial", nomes=[], procurar=sem_o_arquivo)
    assert r["situacao"] == "busca_falhou" and r["compras"] == [] and "indice" in r["motivo"]


def test_o_toque_abre_o_indice_e_nunca_vira_erro(monkeypatch):
    assert entrega.handler({"toque": "edital_de_fora"}) == {"toque": "ok"}       # com a busca no banco não há índice para abrir
    monkeypatch.setattr(entrega, "PROCURA_PADRAO", entrega.procura_no_arquivo)
    vezes = []
    monkeypatch.setattr(entrega, "_indice_do_arquivo", lambda: vezes.append(1))
    assert entrega.handler({"toque": "edital_de_fora"}) == {"toque": "ok"} and vezes == [1]
    def falha():
        raise ind.IndiceAusente("x")
    monkeypatch.setattr(entrega, "_indice_do_arquivo", falha)
    assert entrega.handler({"toque": "edital_de_fora"}) == {"toque": "sem indice", "erro": "IndiceAusente"}
