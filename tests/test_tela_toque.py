"""O toque do agendador (carga_mapa/terraform/compras_toque.tf) mantém as duas funções acordadas sem tocar no banco nem no login. O que segura a cópia
(contato/toque.py, mandado por contato/copias_do_sentido.py) também a deixa pronta. O do banco, com o Postgres, está em tests/test_conexao_da_funcao.py."""
import subprocess
import sys
import time
from pathlib import Path

import pytest

from contato import entrega_do_edital_de_fora as de_fora
from contato import juiz_da_base_de_leitura as juiz
from contato import nuvem, tela_do_piloto as tela, toque
from contato.lambdas import banco as captacao
from contato.lambdas import compras_banco as banco

TF = Path(__file__).resolve().parent.parent / "carga_mapa" / "terraform"


def test_toque_da_tela_responde_sem_configuracao_sem_repasse_e_sem_banco(monkeypatch):
    for nome in ("REPASSE_BRING", "COMPRAS_BANCO_FUNCAO"):
        monkeypatch.delenv(nome, raising=False)

    def proibido(*a, **k):
        pytest.fail("o toque chamou a nuvem")

    monkeypatch.setattr(nuvem, "invocar", proibido)
    resposta = tela.handler({"toque": "compras"})
    assert resposta == {"toque": "ok"}
    assert "Set-Cookie" not in str(resposta) and "cookies" not in resposta


@pytest.mark.parametrize("evento", [
    {"toque": "compras", "rawPath": "/x"},
    {"toque": "compras", "requestContext": {}},
    {"toque": "outro"},
    {"body": '{"toque": "compras"}'},
    "toque",
    None,
])
def test_evento_forjado_nao_e_toque_da_tela(evento):
    assert toque.e_toque(evento, tela.TOQUE) is False


def test_toque_do_banco_nao_abre_o_banco(monkeypatch):
    def proibido(*a, **k):
        pytest.fail("o toque abriu o banco")

    monkeypatch.setattr(banco, "_abrir", proibido)
    resposta = banco.handler({"op": "toque"})
    assert resposta == banco.ok("toque", None)


@pytest.mark.parametrize("evento", [{"op": "toque", "x": 1}, {"op": "outra"}, {}, None, "toque"])
def test_evento_forjado_nao_e_toque_do_banco(evento):
    assert toque.e_toque(evento, banco.TOQUE) is False


@pytest.mark.parametrize("segura", [100, 0, -1, 2001, "100", None])
def test_o_toque_segura_a_copia_so_pelo_tempo_combinado(segura):
    inicio = time.monotonic()
    r = toque.segurar({"toque": "x", "segura_ms": segura}, lambda: {"a": 1})
    assert (time.monotonic() - inicio >= 0.1) == (segura == 100) and r["copia"] == toque.COPIA and r["a"] == 1 and r["toque"] == "ok"


def test_a_copia_ocupada_se_aprontando_nao_espera_mais_nada():
    inicio = time.monotonic()
    r = toque.segurar({"segura_ms": 100}, lambda: time.sleep(0.12) or {})
    assert time.monotonic() - inicio < 0.2 and r["ms_para_aprontar"] >= 120


def test_o_toque_que_segura_deixa_a_pagina_pronta(monkeypatch):
    """A chave do modelo é lida uma vez, e a página das compras parecidas e a dos fornecedores já estão importadas. Nada de banco nem de sessão."""
    lidas = []
    monkeypatch.setattr(juiz, "_chave", {})
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/contato/teste/chave")
    monkeypatch.setattr(nuvem, "ler_parametro", lambda nome, decifrar=False: lidas.append(nome) or "chave-de-teste")
    monkeypatch.setattr(nuvem, "invocar", lambda *a, **k: pytest.fail("o toque chamou a nuvem"))
    respostas = [tela.handler({"toque": "compras", "segura_ms": 1}) for _ in range(2)]
    assert lidas == ["/contato/teste/chave"] and {r["copia"] for r in respostas} == {toque.COPIA} and "chave-de-teste" not in str(respostas)
    novo = subprocess.run([sys.executable, "-c", "import sys; from contato import tela_do_piloto as t; t.handler({'toque': 'compras', 'segura_ms': 1}); "
                           "print(all(m in sys.modules for m in ('contato.tela_compras_parecidas', 'contato.fornecedores_na_tela', 'contato.vetor_de_sentido')))"],
                          capture_output=True, text=True, cwd=TF.parent.parent, check=True)
    assert novo.stdout.strip() == "True"


