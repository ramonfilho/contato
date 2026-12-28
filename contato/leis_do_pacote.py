"""As obrigações da lei já lidas vão ao banco do ar dentro do pacote (Decisão 335, 27/12/2026).

Para que serve: a leitura da lei (contato/leis_leitura.py) roda no Mac, pela assinatura, e o resultado dela precisa chegar ao banco do ar. Ele vai como arquivo na publicação, e a
leitura da noite, que já roda, o grava. Não há peça nova na nuvem nem carga de dia.
Quem consome: a etapa das fontes da leitura da noite (contato/atualizacao_da_noite.py), logo depois da conferência das leis. Como se prova: tests/test_leis_do_pacote.py.

Entrada: contato/dados/leis/obrigacoes.jsonl.gz, uma linha por artigo lido: a norma, o artigo, a impressão digital do texto lido, o modelo e as obrigações.
O que acontece, em levar:
1- o banco diz os artigos sem leitura do texto de hoje e os que refeitas.json manda trocar (leis.para_ler). Com o banco em dia, nada mais roda.
2- do arquivo só sai o artigo com a mesma impressão digital. O que mudou depois da leitura fica na fila do Mac, e a nota da noite diz quantos são.
3- quem grava é a operação de sempre (leis.leitura_gravar), ARTIGOS_POR_VEZ de cada vez, e ela confere de novo cada trecho na lei guardada.
Saída: quantos artigos e obrigações entraram, e quantos ficaram para a noite seguinte quando o tempo acabou.

Linha de comando, no Mac, depois de uma leitura nova:
    python -m contato.leis_do_pacote --banco URL        # refaz o arquivo com o que o banco do Mac tem
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from contato import db
from contato.leis_obrigacoes import _ARTIGOS_DE_HOJE, _RECUSADA, CAMPOS

ARQUIVO = Path(__file__).parent / "dados" / "leis" / "obrigacoes.jsonl.gz"
ARTIGOS_POR_VEZ = 50
TEMPO_S = 90.0                      # a parte da noite que esta carga usa. O arquivo de 27/12/2026 inteiro levou menos do que isso na cópia
FALHAS_SEGUIDAS = 3                 # o lote que falha não segura os outros, mas três seguidos dizem que é o banco

Pedir = Callable[[str, dict], Any]


def do_banco(con: db.Conexao) -> list[dict]:
    """A leitura de cada artigo com o texto de hoje e as obrigações dela, na ordem da norma."""
    leis = [x["lei"] for x in con.execute("SELECT DISTINCT lei FROM leitura_do_artigo ORDER BY lei").fetchall()]
    obrigacoes: dict[tuple[str, str, str], list[dict]] = {}
    for o in con.execute(f"SELECT lei, impressao, {', '.join(CAMPOS)}, CASE WHEN sentido IS NOT NULL THEN encode(bit_send(sentido), 'hex') END AS sentido FROM obrigacao_da_lei ORDER BY id").fetchall():
        obrigacoes.setdefault((o["lei"], o["artigo"], o["impressao"]), []).append({c: o[c] for c in CAMPOS if c != "artigo"} | ({"sentido": o["sentido"][8:]} if o["sentido"] else {}))    # os 8 primeiros são o tamanho
    return [{**{c: x[c] for c in ("lei", "artigo", "impressao", "modelo")}, "obrigacoes": obrigacoes.get((x["lei"], x["artigo"], x["impressao"]), [])} for x in con.execute(
        f"SELECT h.lei, h.artigo, h.impressao, l.modelo FROM ({_ARTIGOS_DE_HOJE}) h JOIN leitura_do_artigo l USING (lei, artigo, impressao) WHERE NOT {_RECUSADA.format('l')} ORDER BY h.lei, h.ordem, h.artigo", (leis,)).fetchall()]


def escrever(leituras: list[dict], caminho: Path = ARQUIVO) -> int:
    """Grava o arquivo do pacote. Sem data dentro, para a mesma leitura dar sempre o mesmo arquivo."""
    linhas = "".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n" for x in leituras)
    caminho.write_bytes(gzip.compress(linhas.encode("utf-8"), compresslevel=9, mtime=0))
    return len(leituras)


def do_pacote(caminho: Path = ARQUIVO) -> dict[tuple[str, str, str], dict]:
    """{(norma, artigo, impressão digital): a leitura}."""
    with gzip.open(caminho, "rt", encoding="utf-8") as linhas:
        return {(x["lei"], x["artigo"], x["impressao"]): x for x in map(json.loads, linhas)}


def _lotes(leituras: list[dict]) -> list[list[dict]]:
    """De ARTIGOS_POR_VEZ em ARTIGOS_POR_VEZ, sem misturar duas normas nem dois modelos."""
    saida: list[list[dict]] = []
    for x in leituras:
        if saida and len(saida[-1]) < ARTIGOS_POR_VEZ and (saida[-1][0]["lei"], saida[-1][0]["modelo"]) == (x["lei"], x["modelo"]):
            saida[-1].append(x)
        else:
            saida.append([x])
    return saida


def levar(pedir: Pedir, *, tempo_s: float = TEMPO_S, relogio: Callable[[], float] = time.monotonic, caminho: Path = ARQUIVO) -> dict:
    """Grava no banco o que o pacote traz lido e o banco ainda não tem. Rodar de novo não grava nada."""
    inicio = relogio()
    r: dict[str, Any] = {"lidos": 0, "obrigacoes": 0, "recusadas": 0, "sem_leitura_nova": 0, "sem_leitura": 0, "faltaram": 0, "falhas": [], "nota": []}
    fila = pedir("leis.para_ler", {})
    if fila:
        lidas = do_pacote(caminho)
        prontas = [lidas[chave] for x in fila if (chave := (x["lei"], x["artigo"], x["impressao"])) in lidas]
        r["sem_leitura"] = len(fila) - len(prontas)
        lotes, seguidas = _lotes(prontas), 0
        for k, lote in enumerate(lotes):
            if relogio() - inicio >= tempo_s or seguidas == FALHAS_SEGUIDAS:
                r["faltaram"] = sum(map(len, lotes[k:]))
                break
            artigos = [{"artigo": x["artigo"], "impressao": x["impressao"], "obrigacoes": [{**o, "artigo": x["artigo"]} for o in x["obrigacoes"]]} for x in lote]
            try:
                feito = pedir("leis.leitura_gravar", {"lei": lote[0]["lei"], "modelo": lote[0]["modelo"], "artigos": artigos})
            except Exception as erro:  # noqa: BLE001 - o lote que falha volta na noite seguinte e não segura os outros
                seguidas += 1
                r["falhas"].append(f"{lote[0]['lei']}, a partir do {lote[0]['artigo']}: {type(erro).__name__}: {str(erro)[:200]}")
                continue
            seguidas = 0
            r["lidos"] += feito["lidos"]
            r["obrigacoes"] += feito["obrigacoes"]
            r["recusadas"] += len(feito["recusadas"])
            r["sem_leitura_nova"] += len(feito["sem_leitura_nova"])
    if r["lidos"]:
        r["nota"].append(f"entraram as obrigações de {r['lidos']} artigos de lei, que vieram lidas no pacote")
    if r["faltaram"]:
        r["nota"].append(f"{r['faltaram']} artigos de lei já lidos ficaram para a próxima noite")
    if r["sem_leitura"]:
        r["nota"].append(f"{r['sem_leitura']} artigos de lei são novos ou mudaram e esperam a leitura no Mac (python -m contato.leis_leitura ler)")
    if r["sem_leitura_nova"]:
        r["nota"].append(f"{r['sem_leitura_nova']} artigos de lei tiveram a leitura nova recusada, e a anterior continua valendo")
    if r["falhas"]:
        r["nota"].append(f"{len(r['falhas'])} lotes das obrigações da lei falharam, e o primeiro foi {r['falhas'][0]}")
    r["segundos"] = round(relogio() - inicio, 1)
    return r


def main(argv: list[str] | None = None) -> int:
    pai = argparse.ArgumentParser(prog="python -m contato.leis_do_pacote", description="refaz o arquivo das obrigações lidas que a publicação leva")
    pai.add_argument("--banco", required=True, help="a URL do banco do Mac, onde a leitura foi gravada")
    pai.add_argument("--arquivo", type=Path, default=ARQUIVO)
    args = pai.parse_args(argv)
    from contato.lambdas import compras_banco

    con = db.conectar("compras", args.banco, migrar_ao_abrir=False, pasta_migracoes=compras_banco.PASTA)
    try:
        leituras = do_banco(con)
    finally:
        con.close()
    escrever(leituras, args.arquivo)
    print(json.dumps({"artigos": len(leituras), "obrigacoes": sum(len(x["obrigacoes"]) for x in leituras), "bytes": args.arquivo.stat().st_size}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
