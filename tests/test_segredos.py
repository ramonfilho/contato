"""Segredos e CI (roadmap 1.6): o valor vem do ambiente ou do Keychain e nunca aparece na saída, e o padrão
de segredo da CI pega chave da Anthropic, senha em texto claro e CPF, sem bater em nenhum arquivo
versionado. As cadeias suspeitas deste arquivo nascem por concatenação, para que a própria CI não as
encontre aqui."""
import re
import subprocess
from pathlib import Path

import pytest

from contato import config, segredos

RAIZ = Path(__file__).resolve().parent.parent
CI = RAIZ / ".github" / "workflows" / "ci.yml"


class _Saida:
    def __init__(self, codigo, texto):
        self.returncode = codigo
        self.stdout = texto
        self.stderr = ""


def test_keychain_devolve_o_valor_quando_o_item_existe(monkeypatch):
    chamadas = []

    def security(comando, **kwargs):
        chamadas.append(comando)
        return _Saida(0, "valor-guardado\n")

    monkeypatch.setattr(segredos.subprocess, "run", security)
    assert segredos.keychain("venda", "anthropic") == "valor-guardado"
    assert chamadas[0][:2] == ["security", "find-generic-password"]
    assert "venda.anthropic" in chamadas[0]
    assert "-w" in chamadas[0]


def test_keychain_sem_item_ou_fora_do_mac_devolve_none(monkeypatch):
    monkeypatch.setattr(segredos.subprocess, "run", lambda *a, **k: _Saida(44, ""))
    assert segredos.keychain("venda", "anthropic") is None

    def sem_security(*a, **k):
        raise FileNotFoundError("security")

    monkeypatch.setattr(segredos.subprocess, "run", sem_security)
    assert segredos.keychain("venda", "anthropic") is None


def test_ambiente_vem_antes_do_keychain(monkeypatch):
    monkeypatch.setenv("CONTATO_TESTE_X", "do-ambiente")
    assert segredos.origem("venda", "CONTATO_TESTE_X", "x", leitor_keychain=lambda i, n: "do-keychain") == (
        "ambiente",
        "do-ambiente",
    )
    monkeypatch.delenv("CONTATO_TESTE_X")
    assert segredos.origem("venda", "CONTATO_TESTE_X", "x", leitor_keychain=lambda i, n: "do-keychain") == (
        "keychain",
        "do-keychain",
    )
    assert segredos.origem("venda", "CONTATO_TESTE_X", "x", leitor_keychain=lambda i, n: None) is None


def test_segredo_ausente_diz_como_gravar_sem_valor(monkeypatch):
    monkeypatch.delenv("CONTATO_TESTE_X", raising=False)
    with pytest.raises(segredos.SegredoAusente) as erro:
        segredos.ler("venda", "CONTATO_TESTE_X", "x", leitor_keychain=lambda i, n: None)
    texto = str(erro.value)
    assert "CONTATO_TESTE_X" in texto
    assert segredos.comando_gravar("venda", "x") in texto
    assert segredos.comando_gravar("venda", "x").endswith("-a venda.x -w")


def test_config_segredo_passa_pelo_modulo(monkeypatch):
    cfg = config.carregar("partido")
    monkeypatch.delenv(cfg.dados["segredos"]["imap"], raising=False)
    monkeypatch.setattr(config, "_keychain", lambda instancia, nome: f"{instancia}-{nome}-do-keychain")
    assert config.segredo(cfg, "imap") == "partido-imap-do-keychain"


def test_conferir_diz_a_origem_e_nunca_o_valor(monkeypatch, capsys):
    cfg = config.carregar("venda")
    declarados = cfg.dados["segredos"]
    for variavel in declarados.values():
        monkeypatch.delenv(variavel, raising=False)
    monkeypatch.setenv(declarados["anthropic"], "valor-secreto-anthropic")
    monkeypatch.setattr(segredos, "keychain", lambda i, n: "valor-secreto-keychain" if n == "imap" else None)
    resultado = segredos.conferir("venda", declarados)
    assert resultado["anthropic"] == "ambiente"
    assert resultado["imap"] == "keychain"
    assert resultado["gmail_app"] is None
    assert segredos.main(["conferir", "venda"]) == 1
    saida = capsys.readouterr().out
    assert "valor-secreto" not in saida
    assert "anthropic: ambiente" in saida
    assert "gmail_app: AUSENTE" in saida
    for variavel in declarados.values():
        monkeypatch.setenv(variavel, "x")
    assert segredos.main(["conferir", "venda"]) == 0
    assert "5 presentes, 0 ausentes" in capsys.readouterr().out  # banco_url entrou em 05/11/2026


def test_linha_de_comando_recusa_uso_errado(capsys):
    assert segredos.main(["conferir"]) == 2
    assert segredos.main(["apagar", "venda"]) == 2
    assert segredos.main(["conferir", "outra"]) == 2
    assert "uso:" in capsys.readouterr().err


# O passo de segredo da CI (.github/workflows/ci.yml)


def _padrao_da_ci() -> re.Pattern:
    texto = CI.read_text(encoding="utf-8")
    casou = re.search(r"padrao='([^']+)'", texto)
    assert casou, "ci.yml sem a linha padrao='...'"
    return re.compile(casou.group(1))


def test_padrao_da_ci_pega_chave_senha_token_e_cpf():
    padrao = _padrao_da_ci()
    assert padrao.search("print('" + "sk-ant" + "-teste')")
    assert padrao.search("sen" + "ha=abc")
    assert padrao.search("pass" + "word=abc")
    assert padrao.search("gh" + "p_" + "A" * 24)
    assert padrao.search("123" + ".456.789-09")
    assert padrao.search("-----BEGIN " + "RSA PRIVATE KEY-----")
    assert not padrao.search('anthropic = "CONTATO_VENDA_ANTHROPIC"')
    assert not padrao.search("senha_imap = CONTATO_VENDA_IMAP")
    assert not padrao.search("versao 1.2.3-4")


def test_nenhum_arquivo_versionado_bate_no_padrao_da_ci():
    try:
        proc = subprocess.run(["git", "ls-files"], cwd=RAIZ, capture_output=True, text=True, check=False, timeout=60)
    except FileNotFoundError:
        pytest.skip("sem git")
    if proc.returncode != 0:
        pytest.skip("fora de um clone do git")
    padrao = _padrao_da_ci()
    achados = []
    for nome in proc.stdout.split():
        if nome == ".github/workflows/ci.yml":
            continue
        caminho = RAIZ / nome
        if not caminho.is_file():
            continue
        try:
            linhas = caminho.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for numero, linha in enumerate(linhas, 1):
            if padrao.search(linha):
                achados.append(f"{nome}:{numero}")
    assert achados == []
