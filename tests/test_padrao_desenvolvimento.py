"""O padrão de desenvolvimento trazido da Bring Data em 13/11/2026: a trava do push, a trava do commit (26/11/2026),
o merge sozinho da PR do Dependabot, os dois hooks do Claude Code, a sintaxe dos scripts do fluxo e a regra de dado
por formato no .gitignore. Nenhum teste usa rede nem o Postgres."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
GANCHOS = RAIZ / ".githooks"
HOOK_PRINCIPAL = RAIZ / ".claude" / "hooks" / "codigo_na_principal.py"
HOOK_COMMIT = RAIZ / ".claude" / "hooks" / "commit_pendente.py"
AMBIENTE = {
    **os.environ,
    "GIT_AUTHOR_NAME": "teste",
    "GIT_AUTHOR_EMAIL": "teste@exemplo.invalid",
    "GIT_COMMITTER_NAME": "teste",
    "GIT_COMMITTER_EMAIL": "teste@exemplo.invalid",
}


def git(pasta, *args, checa=True):
    return subprocess.run(["git", *args], cwd=pasta, capture_output=True, text=True, env=AMBIENTE, check=checa)


def commit(pasta, nome, texto, verifica=True):
    """Commit de teste. Com verifica=False o pre-commit não roda (-n), para os testes do push commitarem na main."""
    (Path(pasta) / nome).write_text(texto)
    git(pasta, "add", nome)
    git(pasta, "commit", "-q", "-m", f"muda {nome}", *([] if verifica else ["-n"]))


@pytest.fixture
def clone(tmp_path):
    """Um clone com remoto local, a main publicada antes da trava e a trava ligada depois."""
    remoto = tmp_path / "remoto.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remoto))
    pasta = tmp_path / "clone"
    git(tmp_path, "init", "-q", "-b", "main", str(pasta))
    commit(pasta, "a.txt", "1")
    git(pasta, "remote", "add", "origin", str(remoto))
    git(pasta, "push", "-q", "origin", "main")
    git(pasta, "config", "core.hooksPath", str(GANCHOS))
    return pasta


def test_push_direto_na_main_e_recusado(clone):
    commit(clone, "a.txt", "2", verifica=False)
    r = git(clone, "push", "origin", "main", checa=False)
    assert r.returncode != 0
    assert "a main só muda pela PR" in r.stderr


def test_apagar_a_main_e_recusado(clone):
    r = git(clone, "push", "origin", ":main", checa=False)
    assert r.returncode != 0
    assert "a main só muda pela PR" in r.stderr


def test_ramo_novo_passa(clone):
    git(clone, "checkout", "-q", "-b", "frente/x")
    commit(clone, "b.txt", "1", verifica=False)
    assert git(clone, "push", "-q", "origin", "frente/x", checa=False).returncode == 0


def test_push_forcado_em_ramo_e_recusado(clone):
    git(clone, "checkout", "-q", "-b", "frente/y")
    commit(clone, "b.txt", "1", verifica=False)
    git(clone, "push", "-q", "origin", "frente/y")
    git(clone, "reset", "-q", "--hard", "HEAD~1")
    commit(clone, "c.txt", "1", verifica=False)
    r = git(clone, "push", "--force", "origin", "frente/y", checa=False)
    assert r.returncode != 0
    assert "push forçado" in r.stderr


def test_etiqueta_passa(clone):
    git(clone, "tag", "v9.9.9")
    assert git(clone, "push", "-q", "origin", "v9.9.9", checa=False).returncode == 0


# A trava do commit (.githooks/pre-commit, 26/11/2026): a pasta principal fica na main e não recebe commit.
def test_commit_na_main_e_recusado(clone):
    (clone / "a.txt").write_text("3")
    git(clone, "add", "a.txt")
    r = git(clone, "commit", "-q", "-m", "na main", checa=False)
    assert r.returncode != 0
    assert "commit na main recusado" in r.stderr and "feature-start.sh" in r.stderr
    assert git(clone, "log", "--oneline").stdout.count("\n") == 1


def test_commit_em_ramo_na_pasta_principal_e_recusado(clone):
    """O caso de 16/11/2026 no escritorio: ramo criado na pasta principal com checkout -b, e o commit ali."""
    git(clone, "checkout", "-q", "-b", "frente/na-principal")
    (clone / "b.txt").write_text("1")
    git(clone, "add", "b.txt")
    r = git(clone, "commit", "-q", "-m", "na principal", checa=False)
    assert r.returncode != 0
    assert "pasta principal" in r.stderr and "feature-start.sh" in r.stderr


def test_commit_na_sala_passa(clone, tmp_path):
    sala = tmp_path / "sala"
    git(clone, "worktree", "add", "-q", str(sala), "-b", "frente/sala")
    commit(sala, "b.txt", "1")
    assert git(sala, "log", "--oneline").stdout.count("\n") == 2


def test_pr_do_dependabot_funde_sozinha_com_a_ci_verde():
    """O workflow .github/workflows/dependabot-merge.yml roda no fim da CI, só com ela verde, só em PR do Dependabot,
    e funde com o mesmo squash do feature-finish. A conferência é no texto, sem depender de pyyaml."""
    texto = (RAIZ / ".github" / "workflows" / "dependabot-merge.yml").read_text(encoding="utf-8")
    assert "workflow_run:" in texto and "workflows: [CI]" in texto and "types: [completed]" in texto
    assert "github.event.workflow_run.conclusion == 'success'" in texto
    assert "github.event.workflow_run.event == 'pull_request'" in texto
    assert "github.event.workflow_run.actor.login == 'dependabot[bot]'" in texto
    assert "contents: write" in texto
    assert 'gh pr merge "$num" --repo "$REPO" --squash' in texto
    assert "--state open" in texto and 'select(.headRefOid == \\"$SHA\\")' in texto


def roda_hook(script, entrada, **ambiente):
    return subprocess.run([sys.executable, str(script)], input=json.dumps(entrada), capture_output=True, text=True,
                          env={**os.environ, **ambiente})


def test_hook_recusa_codigo_na_pasta_principal(tmp_path):
    principal = tmp_path / "contato"
    principal.mkdir()
    for rel, esperado in [("contato/db.py", 2), ("tests/test_x.py", 2), ("scripts/deploy.sh", 2),
                          ("docs/runbook.md", 0), ("CHANGELOG.md", 0)]:
        r = roda_hook(HOOK_PRINCIPAL, {"tool_input": {"file_path": str(principal / rel)}},
                      CONTATO_PRINCIPAL=str(principal))
        assert r.returncode == esperado, rel


def test_hook_deixa_a_sala_e_a_pasta_vizinha(tmp_path):
    principal = tmp_path / "contato"
    principal.mkdir()
    for caminho in [tmp_path / "contato-ramos" / "x" / "contato" / "db.py",
                    tmp_path / "contato.worktrees" / "frente" / "contato" / "db.py"]:
        r = roda_hook(HOOK_PRINCIPAL, {"tool_input": {"file_path": str(caminho)}}, CONTATO_PRINCIPAL=str(principal))
        assert r.returncode == 0, caminho


@pytest.fixture
def repo_contato(tmp_path):
    pasta = tmp_path / "sala"
    git(tmp_path, "init", "-q", "-b", "main", str(pasta))
    git(pasta, "remote", "add", "origin", "git@github.com:ramonfilho/contato.git")
    commit(pasta, "x.py", "a = 1\n")
    return pasta


def transcript_com(tmp_path, *caminhos):
    t = tmp_path / "transcript.jsonl"
    linhas = [{"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Write", "input": {"file_path": str(c)}}]}} for c in caminhos]
    t.write_text("\n".join(json.dumps(linha) for linha in linhas))
    return t


def test_commit_pendente_segura_o_fim_do_turno(tmp_path, repo_contato):
    arquivo = repo_contato / "x.py"
    arquivo.write_text("a = 2\n")
    entrada = {"transcript_path": str(transcript_com(tmp_path, arquivo)), "stop_hook_active": False}
    r = roda_hook(HOOK_COMMIT, entrada)
    assert r.returncode == 2
    assert "x.py" in r.stderr
    git(repo_contato, "commit", "-q", "-am", "muda x")
    assert roda_hook(HOOK_COMMIT, entrada).returncode == 0


def test_commit_pendente_nao_volta_em_laco_nem_olha_outro_repositorio(tmp_path, repo_contato):
    arquivo = repo_contato / "x.py"
    arquivo.write_text("a = 3\n")
    t = transcript_com(tmp_path, arquivo)
    assert roda_hook(HOOK_COMMIT, {"transcript_path": str(t), "stop_hook_active": True}).returncode == 0
    git(repo_contato, "remote", "set-url", "origin", "git@github.com:outra/coisa.git")
    assert roda_hook(HOOK_COMMIT, {"transcript_path": str(t), "stop_hook_active": False}).returncode == 0


@pytest.mark.parametrize("script", ["scripts/feature-start.sh", "scripts/feature-finish.sh",
                                    "scripts/worktree-janitor.sh", ".githooks/pre-push", ".githooks/pre-commit"])
def test_scripts_do_fluxo_tem_sintaxe_valida(script):
    assert subprocess.run(["bash", "-n", str(RAIZ / script)]).returncode == 0


@pytest.mark.parametrize("gancho", ["pre-push", "pre-commit"])
def test_ganchos_sao_executaveis(gancho):
    assert os.access(GANCHOS / gancho, os.X_OK)


def test_dado_nao_entra_por_formato():
    linhas = (RAIZ / ".gitignore").read_text().splitlines()
    for padrao in ("*.csv", "*.parquet", "*.xlsx", "*.db"):
        assert padrao in linhas
