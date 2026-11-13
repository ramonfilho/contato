#!/usr/bin/env python3
"""Classificacao fina dos CNPJs municipais (cadastro da Receita, espelho minhareceita.org) em tipos de
comprador, por razao social, nome fantasia, natureza juridica e CNAE. Conta por tipo os CNPJs matriz
ativos, as cidades com ao menos um e a divisao por faixa de populacao (IBGE 2025, SIDRA 6579).

Uso:
  python3 -I classifica_fino.py <saida_prefixo> <uf ou BR> <json_receita> [<json_receita> ...]
O SIDRA vem de ../../sistemas/munic/populacao_2025_sidra_2026-10-22.json (caminho fixo abaixo).
Escrito em 24/10/2026 para o ponto "de onde tiramos 5 orgaos por cidade?".
"""
import json, csv, re, sys, os, collections, unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
SIDRA = os.path.join(AQUI, "..", "..", "sistemas", "munic", "populacao_2025_sidra_2026-10-22.json")


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()).strip()


FAIXAS = [("ate20", 0, 20000), ("20a100", 20001, 100000), ("mais100", 100001, 10 ** 9)]


def faixa(pop):
    for nome, lo, hi in FAIXAS:
        if lo <= pop <= hi:
            return nome


CNAE_AGUA = {3600601, 3600602, 3701100, 3702900}
RE_CAMARA = re.compile(r"CAMARA MUNICIPAL|CAMARA DE VEREADORES|CAMARA LEGISLATIVA|^CAMARA\b|PODER LEGISLATIVO")
RE_PREF = re.compile(r"PREFEITURA|^MUNICIPIO\b|^MUNICIPALIDADE|^MUN\.? DE\b")
RE_ORGAO_NOME = re.compile(r"^(FUNDO|FUNDACAO|SECRETARIA|SEC\.|DEPARTAMENTO|COORDENADORIA|COORD\.|CONSELHO|DIRETORIA|GABINETE|SUPERINTENDENCIA|DIVISAO|SETOR|SERVICO|INSTITUTO|AUTARQUIA|AGENCIA|HOSPITAL|COMISSAO|COMDEC|COMPDEC|PROCON|GUARDA|ESCOLA|CENTRO|NUCLEO|PROGRAMA|SISTEMA|CONTROLADORIA|PROCURADORIA|OUVIDORIA|ASSESSORIA|UNIDADE|FMS|FMAS|FIA|FME|FMC)\b")
RE_PREV = re.compile(r"PREVID|[A-Z]+PREV\b|\bPREV\b|SEGURIDADE|APOSENTAD|PENSOES|\bRPPS\b")
RE_SAAE_OPER = re.compile(r"\bSAAE\b|\bDMAE\b|\bSAMAE\b|\bDAE\b|\bDEMAE\b|\bDAEM\b|\bSAE\b|\bDAAE\b|\bSEMAE\b|\bSAEE\b|\bDAEP\b|SERVICO AUTONOMO|AGUA E ESGOTO|AGUA, ESGOTO|AGUAS E ESGOTO|AGUA E SANEAMENTO|AGUA, SANEAMENTO|ABASTECIMENTO DE AGUA|DEPARTAMENTO (MUNICIPAL )?DE AGUA|SERVICO (MUNICIPAL )?DE (AGUA|SANEAMENTO)|DEPARTAMENTO (MUNICIPAL )?DE SANEAMENTO|SANEAMENTO URBANO|SANEAMENTO AMBIENTAL MUNICIPAL")
RE_CONSELHO = re.compile(r"^CONSELHO\b|^CONS\. |\bCONSELHO MUNICIPAL\b|\bCONSELHO COMUNITARIO\b|^CMDCA\b|^COMSEA\b|^CMDI\b|^CMAS\b|^CMS\b|^COMDICA\b|^CODEMA\b|^COMAD\b|^CONSEP\b|^CONDECA\b|^CMDR\b|^CMDRS\b")
RE_CONSORCIO = re.compile(r"CONSORCIO|^CIS[A-Z]*\b|^CIM[A-Z]*\b")
RE_REGULA = re.compile(r"AGENCIA REGULADORA|AGENCIA (MUNICIPAL |INTERMUNICIPAL )?DE REGULACAO|\bREGULACAO DOS SERVICOS|^ARS[A-Z]*\b|^AR[A-Z]{2,5} -")
RE_FUNDO_NOME = re.compile(r"^(FUNDO|FUNDOS|FUNDEB|FUNDEF|FIA|FMS|FMAS|FMDCA|FUMCAD|FMI|FMC|FME|FMHIS|FHIS|FMMA|FUNDEMA|FUMTUR|FUNCULTURA|FUNESP|FUMDEC|FMDC|FMSB|FUMSAB|FUNREBOM|FUNSET)\b|^F\.?M\.? ?[A-Z]{1,4}\b.*FUNDO|^[A-Z]{2,10} ?- ?FUNDO\b|\bFUNDO MUNICIPAL\b|^FUNDO\b")
RE_HOSP = re.compile(r"HOSPITAL|HOSPITALAR|PRONTO SOCORRO|PRONTO-SOCORRO|POLICLINICA|MATERNIDADE|\bUPA\b|FUNDACAO (MUNICIPAL )?(DE )?SAUDE|FUNDACAO DE SAUDE|SANTA CASA")

