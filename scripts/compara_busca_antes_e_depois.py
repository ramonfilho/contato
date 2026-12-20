"""Compara a busca da base de leitura antes e depois de uma mudança, nos dois gabaritos que já existem (20/12/2026).

Entrada: um esquema do banco de teste já carregado por scripts/prova_da_base_de_leitura.py --etapa carregar --manter (a base sem a
TransCon e a FUNEC), e a raiz do código a medir (--raiz, o padrão é este repositório).
O que faz: roda base_de_leitura.buscar, com as constantes que a main tem (limiar 0,300 e radical sozinho valendo 0,5), para os 52
pedidos e as 46 formas do gabarito novo (cada um nas duas formas de escrever, a do portal e a paráfrase), mais a armadilha da usina.
Grava, para cada pedido, o sinal, a nota e a ordem das compras parecidas, a chave das compras e dos trechos, e o tempo de cada chamada.
Saída: um JSON em --saida e o resumo no terminal. Com --comparar OUTRO.json, diz se o resultado (sem os tempos) é idêntico ao do arquivo.
Uso: ~/.venvs/contato/bin/python scripts/compara_busca_antes_e_depois.py --esquema NOME --saida depois.json [--raiz DIR] [--comparar antes.json]
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ESTE = Path(__file__).resolve().parent
URL_TESTE = "postgresql://127.0.0.1:5499/contato_teste"


def _casos(sinal) -> list[tuple[str, str, str]]:
    listas = {"52 pedidos": list(sinal.PROVA_COMPROU_SEM_TRANSCON_E_FUNEC) + list(sinal.PROVA_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC),
              "46 pedidos": list(sinal.GABARITO_NOVO_COMPROU_SEM_TRANSCON_E_FUNEC) + list(sinal.GABARITO_NOVO_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC)}
    casos = [(nome, f"{c['nome']} ({forma})", c[forma]) for nome, lista in listas.items() for c in lista for forma in ("portal", "parafrase")]
    return casos + [("armadilha", "usina nuclear", sinal.ARMADILHA_DO_RADICAL)]


def _digest(r: dict) -> dict:
    return {"sinal": r["sinal"], "compras": [(c["chave_compra"], c.get("semelhanca")) for c in r["compras_parecidas"]],
            "outras": [(c["chave_compra"], c.get("semelhanca")) for c in r["outra_esfera"]["compras_parecidas"]],
            "trechos": [(t.get("chave_compra"), t.get("ordem_da_parte"), t.get("pagina"), t.get("semelhanca")) for t in r["trechos"]],
            "outros_trechos": [(t.get("chave_compra"), t.get("ordem_da_parte"), t.get("pagina"), t.get("semelhanca")) for t in r["outra_esfera"]["trechos"]],
            "repetidos": r["repetidos"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--esquema", required=True)
    ap.add_argument("--saida", type=Path, required=True)
    ap.add_argument("--raiz", type=Path, default=ESTE.parent)
    ap.add_argument("--comparar", type=Path, default=None)
    ap.add_argument("--repeticoes", type=int, default=3)
    a = ap.parse_args()
    sys.path.insert(0, str(a.raiz))
    sys.path.insert(1, str(ESTE))
    import gabarito_do_sinal_da_base_de_leitura as sinal
    from contato import base_de_leitura, db
    from contato.lambdas import compras_banco
    assert Path(base_de_leitura.__file__).resolve().is_relative_to(a.raiz.resolve()), base_de_leitura.__file__
    assert base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA == 0.300 and base_de_leitura.FRACAO_DO_SO_RADICAL == 0.5
    con = db.conectar("compras", f"{URL_TESTE}?options=-c%20search_path%3D{a.esquema}", pasta_migracoes=compras_banco.PASTA)
    usuario = con.execute("SELECT id FROM usuario WHERE email = 'central@prova.invalid'").fetchone()["id"]
    compras = con.execute("SELECT count(*) AS n FROM compra_publicada_do_orgao").fetchone()["n"]
    resultados, tempos, dentro = {}, [], []
    for nome, rotulo, texto in _casos(sinal):
        melhor = None
        for _ in range(a.repeticoes):
            t = time.perf_counter()
            r = base_de_leitura.buscar(con, usuario, tipo=base_de_leitura.TERMO_DE_REFERENCIA, objeto=texto)
            gasto = (time.perf_counter() - t) * 1000
            melhor = gasto if melhor is None else min(melhor, gasto)
        resultados[f"{nome} | {rotulo}"] = _digest(r)
        tempos.append(melhor)
        if "tempos_ms" in r:
            dentro.append(r["tempos_ms"])
    resumo = {"compras_na_base": compras, "pedidos": len(tempos), "ms_mediana": round(statistics.median(tempos), 1),
              "ms_pior": round(max(tempos), 1), "ms_media": round(statistics.mean(tempos), 1)}
    if dentro:
        resumo["etapas_ms_mediana"] = {k: round(statistics.median(d[k] for d in dentro), 1) for k in dentro[0]}
    print(json.dumps(resumo, ensure_ascii=False))
    a.saida.write_text(json.dumps({"resumo": resumo, "resultados": resultados}, ensure_ascii=False, indent=1, sort_keys=True, default=str))
    if a.comparar:
        antes = json.loads(a.comparar.read_text())["resultados"]
        depois = json.loads(a.saida.read_text())["resultados"]
        diferentes = [k for k in antes if antes[k] != depois.get(k)]
        print(f"pedidos comparados: {len(antes)}, diferentes: {len(diferentes)}", diferentes[:5])
        sys.exit(1 if diferentes or set(antes) != set(depois) else 0)


if __name__ == "__main__":
    main()
