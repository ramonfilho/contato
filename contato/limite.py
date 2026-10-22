"""Portão do gestor de limite (CLAUDE.md global, 15/10/2026): nenhuma chamada de modelo sai deste pacote
sem passar antes por `python3 ~/.claude/limite/limite.py status`.

O gestor lê o cache do app CotaClaude sem gastar token e imprime um JSON com a situação: `ok`, `acima`
(a janela de 5 horas ou o teto de 20% do semanal por dia útil estourou) ou `sem_leitura`. Só `ok`
libera a chamada.

    from contato import limite
    pode, motivo = limite.pode_chamar_modelo("mensagem")
    if not pode:
        ...  # o job pula a chamada e grava o motivo em runs.erro

Hoje nenhum job chama modelo. O gateway da tarefa 4.6 (contato/modelo.py) chama esta função antes de
toda requisição. Fora do Mac (o servidor da fase 2) o gestor não existe, e o portão responde "não"
até ele decidir como o servidor consulta a cota: fechar na dúvida é o padrão.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

CAMINHO = Path("~/.claude/limite/limite.py").expanduser()
PYTHON_DO_SISTEMA = "python3"
TEMPO_MAXIMO_S = 20


def status(caminho: Path = CAMINHO) -> dict:
    """Roda `python3 limite.py status` e devolve o JSON. Levanta RuntimeError quando não dá para ler."""
    caminho = Path(caminho).expanduser()
    if not caminho.exists():
        raise RuntimeError(f"gestor de limite nao encontrado em {caminho}")
    try:
        proc = subprocess.run(
            [PYTHON_DO_SISTEMA, str(caminho), "status"],
            capture_output=True,
            text=True,
            check=False,
            timeout=TEMPO_MAXIMO_S,
        )
    except (OSError, subprocess.TimeoutExpired) as erro:
        raise RuntimeError(f"gestor de limite nao respondeu: {erro}") from erro
    if proc.returncode != 0:
        raise RuntimeError(f"gestor de limite saiu com codigo {proc.returncode}: {proc.stderr.strip()[:300]}")
    try:
        dados = json.loads(proc.stdout)
    except json.JSONDecodeError as erro:
        raise RuntimeError(f"gestor de limite devolveu algo que nao e JSON: {proc.stdout.strip()[:200]}") from erro
    if not isinstance(dados, dict) or "situacao" not in dados:
        raise RuntimeError(f"gestor de limite sem o campo situacao: {proc.stdout.strip()[:200]}")
    return dados


def pode_chamar_modelo(origem: str = "job", caminho: Path = CAMINHO) -> tuple[bool, str]:
    """(True, "") quando a situação é ok. (False, motivo) em qualquer outro caso, inclusive sem gestor."""
    try:
        dados = status(caminho)
    except RuntimeError as erro:
        return False, f"[{origem}] {erro}"
    situacao = str(dados.get("situacao"))
    if situacao == "ok":
        return True, ""
    motivo = str(dados.get("motivo") or "").strip() or f"situacao {situacao}"
    return False, f"[{origem}] limite: {motivo}"
