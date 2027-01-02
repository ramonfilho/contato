"""scripts/aws/montar_pacote_lambda.sh: o zip das duas Lambdas para Linux arm64 e python3.13.

O pip de verdade baixa as rodas do PyPI, então aqui ele é um executável falso que anota os argumentos e cria só o
__init__.py de cada dependência na pasta pedida. Nada sai para a internet nem para a AWS."""
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "aws" / "montar_pacote_lambda.sh"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="precisa de bash")

PIP_FALSO = """#!{python}
import json, sys
from pathlib import Path
args = sys.argv[1:]
with open({anotacoes!r}, "a", encoding="utf-8") as f:
    f.write(json.dumps(args) + "\\n")
if args[0] == "freeze":
    print("boto3==1.43.127")
    sys.exit(0)
alvo = Path(args[args.index("--target") + 1])
for pacote in {pacotes!r}:
    (alvo / pacote).mkdir(parents=True, exist_ok=True)
    (alvo / pacote / "__init__.py").write_text("# falso\\n", encoding="utf-8")
"""


def pip_falso(tmp_path, pacotes=("psycopg", "anthropic", "boto3", "pdfminer")):
    anotacoes = tmp_path / "pip_args.jsonl"
    caminho = tmp_path / "pip"
    caminho.write_text(
        PIP_FALSO.format(python=sys.executable, anotacoes=str(anotacoes), pacotes=list(pacotes)), encoding="utf-8"
    )
    caminho.chmod(0o755)
    return caminho, anotacoes


def montar(tmp_path, pip, *args):
    ambiente = {
        "PATH": os.environ["PATH"],
        "TMPDIR": str(tmp_path),
        "CONTATO_PIP": str(pip),
        "CONTATO_PYTHON": sys.executable,
    }
    return subprocess.run(
        ["bash", str(SCRIPT), *args], env=ambiente, capture_output=True, text=True, timeout=120, check=False
    )


def test_o_zip_leva_o_pacote_as_dependencias_e_so_o_toml_da_venda(tmp_path):
    pip, _ = pip_falso(tmp_path)
    saida = tmp_path / "dist"
    r = montar(tmp_path, pip, "venda", str(saida))
    assert r.returncode == 0, r.stderr
    resumo = json.loads(r.stdout)
    assert resumo["dentro_do_limite"] is True
    assert resumo["handlers"] == ["contato.lambdas.banco.handler", "contato.lambdas.porta.handler"]
    with zipfile.ZipFile(saida / "contato_lambda_venda_arm64.zip") as z:
        nomes = set(z.namelist())
        infos = z.infolist()
    for nome in ("contato/lambdas/banco.py", "contato/lambdas/porta.py", "contato/registro.py", "contato/nuvem.py",
                 "contato/migrations/0001_init.sql", "contato/precos_modelo.json", "instancias/venda.toml",
                 "instancias/produtos.toml", "contato/marca.py",
                 "psycopg/__init__.py", "anthropic/__init__.py", "boto3/__init__.py"):
        assert nome in nomes
    assert "instancias/partido.toml" not in nomes
    assert not any("__pycache__" in nome or nome.endswith(".pyc") for nome in nomes)
    assert all(info.external_attr >> 16 == 0o644 for info in infos)
    assert all(info.date_time == (1980, 1, 1, 0, 0, 0) for info in infos)
    assert (saida / "contato_lambda_venda_arm64.versoes.txt").read_text(encoding="utf-8") == "boto3==1.43.127\n"


def test_o_zip_da_tela_leva_a_tela_e_os_arquivos_estaticos_e_nenhum_toml(tmp_path):
    pip, _ = pip_falso(tmp_path, pacotes=("psycopg", "anthropic", "boto3", "pdfminer", "yaml"))
    saida = tmp_path / "dist"
    r = montar(tmp_path, pip, "tela", str(saida))
    assert r.returncode == 0, r.stderr
    resumo = json.loads(r.stdout)
    assert resumo["dentro_do_limite"] is True
    assert resumo["handlers"] == ["contato.tela_do_piloto.handler", "contato.lambdas.redator.handler"]
    with zipfile.ZipFile(saida / "contato_lambda_tela_arm64.zip") as z:
        nomes = set(z.namelist())
    for nome in ("contato/tela_do_piloto.py", "contato/tela_visual.py", "contato/tela_exemplo.py", "contato/nuvem.py",
                 "contato/tela_estatica/tela.css", "contato/tela_estatica/tela.js", "contato/tela_estatica/sora-400-latin.woff2",
                 "boto3/__init__.py", "contato/escrita_versoes/roda.py", "contato/escrita_versoes/agente_redator/versoes/agente_redator_5/escreve.py", "contato/escrita_versoes/sem_ia/escreve.py"):
        assert nome in nomes
    assert not any(n.startswith("instancias/") for n in nomes)


