#!/usr/bin/env python3
"""Resume os compradores fora da administracao municipal (MG e Brasil) a partir dos arquivos de 24/10/2026
desta pasta. Uso: python3 -I resumo_fora_municipio.py <pasta>  (grava resumo_fora_municipio_2026-10-24.json)"""
import json, re, sys, os, collections
P = sys.argv[1]
j = lambda f: json.load(open(os.path.join(P, f)))
un = j("pncp_unidades_fora_MG_2026-10-24.json")["orgaos"]
CONS = re.compile(r"^CONSELHO|ORDEM DOS (ADVOGADOS|MUSICOS)|^CRDD")
EST_EMP = {"38486817", "17161837", "20234423", "19791581", "50222894", "29768219", "19198118", "17138140", "16636540", "33224254", "17155730", "03919139"}
R = collections.OrderedDict()
def soma(lista):
    ok = [o for o in lista if o.get("pncp") == "ok" and o.get("unidades_mg")]
    return {"cnpjs": len(lista), "com_unidade_mg_no_pncp": len(ok), "unidades_mg_no_pncp": sum(len(o["unidades_mg"]) for o in ok)}
estado = [o for o in un if o["esfera"] == "estado" and o["cnpj"] != "18715615000160"]
R["estado_orgaos_e_entidades"] = soma(estado)
R["estado_fundos_sem_pncp"] = sum(1 for o in estado if o.get("pncp") != "ok" and "FUNDO" in o["nome"])
R["estado_estatais"] = soma([o for o in un if o["cnpj"][:8] in EST_EMP])
fed = [o for o in un if o["esfera"] == "uniao"]
R["uniao_conselhos_profissionais_MG"] = soma([o for o in fed if CONS.search(o["nome"])])
R["uniao_outros_orgaos"] = soma([o for o in fed if not CONS.search(o["nome"])])
R["uniao_estatais"] = soma([o for o in un if o["esfera"] in ("estatal_uniao",) and o["cnpj"][:8] not in EST_EMP and o.get("pncp") != "pulado_compra_centralizada_nacional"])
R["sistema_s"] = soma([o for o in un if o["esfera"] == "sistema_s"])
h = [r for r in j("mr_hospitais_sfl_MG_2026-10-24.json")["linhas"] if r["situacao_cadastral"] == 2]
R["hospitais_sem_fins_lucrativos_MG"] = {"cnpjs_ativos": len(h), "matriz": sum(r["identificador_matriz_filial"] == 1 for r in h),
    "raizes": len({r["cnpj"][:8] for r in h}), "cidades": len({r["municipio"] for r in h}),
    "santa_casa_ou_misericordia_no_nome": sum(1 for r in h if re.search(r"SANTA CASA|MISERICORDIA", r["razao_social"] or ""))}
br = [r for r in j("mr_1104_3077_BR_2026-10-24.json")["linhas"] if r["situacao_cadastral"] == 2]
a = [r for r in br if r["codigo_natureza_juridica"] == 1104 and r["identificador_matriz_filial"] == 1]
R["BR_conselhos_regionais_e_seccionais"] = sum(1 for r in a if CONS.search(r["razao_social"] or "") and "CONSELHO FEDERAL" not in r["razao_social"])
R["BR_conselhos_federais"] = sum(1 for r in a if "CONSELHO FEDERAL" in (r["razao_social"] or ""))
s = [r for r in br if r["codigo_natureza_juridica"] == 3077 and re.search(r"INDUSTRIA|COMERCIO|APRENDIZAGEM|MICRO E PEQUENAS|SEBRAE|TRANSPORTE|COOPERATIVISMO", r["razao_social"] or "")]
R["BR_sistema_s"] = {"matriz": sum(r["identificador_matriz_filial"] == 1 for r in s), "filiais": sum(r["identificador_matriz_filial"] == 2 for r in s)}
R["MG_sistema_s"] = {"matriz_em_mg": sum(1 for r in s if r["uf"] == "MG" and r["identificador_matriz_filial"] == 1),
                     "filiais_em_mg": sum(1 for r in s if r["uf"] == "MG" and r["identificador_matriz_filial"] == 2)}
json.dump(R, open(os.path.join(P, "resumo_fora_municipio_2026-10-24.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(R, ensure_ascii=False, indent=1))
