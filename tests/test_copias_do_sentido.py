"""As 5 cópias acordadas de cada função que o servidor espera (contato/copias_do_sentido.py, Decisões 202 e 266), sem nuvem: a Lambda é um servidor local
em que cada cópia atende um pedido por vez, como na AWS, e a cópia livre mais antiga é a escolhida."""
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
from contato import entrega_do_edital_de_fora, nuvem, tela_do_piloto, toque
from contato.lambdas import banco as banco_da_captacao
from contato.lambdas import compras_banco, compras_copia
from tests.test_tela_velocidade import na_lambda  # noqa: F401 - a fixture do ambiente da Lambda

RAIZ = Path(__file__).resolve().parent.parent
TF = RAIZ / "carga_mapa" / "terraform"
QUATRO = {"acordadas": 4, "subindo": 0, "levas": 1}
FOLGA_DA_CI = 4       # o servidor local segura a cópia 4 vezes mais: na máquina cheia da CI, os 5 pedidos chegam mais espalhados que na AWS
CINCO = {"acordadas": 5, "subindo": 0, "levas": 1}
BANCO = {**CINCO, "conexoes": 5}


@pytest.fixture
def lambda_local(na_lambda, monkeypatch):  # noqa: F811
    """`copias` guarda, por função, se cada cópia está ocupada. `demora` diz quanto a cópia nova leva para subir, e `recusa`, as funções que a AWS nega.
    `conexoes` são as cópias da função do banco com conexão aberta, e `de_pessoas`, as conexões de quem está usando o sistema."""
    class Nuvem:
        demora, trava, de_pessoas, mais_abertas = 0.0, threading.Lock(), 0, 0
    estado = Nuvem()
    estado.copias, estado.eventos, estado.recusa, estado.conexoes = {}, [], {}, set()

    class Porta(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - o nome é do http.server
            evento, funcao = json.loads(self.rfile.read(int(self.headers["content-length"]))), self.path.split("/")[3]
            codigo, erro_da_funcao = estado.recusa.get(funcao, (200, None))
            with estado.trava:
                estado.eventos.append((funcao, evento, self.headers["x-amz-invocation-type"]))
                dela = estado.copias.setdefault(funcao, {})
                nome = next((n for n, ocupada in dela.items() if not ocupada), None)
                nova = nome is None
                nome = nome or f"copia-{len(dela) + 1}"
                dela[nome] = True
                if evento.get("abre"):
                    estado.conexoes.add(nome)
                    estado.mais_abertas = max(estado.mais_abertas, len(estado.conexoes) + estado.de_pessoas)
            time.sleep((estado.demora if nova else 0) + FOLGA_DA_CI * evento["segura_ms"] / 1000)
            toque_dela = {"toque": "ok", "copia": nome}
            with estado.trava:
                dela[nome] = False
                if funcao == "carga-mapa-compras-banco":
                    tem = nome in estado.conexoes
                    toque_dela.update({"conexao": tem, **({"abertas": len(estado.conexoes) + estado.de_pessoas} if tem else {})})
            corpo = json.dumps({"ok": True, "op": "toque", "resultado": toque_dela} if "op" in evento else toque_dela).encode()      # as duas do banco embrulham
            try:
                self.send_response(codigo)
                if erro_da_funcao:
                    self.send_header("x-amz-function-error", erro_da_funcao)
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


def _so(monkeypatch, *nomes):
    monkeypatch.setattr(copias, "FUNCOES", {n: copias.FUNCOES[n] for n in nomes})


def test_cada_funcao_fica_com_as_copias_dela_diferentes(lambda_local, capsys):
    """A primeira vez, como depois de uma publicação: na do banco, uma cópia abre a conexão e conta, e as outras 4 abrem na leva seguinte."""
    assert copias.acordar() == {"banco": {**BANCO, "levas": 3}, "tela": CINCO, "outros_orgaos": CINCO, "captacao": QUATRO, "sentido": CINCO}
    assert {funcao: len(dela) for funcao, dela in lambda_local.copias.items()} == {
        "carga-mapa-compras-banco": 5, "carga-mapa-compras-tela": 5, "carga-mapa-compras-edital-de-fora": 5, "contato-venda-banco": 4,
        "carga-mapa-compras-sentido": 5}
    assert '[copias-acordadas] {"banco": {"acordadas": 5' in capsys.readouterr().out
    lambda_local.eventos.clear()
    assert copias.acordar() == {"banco": BANCO, "tela": CINCO, "outros_orgaos": CINCO, "captacao": QUATRO, "sentido": CINCO}      # o de 5 em 5 minutos
    assert sorted(map(len, lambda_local.copias.values())) == [4, 5, 5, 5, 5] and lambda_local.mais_abertas == 5      # as mesmas, sem subir outra
    por_funcao = {funcao: evento for funcao, evento, _ in lambda_local.eventos}
    assert por_funcao == {"carga-mapa-compras-banco": {"op": "toque", "segura_ms": 80}, "carga-mapa-compras-tela": {"toque": "compras", "segura_ms": 80},
                          "carga-mapa-compras-edital-de-fora": {"toque": "edital_de_fora", "segura_ms": 80},
                          "contato-venda-banco": {"op": "toque", "segura_ms": 80},
                          "carga-mapa-compras-sentido": {"toque": "sentido", "segura_ms": 200}}
    assert {tipo for _, _, tipo in lambda_local.eventos} == {"RequestResponse"}


def test_um_toque_atras_do_outro_acordaria_uma_copia_so(lambda_local):
    """O que cinco relógios soltos fariam: cada toque acha a mesma cópia livre."""
    nomes = {nuvem.invocar_juntas("carga-mapa-compras-sentido", [{"toque": "sentido", "segura_ms": 1}])[0]["copia"] for _ in range(5)}
    assert nomes == {"copia-1"}


def test_a_copia_que_sobe_nao_prende_quem_toca(lambda_local, monkeypatch):
    _so(monkeypatch, "tela")
    lambda_local.copias["carga-mapa-compras-tela"] = {"copia-1": False}
    lambda_local.demora = 3.0
    monkeypatch.setattr(copias, "ESPERA_S", 0.8)
    inicio = time.monotonic()
    assert copias.acordar() == {"tela": {"acordadas": 1, "subindo": 4, "levas": 1}}
    assert time.monotonic() - inicio < 2.0


def test_toques_na_mesma_copia_saem_outra_vez_segurando_mais(monkeypatch):
    _so(monkeypatch, "tela")
    pedidos = []

    def chamar(funcao, eventos, leitura_s):
        pedidos.append({e["segura_ms"] for e in eventos})
        return [{"toque": "ok", "copia": "a" if len(pedidos) == 1 else str(n)} for n in range(len(eventos))]
    assert copias.acordar(chamar) == {"tela": {**CINCO, "levas": 2}} and pedidos == [{80}, {160}]


@pytest.mark.parametrize("de_pessoas, com_conexao, abertas_no_pior", [
    (6, 0, 7),       # 3 pessoas no Novo pedido, 2 consultas cada, em cópias que o toque não alcança: uma abre, conta 7, e o toque para aí
    (5, 0, 6),
    (2, 3, 5),       # duas das 5 cópias acordadas estão ocupadas com pessoas: as que ficaram no lugar delas não abrem conexão
    (1, 2, 3),       # com gente usando, a cópia sem conexão espera: a consulta da pessoa abre a dela, ou o toque seguinte abre
    (0, 3, 5)])      # duas cópias perderam a conexão, e ninguém está usando: as duas abrem
def test_o_toque_nao_soma_conexao_as_de_quem_esta_usando(lambda_local, monkeypatch, de_pessoas, com_conexao, abertas_no_pior):
    """O teto do usuário do banco é 10. Com 6 consultas de pessoas, 5 conexões do toque a mais fariam alguém esperar vaga."""
    _so(monkeypatch, "banco")
    lambda_local.copias["carga-mapa-compras-banco"] = {f"copia-{n}": False for n in range(1, 6)}
    lambda_local.conexoes.update(f"copia-{n}" for n in range(1, com_conexao + 1))
    lambda_local.de_pessoas, lambda_local.mais_abertas = de_pessoas, de_pessoas + com_conexao
    r = copias.acordar()["banco"]
    assert r["acordadas"] == 5 and lambda_local.mais_abertas == r["conexoes"] == abertas_no_pior and r["levas"] < copias.LEVAS


def test_com_o_banco_fora_o_toque_nao_insiste(monkeypatch):
    _so(monkeypatch, "banco")
    levas = []

    def chamar(funcao, eventos, leitura_s):
        levas.append(sum(e.get("abre", False) for e in eventos))
        return [{"ok": True, "op": "toque", "resultado": {"copia": str(n), "conexao": False, **({"sem_banco": "fora"} if e.get("abre") else {})}}
                for n, e in enumerate(eventos)]
    assert copias.acordar(chamar)["banco"]["acordadas"] == 5 and levas == [0, 1, 1, 1]


@pytest.mark.parametrize("recusa", [(403, None), (404, None), (200, "Unhandled")])
def test_a_funcao_que_recusa_os_cinco_toques_acende_o_alarme_e_as_outras_sao_tocadas(lambda_local, monkeypatch, recusa):
    _so(monkeypatch, "banco", "tela")
    monkeypatch.setattr(compras_copia.compras_contratos, "rotina", lambda *a: pytest.fail("o toque não copia nada"))
    lambda_local.recusa["carga-mapa-compras-banco"] = recusa
    with pytest.raises(copias.CopiasRecusadas, match="^banco: ChamadaRecusada|^banco: invocacao de carga-mapa-compras-banco falhou"):
        compras_copia.handler({"op": "copias_do_sentido.acordar"})           # a função termina com erro, e a métrica Errors é a do alarme (alerta.tf)
    assert len(lambda_local.copias["carga-mapa-compras-tela"]) == 5


@pytest.mark.parametrize("falha", [429, 500, "rede"])
def test_a_falha_que_passa_sozinha_nao_acende_o_alarme(lambda_local, monkeypatch, falha):
    _so(monkeypatch, "banco", "tela")
    if falha == "rede":
        monkeypatch.setattr(copias.nuvem, "invocar_juntas", lambda *a, **k: (_ for _ in ()).throw(nuvem.NuvemErro("fora")))
    else:
        lambda_local.recusa["carga-mapa-compras-banco"] = (falha, None)
    r = compras_copia.handler({"op": "copias_do_sentido.acordar"})
    assert r["ok"] is True and r["resultado"]["banco"]["acordadas"] == 0
    assert r["resultado"]["tela"]["acordadas"] == (0 if falha == "rede" else 5)


def test_o_toque_nao_copia_nada(monkeypatch):
    monkeypatch.setattr(compras_copia.compras_contratos, "rotina", lambda *a: pytest.fail("o toque não copia nada"))
    monkeypatch.setattr(copias, "acordar", lambda: {"banco": BANCO})
    assert compras_copia.handler({"op": "copias_do_sentido.acordar"}) == {"ok": True, "op": "copias_do_sentido.acordar", "resultado": {"banco": BANCO}}


def test_cada_funcao_entende_o_toque_que_recebe_e_diz_o_nome_da_copia(monkeypatch):
    """O contrato entre quem toca e as quatro funções deste pacote. O da função do modelo está em tests/test_sentido_da_imagem.py."""
    monkeypatch.setattr(compras_banco, "_guardada", None)
    monkeypatch.setattr(tela_do_piloto, "_aprontar_a_copia", dict)
    monkeypatch.setattr(entrega_do_edital_de_fora, "_aprontar_a_copia", dict)
    atende = {"banco": compras_banco.handler, "tela": tela_do_piloto.handler, "outros_orgaos": entrega_do_edital_de_fora.handler,
              "captacao": banco_da_captacao.handler}
    assert set(atende) | {"sentido"} == set(copias.FUNCOES)
    for nome, handler in atende.items():
        funcao, inicio = copias.FUNCOES[nome], time.monotonic()
        dito = copias._dito(handler({**funcao.evento, "segura_ms": 60}))
        assert dito["copia"] == toque.COPIA and dito.get("conexao") is (False if nome == "banco" else None), nome
        assert time.monotonic() - inicio >= 0.06, nome


def test_o_agendador_e_a_publicacao_chamam_a_funcao_que_toca():
    assert re.search(r'sentido = \{ funcao = aws_lambda_function\.compras_copia\.arn, evento = \{ op = "copias_do_sentido\.acordar" \} \}',
                     (TF / "compras_toque.tf").read_text(encoding="utf-8"))
    fluxo = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    passo = fluxo.index('''--payload '{"op": "copias_do_sentido.acordar"}\'''')
    assert fluxo.index("terraform apply (o mesmo plano que a trava leu)") < passo < fluxo.index("name: migração do banco (função na rede privada")
    chama = re.search(r'Sid\s*=\s*"ChamaAsFuncoesDoBancoDoPiloto"(.*?)\n\s*\}', (RAIZ / "infra/github/main.tf").read_text(encoding="utf-8"), re.DOTALL)[1]
    assert "-compras-copia" in chama
    # a função da captação é trocada no fim da publicação, e as cópias dela nascem de novo ali
    troca = fluxo.index('aws lambda wait function-updated --function-name "${FUNCAO_BANCO}"')
    assert fluxo.index('"op": "copias_do_sentido.acordar"', troca) < fluxo.index("- name:", troca) and fluxo.count("copias_do_sentido.acordar\"}") == 2


def test_o_nome_a_memoria_e_a_permissao_sao_os_do_terraform():
    textos = {a.name: a.read_text(encoding="utf-8") for a in TF.glob("*.tf")}
    tudo = "\n".join(textos.values())
    assert re.search(r'variable "prefixo" \{.*?default\s*=\s*"carga-mapa"', tudo, re.DOTALL)
    papel = re.search(r'data "aws_iam_policy_document" "compras_copia" \{(.*?)\n\}\n', textos["compras_copia.tf"], re.DOTALL)[1]
    recurso = {"banco": ("compras_funcoes.tf", "compras_banco"), "tela": ("compras_tela.tf", "compras_tela"),
               "outros_orgaos": ("compras_edital_de_fora.tf", "compras_edital_de_fora"), "sentido": ("compras_sentido.tf", "compras_sentido")}
    for nome, (arquivo, local) in recurso.items():
        funcao = copias.FUNCOES[nome]
        assert re.search(rf'nome_{local}\s*=\s*"\$\{{var\.prefixo\}}-{funcao.nome.removeprefix("carga-mapa-")}"', tudo), nome
        bloco = re.search(rf'resource "aws_lambda_function" "{local}" \{{(.*?)\n\}}\n', textos[arquivo], re.DOTALL)[1]
        assert int(re.search(r"memory_size\s*=\s*(\d+)", bloco)[1]) == round(funcao.memoria_gb * 1024), nome
        assert f"local.nome_{local}}}" in papel or f"local.arn_{local}" in papel, nome
    assert set(recurso) | {"captacao"} == set(copias.FUNCOES)
    assert re.search(rf'variable "funcao_banco" \{{.*?default\s*=\s*"{copias.FUNCOES["captacao"].nome}"', tudo, re.DOTALL) and "[var.funcao_banco]" in papel


def test_o_custo_por_mes_e_o_que_o_pacote_diz():
    """A conta de cada função: 5 cópias (4 na da captação), cada uma com a memória dela a US$ 0,0000133334 por GB e segundo, em 8.640 toques e em 360 subidas. A do vetor é a
    das Decisões 202 e 241, com a subida de 60 s, que é o pior caso, e o toque dela segura a metade do tempo de antes."""
    conta = copias.custo_por_mes()
    assert copias.COPIAS == 5 and round(conta["sentido"], 2) == 3.97
    assert {nome: round(conta[nome], 2) for nome in ("banco", "tela", "outros_orgaos", "captacao", "quem_toca")} == {
        "banco": 0.24, "tela": 0.1, "outros_orgaos": 0.24, "captacao": 0.03, "quem_toca": 0.12}
