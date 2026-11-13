#!/usr/bin/env python3
"""Lucro da carteira de prefeituras, versão 3: o escopo real de quem compra (pergunta do Ramon de 24/10/2026,
"de onde tiramos 5 órgãos por cidade? São só esses mesmos que podem comprar?"). python3 puro, sem dependência.

Copiado de pesquisas/lucro_estimado_v2.py (22/10/2026) em 24/10/2026 às 15:37. A lógica de ano 1, ano 2, regime,
Simples nos Anexos III e V e Lucro Presumido acima de R$ 3,6 milhões é a mesma da v2. O que mudou está marcado "v3:".
As medições de 24/10 estão em pesquisas/escopo_compradores_2026-10-24/ (arquivos 01 a 04) e a resposta ao Ramon em
05_escopo_real.md, na mesma pasta.

Rode: python3 lucro_estimado_v3.py                         (frases e tabelas em Markdown)
      python3 lucro_estimado_v3.py --json deck_numeros_v3.json  (grava também os números do deck)
      python3 lucro_estimado_v3.py --comissao 0.10          (repete a conta com a comissão de quem indica)

Convenção: [inf] é inferência, [nv] é fato que não deu para conferir, [estimativa] é premissa sem medição.
"""
import json
import math
import sys

# 1. Cidades por faixa de população. IBGE, estimativa de população 2025, SIDRA tabela 6579 variável 9324,
#    https://apisidra.ibge.gov.br/values/t/6579/n6/all/v/9324/p/2025, lida em 22/10/2026 às 14:31 (igual à v2).
FAIXAS = ["ate20", "20a100", "mais100"]
NOME_FAIXA = {"ate20": "até 20 mil", "20a100": "20 mil a 100 mil", "mais100": "acima de 100 mil"}
CIDADES = {"MG": {"ate20": 663, "20a100": 154, "mais100": 36},
           "BR": {"ate20": 3819, "20a100": 1414, "mais100": 338}}

# 2. v3: cidades com ao menos um comprador do tipo, por faixa, com CNPJ próprio. Fonte: cadastro CNPJ da Receita pelo
#    espelho minhareceita.org (Minas lido em 22/10/2026 às 14:31, o resto do Brasil em 24/10/2026 de 14:57 a 15:03),
#    classificado por scripts/classifica_fino.py em 24/10/2026 às 15:22:23 (arquivos MG_fino_2026-10-24_por_municipio.csv
#    e BR_fino_2026-10-24_por_municipio.csv desta pasta). Contagem por faixa refeita nesta tarefa às 15:36:27.
#    RPPS: lista oficial "CNPJ ente x CNPJ UG atualizado até 31/07/2025" (dados/sistemas/rpps/cnpj_ente_ug_2025-07-31.csv,
#    contada em 22/10/2026 às 14:33): 218 municípios em Minas e 2.092 no Brasil. A Receita dá 245 e 2.323, porque conta
#    fundos de regimes extintos (01_universo_municipal.md, lacuna 3).
#    v3, SAAE: a v2 usava 281 cidades em Minas e 1.429 no Brasil [estimativa]. A regra de 22/10 aceitava a palavra
#    "SANEAMENTO" e contou 165 fundos de saneamento, 6 agências reguladoras e 5 consórcios como SAAE. A contagem de 24/10
#    dá 121 em Minas e 658 no Brasil, contados nas 27 UFs (01_universo_municipal.md, item 3).
#    v3, "saude" troca o "fms" da v2: o comprador do 3.4 é a Saúde (fundo ou secretaria), que em Minas compra quase sempre
#    pelo CNPJ da prefeitura (03_quem_compra_no_pncp.md, "Compra em nome próprio"). A existência continua a do fundo.
#    v3, novos: "fmas" (fundo de assistência social) e "hosp" (hospital ou fundação municipal de saúde).
ORGAOS = {
    "MG": {"camara": {"ate20": 662, "20a100": 154, "mais100": 36},
           "saude": {"ate20": 663, "20a100": 153, "mais100": 36},
           "fmas": {"ate20": 652, "20a100": 152, "mais100": 35},
           "saae": {"ate20": 59, "20a100": 48, "mais100": 14},
           "rpps": {"ate20": 126, "20a100": 64, "mais100": 28},
           "hosp": {"ate20": 23, "20a100": 13, "mais100": 3}},
    "BR": {"camara": {"ate20": 3813, "20a100": 1413, "mais100": 337},
           "saude": {"ate20": 3797, "20a100": 1405, "mais100": 334},
           "fmas": {"ate20": 3706, "20a100": 1380, "mais100": 330},
           "saae": {"ate20": 272, "20a100": 288, "mais100": 98},
           "rpps": {"ate20": 1153, "20a100": 669, "mais100": 270},
           "hosp": {"ate20": 168, "20a100": 89, "mais100": 50}},
}
NOME_ORGAO = {"camara": "Câmara", "saude": "Saúde (fundo ou secretaria)", "fmas": "Fundo de assistência social",
              "saae": "SAAE", "rpps": "RPPS", "hosp": "Hospital ou fundação municipal de saúde"}

# 2b. v3: compradores fora da cidade, numa linha separada da carteira por cidade (para não inflar a conta da cidade).
#    Consórcio público: 192 com sede em Minas e 911 no Brasil (natureza 1210 e 1228, 01_universo_municipal.md, tabela de
#    Minas e do Brasil). Conselho profissional: 29 com sede em Minas (Receita, natureza 1104, 24/10/2026 às 15:00) e 634 no
#    Brasil, 605 regionais e seccionais mais 29 federais (Receita, 24/10/2026 às 15:23), em 02_compradores_fora_do_municipio.md.
FORA = {"MG": {"consorcio": 192, "conselho": 29}, "BR": {"consorcio": 911, "conselho": 634}}
NOME_FORA = {"consorcio": "Consórcio público", "conselho": "Conselho profissional"}
FAIXA_FORA = "20a100"  # [inf] preço e volume de conversas do porte médio para os dois tipos

