"""scripts/rodada.sh (roadmap 1.5): a rodada roda o job pelo venv, grava o log na pasta da instância, e a
trava por pasta impede duas rodadas iguais ao mesmo tempo. O HOME aponta para o tmp_path, e por isso a
pasta ~/sistemas/<instancia>/ do teste nasce vazia e some com ele."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from contato import db, heartbeat

RAIZ = Path(__file__).resolve().parent.parent
RODADA = RAIZ / "scripts" / "rodada.sh"


def _venv_falso(tmp_path):
    """Um bin/python que chama o interpretador destes testes pelo caminho real (um venv de verdade
    acha o próprio pyvenv.cfg pelo caminho do executável, e um symlink o perderia)."""
    pasta = tmp_path / "venv" / "bin"
    pasta.mkdir(parents=True)
    python = pasta / "python"
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    python.chmod(0o755)
    return tmp_path / "venv"


def _ambiente(tmp_path):
    ambiente = {k: v for k, v in os.environ.items() if not k.startswith("CONTATO_")}
    ambiente["HOME"] = str(tmp_path / "casa")
    ambiente["CONTATO_VENV"] = str(_venv_falso(tmp_path))
    ambiente["CONTATO_REPO"] = str(RAIZ)
    return ambiente


def _roda(args, ambiente):
    return subprocess.run(["bash", str(RODADA), *args], env=ambiente, capture_output=True, text=True, timeout=240)


@pytest.mark.skipif(shutil.which("bash") is None or not Path("/usr/bin/python3").exists(), reason="precisa de bash e de /usr/bin/python3")
def test_rodada_roda_o_job_e_grava_log_e_batimento(tmp_path):
    ambiente = _ambiente(tmp_path)
    proc = _roda(["vazio", "venda"], ambiente)
    assert proc.returncode == 0, proc.stderr
    logs = tmp_path / "casa" / "sistemas" / "venda" / "logs"
    arquivos = list(logs.glob("rodada_vazio_*.log"))
    assert len(arquivos) == 1
    texto = arquivos[0].read_text(encoding="utf-8")
    assert "inicio: " in texto
    assert "[vazio] ok" in texto
    assert "fim, codigo 0" in texto
    assert not (logs / ".rodada_vazio.lock").exists()
    con = db.conectar("venda", tmp_path / "casa" / "sistemas" / "venda" / "venda.db")
    assert heartbeat.ler(con, "vazio", "venda")["falhas_seguidas"] == 0
    assert con.execute("SELECT estado FROM runs").fetchone()[0] == "ok"
    con.close()


@pytest.mark.skipif(shutil.which("bash") is None, reason="precisa de bash")
def test_rodada_com_trava_recente_nao_roda_duas_vezes(tmp_path):
    ambiente = _ambiente(tmp_path)
    logs = tmp_path / "casa" / "sistemas" / "venda" / "logs"
    (logs / ".rodada_vazio.lock").mkdir(parents=True)
    proc = _roda(["vazio", "venda"], ambiente)
    assert proc.returncode == 0, proc.stderr
    texto = next(logs.glob("rodada_vazio_*.log")).read_text(encoding="utf-8")
    assert "em andamento, esta nao roda" in texto
    assert "inicio:" not in texto
    assert (logs / ".rodada_vazio.lock").exists()
    assert not (tmp_path / "casa" / "sistemas" / "venda" / "venda.db").exists()


@pytest.mark.skipif(shutil.which("bash") is None, reason="precisa de bash")
def test_rodada_recusa_uso_errado(tmp_path):
    ambiente = _ambiente(tmp_path)
    assert _roda([], ambiente).returncode == 2
    assert _roda(["vazio", "outra"], ambiente).returncode == 2
    sem_venv = {**ambiente, "CONTATO_VENV": str(tmp_path / "nao_existe")}
    proc = _roda(["vazio", "venda"], sem_venv)
    assert proc.returncode == 1
    assert "venv nao encontrado" in proc.stderr
