"""O documento O_QUE_EXISTE.md acompanha o código (regra de 08/12/2026: toda PR que muda código atualiza o documento).

Entrada: os arquivos que o ramo mudou desde o ponto em que saiu da main (git merge-base origin/main HEAD, e depois
git diff contra esse ponto, que pega também o que ainda está sem commit).
O que acontece: o teste separa os arquivos de código. Conta como código todo arquivo dentro de uma pasta do repositório,
fora as pastas de FORA_DO_CODIGO. Arquivo solto na raiz não conta (requirements.txt, README.md, CHANGELOG.md), e por
isso a PR do Dependabot, que só mexe em requirements.txt e em .github/workflows, continua passando.
Saída: o teste reprova quando há código mudado e o documento não está entre os arquivos mudados, e a mensagem lista o
código que ficou sem o documento. Na main e na etiqueta a comparação dá vazio, e o teste passa.

Na CI o job test baixa o histórico inteiro (fetch-depth: 0 no ci.yml), porque a cópia rasa não tem a origin/main. Sem
a origin/main, o teste reprova na CI e é pulado fora dela (uma cópia do código sem o git, por exemplo).

Os dois últimos testes conferem a forma do documento: ele tem as duas listas, e todo caminho do repositório citado entre
crases na lista do que existe é um arquivo ou uma pasta de verdade.
"""
import os
import re
import subprocess
from pathlib import Path, PurePosixPath

import pytest

RAIZ = Path(__file__).resolve().parents[1]
DOCUMENTO = "O_QUE_EXISTE.md"
BASE = "origin/main"
FORA_DO_CODIGO = ("tests", "docs", ".github", ".githooks", ".claude")
TITULO_EXISTE = "## 1. O que existe (e onde fica)"
TITULO_NAO_EXISTE = "## 2. O que ainda não existe"
AMBIENTE = {
    **os.environ,
    "GIT_AUTHOR_NAME": "teste",
    "GIT_AUTHOR_EMAIL": "teste@exemplo.invalid",
    "GIT_COMMITTER_NAME": "teste",
    "GIT_COMMITTER_EMAIL": "teste@exemplo.invalid",
}


def conta_como_codigo(caminho: str) -> bool:
    """Código é o arquivo que mora dentro de uma pasta do repositório, fora as pastas de FORA_DO_CODIGO."""
    partes = PurePosixPath(caminho).parts
    return len(partes) > 1 and partes[0] not in FORA_DO_CODIGO


def codigo_sem_documento(mudados: list[str]) -> list[str]:
    """Os arquivos de código mudados, quando o documento não está entre os mudados. Lista vazia é o pacote em ordem."""
    if DOCUMENTO in mudados:
        return []
    return sorted(caminho for caminho in mudados if conta_como_codigo(caminho))


def _git(pasta: Path, *args: str) -> str | None:
    """A saída do comando do git, ou None quando ele falha (pasta sem git, base que não existe)."""
    try:
        r = subprocess.run(["git", *args], cwd=pasta, capture_output=True, text=True, env=AMBIENTE)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def arquivos_mudados(pasta: Path, base: str = BASE) -> list[str] | None:
    """Os arquivos que o ramo da pasta mudou desde que saiu da base, com o que está sem commit. None sem git ou sem a base."""
    saida = _git(pasta, "merge-base", base, "HEAD")
    if saida is None:
        return None
    mudados = _git(pasta, "diff", "--name-only", "--no-renames", "-z", saida.strip())
    if mudados is None:
        return None
    return [caminho for caminho in mudados.split("\0") if caminho]


@pytest.mark.parametrize("caminho", [
    "contato/db.py", "contato/migrations/0006_nova.sql", "carga_mapa/laco.py", "carga_mapa/terraform/laco.tf",
    "instancias/produtos.toml", "scripts/deploy.sh", "analises/estudo.py", "launchd/com.bringdata.venda-x.plist",
    "pasta_que_ainda_nao_existe/novo.py",
])
def test_arquivo_dentro_de_pasta_conta_como_codigo(caminho):
    assert conta_como_codigo(caminho)


@pytest.mark.parametrize("caminho", [
    "tests/test_db.py", "docs/banco_de_dados.md", ".github/workflows/ci.yml", ".githooks/pre-push",
    ".claude/hooks/commit_pendente.py", "requirements.txt", "README.md", "CHANGELOG.md", "pyproject.toml", DOCUMENTO,
])
def test_teste_doc_fluxo_e_arquivo_da_raiz_nao_contam_como_codigo(caminho):
    assert not conta_como_codigo(caminho)


def test_codigo_mudado_sem_o_documento_e_apontado():
    mudados = ["contato/db.py", "tests/test_db.py", "carga_mapa/laco.py", "CHANGELOG.md"]
    assert codigo_sem_documento(mudados) == ["carga_mapa/laco.py", "contato/db.py"]


def test_codigo_mudado_com_o_documento_passa():
    assert codigo_sem_documento(["contato/db.py", "tests/test_db.py", DOCUMENTO]) == []


def test_pacote_sem_codigo_passa_sem_o_documento():
    """A PR do Dependabot (requirements.txt e as actions) e a PR só de teste ou de doc não mexem no documento."""
    assert codigo_sem_documento(["requirements.txt", ".github/workflows/ci.yml"]) == []
    assert codigo_sem_documento(["tests/test_db.py", "docs/runbook.md", "README.md"]) == []
    assert codigo_sem_documento([]) == []


def _git_ok(pasta: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=pasta, capture_output=True, text=True, env=AMBIENTE, check=True)