def test_o_zip_do_edital_leva_o_pdfium_o_cliente_do_portal_e_nenhum_toml(tmp_path):
    pip, anotacoes = pip_falso(tmp_path, pacotes=("psycopg", "boto3", "pypdfium2", "numpy", "snowballstemmer"))
    saida = tmp_path / "dist"
    r = montar(tmp_path, pip, "edital", str(saida))
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["handlers"] == ["contato.entrega_do_edital_de_fora.handler"]
    with zipfile.ZipFile(saida / "contato_lambda_edital_arm64.zip") as z:
        nomes = set(z.namelist())
    assert {"contato/entrega_do_edital_de_fora.py", "contato/formas_que_servem.json", "carga_mapa/pncp.py", "pypdfium2/__init__.py"} <= nomes
    assert not any(n.startswith("instancias/") for n in nomes)
    instalar = json.loads(anotacoes.read_text(encoding="utf-8").splitlines()[0])
    assert instalar[instalar.index("-r") + 1] == str(RAIZ / "scripts" / "aws" / "requisitos_edital.txt")
    fixadas = {n: {x.split("==")[0]: x for x in (RAIZ / "scripts" / "aws" / f"requisitos_{n}.txt").read_text(encoding="utf-8").splitlines()
                   if "==" in x and not x.startswith("#")} for n in ("lambda", "edital")}
    assert {k: v for k, v in fixadas["edital"].items() if k not in ("pypdfium2", "numpy", "snowballstemmer")}.items() <= fixadas["lambda"].items()
    # o contêiner que monta o arquivo da busca e a função que o lê usam as mesmas versões
    receita, do_mac = ((RAIZ / n).read_text(encoding="utf-8") for n in ("carga_mapa/Dockerfile", "requirements.txt"))
    assert all(fixadas["edital"][p] in receita and fixadas["edital"][p] in do_mac for p in ("numpy", "snowballstemmer"))


def test_o_pip_baixa_para_linux_arm64_e_python_3_13_so_em_roda(tmp_path):
    pip, anotacoes = pip_falso(tmp_path)
    assert montar(tmp_path, pip, "venda", str(tmp_path / "dist")).returncode == 0
    instalar = json.loads(anotacoes.read_text(encoding="utf-8").splitlines()[0])
    assert instalar[0] == "install"
    texto = " ".join(instalar)
    assert "--platform manylinux2014_aarch64" in texto
    assert "--python-version 3.13" in texto
    assert "--implementation cp" in texto
    assert "--only-binary=:all:" in texto
    assert instalar[instalar.index("-r") + 1] == str(RAIZ / "scripts" / "aws" / "requisitos_lambda.txt")


def test_o_mesmo_codigo_da_o_mesmo_zip(tmp_path):
    pip, _ = pip_falso(tmp_path)
    assert montar(tmp_path, pip, "venda", str(tmp_path / "a")).returncode == 0
    assert montar(tmp_path, pip, "venda", str(tmp_path / "b")).returncode == 0
    zip_a = (tmp_path / "a" / "contato_lambda_venda_arm64.zip").read_bytes()
    assert zip_a == (tmp_path / "b" / "contato_lambda_venda_arm64.zip").read_bytes()


def test_falta_dependencia_e_o_script_sai_com_erro(tmp_path):
    pip, _ = pip_falso(tmp_path, pacotes=("psycopg", "anthropic", "pdfminer"))
    r = montar(tmp_path, pip, "venda", str(tmp_path / "dist"))
    assert r.returncode == 1
    assert "boto3/__init__.py" in r.stderr
    assert not (tmp_path / "dist" / "contato_lambda_venda_arm64.zip").exists()


def test_instancia_desconhecida_e_recusada(tmp_path):
    pip, anotacoes = pip_falso(tmp_path)
    r = montar(tmp_path, pip, "outra", str(tmp_path / "dist"))
    assert r.returncode == 2
    assert not anotacoes.exists()


def test_os_requisitos_da_lambda_tem_versao_fixa_e_ficam_sem_o_que_so_o_mac_usa():
    linhas = [
        linha.strip()
        for linha in (RAIZ / "scripts" / "aws" / "requisitos_lambda.txt").read_text(encoding="utf-8").splitlines()
        if linha.strip() and not linha.startswith("#")
    ]
    assert all("==" in linha for linha in linhas)
    nomes = {linha.split("==")[0].lower() for linha in linhas}
    assert {"psycopg", "psycopg-binary", "anthropic", "boto3", "botocore"} <= nomes
    assert not nomes & {"playwright", "pytest", "pytest-cov", "coverage", "ruff", "greenlet", "pyee"}
    fixadas = {
        linha.split("==")[0].lower(): linha.split("==")[1]
        for linha in (RAIZ / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if "==" in linha and not linha.startswith("#")
    }
    for linha in linhas:
        nome, versao = linha.split("==")
        if nome.lower() in fixadas:
            assert fixadas[nome.lower()] == versao, nome


def test_o_zip_do_piloto_de_compras_leva_so_o_toml_dele_e_as_duas_funcoes_dele(tmp_path):
    pip, _ = pip_falso(tmp_path)
    saida = tmp_path / "dist"
    r = montar(tmp_path, pip, "compras", str(saida))
    assert r.returncode == 0, r.stderr
    resumo = json.loads(r.stdout)
    assert resumo["handlers"] == ["contato.lambdas.compras_banco.handler", "contato.lambdas.compras_migracao.handler"]
    with zipfile.ZipFile(saida / "contato_lambda_compras_arm64.zip") as z:
        nomes = set(z.namelist())
        agendados = json.loads(z.read("contato/agendados.json"))   # a lista da conferência diária, tirada da declaração da nuvem na montagem
    assert {"carga-mapa-laco-pncp", "carga-mapa-diario", "contato-venda-batimento"} <= {a["nome"] for a in agendados}
    for nome in ("contato/lambdas/compras_banco.py", "contato/lambdas/compras_migracao.py", "instancias/compras.toml",
                 "contato/migracoes_compras/0001_identidade_do_banco_e_prova_de_ligacao.sql"):
        assert nome in nomes
    assert {n for n in nomes if n.startswith("instancias/")} == {"instancias/compras.toml"}
    assert "pdfminer/__init__.py" in nomes and "contato/plano_pdf.py" in nomes  # a leitura do PDF do plano roda na funcao dos leitores
    pinadas = (RAIZ / "scripts" / "aws" / "requisitos_lambda.txt").read_text(encoding="utf-8")
    assert all(f"{p}==" in pinadas for p in ("pdfminer.six", "charset-normalizer", "cryptography", "cffi", "pycparser"))
