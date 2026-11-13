#!/usr/bin/env python3
"""Separa as empresas publicas (natureza 2011) e sociedades de economia mista (2038) do cadastro CNPJ
em municipais, estaduais, federais e indefinidas, pela razao social, nome fantasia e municipio da matriz,
e classifica as municipais por ramo (agua, transito, TI, habitacao, obras, outras).
So conta CNPJ matriz ativo. A esfera e inferencia por nome [inf], sem consulta ao estatuto.

Uso: python3 -I empresas_publicas.py <json_2011_2038> <uf ou BR> <saida_prefixo>
Escrito em 24/10/2026.
"""
import json, re, sys, os, csv, collections, unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
SIDRA = os.path.join(AQUI, "..", "..", "sistemas", "munic", "populacao_2025_sidra_2026-10-22.json")


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()).strip()


ESTADOS = {"AC": "ACRE", "AL": "ALAGOAS", "AP": "AMAPA", "AM": "AMAZONAS", "BA": "BAHIA", "CE": "CEARA", "DF": "DISTRITO FEDERAL",
           "ES": "ESPIRITO SANTO", "GO": "GOIAS", "MA": "MARANHAO", "MT": "MATO GROSSO", "MS": "MATO GROSSO DO SUL",
           "MG": "MINAS GERAIS", "PA": "PARA", "PB": "PARAIBA", "PR": "PARANA", "PE": "PERNAMBUCO", "PI": "PIAUI",
           "RJ": "RIO DE JANEIRO", "RN": "RIO GRANDE DO NORTE", "RS": "RIO GRANDE DO SUL", "RO": "RONDONIA", "RR": "RORAIMA",
           "SC": "SANTA CATARINA", "SP": "SAO PAULO", "SE": "SERGIPE", "TO": "TOCANTINS"}
CAPITAIS_HOMONIMAS = {"SP": "SAO PAULO", "RJ": "RIO DE JANEIRO"}
RX_FED = re.compile(r"FEDERAL|\bDO BRASIL\b|BRASILEIR|NACIONAL|\bCAIXA ECONOMICA\b|CORREIOS|\bEBSERH\b|\bSERPRO\b|DATAPREV|\bCONAB\b|EMBRAPA|INFRAERO|HEMOBRAS|\bCBTU\b|TRENSURB|VALEC|CODEVASF|\bCPRM\b|\bFINEP\b|\bBNDES\b|PETROBRAS|TRANSPETRO|BANCO DO NORDESTE|BANCO DA AMAZONIA|TELEBRAS|NUCLEP|INDUSTRIAS NUCLEARES|\bIMBEL\b|EMGEPRON|AMAZUL|CEITEC|CEAGESP|CEASAMINAS|COMPANHIA DOCAS|\bDOCAS\b|AUTORIDADE PORTUARIA|\bEBC\b|EMPRESA DE PESQUISA ENERGETICA|PRE-SAL|CASA DA MOEDA|HOSPITAL DE CLINICAS DE PORTO ALEGRE|GRUPO HOSPITALAR CONCEICAO|HOSPITAL NOSSA SENHORA DA CONCEICAO|ELETRONUCLEAR|ELETROBRAS|FURNAS|\bCHESF\b|ELETRONORTE|ELETROSUL|\bBB\b|INFRA S\.?A|ENGENHARIA DE PROJETOS E LOGISTICA|\bEPL\b|\bABGF\b|\bEMGEA\b|COBRA TECNOLOGIA|BB TECNOLOGIA|\bCODESP\b|\bCODEBA\b|\bCODERN\b|\bCODESA\b|\bCDRJ\b|PORTOS\b")
RX_EST = re.compile(r"DO ESTADO|ESTADUAL|\bESTADO D[OEA]\b|GOVERNO D[OEA]|\bCEMIG\b|\bCOPASA\b|\bCODEMIG\b|\bCODEMGE\b|\bPRODEMGE\b|\bBDMG\b|EMATER|EPAMIG|\bMGS\b|GASMIG|COHAB MINAS|\bSABESP\b|\bPRODESP\b|\bMETRO\b|METROPOLITAN|\bCDHU\b|\bDERSA\b|\bEMAE\b|\bCETESB\b|\bEMBASA\b|\bCASAN\b|\bCORSAN\b|\bSANEPAR\b|\bCOMPESA\b|\bCAGECE\b|\bCAERN\b|\bCAGEPA\b|\bCASAL\b|\bDESO\b|\bCAEMA\b|\bAGESPISA\b|\bCOSANPA\b|\bCAESA\b|\bCOSAMA\b|\bCAERD\b|\bCAER\b|\bSANEAGO\b|\bSANESUL\b|\bCESAN\b|\bCEDAE\b|\bCOPEL\b|\bCELESC\b|\bCEEE\b|\bBANRISUL\b|\bBANESTES\b|\bBRB\b|\bBADESC\b|\bBADESUL\b|\bDESENBAHIA\b|\bAGERIO\b|\bCODEPLAN\b|\bNOVACAP\b|\bTERRACAP\b|\bCAESB\b|\bCEB\b|\bEMATER\b|\bCOMPANHIA ENERGETICA\b|\bGAS\b|\bGASES\b|IMPRENSA OFICIAL|LOTERIA")
RX_MUN = re.compile(r"MUNICIPAL|MUNICIPIO|PREFEITURA|\bURBANIZADORA\b|URBANIZACAO D[EAO]")


