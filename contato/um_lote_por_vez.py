"""A trava da carga feita à mão: um lote por vez no banco (13/12/2026).

Entrada: o programa que chama a função do banco (ou a da migração) pelo aws lambda invoke, a partir do Mac. São os
quatro programas de carga em ondas de analises/ (tce_mg_carga_em_ondas.py, tce_mg_comparacao_em_ondas.py,
recalculo_marcas_em_ondas.py e recalculo_dos_termos_novos.py) e o DestinoLambda de contato/tce_mg.py.
O que acontece, em duas partes:
1- a opção de paralelismo de cada programa (--trabalhadores, --simultaneas ou --pistas) tem o tipo um_so, que aceita
   1 e recusa qualquer outro número, e o programa para antes da primeira chamada, com a mensagem que diz o motivo.
2- cada chamada passa por a_vez(), que pega uma trava de arquivo (flock) antes de chamar e solta quando a resposta
   chega. A trava vale entre as linhas de execução do mesmo programa e entre programas diferentes do mesmo usuário do
   Mac, então dois lotes nunca estão no banco ao mesmo tempo, mesmo com dois programas abertos em duas janelas. O
   segundo espera a vez, sem erro.
Saída: nada além da ordem das chamadas.

O motivo: em 12/12/2026, entre 13:25 e 14:55, oito cadeias de 500 linhas ao mesmo tempo levaram o banco contato-venda
(1 GB de memória) a 16 conexões e 58 MB livres, e ele reiniciou às 14:56. A rotina agendada usa de 1 a 4 conexões.
Cada chamada simultânea acorda uma cópia da função, cada cópia abre uma conexão, e a cópia parada segura a conexão
por alguns minutos (em 11/12/2026 às 19:00 o banco tinha 9 conexões abertas com só 2 chamadas em andamento).

A segunda defesa mora no próprio banco: o usuário da função tem teto de 10 conexões (TETO_DE_CONEXOES, em
carga_mapa/permissoes.py). Esta trava só vale para o que roda no Mac de um usuário. O arquivo da trava fica em
~/.cache/contato/carga_a_mao.trava (ou no caminho da variável CONTATO_TRAVA_DA_CARGA_A_MAO), e na pasta temporária
quando a pasta do usuário não aceita escrita.
"""
from __future__ import annotations

import argparse
import fcntl
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

LOTES_AO_MESMO_TEMPO = 1
VARIAVEL_DA_TRAVA = "CONTATO_TRAVA_DA_CARGA_A_MAO"
NOME_DA_TRAVA = "carga_a_mao.trava"


def um_so(texto: str) -> int:
    """O tipo da opção de paralelismo dos programas de carga à mão: aceita 1 e recusa qualquer outro número."""
    pedido = int(texto)
    if pedido != LOTES_AO_MESMO_TEMPO:
        raise argparse.ArgumentTypeError(
            f"a carga feita a mao roda um lote por vez, e o pedido foi de {pedido}. Em 12/12/2026 oito cadeias ao "
            "mesmo tempo levaram o banco a 16 conexoes e ao reinicio (contato/um_lote_por_vez.py)"
        )
    return pedido


def caminho_da_trava() -> Path:
    """O arquivo da trava: o da variável, o da pasta do usuário, ou o da pasta temporária quando a outra não abre."""
    da_variavel = os.environ.get(VARIAVEL_DA_TRAVA)
    if da_variavel:
        return Path(da_variavel)
    pasta = Path.home() / ".cache" / "contato"
    try:
        pasta.mkdir(parents=True, exist_ok=True)
        if os.access(pasta, os.W_OK):
            return pasta / NOME_DA_TRAVA
    except OSError:
        pass
    return Path(tempfile.gettempdir()) / f"contato_{NOME_DA_TRAVA}"


@contextmanager
def a_vez(caminho: Path | None = None) -> Iterator[None]:
    """Segura a vez enquanto uma chamada está no banco. Quem chega depois espera aqui, em qualquer programa."""
    with open(caminho or caminho_da_trava(), "a", encoding="utf-8") as arquivo:
        fcntl.flock(arquivo, fcntl.LOCK_EX)
        yield
        # Fechar o arquivo solta a trava, inclusive quando a chamada termina em erro.
