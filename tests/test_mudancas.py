"""O histórico de mudanças em arquivos próprios (docs/mudancas/) e a suíte em paralelo na CI (15/12/2026).

Entrada: o programa scripts/junta_mudancas.py, a pasta docs/mudancas/ deste repositório e o texto do ci.yml.
O que acontece: os testes montam um repositório de mentira e conferem a junção (a seção mais nova em cima, os arquivos
apagados), a mudança da PR antiga (a seção do topo do CHANGELOG.md vira arquivo) e a trava (o ramo só muda as seções do
CHANGELOG.md pela junção). Os dois últimos conferem a forma dos trechos deste repositório e a linha do pytest na CI.
Saída: a PR que escreve no topo do CHANGELOG.md reprova, com o comando que conserta na mensagem.
"""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

from tests.test_o_que_existe import AMBIENTE, _commit, _git_ok

RAIZ = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("junta_mudancas", RAIZ / "scripts" / "junta_mudancas.py")
junta = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(junta)

CABECALHO = "# Mudanças\n\nUma linha por mudança.\n\n"
ANTIGA = "## Sem tag, 01/12/2026 (branch antiga)\n\n- A mudança que já estava no histórico.\n"


def secao(nome: str) -> str:
    return f"## Sem tag, 15/12/2026 (branch {nome})\n\n- O que a frente {nome} mudou.\n"


@pytest.fixture
def sala(tmp_path):
    """Um clone com o CHANGELOG.md na main publicada e um ramo saído dela, como a sala do feature-start."""
    remoto = tmp_path / "remoto.git"
    _git_ok(tmp_path, "init", "-q", "--bare", "-b", "main", str(remoto))
    pasta = tmp_path / "clone"
    _git_ok(tmp_path, "init", "-q", "-b", "main", str(pasta))
    _commit(pasta, junta.HISTORICO, CABECALHO + ANTIGA)
    _git_ok(pasta, "remote", "add", "origin", str(remoto))
    _git_ok(pasta, "push", "-q", "origin", "main")
    _git_ok(pasta, "fetch", "-q", "origin")
    _git_ok(pasta, "checkout", "-q", "-b", "frente/x")
    return pasta


def _trecho_com_data(pasta: Path, nome: str, quando: str) -> None:
    arquivo = pasta / junta.PASTA / f"{nome}.md"
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(secao(nome), encoding="utf-8")
    ambiente = {**AMBIENTE, "GIT_AUTHOR_DATE": quando, "GIT_COMMITTER_DATE": quando}
    for comando in (["add", "."], ["commit", "-q", "-m", f"trecho {nome}"]):
        subprocess.run(["git", *comando], cwd=pasta, capture_output=True, text=True, env=ambiente, check=True)


def test_juntar_poe_a_secao_mais_nova_em_cima_e_apaga_os_trechos(sala):
    _trecho_com_data(sala, "b-entrou-primeiro", "2026-12-15T10:00:00+00:00")
    _trecho_com_data(sala, "a-entrou-depois", "2026-12-15T11:00:00+00:00")
    (sala / junta.PASTA / "sem-commit.md").write_text(secao("sem-commit") + "\n\n", encoding="utf-8")
    assert junta.juntar(sala) == ["sem-commit.md", "a-entrou-depois.md", "b-entrou-primeiro.md"]
    assert (sala / junta.HISTORICO).read_text(encoding="utf-8") == (
        CABECALHO + secao("sem-commit") + "\n" + secao("a-entrou-depois") + "\n" + secao("b-entrou-primeiro") + "\n" + ANTIGA)
    assert junta.trechos(sala) == []
    assert junta.juntar(sala) == []


def test_juntar_sem_trecho_nao_mexe_no_historico(sala):
    antes = (sala / junta.HISTORICO).read_text(encoding="utf-8")
    assert junta.juntar(sala) == []
    assert (sala / junta.HISTORICO).read_text(encoding="utf-8") == antes


def test_mover_leva_a_secao_do_topo_para_o_arquivo_do_ramo(sala):
    _commit(sala, junta.HISTORICO, CABECALHO + secao("frente/x") + "\n" + ANTIGA)
    assert "mover" in junta.fora_da_juncao(sala)
    assert junta.mover(sala) == "docs/mudancas/frente-x.md"
    assert (sala / "docs" / "mudancas" / "frente-x.md").read_text(encoding="utf-8") == secao("frente/x")
    assert (sala / junta.HISTORICO).read_text(encoding="utf-8") == CABECALHO + ANTIGA
    assert junta.fora_da_juncao(sala) == ""
    with pytest.raises(SystemExit, match="nada a mover"):
        junta.mover(sala)


