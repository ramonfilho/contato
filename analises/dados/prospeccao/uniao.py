import json, sys, time
sys.path.insert(0, '.')
from busca_pncp import get, sem_acento
import urllib.parse
S = "https://pncp.gov.br/api/search/"
grupos = {"atendimento_digital": ["chatbot", '"atendimento virtual"', '"assistente virtual"'],
          "educacao_transito": ['"educação para o trânsito"', '"educação de trânsito"', "transitolândia", "minicidade"]}
out = {}
for g, termos in grupos.items():
    muns, mg = set(), set()
    for termo in termos:
        for tipo in ("edital", "contrato", "ata"):
            q = urllib.parse.quote(termo)
            base = f"{S}?q={q}&tipos_documento={tipo}&ordenacao=-data&tam_pagina=50&status=todos"
            pag, lidos, total = 1, 0, None
            while pag <= 12:
                d, st = get(base + f"&pagina={pag}", tentativas=4)
                if d is None: break
                total = d.get("total"); its = d.get("items", [])
                for it in its:
                    texto = sem_acento((it.get("title") or "") + " " + (it.get("description") or ""))
                    if sem_acento(termo.strip('"')) in texto and (it.get("esfera_nome") or "").lower().startswith("municipal") and it.get("codigo_ibge"):
                        muns.add(it["codigo_ibge"])
                        if it.get("uf") == "MG": mg.add(it["codigo_ibge"])
                lidos += len(its)
                if lidos >= (total or 0) or not its: break
                pag += 1; time.sleep(2.5)
            print(g, termo, tipo, "total", total, "lidos", lidos, "mun_acum", len(muns), flush=True)
            time.sleep(2.5)
    out[g] = {"municipios_brasil": len(muns), "municipios_mg": len(mg), "ibge": sorted(muns)}
json.dump(out, open("raw/uniao.json", "w"), indent=1)
print({g: (v["municipios_brasil"], v["municipios_mg"]) for g, v in out.items()})
