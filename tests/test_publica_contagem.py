"""Uma contagem das tabelas por vez no scripts/publica.py (23/12/2026).

Naquele dia a contagem passou de 60 s. O comando aws desistia e chamava de novo sozinho, a função continuava na nuvem por até
900 s, e dez contagens ao mesmo tempo esgotaram o crédito de leitura do disco do banco. Aqui a função que demora é de mentira, e um
dos testes usa o comando aws de verdade contra um servidor local lento, com chave inventada. Nenhum teste chama a nuvem."""
import http.server
import json
import os
import re
import shutil
import threading
import time

import pytest

from tests.test_publica import (  # noqa: F401
    ANTES,
    DEPOIS,
    HORA0,
    RAIZ,
    Mundo,
    Resposta,
    _vez_da_contagem_do_teste,
    publica,
)


def linhas(*execucoes):
    """O registro da função: (nome, começou há tantos segundos, duração em segundos ou None para a que ainda roda)."""
    saida = []
    for nome, ha, duracao in execucoes:
        saida.append([int((HORA0 - ha) * 1000), f"START RequestId: {nome} Version: $LATEST\n"])
        if duracao is not None:
            saida.append([int((HORA0 - ha + duracao) * 1000), f"REPORT RequestId: {nome}\tDuration: {duracao * 1000:.2f} ms\t"])
    return saida


class FuncaoLenta(Mundo):
    """O mundo dos testes da publicação com a contagem que leva `leva_s` segundos, ou que bate o limite da função."""

    def __init__(self, leva_s=163, estoura=False, **kw):
        super().__init__(**kw)
        self.leva_s, self.estoura = leva_s, estoura

    def __call__(self, args):
        r = super().__call__(args)
        if [str(a) for a in args[:3]] == ["aws", "lambda", "invoke"]:
            limite = int(args[args.index("--cli-read-timeout") + 1])
            assert limite > self.leva_s, "o comando desistiria antes de a função responder"
            self.relogio += self.leva_s
            if self.estoura:
                return Resposta(json.dumps({"errorMessage": "2026-12-23T12:26:59Z x Task timed out after 900.00 seconds"})
                                + json.dumps({"StatusCode": 200, "FunctionError": "Unhandled"}))
        return r


def test_contagem_de_163_s_sai_numa_chamada_so_antes_e_outra_depois():
    mundo = FuncaoLenta(arquivos=["docs/x.md"])
    assert mundo.roda_o_programa() == publica.CERTO
    assert len(mundo.chamou("aws", "lambda", "invoke")) == 2
    assert "tinha 70230 linhas antes e tem 76081 depois" in mundo.texto


def test_contagem_que_bate_o_limite_para_a_publicacao_sem_repetir_e_sem_merge():
    mundo = FuncaoLenta(leva_s=900, estoura=True)
    assert mundo.roda_o_programa() == publica.FALHOU
    assert len(mundo.chamou("aws", "lambda", "invoke")) == 1 and mundo.chamou("gh", "pr", "merge") == []
    assert "não terminou no limite de 900 s" in mundo.texto and "não chamou outra" in mundo.texto


def test_espera_a_contagem_de_outra_publicacao_terminar_antes_de_chamar():
    andando, terminou = linhas(("outra", 40, None)), linhas(("outra", 40, 65))
    mundo = Mundo(arquivos=["docs/x.md"], contagens=[andando, andando, terminou])
    assert mundo.roda_o_programa() == publica.CERTO
    registro = [i for i, c in enumerate(mundo.chamadas) if publica.GRUPO_DA_MIGRACAO in c]
    primeira = next(i for i, c in enumerate(mundo.chamadas) if c[:3] == ["aws", "lambda", "invoke"])
    assert sum(i < primeira for i in registro) == 3
    assert mundo.texto.count("já está rodando para outra publicação") == 1


def test_funcao_que_nunca_desocupa_para_sem_chamar_nenhuma():
    mundo = Mundo(contagens=[linhas(("presa", 10, None))])
    assert mundo.roda_o_programa() == publica.FALHOU
    assert mundo.chamou("aws", "lambda", "invoke") == [] and mundo.chamou("gh", "pr", "merge") == []
    assert publica.TETO_DA_VEZ_S <= mundo.relogio < publica.TETO_DA_VEZ_S + 60
    assert "Nenhuma contagem foi chamada" in mundo.texto