def test_mover_acha_a_secao_abaixo_das_que_entraram_na_main_depois(sala, tmp_path):
    """O ramo traz a main, e a seção dele fica abaixo da seção que entrou na main nesse meio tempo."""
    outra = tmp_path / "outra"
    _git_ok(tmp_path, "clone", "-q", str(tmp_path / "remoto.git"), str(outra))
    _commit(outra, junta.HISTORICO, CABECALHO + secao("entrou-antes") + "\n" + ANTIGA)
    _git_ok(outra, "push", "-q", "origin", "main")
    _git_ok(sala, "fetch", "-q", "origin")
    _git_ok(sala, "merge", "-q", "--no-edit", "origin/main")
    da_main = CABECALHO + secao("entrou-antes") + "\n" + ANTIGA
    _commit(sala, junta.HISTORICO, CABECALHO + secao("entrou-antes") + "\n" + secao("frente/x") + "\n" + ANTIGA)
    assert junta.mover(sala) == "docs/mudancas/frente-x.md"
    assert (sala / "docs" / "mudancas" / "frente-x.md").read_text(encoding="utf-8") == secao("frente/x")
    assert (sala / junta.HISTORICO).read_text(encoding="utf-8") == da_main
    assert junta.fora_da_juncao(sala) == ""


def test_mover_para_quando_o_ramo_mudou_linha_que_ja_estava_no_historico(sala):
    _commit(sala, junta.HISTORICO, CABECALHO + secao("frente/x") + "\n" + ANTIGA.replace("já estava", "estava"))
    with pytest.raises(SystemExit, match="mudou ou apagou"):
        junta.mover(sala)
    assert not (sala / "docs" / "mudancas").exists()


def test_a_trava_deixa_o_cabecalho_o_trecho_novo_e_a_juncao(sala):
    assert junta.fora_da_juncao(sala) == ""
    _commit(sala, junta.HISTORICO, CABECALHO + "Uma frase nova no cabeçalho.\n\n" + ANTIGA)
    _commit(sala, "docs/mudancas/frente-x.md", secao("frente/x"))
    assert junta.fora_da_juncao(sala) == ""
    # a frente entra na main, e a junção sai num ramo novo: apaga o trecho e muda as seções
    _git_ok(sala, "push", "-q", "origin", "frente/x:main")
    _git_ok(sala, "fetch", "-q", "origin")
    _git_ok(sala, "checkout", "-q", "-b", "juncao", "origin/main")
    assert junta.juntar(sala) == ["frente-x.md"]
    assert junta.fora_da_juncao(sala) == ""
    # a junção que também cria um trecho não é só a junção
    (sala / "docs" / "mudancas" / "outra.md").write_text(secao("outra"), encoding="utf-8")
    _git_ok(sala, "add", ".")
    assert "mover" in junta.fora_da_juncao(sala)


def test_sem_git_ou_sem_a_base_a_trava_devolve_none(sala, tmp_path):
    vazia = tmp_path / "sem_git"
    vazia.mkdir()
    assert junta.fora_da_juncao(vazia) is None
    assert junta.fora_da_juncao(sala, base="origin/ramo-que-nao-existe") is None


def test_o_ramo_so_muda_as_secoes_do_changelog_pela_juncao():
    """A trava de verdade: este ramo contra a origin/main."""
    problema = junta.fora_da_juncao(RAIZ)
    if problema is None:
        motivo = f"sem a {junta.BASE} para comparar (pasta sem git, ou cópia rasa sem fetch-depth: 0)"
        if os.environ.get("CI"):
            pytest.fail(f"{motivo}. Na CI a trava do {junta.HISTORICO} não pode ser pulada.")
        pytest.skip(motivo)
    assert problema == "", problema


def test_todo_trecho_do_repositorio_e_uma_secao_inteira():
    """Cada arquivo de docs/mudancas/ começa pela linha da seção, para a junção só precisar copiar."""
    for caminho in junta.trechos(RAIZ):
        texto = caminho.read_text(encoding="utf-8")
        assert texto.startswith("## "), f"{caminho.name} tem de começar com a linha '## Sem tag, <data> (branch <ramo>)'"
        assert texto.endswith("\n") and "\n## " not in texto, f"{caminho.name} tem de ter uma seção só"


def test_a_ci_roda_a_suite_em_paralelo_e_os_testes_em_serie_depois():
    """O pytest da CI tem duas rodadas: a paralela sem os testes em_serie, e a dos em_serie, que soma a cobertura. O
    trabalho final confere o piso. O pytest-xdist está fixado no requirements.txt e a marca está registrada no pyproject.toml. A
    paralela leva --no-loadscope-reorder, para os trabalhadores pegarem primeiro os arquivos lentos que o
    tests/conftest.py põe no começo da coleta (ARQUIVOS_LENTOS)."""
    ci = (RAIZ / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    paralela = ci.index('python -m pytest -n auto --dist loadfile --no-loadscope-reorder -m "not em_serie" --cov=contato')
    em_serie = ci.index("python -m pytest -m em_serie --cov=contato --cov-append")
    assert paralela < em_serie
    assert "--fail-under=60" in ci[ci.index("\n  as-duas-versoes:"):]   # a suíte vai em pedaços, e o piso é o da soma deles
    assert "pytest-xdist==" in (RAIZ / "requirements.txt").read_text(encoding="utf-8")
    assert '"em_serie:' in (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