# 3. Preços da tabela v2 (seção 4 de portfolio/portfolio_prefeituras_v2_2026-10-21.md, lida em 22/10/2026 às 14:25 e de
#    novo em 24/10/2026 às 15:34). Iguais à v2: pref_A, pref_B, camara, ata, saae, rpps, servidor13.
#    v3: "saude" é o 3.4 (antes "fms"). "hosp" é o 3.4, o produto mais próximo da compra vista (FHOMUV de Varginha
#    R$ 10.000 e Fundação Hospitalar de Feira de Santana R$ 59.000, 04_produto_por_comprador.md, seção 4).
#    "fmas" é o 3.1 por faixa, adaptado para CRAS, CadÚnico e Bolsa Família, o produto mais próximo (04, seção 5, item 1,
#    e pesquisa 24, que propôs R$ 17 mil a R$ 27 mil por ano). "camara13" é o 3.13, que o catálogo já dá à câmara.
#    "cons" (consórcio) é o 3.2, R$ 23.020 no ano 1, o produto do catálogo mais perto da mediana de R$ 21.600 por contrato
#    dos 35 consórcios mineiros que compraram algo do núcleo (03, tabela do núcleo G1 a G8).
#    "cpro" (conselho) é o 3.1 de 20 mil a 100 mil, R$ 30.760 no ano 1, entre a mediana do Brasil (R$ 24.000 por contrato,
#    95 conselhos, G1) e a de Minas (R$ 47.040, 7 conselhos, 02, seção 2).
PRECO = {
    "pref_A": ({"ate20": 3000, "20a100": 4000, "mais100": 6000}, {"ate20": 1360, "20a100": 2230, "mais100": 3970}),
    "pref_B": ({"ate20": 12800, "20a100": 13800, "mais100": 15800}, {"ate20": 3070, "20a100": 3940, "mais100": 5680}),
    "camara": ({"ate20": 2000, "20a100": 3000, "mais100": 3000}, {"ate20": 770, "20a100": 2080, "mais100": 2080}),
    "ata": ({f: 6000 for f in FAIXAS}, {f: 3500 for f in FAIXAS}),
    "saae": ({f: 10300 for f in FAIXAS}, {f: 950 for f in FAIXAS}),
    "rpps": ({f: 2500 for f in FAIXAS}, {f: 2510 for f in FAIXAS}),
    "saude": ({f: 5000 for f in FAIXAS}, {f: 2630 for f in FAIXAS}),
    "servidor13": ({f: 3000 for f in FAIXAS}, {f: 2250 for f in FAIXAS}),
    "fmas": ({"ate20": 3000, "20a100": 4000, "mais100": 6000}, {"ate20": 1360, "20a100": 2230, "mais100": 3970}),
    "hosp": ({f: 5000 for f in FAIXAS}, {f: 2630 for f in FAIXAS}),
    "camara13": ({f: 3000 for f in FAIXAS}, {f: 2250 for f in FAIXAS}),
    "cons": ({f: 2500 for f in FAIXAS}, {f: 1710 for f in FAIXAS}),
    "cpro": ({f: 4000 for f in FAIXAS}, {f: 2230 for f in FAIXAS}),
}
NOME_PROD = {"pref_A": "Prefeitura, só atendimento (3.1)", "pref_B": "Prefeitura, pacote da dispensa (3.1, 3.2, Nível 2)",
             "camara": "Câmara (3.6)", "ata": "Câmara, ata por IA (3.10)", "saae": "SAAE (3.5 com Nível 2)",
             "rpps": "RPPS (3.7)", "saude": "Saúde, lembrete de consulta (3.4)", "servidor13": "Prefeitura, assistente do servidor (3.13)",
             "fmas": "Assistência social, atendimento do CRAS e do CadÚnico (3.1 adaptado)",
             "hosp": "Hospital ou fundação municipal, lembrete de consulta (3.4)", "camara13": "Câmara, assistente do servidor (3.13)",
             "cons": "Consórcio, ouvidoria e e-SIC (3.2)", "cpro": "Conselho profissional, atendimento (3.1)"}
SECUNDARIOS = {"ata", "servidor13", "camara13"}  # segundo produto de um órgão que já conta, não é órgão novo
TETO_DISPENSA = 65492.11  # Decreto 12.807/2025. Dobra para consórcio (Lei 14.133, art. 75, § 2º): R$ 130.984,22.

# 4. Carteira por cidade fechada. Cada linha: produto, quem precisa existir ("cidade" vale para toda cidade),
#    probabilidade de fechar dado que o órgão existe e a prefeitura fechou, atraso em meses depois da prefeitura,
#    conversas do órgão em relação às da prefeitura, e número de WhatsApp próprio (0 = não usa WhatsApp).
#    v3: a probabilidade sai da medição do PNCP de Minas, 01/01/2024 a 23/10/2026 (03_quem_compra_no_pncp.md, resultado.json
#    lido às 15:27, e o cruzamento com a classificação fina feito nesta tarefa às 15:35). A régua é a de 03: a fração de
#    cada tipo que comprou algo parecido, dividida pela fração das prefeituras que compraram algo do núcleo (146 de 853,
#    17,1%), arredondada para baixo [inf: a razão entre populações vira chance condicional, o que a medição não prova].
#    A busca do PNCP é por frase, então toda fração é piso.
CARTEIRA_ESPERADA = [
    # Prefeitura: entra primeiro, pacote B em 75% e só atendimento em 25% (igual à v2, [estimativa]).
    ("pref_A", "cidade", 0.25, 0, 1.00, 1),
    ("pref_B", "cidade", 0.75, 0, 1.00, 1),
    # Câmara: 84 de 852 compraram do núcleo (9,9%), razão 0,58, fica 50% (igual à v2).
    ("camara", "camara", 0.50, 6, 0.15, 1),
    # v3, ata: 3 câmaras compraram transcrição ou ata (G5) em 852 (0,35%), razão 0,02. A v2 usava 10% [estimativa].
    ("ata", "camara", 0.02, 9, 0.00, 0),
    # SAAE: 21 dos 121 SAAEs reais compraram do núcleo (17,4%, os outros 3 dos 24 de 03 eram agência ou consórcio),
    # razão 1,02. Fica 50%, como em 03, e a contagem cai de 281 para 121 cidades.
    ("saae", "saae", 0.50, 6, 0.40, 1),
    # v3, RPPS: 9 de 218 compraram do núcleo (4,1%), razão 0,24, cai de 40% para 25%.
    ("rpps", "rpps", 0.25, 6, 0.15, 1),
    # v3, Saúde: o fundo publicou compra no próprio CNPJ em 9 de 867 casos (1%) nas dispensas de jan a ago de 2025, e só
    # 3 fundos compraram algo do núcleo. O lembrete (3.4) passa a ser venda à Saúde pela unidade dela no CNPJ da prefeitura:
    # 19 prefeituras e 1 fundo compraram agendamento ou lembrete (G4), 20 de 853 (2,3%), razão 0,14, fica 10%. A v2 usava 40%.
    ("saude", "saude", 0.10, 6, 0.50, 1),
    # v3, novo, fundo de assistência social: 0 compras parecidas em Minas e 1 no Brasil (G1, Planaltina), mas o dinheiro é
    # carimbado para sistema (Portaria MDS 1.041/2024, art. 11, XII, IGD-PBF) e o mesmo pregão de Espigão D'Oeste fechou o
    # FMAS junto com a prefeitura (R$ 41.694). Fica 5% [estimativa, metade da Saúde, sem medição em Minas].
    ("fmas", "fmas", 0.05, 6, 0.30, 1),
    # v3, novo, hospital ou fundação municipal de saúde: 3 de 39 compraram do núcleo (7,7%), razão 0,45, fica 25% porque a
    # amostra é pequena [inf].
    ("hosp", "hosp", 0.25, 6, 0.30, 1),
    # v3, assistente do servidor na prefeitura: 18 prefeituras compraram IA para servidor (G8), 2,1%, razão 0,12, cai de
    # 15% para 10%. Entra no ano 2, porque no ano 1 estoura o teto junto com o pacote (igual à v2).
    ("servidor13", "cidade", 0.10, 12, 0.20, 0),
    # v3, novo par do catálogo, assistente do servidor na câmara: 11 câmaras compraram (G8), 1,3%, razão 0,08, fica 5%.
    ("camara13", "camara", 0.05, 12, 0.05, 0),
]
# Fora da cidade, em linha separada. Número fechado = fatia das cidades x quantos existem x probabilidade.
FORA_CARTEIRA = [
    # Consórcio: 35 de 181 compraram do núcleo (19,3%), razão 1,13. Fica 50%, a chance da câmara, como 03 propôs [inf].
    ("cons", "consorcio", 0.50, 6, 0.15, 1),
    # Conselho: 10 de 29 compraram do núcleo em Minas (34%), 7 deles chatbot ou WhatsApp. Razão 2,0, limitada a 100%:
    # fecha a mesma fatia de conselhos que de cidades [inf]. Conversas: metade de uma prefeitura média [estimativa].
    ("cpro", "conselho", 1.00, 6, 0.50, 1),
]
# Cidade inteira: cada comprador plausível da cidade fecha o seu produto principal, com os mesmos atrasos.
CARTEIRA_CHEIA = [
    ("pref_B", "cidade", 1.00, 0, 1.00, 1),
    ("camara", "camara", 1.00, 6, 0.15, 1),
    ("saae", "saae", 1.00, 6, 0.40, 1),
    ("rpps", "rpps", 1.00, 6, 0.15, 1),
    ("saude", "saude", 1.00, 6, 0.50, 1),
    ("fmas", "fmas", 1.00, 6, 0.30, 1),
]
PRODUTOS_CIDADE_INTEIRA = ["pref_B", "camara", "saae", "rpps", "saude", "fmas"]

