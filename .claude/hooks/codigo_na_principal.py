#!/usr/bin/env python3
"""PreToolUse do Claude Code: recusa editar código na pasta principal do contato e manda abrir uma sala.

Porte do bring_data/.claude/hooks/block-feature-edit-on-main.sh (29/06/2026), trazido em 13/11/2026. Na Bring Data a
trava valia quando a pasta principal estava na main. No contato ela vale sempre, porque a pasta principal fica na main
e código novo nasce numa sala aberta pelo scripts/feature-start.sh.

Entrada: o JSON do Claude Code no stdin (tool_input.file_path ou notebook_path).
Saída: código 2 com o motivo no stderr, que bloqueia a edição, ou 0, que deixa passar. Doc e markdown passam.
"""
import json
import os
import sys

PRINCIPAL = os.environ.get("CONTATO_PRINCIPAL", "/Users/ramonmoreira/Desktop/bring_data/contato")
PASTAS_DE_CODIGO = ("contato/", "tests/", "scripts/", "instancias/", "launchd/", ".github/", ".githooks/",
                    "carga_mapa/", "analises/")


def caminho_bloqueado(caminho, principal=PRINCIPAL):
    """Devolve o caminho relativo quando o arquivo é código da pasta principal, ou None."""
    if not caminho:
        return None
    alvo = os.path.realpath(os.path.abspath(caminho))
    raiz = os.path.realpath(principal)
    if not alvo.startswith(raiz + os.sep):
        return None
    rel = os.path.relpath(alvo, raiz)
    return rel if rel.startswith(PASTAS_DE_CODIGO) else None


def main():
    try:
        dados = json.load(sys.stdin)
    except ValueError:
        return 0
    entrada = dados.get("tool_input") or {}
    rel = caminho_bloqueado(entrada.get("file_path") or entrada.get("notebook_path") or "")
    if rel:
        print(f"BLOQUEADO: '{rel}' é código na pasta principal do contato.", file=sys.stderr)
        print("   Abra uma sala antes: bash scripts/feature-start.sh <ramo>", file=sys.stderr)
        print("   E feche com: bash scripts/feature-finish.sh \"mensagem\" (commit, testes, PR e merge)", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