# temas, na ordem de prioridade (o primeiro que casa vence)
TEMAS = [
    ("rpps", RE_PREV),
    ("transporte_escolar", re.compile(r"TRANSPORTE ESCOLAR|TRANSPORTE ESTUDANTIL|TRANSPORTE DE ESTUDANTES|TRANSPORTE UNIVERSITARIO")),
    ("defesa_civil", re.compile(r"DEFESA CIVIL|\bCOMDEC\b|\bCOMPDEC\b|PROTECAO CIVIL|CALAMIDADE|\bDEFESA E PROTECAO CIVIL")),
    ("crianca", re.compile(r"CRIANCA|ADOLESC|ADOLECENTE|ADOLECENCIA|INFANCIA|INFANTO|\bFIA\b|\bFMDCA\b|\bCMDCA\b|\bFUMCAD\b|\bFMIA\b|\bMENOR\b|\bMENORES\b|JUVENTUDE")),
    ("idoso", re.compile(r"IDOS|TERCEIRA IDADE|\bFMI\b|PESSOA IDOSA|ENVELHEC")),
    ("consumidor", re.compile(r"CONSUMIDOR|PROCON|\bFMDC\b|\bFUNCON\b|\bFMPDC\b")),
    ("saneamento", re.compile(r"SANEAMENTO|ESGOTO|RESIDUOS|LIMPEZA URBANA|\bFMSB\b|\bFUMSAB\b|COLETA DE LIXO|RECURSOS HIDRICOS")),  # sem AGUA: casa nome de cidade (Aguas Formosas, Cataguases)
    ("saude", re.compile(r"SAUDE|\bFMS\b|\bSUS\b|HOSPITAL|VIGILANCIA SANITARIA|EPIDEMIOLOG|ZOONOSES")),
    ("assistencia", re.compile(r"ASSISTENCIA SOCIAL|ASSITENCIA SOCIAL|ASSISTENCIA E DESENVOLVIMENTO SOCIAL|\bFMAS\b|\bFUMAS\b|PROMOCAO SOCIAL|DESENVOLVIMENTO SOCIAL|ACAO SOCIAL|BEM ESTAR SOCIAL|BEM-ESTAR SOCIAL|ASSISTENCIA SOCIA|DESENVOLVIMENTO HUMANO|INCLUSAO SOCIAL|\bCRAS\b|\bCREAS\b|POLITICAS SOCIAIS")),
    ("educacao", re.compile(r"EDUCA|EDUCAO|ENSINO|FUNDEB|FUNDEF|ESCOLA|ESCOLAR|MAGISTERIO|SALARIO.EDUCACAO|CRECHE")),
    ("esporte", re.compile(r"ESPORT|DESPORT|LAZER|\bFUNDESP\b|\bFUNESP\b|ATLETA")),
    ("meio_ambiente", re.compile(r"MEIO AMBIENTE|MEIO-AMBIENTE|AMBIENTAL|\bCODEMA\b|\bFMMA\b|\bFUNDEMA\b|ANIMAIS|ANIMAL\b|RECURSOS HIDRICOS|FLORESTA|BACIA|\bCLIMA|MUDANCAS CLIMATICAS")),
    ("habitacao", re.compile(r"HABITA|MORADIA|\bFMHIS\b|\bFHIS\b|REGULARIZACAO FUNDIARIA|HABITACIONAL")),
    ("cultura", re.compile(r"CULTUR|PATRIMONIO (HISTORICO|CULTURAL|ARTISTICO)|PATRIMONIO\b|\bFMC\b|\bARTE\b|ARTES\b|MUSEU|BIBLIOTECA|HISTORIC|LEI ALDIR|PAULO GUSTAVO|TEATRO|BANDA")),
    ("turismo", re.compile(r"TURIS")),
    ("transito", re.compile(r"TRANSITO|MOBILIDADE|TRANSPORTE|TRANSPORTES|\bFUNSET\b|\bMULTAS\b|ESTACIONAMENTO")),
    ("seguranca_publica", re.compile(r"SEGURANCA PUBLICA|SEGURANCA CIDADA|POLITICAS PENAIS|GUARDA MUNICIPAL|GUARDA CIVIL|DROGAS|ANTIDROGAS|BOMBEIRO|\bFUNREBOM\b|SEGURANCA E ORDEM|PENITENC")),
    ("mulher", re.compile(r"MULHER|MULHERES|GENERO")),
    ("deficiencia", re.compile(r"DEFICIEN|\bPCD\b|NECESSIDADES ESPECIAIS|PORTADOR")),
    ("igualdade_racial", re.compile(r"IGUALDADE RACIAL|RACIAL|NEGRO|QUILOMB|INDIGENA")),
    ("seguranca_alimentar", re.compile(r"SEGURANCA ALIMENTAR|NUTRICION|ALIMENTACAO")),
    ("rural", re.compile(r"RURAL|AGRICULT|AGROPEC|AGRARI|PECUARIA|ABASTECIMENTO|AGRONEGOCIO")),
    ("fazenda", re.compile(r"FAZENDA|FINANC|TRIBUT|ARRECAD|\bRECEITA\b|ADMINISTRACAO E FINANCAS|PLANEJAMENTO E FINAN|ORCAMENTO|TESOURO|DIVIDA")),
    ("obras", re.compile(r"\bOBRAS\b|INFRAESTRUTURA|INFRA-ESTRUTURA|SERVICOS URBANOS|URBANISMO|URBANIZACAO|ILUMINACAO|COSIP|\bCIP\b|ESTRADAS|VIACAO|PAVIMENTA")),
    ("desenvolvimento", re.compile(r"DESENVOLVIMENTO ECONOMICO|DESENVOLVIMENTO URBANO|DESENVOLVIMENTO MUNICIPAL|INDUSTRIA|COMERCIO|EMPREGO|TRABALHO|RENDA|EMPREENDED|MICROCREDITO|INOVACAO|CIENCIA E TECNOLOGIA|DESENVOLVIMENTO")),
    ("administracao", re.compile(r"ADMINISTRACAO|GOVERNO|GABINETE|PLANEJAMENTO|GESTAO|CONTROLADORIA|PROCURADORIA|COMUNICACAO|RECURSOS HUMANOS")),
]


