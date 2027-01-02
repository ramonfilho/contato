"""A função do redator na nuvem, com um modelo de mentira que fala como o de verdade e falha, demora e corta no meio de propósito. Nada pago roda aqui."""
from __future__ import annotations

import os
import contextlib
import getpass
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import anthropic
import psycopg
import pytest

from contato import config, db, etapas_da_compra, modelo, nuvem
from contato.conexao_da_funcao import ConexaoDaFuncao
from contato.lambdas import compras_banco, compras_migracao
from contato.lambdas import redator as na_nuvem
from contato import tela_do_documento
from contato import tela_do_piloto as tela
from tests.conftest import url_admin_teste
from tests.test_busca_e_custo_do_piloto import BASE, SEGREDO, _pedido, _sessao
from tests.test_compra_em_andamento import SENHA, abrir, ate, banco, certo, escolher, piloto, quem  # noqa: F401

CHAVE = "chave-de-mentira-que-nao-pode-aparecer"
DECISOES = json.dumps({"objeto": "cadeira de rodas", "solucao": "comprar", "divisao": "por item", "julgamento": "menor preço", "vigencia": "[FALTA: a vigência]",
                       "alternativas": ["alugar"], "requisitos": ["novo"], "riscos": [{"risco": "atraso", "causa": "a", "efeito": "e", "chance": "baixa", "peso": "alto", "medida": "m", "quem": "contratada"}]})
PARTE = "=== PARTE {} ===\nA secretaria precisa da cadeira de rodas para atender quem depende dela no dia a dia, e o texto desta parte explica o caso."


def resposta(pedido):
    """O que o modelo de mentira devolve: as decisões, o veredito de cada frase (e de cada exigência da lei) ou o texto das partes pedidas."""
    if "Monte a ficha técnica desta compra" in pedido:
        return DECISOES
    if pedido.startswith("AS FRASES") or "\nAS EXIGÊNCIAS" in pedido:
        frases = re.findall(r"(?m)^(\d+)\. ", pedido)
        return "\n".join([f"{n}. D" for n in frases] + [f"E{n} sim {frases[0]}" for n in re.findall(r"(?m)^E(\d+)", pedido) if frases])
    return "\n".join(PARTE.format(n) for n in re.findall(r"PARTE (\d+): ", pedido)) or "{}"


