"""Gera a lista de exigências que vêm de decisões dos tribunais de contas (item 0.1.5, 19/12/2026).

Para que serve: dizer, em uma frase por decisão, o erro que o tribunal apontou e que o documento da compra precisa evitar. Quem usa
é a conferência dos documentos (item 6.1), que mostra o erro com a decisão que o apontou, ao lado das exigências da lei e dos decretos.
Entrada: analises/dados/exigencias_das_decisoes/decisoes_rotuladas_por_modelo.jsonl, as decisões do TCE-MG e do TCU cuja
causa o modelo deu (Sonnet 5.5, em 19 e 20/12/2026) e que viraram exigência (as que saíram estão em decisoes_fora_da_lista.jsonl, com o motivo), tiradas da tabela decisao_do_tribunal (item 0.1.8). A decisão que teve a causa dada por regra fica de fora.
As frases e o documento de cada causa estão em contato/frases_das_decisoes.py, escritos um a um no código por modelo.
Regra de 23/12/2026 (Decisão 165 do Ramon): a lista segue o texto da decisão. Sai a exigência cujo ponto o tribunal julgou improcedente, conferido
no texto completo. A de defeito que a prefeitura corrigiu antes do julgamento fica (Decisão 168: "168 SIM"). O documento vem do defeito de que
a frase fala. Por isso causa_id da entrada continua a classe antiga e pode diferir da que
contato/rotulos_das_decisoes.py grava no banco: aquela é a classe da decisão, e uma decisão trata de vários pontos. A classe da entrada só
escolhe o documento, e não vai para a lista nem para o banco.
Desde 23/12/2026 (Decisão 192 do Ramon) entram também 19 decisões com a frase conferida no texto completo. Na entrada, só elas têm dois campos a mais:
trecho_do_texto_completo, a passagem que sustenta a frase, e detalhe, a observação (decisão provisória, recurso, lei antiga). Os dois ficam no
arquivo de entrada e não vão para a lista nem para o banco. O trecho da lista continua sendo o da ementa ou do enunciado, que pode dizer menos que a frase.
O que acontece: monta uma linha por decisão com o trecho literal da ementa ou do enunciado (até três passagens, separadas por "(...)", cada uma copiada da ementa), o link da decisão e o tribunal. O artigo só
entra quando a decisão o cita, copiado como ela cita, e o que é da Lei 8.666/1993 sai marcado como lei antiga.
Saída: contato/dados/exigencias_das_decisoes.jsonl, que o carregador (contato/exigencias_da_compra.py) grava no banco.
Como se prova: tests/test_exigencias_das_decisoes.py regera o arquivo e compara byte a byte, e confere as contagens por tribunal e por causa.
Uso: python -m contato.exigencias_das_decisoes [--decisoes ARQ] [--lista ARQ]
"""
from __future__ import annotations

import argparse
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from contato.frases_das_decisoes import CLASSE_DOCUMENTO, DOCUMENTO_DA_DECISAO, FRASES

DECISOES = Path(__file__).parent.parent / "analises" / "dados" / "exigencias_das_decisoes" / "decisoes_rotuladas_por_modelo.jsonl"
FORA = DECISOES.parent / "decisoes_fora_da_lista.jsonl"
LISTA = Path(__file__).parent / "dados" / "exigencias_das_decisoes.jsonl"
NAO_CITADO = "não citado"
_NORMA = {"TCE-MG": "decisao_tce_mg", "TCU": "decisao_tcu"}
_DISPOSITIVO = {"TCE-MG": "ementa", "TCU": "enunciado do Informativo"}


def _artigo(texto: str) -> str:
    texto = texto.strip()
    if not texto:
        return NAO_CITADO
    return texto + " (Lei 8.666/1993, lei antiga)" if "8.666" in texto else texto


def _numero_e_ano(decisao: dict[str, Any]) -> tuple[int, int]:
    if decisao["tribunal"] == "TCU":
        achou = re.search(r"(\d+)/(\d{4})", decisao["numero"])
        if not achou:
            raise ValueError(f"acórdão sem número e ano: {decisao['numero']}")
        return int(achou.group(1)), int(achou.group(2))
    achou = re.search(r"\d+", decisao["numero"])
    if not achou:
        raise ValueError(f"processo sem número: {decisao['numero']}")
    return int(achou.group()), int(decisao["data"][:4])


def montar(decisoes: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Uma exigência por decisão, na ordem recebida. Decisão sem frase escolhida ou sem trecho recusa a lista inteira."""
    lista = []
    for d in decisoes:
        chave_frase = (d["tribunal"], d["numero"], d["chave"])
        if chave_frase not in FRASES:
            raise ValueError(f"sem frase escolhida: {chave_frase}")
        if not d["trecho"].strip():
            raise ValueError(f"decisão sem trecho: {chave_frase}")
        frase, quando, condicao = FRASES[chave_frase]
        numero, ano = _numero_e_ano(d)
        prefixo = "decisao-tce-mg-" if d["tribunal"] == "TCE-MG" else "decisao-tcu-"
        chave = f"{prefixo}{numero}-{d['chave']}" if d["tribunal"] == "TCE-MG" else f"{prefixo}{numero}-{ano}-{d['chave']}"
        lista.append({
            "chave": chave, "documento": DOCUMENTO_DA_DECISAO.get(chave_frase, CLASSE_DOCUMENTO[d["causa_id"]]), "exigencia": frase, "norma": _NORMA[d["tribunal"]],
            "numero": numero, "ano": ano, "artigo": _artigo(d["artigo"]), "dispositivo": _DISPOSITIVO[d["tribunal"]],
            "trecho": d["trecho"], "trecho_do_comando": None, "quando_se_aplica": quando,
            "condicao": None if quando == "sempre" else condicao, "conferencia": "pessoa", "link": d["link"],
            "tribunal": d["tribunal"],
        })
    sobra = set(FRASES) - {(d["tribunal"], d["numero"], d["chave"]) for d in decisoes}
    if sobra:
        raise ValueError(f"frase sem decisão: {sorted(sobra)[:3]}")
    return lista


def ler_decisoes(caminho: Path = DECISOES) -> list[dict[str, Any]]:
    return [json.loads(t) for t in caminho.read_text(encoding="utf-8").split("\n") if t.strip()]


def em_jsonl(lista: Sequence[dict[str, Any]]) -> str:
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in lista)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--decisoes", type=Path, default=DECISOES)
    ap.add_argument("--lista", type=Path, default=LISTA)
    a = ap.parse_args(argv)
    lista = montar(ler_decisoes(a.decisoes))
    a.lista.write_text(em_jsonl(lista), encoding="utf-8")
    print(f"{len(lista)} exigências gravadas em {a.lista}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
