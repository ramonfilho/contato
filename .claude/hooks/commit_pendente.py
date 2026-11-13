#!/usr/bin/env python3
"""Stop do Claude Code: segura o fim do turno quando a sessão editou arquivo de um clone do contato e deixou sem commit.

É a trava do "código sem commit é proibido" (regra 4 da seção 1 do escritorio.md, 02/11/2026) e do commit automático
do padrão da Bring Data, trazido em 13/11/2026. Ela só olha os arquivos que ESTA sessão editou (Edit, Write,
MultiEdit e NotebookEdit no transcript), para não segurar uma sessão pelo trabalho em andamento de outra.

Entrada: o JSON do Claude Code no stdin (transcript_path e stop_hook_active).
Saída: código 2 com a lista no stderr, que devolve o turno à sessão uma vez, ou 0.
Limite conhecido: arquivo criado por comando de shell (cp, sed, python) não aparece no transcript como edição.
"""
import json
import os
import re
import subprocess
import sys

FERRAMENTAS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
ORIGEM_CONTATO = re.compile(r"[:/]ramonfilho/contato(\.git)?$")


def arquivos_editados(transcript):
    """Caminhos que as ferramentas de edição tocaram, na ordem, sem repetir."""
    vistos = []
    try:
        linhas = open(transcript, encoding="utf-8", errors="ignore")
    except OSError:
        return vistos
    with linhas:
        for linha in linhas:
            if '"tool_use"' not in linha:
                continue
            try:
                conteudo = (json.loads(linha).get("message") or {}).get("content") or []
            except ValueError:
                continue
            for item in conteudo if isinstance(conteudo, list) else []:
                if isinstance(item, dict) and item.get("type") == "tool_use" and item.get("name") in FERRAMENTAS:
                    entrada = item.get("input") or {}
                    caminho = entrada.get("file_path") or entrada.get("notebook_path")
                    if caminho and caminho not in vistos:
                        vistos.append(caminho)
    return vistos


def _git(pasta, *args):
    r = subprocess.run(["git", "-C", pasta, *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def pendentes(caminhos):
    """Os caminhos que moram num clone do contato e ainda têm mudança sem commit."""
    faltam = []
    for caminho in caminhos:
        pasta = os.path.dirname(caminho)
        if not os.path.isdir(pasta):
            continue
        raiz = _git(pasta, "rev-parse", "--show-toplevel")
        if not raiz or not ORIGEM_CONTATO.search(_git(raiz, "config", "--get", "remote.origin.url")):
            continue
        if _git(raiz, "status", "--porcelain", "--", caminho):
            faltam.append(caminho)
    return faltam


def main():
    try:
        dados = json.load(sys.stdin)
    except ValueError:
        return 0
    if dados.get("stop_hook_active"):
        return 0
    faltam = pendentes(arquivos_editados(dados.get("transcript_path") or ""))
    if not faltam:
        return 0
    print("Código sem commit no contato (regra 4 da seção 1 do escritorio.md):", file=sys.stderr)
    for caminho in faltam:
        print(f"   {caminho}", file=sys.stderr)
    print("Feche na sala com: bash scripts/feature-finish.sh \"mensagem\", ou faça o commit no ramo antes de encerrar.",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