class ModeloDeMentira:
    def __init__(self):
        self.chave, self.sem_credito = CHAVE, set()             # as chaves de contas sem crédito
        self.responde = lambda pedido, sistema: resposta(pedido)          # quem quer outro texto troca esta função
        self.pedidos, self.falhas, self.sempre, self.trava = [], {}, lambda: None, threading.Lock()      # falhas: o número da chamada e o que dá errado nela
        dono = self

        class Atende(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers["content-length"])))
                assert (corpo["model"], "thinking" in corpo) in (("claude-opus-5-5", True), ("claude-haiku-5-5", False)) and corpo["stream"] is True and corpo["inference_geo"] == "us" and corpo["system"][0]["cache_control"] == {"type": "ephemeral"}
                pedido = corpo["messages"][0]["content"]
                with dono.trava:
                    dono.pedidos.append(pedido)
                    falha = dono.falhas.get(len(dono.pedidos)) or dono.sempre()
                if (self.headers["x-api-key"] or self.headers["authorization"] or "").removeprefix("Bearer ") in dono.sem_credito:
                    self.send_response(400)
                    self.send_header("content-type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"type":"error","error":{"type":"invalid_request_error","message":"Your credit balance is too low to access the Anthropic API."}}')
                    return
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
                texto = dono.responde(pedido, corpo["system"][0]["text"])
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
        return sum(p.startswith("FATOS DESTA COMPRA") for p in self.pedidos)

    def cliente(self):
        return anthropic.Anthropic(api_key=self.chave, base_url=f"http://127.0.0.1:{self.servidor.server_port}", max_retries=0, timeout=anthropic.Timeout(1.0, connect=1.0))


def _com_a_conta(url, *conta):
    """O mesmo banco e o mesmo esquema, com outra conta: o usuário e a senha de teste dele."""
    return psycopg.conninfo.make_conninfo(**{**psycopg.conninfo.conninfo_to_dict(url), **dict(zip(("user", "password"), conta, strict=True))})


class CopiasDaFuncaoDoBanco:
    """Como na nuvem: cada pedido que corre ao mesmo tempo ocupa uma cópia da função do banco, e cada cópia tem a própria conexão. Com uma conexão só, dois pedidos juntos
    entram na transação um do outro, o que na nuvem não acontece. Cada cópia entra com um usuário igual ao do ar, criado pela mesma função que cria o de lá
    (contato/lambdas/compras_migracao.py, conceder), e não com o dono do banco: a leitura ou a gravação sem permissão cai aqui, antes de cair no ar."""

    SENHA_DO_AR = "senha-de-teste"

    def __init__(self):
        self.papel, self.dono = f"teste_do_ar_{os.getpid()}_{id(self) % 1_000_000}", None
        self.todas, self.livres, self.trava, self.fio = [], [], threading.Lock(), threading.local()

    def abrir(self, instancia, espera_s=None):
        with self.trava:
            if self.dono is None:
                self.url, admin = db.url_da_config(config.carregar(instancia)), psycopg.conninfo.conninfo_to_dict(url_admin_teste())
                self.dono = (instancia, _com_a_conta(self.url, admin.get("user") or getpass.getuser(), admin.get("password")))
                with contextlib.closing(db.conectar_restrito(*self.dono)) as con:
                    compras_migracao.conceder(con, self.SENHA_DO_AR, self.papel)
            if not self.livres:
                do_ar = _com_a_conta(self.url, self.papel, self.SENHA_DO_AR)
                self.todas.append(ConexaoDaFuncao(lambda: db.conectar_restrito(instancia, do_ar)))
                self.livres.append(self.todas[-1])
            self.fio.copia = self.livres.pop()
        return self.fio.copia.abrir(espera_s)

    def soltar(self):
        copia, self.fio.copia = getattr(self.fio, "copia", None), None
        if copia is not None:
            copia.soltar()
            with self.trava:
                self.livres.append(copia)

    def fechar(self):
        for copia in self.todas:
            copia.fechar()
        if self.dono is not None:
            with contextlib.closing(db.conectar_restrito(*self.dono)) as con:
                con.execute(f'DROP OWNED BY "{self.papel}"')
                con.execute(f'DROP ROLE "{self.papel}"')


class Relogio:
    """Os 15 minutos da função em 3 segundos: a espera e o tempo que resta andam 300 vezes mais depressa."""
    VEZES = 300

    def __init__(self):
        self.comecou = time.monotonic()

    def resta(self):
        return 900.0 - (time.monotonic() - self.comecou) * self.VEZES

    def dormir(self, segundos):
        time.sleep(segundos / self.VEZES)


class RelogioDaQueda(Relogio):
    """O serviço cai na quinta chamada e volta 7 minutos depois. Só esses 7 minutos andam 300 vezes mais depressa. Antes e depois deles o segundo é o de verdade, porque ali o
    que passa é o tempo da máquina do teste, e a máquina cheia gastava em 1,6 segundo os 8 minutos que sobram."""
    QUEDA = 420.0
    caiu = None

    def fora_do_ar(self, chamadas):
        if chamadas > 4 and self.caiu is None:
            self.caiu = time.monotonic()
        return self.caiu is not None and (time.monotonic() - self.caiu) * self.VEZES < self.QUEDA

    def resta(self):
        agora = time.monotonic()
        if self.caiu is None:
            return 900.0 - (agora - self.comecou)
        na_queda = min(agora - self.caiu, self.QUEDA / self.VEZES)
        return 900.0 - (agora - self.comecou - na_queda) - na_queda * self.VEZES


class Caso:
    def __init__(self, mentira, copias, evento):
        self.mentira, self.copias, self.evento, self.seguintes, self.pausas = mentira, copias, evento, [], []
        self.compra = {k: evento[k] for k in ("usuario_id", "processo_id", "tipo")}

    def invocar(self, funcao, pedido):
        return json.loads(json.dumps(compras_banco.handler(pedido), default=float))   # como a nuvem devolve o número com casas

    def rodar(self, resta=lambda: 900.0, evento=None, dormir=None):
        return na_nuvem.escrever(evento or self.evento, banco=na_nuvem.Banco("banco", invocar=self.invocar), cliente=self.mentira.cliente, resta=resta,
                                 chamar_a_seguinte=self.seguintes.append, dormir=dormir or self.pausas.append)

    def prontas(self):
        return {p["ordem"]: p["id"] for p in certo("documento.ler", **self.compra)["partes"] if p["estado"] == "pronta"}


@pytest.fixture
def caso(quem, monkeypatch):  # noqa: F811
    monkeypatch.setattr(na_nuvem, "ESPIA_A_CADA_S", 1.1)          # a hora do banco anda de segundo em segundo
    copias = CopiasDaFuncaoDoBanco()
    monkeypatch.setattr(compras_banco, "_abrir", copias.abrir)
    monkeypatch.setattr(compras_banco, "_soltar", copias.soltar)
    mentira, compra = ModeloDeMentira(), abrir(quem["saude"])
    escolher(quem["saude"], compra)
    doc = certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")
    yield Caso(mentira, copias, {"op": "redator.escrever", "usuario_id": quem["saude"], "processo_id": compra, "documento_id": doc["documento_id"], "tipo": "estudo_tecnico"})
    mentira.servidor.shutdown()
    copias.fechar()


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


def test_fora_do_ar_ate_o_fim_avisa_e_a_etapa_seguinte_continua_da_parte_em_que_parou(caso, capsys):
    """O modelo cai com partes já prontas e não volta mais. Quem percebe que o tempo acabou é a chamada nova, que nem sai: mesmo assim o aviso tem de acender."""
    caso.mentira.falhas, relogio = {n: "529" for n in range(16, 4000)}, Relogio()
    with pytest.raises(na_nuvem.DocumentoParou, match="(?:respondeu 529|sem conexão).*etapa seguinte ja foi chamada"):
        # o erro é o que o alarme conta. Na máquina cheia, a última chamada pode cair pelo segundo de espera do teste antes de o 529 chegar
        caso.rodar(relogio.resta, dormir=relogio.dormir)
    assert relogio.resta() > 0                                            # saiu sozinha, antes de a nuvem cortar a função
    prontas = caso.prontas()
    assert prontas and [e["etapa"] for e in caso.seguintes] == [2]
    caso.mentira.falhas, antes = {}, len(caso.mentira.pedidos)
    assert caso.rodar(evento=caso.seguintes[0])["situacao"] == "pronto"
    pedidas = {int(n) for p in caso.mentira.pedidos[antes:] if p.startswith("Escreva só as partes abaixo") for n in re.findall(r"(?m)^PARTE (\d+): ", p)}
    assert pedidas and pedidas.isdisjoint(prontas)
    assert certo("documento.ler", **caso.compra)["documento"]["terminou_em"]


def test_fora_do_ar_por_uns_minutos_volta_na_mesma_rodada_sem_aviso_nenhum(caso):
    relogio = RelogioDaQueda()
    caso.mentira.sempre = lambda: "529" if relogio.fora_do_ar(len(caso.mentira.pedidos)) else None
    assert caso.rodar(relogio.resta, dormir=relogio.dormir) == {"situacao": "pronto", "etapa": 1}
    assert not caso.seguintes and certo("chamadas_de_ia.relatorio")["total"]["falharam"] > 0


def test_o_documento_que_nao_cabe_no_tempo_segue_em_outra_etapa_sem_erro(caso):
    assert caso.rodar(resta=lambda: 900.0 if len(caso.mentira.pedidos) < 4 else 50.0) == {"situacao": "continua", "etapa": 2}
    assert caso.rodar(evento=caso.seguintes[0]) == {"situacao": "pronto", "etapa": 2}
    certo("documento.escrever_parte_de_novo", **caso.compra, ordem=1, sobre=caso.prontas()[1])
    with pytest.raises(na_nuvem.DocumentoParou, match="nao coube"):
        caso.rodar(resta=lambda: 50.0, evento={**caso.evento, "etapa": na_nuvem.ETAPAS})


def _juntos(*tarefas):
    """Todas começam no mesmo instante, e o erro de uma aparece no teste em vez de sumir com o fio."""
    largada = threading.Barrier(len(tarefas))

    def corre(tarefa):
        largada.wait(10)
        return tarefa()
    with ThreadPoolExecutor(len(tarefas)) as fios:
        return [f.result(60) for f in [fios.submit(corre, t) for t in tarefas]]


def test_dois_servidores_e_dois_pedidos_iguais_dao_um_documento_so(caso):
    assert "pronto" in [s["situacao"] for s in _juntos(caso.rodar, caso.rodar)]
    escritas = [p for p in caso.mentira.pedidos if p.startswith("DECISÕES")]
    assert caso.mentira.decisoes() == 1 and len(set(escritas)) == len(escritas)          # a segunda rodada não pagou nada, e nenhuma parte foi escrita duas vezes
    lido = certo("documento.ler", **caso.compra)
    assert [p["ordem"] for p in lido["partes"]] == list(range(1, len(lido["partes"]) + 1)) and all(p["estado"] == "pronta" for p in lido["partes"])
    assert len(caso.copias.todas) <= 5                                    # as duas rodadas, com a renovação da vez de cada uma: metade das 10 conexões fica para as telas
    feitos = _juntos(*[lambda: certo("documento.comecar", **caso.compra, de_novo=True)] * 2)          # o segundo clique em "escrever de novo"
    assert len({f["documento_id"] for f in feitos}) == 1 and sorted(f["chamar"] for f in feitos) == [False, True]


def test_a_tela_custo_de_ia_mostra_o_custo_de_cada_documento(caso, banco, quem):  # noqa: F811
    """Dois documentos, um com uma chamada interrompida no meio: cada um é uma linha com o nome dele, e o custo é o que o banco guardou, com a interrompida dentro."""
    caso.mentira.falhas, outra = {3: "corta"}, abrir(quem["saude"])
    escolher(quem["saude"], outra)
    doc = certo("documento.comecar", usuario_id=quem["saude"], processo_id=outra, tipo="estudo_tecnico")
    caso.rodar()
    caso.rodar(evento={**caso.evento, "processo_id": outra, "documento_id": doc["documento_id"]})
    banco.execute("UPDATE usuario SET ve_custo = TRUE WHERE email = 'central@x.example'")
    fonte = tela.fonte_direta(banco)
    corpo = tela.tratar(_pedido("/custo-ia", _sessao(fonte, "central@x.example", SENHA)), fonte, SEGREDO, BASE)["body"]
    gasto = {(l["documento"], l["tipo"], l["modelo"]): l for l in banco.execute("SELECT documento, tipo, modelo, SUM(custo_usd) AS usd, COUNT(*) AS n, COUNT(*) FILTER (WHERE estado = 'falhou' AND custo_usd > 0) AS caidas "
                                                      "FROM chamada_de_ia GROUP BY documento, tipo, modelo").fetchall()}
    assert {nome for nome, _, _ in gasto} == {f"Estudo técnico preliminar da compra {n}, versão 1" for n in (caso.evento["processo_id"], outra)} and sum(g["caidas"] for g in gasto.values()) == 1
    linhas = [[re.sub(r"<[^>]+>|\xa0", " ", c).strip() for c in re.findall(r"<td.*?</td>", l)] for l in re.findall(r"<tr><td.*?</tr>|<tr data.*?</tr>", corpo)]
    for (nome, tipo, qual), g in gasto.items():
        assert ["Estudo técnico", nome, {"redacao": "Redação", "conferencia": "Conferência"}[tipo], qual, str(g["n"]), "0", f"US$ {float(g['usd']):.4f}".replace(".", ",")] in [l[:7] for l in linhas]
    assert "1 falhou." in corpo and "com custo zero" not in corpo


def test_a_vez_de_quem_morreu_vence_e_a_de_quem_esta_vivo_nao(caso, banco):  # noqa: F811
    dele = {k: caso.evento[k] for k in ("usuario_id", "documento_id")}
    assert certo("documento.pegar_a_vez", **dele, quem="morta", segundos=60)["minha"] is True
    assert certo("documento.pegar_a_vez", **dele, quem="outra", segundos=60)["minha"] is False
    banco.execute("UPDATE documento_do_processo SET vez_ate = '2026-01-01T00:00:00-03:00'")          # os 60 segundos passaram sem ninguém renovar
    assert caso.rodar()["situacao"] == "pronto"
    assert compras_banco.handler({"op": "documento.gravar_parte", **dele, "ordem": 1, "estado": "escrevendo", "vez": "morta"})["resultado"] == {"gravada": False, "parar": True}


def test_a_chave_recusada_para_sem_repetir_e_sem_mostrar_a_chave(caso, capsys):
    caso.mentira.sempre = lambda: "401"
    assert caso.rodar() == {"situacao": "sem_credito", "motivo": "a chave foi recusada"}
    assert len(caso.mentira.pedidos) == 1 and not caso.seguintes and CHAVE not in "".join(capsys.readouterr())
    assert certo("documento.pegar_a_vez", usuario_id=caso.evento["usuario_id"], documento_id=caso.evento["documento_id"], quem="outra")["minha"] is True       # a vez foi solta


def test_o_credito_acaba_no_meio_e_o_documento_continua_da_parte_em_que_parou_com_a_chave_nova(caso):
    mentira, normal = caso.mentira, caso.mentira.sempre

    def acaba_depois_da_primeira_parte():                # duas partes já foram escritas e lidas, e as outras ainda não
        if sum(p.startswith("AS FRASES") for p in mentira.pedidos) > 2:
            mentira.sem_credito.add(CHAVE)
        return normal()
    mentira.sempre = acaba_depois_da_primeira_parte
    assert caso.rodar() == {"situacao": "sem_credito", "motivo": "o crédito acabou"}
    antes = caso.prontas()
    assert antes and not caso.seguintes and certo("documento.ler", **caso.compra)["documento"]["estado"] == "escrevendo"
    assert caso.rodar()["situacao"] == "sem_credito" and caso.prontas() == antes            # a página chamou de novo, e nada se perdeu nem foi gravado
    parados = certo("documento.parados")
    assert [d["documento_id"] for d in parados] == [caso.evento["documento_id"]] and set(parados[0]) == {"usuario_id", "processo_id", "documento_id", "tipo"}
    mentira.chave = "a-chave-da-outra-conta"
    assert caso.rodar(evento={"op": "redator.escrever", **parados[0]})["situacao"] == "pronto"
    assert {o for o, i in antes.items() if caso.prontas()[o] != i} <= {1} and certo("documento.parados") == []        # só a parte 1 é gravada de novo: ela ganha o pé da lei no fim


def test_a_chave_nova_que_entra_no_meio_da_rodada_vale_na_hora(caso):
    caso.mentira.sem_credito.add(CHAVE)
    abrir, vezes = caso.mentira.cliente, []

    def cliente():
        vezes.append(1)
        caso.mentira.chave = "a-chave-da-outra-conta" if len(vezes) > 1 else CHAVE          # o comando da troca rodou depois que a rodada abriu
        return abrir()
    caso.mentira.cliente = cliente
    assert caso.rodar()["situacao"] == "pronto" and len(vezes) == 2


def test_nasce_desligada_com_alarme_e_sem_a_chave(monkeypatch):
    monkeypatch.setenv(na_nuvem.FUNCAO_BANCO, "banco")
    monkeypatch.delenv(na_nuvem.LIGADO, raising=False)
    assert na_nuvem.handler({"op": "redator.escrever"})["situacao"] == "desligado"
    tf = (Path(__file__).parent.parent / "carga_mapa" / "terraform" / "compras_redator.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "redator_ligado" \{.*?default\s+= false', tf, re.S) and "timeout       = 900" in tf
    assert "aws_sns_topic.alerta.arn" in tf and "aws_ssm_parameter" not in tf


def test_a_funcao_inteira_como_a_nuvem_chama_e_a_etapa_seguinte_sai_por_ela_mesma(caso, monkeypatch):
    """A entrada de verdade (handler), com o nome das outras funções e o da chave no ambiente. Só o caminho até a AWS e o endereço do modelo são de mentira."""
    pedidas = []

    def aws(funcao, corpo, ambiente=None, leitura_s=0, tipo="RequestResponse"):
        if funcao == "a-propria-funcao":
            pedidas.append((tipo, json.loads(corpo)))
            return b"", False
        assert funcao == "a-do-banco" and tipo == "RequestResponse"
        return json.dumps(compras_banco.handler(json.loads(corpo)), default=float).encode(), False

    class Contexto:
        def __init__(self, segundos):
            self.segundos = segundos

        def get_remaining_time_in_millis(self):
            return self.segundos * 1000
    monkeypatch.setattr(nuvem, "_invocar_leve", aws)
    monkeypatch.setattr(nuvem, "ler_parametro", lambda nome, decifrar=False: CHAVE if (nome, decifrar) == ("/o/nome/dela", True) else None)
    monkeypatch.setattr(nuvem, "cliente", lambda servico: SimpleNamespace(get_parameter=lambda Name, WithDecryption: {"Parameter": {"Value": CHAVE, "Version": 4}}))
    monkeypatch.setattr(modelo, "URL_API", f"http://127.0.0.1:{caso.mentira.servidor.server_port}")
    for nome, valor in {na_nuvem.LIGADO: "1", na_nuvem.FUNCAO_BANCO: "a-do-banco", na_nuvem.PARAMETRO_DA_CHAVE: "/o/nome/dela", "AWS_LAMBDA_FUNCTION_NAME": "a-propria-funcao"}.items():
        monkeypatch.setenv(nome, valor)
    assert na_nuvem.handler({"op": "redator.pronto"}, Contexto(900)) == {"ok": True, "op": "redator.pronto", "versao_da_chave": 4, "situacao": "pronto"}
    assert na_nuvem.handler(caso.evento, Contexto(100)) == {"ok": True, "op": "redator.escrever", "situacao": "continua", "etapa": 2}
    assert pedidas == [("Event", {**caso.evento, "etapa": 2})] and not caso.mentira.pedidos
    assert na_nuvem.handler(pedidas[0][1], Contexto(900))["situacao"] == "pronto"
    assert certo("documento.ler", **caso.compra)["documento"]["terminou_em"] and len(pedidas) == 1


def test_o_edital_e_a_minuta_saem_pela_mesma_funcao_ao_mesmo_tempo_com_o_custo_gravado(caso, quem):  # noqa: F811
    secretaria, central = quem["saude"], quem["central"]
    compra = abrir(secretaria)
    ate(secretaria, central, compra, "edital")
    eventos = [{"op": "redator.escrever", "usuario_id": central, "processo_id": compra, "tipo": t,
                "documento_id": certo("documento.comecar", usuario_id=central, processo_id=compra, tipo=t)["documento_id"]} for t in ("edital", "minuta_do_contrato")]
    with ThreadPoolExecutor(2) as juntos:
        assert [r["situacao"] for r in juntos.map(lambda e: caso.rodar(evento=e), eventos)] == ["pronto", "pronto"]
    for e in eventos:
        lido = certo("documento.ler", usuario_id=central, processo_id=compra, tipo=e["tipo"])
        assert lido["documento"]["estado"] == "pronto" and len(lido["partes"]) > 5 and all(p["texto"] or p["quadros"] for p in lido["partes"])


def test_a_rodada_que_tem_a_vez_nao_troca_a_parte_que_a_pessoa_corrigiu(caso):
    caso.rodar()
    dele, p = {k: caso.evento[k] for k in ("usuario_id", "documento_id")}, certo("documento.ler", **caso.compra)["partes"][2]
    certo("documento.corrigir_parte", **caso.compra, ordem=p["ordem"], texto="Texto da pessoa.", sobre=p["id"])
    certo("documento.pegar_a_vez", **dele, quem="viva", segundos=60)
    for estado in ("escrevendo", "pronta"):
        assert certo("documento.gravar_parte", **dele, ordem=p["ordem"], estado=estado, texto="Texto do sistema.", vez="viva") == {"gravada": False, "parar": False}
    assert certo("documento.ler", **caso.compra)["partes"][2]["texto"] == "Texto da pessoa."


QUAL_PERGUNTA = {"decidir": "FATOS DESTA COMPRA", "escrever": "Escreva só as partes abaixo", "conferir": "AS FRASES"}


@pytest.mark.parametrize("qual", QUAL_PERGUNTA)
def test_a_resposta_vazia_e_pedida_de_novo_na_mesma_rodada(caso, banco, monkeypatch, qual):  # noqa: F811
    certa, vistas, so_esta = resposta, [], {}

    def duas_vazias(pedido):
        if pedido.startswith(QUAL_PERGUNTA[qual]) and so_esta.setdefault("a", pedido) == pedido:          # uma pergunta só: com várias, o teto do dia chega antes
            vistas.append(pedido)
            if vistas.count(pedido) <= 2:
                return ""
        return certa(pedido)
    monkeypatch.setitem(globals(), "resposta", duas_vazias)
    assert caso.rodar()["situacao"] == "pronto" and caso.seguintes == [] and vistas
    falhas = [l["erro"] for l in banco.execute("SELECT erro FROM chamada_de_ia WHERE estado = 'falhou' AND custo_usd > 0").fetchall()]
    assert falhas == ["resposta vazia"] * (2 * len(set(vistas)))          # a vazia custou, e a tela Custo de IA a mostra como falha


@pytest.mark.parametrize("qual", QUAL_PERGUNTA)
def test_tres_vazias_seguidas_passam_para_a_etapa_seguinte_e_nunca_valem_como_conferido(caso, banco, monkeypatch, qual):  # noqa: F811
    certa, vistas, so_esta = resposta, [], {}

    def sempre_vazia(pedido):
        if pedido.startswith(QUAL_PERGUNTA[qual]) and so_esta.setdefault("a", pedido) == pedido:          # uma pergunta só: com várias, o teto do dia chega antes
            vistas.append(pedido)
            return ""
        return certa(pedido)
    monkeypatch.setitem(globals(), "resposta", sempre_vazia)
    with pytest.raises(na_nuvem.DocumentoParou, match="3 respostas vazias"):
        caso.rodar()
    assert [e["etapa"] for e in caso.seguintes] == [2] and max(vistas.count(p) for p in vistas) == 3
    if qual == "conferir":                 # o texto do modelo que ninguém conferiu não aparece como pronto. As partes que o programa monta não passam pela conferência
        assert [p for p in certo("documento.ler", **caso.compra)["partes"] if p["estado"] != "pronta"]
    # a segunda etapa chega ao teto do dia: 6 chamadas perdidas, e nenhuma etapa nova sai
    assert caso.rodar(evento=caso.seguintes[0]) == {"situacao": "teto_do_dia", "etapa": 2} and [e["etapa"] for e in caso.seguintes] == [2] and len(vistas) == 6
    monkeypatch.setitem(globals(), "resposta", certa)
    antes = len(caso.mentira.pedidos)
    banco.execute("UPDATE documento_do_processo SET chamado_em = '2026-01-01T00:00:00-03:00'")          # a página aberta pergunta de novo, muito tempo depois
    assert certo("documento.retomar", **caso.compra)["chamar"] is False and caso.rodar()["situacao"] == "teto_do_dia" and len(caso.mentira.pedidos) == antes
    lido = certo("documento.ler", **caso.compra)
    pagina = tela_do_documento._andamento(lido["documento"], lido["partes"], "", {}, lido["compra"], "estudo_tecnico", "compra", False)
    assert lido["documento"]["falhas_que_restam"] == 0 and "<strong data-teto>A escrita continua amanhã." in pagina and "<strong data-sem-teto hidden>" in pagina
    assert not re.search(r"tente|de novo|recarregue|fila", tela_do_documento.NO_TETO)
    # no dia seguinte a conta recomeça, e o documento continua da parte em que parou
    banco.execute("UPDATE chamada_de_ia SET inicio = replace(inicio, substr(inicio, 1, 10), '2026-01-01'), fim = replace(fim, substr(fim, 1, 10), '2026-01-01')")
    assert caso.rodar()["situacao"] == "pronto"


def test_escrever_de_novo_nao_zera_o_teto_do_dia(caso, banco):  # noqa: F811
    """O teto é do documento no dia, com todas as versões: a versão nova não ganha outras 6 chamadas perdidas."""
    assert caso.rodar()["situacao"] == "pronto"
    perdidas = "UPDATE chamada_de_ia SET estado = 'falhou', erro = 'resposta vazia' WHERE id IN (SELECT id FROM chamada_de_ia WHERE custo_usd > 0 AND estado <> 'falhou' ORDER BY id LIMIT %s)"
    banco.execute(perdidas, (4,))
    nova = certo("documento.comecar", **caso.compra, de_novo=True)
    assert (nova["versao"], nova["chamar"]) == (2, True) and certo("documento.ler", **caso.compra)["documento"]["falhas_que_restam"] == 2, "as 4 da versão de antes contam"
    banco.execute(perdidas, (2,))
    evento, antes = {**caso.evento, "documento_id": nova["documento_id"]}, len(caso.mentira.pedidos)
    assert caso.rodar(evento=evento)["situacao"] == "teto_do_dia" and len(caso.mentira.pedidos) == antes and certo("documento.ler", **caso.compra)["documento"]["falhas_que_restam"] == 0
    banco.execute("UPDATE documento_do_processo SET chamado_em = '2026-01-01T00:00:00-03:00'")          # a página aberta pergunta de novo, muito tempo depois
    assert certo("documento.retomar", **caso.compra)["chamar"] is False
    banco.execute("UPDATE chamada_de_ia SET inicio = replace(inicio, substr(inicio, 1, 10), '2026-01-01'), fim = replace(fim, substr(fim, 1, 10), '2026-01-01')")
    assert caso.rodar(evento=evento)["situacao"] == "pronto", "no dia seguinte a conta recomeça"


def test_a_virada_do_ano_nao_muda_a_cota_do_que_ja_esta_escrito(monkeypatch):
    """O limite da cota de microempresa muda em 01/01/2027. Manda o dia em que começou o documento mais novo, no horário do Brasil, e não o relógio da nuvem."""
    monkeypatch.setattr(na_nuvem.edital, "natureza", lambda compra: na_nuvem.regras_do_edital.BENS)
    monkeypatch.setattr(na_nuvem.edital, "itens_com_valor", lambda compra: [{"numero": "1", "quantidade": 10, "total": 100_000.0}])
    monkeypatch.setattr(na_nuvem.redator, "regras_da_compra", lambda compra: {})

    def cota(**comecos):
        return na_nuvem._regras_de_hoje({"documentos": {tipo: {"comecou_em": f"{dia}T22:30:00-03:00"} for tipo, dia in comecos.items()}})["participacao"]["valor"]
    assert cota(estudo_tecnico="2026-12-29") == "cota"                                                         # às 22:30 do dia 29 o relógio da nuvem já diz dia 30
    assert cota(estudo_tecnico="2026-12-30") == cota(estudo_tecnico="2027-01-04") == "exclusivo"               # 31/12 não é dia útil em Contagem: quem começa no dia 30 publica em 04/01/2027
    assert cota(estudo_tecnico="2026-12-29", termo_de_referencia="2027-01-04") == "exclusivo"                  # o termo novo segue a data dele, e o estudo reaberto depois não volta a regra
    assert cota(estudo_tecnico="2026-12-29", edital="2027-01-04") == "cota"                                    # o edital confere o limite por conta própria


def test_a_conferencia_da_chave_pede_o_mesmo_pais_e_grava_os_dez_por_cento(caso, banco, monkeypatch):  # noqa: F811
    pedidos, uso = [], SimpleNamespace(input_tokens=90_000, output_tokens=1000, cache_creation_input_tokens=0, cache_read_input_tokens=0, cache_creation=None)
    monkeypatch.setattr(na_nuvem, "_cliente", lambda chave: SimpleNamespace(messages=SimpleNamespace(create=lambda **k: pedidos.append(k) or SimpleNamespace(usage=uso))))
    monkeypatch.setattr(nuvem, "cliente", lambda servico: SimpleNamespace(get_parameter=lambda Name, WithDecryption: {"Parameter": {"Value": CHAVE, "Version": 4}}))
    monkeypatch.setenv(na_nuvem.LIGADO, "1")
    monkeypatch.setenv(na_nuvem.PARAMETRO_DA_CHAVE, "/o/nome/dela")
    assert na_nuvem._pronto(na_nuvem.Banco("banco", invocar=caso.invocar), True)["situacao"] == "pronto"
    assert {(k["model"], k["inference_geo"]) for k in pedidos} == {("claude-opus-5-5", "us"), ("claude-haiku-5-5", "us")}
    gravado = {l["modelo"]: float(l["custo_usd"]) for l in banco.execute("SELECT modelo, custo_usd FROM chamada_de_ia WHERE tarefa = 'conferencia_da_chave'").fetchall()}
    assert gravado == {nome: pytest.approx(modelo.custo_usd(nome, modelo.Uso(entrada=90_000, saida=1000)) * 1.1) for nome in ("claude-opus-5-5", "claude-haiku-5-5")}


def test_o_documento_enviado_ou_aprovado_nao_recebe_mais_nada_da_rodada(caso, quem):  # noqa: F811
    caso.rodar()
    dele, etapa = {k: caso.evento[k] for k in ("usuario_id", "documento_id")}, etapas_da_compra.ETAPA_DO_DOCUMENTO["estudo_tecnico"]
    relatorio, compra = {"ordem": 1, "estado": "pronta", "vez": "viva", "exigencias": [{"id": "x", "texto": "t", "fonte": "f"}]}, caso.evento["processo_id"]
    certo("documento.pegar_a_vez", **dele, quem="viva", segundos=60)
    assert certo("documento.gravar_parte", **dele, **relatorio) == {"gravada": True, "parar": False}
    for pessoa, acao, por in ((quem["saude"], "enviou", "secretaria"), (quem["central"], "aprovou", "compras")):
        assert "recusado" not in certo("compra.andar", usuario_id=pessoa, processo_id=compra, etapa=etapa, acao=acao, por=por)
        antes = certo("documento.ler", **caso.compra)["partes"]
        for estado in ("escrevendo", "pronta"):
            assert certo("documento.gravar_parte", **dele, **{**relatorio, "estado": estado, "texto": "Atrasado."}) == {"gravada": False, "parar": False}
        assert certo("documento.ler", **caso.compra)["partes"] == antes
    certo("documento.soltar_a_vez", **dele, quem="viva")
    feitas = len(caso.mentira.pedidos)                 # o pedido atrasado, com o documento já aprovado, termina sem erro e sem trocar o texto
    caso.rodar()
    assert certo("documento.ler", **caso.compra)["partes"] == antes and not [p for p in caso.mentira.pedidos[feitas:] if p.startswith(("FATOS DESTA COMPRA", "Escreva só as partes abaixo"))]


def test_a_recusa_do_banco_para_a_rodada_na_primeira(caso, monkeypatch):
    certo_do_banco, recusadas = caso.invocar, []

    def recusa(funcao, pedido):
        if pedido["op"] == "documento.gravar_parte" and pedido["ordem"] == 2 and pedido["estado"] == "pronta":
            recusadas.append(pedido)
            return {"ok": True, "resultado": {"recusado": "a parte pronta precisa do texto ou de um quadro"}}
        return certo_do_banco(funcao, pedido)
    monkeypatch.setattr(caso, "invocar", recusa)
    with pytest.raises(na_nuvem.DocumentoParou, match="o banco recusou: a parte pronta precisa"):
        caso.rodar()
    assert len(recusadas) == 1 and caso.mentira.decisoes() == 1 and caso.seguintes == []


def test_na_terceira_chamada_sem_parte_nova_sai_um_aviso_so(monkeypatch):
    enviados, marcas = [], set()

    def marca(logGroupName, logStreamName):
        if logStreamName in marcas:
            raise RuntimeError("ResourceAlreadyExistsException")
        marcas.add(logStreamName)
    aws = {"logs": SimpleNamespace(create_log_stream=marca), "sns": SimpleNamespace(publish=lambda **k: enviados.append(k))}
    monkeypatch.setattr(nuvem, "cliente", lambda servico: aws[servico])
    monkeypatch.setattr(na_nuvem, "_rodada", lambda *_: {"situacao": "pronto"})
    monkeypatch.setattr(na_nuvem.gasto_da_chave, "conferir", lambda *_: None)
    for nome, valor in {na_nuvem.LIGADO: "1", na_nuvem.FUNCAO_BANCO: "b", na_nuvem.PARAMETRO_DA_CHAVE: "/p", na_nuvem.TOPICO_DO_ALERTA: "t", na_nuvem.gasto_da_chave.VARIAVEL_DO_GRUPO: "g"}.items():
        monkeypatch.setenv(nome, valor)
    for voltas in (None, 1, 2, 3, 4, 5):
        evento = {"op": "redator.escrever", "usuario_id": 1, "processo_id": 7, "documento_id": 9, "tipo": "estudo_tecnico", **({"voltas": voltas} if voltas else {})}
        assert na_nuvem.handler(evento)["situacao"] == "pronto" and len(enviados) == (1 if (voltas or 0) >= 3 else 0)
    assert enviados[0]["Subject"].isascii() and len(enviados[0]["Subject"]) < 100 and "documento 9 da compra 7" in enviados[0]["Message"]


def test_o_banco_de_mentira_entra_com_o_usuario_do_ar_e_nao_com_o_dono(caso):
    """Se esta conexão voltar a ser a do dono, a falta de permissão só aparece no ar."""
    assert caso.rodar()["situacao"] == "pronto"
    with contextlib.closing(db.conectar_restrito("compras", _com_a_conta(caso.copias.url, caso.copias.papel, caso.copias.SENHA_DO_AR))) as con:
        r = con.execute("SELECT session_user AS quem, (SELECT rolsuper FROM pg_roles WHERE rolname = session_user) AS manda_em_tudo, "
                        "(SELECT count(*) FROM pg_tables WHERE schemaname = current_schema() AND tableowner = session_user) AS e_dono_de").fetchone()
    assert (r["quem"], r["manda_em_tudo"], r["e_dono_de"]) == (caso.copias.papel, False, 0)


def test_oito_partes_ao_mesmo_tempo_perdem_no_maximo_seis_e_as_boas_nao_contam():
    """As que estão a caminho esperam um lugar: 8 vazias juntas viram 6 no máximo, e 8 boas passam todas."""
    for texto, passam, perdidas in (("", 0, 6), ("texto", 8, 0)):
        escritor, juntas, no_ar = na_nuvem.EscritorDaChavePaga(lambda: None, None, lambda: 900.0), [], []

        def chamada(cliente, sistema, entrada, tarefa, escritor=escritor, texto=texto, juntas=juntas, no_ar=no_ar):
            no_ar.append(1)
            juntas.append(len(no_ar))
            time.sleep(0.02)
            no_ar.pop()
            if not texto:
                with escritor.vaga:
                    escritor.restam -= 1
            return na_nuvem.redator.Resposta(texto, None, 0.0)
        escritor._uma_chamada = chamada
        with ThreadPoolExecutor(8) as fios:
            erros = [f.exception() for f in [fios.submit(escritor.escrever, "s", str(n), tarefa="redacao_escreve") for n in range(8)]]
        assert sum(e is None for e in erros) == passam and 6 - escritor.restam == perdidas and max(juntas) <= 6
        assert all(isinstance(e, (na_nuvem.TetoDoDia, na_nuvem.RespostaVazia)) for e in erros if e)
