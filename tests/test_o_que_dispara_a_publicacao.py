"""O que entra na main e publica na nuvem (o filtro paths do .github/workflows/publica.yml), pela mesma regra do GitHub."""
import pathlib
import re
import subprocess

import pytest
import yaml

RAIZ = pathlib.Path(__file__).resolve().parent.parent
FILTRO = yaml.safe_load((RAIZ / ".github/workflows/publica.yml").read_text(encoding="utf-8"))[True]["push"]["paths"]   # o YAML lê "on" como True
DOS_TESTES = ("tests/", "docs/", ".github/", "scripts/prova_das_telas/", "scripts/testes_de_navegador.py", "scripts/pedacos_da_suite.py",
              "scripts/instala_navegador.sh")


def publica(*mudados):
    """Publica quando sobra um arquivo. Para cada um, vale a última linha do filtro que serve para ele."""
    def fica(arquivo):
        vale = False
        for linha in FILTRO:
            if re.fullmatch(re.escape(linha.lstrip("!")).replace(r"\*\*", ".*").replace(r"\*", "[^/]*"), arquivo):
                vale = not linha.startswith("!")
        return vale
    return any(map(fica, mudados))


@pytest.mark.parametrize("arquivo", ["contato/tela_do_piloto.py", "contato/tela_estatica/compra.js", "contato/migrations/0001_x.sql", "carga_mapa/laco.py",
                                     "contato/migracoes_compras/0004_x.sql", "carga_mapa/terraform/laco.tf", "infra/github/main.tf", "instancias/produtos.toml",
                                     "scripts/aws/trava_destruicao.py", "requirements.txt", ".github/workflows/publica.yml"])
def test_o_codigo_do_ar_publica_sozinho_e_junto_dos_testes(arquivo):
    assert publica(arquivo) and publica("tests/test_x.py", ".github/workflows/ci.yml", "README.md", arquivo)


def test_o_que_so_mexe_nos_testes_nao_publica():
    assert not publica(".github/workflows/ci.yml", ".github/workflows/telas.yml", "scripts/pedacos_da_suite.py", "scripts/instala_navegador.sh",
                       "scripts/prova_das_telas/telas.txt", "tests/test_x.py", "docs/runbook.md", "O_QUE_EXISTE.md")


def test_nenhum_arquivo_do_repositorio_deixou_de_publicar_alem_dos_testes():
    todos = subprocess.run(["git", "ls-files"], cwd=RAIZ, check=True, capture_output=True, text=True).stdout.splitlines()
    calados = [a for a in todos if not publica(a) and not a.endswith(".md") and not a.startswith(DOS_TESTES)]
    assert len(todos) > 500 and calados == []
