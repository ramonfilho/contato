#!/usr/bin/env python3
"""Conta os orgaos municipais por tipo, por cidade e por faixa de populacao, a partir do cadastro CNPJ
da Receita (espelho minhareceita.org, baixado por mr_natureza.py) e da estimativa de populacao 2025 do
IBGE (SIDRA, tabela 6579, variavel 9324).

Uso: python3 -I orgaos_contagem.py <json_receita> <json_sidra> <uf ou BR> <csv_por_municipio> <json_resumo>
Escrito em 22/10/2026 (ponto 3.2.1: a conta deveria ser feita com todos os orgaos de cada cidade).
"""
import json, csv, re, sys, collections, unicodedata


def norm(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()


FAIXAS = [("ate20", 0, 20000), ("20a100", 20001, 100000), ("mais100", 100001, 10 ** 9)]


def faixa(pop):
    for nome, lo, hi in FAIXAS:
        if lo <= pop <= hi:
            return nome


CNAE_AGUA = {3600601, 3600602, 3701100, 3702900}
RE_CAMARA = re.compile(r"CAMARA MUNICIPAL|CAMARA DE VEREADORES|CAMARA LEGISLATIVA|^CAMARA\b")
RE_PREF = re.compile(r"PREFEITURA|^MUNICIPIO D[EAO]\b|^MUNICIPIO DE\b|^MUNICIPIO\b")
RE_PREV = re.compile(r"PREVID|[A-Z]+PREV\b|\bPREV\b|SEGURIDADE|APOSENTAD")
RE_SAAE = re.compile(r"\bSAAE\b|\bDMAE\b|\bSAMAE\b|\bDAE\b|\bDEMAE\b|\bDAEM\b|\bSAE\b|AGUA E ESGOTO|AGUA, ESGOTO|AGUAS E ESGOTO|AGUA E SANEAMENTO|SANEAMENTO")
RE_CONSELHO = re.compile(r"^CONSELHO\b|\bCONSELHO MUNICIPAL\b|\bCONSELHO COMUNITARIO\b")
RE_FMS = re.compile(r"FUNDO .*SAUDE|^FMS\b|FUNDO DE SAUDE")
RE_FMAS = re.compile(r"FUNDO .*ASSISTENCIA SOCIAL|^FMAS\b")
RE_FUNDO = re.compile(r"\bFUNDO\b|^FM[A-Z]{1,4}\b|\bFUMDEC\b|\bFUNDEB\b")
RE_CONS = re.compile(r"CONSORCIO|\bCIS\b|\bCIM\b|\bCISAB\b")

CLASSES = ["prefeitura", "camara", "rpps", "saae", "conselho", "fundo_saude", "fundo_assistencia", "fundo_outro",
           "consorcio", "autarquia_outra", "fundacao", "orgao_autonomo", "exec_outro"]


def classifica(r):
    nat = str(r.get("codigo_natureza_juridica") or "")
    nome = norm(r.get("razao_social"))
    cnae = r.get("cnae_fiscal")
    if nat == "1066" or RE_CAMARA.search(nome):
        return "camara"
    if nat in ("1244", "1031") and RE_PREF.search(nome):
        return "prefeitura"
    if cnae == 8430200 or RE_PREV.search(nome):
        return "rpps"
    if cnae in CNAE_AGUA or RE_SAAE.search(nome):
        return "saae"
    if RE_CONSELHO.search(nome):
        return "conselho"
    if RE_FMS.search(nome):
        return "fundo_saude"
    if RE_FMAS.search(nome):
        return "fundo_assistencia"
    if RE_FUNDO.search(nome) or nat in ("1333", "1309"):
        return "fundo_outro"
    if nat in ("1210", "1228") or RE_CONS.search(nome):
        return "consorcio"
    if nat == "1120":
        return "autarquia_outra"
    if nat in ("1155", "1279"):
        return "fundacao"
    if nat == "1180":
        return "orgao_autonomo"
    return "exec_outro"


def main():
    jr, js, uf, csv_out, json_out = sys.argv[1:6]
    dados = json.load(open(jr))
    linhas = [r for r in dados["linhas"] if r.get("situacao_cadastral") == 2]
    sidra = json.load(open(js))[1:]
    pop = {}
    for s in sidra:
        cod = s["D1C"]
        if uf == "BR" or cod.startswith(uf_cod(uf)):
            pop[cod] = (s["D1N"], int(s["V"]))
    # cidades por faixa, pela populacao
    cidades_faixa = collections.Counter(faixa(p) for _, p in pop.values())
    # classificacao
    por_mun = collections.defaultdict(lambda: collections.Counter())
    filiais = collections.Counter()
    exemplos = collections.defaultdict(list)
    sem_mun = 0
    for r in linhas:
        c = classifica(r)
        cod = str(r.get("codigo_municipio_ibge") or "")
        if cod not in pop:
            sem_mun += 1
            continue
        if r.get("identificador_matriz_filial") == 1:
            por_mun[cod][c] += 1
            if len(exemplos[c]) < 3:
                exemplos[c].append(r.get("razao_social"))
        else:
            filiais[c] += 1
    # resumo por classe
    resumo = {"uf": uf, "linhas_ativas": len(linhas), "sem_municipio_na_populacao": sem_mun,
              "cidades": len(pop), "cidades_por_faixa": dict(cidades_faixa), "classes": {}, "filiais": dict(filiais),
              "exemplos": dict(exemplos)}
    for c in CLASSES:
        n = sum(m[c] for m in por_mun.values())
        muns = [cod for cod, m in por_mun.items() if m[c] > 0]
        por_faixa_mun = collections.Counter(faixa(pop[cod][1]) for cod in muns)
        por_faixa_n = collections.Counter()
        for cod in muns:
            por_faixa_n[faixa(pop[cod][1])] += por_mun[cod][c]
        resumo["classes"][c] = {"unidades_matriz": n, "cidades_com": len(muns),
                                "cidades_com_por_faixa": dict(por_faixa_mun), "unidades_por_faixa": dict(por_faixa_n),
                                "cidades_com_mais_de_uma": sum(1 for cod in muns if por_mun[cod][c] > 1)}
    # csv por municipio
    with open(csv_out, "w", newline="", encoding="utf-8") as fo:
        w = csv.writer(fo)
        w.writerow(["codigo_ibge", "municipio", "populacao_2025", "faixa"] + CLASSES + ["total_matrizes"])
        for cod in sorted(pop):
            nome, p = pop[cod]
            m = por_mun.get(cod, collections.Counter())
            w.writerow([cod, nome, p, faixa(p)] + [m[c] for c in CLASSES] + [sum(m.values())])
    json.dump(resumo, open(json_out, "w"), ensure_ascii=False, indent=1)
    print(f"UF {uf}: {len(linhas)} estabelecimentos ativos, {sem_mun} sem municipio na tabela de populacao, {len(pop)} cidades, faixas {dict(cidades_faixa)}")
    print("classe, unidades (matriz), cidades com ao menos uma, cidades por faixa, unidades por faixa, cidades com mais de uma, filiais")
    for c in CLASSES:
        k = resumo["classes"][c]
        print(f"{c}: {k['unidades_matriz']} unidades, {k['cidades_com']} cidades, {k['cidades_com_por_faixa']}, {k['unidades_por_faixa']}, mais de uma em {k['cidades_com_mais_de_uma']}, filiais {filiais[c]}")
        print("   ex.:", exemplos[c])


def uf_cod(uf):
    return {"MG": "31", "SP": "35", "RJ": "33", "ES": "32", "BA": "29", "PR": "41", "SC": "42", "RS": "43", "GO": "52"}[uf]


if __name__ == "__main__":
    main()