# 5. Fatias de cidades fechadas ao fim do ano 1 e entrada linear ao longo do ano 1 (igual à v2).
FATIAS = [0.01, 0.02, 0.03, 0.05]

# 6. Custos, iguais à v2. Dólar: PTAX venda de 22/10/2026 (série 1 do SGS do Banco Central, lida às 14:31).
USD = 5.0383
# Haiku 5.5 classifica e Sonnet 5.5 responde, sem cache, preços lidos em 21/10/2026 em
# https://docs.anthropic.com/en/docs/about-claude/pricing.
CUSTO_MODELO_RESP_USD = (1500 * 0.10 + 20 * 0.50 + 1500 * 2.00 + 150 * 10.00) / 1e6
RESP_POR_CONVERSA = 7.6  # medido na clínica (decisão 33 de decisoes_base_2026-10-19.md)
CONVERSAS_PREFEITURA = {"ate20": 600, "20a100": 1200, "mais100": 2000}  # por mês [estimativa]
WA_USD_POR_MSG = 0.0068  # https://developers.facebook.com/docs/whatsapp/pricing, lida em 21/10/2026 [estimativa]
WA_GRATIS_POR_NUMERO = 1000
ATA_CUSTO_USD_MES = 15.0  # [estimativa]
SERVIDOR_USD_MES = 150.0  # AWS São Paulo [estimativa]
CIDADES_POR_SERVIDOR = 20  # [estimativa]. v3: cada comprador de fora conta como uma cidade no servidor.
COMISSAO = 0.0
FRACAO_CIDADES_COM_COMISSAO = 0.5

# 7. Imposto, igual à v2. Simples Nacional, Anexos III e V (LC 123/2006 com a redação da LC 155/2016). Acima de
#    R$ 3,6 milhões a conta troca para o Lucro Presumido, com ISS de 5% [estimativa].
ANEXO_III = [(180000, 0.060, 0), (360000, 0.112, 9360), (720000, 0.135, 17640),
             (1800000, 0.160, 35640), (3600000, 0.210, 125640), (4800000, 0.330, 648000)]
ANEXO_V = [(180000, 0.155, 0), (360000, 0.180, 4500), (720000, 0.195, 9900),
           (1800000, 0.205, 17100), (3600000, 0.230, 62100), (4800000, 0.305, 540000)]
SUBLIMITE = 3600000.0
ISS_PRESUMIDO = 0.05

# 8. v3: base de prospecção por assinatura, só para o slide dos dois negócios. Líquido de R$ 19.700 a 24.300 por mês com
#    100 assinantes no primeiro ano (slide "dois-negocios" do deck de 22/10, estudo portfolio/produto_base_prospeccao_2026-10-22.md).
BASE_LIQ_MES = (19700, 24300)


def imposto(receita, tabela):
    """Devolve (imposto, alíquota efetiva, regime) para a receita bruta de 12 meses."""
    if receita <= 0:
        return 0.0, 0.0, "Simples"
    if receita <= SUBLIMITE:
        for teto, aliq, deduz in tabela:
            if receita <= teto:
                al = (receita * aliq - deduz) / receita
                return receita * al, al, "Simples"
    base = 0.32 * receita
    irpj = 0.15 * base + 0.10 * max(0.0, base - 240000)
    csll = 0.09 * base
    pis_cofins = 0.0365 * receita
    iss = ISS_PRESUMIDO * receita
    tot = irpj + csll + pis_cofins + iss
    return tot, tot / receita, "Lucro Presumido"


def tempo(atraso, ano):
    """Entrada linear das cidades no ano 1. Devolve (fração dos setups que cai no ano, meses ativos em média no ano)."""
    d = min(atraso, 12)
    if ano == 1:
        return (12 - d) / 12, (12 - d) ** 2 / 24
    if ano == 2:
        return d / 12, 12 - d ** 2 / 24
    return 0.0, 12.0


def custo_mes(prod, faixa, rel, numeros):
    """Modelo e WhatsApp de um órgão por mês, em R$."""
    if prod == "ata":
        return ATA_CUSTO_USD_MES * USD, 0.0
    respostas = CONVERSAS_PREFEITURA[faixa] * rel * RESP_POR_CONVERSA
    modelo = respostas * CUSTO_MODELO_RESP_USD * USD
    cobradas = max(0.0, respostas - WA_GRATIS_POR_NUMERO * numeros) if numeros else 0.0
    return modelo, cobradas * WA_USD_POR_MSG * USD


def existe(reg, base, faixa):
    return 1.0 if base == "cidade" else ORGAOS[reg][base][faixa] / CIDADES[reg][faixa]


