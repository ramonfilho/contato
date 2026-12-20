"""Junta termos avulsos, termos embutidos em edital, estudos, editais, avisos, termos de ratificação e autorizações de
contratação direta numa lista só, com as seções de cada um.

O termo embutido entra quando a parte do edital tem 8 seções ou mais, começa na seção 1, 2 ou 3, e não é da mesma
compra de um termo de reserva.
"""

from pathlib import Path

from scripts.modelo_de_documento.partes import partes
from scripts.modelo_de_documento.segmenta import rotulos, secoes, secs


def monta(docs, txt):
    por_id = {d["id"]: d for d in docs}

    def compra(i):
        return i.rsplit("-", 1)[0]

    reserva = {i for i, d in por_id.items() if d["reserva"]}
    comp_res = {compra(i) for i in reserva}
    saida = []

    def por(d, tipo, origem, L, s, ini=0, fim=None):
        fim = len(L) if fim is None else fim
        saida.append(
            dict(
                id=d["id"],
                tipo=tipo,
                origem=origem,
                secretaria=d["secretaria"],
                modalidade=d["modalidade"],
                extracao=d["extracao"],
                paginas=d["paginas"],
                reserva=d["id"] in reserva,
                fora_por_orgao=d.get("fora_por_orgao"),
                secoes=[
                    dict(
                        n=x["n"],
                        titulo=x["titulo"],
                        pagina=x["pagina"],
                        linhas=[linha for _, linha in L[x["corpo_ini"] : x["fim"]]],
                    )
                    for x in s
                ],
                abertura=[linha for _, linha in L[ini : (s[0]["ini"] if s else min(fim, ini + 60))]],
            )
        )

    for d in por_id.values():
        if d["repetido_de"]:
            continue
        t = Path(txt) / f"{d['id']}.txt"
        if d["tipo"] in ("tr", "etp"):
            L, s = secoes(t.read_text())
            por(d, d["tipo"], "avulso", L, s)
        elif d["tipo"] in ("ratificacao", "autorizacao"):
            L, s = rotulos(t.read_text())
            por(d, d["tipo"], "avulso", L, s)
        elif d["tipo"] in ("edital", "aviso"):
            L, P = partes(t.read_text())
            for p in P:
                if p["tipo"] == "corpo":
                    por(d, d["tipo"], "avulso", L, secs(L, p["ini"], p["fim"]), p["ini"], p["fim"])
                elif p["tipo"] in ("termo", "projeto"):
                    s = secs(L, p["ini"], p["fim"])
                    if len(s) >= 8 and s[0]["n"] <= 3 and compra(d["id"]) not in comp_res:
                        por(d, "tr", "embutido", L, s, p["ini"], p["fim"])
    return saida
