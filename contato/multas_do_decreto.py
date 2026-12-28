"""O menor e o maior valor da multa, lidos do Decreto municipal 1.998/2026 (28/12/2026).

Para que serve: o termo dizia 10% na inexecução total, e o edital e a minuta diziam 30%. Os três leem daqui, e não discordam mais.
Entrada: o art. 7º, § 1º, do decreto, no texto que o sistema guarda por artigo. Ele deixa a multa entre 0,5% e 30% do valor do contrato, na forma do edital, e nenhum artigo fixa outro número
para quem não cumpre o contrato inteiro. Vale o teto, como no edital padrão de Contagem. Saída: os percentuais por escrito, como "30% (trinta por cento)".
Quem usa: contato/regras_por_tipo.py e contato/edital.py. Como se prova: tests/test_multas_do_decreto.py compara cada percentual dos documentos com o artigo dele."""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

ARTIGO = "decreto-1998-2026-art-7-par1-contrato"


@functools.cache
def limites() -> tuple[str, str]:
    """(o piso, o teto), com o número por extenso."""
    linhas = (Path(__file__).parent / "dados" / "exigencias_da_lei_e_dos_decretos.jsonl").read_text(encoding="utf-8").splitlines()
    trecho = next(e["trecho"] for e in map(json.loads, filter(str.strip, linhas)) if e["chave"] == ARTIGO)
    piso, teto = re.findall(r"\d+(?:,\d+)?% \([^)]+\)", trecho)
    return piso, teto


def curto(percentual: str) -> str:
    return percentual.split(" ")[0]


def da_inexecucao_total() -> str:
    return limites()[1]