def cenario(reg, fatia, carteira, fora, comissao):
    """fora = lista de linhas de fora da cidade (vazia para a conta só da cidade)."""
    total_cidades = sum(CIDADES[reg].values())
    n_cid = fatia * total_cidades
    out = {}
    for ano in (1, 2, 3):
        r = {"n": n_cid, "setups": 0.0, "mensal": 0.0, "modelo": 0.0, "whatsapp": 0.0, "contratos": 0.0,
             "orgaos": 0.0, "por_prod": {}, "fora_n": 0.0, "fora_receita": 0.0, "fora_por_tipo": {}}
        for prod, base, p, d, rel, nums in carteira:
            fs, meses = tempo(d, ano)
            rec_p = 0.0
            for f in FAIXAS:
                n = fatia * CIDADES[reg][f] * existe(reg, base, f) * p
                setup, mensal = PRECO[prod][0][f], PRECO[prod][1][f]
                r["setups"] += n * fs * setup
                r["mensal"] += n * meses * mensal
                rec_p += n * fs * setup + n * meses * mensal
                m, w = custo_mes(prod, f, rel, nums)
                r["modelo"] += n * meses * m
                r["whatsapp"] += n * meses * w
                r["contratos"] += n
                if prod not in SECUNDARIOS:
                    r["orgaos"] += n
            r["por_prod"][prod] = rec_p
        for prod, base, p, d, rel, nums in fora:
            fs, meses = tempo(d, ano)
            f = FAIXA_FORA
            n = fatia * FORA[reg][base] * p
            setup, mensal = PRECO[prod][0][f], PRECO[prod][1][f]
            rec = n * fs * setup + n * meses * mensal
            r["setups"] += n * fs * setup
            r["mensal"] += n * meses * mensal
            m, w = custo_mes(prod, f, rel, nums)
            r["modelo"] += n * meses * m
            r["whatsapp"] += n * meses * w
            r["fora_n"] += n
            r["fora_receita"] += rec
            r["fora_por_tipo"][base] = {"fechados": n, "receita": rec}
            r["por_prod"][prod] = rec
        r["receita"] = r["setups"] + r["mensal"]
        r["servidor"] = math.ceil((n_cid + r["fora_n"]) / CIDADES_POR_SERVIDOR) * SERVIDOR_USD_MES * USD * 12
        r["comissao"] = r["receita"] * comissao * FRACAO_CIDADES_COM_COMISSAO
        custos = r["modelo"] + r["whatsapp"] + r["servidor"] + r["comissao"]
        for nome, tab in (("III", ANEXO_III), ("V", ANEXO_V)):
            imp, al, regime = imposto(r["receita"], tab)
            r["imposto_" + nome], r["aliq_" + nome], r["regime_" + nome] = imp, al, regime
            r["lucro_" + nome] = r["receita"] - custos - imp
        out[ano] = r
    return out


def brl(v):
    s = f"{v:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "R$ " + s


def pct(v):
    return f"{100 * v:.1f}%".replace(".", ",")


def num(v, casas=0):
    return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def mil(v):
    """R$ em mil ou milhão, para título de slide."""
    if abs(v) >= 1e6:
        return "R$ " + num(v / 1e6, 2) + (" milhão" if abs(v) < 2e6 else " milhões")
    return "R$ " + num(v / 1e3, 0) + " mil"


def mensal_por_cidade(reg, carteira):
    tot = {f: 0.0 for f in FAIXAS}
    for prod, base, p, d, rel, nums in carteira:
        for f in FAIXAS:
            tot[f] += existe(reg, base, f) * p * PRECO[prod][1][f]
    n = sum(CIDADES[reg].values())
    media = sum(tot[f] * CIDADES[reg][f] for f in FAIXAS) / n
    return media, tot


def compradores_por_cidade(reg):
    """Média de compradores com CNPJ e orçamento próprios que existem por cidade (prefeitura mais os tipos de ORGAOS)."""
    por_faixa = {}
    for f in FAIXAS:
        por_faixa[f] = 1.0 + sum(ORGAOS[reg][t][f] / CIDADES[reg][f] for t in ORGAOS[reg])
    n = sum(CIDADES[reg].values())
    media = sum(por_faixa[f] * CIDADES[reg][f] for f in FAIXAS) / n
    return media, por_faixa


def cidade_inteira(reg):
    """Por faixa: setup, mensalidade, custo de modelo e WhatsApp e líquido da cidade com todos os compradores plausíveis
    fechados (teto), e a mensalidade média ponderada pela existência de cada comprador na região."""
    al = imposto(720000, ANEXO_III)[1]
    res = {}
    for f in FAIXAS:
        setup = sum(PRECO[p][0][f] for p in PRODUTOS_CIDADE_INTEIRA)
        mensal = sum(PRECO[p][1][f] for p in PRODUTOS_CIDADE_INTEIRA)
        custo = 0.0
        mensal_pond = 0.0
        custo_pond = 0.0
        for prod, base, p, d, rel, nums in CARTEIRA_CHEIA:
            m, w = custo_mes(prod, f, rel, nums)
            custo += m + w
            e = existe(reg, base, f)
            mensal_pond += e * PRECO[prod][1][f]
            custo_pond += e * (m + w)
        res[f] = {"setup": setup, "mensal": mensal, "custo": custo, "liquido": mensal - custo - al * mensal,
                  "mensal_ponderada": mensal_pond, "liquido_ponderado": mensal_pond - custo_pond - al * mensal_pond,
                  "aliquota": al}
    return res


def imprime_orgaos():
    print("## Compradores por tipo e faixa (cidades com ao menos um, CNPJ próprio)\n")
    tipos = list(ORGAOS["MG"].keys())
    print("| Região | Faixa | Cidades | " + " | ".join(NOME_ORGAO[t] for t in tipos) + " | Compradores por cidade |")
    print("|---" * (len(tipos) + 4) + "|")
    for reg, nome in (("MG", "Minas"), ("BR", "Brasil")):
        media, pf = compradores_por_cidade(reg)
        for f in FAIXAS:
            print(f"| {nome} | {NOME_FAIXA[f]} | {num(CIDADES[reg][f])} | " + " | ".join(num(ORGAOS[reg][t][f]) for t in tipos) + f" | {num(pf[f], 2)} |")
        print(f"| {nome} | total | {num(sum(CIDADES[reg].values()))} | " + " | ".join(num(sum(ORGAOS[reg][t].values())) for t in tipos) + f" | {num(media, 2)} |")
    print(f"\nFora da cidade, em linha separada: consórcios {num(FORA['MG']['consorcio'])} em Minas e {num(FORA['BR']['consorcio'])} no Brasil, conselhos profissionais {num(FORA['MG']['conselho'])} e {num(FORA['BR']['conselho'])}.\n")


def imprime_carteira(carteira, titulo, fora=False):
    print(f"## {titulo}\n")
    print("| Produto | Quem precisa existir | Probabilidade | Atraso | Conversas em relação à prefeitura | Setup (até 20 mil, 20 a 100 mil, acima de 100 mil) | Mensalidade |")
    print("|---|---|---|---|---|---|---|")
    for prod, base, p, d, rel, nums in carteira:
        s, m = PRECO[prod]
        quem = "toda cidade" if base == "cidade" else (NOME_FORA.get(base) if fora else NOME_ORGAO.get(base, base))
        print(f"| {NOME_PROD[prod]} | {quem} | {pct(p)} | {d} meses | {pct(rel)} | {brl(s['ate20'])}, {brl(s['20a100'])}, {brl(s['mais100'])} | {brl(m['ate20'])}, {brl(m['20a100'])}, {brl(m['mais100'])} |")
    print()