def tema(nome):
    for t, rx in TEMAS:
        if rx.search(nome):
            return t
    return "outro"


FUNDO_TIPO = {"saude": "fundo_saude", "assistencia": "fundo_assistencia", "educacao": "fundo_educacao",
              "transporte_escolar": "fundo_educacao", "crianca": "fundo_crianca", "idoso": "fundo_idoso",
              "meio_ambiente": "fundo_meio_ambiente", "habitacao": "fundo_habitacao", "cultura": "fundo_cultura",
              "esporte": "fundo_esporte", "defesa_civil": "fundo_defesa_civil", "transito": "fundo_transito",
              "saneamento": "fundo_saneamento", "consumidor": "fundo_consumidor", "turismo": "fundo_turismo"}
SEC_TIPO = {"saude": "secretaria_saude", "educacao": "secretaria_educacao", "transporte_escolar": "secretaria_educacao",
            "assistencia": "secretaria_assistencia", "fazenda": "secretaria_fazenda", "obras": "secretaria_obras"}

TIPOS = ["prefeitura", "camara", "fundo_saude", "fundo_assistencia", "fundo_educacao", "fundo_crianca", "fundo_idoso",
         "fundo_meio_ambiente", "fundo_habitacao", "fundo_cultura", "fundo_esporte", "fundo_defesa_civil",
         "fundo_transito", "fundo_saneamento", "fundo_consumidor", "fundo_turismo", "fundo_outro",
         "hospital_fundacao_saude", "transito_autarquia_ou_orgao", "saae", "rpps", "instituto_cultura_esporte_educacao",
         "procon", "agencia_reguladora", "consorcio", "conselho", "coordenadoria_defesa_civil",
         "secretaria_saude", "secretaria_educacao", "secretaria_assistencia", "secretaria_fazenda", "secretaria_obras",
         "secretaria_outra", "autarquia_outra", "fundacao_outra", "outros"]


