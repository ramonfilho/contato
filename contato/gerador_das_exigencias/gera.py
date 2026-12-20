"""Monta a lista de exigências. Uso: python -m contato.gerador_das_exigencias.gera [--lista ARQ] [--artigos ARQ] [--normas ARQ]"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from contato.gerador_das_exigencias.dispositivos import dispositivos
from contato.gerador_das_exigencias.spec_dec import DECRETOS
from contato.gerador_das_exigencias.spec_lei import LEI
from contato.gerador_das_exigencias.spec_novas import NOVAS

RAIZ = Path(__file__).resolve().parents[2]
NORMAS = RAIZ / "analises" / "dados" / "gerador_das_exigencias" / "normas_por_artigo.jsonl"
LISTA = RAIZ / "contato" / "dados" / "exigencias_da_lei_e_dos_decretos.jsonl"
ARTIGOS_CITADOS = RAIZ / "tests" / "fixtures" / "artigos_citados_na_lista_de_exigencias.jsonl"
_NOTA = re.compile(r"\s*(\((Incluíd|Redação|Regulamento|Vide|Vigência|Promulgação)[^)]*\)|Vigência|Regulamento)\s*\.?\s*$")


def _limpa(t: str) -> str:
    while True:
        n = _NOTA.sub("", t)
        if n == t:
            return t
        t = n


def _slug(d: str) -> str:
    return d.lower().replace("§ ", "par").replace("º", "").replace("parágrafo único", "paru").replace(", ", "-").replace("ç", "c")


def montar(normas: Path = NORMAS) -> tuple[list[dict], list[dict]]:
    """Devolve (a lista de exigências, os artigos citados com o texto que vale)."""
    registros = [json.loads(linha) for linha in normas.read_text(encoding="utf-8").splitlines() if linha.strip()]
    vale: dict = {}
    for r in registros:
        k = (r["numero"], r["ano"], r["artigo"])
        if k in vale:
            # nos artigos repetidos, vale a linha com a redação dada pelo decreto que alterou (conferido no original)
            if "Redação dada" in vale[k]["texto"] and "Redação dada" not in r["texto"]:
                continue
        vale[k] = r
    saida, usados = [], {}
    for e in [dict(numero=14133, ano=2021, **r) for r in LEI] + DECRETOS + NOVAS:
        k = (e["numero"], e["ano"], e["artigo"])
        r = vale[k]
        usados[k] = r
        assert r["situacao"] is None, k
        p = dispositivos(r["texto"])
        trecho = _limpa(p[e["dispositivo"]])
        comando = _limpa(p[e["_cmd"]]) if e["_cmd"] else None
        chave = (f"{r['norma']}-{e['numero']}-{e['ano']}-art-{e['artigo'].lower()}-{_slug(e['dispositivo'])}"
                 + (f"-{e['_compl']}" if e["_compl"] else "") + "-" + e["documento"].replace("_", "-"))
        saida.append(dict(chave=chave, documento=e["documento"], exigencia=e["exigencia"], norma=r["norma"], numero=e["numero"], ano=e["ano"],
                          artigo=e["artigo"], dispositivo=e["dispositivo"], trecho=trecho, trecho_do_comando=comando,
                          quando_se_aplica=e["quando_se_aplica"], condicao=e["condicao"], conferencia=e["conferencia"]))
    citados = [dict(norma=r["norma"], numero=r["numero"], ano=r["ano"], artigo=r["artigo"], texto=r["texto"]) for r in usados.values()]
    return saida, citados


def em_jsonl(linhas: list[dict]) -> str:
    return "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in linhas)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gera")
    ap.add_argument("--normas", default=str(NORMAS))
    ap.add_argument("--lista", default=str(LISTA))
    ap.add_argument("--artigos", default=str(ARTIGOS_CITADOS))
    a = ap.parse_args(argv)
    lista, citados = montar(Path(a.normas))
    chaves = [x["chave"] for x in lista]
    repetidas = {c for c in chaves if chaves.count(c) > 1}
    if repetidas:
        raise SystemExit(f"chave repetida: {sorted(repetidas)}")
    Path(a.lista).write_text(em_jsonl(lista), encoding="utf-8")
    Path(a.artigos).write_text(em_jsonl(citados), encoding="utf-8")
    print(f"{len(lista)} exigências e {len(citados)} artigos citados")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
