"""O toque do agendador (carga_mapa/terraform/compras_toque.tf) mantém as duas funções acordadas sem tocar no banco nem no login."""
from pathlib import Path

import pytest

from contato import nuvem, tela_do_piloto as tela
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
    assert tela.e_toque(evento) is False


def test_toque_do_banco_nao_abre_o_banco(monkeypatch):
    def proibido(*a, **k):
        pytest.fail("o toque abriu o banco")

    monkeypatch.setattr(banco, "_abrir", proibido)
    resposta = banco.handler({"op": "toque"})
    assert resposta == banco.ok("toque", None)


@pytest.mark.parametrize("evento", [{"op": "toque", "x": 1}, {"op": "outra"}, {}, None, "toque"])
def test_evento_forjado_nao_e_toque_do_banco(evento):
    assert banco.e_toque(evento) is False


def test_terraform_do_toque_e_da_memoria():
    import re

    toque = (TF / "compras_toque.tf").read_text()
    assert "rate(5 minutes)" in toque
    assert '"compras"' in toque and '"toque"' in toque
    tela_tf = (TF / "compras_tela.tf").read_text()
    funcoes = (TF / "compras_funcoes.tf").read_text()
    assert "reserved_concurrent_executions" not in tela_tf + funcoes + toque
    assert re.search(r"memory_size\s*=\s*1024", tela_tf)
    assert len(re.findall(r"memory_size\s*=\s*1024", funcoes)) == 1
