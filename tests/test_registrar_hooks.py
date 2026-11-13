"""O registro das duas travas do contato (scripts/registrar_hooks.py) numa configuração de exemplo: acrescenta só as duas
regras, não duplica, guarda a cópia e não mexe em arquivo inválido. Nenhum teste usa rede nem o Postgres."""
import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PROGRAMA = RAIZ / "scripts" / "registrar_hooks.py"
VOZ = {
    "hooks": {
        "UserPromptSubmit": [
            {"hooks": [{"type": "command", "command": "/usr/bin/python3 voz.py --prompt", "timeout": 5}]}
        ],
        "Stop": [{"hooks": [{"type": "command", "command": "/usr/bin/python3 voz.py --stop", "timeout": 5}]}],
    },
    "outra_chave": {"fica": True},
}


def roda(arquivo):
    return subprocess.run([sys.executable, str(PROGRAMA), str(arquivo)], capture_output=True, text=True)


def comandos(dados, evento):
    return [h["command"] for g in dados["hooks"].get(evento, []) for h in g["hooks"]]


def test_acrescenta_as_duas_regras_e_guarda_a_copia(tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(VOZ, indent=2))
    original = cfg.read_text()

    r = roda(cfg)

    assert r.returncode == 0, r.stderr
    dados = json.loads(cfg.read_text())
    assert dados["outra_chave"] == {"fica": True}
    assert dados["hooks"]["UserPromptSubmit"] == VOZ["hooks"]["UserPromptSubmit"]
    assert dados["hooks"]["Stop"][0] == VOZ["hooks"]["Stop"][0]
    assert comandos(dados, "Stop")[1].endswith("/.claude/hooks/commit_pendente.py")
    pre = dados["hooks"]["PreToolUse"]
    assert pre[0]["matcher"] == "Edit|Write|MultiEdit|NotebookEdit"
    assert pre[0]["hooks"][0]["command"].endswith("/.claude/hooks/codigo_na_principal.py")
    assert (tmp_path / "config.json.bak_2026-11-13").read_text() == original
    assert r.stdout.count("Acrescentado em") == 2


def test_segunda_rodada_nao_duplica_nem_grava(tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(VOZ))
    roda(cfg)
    depois_da_primeira = cfg.read_text()

    r = roda(cfg)

    assert r.returncode == 0
    assert cfg.read_text() == depois_da_primeira
    assert "Nada a acrescentar" in r.stdout
    assert not (tmp_path / "config.json.bak_2026-11-13_2").exists()


def test_regra_ja_registrada_em_outro_caminho_nao_entra_de_novo(tmp_path):
    cfg = tmp_path / "config.json"
    dados = json.loads(json.dumps(VOZ))
    dados["hooks"]["Stop"].append({"hooks": [{"type": "command", "command": "python3 /outro/commit_pendente.py"}]})
    cfg.write_text(json.dumps(dados))

    r = roda(cfg)

    assert r.returncode == 0
    gravado = json.loads(cfg.read_text())
    assert sum("commit_pendente.py" in c for c in comandos(gravado, "Stop")) == 1
    assert len(gravado["hooks"]["PreToolUse"]) == 1


def test_copia_anterior_nunca_e_sobrescrita(tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(VOZ))
    (tmp_path / "config.json.bak_2026-11-13").write_text("cópia antiga")

    roda(cfg)

    assert (tmp_path / "config.json.bak_2026-11-13").read_text() == "cópia antiga"
    assert json.loads((tmp_path / "config.json.bak_2026-11-13_2").read_text()) == VOZ


def test_json_invalido_fica_intocado(tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text('{"hooks": ')

    r = roda(cfg)

    assert r.returncode == 1
    assert cfg.read_text() == '{"hooks": '
    assert list(tmp_path.iterdir()) == [cfg]


def test_arquivo_que_nao_existe_para_sem_criar(tmp_path):
    r = roda(tmp_path / "nao_existe.json")

    assert r.returncode == 1
    assert list(tmp_path.iterdir()) == []