def classifica(r):
    """Devolve (tipo, subtema). Regra: natureza diz a forma (fundo, autarquia, fundacao, orgao),
    o nome diz o tema. O primeiro teste que casa vence."""
    nat = str(r.get("codigo_natureza_juridica") or "")
    nome = norm(r.get("razao_social"))
    fant = norm(r.get("nome_fantasia"))
    cnae = r.get("cnae_fiscal")
    tm = tema(nome)
    if tm == "outro" and fant:
        tm = tema(fant)
    eh_fundo_nat = nat in ("1333", "1309")
    eh_fundo_nome = bool(RE_FUNDO_NOME.search(nome))
    if nat == "1066" or RE_CAMARA.search(nome):
        return "camara", ""
    if nat == "1244" and not RE_ORGAO_NOME.search(nome):
        return "prefeitura", ""
    if nat in ("1031", "1244") and RE_PREF.search(nome) and not RE_ORGAO_NOME.search(nome):
        return "prefeitura", ""
    if RE_REGULA.search(nome) or (cnae == 8413200 and nat == "1120" and "REGULA" in nome):
        return "agencia_reguladora", ""
    if nat in ("1210", "1228") or RE_CONSORCIO.search(nome):
        return "consorcio", tm
    if cnae == 8430200 or tm == "rpps":
        if not RE_CONSELHO.search(nome):
            return "rpps", ""
    if RE_CONSELHO.search(nome) and not eh_fundo_nat and not eh_fundo_nome:
        return "conselho", tm
    if not eh_fundo_nome and (RE_SAAE_OPER.search(nome) or (cnae in CNAE_AGUA and not eh_fundo_nat)):
        return "saae", ""
    if eh_fundo_nat or eh_fundo_nome:
        return FUNDO_TIPO.get(tm, "fundo_outro"), tm
    if tm == "consumidor":
        return "procon", ""
    if RE_HOSP.search(nome) or (cnae and str(cnae).startswith("861")):
        return "hospital_fundacao_saude", ""
    if tm == "transito":
        return "transito_autarquia_ou_orgao", ""
    if (nat in ("1120", "1155", "1279", "1180") or nome.startswith("FUNDACAO") or nome.startswith("INSTITUTO")) and not re.match(r"(SECRETARIA|DEPARTAMENTO|SEC\.)", nome):
        if tm in ("cultura", "esporte", "educacao", "turismo"):
            return "instituto_cultura_esporte_educacao", tm
    if tm == "defesa_civil":
        return "coordenadoria_defesa_civil", ""
    if nat == "1120":
        return "autarquia_outra", tm
    if nat in ("1155", "1279"):
        return "fundacao_outra", tm
    if nat in ("1031", "1180", "1244"):
        return SEC_TIPO.get(tm, "secretaria_outra"), tm
    return "outros", tm


UF_COD = {"11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO", "21": "MA", "22": "PI",
          "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA", "31": "MG", "32": "ES",
          "33": "RJ", "35": "SP", "41": "PR", "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF"}


