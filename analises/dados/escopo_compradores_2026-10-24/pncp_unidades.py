#!/usr/bin/env python3
"""Conta as unidades compradoras ativas no PNCP, em Minas, de cada orgao fora da administracao municipal.
Entrada: os JSONs da Receita baixados por mr_natureza_fora.py (24/10/2026). Para orgao com matriz fora de MG
(INSS, EBSERH, ministerios), usa o CNPJ da matriz (raiz + 0001 + DV) e guarda so as unidades com municipio em MG.
Endpoint: https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/unidades
Uso: python3 -I pncp_unidades.py <pasta>
"""
import json, sys, time, re, urllib.request, collections, os

UA = "Mozilla/5.0"


def dv(base12):
    def calc(b, pesos):
        s = sum(int(x) * p for x, p in zip(b, pesos))
        r = s % 11
        return "0" if r < 2 else str(11 - r)
    d1 = calc(base12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    d2 = calc(base12 + d1, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    return base12 + d1 + d2


def get(u):
    for a in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30) as r:
                b = r.read()
                if not b:
                    time.sleep(2 + 2 * a)
                    continue
                return json.loads(b)
        except urllib.error.HTTPError as e:
            if e.code in (404, 204):
                return None
            time.sleep(3 + 3 * a)
        except Exception:
            time.sleep(3 + 3 * a)
    return "ERRO"


ESTADO_NAT = {1023, 1058, 1082, 1112, 1147, 1171, 1236, 1260, 1295, 1325}
FED_NAT = {1015, 1040, 1074, 1104, 1139, 1163, 1252, 1287, 1317, 1341}
RE_EST_EMP = re.compile(r"MINAS GERAIS|CEMIG|PRODEMGE|MGS |CODEMIG|CODEMGE|BDMG|EPAMIG|COHAB MINAS|METROMINAS|EMPRESA MINEIRA DE COMUNICACAO|COMPANHIA DE INFRAESTRUTURA, TECNOLOGIA")
RE_MUN = re.compile(r"MUNICIPA|MUNICIPIO|BELO HORIZONTE|UBERLANDIA|UBERABA|SETE LAGOAS|JUIZ DE FORA|ITABIRA|CATAGUASES|POCOS DE CALDAS|DME |PBH|BRUMADINHO|MONTEZUMA|VALE DO RIO GRANDE|URBANIZADORA|CESAMA|PIEDADE")
# Prefeituras e fundos municipais que a Receita grava com natureza federal por erro de cadastro
RE_ERRO = re.compile(r"MUNICIPAL|MUNICIPIO|PARTIDO|PART\. TRAB|UNIAO IBIRITENSE|UNIAO NACIONAL DOS DIRIGENTES|DIRETORIO ACADEMICO|SOCIEDADE DE ESTUDOS|UNICORP|FUNDACAO JOAO MANGABEIRA|INSTITUTO BRAS DE APOIO")


def main():
    pasta = sys.argv[1]
    L = []
    for f in ("mr_estado_uniao_MG_2026-10-24.json", "mr_estatais_sistemaS_MG_2026-10-24.json"):
        L += [r for r in json.load(open(os.path.join(pasta, f)))["linhas"] if r["situacao_cadastral"] == 2]
    alvos = {}
    for r in L:
        nat, nome = r["codigo_natureza_juridica"], r["razao_social"] or ""
        if RE_ERRO.search(nome) and nat in FED_NAT:
            continue
        if nat in ESTADO_NAT:
            esfera = "estado"
        elif nat in FED_NAT:
            esfera = "uniao"
        elif nat in (2011, 2038):
            if RE_MUN.search(nome) and not RE_EST_EMP.search(nome):
                continue
            esfera = "estatal_estado" if (RE_EST_EMP.search(nome) and r["identificador_matriz_filial"] == 1) else "estatal_uniao"
        elif nat == 3077:
            esfera = "sistema_s"
        else:
            continue
        cnpj = r["cnpj"] if r["identificador_matriz_filial"] == 1 else dv(r["cnpj"][:8] + "0001")
        if cnpj not in alvos:
            alvos[cnpj] = {"cnpj": cnpj, "nome": nome, "natureza": nat, "esfera": esfera,
                           "matriz_em_mg": r["identificador_matriz_filial"] == 1, "filiais_mg_receita": 0}
        if r["identificador_matriz_filial"] == 2:
            alvos[cnpj]["filiais_mg_receita"] += 1
        if r["identificador_matriz_filial"] == 1:
            alvos[cnpj]["matriz_em_mg"] = True
    print("alvos", len(alvos), collections.Counter(a["esfera"] for a in alvos.values()), flush=True)
    t0 = time.time()
    PULA = ("00000000", "00360305", "34028316", "33000167", "07237373", "00000208", "33657248")
    for i, (cnpj, a) in enumerate(sorted(alvos.items())):
        if cnpj[:8] in PULA:
            a["pncp"] = "pulado_compra_centralizada_nacional"
            continue
        d = get(f"https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/unidades")
        if d == "ERRO":
            a["pncp"] = "erro"
        elif not d:
            a["pncp"] = "sem_cadastro"
            a["unidades_mg"] = []
        else:
            a["pncp"] = "ok"
            a["esfera_pncp"] = d[0]["orgao"].get("esferaId")
            a["unidades_total"] = len(d)
            a["unidades_mg"] = [{"codigo": u["codigoUnidade"], "nome": u["nomeUnidade"], "municipio": u["municipio"]["nome"]}
                                for u in d if u.get("statusAtivo") and u["municipio"]["uf"]["siglaUF"] == "MG"]
        if i % 20 == 0:
            print(i, f"{time.time() - t0:.0f}s", flush=True)
        time.sleep(0.25)
    json.dump({"lido_em": time.strftime("%Y-%m-%d %H:%M"), "fonte": "https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/unidades",
               "orgaos": list(alvos.values())}, open(os.path.join(pasta, "pncp_unidades_fora_MG_2026-10-24.json"), "w"), ensure_ascii=False)
    print("fim", f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
