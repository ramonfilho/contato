"""A vez do Portal: o registro que diz qual leitor do PNCP está pedindo agora e quando ele volta a pedir (14/12/2026).

Por que existe: o leitor lento dos contratos antigos (leitor_lento.py) só pode pedir ao Portal quando os outros leitores
estão parados. O relógio da AWS chama cada leitor na hora dele, e um leitor não enxerga o outro. Este registro é o que
um deixa escrito para o outro ler.

Entrada: o nome do leitor, a hora em que a rodada começou, o tempo máximo da função (limite_s) e, quando o relógio do
leitor é de intervalo fixo, o intervalo em segundos (900 no leitor de 15 minutos, 3600 no de hora em hora).
O que acontece: o leitor grava estado/portal_em_uso/<leitor>.json ao começar a rodada (entrar) e grava de novo ao
terminar, com a hora do fim (sair). Quem quer pedir lê os registros (quem_segura) e não pede em dois casos:
1- a rodada do outro leitor começou e ainda não terminou. A rodada que morreu sem gravar o fim deixa de segurar quando
   passa o tempo máximo da função dela, porque a AWS já a cortou.
2- a rodada seguinte do outro leitor começa em menos de folga_s segundos (o começo anterior mais o intervalo). É isso
   que impede um pedido de 55 segundos de estar no ar quando o outro leitor acorda. A rodada seguinte que já devia ter
   começado e não começou também segura, até 2 intervalos de atraso. Depois disso o relógio do outro leitor está
   parado, e o registro velho deixa de segurar.
Saída: None quando a vez está livre, ou uma frase com o motivo, que vai para o resumo de quem perguntou.

O registro nunca derruba o leitor que o grava: a falha do S3 em entrar e em sair vira uma linha de log, e a rodada
segue. O leitor lento lê o registro que falta de um leitor obrigatório, ou que não abre, como vez ocupada.

O leitor lento também grava a rodada dele (LEITOR_LENTO), pela mesma entrada e saída. Esse registro serve para quem
confere depois, pondo os três arquivos lado a lado. O leitor de 15 minutos e o de hora em hora não leem registro
nenhum e nunca esperam: quem se afasta é sempre o leitor lento.
"""
from __future__ import annotations

import contextlib
import json
import sys
from collections.abc import Callable, Iterator, Mapping
from datetime import datetime, timedelta

from carga_mapa import armazem as arm

PREFIXO = "estado/portal_em_uso/"
LEITOR_DE_15_MINUTOS = "leitor_de_15_minutos"
LEITOR_LENTO = "leitor_lento_contratos"  # ele grava a própria rodada, e nenhum outro leitor espera por ela
INTERVALOS_ATE_O_RELOGIO_PARADO = 2  # sem rodada nova há mais do que isto, o relógio do leitor está desligado


def chave(leitor: str) -> str:
    return f"{PREFIXO}{leitor}.json"


def _avisar(leitor: str, passo: str, erro: Exception) -> None:
    print(json.dumps({"vez_do_portal": leitor, "passo": passo, "erro": f"{type(erro).__name__}: {erro}"},
                     ensure_ascii=False), file=sys.stderr, flush=True)


def entrar(armazem, leitor: str, agora: datetime, limite_s: float, intervalo_s: int | None = None) -> None:
    """Grava que a rodada do leitor começou. A falha do armazém não sobe: a rodada do leitor vale mais que o registro."""
    try:
        arm.gravar_json(armazem, chave(leitor), {
            "leitor": leitor, "comecou": agora.isoformat(timespec="seconds"), "terminou": None,
            "limite_s": int(limite_s), "intervalo_s": intervalo_s})
    except Exception as erro:  # o registro é um aviso para o outro leitor, e nunca derruba quem avisa
        _avisar(leitor, "entrar", erro)


def sair(armazem, leitor: str, agora: datetime) -> None:
    """Grava a hora em que a rodada do leitor terminou, no mesmo registro do começo."""
    try:
        registro = arm.ler_json(armazem, chave(leitor)) or {"leitor": leitor}
        registro["terminou"] = agora.isoformat(timespec="seconds")
        arm.gravar_json(armazem, chave(leitor), registro)
    except Exception as erro:
        _avisar(leitor, "sair", erro)


@contextlib.contextmanager
def do_leitor(armazem, leitor: str, relogio: Callable[[], datetime], limite_s: float,
              intervalo_s: int | None = None) -> Iterator[None]:
    """A rodada inteira do leitor dentro do registro: entra antes do primeiro pedido e sai mesmo quando a rodada cai."""
    entrar(armazem, leitor, relogio(), limite_s, intervalo_s)
    try:
        yield
    finally:
        sair(armazem, leitor, relogio())


def _hora(texto: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(texto)[:19]) if texto else None
    except ValueError:
        return None


def quem_segura(armazem, agora: datetime, folga_s: float, leitores: Mapping[str, bool]) -> str | None:
    """O motivo para não pedir ao Portal agora, ou None com a vez livre.

    leitores diz, para cada nome, se o registro é obrigatório. O leitor obrigatório sem registro segura a vez (ele
    ainda não rodou com este código), e o outro sem registro não segura (o relógio dele pode estar desligado)."""
    for leitor, obrigatorio in leitores.items():
        try:
            registro = arm.ler_json(armazem, chave(leitor))
        except Exception as erro:
            return f"o registro do {leitor} não abriu ({type(erro).__name__})"
        if registro is None:
            if obrigatorio:
                return f"o {leitor} ainda não registrou nenhuma rodada"
            continue
        comecou = _hora(registro.get("comecou"))
        if comecou is None:
            return f"o registro do {leitor} está sem a hora do começo"
        terminou = _hora(registro.get("terminou"))
        em_andamento = terminou is None or terminou < comecou
        if em_andamento and agora < comecou + timedelta(seconds=int(registro.get("limite_s") or 900)):
            return f"o {leitor} está lendo desde {comecou.isoformat(timespec='seconds')}"
        intervalo = registro.get("intervalo_s")
        if not intervalo:
            continue
        proxima = comecou + timedelta(seconds=int(intervalo))
        if agora >= proxima + timedelta(seconds=int(intervalo) * INTERVALOS_ATE_O_RELOGIO_PARADO):
            continue  # o relógio desse leitor está parado
        if agora + timedelta(seconds=folga_s) >= proxima:
            return f"o {leitor} começa às {proxima.isoformat(timespec='seconds')}"
    return None