def main():
    prefixo, uf = sys.argv[1], sys.argv[2]
    linhas = []
    lidos = []
    for f in sys.argv[3:]:
        d = json.load(open(f))
        lidos.append({"arquivo": os.path.basename(f), "lido_em": d.get("lido_em"), "fonte": d.get("fonte"), "linhas": len(d["linhas"])})
        linhas += [r for r in d["linhas"] if r.get("situacao_cadastral") == 2]
    if uf != "BR":
        linhas = [r for r in linhas if r.get("uf") == uf]
    # deduplica por CNPJ (os arquivos podem se sobrepor)
    vist = {}
    for r in linhas:
        vist[r["cnpj"]] = r
    linhas = list(vist.values())
    sidra = json.load(open(SIDRA))[1:]
    pop = {}
    for s in sidra:
        cod = s["D1C"]
        if uf == "BR" or UF_COD.get(cod[:2]) == uf:
            pop[cod] = (s["D1N"], int(s["V"]))
    cidades_faixa = collections.Counter(faixa(p) for _, p in pop.values())
    cidades_uf = collections.Counter(UF_COD[c[:2]] for c in pop)
    por_mun = collections.defaultdict(collections.Counter)
    filiais = collections.Counter()
    sub = collections.defaultdict(collections.Counter)
    exemplos = collections.defaultdict(list)
    por_nat = collections.defaultdict(collections.Counter)
    sem_mun = 0
    linhas_cls = []
    for r in linhas:
        t, s = classifica(r)
        cod = str(r.get("codigo_municipio_ibge") or "")
        matriz = r.get("identificador_matriz_filial") == 1
        linhas_cls.append({"cnpj": r["cnpj"], "uf": r.get("uf"), "codigo_ibge": cod, "municipio": r.get("municipio"),
                           "natureza": r.get("codigo_natureza_juridica"), "cnae": r.get("cnae_fiscal"),
                           "matriz": int(matriz), "tipo": t, "subtema": s, "razao_social": r.get("razao_social"),
                           "nome_fantasia": r.get("nome_fantasia")})
        if cod not in pop:
            sem_mun += 1
            continue
        if matriz:
            por_mun[cod][t] += 1
            sub[t][s] += 1
            por_nat[t][str(r.get("codigo_natureza_juridica"))] += 1
            if len(exemplos[t]) < 4:
                exemplos[t].append(r.get("razao_social"))
        else:
            filiais[t] += 1
    resumo = {"uf": uf, "lidos": lidos, "linhas_ativas": len(linhas), "matrizes_ativas": sum(sum(m.values()) for m in por_mun.values()),
              "sem_municipio_na_populacao": sem_mun, "cidades": len(pop), "cidades_por_faixa": dict(cidades_faixa),
              "tipos": {}}
    for t in TIPOS:
        muns = [c for c, m in por_mun.items() if m[t] > 0]
        k = {"unidades_matriz": sum(m[t] for m in por_mun.values()), "cidades_com": len(muns),
             "cidades_com_por_faixa": {f: 0 for f, _, _ in FAIXAS}, "unidades_por_faixa": {f: 0 for f, _, _ in FAIXAS},
             "cidades_com_mais_de_uma": sum(1 for c in muns if por_mun[c][t] > 1), "filiais_ativas": filiais[t],
             "por_natureza": dict(por_nat[t]), "subtemas": dict(sub[t].most_common()), "exemplos": exemplos[t]}
        for c in muns:
            k["cidades_com_por_faixa"][faixa(pop[c][1])] += 1
            k["unidades_por_faixa"][faixa(pop[c][1])] += por_mun[c][t]
        if uf == "BR":
            k["cidades_com_por_uf"] = dict(sorted(collections.Counter(UF_COD[c[:2]] for c in muns).items()))
        resumo["tipos"][t] = k
    if uf == "BR":
        resumo["cidades_por_uf"] = dict(sorted(cidades_uf.items()))
    with open(prefixo + "_por_municipio.csv", "w", newline="", encoding="utf-8") as fo:
        w = csv.writer(fo)
        w.writerow(["codigo_ibge", "municipio", "uf", "populacao_2025", "faixa"] + TIPOS + ["total_matrizes"])
        for cod in sorted(pop):
            nome, p = pop[cod]
            m = por_mun.get(cod, collections.Counter())
            w.writerow([cod, nome, UF_COD[cod[:2]], p, faixa(p)] + [m[t] for t in TIPOS] + [sum(m.values())])
    with open(prefixo + "_cnpjs_classificados.csv", "w", newline="", encoding="utf-8") as fo:
        w = csv.DictWriter(fo, fieldnames=list(linhas_cls[0].keys()))
        w.writeheader()
        for x in sorted(linhas_cls, key=lambda x: (x["uf"] or "", x["codigo_ibge"], x["tipo"])):
            w.writerow(x)
    json.dump(resumo, open(prefixo + "_resumo.json", "w"), ensure_ascii=False, indent=1)
    print(f"{uf}: {len(linhas)} ativos, {resumo['matrizes_ativas']} matrizes com municipio, {sem_mun} sem municipio, {len(pop)} cidades {dict(cidades_faixa)}")
    print("tipo | matrizes | cidades | cid ate20/20a100/mais100 | filiais | naturezas")
    for t in TIPOS:
        k = resumo["tipos"][t]
        f = k["cidades_com_por_faixa"]
        print(f"{t} | {k['unidades_matriz']} | {k['cidades_com']} | {f['ate20']}/{f['20a100']}/{f['mais100']} | {k['filiais_ativas']} | {k['por_natureza']}")


if __name__ == "__main__":
    main()
