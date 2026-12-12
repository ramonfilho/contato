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


def _ambiente(tmp_path, banco_url):
    """O HOME no tmp_path (logs e trava) e a URL de um esquema novo do Postgres de teste no segredo banco_url da venda."""
    ambiente = {k: v for k, v in os.environ.items() if not k.startswith("CONTATO_")}
    ambiente["HOME"] = str(tmp_path / "casa")
    ambiente["CONTATO_VENDA_BANCO_URL"] = banco_url
    ambiente["CONTATO_VENV"] = str(_venv_falso(tmp_path))
    ambiente["CONTATO_REPO"] = str(RAIZ)
    return ambiente


def _runs(ambiente):
    """Quantas rodadas ficaram em runs no banco que a rodada usou (zero quando o job nem abriu o banco)."""
    con = db.conectar("venda", ambiente["CONTATO_VENDA_BANCO_URL"])
    try:
        return con.execute("SELECT COUNT(*) FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()[0]
    finally:
        con.close()


def _roda(args, ambiente):
    return subprocess.run(["bash", str(RODADA), *args], env=ambiente, capture_output=True, text=True, timeout=240, check=False)


@pytest.mark.skipif(shutil.which("bash") is None or not Path("/usr/bin/python3").exists(), reason="precisa de bash e de /usr/bin/python3")
def test_rodada_roda_o_job_e_grava_log_e_batimento(novo_banco_url, tmp_path):
    ambiente = _ambiente(tmp_path, novo_banco_url())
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
    con = db.conectar("venda", ambiente["CONTATO_VENDA_BANCO_URL"])
    assert heartbeat.ler(con, "vazio", "venda")["falhas_seguidas"] == 0
    assert con.execute("SELECT estado FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()[0] == "ok"
    con.close()


@pytest.mark.skipif(shutil.which("bash") is None or not Path("/usr/bin/python3").exists(), reason="precisa de bash e de /usr/bin/python3")
def test_rodada_pelo_lancador_le_job_e_instancia_das_variaveis(novo_banco_url, tmp_path):
    """O lançador do launchd (roadmap 1.8) passa só o caminho do script, sem argumento. O job e a instância
    vêm de CONTATO_JOB e CONTATO_INSTANCIA, como no plist com.bringdata.venda-batimento (desligado em 11/11/2026,
    em launchd/desligados/). A rodada vazia só grava runs e heartbeat: modelo nulo, nenhum token e custo zero."""
    ambiente = {**_ambiente(tmp_path, novo_banco_url()), "CONTATO_JOB": "vazio", "CONTATO_INSTANCIA": "venda"}
    proc = _roda([], ambiente)
    assert proc.returncode == 0, proc.stderr
    pasta = tmp_path / "casa" / "sistemas" / "venda"
    assert "[vazio] ok" in next((pasta / "logs").glob("rodada_vazio_*.log")).read_text(encoding="utf-8")
    con = db.conectar("venda", ambiente["CONTATO_VENDA_BANCO_URL"])
    assert heartbeat.ler(con, "vazio", "venda")["ultima_ok"] is not None
    linha = con.execute("SELECT modelo, tokens_entrada, tokens_saida, custo_usd, versao FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()
    assert (linha["modelo"], linha["tokens_entrada"], linha["tokens_saida"], linha["custo_usd"]) == (None, 0, 0, 0)
    assert linha["versao"].startswith("v")
    con.close()


@pytest.mark.skipif(shutil.which("bash") is None or not Path("/usr/bin/python3").exists(), reason="precisa de bash e de /usr/bin/python3")
def test_argumento_ganha_da_variavel_do_job(novo_banco_url, tmp_path):
    ambiente = {**_ambiente(tmp_path, novo_banco_url()), "CONTATO_JOB": "outro", "CONTATO_INSTANCIA": "venda"}
    proc = _roda(["vazio", "venda"], ambiente)
    assert proc.returncode == 0, proc.stderr
    logs = tmp_path / "casa" / "sistemas" / "venda" / "logs"
    assert len(list(logs.glob("rodada_vazio_*.log"))) == 1
    assert not list(logs.glob("rodada_outro_*.log"))


@pytest.mark.skipif(shutil.which("bash") is None or not Path("/usr/bin/python3").exists(), reason="precisa de bash e de /usr/bin/python3")
def test_variavel_que_cita_a_outra_instancia_e_recusada_pela_guarda(novo_banco_url, tmp_path):
    """Um plist da venda com CONTATO_INSTANCIA=partido não roda: a guarda de instância sai com 3, e o motivo
    fica no log da rodada. A venda e o partido não se misturam nem por engano de configuração."""
    ambiente = {**_ambiente(tmp_path, novo_banco_url()), "CONTATO_INSTANCIA": "partido"}
    proc = _roda(["vazio", "venda"], ambiente)
    assert proc.returncode == 3
    pasta = tmp_path / "casa" / "sistemas" / "venda"
    assert "RECUSADO" in next((pasta / "logs").glob("rodada_vazio_*.log")).read_text(encoding="utf-8")
    assert _runs(ambiente) == 0


@pytest.mark.skipif(shutil.which("bash") is None, reason="precisa de bash")
@pytest.mark.parametrize("job", ["../fora", "Vazio", "va zio", "vazio.py", "a/b", "-x"])
def test_nome_de_job_com_caminho_ou_caractere_estranho_e_recusado(novo_banco_url, tmp_path, job):
    proc = _roda([job, "venda"], _ambiente(tmp_path, novo_banco_url()))
    assert proc.returncode == 2
    assert "nome de job invalido" in proc.stderr
    assert not (tmp_path / "casa").exists()


@pytest.mark.skipif(shutil.which("bash") is None, reason="precisa de bash")
def test_rodada_com_trava_recente_nao_roda_duas_vezes(novo_banco_url, tmp_path):
    ambiente = _ambiente(tmp_path, novo_banco_url())
    logs = tmp_path / "casa" / "sistemas" / "venda" / "logs"
    (logs / ".rodada_vazio.lock").mkdir(parents=True)
    proc = _roda(["vazio", "venda"], ambiente)
    assert proc.returncode == 0, proc.stderr
    texto = next(logs.glob("rodada_vazio_*.log")).read_text(encoding="utf-8")
    assert "em andamento, esta nao roda" in texto
    assert "inicio:" not in texto
    assert (logs / ".rodada_vazio.lock").exists()
    assert _runs(ambiente) == 0


@pytest.mark.skipif(shutil.which("bash") is None, reason="precisa de bash")
def test_rodada_recusa_uso_errado(novo_banco_url, tmp_path):
    ambiente = _ambiente(tmp_path, novo_banco_url())
    assert _roda([], ambiente).returncode == 2
    assert _roda(["vazio", "outra"], ambiente).returncode == 2
    sem_venv = {**ambiente, "CONTATO_VENV": str(tmp_path / "nao_existe")}
    proc = _roda(["vazio", "venda"], sem_venv)
    assert proc.returncode == 1
    assert "venv nao encontrado" in proc.stderr
