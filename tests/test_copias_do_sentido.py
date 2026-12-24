"""As 5 cópias acordadas da função do vetor de sentido (contato/copias_do_sentido.py, Decisão 202 de 23/12/2026), sem nuvem: a Lambda é um servidor
local em que cada cópia atende um pedido por vez, como na AWS, e a cópia livre mais antiga é a escolhida."""
from __future__ import annotations

import http.client
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from contato import copias_do_sentido as copias
from contato import nuvem
from contato.lambdas import compras_copia
from tests.test_tela_velocidade import na_lambda  # noqa: F401 - a fixture do ambiente da Lambda

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture
def lambda_local(na_lambda, monkeypatch):  # noqa: F811
    """`copias` guarda, por cópia, se ela está ocupada. `demora` diz quanto a cópia nova leva para subir."""
    class Nuvem:
        copias, eventos, demora, trava = {}, [], 0.0, threading.Lock()
    estado = Nuvem()
    estado.copias, estado.eventos = {}, []

    class Porta(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - o nome é do http.server
            evento = json.loads(self.rfile.read(int(self.headers["content-length"])))
            with estado.trava:
                estado.eventos.append((self.path, evento, self.headers["x-amz-invocation-type"]))
                nome = next((n for n, ocupada in estado.copias.items() if not ocupada), None)
                nova = nome is None
                nome = nome or f"copia-{len(estado.copias) + 1}"
                estado.copias[nome] = True
            time.sleep((estado.demora if nova else 0) + evento["segura_ms"] / 1000)
            with estado.trava:
                estado.copias[nome] = False
            corpo = json.dumps({"toque": "ok", "copia": nome}).encode()
            try:
                self.send_response(200)
                self.send_header("content-length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
            except OSError:
                pass        # quem tocou já desistiu de esperar

        def log_message(self, *a):
            pass
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Porta)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    monkeypatch.setattr(nuvem.http.client, "HTTPSConnection", lambda host, timeout, context: http.client.HTTPConnection(*servidor.server_address, timeout=timeout))
    yield estado
    servidor.shutdown()
    servidor.server_close()


def test_os_cinco_toques_caem_em_cinco_copias_diferentes(lambda_local, capsys):
    assert copias.acordar() == {"acordadas": 5, "subindo": 0, "rodadas": 1}
    assert len(lambda_local.copias) == 5 and copias.acordar()["acordadas"] == 5 and len(lambda_local.copias) == 5      # as mesmas 5, sem subir outra
    caminho, evento, tipo = lambda_local.eventos[0]
    assert caminho.endswith("/functions/carga-mapa-compras-sentido/invocations") and evento == {"toque": "sentido", "segura_ms": 400} and tipo == "RequestResponse"
    assert "[copias-do-sentido] {'acordadas': 5" in capsys.readouterr().out


def test_um_toque_atras_do_outro_acordaria_uma_copia_so(lambda_local):
    """O que cinco relógios soltos fariam: cada toque acha a mesma cópia livre."""
    nomes = {nuvem.invocar_juntas("carga-mapa-compras-sentido", {"toque": "sentido", "segura_ms": 1}, 1)[0]["copia"] for _ in range(5)}
    assert nomes == {"copia-1"}


def test_a_copia_que_sobe_nao_prende_quem_toca(lambda_local, monkeypatch):
    lambda_local.copias["copia-1"] = False
    lambda_local.demora = 3.0
    monkeypatch.setattr(copias, "ESPERA_S", 0.8)
    inicio = time.monotonic()
    assert copias.acordar() == {"acordadas": 1, "subindo": 4, "rodadas": 1}
    assert time.monotonic() - inicio < 2.0


def test_toques_na_mesma_copia_saem_outra_vez_segurando_mais():
    pedidos = []

    def chamar(funcao, evento, quantas, leitura_s):
        pedidos.append(evento["segura_ms"])
        return [{"copia": "a" if len(pedidos) == 1 else str(n)} for n in range(quantas)]
    assert copias.acordar(chamar) == {"acordadas": 5, "subindo": 0, "rodadas": 2} and pedidos == [400, 800]


def test_a_funcao_da_copia_noturna_so_toca_e_a_falha_nao_repete(monkeypatch):
    monkeypatch.setattr(compras_copia.compras_contratos, "rotina", lambda *a: pytest.fail("o toque não copia nada"))
    monkeypatch.setattr(copias, "acordar", lambda: {"acordadas": 5, "subindo": 0, "rodadas": 1})
    assert compras_copia.handler({"op": "copias_do_sentido.acordar"})["resultado"]["acordadas"] == 5

    def caiu():
        raise nuvem.NuvemErro("fora")
    monkeypatch.setattr(copias, "acordar", caiu)
    assert compras_copia.handler({"op": "copias_do_sentido.acordar"})["ok"] is False      # volta como resposta, sem acender o alarme de erro


def test_o_agendador_chama_a_funcao_que_toca_as_cinco():
    toque = (RAIZ / "carga_mapa" / "terraform" / "compras_toque.tf").read_text(encoding="utf-8")
    assert re.search(r'sentido = \{ funcao = aws_lambda_function\.compras_copia\.arn, evento = \{ op = "copias_do_sentido\.acordar" \} \}', toque)


def test_o_custo_por_mes_fica_abaixo_do_teto():
    """A Decisão 202 falou em perto de US$ 2 a mais por mês, com 2.048 MB e sem a leitura dos pesos. Os limites de hoje são os da Decisão 241
    (24/12/2026): o valor da conta com 2.560 MB, com uma folga pequena. A conta: cada cópia paga 2,5 GB a US$ 0,0000133334 por GB e segundo, em 8.640 toques
    de 0,45 s e em 360 subidas de 60 s, que é o pior caso. Dá US$ 0,85 por cópia, US$ 4,30 com as 5 e US$ 3,42 a mais que com uma só."""
    assert copias.COPIAS == 5 and copias.custo_por_mes() < 4.4
    assert 1.0 < copias.custo_por_mes() - copias.custo_por_mes(1) < 3.5
