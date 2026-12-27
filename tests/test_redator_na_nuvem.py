"""A função do redator na nuvem, com um modelo de mentira que fala como o de verdade e falha, demora e corta no meio de propósito. Nada pago roda aqui."""
from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import anthropic
import pytest

from contato.lambdas import compras_banco
from contato.lambdas import redator as na_nuvem
from tests.test_compra_em_andamento import abrir, banco, certo, escolher, piloto, quem  # noqa: F401

CHAVE = "chave-de-mentira-que-nao-pode-aparecer"
DECISOES = json.dumps({"objeto": "cadeira de rodas", "solucao": "comprar", "divisao": "por item", "julgamento": "menor preço", "vigencia": "[FALTA: a vigência]",
                       "alternativas": ["alugar"], "requisitos": ["novo"], "riscos": [{"risco": "atraso", "causa": "a", "efeito": "e", "chance": "baixa", "peso": "alto", "medida": "m", "quem": "contratada"}]})
PARTE = "=== PARTE {} ===\nA secretaria precisa da cadeira de rodas para atender quem depende dela no dia a dia, e o texto desta parte explica o caso."


class ModeloDeMentira:
    def __init__(self):
        self.pedidos, self.falhas, self.sempre, self.trava = [], {}, None, threading.Lock()      # falhas: o número da chamada e o que dá errado nela
        dono = self

        class Atende(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers["content-length"])))
                assert corpo["model"] == "claude-opus-5-5" and corpo["stream"] is True and corpo["system"][0]["cache_control"] == {"type": "ephemeral"}
                pedido = corpo["messages"][0]["content"]
                with dono.trava:
                    dono.pedidos.append(pedido)
                    falha = dono.falhas.get(len(dono.pedidos)) or dono.sempre
                numero = falha in ("529", "429", "401")
                self.send_response(int(falha) if numero else 200)
                self.send_header("content-type", "application/json" if numero else "text/event-stream")
                self.send_header("retry-after", "7")
                self.end_headers()
                if numero:
                    self.wfile.write(b'{"type":"error","error":{"type":"overloaded_error","message":"cheio"}}')
                    return

                def manda(tipo, **c):
                    self.wfile.write(f"event: {tipo}\ndata: {json.dumps({'type': tipo, **c})}\n\n".encode())
                    self.wfile.flush()
                manda("message_start", message={"id": "m", "type": "message", "role": "assistant", "model": corpo["model"], "content": [], "stop_reason": None, "stop_sequence": None,
                                                "usage": {"input_tokens": 1000, "output_tokens": 1, "cache_read_input_tokens": 5000, "cache_creation_input_tokens": 0}})
                if falha == "demora":
                    time.sleep(1.5)
                    return
                texto = DECISOES if pedido.startswith("Antes de escrever") else "\n".join(PARTE.format(n) for n in re.findall(r"PARTE (\d+): ", pedido))
                manda("content_block_start", index=0, content_block={"type": "text", "text": ""})
                manda("content_block_delta", index=0, delta={"type": "text_delta", "text": texto[: len(texto) // 2]})
                if falha == "corta":
                    return
                if falha == "erro_no_meio":
                    manda("error", error={"type": "overloaded_error", "message": "cheio"})
                    return
                manda("content_block_delta", index=0, delta={"type": "text_delta", "text": texto[len(texto) // 2:]})
                manda("content_block_stop", index=0)
                manda("message_delta", delta={"stop_reason": "end_turn", "stop_sequence": None}, usage={"output_tokens": 2000})
                manda("message_stop")
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Atende)
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()

    def decisoes(self):
        return sum(p.startswith("Antes de escrever") for p in self.pedidos)

    def cliente(self):
        return anthropic.Anthropic(api_key=CHAVE, base_url=f"http://127.0.0.1:{self.servidor.server_port}", max_retries=0, timeout=anthropic.Timeout(1.0, connect=1.0))


class Caso:
    def __init__(self, mentira, evento):
        self.mentira, self.evento, self.seguintes, self.pausas, self.trava = mentira, evento, [], [], threading.Lock()
        self.compra = {k: evento[k] for k in ("usuario_id", "processo_id", "tipo")}

    def invocar(self, funcao, pedido):
        with self.trava:                      # na nuvem cada chamada tem o próprio ambiente
            return json.loads(json.dumps(compras_banco.handler(pedido), default=float))   # como a nuvem devolve o número com casas

    def rodar(self, resta=lambda: 900.0, evento=None):
        return na_nuvem.escrever(evento or self.evento, banco=na_nuvem.Banco("banco", invocar=self.invocar), cliente=self.mentira.cliente, resta=resta,
                                 chamar_a_seguinte=self.seguintes.append, dormir=self.pausas.append)


@pytest.fixture
def caso(quem, monkeypatch):  # noqa: F811
    monkeypatch.setattr(na_nuvem, "ESPIA_A_CADA_S", 1.1)          # a hora do banco anda de segundo em segundo
    mentira, compra = ModeloDeMentira(), abrir(quem["saude"])
    escolher(quem["saude"], compra)
    doc = certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")
    yield Caso(mentira, {"op": "redator.escrever", "usuario_id": quem["saude"], "processo_id": compra, "documento_id": doc["documento_id"], "tipo": "estudo_tecnico"})
    mentira.servidor.shutdown()


def test_o_modelo_cai_demora_e_corta_e_o_documento_sai_inteiro_sozinho(caso, capsys):
    caso.mentira.falhas = {1: "529", 3: "corta", 4: "erro_no_meio", 6: "demora", 8: "429"}
    assert caso.rodar()["situacao"] == "pronto"
    lido = certo("documento.ler", **caso.compra)
    assert lido["documento"]["terminou_em"] and all(p["estado"] == "pronta" and (p["texto"] or p["quadros"]) for p in lido["partes"])
    assert any(p["exigencias"] for p in lido["partes"])                   # o relatório do pé chega ao banco depois de a parte já estar pronta
    assert caso.pausas[0] == 7 and caso.mentira.decisoes() == 2           # esperou o que o serviço pediu, e repetiu só a que caiu
    r = certo("chamadas_de_ia.relatorio")
    assert r["total"]["chamadas"] == len(caso.mentira.pedidos) and r["total"]["falharam"] == 5 and r["total"]["custo_usd"] > 0
    assert r["por_linha"][0]["documento"] == f"Estudo técnico preliminar da compra {caso.evento['processo_id']}, versão 1"
    assert CHAVE not in "".join(capsys.readouterr())


def test_fora_do_ar_ate_o_fim_avisa_e_a_etapa_seguinte_continua_da_parte_em_que_parou(caso):
    caso.mentira.falhas = {n: "529" for n in range(5, 400)}
    with pytest.raises(na_nuvem.DocumentoParou, match="etapa seguinte ja foi chamada"):          # o erro é o que o alarme conta
        caso.rodar(resta=lambda: 125.0 if len(caso.pausas) > 12 else 900.0 if len(caso.pausas) < 12 else 61.0)
    prontas = {p["ordem"] for p in certo("documento.ler", **caso.compra)["partes"] if p["estado"] == "pronta"}
    assert prontas and [e["etapa"] for e in caso.seguintes] == [2]
    caso.mentira.falhas, antes = {}, len(caso.mentira.pedidos)
    assert caso.rodar(evento=caso.seguintes[0])["situacao"] == "pronto"
    pedidas = {int(n) for p in caso.mentira.pedidos[antes:] if p.startswith("DECISÕES") for n in re.findall(r"(?m)^PARTE (\d+): ", p)}
    assert pedidas and pedidas.isdisjoint(prontas)


def test_o_documento_que_nao_cabe_no_tempo_segue_em_outra_etapa_sem_erro(caso):
    assert caso.rodar(resta=lambda: 900.0 if len(caso.mentira.pedidos) < 4 else 50.0) == {"situacao": "continua", "etapa": 2}
    assert caso.rodar(evento=caso.seguintes[0]) == {"situacao": "pronto", "etapa": 2}
    certo("documento.escrever_parte_de_novo", **caso.compra, ordem=1)
    with pytest.raises(na_nuvem.DocumentoParou, match="nao coube"):
        caso.rodar(resta=lambda: 50.0, evento={**caso.evento, "etapa": na_nuvem.ETAPAS})


def _juntos(*tarefas):
    saidas = [None] * len(tarefas)
    fios = [threading.Thread(target=lambda n=n, t=t: saidas.__setitem__(n, t())) for n, t in enumerate(tarefas)]
    for f in fios:
        f.start()
    for f in fios:
        f.join(60)
    return saidas


def test_dois_servidores_e_dois_pedidos_iguais_dao_um_documento_so(caso):
    situacoes = [s["situacao"] for s in _juntos(caso.rodar, caso.rodar)]
    assert "pronto" in situacoes and caso.mentira.decisoes() == 1          # a segunda rodada não pagou nada
    feitos = _juntos(*[lambda: certo("documento.comecar", **caso.compra, de_novo=True)] * 2)
    assert len({f["documento_id"] for f in feitos}) == 1 and sorted(f["chamar"] for f in feitos) == [False, True]


def test_a_vez_de_quem_morreu_vence_e_a_de_quem_esta_vivo_nao(caso):
    dele = {k: caso.evento[k] for k in ("usuario_id", "documento_id")}
    assert certo("documento.pegar_a_vez", **dele, quem="morta", segundos=1)["minha"] is True
    assert certo("documento.pegar_a_vez", **dele, quem="outra", segundos=1)["minha"] is False
    assert caso.rodar()["situacao"] == "pronto"
    assert compras_banco.handler({"op": "documento.gravar_parte", **dele, "ordem": 1, "estado": "escrevendo", "vez": "morta"})["resultado"] == {"gravada": False, "parar": True}


def test_a_chave_recusada_para_sem_repetir_e_sem_mostrar_a_chave(caso, capsys):
    caso.mentira.sempre = "401"
    with pytest.raises(na_nuvem.DocumentoParou, match="401") as erro:
        caso.rodar()
    assert len(caso.mentira.pedidos) == 1 and not caso.seguintes and CHAVE not in str(erro.value) + "".join(capsys.readouterr())
    assert certo("documento.pegar_a_vez", usuario_id=caso.evento["usuario_id"], documento_id=caso.evento["documento_id"], quem="outra")["minha"] is True       # a vez foi solta


def test_nasce_desligada_com_alarme_e_sem_a_chave(monkeypatch):
    monkeypatch.delenv(na_nuvem.LIGADO, raising=False)
    assert na_nuvem.handler({"op": "redator.escrever"})["situacao"] == "desligado"
    tf = (Path(__file__).parent.parent / "carga_mapa" / "terraform" / "compras_redator.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "redator_ligado" \{.*?default\s+= false', tf, re.S) and "timeout       = 900" in tf
    assert "aws_sns_topic.alerta.arn" in tf and "aws_ssm_parameter" not in tf
