"""scripts/deploy.sh (roadmap 1.7): o que ele recusa antes de mexer em qualquer coisa, e o caminho feliz
até o fim num repositório de brinquedo. O pip, as migrações e o launchctl de verdade rodam no Mac, e o
tempo medido está no runbook. Aqui o venv é um python falso que sai com 0, e o repositório não tem
launchd/, então nada fora da pasta do teste é tocado."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
DEPLOY = RAIZ / "scripts" / "deploy.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("bash") is None, reason="precisa de git e de bash"
)


def _git(pasta, *args):
    subprocess.run(
        ["git", "-c", "user.name=Teste", "-c", "user.email=teste@example.com", "-c", "commit.gpgsign=false", *args],
        cwd=pasta,
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def clone(tmp_path):
    """Um repositório de brinquedo com o deploy.sh e o contato/__init__.py em 0.1.0, as tags v0.1.0 (certa)
    e v0.9.9 (que aponta para o mesmo commit e por isso diz a versão errada), e um venv falso."""
    pasta = tmp_path / "repo"
    (pasta / "scripts").mkdir(parents=True)
    (pasta / "contato").mkdir()
    shutil.copy(DEPLOY, pasta / "scripts" / "deploy.sh")
    (pasta / "contato" / "__init__.py").write_text('__version__ = "0.1.0"\n', encoding="utf-8")
    (pasta / "requirements.txt").write_text("", encoding="utf-8")
    _git(pasta, "init", "-q")
    _git(pasta, "add", "-A")
    _git(pasta, "commit", "-q", "-m", "um")
    _git(pasta, "tag", "v0.1.0")
    _git(pasta, "tag", "v0.9.9")
    bin_falso = tmp_path / "venv" / "bin"
    bin_falso.mkdir(parents=True)
    python = bin_falso / "python"
    python.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    python.chmod(0o755)
    return pasta


def _deploy(pasta, *args):
    ambiente = {
        "PATH": os.environ["PATH"],
        "HOME": str(pasta.parent / "casa"),
        "CONTATO_VENV": str(pasta.parent / "venv"),
    }
    return subprocess.run(
        ["bash", str(pasta / "scripts" / "deploy.sh"), *args], env=ambiente, capture_output=True, text=True, timeout=60, check=False
    )


def test_sem_tag_mostra_o_uso(clone):
    proc = _deploy(clone)
    assert proc.returncode == 2
    assert "uso:" in proc.stderr


def test_opcao_desconhecida_e_argumento_a_mais_sao_recusados(clone):
    assert _deploy(clone, "v0.1.0", "--agora").returncode == 2
    assert _deploy(clone, "v0.1.0", "v0.9.9").returncode == 2


def test_recusa_clone_com_mudanca_nao_commitada(clone):
    (clone / "contato" / "__init__.py").write_text('__version__ = "0.2.0"\n', encoding="utf-8")
    proc = _deploy(clone, "v0.1.0", "--sem-fetch", "venda")
    assert proc.returncode == 1
    assert "nao commitada" in proc.stderr
    assert "0.2.0" in (clone / "contato" / "__init__.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("nome", ["v9.9.9", "HEAD", "master", "main"])
def test_recusa_nome_que_nao_e_tag(clone, nome):
    proc = _deploy(clone, nome, "--sem-fetch", "venda")
    assert proc.returncode == 1
    assert "tag nao existe" in proc.stderr


def test_recusa_tag_que_diz_outra_versao(clone):
    proc = _deploy(clone, "v0.9.9", "--sem-fetch", "venda")
    assert proc.returncode == 1
    assert 'contato.__version__ = "0.1.0"' in proc.stderr
    assert "gravaria v0.1.0" in proc.stderr


def test_caminho_feliz_instala_a_tag_e_diz_o_tempo(clone):
    proc = _deploy(clone, "v0.1.0", "--sem-fetch", "venda")
    assert proc.returncode == 0, proc.stderr
    assert "5/5 timers" in proc.stdout
    assert "instalada: v0.1.0 (" in proc.stdout
    assert proc.stdout.strip().endswith("s")
    solta = subprocess.run(["git", "symbolic-ref", "-q", "HEAD"], cwd=clone, capture_output=True, text=True, check=False)
    assert solta.returncode == 1, "o clone fica na tag, com o HEAD solto"
