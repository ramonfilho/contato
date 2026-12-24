"""As versões que a bancada mede: o commit que está no ar, a pasta de cada um, o banco de cada um e os processos que os rodam.

Entrada: os commits e a cópia da base.
O que acontece:
- no_ar() lê no GitHub o commit da última publicação verde. A AWS não é consultada.
- extrair() põe o código do commit numa pasta temporária, sem mexer em nenhuma cópia de trabalho do repositório.
- banco_da_versao() dá à versão a cópia da base. A versão com migração nova, ou com outro modelo de vetores, ganha um clone só dela, migrado e com os
  vetores refeitos como a publicação faria, e o clone é apagado no fim. A cópia nunca muda.
- rodar() chama roda.py com o Python da nuvem, e vetores_de() chama vetores.py com o Python que tem o torch.
Saída: o que cada processo respondeu, já lido do JSON.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
REPO = "ramonfilho/contato"
FLUXO_DA_PUBLICACAO = "publica.yml"
SERVIDOR = os.environ.get("CONTATO_BANCADA_SERVIDOR") or "postgresql://127.0.0.1:5499"     # scripts/postgres_teste.sh
AMBIENTE = Path.home() / ".venvs" / "bancada_da_busca"
PYTHON_DA_NUVEM = "python3.13"                                       # o da função do banco (carga_mapa/terraform/compras_funcoes.tf)
PACOTES = ("psycopg", "psycopg-binary", "boto3", "botocore")         # nas versões de scripts/aws/requisitos_lambda.txt
PYTHON_DO_MODELO = os.environ.get("CONTATO_BANCADA_PYTHON_DO_MODELO") or str(Path.home() / ".pyenv" / "shims" / "python3")
PASTAS_DA_VERSAO = ("contato", "carga_mapa", "instancias")
PROCESSOS = 3                                                        # cada um faz 3 perguntas ao modelo ao mesmo tempo
ESPERAS_JUNTAS = 8                                                   # na repetição com espera quase tudo é sono, e cada processo faz um pedido de cada vez
NOME_DA_COPIA = re.compile(r"bancada_\d{4}_\d{2}_\d{2}(_[0-9a-f]{7})?")


class Parou(RuntimeError):
    """A bancada parou antes de medir, ou no meio. A mensagem diz o motivo, sem texto de pedido."""


# --------------------------------------------------------------------------------------------------------------------------- o ambiente

def no_python_da_nuvem() -> None:
    """Troca este processo pelo Python da nuvem, com o psycopg e o boto3 do pacote dela. O ambiente nasce na primeira vez."""
    python = AMBIENTE / "bin" / "python"
    if Path(sys.prefix).resolve() == AMBIENTE.resolve():
        return
    if not python.exists():
        base = shutil.which(PYTHON_DA_NUVEM)
        if not base:
            raise Parou(f"o Mac não tem o {PYTHON_DA_NUVEM}: brew install python@3.13")
        print(f"Primeira vez: criando o ambiente da bancada em {AMBIENTE}.", flush=True)
        pinos = [linha.strip() for linha in (RAIZ / "scripts" / "aws" / "requisitos_lambda.txt").read_text(encoding="utf-8").splitlines() if linha.split("==")[0] in PACOTES]
        try:
            subprocess.run([base, "-m", "venv", str(AMBIENTE)], check=True, capture_output=True)
            subprocess.run([str(python), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *pinos], check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as erro:
            shutil.rmtree(AMBIENTE, ignore_errors=True)
            raise Parou(f"não consegui criar o ambiente: {str(erro.stderr)[-300:]}") from None
    os.execv(str(python), [str(python), "-B", *sys.argv])


# ----------------------------------------------------------------------------------------------------------------------------- os commits

def _git(*argumentos: str) -> str:
    r = subprocess.run(["git", "-C", str(RAIZ), *argumentos], capture_output=True, text=True)
    if r.returncode:
        raise Parou(f"git {argumentos[0]}: {r.stderr.strip()[:200]}")
    return r.stdout.strip()


def no_ar() -> str:
    """O commit da última publicação verde da linha principal."""
    r = subprocess.run(["gh", "run", "list", "--repo", REPO, "--workflow", FLUXO_DA_PUBLICACAO, "--branch", "main", "--status", "success", "--limit", "1",
                        "--json", "headSha"], capture_output=True, text=True)
    achados = json.loads(r.stdout or "[]") if r.returncode == 0 else []
    if not achados:
        raise Parou("não consegui ler no GitHub o commit que está no ar. Passe --ar <commit>")
    return resolver(achados[0]["headSha"])


def resolver(commit: str) -> str:
    """O commit inteiro, buscado no GitHub quando este clone ainda não o tem."""
    for tentativa in (1, 2):
        r = subprocess.run(["git", "-C", str(RAIZ), "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}"], capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout.strip()
        if tentativa == 1:
            _git("fetch", "--quiet", "origin")
    raise Parou(f"não achei o commit {commit}")


def assunto(commit: str) -> str:
    return _git("log", "-1", "--format=%s", commit)


def extrair(commit: str, destino: Path) -> Path:
    """O código do commit, só as pastas que a busca usa."""
    pasta = destino / commit[:12]
    if not pasta.exists():
        provisoria = destino / f".{commit[:12]}"
        provisoria.mkdir(parents=True)
        pacote = subprocess.run(["git", "-C", str(RAIZ), "archive", commit, *PASTAS_DA_VERSAO], capture_output=True)
        if pacote.returncode:
            raise Parou(f"git archive: {pacote.stderr.decode()[:200]}")
        subprocess.run(["tar", "-x", "-C", str(provisoria)], input=pacote.stdout, check=True)
        provisoria.rename(pasta)
    return pasta


# --------------------------------------------------------------------------------------------------------------------------- os processos

def processo(python: str, programa: str, tarefa: dict[str, Any], codigo: Path | None = None, *, mostra: bool = False) -> list[dict[str, Any]]:
    """Roda um programa da bancada em primeiro plano, com a tarefa pela entrada padrão, e devolve as linhas que ele escreveu. Com `mostra`, o que ele conta do
    andamento, pela saída de erro, aparece na hora."""
    limpo = {k: v for k, v in os.environ.items() if not k.startswith(("CONTATO_", "PYTHON"))}
    p = subprocess.Popen([python, "-B", str(AQUI / programa)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=limpo, cwd=codigo or AQUI)
    erros: list[str] = []

    def ouvir() -> None:
        for linha in p.stderr:
            erros.append(linha)
            if mostra and not linha.startswith("PAREI:"):
                print(linha, end="", flush=True)
    ouvinte = threading.Thread(target=ouvir, daemon=True)
    ouvinte.start()
    try:
        with contextlib.suppress(BrokenPipeError):      # o programa que caiu antes de ler a tarefa diz o motivo na saída de erro
            json.dump(tarefa, p.stdin)
            p.stdin.close()
        linhas = [json.loads(linha) for linha in p.stdout if linha.startswith("{")]
        codigo_de_saida = p.wait()
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    ouvinte.join(5)
    if codigo_de_saida:
        motivo = next((e.strip() for e in reversed(erros) if e.startswith("PAREI:")), "")
        raise Parou(motivo.removeprefix("PAREI: ") or f"{programa} terminou com o código {codigo_de_saida}: {''.join(erros[-1:]).strip()[:200]}")
    return linhas


def rodar(codigo: Path, tarefa: dict[str, Any], juntos: int = 1) -> list[dict[str, Any]]:
    """Chama roda.py. Com `juntos`, os pedidos se dividem entre esses processos, cada um com a sua conexão."""
    grupos = [tarefa["pedidos"][i::juntos] for i in range(juntos)] if juntos > 1 else [tarefa["pedidos"]]
    with ThreadPoolExecutor(juntos) as fila:
        partes = list(fila.map(lambda pedidos: processo(sys.executable, "roda.py", {"codigo": str(codigo), **tarefa, "pedidos": pedidos}, codigo), [g for g in grupos if g]))
    return [linha for parte in partes for linha in parte]


class Vetores:
    """Os vetores dos pedidos, calculados uma vez por versão da função do vetor e guardados com o tempo que levaram."""

    def __init__(self) -> None:
        self.prontos: dict[tuple[str, str], dict[str, Any]] = {}

    def dos_pedidos(self, codigo: Path, tarefa: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
        """({resumo do pedido à função: {"resposta", "ms"}}, {número do pedido: resumo})."""
        pedidos = rodar(codigo, {**tarefa, "modo": "eventos"})
        da_versao = (codigo / "carga_mapa" / "sentido" / "sentido.py").read_text(encoding="utf-8")
        faltam = {p["resumo"]: p["evento"] for p in pedidos if (da_versao, p["resumo"]) not in self.prontos}
        if faltam:
            for linha in vetores_de(codigo, {"eventos": faltam}):
                self.prontos[da_versao, linha["resumo"]] = {"resposta": linha["resposta"], "ms": linha["ms"]}
        return {p["resumo"]: self.prontos[da_versao, p["resumo"]] for p in pedidos}, {p["n"]: p["resumo"] for p in pedidos}


def vetores_de(codigo: Path, tarefa: dict[str, Any]) -> list[dict[str, Any]]:
    return processo(PYTHON_DO_MODELO, "vetores.py", {"codigo": str(codigo), **tarefa}, codigo)


# ----------------------------------------------------------------------------------------------------------------------------- os bancos

def url_de(banco: str) -> str:
    return f"{SERVIDOR}/{banco}"


@contextlib.contextmanager
def administrador() -> Iterator[Any]:
    import psycopg
    try:
        con = psycopg.connect(url_de("postgres"), autocommit=True)
    except psycopg.Error as erro:
        raise Parou(f"o Postgres do Mac não respondeu em {SERVIDOR}: rode scripts/postgres_teste.sh iniciar ({type(erro).__name__})") from None
    try:
        yield con
    finally:
        con.close()


def apagar(banco: str) -> None:
    """Só apaga banco que a bancada criou."""
    if not NOME_DA_COPIA.fullmatch(banco):
        raise Parou(f"{banco} não é um banco da bancada")
    with administrador() as con:
        con.execute(f'DROP DATABASE IF EXISTS "{banco}" WITH (FORCE)')


@contextlib.contextmanager
def banco_da_versao(copia: str, codigo: Path, commit: str) -> Iterator[tuple[str, str]]:
    """(o endereço do banco que a versão usa, o que foi preciso fazer nele)."""
    ficha = processo(sys.executable, "roda.py", {"codigo": str(codigo), "modo": "ficha", "banco": url_de(copia), "pedidos": [], "respostas": "", "claude": ""}, codigo)[0]
    if ficha["migracoes_do_codigo"] <= ficha["migracoes_do_banco"] and ficha["modelo_do_codigo"] == ficha["modelo_do_banco"]:
        yield url_de(copia), "a cópia, sem mudança"
        return
    clone = f"{copia}_{commit[:7]}"
    apagar(clone)
    inicio = time.perf_counter()
    with administrador() as con:
        con.execute(f'CREATE DATABASE "{clone}" TEMPLATE "{copia}"')
    try:
        processo(sys.executable, "roda.py", {"codigo": str(codigo), "modo": "migrar", "banco": url_de(clone), "pedidos": [], "respostas": "", "claude": ""}, codigo)
        refeitos = vetores_de(codigo, {"compras": url_de(clone)})[0]
        yield url_de(clone), (f"um clone com {ficha['migracoes_do_codigo'] - ficha['migracoes_do_banco']} migrações novas e {refeitos['gravados']} vetores de compra "
                              f"refeitos, em {time.perf_counter() - inicio:.0f} s")
    finally:
        apagar(clone)