def test_a_chave_que_nao_foi_lida_nao_derruba_o_toque(monkeypatch, capsys):
    monkeypatch.setattr(juiz, "_chave", {})
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/contato/teste/chave")

    def cai(nome, decifrar=False):
        raise nuvem.NuvemErro("parametro nao lido")
    monkeypatch.setattr(nuvem, "ler_parametro", cai)
    r = tela.handler({"toque": "compras", "segura_ms": 1})
    assert r["copia"] == toque.COPIA and r["sem_chave"] is True and "parametro nao lido" in capsys.readouterr().err


def test_o_toque_dos_outros_orgaos_abre_o_indice_e_diz_o_nome_da_copia(monkeypatch):
    abertos = []
    monkeypatch.setattr(de_fora, "PROCURA_PADRAO", de_fora.procura_no_arquivo)
    monkeypatch.setattr(de_fora, "_indice_do_arquivo", lambda: abertos.append(1))
    r = de_fora.handler({"toque": "edital_de_fora", "segura_ms": 1})
    assert abertos == [1] and r["toque"] == "ok" and r["copia"] == toque.COPIA

    def cai():
        raise OSError("fora")
    monkeypatch.setattr(de_fora, "_indice_do_arquivo", cai)
    r = de_fora.handler({"toque": "edital_de_fora", "segura_ms": 1})
    assert r["toque"] == "sem indice" and r["copia"] == toque.COPIA            # a cópia existe, e o pedido de verdade diz o motivo


class _Conexao:
    closed = broken = False

    def close(self):
        self.closed = True


@pytest.mark.parametrize("parada_s, fica", [(10, True), (captacao.CONEXAO_PARADA_S + 1, False)])
def test_o_toque_da_captacao_nao_abre_conexao_e_devolve_a_que_esta_parada(monkeypatch, parada_s, fica):
    """O usuário do banco da captação tem teto de 10 conexões, e os leitores e as cargas dividem com a tela."""
    monkeypatch.setattr(captacao.db, "conectar_restrito", lambda *a: pytest.fail("o toque abriu o banco da captação"))
    monkeypatch.setattr(captacao, "_conexao", None)
    assert captacao.handler({"op": "toque", "segura_ms": 1})["resultado"]["copia"] == toque.COPIA and captacao._conexao is None
    aberta = _Conexao()
    monkeypatch.setattr(captacao, "_conexao", aberta)
    monkeypatch.setattr(captacao, "_usada_em", time.time() - parada_s)
    r = captacao.handler({"op": "toque", "segura_ms": 1})
    assert r["ok"] is True and aberta.closed is not fica and (captacao._conexao is aberta) is fica


def test_a_operacao_da_captacao_conta_como_uso_da_conexao(monkeypatch):
    aberta = _Conexao()
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.setattr(captacao, "_conexao", aberta)
    monkeypatch.setattr(captacao, "_usada_em", 0.0)
    monkeypatch.setattr(captacao, "executar", lambda con, op, argumentos: con is aberta)
    assert captacao.handler({"op": "ping"}) == {"ok": True, "op": "ping", "resultado": True}
    captacao.handler({"op": "toque", "segura_ms": 1})
    assert captacao._conexao is aberta and not aberta.closed


@pytest.mark.parametrize("evento", [{"op": "toque", "x": 1}, {"op": "outra"}, None])
def test_evento_forjado_nao_e_toque_da_captacao(evento, monkeypatch):
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    assert captacao.handler(evento)["ok"] is False


def test_terraform_do_toque_e_da_memoria():
    import re

    toque = (TF / "compras_toque.tf").read_text()
    assert "rate(5 minutes)" in toque
    assert '"compras"' in toque and '"toque"' in toque
    tela_tf = (TF / "compras_tela.tf").read_text()
    funcoes = (TF / "compras_funcoes.tf").read_text()
    assert "reserved_concurrent_executions" not in tela_tf + toque and funcoes.count("reserved_concurrent_executions = 15") == 1   # só a função do banco, desde 27/12/2026
    assert re.search(r"memory_size\s*=\s*1024", tela_tf)
    assert len(re.findall(r"memory_size\s*=\s*1769", funcoes)) == 1            # a função do banco, com um processador inteiro