def ramo(nome, cnae):
    c = str(cnae or "")
    if c[:2] in ("36", "37", "38", "39") or re.search(r"SANEAMENTO|AGUA|ESGOTO|LIMPEZA URBANA|RESIDUOS", nome):
        return "agua_saneamento_limpeza"
    if c[:2] in ("49", "50", "51") or c.startswith("5229") or c.startswith("5221") or re.search(r"TRANSITO|TRANSPORTE|MOBILIDADE|TRANS\b|TRANS[A-Z]", nome):
        return "transito_transporte"
    if c[:2] in ("62", "63") or re.search(r"INFORMATICA|PROCESSAMENTO DE DADOS|TECNOLOGIA DA INFORMACAO|TECNOLOGIAS", nome):
        return "ti_dados"
    if re.search(r"HABITA|COHAB|MORADIA", nome):
        return "habitacao"
    if c[:2] in ("41", "42", "43") or re.search(r"OBRAS|URBANIZ|PAVIMENTA|INFRAESTRUTURA|DESENVOLVIMENTO URBANO", nome):
        return "obras_urbanizacao"
    if c[:2] == "35" or re.search(r"ENERGIA|ENERGETIC|ELETRIC|ILUMINACAO", nome):
        return "energia_iluminacao"
    if c[:2] == "86" or re.search(r"SAUDE|HOSPITAL", nome):
        return "saude"
    if re.search(r"TURISMO|EVENTOS|CULTURA", nome) or c[:2] in ("79", "90", "91", "93"):
        return "turismo_cultura_eventos"
    if re.search(r"ATIVOS|PARTICIPACOES|DESENVOLVIMENTO|FOMENTO|INVESTIMENTO", nome) or c[:2] in ("64", "66"):
        return "ativos_fomento"
    return "outros"


def esfera(r, nomes_mun):
    nome = norm(r.get("razao_social")) + " | " + norm(r.get("nome_fantasia"))
    uf = r.get("uf") or ""
    mun = norm(r.get("municipio"))
    if RX_MUN.search(nome):
        return "municipal"
    if RX_FED.search(nome):
        return "federal"
    est = ESTADOS.get(uf, "@@")
    homonima = CAPITAIS_HOMONIMAS.get(uf)
    tem_est = re.search(r"\b" + est + r"\b", nome) is not None and (homonima is None or est != homonima)
    if RX_EST.search(nome) or tem_est:
        return "estadual"
    if len(mun) >= 4 and re.search(r"\b" + re.escape(mun) + r"\b", nome):
        return "municipal"
    if uf == "DF":
        return "federal_ou_distrital"
    return "indefinida"


def faixa(p):
    return "ate20" if p <= 20000 else ("20a100" if p <= 100000 else "mais100")


def main():
    fj, uf, pref = sys.argv[1:4]
    d = json.load(open(fj))
    L = [r for r in d["linhas"] if r.get("situacao_cadastral") == 2 and r.get("identificador_matriz_filial") == 1]
    if uf != "BR":
        L = [r for r in L if r.get("uf") == uf]
    pop = {s["D1C"]: int(s["V"]) for s in json.load(open(SIDRA))[1:]}
    esf = collections.Counter()
    esf_nat = collections.Counter()
    mun_ramo = collections.Counter()
    mun_cidades = collections.defaultdict(set)
    mun_faixa = collections.defaultdict(set)
    mun_uf = collections.Counter()
    linhas = []
    for r in L:
        e = esfera(r, None)
        esf[e] += 1
        esf_nat[(e, r.get("codigo_natureza_juridica"))] += 1
        rm = ramo(norm(r.get("razao_social")) + " " + norm(r.get("nome_fantasia")), r.get("cnae_fiscal")) if e == "municipal" else ""
        cod = str(r.get("codigo_municipio_ibge") or "")
        if e == "municipal":
            mun_ramo[rm] += 1
            mun_cidades[rm].add(cod)
            mun_cidades["_todas"].add(cod)
            if cod in pop:
                mun_faixa[faixa(pop[cod])].add(cod)
            mun_uf[r.get("uf")] += 1
        linhas.append({"cnpj": r["cnpj"], "uf": r.get("uf"), "municipio": r.get("municipio"), "codigo_ibge": cod,
                       "natureza": r.get("codigo_natureza_juridica"), "cnae": r.get("cnae_fiscal"), "esfera_inf": e,
                       "ramo": rm, "razao_social": r.get("razao_social"), "nome_fantasia": r.get("nome_fantasia")})
    res = {"uf": uf, "lido_em": d.get("lido_em"), "fonte": d.get("fonte"), "matrizes_ativas": len(L),
           "esfera": dict(esf), "esfera_por_natureza": {f"{a}_{b}": v for (a, b), v in esf_nat.items()},
           "municipais_por_ramo": dict(mun_ramo), "cidades_com_por_ramo": {k: len(v) for k, v in mun_cidades.items()},
           "cidades_com_empresa_municipal_por_faixa": {k: len(v) for k, v in mun_faixa.items()},
           "municipais_por_uf": dict(sorted(mun_uf.items()))}
    json.dump(res, open(pref + "_resumo.json", "w"), ensure_ascii=False, indent=1)
    with open(pref + "_matrizes.csv", "w", newline="", encoding="utf-8") as fo:
        w = csv.DictWriter(fo, fieldnames=list(linhas[0].keys()))
        w.writeheader()
        for x in sorted(linhas, key=lambda x: (x["esfera_inf"], x["uf"] or "", x["municipio"] or "")):
            w.writerow(x)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
