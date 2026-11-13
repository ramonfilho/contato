"""Mede por qual plataforma as prefeituras publicam a dispensa no PNCP (campo usuarioNome).

Uso: python3 -I plataformas_pncp.py SAIDA.json
1) dispensas de MG publicadas de 01 a 17/10/2026 (todas as páginas de 50)
2) dispensas com proposta aberta até 31/10/2026, MG e Brasil (só o total do Brasil)
"""
import json
import sys
import time
import urllib.request
from collections import Counter

B = "https://pncp.gov.br/api/consulta/v1"


def get(url, tentativas=5):
    err = ""
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (pesquisa)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                if r.status == 204:
                    return {"data": [], "totalRegistros": 0, "totalPaginas": 0}
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            err = str(e)
            time.sleep(4 + 3 * i)
    print("falhou", url, err, flush=True)
    return None


def todas(url_base, max_pag=60):
    d = get(url_base + "&pagina=1")
    if not d:
        return [], None
    itens = list(d.get("data") or [])
    tot_pag = d.get("totalPaginas") or 1
    for p in range(2, min(tot_pag, max_pag) + 1):
        time.sleep(3)
        dd = get(url_base + f"&pagina={p}")
        if dd:
            itens += dd.get("data") or []
    return itens, d.get("totalRegistros")


def eh_prefeitura(x):
    razao = ((x.get("orgaoEntidade") or {}).get("razaoSocial") or "").upper()
    esfera = (x.get("orgaoEntidade") or {}).get("esferaId")
    return esfera == "M" and ("MUNICIPIO" in razao or "PREFEITURA" in razao or "MUNICÍPIO" in razao)


def resumo(itens):
    plat_all = Counter(x.get("usuarioNome") or "(vazio)" for x in itens)
    pref = [x for x in itens if eh_prefeitura(x)]
    plat_pref = Counter(x.get("usuarioNome") or "(vazio)" for x in pref)
    mun_por_plat = {}
    for x in pref:
        mun_por_plat.setdefault(x.get("usuarioNome") or "(vazio)", set()).add((x.get("unidadeOrgao") or {}).get("codigoIbge"))
    disputa = Counter(x.get("modoDisputaNome") for x in pref)
    return {
        "registros": len(itens), "prefeitura": len(pref),
        "municipios_prefeitura": len({(x.get("unidadeOrgao") or {}).get("codigoIbge") for x in pref}),
        "plataforma_todos": plat_all.most_common(15),
        "plataforma_prefeitura": plat_pref.most_common(15),
        "municipios_por_plataforma": sorted(((k, len(v)) for k, v in mun_por_plat.items()), key=lambda t: -t[1])[:15],
        "modo_disputa_prefeitura": disputa.most_common(),
        "amparo": Counter((x.get("amparoLegal") or {}).get("nome") for x in pref).most_common(5),
        "srp_prefeitura": sum(1 for x in pref if x.get("srp")),
    }


def main():
    out = {}
    url = f"{B}/contratacoes/publicacao?dataInicial=20261001&dataFinal=20261017&codigoModalidadeContratacao=8&uf=MG&tamanhoPagina=50"
    itens, tot = todas(url)
    out["dispensa_mg_01a17out"] = {"total_api": tot, **resumo(itens)}
    print(json.dumps({"dispensa_mg": out["dispensa_mg_01a17out"]["registros"], "total": tot}), flush=True)
    time.sleep(3)
    url = f"{B}/contratacoes/proposta?dataFinal=20261031&codigoModalidadeContratacao=8&uf=MG&tamanhoPagina=50"
    itens, tot = todas(url)
    out["proposta_aberta_mg"] = {"total_api": tot, **resumo(itens)}
    print(json.dumps({"proposta_mg": len(itens), "total": tot}), flush=True)
    time.sleep(3)
    d = get(f"{B}/contratacoes/proposta?dataFinal=20261031&codigoModalidadeContratacao=8&tamanhoPagina=10&pagina=1")
    out["proposta_aberta_br_total"] = d.get("totalRegistros") if d else None
    time.sleep(3)
    d = get(f"{B}/contratacoes/proposta?dataFinal=20261031&codigoModalidadeContratacao=6&tamanhoPagina=10&pagina=1")
    out["pregao_aberto_br_total"] = d.get("totalRegistros") if d else None
    json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
    print("ok", flush=True)


if __name__ == "__main__":
    main()
