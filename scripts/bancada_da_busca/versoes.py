"""As versões que a bancada mede: o commit que está no ar, a pasta de cada um, o banco de cada um e os processos que os rodam.

Entrada: os commits e a cópia da base.
O que acontece:
- no_ar() lê no GitHub o commit da última publicação verde. A AWS não é consultada.
- extrair() põe o código do commit numa pasta temporária, sem mexer em nenhuma cópia de trabalho do repositório.
- ficha_da_versao() diz se a versão roda na cópia da base como ela está. A que tem migração nova, ou outro modelo de vetores, ganha um clone só dela
  (montar_clone), migrado e com os vetores refeitos como a publicação faria, e o clone é apagado no fim. A cópia nunca muda.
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
PROCESSOS = 2                                                        # cada um faz 3 perguntas ao modelo ao mesmo tempo
ESPERAS_JUNTAS = 8                                                   # na repetição com espera quase tudo é sono, e cada processo faz um pedido de cada vez
ESPERA_A_COPIA_S = 12                                                # cada tentativa de clonar já espera 5 segundos dentro do Postgres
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


def faltam_nele(commit: str, do_ar: str) -> int:
    """Quantos commits que já estão no ar o commit medido não tem. O que sobe é o pacote junto com eles, e sem eles a diferença medida pode não ser do pacote."""
    return int(_git("rev-list", "--count", f"{commit}..{do_ar}"))


def da_bancada() -> str:
    """A versão da própria bancada, para o arquivo da medida dizer quem mediu."""
    commit = _git("log", "-1", "--format=%h", "--", "scripts/bancada_da_busca")
    return f"commit {commit}" + (", com mudança ainda não gravada" if _git("status", "--porcelain", "--", "scripts/bancada_da_busca") else "")


def mesma_funcao_do_vetor(a: str, b: str) -> bool:
    return a == b or not _git("diff", "--name-only", a, b, "--", "carga_mapa/sentido", "carga_mapa/terraform/compras_sentido.tf")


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
        # a última linha de um erro qualquer pode trazer o pedido. Só o nome do erro sai
        raise Parou(motivo.removeprefix("PAREI: ") or f"{programa} terminou com o código {codigo_de_saida} ({''.join(erros[-1:]).split(':')[0].strip()[:60] or 'sem mensagem'})")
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


def ficha_da_versao(copia: str, codigo: Path) -> dict[str, Any]:
    """As migrações e o modelo de vetores que a versão espera, e os que a cópia tem."""
    return processo(sys.executable, "roda.py", {"codigo": str(codigo), "modo": "ficha", "banco": url_de(copia), "pedidos": [], "respostas": "", "claude": ""}, codigo)[0]


def migracoes_novas(ficha: dict[str, Any]) -> int:
    """Quantas migrações a versão traz que a cópia não tem. A que repete o número de outra que já está no banco não roda, nem aqui nem na publicação."""
    do_banco = dict(ficha["migracoes_do_banco"])
    repetidas = [numero for numero, nome in ficha["migracoes_do_codigo"] if do_banco.get(numero, nome) != nome]
    if repetidas:
        raise Parou(f"a versão traz a migração {repetidas[0]:04d} com um nome, e a base já tem outra com esse número. Ela não rodaria na publicação: renumere antes de medir")
    return sum(numero not in do_banco for numero, _ in ficha["migracoes_do_codigo"])


def precisa_de_clone(ficha: dict[str, Any]) -> bool:
    return migracoes_novas(ficha) > 0 or ficha["modelo_do_codigo"] != ficha["modelo_do_banco"]


def _clonar(con: Any, copia: str, clone: str) -> None:
    """O Postgres não clona um banco em que outro programa está ligado. Em 24/12/2026 outro agente lia a cópia nessa hora, e a medida caiu sem dizer o motivo."""
    import psycopg
    ate = time.monotonic() + ESPERA_A_COPIA_S
    while True:
        try:
            con.execute(f'CREATE DATABASE "{clone}" TEMPLATE "{copia}"')
            return
        except psycopg.errors.ObjectInUse:
            if time.monotonic() >= ate:
                raise Parou(f"outro programa está ligado à cópia {copia}, e o clone que a versão medida pede não nasce enquanto isso. Chame de novo o mesmo comando quando ele acabar") from None


def montar_clone(copia: str, codigo: Path, commit: str, sem_vetor_no_ar: list[str]) -> dict[str, Any]:
    """Um clone da cópia só para a versão, migrado e com os vetores que ela pede, menos os das compras que no ar ainda não têm. Quem mede apaga no fim."""
    import psycopg

    from scripts.bancada_da_busca import copia as copia_da_base
    clone = f"{copia}_{commit[:7]}"
    apagar(clone)
    with administrador() as con:
        _clonar(con, copia, clone)
    processo(sys.executable, "roda.py", {"codigo": str(codigo), "modo": "migrar", "banco": url_de(clone), "pedidos": [], "respostas": "", "claude": ""}, codigo)
    feitos = vetores_de(codigo, {"compras": url_de(clone), "segundos": 3600, "menos": sem_vetor_no_ar})[0]["gravados"]
    with psycopg.connect(url_de(clone), autocommit=True) as con:
        copia_da_base.arrumar(con)
    return {"banco": clone, "vetores_refeitos": feitos}
