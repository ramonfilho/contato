#!/usr/bin/env python3
"""Registra as duas travas do contato (hooks do Claude Code) na configuração de projeto passada como argumento.

Uso:  python3 scripts/registrar_hooks.py <caminho do arquivo de configuração>

As duas travas moram em .claude/hooks/ deste repositório (seção 3 do CLAUDE.md):
- a trava de código na pasta principal (evento PreToolUse, antes de editar), que recusa editar código fora de uma sala;
- a trava de commit (evento Stop, no fim do turno), que devolve o turno à sessão que deixou arquivo sem commit.

O que o programa faz, nesta ordem:
1- Lê o arquivo e para, sem mexer em nada, se ele não existe ou não é JSON válido.
2- Acrescenta só a regra que ainda não existe. Uma regra conta como existente quando algum comando do mesmo evento já
   chama o arquivo do hook, em qualquer caminho. O resto do arquivo fica como está.
3- Antes de gravar, guarda uma cópia ao lado do arquivo, com o sufixo .bak_2026-11-13 (cópia anterior nunca é
   sobrescrita: a nova ganha _2, _3...).
4- Grava por arquivo temporário e troca de uma vez, relê do disco, confere que o JSON é válido e tem as duas regras, e
   imprime o que acrescentou.

Os dois hooks bloqueiam saindo com o código 2, que é também o código do python3 quando o arquivo não existe. Por isso o
programa recusa registrar hook cujo arquivo não está no disco: um caminho errado bloquearia toda edição e todo fim de
turno. O caminho gravado é o da pasta principal do clone, mesmo quando o programa roda de dentro de uma sala.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SUFIXO_COPIA = ".bak_2026-11-13"
MATCHER_EDICAO = "Edit|Write|MultiEdit|NotebookEdit"


def pasta_principal() -> Path:
    """A pasta principal do clone (a que fica na main), achada pelo diretório git comum às salas."""
    raiz = Path(__file__).resolve().parents[1]
    r = subprocess.run(
        ["git", "-C", str(raiz), "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True,
        text=True,
    )
    if r.returncode == 0 and r.stdout.strip():
        return Path(r.stdout.strip()).parent
    return raiz


def regras(principal: Path) -> list[dict]:
    """As duas regras: o evento, o matcher (ou None) e o arquivo do hook."""
    hooks = principal / ".claude" / "hooks"
    return [
        {"evento": "PreToolUse", "matcher": MATCHER_EDICAO, "arquivo": hooks / "codigo_na_principal.py"},
        {"evento": "Stop", "matcher": None, "arquivo": hooks / "commit_pendente.py"},
    ]


def comando(arquivo: Path) -> str:
    return f"python3 {shlex.quote(str(arquivo))}"


def comando_existente(lista: list, nome_arquivo: str) -> str | None:
    """O comando que já chama o hook nesse evento, se houver."""
    for grupo in lista:
        if not isinstance(grupo, dict):
            continue
        for h in grupo.get("hooks") or []:
            cmd = h.get("command", "") if isinstance(h, dict) else ""
            if nome_arquivo in cmd:
                return cmd
    return None


def caminho_copia(arquivo: Path) -> Path:
    copia = arquivo.with_name(arquivo.name + SUFIXO_COPIA)
    n = 2
    while copia.exists():
        copia = arquivo.with_name(f"{arquivo.name}{SUFIXO_COPIA}_{n}")
        n += 1
    return copia


def falha(msg: str) -> int:
    print(f"ERRO: {msg}", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        return falha("passe um argumento, o caminho do arquivo de configuração.")
    arquivo = Path(argv[0]).expanduser()
    if not arquivo.is_file():
        return falha(f"o arquivo {arquivo} não existe. Nada foi mexido.")

    texto = arquivo.read_text(encoding="utf-8")
    try:
        dados = json.loads(texto) if texto.strip() else {}
    except json.JSONDecodeError as e:
        return falha(f"{arquivo} não é JSON válido ({e}). Nada foi mexido.")
    if not isinstance(dados, dict):
        return falha(f"{arquivo} não tem um objeto JSON no topo. Nada foi mexido.")
    ganchos = dados.setdefault("hooks", {})
    if not isinstance(ganchos, dict):
        return falha(f'a chave "hooks" de {arquivo} não é um objeto. Nada foi mexido.')

    acrescentadas, ja_existiam = [], []
    for r in regras(pasta_principal()):
        lista = ganchos.setdefault(r["evento"], [])
        if not isinstance(lista, list):
            return falha(f'o evento {r["evento"]} de {arquivo} não é uma lista. Nada foi mexido.')
        existente = comando_existente(lista, r["arquivo"].name)
        if existente:
            ja_existiam.append((r["evento"], existente))
            continue
        if not r["arquivo"].is_file():
            return falha(f"o hook {r['arquivo']} não existe no disco. Nada foi mexido.")
        grupo = {"hooks": [{"type": "command", "command": comando(r["arquivo"])}]}
        if r["matcher"]:
            grupo = {"matcher": r["matcher"], **grupo}
        lista.append(grupo)
        acrescentadas.append((r["evento"], r["matcher"], grupo["hooks"][0]["command"]))

    for evento, cmd in ja_existiam:
        print(f"Já existia em {evento}, não entrou de novo: {cmd}")
    if not acrescentadas:
        print(f"Nada a acrescentar. {arquivo} ficou intocado.")
        return 0

    novo = json.dumps(dados, indent=2, ensure_ascii=False) + "\n"
    json.loads(novo)

    copia = caminho_copia(arquivo)
    shutil.copy2(arquivo, copia)
    print(f"Cópia guardada em {copia}")

    fd, tmp = tempfile.mkstemp(dir=str(arquivo.parent), prefix=f".{arquivo.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(novo)
        shutil.copymode(arquivo, tmp)
        os.replace(tmp, arquivo)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

    try:
        gravado = json.loads(arquivo.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        shutil.copy2(copia, arquivo)
        return falha(f"o arquivo gravado não é JSON válido ({e}). O original voltou da cópia.")
    faltam = [
        r["arquivo"].name
        for r in regras(pasta_principal())
        if not comando_existente(gravado.get("hooks", {}).get(r["evento"], []), r["arquivo"].name)
    ]
    if faltam:
        shutil.copy2(copia, arquivo)
        return falha(f"a conferência não achou {', '.join(faltam)} no arquivo gravado. O original voltou da cópia.")

    for evento, matcher, cmd in acrescentadas:
        onde = f"{evento} (matcher {matcher})" if matcher else evento
        print(f"Acrescentado em {onde}: {cmd}")
    print(f"Conferido: {arquivo} é JSON válido e tem as duas regras.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
