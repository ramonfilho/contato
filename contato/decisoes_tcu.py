"""Leitor do Informativo de Licitações e Contratos do TCU (dados abertos) e separador de causas.

Entrada: o arquivo informativo-lc.csv que o TCU publica em sites.tcu.gov.br/dados-abertos (colunas KEY, TITULO, COLEGIADO,
TEXTOACORDAO, ENUNCIADO, NUMERO, TEXTOINFO, separadas por "|"), e as leituras da sessão (uma linha por item, por KEY).
Processamento: fica com os itens de um ano em diante, tira o acórdão do texto do item, e junta cada item à sua leitura.
Saída: linhas no mesmo formato de contato/decisoes_no_banco.py (tribunal "TCU"), com o trecho sempre copiado do enunciado.

O CSV não traz o dia do informativo. A data da linha é só o ano do acórdão (AAAA), e o link é o do acórdão montado pelo número
(nenhuma requisição é feita a esse link). Este módulo não faz requisição nenhuma: o arquivo é baixado antes, uma vez.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys

LINK_DO_CSV = "https://sites.tcu.gov.br/dados-abertos/jurisprudencia/arquivos/boletim-informativo-lc/informativo-lc.csv"
_ACORDAO = re.compile(r'<acordao_decisao_tcu\s+colegiado="([^"]*)"\s+numero="(\d+)"\s+ano="(\d{4})"')
_TITULO = re.compile(r"Informativo de Licitações e Contratos (\d+)/(\d{4})")
GRUPOS_DA_LEITURA = ("com_causa", "sem_causa_escrita", "improcedente")


def le_itens(texto: str, ano_minimo: int = 2024) -> list[dict]:
    """Itens do informativo do ano_minimo em diante, com o acórdão tirado do texto."""
    itens = []
    anterior = csv.field_size_limit(10 ** 9)  # o item mais longo passa de 128 KiB. O limite volta ao valor de antes no fim, porque é global.
    try:
        registros = list(csv.DictReader(io.StringIO(texto), delimiter="|"))
    finally:
        csv.field_size_limit(anterior)
    for r in registros:
        t = _TITULO.search(r["TITULO"])
        if not t or int(t.group(2)) < ano_minimo:
            continue
        a = _ACORDAO.search(r["TEXTOACORDAO"])
        itens.append({
            "key": r["KEY"], "informativo": f"{t.group(1)}/{t.group(2)}", "ano_do_informativo": int(t.group(2)),
            "colegiado": a.group(1) if a else r["COLEGIADO"], "acordao": f"{a.group(2)}/{a.group(3)}" if a else "",
            "ano_do_acordao": a.group(3) if a else t.group(2),
            "natureza": re.sub(r"<[^>]+>", "", r["TEXTOACORDAO"]).split(",")[1].strip() if r["TEXTOACORDAO"].count(",") else "",
            "enunciado": r["ENUNCIADO"].strip(), "texto_do_item": r["TEXTOINFO"].strip()})
    return itens


def primeira_frase(texto: str) -> str:
    """Primeira frase do texto, copiada inteira e sem mudança. Desde 20/12/2026 não há corte por tamanho: o corte em 280 caracteres
    deixava 36 das 42 teses lidas com a frase pela metade (a revisão contra a ementa achou o defeito)."""
    m = re.search(r"(?<=[a-zà-ú0-9\)\"”])\.(?=\s+[A-ZÀ-Ý(])", texto)
    return texto[: m.end()] if m else texto


def link_do_acordao(i: dict) -> str:
    if not i["acordao"]:
        return LINK_DO_CSV
    n, a = i["acordao"].split("/")
    return ("https://pesquisa.apps.tcu.gov.br/documento/acordao-completo/*/NUMACORDAO%253A" + n + "%2520ANOACORDAO%253A" + a
            + "%2520COLEGIADO%253A%2522" + i["colegiado"].replace(" ", "%2520") + "%2522/DTRELEVANCIA%2520desc%252C%2520NUMACORDAOINT%2520desc/0")


def linha_do_item(i: dict, leitura: dict) -> dict:
    """Junta o item à leitura (grupo, causa_id, causa, documento). O trecho é a primeira frase do enunciado, e a decisão grava o enunciado inteiro (um trecho de duas passagens tem de achar as duas dentro dela)."""
    if leitura["grupo"] not in GRUPOS_DA_LEITURA:
        raise ValueError(f"{i['key']}: grupo '{leitura['grupo']}' fora de {GRUPOS_DA_LEITURA}")
    trecho = primeira_frase(i["enunciado"])
    assert trecho in i["enunciado"]
    com = leitura["grupo"] == "com_causa"
    numero = f"Acórdão {i['acordao']} {i['colegiado']}" if i["acordao"] else f"Informativo LC {i['informativo']} ({i['key']})"
    sem_acordao = "" if i["acordao"] else " (o registro não traz o acórdão)"
    artigos = re.findall(r"arts?\.\s*\d[^.]{0,70}?(?:Lei|LC|Decreto|IN)[ A-Za-z./-]{0,20}\s*[\d./]+", i["enunciado"])
    return {"tribunal": "TCU", "numero": numero, "chave": i["key"], "data": str(i["ano_do_acordao"]), "link": link_do_acordao(i),
            "orgao": "TCU", "municipio": "", "de_contagem": False, "natureza": i["natureza"], "grupo": leitura["grupo"],
            "resultado": "tese do Informativo de Licitações e Contratos " + i["informativo"],
            "decisao": "Tese publicada no Informativo " + i["informativo"] + sem_acordao + ": " + i["enunciado"],
            "causa": leitura["causa"] if com else "", "causa_id": leitura["causa_id"] if com else "",
            "causas": [leitura["causa_id"]] if com else [], "documento": leitura["documento"] if com else "",
            "artigo": artigos[0].strip() if artigos else "nao citado no texto do enunciado",
            "trecho": trecho, "como_causa": "leitura" if com else ""}


def monta_linhas(itens: list[dict], leituras: dict[str, dict]) -> tuple[list[dict], list[str]]:
    """Linhas dos itens que têm leitura, e a lista dos KEY sem leitura (ficam de fora, contados)."""
    linhas, sem = [], []
    for i in itens:
        if i["key"] in leituras:
            linhas.append(linha_do_item(i, leituras[i["key"]]))
        else:
            sem.append(i["key"])
    return linhas, sem


def main(argv: list[str] | None = None) -> int:
    """python -m contato.decisoes_tcu separar --csv informativo-lc.csv --leituras tcu_leituras.jsonl --saida tcu.jsonl [--ano 2024]"""
    import argparse
    ap = argparse.ArgumentParser(prog="decisoes_tcu")
    ap.add_argument("comando", choices=["separar"])
    ap.add_argument("--csv", required=True)
    ap.add_argument("--leituras", required=True)
    ap.add_argument("--saida", required=True)
    ap.add_argument("--ano", type=int, default=2024)
    a = ap.parse_args(argv)
    with open(a.csv, encoding="utf-8") as f:
        itens = le_itens(f.read(), a.ano)
    with open(a.leituras, encoding="utf-8") as f:
        leituras = {x["key"]: x for x in (json.loads(l) for l in f if l.strip())}
    linhas, sem = monta_linhas(itens, leituras)
    with open(a.saida, "w", encoding="utf-8") as f:
        for x in linhas:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(f"{len(itens)} itens lidos, {len(linhas)} linhas, {len(sem)} sem leitura", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