def imprime_regiao(reg, nome, comissao):
    total = sum(CIDADES[reg].values())
    media, por_faixa = mensal_por_cidade(reg, CARTEIRA_ESPERADA)
    print(f"## {nome}, carteira esperada por cidade, e a linha de fora da cidade\n")
    print(f"Mensalidade bruta média por cidade fechada no regime: {brl(media)} (até 20 mil {brl(por_faixa['ate20'])}, de 20 mil a 100 mil {brl(por_faixa['20a100'])}, acima de 100 mil {brl(por_faixa['mais100'])}).\n")
    print("| Fatia | Cidades | Órgãos por cidade (regime) | Contratos por cidade (regime) | Ano | Receita da cidade | Lucro III só da cidade | Líquido por cidade por mês (III) | Consórcios e conselhos fechados | Receita de fora | Receita total | Imposto III total | Lucro III total | Lucro V total |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for fatia in FATIAS:
        c = cenario(reg, fatia, CARTEIRA_ESPERADA, [], comissao)
        t = cenario(reg, fatia, CARTEIRA_ESPERADA, FORA_CARTEIRA, comissao)
        for ano, rot in ((1, "1"), (2, "2"), (3, "regime")):
            r, rt = c[ano], t[ano]
            print(f"| {int(round(100 * fatia))}% | {num(r['n'], 1)} | {num(c[3]['orgaos'] / r['n'], 2)} | {num(c[3]['contratos'] / r['n'], 2)} | {rot} | {brl(r['receita'])} | {brl(r['lucro_III'])} | {brl(r['lucro_III'] / r['n'] / 12)} | {num(rt['fora_n'], 1)} | {brl(rt['fora_receita'])} | {brl(rt['receita'])} | {brl(rt['imposto_III'])} ({pct(rt['aliq_III'])}, {rt['regime_III']}) | {brl(rt['lucro_III'])} | {brl(rt['lucro_V'])} |")
    print()
    c2 = cenario(reg, 0.02, CARTEIRA_ESPERADA, [], comissao)[2]
    print(f"Receita do ano 2 por produto, {nome} com 2% das cidades: " + ", ".join(f"{NOME_PROD[p]} {brl(v)}" for p, v in c2["por_prod"].items()) + ".\n")


def imprime_cidade_inteira():
    print("## A cidade inteira, por faixa (prefeitura no pacote B, câmara, SAAE, RPPS, Saúde e assistência social, todos fechados)\n")
    for reg, nome in (("MG", "Minas"),):
        ci = cidade_inteira(reg)
        for f in FAIXAS:
            x = ci[f]
            print(f"- Cidade com {NOME_FAIXA[f]} habitantes: {brl(x['setup'])} de implantação e {brl(x['mensal'])} por mês brutos, com {brl(x['custo'])} por mês de modelo e WhatsApp. Depois do Simples no Anexo III ({pct(x['aliquota'])} numa empresa de R$ 720 mil por ano) sobram {brl(x['liquido'])} por mês. Ponderada pela existência de cada comprador em {nome}, a mensalidade é {brl(x['mensal_ponderada'])} e o líquido {brl(x['liquido_ponderado'])}.")
    print()


def deck_json(comissao):
    """Os números que o deck usa, com a fonte de cada um."""
    F_V3 = "dados/escopo_compradores_2026-10-24/lucro_estimado_v3.py, rodado em 24/10/2026"
    F_01 = "pesquisas/escopo_compradores_2026-10-24/01_universo_municipal.md (Receita pelo minhareceita.org, classifica_fino.py às 15:22:23)"
    F_02 = "pesquisas/escopo_compradores_2026-10-24/02_compradores_fora_do_municipio.md (Receita às 15:00 e 15:23, PNCP às 15:22)"
    F_03 = "pesquisas/escopo_compradores_2026-10-24/03_quem_compra_no_pncp.md (PNCP de 01/01/2024 a 23/10/2026, lido de 14:59 a 15:27)"
    F_04 = "pesquisas/escopo_compradores_2026-10-24/04_produto_por_comprador.md"
    F_RPPS = "lista oficial de RPPS, CNPJ ente x CNPJ UG até 31/07/2025, contada em 22/10/2026 às 14:33"
    F_PRECO = "portfolio/portfolio_prefeituras_v2_2026-10-21.md, seção 4"
    j = {"gerado_por": F_V3, "convencao": "[inf] inferência, [nv] não conferido, [estimativa] premissa sem medição"}
    # compradores
    medida = {
        "camara": ("Câmara (3.6)", 0.50, "84 de 852 compraram algo do núcleo no PNCP (9,9%), razão 0,58 sobre a prefeitura"),
        "saude": ("Lembrete de consulta (3.4), pela unidade de saúde no CNPJ da prefeitura", 0.10, "20 de 853 (19 prefeituras e 1 fundo) compraram agendamento ou lembrete, razão 0,14. Só 1% dos fundos publica compra no próprio CNPJ"),
        "fmas": ("Atendimento do CRAS e do CadÚnico (3.1 adaptado)", 0.05, "0 compras parecidas em Minas, dinheiro carimbado pelo IGD-PBF (Portaria MDS 1.041/2024, art. 11, XII) [estimativa]"),
        "saae": ("Atendimento do SAAE (3.5 com Nível 2)", 0.50, "21 dos 121 SAAEs reais compraram algo do núcleo (17,4%), razão 1,02"),
        "rpps": ("Atendimento do RPPS (3.7)", 0.25, "9 de 218 compraram algo do núcleo (4,1%), razão 0,24"),
        "hosp": ("Lembrete de consulta (3.4)", 0.25, "3 de 39 compraram algo do núcleo (7,7%), razão 0,45, amostra pequena [inf]"),
    }
    lista = [{"tipo": "Prefeitura", "cidades_MG": 853, "cidades_BR": 5568, "produto": "pacote da dispensa (3.1, 3.2 e Nível 2) em 75% e só o 3.1 em 25%, mais o 3.13 em 10% a partir do ano 2",
              "probabilidade": 1.0, "base_da_probabilidade": "a cidade fechada é a que a prefeitura comprou. 146 de 853 prefeituras compraram algo do núcleo (17,1%)",
              "fonte": F_01 + " e " + F_03}]
    for t, (prod, p, base) in medida.items():
        lista.append({"tipo": NOME_ORGAO[t], "cidades_MG": sum(ORGAOS["MG"][t].values()), "cidades_MG_por_faixa": ORGAOS["MG"][t],
                      "cidades_BR": sum(ORGAOS["BR"][t].values()), "cidades_BR_por_faixa": ORGAOS["BR"][t], "produto": prod,
                      "probabilidade": p, "base_da_probabilidade": base,
                      "fonte": (F_RPPS if t == "rpps" else F_01) + " e " + F_03})
    mg_m, mg_pf = compradores_por_cidade("MG")
    br_m, br_pf = compradores_por_cidade("BR")
    j["compradores"] = {"lista": lista,
                        "por_cidade_MG": {"media": round(mg_m, 2), "ate20": round(mg_pf["ate20"], 2), "20a100": round(mg_pf["20a100"], 2), "mais100": round(mg_pf["mais100"], 2)},
                        "por_cidade_BR": {"media": round(br_m, 2), "ate20": round(br_pf["ate20"], 2), "20a100": round(br_pf["20a100"], 2), "mais100": round(br_pf["mais100"], 2)},
                        "nota": "média de compradores com CNPJ e orçamento próprios que existem por cidade (prefeitura, câmara, Saúde, assistência social, SAAE, RPPS e hospital). Existir não é comprar: em 225 cidades de Minas algum órgão comprou algo do núcleo, em 42 dois ou mais órgãos compraram, e em 3 três órgãos compraram (" + F_03 + ")",
                        "fonte": F_01 + ", " + F_RPPS + " e " + F_V3}
    # fora da cidade
    j["fora_da_cidade"] = [
        {"tipo": "Consórcio público", "MG": 192, "BR": 911, "entra": "sim, linha separada", "produto": "3.2 ouvidoria e e-SIC (R$ 23.020 no ano 1)", "probabilidade": "50% da fatia de cidades",
         "motivo": "35 de 181 consórcios mineiros compraram algo do núcleo (19,3%), mediana de R$ 21.600 por contrato. Teto de dispensa dobrado, R$ 130.984,22", "fonte": F_01 + " e " + F_03},
        {"tipo": "Conselho profissional", "MG": 29, "BR": 634, "entra": "sim, linha separada", "produto": "3.1 de 20 mil a 100 mil (R$ 30.760 no ano 1)", "probabilidade": "a mesma fatia das cidades",
         "motivo": "7 dos 29 conselhos de Minas compraram chatbot ou WhatsApp em 2025 e 2026 (mediana de R$ 47.040), e 95 no Brasil (mediana de R$ 24.000). Autarquia federal sob a Lei 14.133", "fonte": F_02 + " e " + F_03},
        {"tipo": "Empresa pública municipal", "MG": 27, "BR": 201, "entra": "não",
         "motivo": "compra pela Lei 13.303, com limite de dispensa não lido [nv], e é comprador de cidade grande (94 das 136 cidades do Brasil passam de 100 mil). PRODABEL e CESAMA compraram valores de R$ 1,6 a 1,9 milhão", "fonte": F_01 + " e " + F_03},
        {"tipo": "Órgãos e estatais do estado de Minas", "MG": 69, "BR": None, "entra": "não",
         "motivo": "59 órgãos e 10 estatais com unidade de compra no PNCP. Compram WhatsApp e chatbot do Serpro e da Prodemge por dispensa do art. 75, IX, sem teto e sem disputa (TCE-MG R$ 135.281, SEGOV R$ 17.219)", "fonte": F_02},
        {"tipo": "Órgãos e estatais federais em Minas", "MG": 66, "BR": None, "entra": "não",
         "motivo": "55 órgãos e 11 estatais com unidade no PNCP, fora os conselhos. O concorrente é o Serpro por dispensa IX (UFVJM R$ 57.499) ou pregão grande (TRE-MG R$ 628.140)", "fonte": F_02},
        {"tipo": "Hospitais filantrópicos e Santas Casas", "MG": 351, "BR": "1.819 em 2022 pela CMB [nv]", "entra": "não",
         "motivo": "compra privada, fora da Lei 14.133 e fora do PNCP. Nenhuma compra de atendimento por IA achada nesta rodada", "fonte": F_02},
        {"tipo": "APAE", "MG": 432, "BR": "2.127 em 2013 pela Fenapaes [nv]", "entra": "não",
         "motivo": "compra privada, orçamento pequeno (uns R$ 104 mil de repasse estadual por APAE em 2024) e nenhuma compra de software no PNCP", "fonte": F_02},
        {"tipo": "Sistema S", "MG": 9, "BR": 187, "entra": "não",
         "motivo": "regulamento próprio, compra pela sede regional, tetos não lidos [nv], nenhuma compra parecida achada", "fonte": F_02},
    ]
    # cidade inteira
    ci = cidade_inteira("MG")
    j["cidade_inteira"] = {"compradores": "prefeitura no pacote B, câmara (3.6), SAAE (3.5 com Nível 2), RPPS (3.7), Saúde (3.4) e assistência social (3.1 adaptado), todos fechados",
                           "por_faixa": {f: {"implantacao": ci[f]["setup"], "mensalidade": ci[f]["mensal"], "modelo_e_whatsapp_mes": round(ci[f]["custo"]),
                                             "liquido_mes": round(ci[f]["liquido"]), "mensalidade_ponderada_MG": round(ci[f]["mensal_ponderada"]),
                                             "liquido_ponderado_MG": round(ci[f]["liquido_ponderado"])} for f in FAIXAS},
                           "aliquota_anexo_III": round(ci["ate20"]["aliquota"], 4),
                           "nota": "teto: a cidade que tem os seis compradores e fecha todos. A ponderada multiplica cada comprador pela fração das cidades de Minas da faixa que o têm (o SAAE existe em 9% das cidades de até 20 mil). O hospital fica fora, porque só existe em 39 cidades",
                           "fonte": F_PRECO + ", Simples no Anexo III a R$ 720 mil por ano, " + F_V3}
    # minas e brasil
    for reg, chave in (("MG", "minas"), ("BR", "brasil")):
        cen = []
        for fatia in FATIAS:
            c = cenario(reg, fatia, CARTEIRA_ESPERADA, [], comissao)
            t = cenario(reg, fatia, CARTEIRA_ESPERADA, FORA_CARTEIRA, comissao)
            a2, a3, t2 = c[2], c[3], t[2]
            cen.append({"fatia": fatia, "cidades": round(a2["n"], 1),
                        "receita_bruta_ano2": round(a2["receita"]), "lucro_ano2": round(a2["lucro_III"]), "lucro_ano2_mes": round(a2["lucro_III"] / 12),
                        "regime_ano2": a2["regime_III"], "aliquota_ano2": round(a2["aliq_III"], 4),
                        "orgaos_pagantes_por_cidade": round(a3["orgaos"] / a3["n"], 2), "contratos_por_cidade": round(a3["contratos"] / a3["n"], 2),
                        "liquido_por_cidade_mes_ano2": round(a2["lucro_III"] / a2["n"] / 12),
                        "fora_consorcios_fechados": round(t2["fora_por_tipo"]["consorcio"]["fechados"], 1),
                        "fora_conselhos_fechados": round(t2["fora_por_tipo"]["conselho"]["fechados"], 1),
                        "fora_receita_ano2": round(t2["fora_receita"]),
                        "total_com_fora_receita_ano2": round(t2["receita"]), "total_com_fora_lucro_ano2": round(t2["lucro_III"]),
                        "total_com_fora_lucro_ano2_mes": round(t2["lucro_III"] / 12), "total_com_fora_regime": t2["regime_III"]})
        media, pf = mensal_por_cidade(reg, CARTEIRA_ESPERADA)
        j[chave] = {"total_cidades": sum(CIDADES[reg].values()), "cenarios": cen, "mensalidade_media_por_cidade_regime": round(media),
                    "nota": "ano 2, Anexo III (Lucro Presumido acima de R$ 3,6 milhões), lucro antes do pró-labore. A conta da cidade não inclui consórcios e conselhos, que estão nas colunas fora_ e total_com_fora_",
                    "fonte": F_V3 + ", com as probabilidades de " + F_03}
    # custo
    c = cenario("MG", 0.02, CARTEIRA_ESPERADA, [], comissao)[2]
    rb = c["receita"]
    j["custo"] = {"cenario": "Minas, 2% das 853 cidades, ano 2, só a carteira das cidades", "receita_bruta": round(rb),
                  "imposto": round(c["imposto_III"]), "imposto_pct": round(c["imposto_III"] / rb, 4), "regime": c["regime_III"],
                  "whatsapp": round(c["whatsapp"]), "whatsapp_pct": round(c["whatsapp"] / rb, 4),
                  "modelo": round(c["modelo"]), "modelo_pct": round(c["modelo"] / rb, 4),
                  "servidor": round(c["servidor"]), "servidor_pct": round(c["servidor"] / rb, 4),
                  "liquido": round(c["lucro_III"]), "liquido_pct": round(c["lucro_III"] / rb, 4), "fonte": F_V3}
    liq_cid = c["lucro_III"] / c["n"] / 12
    t = cenario("MG", 0.02, CARTEIRA_ESPERADA, FORA_CARTEIRA, comissao)[2]
    j["dois_negocios"] = {"venda_orgaos_lucro_mes_MG_2pct_ano2": round(c["lucro_III"] / 12),
                          "venda_orgaos_com_fora_lucro_mes": round(t["lucro_III"] / 12),
                          "liquido_por_cidade_mes": round(liq_cid),
                          "base_liquido_mes_100_assinantes": list(BASE_LIQ_MES),
                          "cidades_equivalentes_a_100_assinantes": [round(BASE_LIQ_MES[0] / liq_cid, 1), round(BASE_LIQ_MES[1] / liq_cid, 1)],
                          "fonte": F_V3 + ", e o líquido da base do slide dois-negocios de 22/10 (portfolio/produto_base_prospeccao_2026-10-22.md)"}
    # ponte da v2 para a v3 (Minas, 2% das cidades, ano 2, Anexo III, só a carteira das cidades)
    j["ponte_v2_v3_MG_2pct_ano2"] = ponte(comissao)
    # frases dos slides
    mg = {x["fatia"]: x for x in j["minas"]["cenarios"]}
    br = {x["fatia"]: x for x in j["brasil"]["cenarios"]}
    cpf = j["compradores"]["por_cidade_MG"]
    cif = j["cidade_inteira"]["por_faixa"]
    eq = j["dois_negocios"]["cidades_equivalentes_a_100_assinantes"]
    j["frases_slide"] = {
        "cinco-orgaos": {
            "titulo": f"Cada cidade de Minas tem de {num(cpf['ate20'], 1)} a {num(cpf['mais100'], 1)} compradores com orçamento próprio",
            "apoio": "Prefeitura, câmara, saúde e assistência social existem em quase toda cidade. SAAE, RPPS e hospital existem em parte delas, e cada um tem o próprio teto de dispensa de R$ 65.492,11 por ano.",
            "linha_de_fora": "Os 192 consórcios e os 29 conselhos profissionais de Minas também compram, e entram numa conta separada da cidade."},
        "cidade-inteira": {
            "titulo": f"A cidade inteira paga até R$ {num(cif['mais100']['mensalidade'] / 1000, 1)} mil por mês",
            "apoio": f"A cidade de até 20 mil habitantes paga R$ {num(cif['ate20']['implantacao'])} de implantação e R$ {num(cif['ate20']['mensalidade'])} por mês com os seis compradores fechados, e sobram R$ {num(cif['ate20']['liquido_mes'])} depois do modelo, do WhatsApp e do Simples."},
        "minas": {
            "titulo": f"Minas rende {mil(mg[0.02]['lucro_ano2'])} no ano 2 com {num(mg[0.02]['cidades'], 0)} cidades",
            "apoio": f"Cada cidade fechada deixa R$ {num(mg[0.02]['liquido_por_cidade_mes_ano2'])} líquidos por mês, e com consórcios e conselhos o ano 2 vai a {mil(mg[0.02]['total_com_fora_lucro_ano2'])}."},
        "brasil": {
            "titulo": f"No Brasil, 1% das cidades rende {mil(br[0.01]['lucro_ano2'])} no ano 2",
            "apoio": "Esses cenários são teto, e a prospecção começa pelas 853 cidades de Minas."},
        "custo": {
            "titulo": f"De cada R$ 100 brutos, R$ {num(100 * j['custo']['liquido_pct'], 0)} ficam na empresa",
            "apoio": f"O imposto do Simples leva {num(100 * j['custo']['imposto_pct'], 1)}% da receita de Minas no ano 2, o WhatsApp {num(100 * j['custo']['whatsapp_pct'], 1)}% e o modelo de IA {num(100 * j['custo']['modelo_pct'], 1)}%."},
        "dois-negocios": {
            "titulo": f"A venda aos órgãos deixa R$ {num(j['dois_negocios']['venda_orgaos_lucro_mes_MG_2pct_ano2'] / 1000, 1)} mil por mês, e a base deixa R$ 20 a 24 mil",
            "apoio": f"Cem assinantes da base deixam o mesmo líquido que {num(eq[0], 1)} a {num(eq[1], 1)} cidades fechadas."},
    }
    CAMPO_SLIDE = {"cinco-orgaos": "compradores e fora_da_cidade", "cidade-inteira": "cidade_inteira", "minas": "minas",
                   "brasil": "brasil", "custo": "custo", "dois-negocios": "dois_negocios"}
    for k, v in j["frases_slide"].items():
        v["fonte"] = F_V3 + ", campos " + CAMPO_SLIDE[k] + " deste JSON"
    F_DECK = "deck Potencial do negócio de 22/10/2026 (slides cinco-orgaos, cidade-inteira, minas, brasil, custo e dois-negocios) e pesquisas/lucro_estimado_2026-10-22.md"
    cu = j["custo"]
    j["antes_depois"] = [
        {"numero": "compradores por cidade", "antes": "5 órgãos", "depois": f"{num(cpf['ate20'], 1)} a {num(cpf['mais100'], 1)} com orçamento próprio (média {num(cpf['media'], 2)}), mais consórcio e conselho à parte", "fonte": F_DECK + " e " + F_01},
        {"numero": "cidades de Minas com SAAE", "antes": 281, "depois": 121, "fonte": F_01},
        {"numero": "cidades do Brasil com SAAE", "antes": "1.429 [estimativa]", "depois": "658 (contagem)", "fonte": F_01},
        {"numero": "câmaras no Brasil", "antes": 5537, "depois": 5563, "fonte": F_01},
        {"numero": "fundos de saúde no Brasil", "antes": "5.550 [estimativa]", "depois": "5.536 (contagem)", "fonte": F_01},
        {"numero": "chance da Saúde comprar o 3.4", "antes": "40% pelo fundo", "depois": "10% pela unidade de saúde da prefeitura", "fonte": F_03},
        {"numero": "chance do RPPS", "antes": "40%", "depois": "25%", "fonte": F_03},
        {"numero": "chance da ata por IA na câmara", "antes": "10%", "depois": "2%", "fonte": F_03},
        {"numero": "chance do assistente do servidor na prefeitura", "antes": "15%", "depois": "10%", "fonte": F_03},
        {"numero": "assistência social", "antes": "fora", "depois": "839 cidades de Minas e 5.416 do Brasil, chance de 5% [estimativa]", "fonte": F_01 + " e " + F_04},
        {"numero": "hospital ou fundação municipal", "antes": "fora", "depois": "39 cidades de Minas, chance de 25%", "fonte": F_01 + " e " + F_03},
        {"numero": "assistente do servidor na câmara", "antes": "fora", "depois": "chance de 5% a partir do ano 2", "fonte": F_03},
        {"numero": "consórcios e conselhos", "antes": "fora (consórcio só como caminho de ata)", "depois": "linha separada: 192 consórcios e 29 conselhos em Minas, 911 e 634 no Brasil", "fonte": F_02 + " e " + F_03},
        {"numero": "mensalidade da cidade inteira", "antes": "R$ 9.930 a 13.850", "depois": f"R$ {num(cif['ate20']['mensalidade'])} a {num(cif['mais100']['mensalidade'])}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "implantação da cidade inteira", "antes": "R$ 32.600 a 36.600", "depois": f"R$ {num(cif['ate20']['implantacao'])} a {num(cif['mais100']['implantacao'])}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "líquido da cidade inteira por mês", "antes": "R$ 8.403 a 10.560", "depois": f"R$ {num(cif['ate20']['liquido_mes'])} a {num(cif['mais100']['liquido_mes'])}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "lucro de Minas no ano 2 com 1%, 2%, 3% e 5%", "antes": "R$ 443 mil, 868 mil, 1,28 milhão e 2,07 milhões",
         "depois": ", ".join(mil(mg[f]["lucro_ano2"]) for f in FATIAS), "fonte": F_DECK + " e " + F_V3},
        {"numero": "líquido por cidade fechada por mês, Minas a 2%, ano 2", "antes": "R$ 4.242", "depois": f"R$ {num(mg[0.02]['liquido_por_cidade_mes_ano2'])}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "órgãos pagantes por cidade", "antes": "2,4 (contava ata e assistente do servidor como órgão)", "depois": f"{num(mg[0.02]['orgaos_pagantes_por_cidade'], 2)} órgãos e {num(mg[0.02]['contratos_por_cidade'], 2)} contratos", "fonte": F_DECK + " e " + F_V3},
        {"numero": "lucro do Brasil no ano 2 com 1%, 2%, 3% e 5%", "antes": "R$ 2,72 milhões, 5,41 milhões, 8,10 milhões e 13,5 milhões",
         "depois": ", ".join(mil(br[f]["lucro_ano2"]) for f in FATIAS), "fonte": F_DECK + " e " + F_V3},
        {"numero": "receita bruta de Minas a 2% no ano 2", "antes": "R$ 1.096.924", "depois": f"R$ {num(cu['receita_bruta'])}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "partes da receita (imposto, WhatsApp, modelo, servidor, líquido)", "antes": "12,8%, 3,7%, 3,5%, 0,8% e 79,2%",
         "depois": ", ".join(num(100 * cu[k], 1) + "%" for k in ("imposto_pct", "whatsapp_pct", "modelo_pct", "servidor_pct", "liquido_pct")), "fonte": F_DECK + " e " + F_V3},
        {"numero": "lucro por mês da venda aos órgãos, Minas a 2%, ano 2", "antes": "R$ 72.361", "depois": f"R$ {num(j['dois_negocios']['venda_orgaos_lucro_mes_MG_2pct_ano2'])}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "cidades fechadas que equivalem a 100 assinantes", "antes": "4,6 a 5,7", "depois": f"{num(eq[0], 1)} a {num(eq[1], 1)}", "fonte": F_DECK + " e " + F_V3},
    ]
    return j, c, t, liq_cid, ci, mg_m, mg_pf, br_m


def ponte(comissao):
    """Da conta de 22/10 à de 24/10, um passo por vez, em Minas com 2% das cidades, ano 2, Anexo III."""
    import copy
    base = copy.deepcopy(CARTEIRA_ESPERADA)
    saae_v3 = ORGAOS["MG"]["saae"]

    def car(**p):
        return [(pr, b, p.get(pr, q), d, rel, n) for pr, b, q, d, rel, n in base if not (pr in p and p[pr] is None)]

    def lucro(c, saae=None):
        if saae:
            ORGAOS["MG"]["saae"] = saae
        r = cenario("MG", 0.02, c, [], comissao)[2]
        ORGAOS["MG"]["saae"] = saae_v3
        return r["lucro_III"]
    v2 = dict(ata=0.10, rpps=0.40, saude=0.40, fmas=None, hosp=None, servidor13=0.15, camara13=None)
    passos = [("conta de 22/10 refeita no v3 (SAAE em 281 cidades, RPPS 40%, Saúde 40%, ata 10%, assistente 15%)", car(**v2), {"ate20": 166, "20a100": 87, "mais100": 28})]
    v = dict(v2)
    passos.append(("SAAE corrigido de 281 para 121 cidades", car(**v), None))
    v.pop("rpps")
    passos.append(("RPPS de 40% para 25%", car(**v), None))
    v.pop("saude")
    passos.append(("Saúde de 40% para 10%", car(**v), None))
    v.pop("ata")
    v.pop("servidor13")
    passos.append(("ata de 10% para 2% e assistente da prefeitura de 15% para 10%", car(**v), None))
    passos.append(("entram assistência social (5%), hospital (25%) e assistente da câmara (5%)", base, None))
    out = []
    ant = None
    for nome, c, s in passos:
        l = lucro(c, s)
        out.append({"passo": nome, "lucro_ano2": round(l), "variacao": None if ant is None else round(l - ant)})
        ant = l
    t = cenario("MG", 0.02, base, FORA_CARTEIRA, comissao)[2]["lucro_III"]
    out.append({"passo": "linha de fora: consórcios e conselhos", "lucro_ano2": round(t), "variacao": round(t - ant)})
    return out


def main():
    comissao = COMISSAO
    if "--comissao" in sys.argv:
        comissao = float(sys.argv[sys.argv.index("--comissao") + 1])
    print("# Saída de lucro_estimado_v3.py\n")
    print(f"Dólar R$ {num(USD, 4)}. Modelo US$ {CUSTO_MODELO_RESP_USD:.5f} por resposta. Comissão de {pct(comissao)}. Um servidor de US$ {SERVIDOR_USD_MES:.0f} por mês a cada {CIDADES_POR_SERVIDOR} cidades ou compradores de fora.\n")
    imprime_orgaos()
    imprime_carteira(CARTEIRA_ESPERADA, "Carteira esperada por cidade fechada (probabilidades do PNCP, ver comentários)")
    imprime_carteira(FORA_CARTEIRA, "Linha de fora da cidade (fechados = fatia x quantos existem x probabilidade)", fora=True)
    for reg, nome in (("MG", "Minas"), ("BR", "Brasil")):
        imprime_regiao(reg, nome, comissao)
    imprime_cidade_inteira()
    if "--json" in sys.argv:
        caminho = sys.argv[sys.argv.index("--json") + 1]
        j = deck_json(comissao)[0]
        with open(caminho, "w", encoding="utf-8") as fh:
            json.dump(j, fh, ensure_ascii=False, indent=2)
        print(f"Números do deck gravados em {caminho}.")


if __name__ == "__main__":
    main()