@pytest.mark.parametrize("resposta", [Resposta("", 255, "AccessDenied"), Resposta("isto não é JSON")])
def test_registro_que_nao_se_le_para_sem_chamar(resposta):
    def roda(args):
        assert args[:3] != ["aws", "lambda", "invoke"]
        return resposta

    with pytest.raises(publica.Falha, match="Nenhuma contagem foi chamada"):
        publica.le_estado("p", "r", roda, dorme=lambda s: None, relogio=lambda: HORA0, escreve=lambda s: None)


def test_a_chamada_cortada_ha_pouco_conta_como_em_curso_ate_o_registro_mostrar():
    mundo = Mundo(arquivos=["docs/x.md"])
    publica.VEZ_DA_CONTAGEM.parent.mkdir(parents=True)
    publica.VEZ_DA_CONTAGEM.write_text(str(HORA0 - 2))   # um publica.py encerrado no Mac 2 s depois de chamar a função
    assert mundo.roda_o_programa() == publica.CERTO
    assert "já está rodando para outra publicação" in mundo.texto and mundo.relogio >= 58
    assert publica.VEZ_DA_CONTAGEM.read_text() == ""


def test_dois_programas_ao_mesmo_tempo_fazem_uma_contagem_por_vez():
    dentro, maior, trava = [0], [0], threading.Lock()

    def roda(args):
        if args[:2] == ["aws", "logs"]:
            return Resposta("[]")
        with trava:
            dentro[0] += 1
            maior[0] = max(maior[0], dentro[0])
        time.sleep(0.2)
        with trava:
            dentro[0] -= 1
        return Resposta(json.dumps({"ok": True, "resultado": ANTES}))

    lidos = []
    fios = [threading.Thread(target=lambda: lidos.append(publica.le_estado(
        "p", "r", roda, dorme=lambda s: time.sleep(0.02), escreve=lambda s: None))) for _ in range(4)]
    for f in fios:
        f.start()
    for f in fios:
        f.join()
    assert maior == [1] and len(lidos) == 4


def test_o_limite_da_contagem_e_o_timeout_da_funcao_no_terraform():
    texto = (RAIZ / "carga_mapa" / "terraform" / "migracao.tf").read_text(encoding="utf-8")
    assert [int(x) for x in re.findall(r"^\s*timeout\s*=\s*(\d+)", texto, re.MULTILINE)] == [publica.LIMITE_DA_CONTAGEM_S]


@pytest.mark.skipif(shutil.which("aws") is None, reason="o comando aws não está nesta máquina")
def test_o_comando_aws_de_verdade_chama_a_funcao_lenta_uma_vez_so(tmp_path, monkeypatch):
    recebidas, solta = [], threading.Event()

    class Lenta(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            recebidas.append(self.path)
            solta.wait(20)

        def log_message(self, *a):
            pass

    servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Lenta)
    servidor.daemon_threads = True
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    config = tmp_path / "config"
    config.write_text("[profile inventado]\naws_access_key_id = inventada\naws_secret_access_key = inventada\n")
    for nome in [n for n in os.environ if n.startswith("AWS_")]:
        monkeypatch.delenv(nome)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(config))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "nenhuma"))
    monkeypatch.setenv("AWS_ENDPOINT_URL", f"http://127.0.0.1:{servidor.server_port}")
    monkeypatch.setattr(publica, "LIMITE_DA_CONTAGEM_S", 1)
    monkeypatch.setattr(publica, "FOLGA_DA_CONTAGEM_S", 0)

    def roda(args):
        return Resposta("[]") if args[1] == "logs" else publica.roda_de_verdade(args)

    try:
        with pytest.raises(publica.Falha, match="não terminou no limite"):
            publica.le_estado("inventado", "us-east-1", roda, dorme=lambda s: None, escreve=lambda s: None)
        assert len(recebidas) == 1 and "carga-mapa-migracao" in recebidas[0]
    finally:
        solta.set()
        servidor.shutdown()
