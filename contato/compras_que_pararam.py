"""As compras revogadas, anuladas ou suspensas, que não servem de modelo (Decisão 167, 23/12/2026, "167: Não").

Para que serve: o redator escreveria em cima do documento de uma compra que não foi até o fim. Em 31/12/2026, a compra sugerida para "copo descartável
de 200 ml" era a Dispensa 010/2024, revogada.
O que consome: a situação que o Portal Nacional dá (compra_publicada_do_orgao.situacao) e a lista contato/compras_que_pararam.toml, das que pararam e que
ele ainda mostra como "Divulgada". O começo da lista diz como ela cresce.
Quem usa: contato/compras_na_memoria.py (a busca), contato/compras_para_escolher.py (a escolha já feita) e contato/documentos_da_compra.py (a carga).
Como se prova: tests/test_compras_que_pararam.py.
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parent / "compras_que_pararam.toml"
SITUACOES_DO_PORTAL = ("Revogada", "Anulada", "Suspensa")      # como o Portal Nacional as escreve
SITUACOES_DA_LISTA = (*SITUACOES_DO_PORTAL, "Cancelada")       # o Portal de Compras Públicas também diz "Cancelado"
CHAVE = re.compile(r"\d{14}-1-\d{6}/\d{4}")
CAMPOS = {"chave", "nome", "situacao", "desde", "fonte"}


def ler(texto: str) -> dict[str, dict[str, str]]:
    """{chave: bloco}. A linha errada para tudo aqui, e o teste a pega antes de o código ser publicado."""
    saida: dict[str, dict[str, str]] = {}
    for bloco in tomllib.loads(texto).get("compra", []):
        chave = str(bloco.get("chave"))
        if (set(bloco) != CAMPOS or not all(isinstance(v, str) and v.strip() for v in bloco.values()) or not CHAVE.fullmatch(chave)
                or bloco["situacao"] not in SITUACOES_DA_LISTA or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", bloco["desde"]) or chave in saida):
            raise ValueError(f"compras_que_pararam.toml: o bloco da compra {chave} esta errado ou repetido")
        saida[chave] = bloco
    return saida


LISTA = ler(ARQUIVO.read_text(encoding="utf-8"))


def nao_vale(compra: str) -> str:
    """A condição do Postgres que é verdadeira na compra que parou. `compra` é o apelido da tabela compra_publicada_do_orgao na consulta."""
    situacoes, chaves = (", ".join(f"'{v}'" for v in valores) for valores in (SITUACOES_DO_PORTAL, sorted(LISTA)))
    return f"(COALESCE({compra}.situacao IN ({situacoes}), FALSE) OR {compra}.chave_origem = ANY(ARRAY[{chaves}]::text[]))"
