"""A chamada do modelo pela assinatura, no Mac, para os ensaios do redator. Não usa a chave paga.

Entrada: o mesmo pedido que o redator faria pela chave paga (sistema, entrada, tarefa). O que acontece: o programa claude responde sem ferramenta, sem ajuste da
pessoa e numa pasta vazia, no máximo 5 ao mesmo tempo. Cada resposta fica guardada num arquivo com o tempo e os tokens, e o mesmo pedido não sai duas vezes: o
ensaio cortado no meio recomeça do princípio e só chama o que ainda não foi respondido.
Reprise: com as respostas guardadas, o documento corre de novo sem chamar ninguém, e cada resposta demora o que demorou (dividido por `acelera`). É assim que se
mede o tempo do botão com 5 ou com 8 chamadas juntas, mesmo quando o ensaio foi cortado em pedaços.
Quem usa: scripts/redator/ensaio_no_mac.py e scripts/redator/mede_leitura.py.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from contato import modelo, redator

VAGAS = threading.Semaphore(int(os.environ.get("REDATOR_JUNTAS", "5")))         # chamadas ao mesmo tempo. Com o Mac cheio, REDATOR_JUNTAS=3
DURAM = {"redacao_le": 22, "redacao_corrige": 16, "redacao_completa": 18, "redacao_le_o_fim": 30}      # segundos que cada tarefa costuma levar no Mac. As outras, 38


class Pausa(Exception):
    """Acabou o tempo desta rodada. As respostas que já vieram estão no disco."""


class PelaAssinatura:
    def __init__(self, ate: float, guardadas: Path, *, acelera: float | None = None, trocado: tuple[str, str] | None = None, so_a: str | None = None):
        """`trocado` põe outro (modelo, esforço) no lugar do que o redator usa, em todas as tarefas ou só na tarefa `so_a`. Serve para comparar."""
        self.ate, self.guardadas, self.acelera, self.trocado, self.so_a = ate, guardadas, acelera, trocado, so_a
        self.vazia = tempfile.mkdtemp()
        guardadas.mkdir(parents=True, exist_ok=True)

    def escrever(self, sistema: str, entrada: str, *, tarefa: str) -> redator.Resposta:
        qual, esforco = self.trocado if self.trocado and self.so_a in (None, tarefa) else redator.modelo_da(tarefa)
        arquivo = self.guardadas / (hashlib.sha256(f"{qual}\x00{esforco}\x00{sistema}\x00{entrada}".encode()).hexdigest()[:24] + ".json")
        if not arquivo.exists():
            if self.acelera is not None:
                raise Pausa
            self._chamar(qual, esforco, sistema, entrada, tarefa, arquivo)
        d = json.loads(arquivo.read_text(encoding="utf-8"))
        if self.acelera is not None:
            time.sleep(d["segundos"] / self.acelera)
        return redator.Resposta(d["texto"], modelo.Uso(**d["uso"]), d["segundos"])

    def _chamar(self, qual: str, esforco: str, sistema: str, entrada: str, tarefa: str, arquivo: Path) -> None:
        with VAGAS:
            resta = self.ate - time.monotonic()
            if resta < DURAM.get(tarefa, 38):       # não daria tempo, e a chamada cortada se perde
                raise Pausa
            inicio = time.monotonic()
            ambiente = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "ANTHROPIC_API_KEY"))}
            if tarefa in redator.SEM_PENSAR:
                ambiente["MAX_THINKING_TOKENS"] = "0"
            try:
                r = subprocess.run(["claude", "-p", "--model", qual, "--effort", esforco, "--system-prompt", sistema, "--tools", "", "--setting-sources", "",
                                    "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence", "--output-format", "json"],
                                   input=entrada, capture_output=True, text=True, timeout=resta, cwd=self.vazia, env=ambiente, check=False)
            except subprocess.TimeoutExpired:
                raise Pausa from None
            segundos = time.monotonic() - inicio
        try:
            dados = json.loads(r.stdout)
        except ValueError:
            raise redator.ServicoForaDoAr(f"claude saiu com {r.returncode}: {(r.stderr or r.stdout)[-200:]}") from None
        if dados.get("is_error") or not dados.get("result"):
            raise redator.ServicoForaDoAr(str(dados.get("result"))[:200])
        u = dados.get("usage") or {}
        # o programa claude grava o cache de 1 hora. A chave paga usa o de 5 minutos, e é ele que entra na conta do custo
        uso = {"entrada": u.get("input_tokens", 0), "saida": u.get("output_tokens", 0), "cache_lidos": u.get("cache_read_input_tokens", 0),
               "cache_escritos_5m": u.get("cache_creation_input_tokens", 0), "cache_escritos_1h": 0}
        provisorio = arquivo.with_suffix(f".{threading.get_ident()}")
        provisorio.write_text(json.dumps({"tarefa": tarefa, "modelo": qual, "esforco": esforco, "segundos": round(segundos, 1), "uso": uso, "texto": dados["result"]},
                                         ensure_ascii=False), encoding="utf-8")
        provisorio.replace(arquivo)
