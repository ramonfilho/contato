"""A espera da CI do feature-finish (scripts/espera_ci.py): só o workflow CI decide o merge, e a revisão automática
falhando vira aviso. O gh é um programa falso que devolve, chamada a chamada, as respostas de um roteiro, no formato
real do `gh pr checks --json` (copiado da PR #9 de 13/11/2026). Nenhum teste usa rede."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
PROGRAMA = RAIZ / "scripts" / "espera_ci.py"
FINISH = RAIZ / "scripts" / "feature-finish.sh"

sys.path.insert(0, str(RAIZ / "scripts"))
import espera_ci  # noqa: E402

LINK_CI = "https://github.com/ramonfilho/contato/actions/runs/43499924997/job/132142701319"
LINK_REV = "https://github.com/ramonfilho/contato/actions/runs/43499924984/job/132142700781"
REVISAO = "revisão automática (só com CLAUDE_CODE_OAUTH_TOKEN ou ANTHROPIC_API_KEY)"


def check(nome, workflow, bucket, link=LINK_CI):
    estado = {"pass": "SUCCESS", "fail": "FAILURE", "pending": "IN_PROGRESS", "cancel": "CANCELLED",
              "skipping": "SKIPPED"}[bucket]
    return {"name": nome, "workflow": workflow, "bucket": bucket, "state": estado, "link": link}


def ci(bucket_pytest="pass", bucket_lint="pass"):
    return [check("pytest (Python 3.11, cobertura mínima 60%)", "CI", bucket_pytest),
            check("lint mínimo (ruff E9,F63,F7,F82)", "CI", bucket_lint)]


def revisao(bucket="fail"):
    return [check(REVISAO, "Revisão automática", bucket, LINK_REV)]


# ---------------------------------------------------------------- a decisão, sem gh


def test_revisao_vermelha_com_ci_verde_e_verde():
    assert espera_ci.classifica(revisao("fail") + ci()) == "verde"


def test_so_a_revisao_registrada_ainda_nao_e_ci():
    assert espera_ci.classifica(revisao("fail")) == "sem_ci"


def test_ci_rodando_espera():
    assert espera_ci.classifica(revisao("fail") + ci(bucket_pytest="pending")) == "rodando"


@pytest.mark.parametrize("balde", ["fail", "cancel"])
def test_ci_que_falha_ou_e_cancelada_e_vermelha(balde):
    assert espera_ci.classifica(revisao("pass") + ci(bucket_lint=balde)) == "vermelha"


def test_check_pulado_conta_como_passado():
    assert espera_ci.classifica(ci(bucket_lint="skipping")) == "verde"


def test_aviso_so_para_a_falha_de_fora_da_ci():
    linhas = espera_ci.avisos(revisao("fail") + ci())
    assert len(linhas) == 1
    assert "Revisão automática" in linhas[0] and "não segura o merge" in linhas[0] and LINK_REV in linhas[0]
    assert espera_ci.avisos(revisao("pass") + ci()) == []


def test_ids_das_execucoes_da_ci_saem_do_link():
    assert espera_ci.runs_da_ci(revisao() + ci()) == ["43499924997"]


# ---------------------------------------------------------------- o programa inteiro, com um gh falso


def gh_falso(tmp_path, roteiro_checks, run_view=None):
    """Um gh que responde `pr checks` pelo roteiro (uma resposta por chamada, a última se repete) e `run view` com
    run_view. Cada resposta é (saida, stdout, stderr)."""
    roteiro = tmp_path / "roteiro.json"
    roteiro.write_text(json.dumps({"checks": roteiro_checks,
                                   "run": run_view or [0, json.dumps({"status": "completed",
                                                                      "conclusion": "success"}), ""]}))
    contador = tmp_path / "contador"
    contador.write_text("0")
    gh = tmp_path / "gh"
    gh.write_text(f"""#!{sys.executable}
import json, sys
r = json.load(open({str(roteiro)!r}))
if sys.argv[1:3] == ["run", "view"]:
    saida, out, err = r["run"]
else:
    n = int(open({str(contador)!r}).read())
    open({str(contador)!r}, "w").write(str(n + 1))
    saida, out, err = r["checks"][min(n, len(r["checks"]) - 1)]
