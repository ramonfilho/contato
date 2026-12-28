"""A divisão da suíte em pedaços no GitHub e a conferência da soma deles (scripts/pedacos_da_suite.py)."""
import json
import os
import subprocess
import sys

from scripts import pedacos_da_suite as p
from tests.test_escolha_dos_testes_de_navegador import nav

SUITE = {str(a.relative_to(nav.RAIZ)): 30 for a in nav.RAIZ.glob("tests/test_*.py")}


def test_todo_arquivo_cai_em_um_pedaco_e_os_pedacos_tem_peso_parecido():
    onde = p.divide(SUITE)
    peso = [sum(p.SEGUNDOS.get(a, SUITE[a] * p.POR_TESTE) for a in SUITE if onde[a] == n) for n in range(p.PEDACOS)]
    peso[0] += p.EM_SERIE
    assert set(onde) == set(SUITE) and max(peso) - min(peso) <= 40, peso
    assert set(p.SEGUNDOS) <= set(SUITE)


def test_o_ci_roda_todos_os_pedacos_e_confere_a_soma():
    ci = (nav.RAIZ / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert f"pedaco: {list(range(1, p.PEDACOS + 1))}" in ci and f"--pedaco-da-suite ${{{{ matrix.pedaco }}}}/{p.PEDACOS} " in ci
    assert "python scripts/pedacos_da_suite.py pedacos $VERSOES" in ci[ci.index("\n  as-duas-versoes:"):]


def test_a_soma_dos_pedacos_de_uma_suite_de_verdade(tmp_path):
    """Uma suíte pequena, com teste pulado e teste em série, rodada em quatro pedaços pelo xdist."""
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers = em_serie: roda sozinho\n")
    for n in range(6):
        (tmp_path / f"test_{n}.py").write_text("import pytest\ndef test_a(): pass\n@pytest.mark.skip\ndef test_b(): pass\n"
                                               "@pytest.mark.em_serie\ndef test_c(): assert 0\n")
    for n in range(1, p.PEDACOS + 1):
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-n", "2", "--dist", "loadfile", "-p", "scripts.pedacos_da_suite", "--pedaco-da-suite",
                            f"{n}/{p.PEDACOS}", "-m", "not em_serie", "-p", "no:cacheprovider"], cwd=tmp_path, capture_output=True, text=True,
                           env={**os.environ, "PYTHONPATH": str(nav.RAIZ)})
        assert r.returncode in (0, 5), r.stdout + r.stderr   # 5: nesta suíte pequena o pedaço 1 fica sem arquivo
        (tmp_path / "pedaco_da_suite.json").rename(tmp_path / f"suite-3.13-{n}.json")
    assert p.confere(tmp_path, ["3.13"]) == []
    um = tmp_path / "suite-3.13-2.json"
    um.write_text(json.dumps({**json.loads(um.read_text()), "rodados": 0}))
    assert p.confere(tmp_path, ["3.13"]) != []   # teste que ficou de fora
    um.unlink()
    assert p.confere(tmp_path, ["3.13"]) != []   # pedaço que não chegou