def _commit(pasta: Path, nome: str, texto: str) -> None:
    arquivo = pasta / nome
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(texto, encoding="utf-8")
    _git_ok(pasta, "add", nome)
    _git_ok(pasta, "commit", "-q", "-m", f"muda {nome}")


@pytest.fixture
def clone(tmp_path):
    """Um clone com a main publicada no remoto local e um ramo saído dela, como a sala do feature-start."""
    remoto = tmp_path / "remoto.git"
    _git_ok(tmp_path, "init", "-q", "--bare", "-b", "main", str(remoto))
    pasta = tmp_path / "clone"
    _git_ok(tmp_path, "init", "-q", "-b", "main", str(pasta))
    _commit(pasta, "contato/a.py", "a = 1\n")
    _commit(pasta, DOCUMENTO, "documento\n")
    _git_ok(pasta, "remote", "add", "origin", str(remoto))
    _git_ok(pasta, "push", "-q", "origin", "main")
    _git_ok(pasta, "fetch", "-q", "origin")
    _git_ok(pasta, "checkout", "-q", "-b", "frente/x")
    return pasta


def test_arquivos_mudados_pega_o_commit_do_ramo_e_o_que_esta_sem_commit(clone):
    assert arquivos_mudados(clone) == []
    _commit(clone, "contato/novo.py", "b = 2\n")
    (clone / "contato" / "a.py").write_text("a = 3\n", encoding="utf-8")
    assert sorted(arquivos_mudados(clone)) == ["contato/a.py", "contato/novo.py"]
    assert codigo_sem_documento(arquivos_mudados(clone)) == ["contato/a.py", "contato/novo.py"]
    _commit(clone, DOCUMENTO, "documento\ncom a peça nova\n")
    assert codigo_sem_documento(arquivos_mudados(clone)) == []


def test_arquivos_mudados_nao_conta_o_que_entrou_na_main_depois(clone, tmp_path):
    """Outra PR entra na main enquanto a sala está aberta. O ramo traz a main por merge, e só a mudança dele conta."""
    _commit(clone, "tests/test_x.py", "def test_x():\n    assert True\n")
    outra = tmp_path / "outra"
    _git_ok(tmp_path, "clone", "-q", str(tmp_path / "remoto.git"), str(outra))
    _commit(outra, "carga_mapa/laco.py", "c = 1\n")
    _git_ok(outra, "push", "-q", "origin", "main")
    _git_ok(clone, "fetch", "-q", "origin")
    _git_ok(clone, "merge", "-q", "--no-edit", "origin/main")
    assert arquivos_mudados(clone) == ["tests/test_x.py"]


def test_arquivos_mudados_sem_git_ou_sem_a_base_devolve_none(clone, tmp_path):
    vazia = tmp_path / "sem_git"
    vazia.mkdir()
    assert arquivos_mudados(vazia) is None
    assert arquivos_mudados(clone, base="origin/ramo-que-nao-existe") is None


def test_pr_que_muda_codigo_atualiza_o_documento():
    """A trava de verdade: os arquivos que este ramo mudou em relação à origin/main."""
    mudados = arquivos_mudados(RAIZ)
    if mudados is None:
        motivo = f"sem a {BASE} para comparar (pasta sem git, ou cópia rasa sem fetch-depth: 0)"
        if os.environ.get("CI"):
            pytest.fail(f"{motivo}. Na CI a trava do {DOCUMENTO} não pode ser pulada.")
        pytest.skip(motivo)
    faltam = codigo_sem_documento(mudados)
    assert faltam == [], (
        f"O ramo muda código e não muda o {DOCUMENTO}: {', '.join(faltam)}. Atualize o documento no mesmo pacote. "
        "Peça nova, peça que saiu ou peça que mudou de lugar muda a lista 1 ou a lista 2. Mudança que não mexe em "
        "nenhuma das duas listas ganha uma linha na seção 4 do documento."
    )


def _texto_do_documento() -> str:
    return (RAIZ / DOCUMENTO).read_text(encoding="utf-8")


def test_o_documento_tem_as_duas_listas_na_ordem():
    linhas = _texto_do_documento().splitlines()
    assert linhas.count(TITULO_EXISTE) == 1
    assert linhas.count(TITULO_NAO_EXISTE) == 1
    assert linhas.index(TITULO_EXISTE) < linhas.index(TITULO_NAO_EXISTE)


def caminhos_citados(trecho: str, pastas: set[str]) -> list[str]:
    """Os caminhos do repositório citados entre crases no trecho: têm barra e começam por uma pasta da raiz."""
    achados = []
    for citado in re.findall(r"`([^`\s]+)`", trecho):
        caminho = citado.split(":")[0]
        if "/" in caminho and caminho.split("/")[0] in pastas and not re.search(r"[<>*{}$]", caminho):
            achados.append(caminho)
    return achados


def test_caminhos_citados_pega_so_caminho_do_repositorio():
    trecho = "`contato/db.py` e `carga_mapa/terraform/`, o S3 em `bruto/pncp/publicacao/`, `contato/<nome>.py` e `compra`"
    assert caminhos_citados(trecho, {"contato", "carga_mapa"}) == ["contato/db.py", "carga_mapa/terraform/"]


def test_todo_caminho_da_lista_do_que_existe_existe():
    texto = _texto_do_documento()
    lista = texto.split(TITULO_EXISTE)[1].split(TITULO_NAO_EXISTE)[0]
    pastas = {item.name for item in RAIZ.iterdir() if item.is_dir()}
    citados = caminhos_citados(lista, pastas)
    assert len(citados) >= 10
    faltam = sorted({caminho for caminho in citados if not (RAIZ / caminho).exists()})
    assert faltam == [], f"a lista do que existe cita caminho que não existe no repositório: {faltam}"