sys.stdout.write(out)
sys.stderr.write(err)
sys.exit(saida)
""")
    gh.chmod(0o755)
    return gh


def roda(gh, *extra):
    return subprocess.run([sys.executable, str(PROGRAMA), "9", "--repo", "ramonfilho/contato", "--gh", str(gh),
                           "--intervalo", "0", *extra], capture_output=True, text=True, timeout=60)


def test_revisao_falhando_nao_segura_a_ci_verde(tmp_path):
    """O caso de 13/11/2026: a revisão falha em 2 segundos, a CI passa, e o merge tem que sair."""
    gh = gh_falso(tmp_path, [
        [1, "", "no checks reported on the 'ci/revisao' branch"],
        [0, json.dumps(revisao("fail")), ""],
        [0, json.dumps(revisao("fail") + ci(bucket_pytest="pending")), ""],
        [0, json.dumps(revisao("fail") + ci()), ""],
    ])
    r = roda(gh)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "não segura o merge" in r.stdout
    assert "verde" in r.stdout


def test_ci_vermelha_para_o_merge(tmp_path):
    gh = gh_falso(tmp_path, [[0, json.dumps(revisao("pass") + ci(bucket_pytest="fail")), ""]])
    r = roda(gh)
    assert r.returncode == 1
    assert "CI vermelha" in r.stdout and LINK_CI in r.stdout


def test_sem_check_da_ci_no_prazo_diz_o_que_viu(tmp_path):
    gh = gh_falso(tmp_path, [[0, json.dumps(revisao("fail")), ""]])
    r = roda(gh, "--comeco", "0")
    assert r.returncode == 2
    assert "Nenhum check do workflow 'CI'" in r.stdout and "Revisão automática" in r.stdout


def test_execucao_da_ci_ainda_rodando_nao_libera_o_merge(tmp_path):
    """Checks listados verdes, mas a execução não terminou (trabalho com needs ainda sem check): espera até o teto."""
    gh = gh_falso(tmp_path, [[0, json.dumps(ci()), ""]],
                  run_view=[0, json.dumps({"status": "in_progress", "conclusion": ""}), ""])
    r = roda(gh, "--teto", "0")
    assert r.returncode == 3


def test_execucao_da_ci_que_termina_sem_sucesso_e_vermelha(tmp_path):
    gh = gh_falso(tmp_path, [[0, json.dumps(ci()), ""]],
                  run_view=[0, json.dumps({"status": "completed", "conclusion": "failure"}), ""])
    assert roda(gh).returncode == 1


def test_gh_quebrado_desiste_depois_de_cinco_tentativas(tmp_path):
    gh = gh_falso(tmp_path, [[1, "", "HTTP 502: Bad Gateway"]])
    r = roda(gh)
    assert r.returncode == 4
    assert r.stdout.count("gh falhou") == 5


def test_codigo_de_saida_do_gh_nao_decide(tmp_path):
    """O gh real sai com 1 quando algum check falhou, mesmo com --json em versões antigas. O texto é o que vale."""
    gh = gh_falso(tmp_path, [[1, json.dumps(revisao("fail") + ci()), ""]])
    assert roda(gh).returncode == 0


# ---------------------------------------------------------------- o feature-finish usa a espera nova


def test_feature_finish_espera_so_a_ci():
    codigo = "\n".join(linha for linha in FINISH.read_text().splitlines() if not linha.lstrip().startswith("#"))
    assert 'scripts/espera_ci.py" "$num" --repo "$REPO_GH" --workflow CI' in codigo
    assert "gh pr checks" not in codigo


def test_o_check_do_rascunho_nao_libera_nem_reprova_o_pedido_que_ficou_pronto():
    """Ao ficar pronto, o commit ainda lista os checks do rascunho. Sem o check exigido, o merge espera. Com ele, o que
    sobrou do rascunho não conta."""
    rascunho = [check(espera_ci.DO_RASCUNHO, "CI", "pass"), check("testes de navegador no ${{ matrix.motor }}", "CI", "skipping")]
    assert espera_ci.classifica(rascunho) == "rodando"
    assert espera_ci.classifica(rascunho + [check("lint", "CI", "pass")]) == "rodando"
    pronto = [check(espera_ci.EXIGIDO, "CI", "pass")]
    assert espera_ci.classifica(rascunho + pronto) == "verde"
    assert espera_ci.separa(rascunho + pronto, "CI")[0] == pronto
