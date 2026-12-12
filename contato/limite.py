"""Portão do gestor de limite (CLAUDE.md global, 15/10/2026): nenhuma chamada de modelo sai deste pacote
sem passar antes por `python3 ~/.claude/limite/limite.py status`.

O gestor lê o cache do app CotaClaude sem gastar token e imprime um JSON com a situação: `ok`, `acima`
(a janela de 5 horas ou o teto de 20% do semanal por dia útil estourou) ou `sem_leitura`. Só `ok`
libera a chamada.

    from contato import limite
    pode, motivo = limite.pode_chamar_modelo("mensagem")
    if not pode:
        ...  # o job pula a chamada e grava o motivo em historico_de_execucao_dos_programas_com_custo_e_erro.erro

O gateway de modelo (contato/modelo.py, tarefa 4.6) chama esta função antes de toda requisição. Fora do Mac e fora da
Lambda o gestor não existe, e o portão responde "não": fechar na dúvida é o padrão.

Na Lambda (tarefa 3 da captação, bloqueio 1 do plano de 06/11/2026) o gestor do Mac não existe e mediria a conta errada,
porque a Lambda usa a chave de API cobrada por token. Ali o portão é o interruptor portao_modelo: quando a variável
AWS_LAMBDA_FUNCTION_NAME existe, ele lê o parâmetro /contato/<instancia>/portao_modelo do Parameter Store, com a
instância em CONTATO_INSTANCIA. Só o valor `liberado` deixa passar. Qualquer outro valor, parâmetro ausente, instância
desconhecida ou falha de leitura responde "não". Parar todas as chamadas da nuvem vira trocar o parâmetro para
`parado`, sem implantar código. O parâmetro é lido a cada chamada, sem cache, para a troca valer na hora.
"""
from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

from contato import nuvem
from contato.config import INSTANCIAS

CAMINHO = Path("~/.claude/limite/limite.py").expanduser()
PYTHON_DO_SISTEMA = "python3"
TEMPO_MAXIMO_S = 20
PARAMETRO_PORTAO = "portao_modelo"
LIBERADO = "liberado"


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


def portao_da_lambda(
    origem: str = "job",
    *,
    ambiente: Mapping[str, str] | None = None,
    leitor: Callable[[str], str] | None = None,
) -> tuple[bool, str]:
    """O interruptor da nuvem: (True, "") só com o parâmetro /contato/<instancia>/portao_modelo em `liberado`."""
    ambiente = os.environ if ambiente is None else ambiente
    instancia = str(ambiente.get("CONTATO_INSTANCIA") or "")
    if instancia not in INSTANCIAS:
        return False, f"[{origem}] portao_modelo: CONTATO_INSTANCIA ausente ou desconhecida ({instancia!r})"
    nome = nuvem.nome_parametro(instancia, PARAMETRO_PORTAO)
    try:
        valor = (leitor or nuvem.ler_parametro)(nome)
    except Exception as erro:  # noqa: BLE001 - parâmetro ausente, sem permissão ou sem rede: fecha
        return False, f"[{origem}] portao_modelo: {nome} nao lido ({type(erro).__name__})"
    if str(valor).strip() == LIBERADO:
        return True, ""
    return False, f"[{origem}] portao_modelo: {nome} esta em {str(valor).strip()[:40]!r}"


def pode_chamar_modelo(
    origem: str = "job",
    caminho: Path = CAMINHO,
    *,
    ambiente: Mapping[str, str] | None = None,
    leitor: Callable[[str], str] | None = None,
) -> tuple[bool, str]:
    """(True, "") quando a situação é ok. (False, motivo) em qualquer outro caso, inclusive sem gestor.

    Na Lambda a resposta vem do interruptor portao_modelo, e o gestor do Mac nem é procurado."""
    if nuvem.na_lambda(ambiente):
        return portao_da_lambda(origem, ambiente=ambiente, leitor=leitor)
    try:
        dados = status(caminho)
    except RuntimeError as erro:
        return False, f"[{origem}] {erro}"
    situacao = str(dados.get("situacao"))
    if situacao == "ok":
        return True, ""
    motivo = str(dados.get("motivo") or "").strip() or f"situacao {situacao}"
    return False, f"[{origem}] limite: {motivo}"
