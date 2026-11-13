#!/usr/bin/env python3
"""Lucro da carteira de prefeituras, versão 3: o escopo real de quem compra (pergunta do Ramon de 24/10/2026,
"de onde tiramos 5 órgãos por cidade? São só esses mesmos que podem comprar?"). python3 puro, sem dependência.

Copiado de pesquisas/lucro_estimado_v2.py (22/10/2026) em 24/10/2026 às 15:37. A lógica de ano 1, ano 2, regime,
Simples nos Anexos III e V e Lucro Presumido acima de R$ 3,6 milhões é a mesma da v2. O que mudou está marcado "v3:".
As medições de 24/10 estão em pesquisas/escopo_compradores_2026-10-24/ (arquivos 01 a 04) e a resposta ao Ramon em
05_escopo_real.md, na mesma pasta.

Conferência de 24/10/2026 (das 16:05 às 16:40): as duas revisões da v3 apontaram 29 problemas. O que mudou está
marcado "conf:". A versão anterior está em lucro_estimado_v3_antes_ajuste.py, e as medições novas (co-compra no PNCP,
SAAE e hospital pela natureza jurídica, RPPS pelo CNPJ do ente) em conferencia_2026-10-24/, nesta pasta.

Rode: python3 lucro_estimado_v3.py                         (frases e tabelas em Markdown)
      python3 lucro_estimado_v3.py --json deck_numeros_v3.json  (grava também os números do deck)
      python3 lucro_estimado_v3.py --comissao 0.10          (repete a conta com a comissão de quem indica)

Convenção: [inf] é inferência, [nv] é fato que não deu para conferir, [estimativa] é premissa sem medição.
"""
import copy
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
#    e BR_fino_2026-10-24_por_municipio.csv desta pasta). Contagem por faixa refeita às 15:36:27.
#    RPPS: lista oficial "CNPJ ente x CNPJ UG atualizado até 31/07/2025" (dados/sistemas/rpps/cnpj_ente_ug_2025-07-31.csv,
#    contada em 22/10/2026 às 14:33): 218 municípios em Minas. conf: no Brasil a lista é ligada ao município pelo CNPJ do
#    ente, e não pelo nome. São 2.131 entes com regime RPPS, 27 deles estados, e sobram 2.104 municípios (1.161, 673 e
#    270 por faixa). A ligação pelo nome perdia 12 municípios com grafia diferente, entre eles Brazópolis e Poxoréu
#    (conferencia_2026-10-24/contagens.py, rodado às 16:10:40).
#    SAAE: 121 cidades em Minas e 658 no Brasil (01_universo_municipal.md, item 3). conf: 18 dos 121 de Minas são
#    departamento da administração direta (natureza 1031), e não autarquia (1120). Eles continuam na conta, porque 2 dos 3
#    SAAEs que compraram junto com a prefeitura são desse tipo, e o rótulo passa a ser "com CNPJ próprio". O teto próprio
#    deles é [inf].
#    "saude" troca o "fms" da v2: o comprador do 3.4 é a Saúde. A existência é a do fundo de saúde (852 cidades).
#    conf: hospital ou fundação municipal ("hosp") só conta com orçamento próprio. Saem 9 hospitais da natureza 1031
#    (órgão da administração direta) e 14 fundações municipais de saúde que tocam a rede inteira (Alagoa, Arcos, Arinos,
#    Berilo, Carmo do Paranaíba, Estrela do Indaiá, Maria da Fé, Moeda, Passabem, Pirapetinga, Santa Juliana, São João
#    Evangelista, Teixeiras e Três Marias), porque nelas a fundação é a própria Saúde e o 3.4 seria vendido duas vezes.
#    Ficam 16 cidades em Minas (4, 9 e 3 por faixa) e 106 no Brasil pela mesma regra de nome [inf: no resto do país a
#    regra de nome foi escrita com os nomes de Minas].
#    conf: "fmas" (fundo de assistência social) fica listado, mas sai da conta: nenhuma compra própria em Minas, 1 em 841
#    fundos no censo do 03, e as duas compras usadas como prova (Espigão D'Oeste e Morro Reuter) foram feitas no CNPJ do
#    Município. A Portaria MDS 1.041/2024 só paga sistema ligado ao Bolsa Família e ao CadÚnico (art. 10, § 2, e art. 11, XII).
ORGAOS = {
    "MG": {"camara": {"ate20": 662, "20a100": 154, "mais100": 36},
           "saude": {"ate20": 663, "20a100": 153, "mais100": 36},
           "fmas": {"ate20": 652, "20a100": 152, "mais100": 35},
           "saae": {"ate20": 59, "20a100": 48, "mais100": 14},
           "rpps": {"ate20": 126, "20a100": 64, "mais100": 28},
           "hosp": {"ate20": 4, "20a100": 9, "mais100": 3}},
    "BR": {"camara": {"ate20": 3813, "20a100": 1413, "mais100": 337},
           "saude": {"ate20": 3797, "20a100": 1405, "mais100": 334},
           "fmas": {"ate20": 3706, "20a100": 1380, "mais100": 330},
           "saae": {"ate20": 272, "20a100": 288, "mais100": 98},
           "rpps": {"ate20": 1161, "20a100": 673, "mais100": 270},
           "hosp": {"ate20": 27, "20a100": 36, "mais100": 43}},
}
# conf: os compradores que entram na conta e na média por cidade. A assistência social fica de fora.
COMPRADORES = ["camara", "saude", "saae", "rpps", "hosp"]
NOME_ORGAO = {"camara": "Câmara", "saude": "Saúde (fundo de saúde)", "fmas": "Fundo de assistência social (fora da conta)",
              "saae": "SAAE", "rpps": "RPPS", "hosp": "Hospital ou fundação municipal com orçamento próprio"}
# conf: distribuição inteira de compradores por cidade de Minas (prefeitura, câmara, saúde, SAAE, RPPS oficial e hospital
# com orçamento próprio), de conferencia_2026-10-24/contagens_2026-10-24.json, rodado às 16:10:40.
DIST_MG = {2: 1, 3: 553, 4: 245, 5: 53, 6: 1}

# 2b. v3: compradores fora da cidade, numa linha separada da carteira por cidade (para não inflar a conta da cidade).
#    Consórcio público: 192 matrizes com sede em Minas e 911 no Brasil (natureza 1210 e 1228, 01_universo_municipal.md).
#    Conselho profissional: conf: 28 com sede em Minas e 605 no Brasil, sem a OAB. A OAB fica fora da Lei 14.133 (STF,
#    ADI 3026), então não compra por dispensa, e são 29 matrizes dela entre os 634 do Brasil (1 em Minas).
FORA = {"MG": {"consorcio": 192, "conselho": 28}, "BR": {"consorcio": 911, "conselho": 605}}
NOME_FORA = {"consorcio": "Consórcio público", "conselho": "Conselho profissional"}
FAIXA_FORA = "20a100"  # [inf] preço e volume de conversas do porte médio para os dois tipos

# 3. Preços da tabela v2 (seção 4 de portfolio/portfolio_prefeituras_v2_2026-10-21.md, lida em 22/10/2026 às 14:25 e de
#    novo em 24/10/2026 às 15:34). Iguais à v2: pref_A, camara, ata, saae, rpps, servidor13.
#    conf: pref_B acima de 100 mil vira o 3.1 com um sistema no Nível 2: R$ 6.000 + R$ 7.300 de implantação e R$ 3.970 por
#    mês, R$ 60.940 no ano 1 (tabela 5.3 do portfólio v2, linha "Prefeitura acima de 100 mil, 3.1 e um sistema no Nível 2,
#    Sim, sobram R$ 4.552,11"). O pacote com o 3.2 dava R$ 83.960 no ano 1 e R$ 68.160 no ano 2, acima do teto da dispensa.
#    "saude" e "hosp" são o 3.4. "fmas" é o 3.1 por faixa (só para a sensibilidade). "camara13" é o 3.13.
#    "cons" (consórcio) é o 3.2, R$ 23.020 no ano 1, perto da mediana de R$ 21.600 por contrato dos consórcios mineiros.
#    "cpro" (conselho) é o 3.1 de 20 mil a 100 mil, R$ 30.760 no ano 1.
PRECO = {
    "pref_A": ({"ate20": 3000, "20a100": 4000, "mais100": 6000}, {"ate20": 1360, "20a100": 2230, "mais100": 3970}),
    "pref_B": ({"ate20": 12800, "20a100": 13800, "mais100": 13300}, {"ate20": 3070, "20a100": 3940, "mais100": 3970}),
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
PRECO_PREF_B_V2_MAIS100 = (15800, 5680)  # o pacote 3.1, 3.2 e Nível 2 de 22/10, só para a ponte
NOME_PROD = {"pref_A": "Prefeitura, só atendimento (3.1)",
             "pref_B": "Prefeitura, pacote da dispensa (3.1, 3.2 e Nível 2, e acima de 100 mil só 3.1 e Nível 2)",
             "camara": "Câmara (3.6)", "ata": "Câmara, ata por IA (3.10)", "saae": "SAAE (3.5 com Nível 2)",
             "rpps": "RPPS (3.7)", "saude": "Saúde, lembrete de consulta (3.4)", "servidor13": "Prefeitura, assistente do servidor (3.13)",
             "fmas": "Assistência social, módulo do CadÚnico (3.1 adaptado)",
             "hosp": "Hospital ou fundação municipal, lembrete de consulta (3.4)", "camara13": "Câmara, assistente do servidor (3.13)",
             "cons": "Consórcio, ouvidoria e e-SIC (3.2)", "cpro": "Conselho profissional, atendimento (3.1)"}
SECUNDARIOS = {"ata", "servidor13", "camara13"}  # segundo produto de um órgão que já conta, não é órgão novo
TETO_DISPENSA = 65492.11  # Decreto 12.807/2025. Dobra para consórcio (Lei 14.133, art. 75, § 2º): R$ 130.984,22.

# 4. Carteira por cidade fechada. Cada linha: produto, quem precisa existir ("cidade" vale para toda cidade),
#    probabilidade de fechar dado que o órgão existe e a prefeitura fechou (número, ou um por faixa), atraso em meses
#    depois da prefeitura, conversas do órgão em relação às da prefeitura, e número de WhatsApp próprio (0 = não usa).
#    conf: a probabilidade de cada órgão passa a ser a co-compra medida no PNCP de Minas (compras de 01/01/2024 a
#    23/10/2026 em pncp/compras_classificadas_mg.json, ligadas ao tipo pelo CNPJ em MG_fino_2026-10-24_cnpjs_classificados.csv):
#    nas cidades em que a prefeitura comprou algo do núcleo (G1 a G8, 146 cidades) e o tipo existe, a fração em que o
#    órgão comprou também, arredondada para baixo no ponto percentual inteiro (conferencia_2026-10-24/co_compra.py,
#    rodado às 16:08:57). A v3 publicada usava a razão entre penetrações, que não liga a compra do órgão à da prefeitura
#    da mesma cidade. A co-compra é de qualquer fornecedor e conta compra com ruído dos dois lados (prefeitura e órgão).
#    As conversas em relação à prefeitura de câmara, SAAE, RPPS e Saúde são as da v2 [estimativa].
CARTEIRA_ESPERADA = [
    # Prefeitura: entra primeiro, pacote B em 75% e só atendimento em 25% (igual à v2, [estimativa]).
    ("pref_A", "cidade", 0.25, 0, 1.00, 1),
    ("pref_B", "cidade", 0.75, 0, 1.00, 1),
    # conf, Câmara: co-compra de 25 em 145 (17,2%), fica 17%. A v3 publicada usava 50% [estimativa, sem medição].
    ("camara", "camara", 0.17, 6, 0.15, 1),
    # conf, ata: co-compra de 2 câmaras no G5 em 145 (Ituiutaba, gestão legislativa, e Campo Belo, Jusbrasil), 1,4%,
    # fica 1%. A v3 publicada usava 2% (3 de 852, razão 0,02).
    ("ata", "camara", 0.01, 9, 0.00, 0),
    # conf, SAAE: co-compra de 3 em 21 (14,3%), fica 14%. A v3 publicada usava 50% [estimativa].
    ("saae", "saae", 0.14, 6, 0.40, 1),
    # conf, RPPS: co-compra de 4 em 52 (7,7%), fica 7%. Uma das 4 (Arceburgo) foi hospedagem de site com e-SIC.
    # A v3 publicada usava 25%, acima da própria regra (razão 0,241 daria 20%).
    ("rpps", "rpps", 0.07, 6, 0.15, 1),
    # conf, Saúde: lendo o objeto das 20 compras do G4 (19 prefeituras e 1 fundo), só 3 prefeituras compraram sistema de
    # agendamento ou marcação: Santana do Paraíso (pregão de R$ 405.581), Além Paraíba (R$ 18.600) e Monte Carmelo
    # (R$ 18.850 e R$ 17.400). As outras pagaram consórcio de saúde, perícia, ortopedia, aluguel, agenda de papel e
    # serviço feito por gente, e nenhum fundo de saúde de Minas comprou software de agendamento. 3 de 853 (0,35%) sobre
    # 17,1% dá razão 0,02, e fica 2%. A venda é ao fundo de saúde como unidade gestora (LC 141, art. 14), com teto próprio
    # provável e certeza média (dados/portfolio/juridico_fundo_apae.md, linha 9) [inf]. Conversas: 50% [estimativa].
    ("saude", "saude", 0.02, 6, 0.50, 1),
    # conf, hospital ou fundação municipal com orçamento próprio (16 cidades): co-compra de 1 em 8 (12,5%, Varginha,
    # comunicação multicanal), fica 12%. Amostra de uma compra, e o 3.4 do hospital é par B [estimativa].
    # Conversas: 30% da prefeitura [estimativa].
    ("hosp", "hosp", 0.12, 6, 0.30, 1),
    # conf, assistente do servidor na prefeitura: 18 prefeituras compraram IA para servidor (G8), 18 das 146 que compraram
    # algo (12%), fica 10%, mas o teto da dispensa da prefeitura limita onde ele cabe. Até 20 mil, com o pacote B, o
    # ano cheio dá 12 x (3.070 + 2.250) = R$ 63.840, e o ano em que ele entra dá no máximo 36.840 + 3.000 + 11 x 2.250 =
    # R$ 64.590, os dois abaixo de R$ 65.492,11. Só não cabe se a implantação e 12 mensalidades caírem no mesmo exercício
    # (contrato assinado em janeiro, R$ 66.840), então fica 10% [inf]. De 20 mil a 100 mil, com o pacote B, dá R$ 74.280
    # e não cabe, então só entra onde a prefeitura comprou só o 3.1 (25%): 10% x 25% = 2,5%. Acima de 100 mil passa do
    # teto até com o 3.1 sozinho (12 x (3.970 + 2.250) = R$ 74.640), e fica 0. Conversas: 20% da prefeitura [estimativa].
    ("servidor13", "cidade", {"ate20": 0.10, "20a100": 0.025, "mais100": 0.0}, 12, 0.20, 0),
    # conf, assistente do servidor na câmara: co-compra de 4 câmaras no G8 em 145 (Caeté, Pouso Alegre, Três Corações e
    # Buritis), 2,8%, fica 2%. A v3 publicada usava 5% (razão 0,08). Conversas: 5% da prefeitura [estimativa].
    ("camara13", "camara", 0.02, 12, 0.05, 0),
]
# conf: no Brasil vale a menor entre a co-compra de Minas e a razão medida no Brasil só no G1 (03_quem_compra_no_pncp.md,
# seção "Brasil, palavras principais": câmara 0,16, SAAE 0,13, fundo de saúde 0,08 e RPPS 0,06), porque fora de Minas
# a câmara e o SAAE compram menos que em Minas (no G1, 0,16 contra 0,37 e 0,13 contra 0,34) [inf].
CHANCE_BR = {"camara": 0.16, "saae": 0.13, "rpps": 0.06}
CARTEIRA_BR = [(pr, b, CHANCE_BR.get(pr, p), d, rel, n) for pr, b, p, d, rel, n in CARTEIRA_ESPERADA]
# Fora da cidade, em linha separada. Número fechado = fatia das cidades x quantos existem x probabilidade.
FORA_CARTEIRA = [
    # conf, consórcio: co-compra de 17 em 78 (21,8%), entre as matrizes com sede em cidade cuja prefeitura comprou, fica
    # 21%. A v3 publicada usava 50% [inf] e media a penetração sobre 181 CNPJs, mas multiplicava por 192. Agora as duas
    # pontas usam as 192 matrizes (36 delas compraram algo do núcleo, 18,8%).
    ("cons", "consorcio", 0.21, 6, 0.15, 1),
    # Conselho: 10 de 29 compraram do núcleo em Minas (34%), 7 deles chatbot ou WhatsApp. Razão 2,0, limitada a 100%:
    # fecha a mesma fatia de conselhos que de cidades [inf]. Conversas: metade de uma prefeitura média [estimativa].
    ("cpro", "conselho", 1.00, 6, 0.50, 1),
]
# Cidade inteira: cada comprador da cidade fecha o seu produto principal, com os mesmos atrasos.
# conf: sai a assistência social (nenhuma compra medida). A Saúde fica, pelo teto próprio do fundo [inf, certeza média].
CARTEIRA_CHEIA = [
    ("pref_B", "cidade", 1.00, 0, 1.00, 1),
    ("camara", "camara", 1.00, 6, 0.15, 1),
    ("saae", "saae", 1.00, 6, 0.40, 1),
    ("rpps", "rpps", 1.00, 6, 0.15, 1),
    ("saude", "saude", 1.00, 6, 0.50, 1),
]
PRODUTOS_CIDADE_INTEIRA = ["pref_B", "camara", "saae", "rpps", "saude"]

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


def prob(p, f):
    """Probabilidade da linha na faixa f (número único ou um por faixa)."""
    return p[f] if isinstance(p, dict) else p


def carteira(reg):
    return CARTEIRA_BR if reg == "BR" else CARTEIRA_ESPERADA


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


def cenario(reg, fatia, cart, fora, comissao):
    """fora = lista de linhas de fora da cidade (vazia para a conta só da cidade)."""
    total_cidades = sum(CIDADES[reg].values())
    n_cid = fatia * total_cidades
    out = {}
    for ano in (1, 2, 3):
        r = {"n": n_cid, "setups": 0.0, "mensal": 0.0, "modelo": 0.0, "whatsapp": 0.0, "contratos": 0.0,
             "orgaos": 0.0, "por_prod": {}, "fora_n": 0.0, "fora_receita": 0.0, "fora_por_tipo": {}}
        for prod, base, p, d, rel, nums in cart:
            fs, meses = tempo(d, ano)
            rec_p = 0.0
            for f in FAIXAS:
                n = fatia * CIDADES[reg][f] * existe(reg, base, f) * prob(p, f)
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
    if isinstance(v, dict):
        return ", ".join(f"{100 * v[f]:.1f}%".replace(".", ",") for f in FAIXAS) + " por faixa"
    return f"{100 * v:.1f}%".replace(".", ",")


def num(v, casas=0):
    return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def mil(v):
    """R$ em mil ou milhão, para título de slide."""
    if abs(v) >= 1e6:
        return "R$ " + num(v / 1e6, 2) + (" milhão" if abs(v) < 2e6 else " milhões")
    return "R$ " + num(v / 1e3, 0) + " mil"


def mensal_por_cidade(reg, cart):
    tot = {f: 0.0 for f in FAIXAS}
    for prod, base, p, d, rel, nums in cart:
        for f in FAIXAS:
            tot[f] += existe(reg, base, f) * prob(p, f) * PRECO[prod][1][f]
    n = sum(CIDADES[reg].values())
    media = sum(tot[f] * CIDADES[reg][f] for f in FAIXAS) / n
    return media, tot


def compradores_por_cidade(reg, tipos=None):
    """Média de compradores com CNPJ próprio que existem por cidade (prefeitura mais os tipos da conta)."""
    tipos = COMPRADORES if tipos is None else tipos
    por_faixa = {}
    for f in FAIXAS:
        por_faixa[f] = 1.0 + sum(ORGAOS[reg][t][f] / CIDADES[reg][f] for t in tipos)
    n = sum(CIDADES[reg].values())
    media = sum(por_faixa[f] * CIDADES[reg][f] for f in FAIXAS) / n
    return media, por_faixa


def cidade_inteira(reg):
    """Por faixa: setup, mensalidade, custo de modelo e WhatsApp e líquido da cidade com todos os compradores fechados
    (teto), e a mensalidade média ponderada pela existência de cada comprador na região."""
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
                  "aliquota": al, "fmas_mensal": PRECO["fmas"][1][f], "fmas_setup": PRECO["fmas"][0][f]}
    return res


class Troca:
    """Troca ORGAOS e PRECO por um momento e devolve o original na saída (usado na ponte e na sensibilidade)."""

    def __init__(self, orgaos=None, preco=None):
        self.orgaos, self.preco = orgaos or {}, preco or {}

    def __enter__(self):
        self.velho_o = copy.deepcopy(ORGAOS)
        self.velho_p = copy.deepcopy(PRECO)
        for (reg, t), v in self.orgaos.items():
            ORGAOS[reg][t] = v
        for (prod, f), v in self.preco.items():
            PRECO[prod][0][f], PRECO[prod][1][f] = v
        return self

    def __exit__(self, *a):
        ORGAOS.clear()
        ORGAOS.update(self.velho_o)
        PRECO.clear()
        PRECO.update(self.velho_p)


def com_chance(cart, **mud):
    """Carteira com chances trocadas. None tira a linha. Um par (linha nova) acrescenta."""
    out = []
    for pr, b, q, d, rel, n in cart:
        if pr in mud and mud[pr] is None:
            continue
        out.append((pr, b, mud.get(pr, q), d, rel, n))
    return out


def lucro_mg(cart, fora=(), orgaos=None, preco=None, comissao=0.0, reg="MG", fatia=0.02):
    with Troca(orgaos, preco):
        return cenario(reg, fatia, cart, list(fora), comissao)[2]["lucro_III"]


def ponte(comissao):
    """Da conta de 22/10 à de 24/10 conferida, um passo por vez, em Minas com 2% das cidades, ano 2, Anexo III."""
    v2_org = {("MG", "saude"): {"ate20": 661, "20a100": 153, "mais100": 36},
              ("MG", "saae"): {"ate20": 166, "20a100": 87, "mais100": 28}}
    v2_preco = {("pref_B", "mais100"): PRECO_PREF_B_V2_MAIS100}
    ch = dict(camara=0.50, ata=0.10, saae=0.50, rpps=0.40, saude=0.40, servidor13=0.15, hosp=None, camara13=None)
    org = dict(v2_org)
    pre = dict(v2_preco)
    passos = []

    def passo(nome):
        passos.append((nome, lucro_mg(com_chance(CARTEIRA_ESPERADA, **ch), orgaos=org, preco=pre, comissao=comissao)))

    passo("conta de 22/10 refeita na v3 (fundo de saúde em 850 cidades, SAAE em 281, câmara e SAAE 50%, RPPS e Saúde 40%, ata 10%, assistente 15%)")
    org.pop(("MG", "saude"))
    passo("fundo de saúde de 850 para 852 cidades")
    org.pop(("MG", "saae"))
    passo("SAAE de 281 para 121 cidades")
    ch["rpps"] = 0.07
    passo("RPPS de 40% para 7% (co-compra)")
    ch["saude"] = 0.02
    passo("Saúde de 40% para 2% (3 compras de agendamento em 853 prefeituras)")
    ch["camara"] = 0.17
    passo("câmara de 50% para 17% (co-compra)")
    ch["saae"] = 0.14
    passo("SAAE de 50% para 14% (co-compra)")
    ch["ata"] = 0.01
    ch["servidor13"] = {"ate20": 0.10, "20a100": 0.025, "mais100": 0.0}
    passo("ata de 10% para 1%, e assistente da prefeitura de 15% para 10% até 20 mil, 2,5% de 20 mil a 100 mil e 0 acima (teto da prefeitura)")
    pre.pop(("pref_B", "mais100"))
    passo("prefeitura acima de 100 mil: o pacote vira 3.1 com Nível 2, que cabe no teto")
    ch.pop("hosp")
    ch.pop("camara13")
    passo("entram hospital com orçamento próprio (16 cidades, 12%) e assistente da câmara (2%)")
    out = []
    ant = None
    for nome, l in passos:
        out.append({"passo": nome, "lucro_ano2": round(l), "variacao": None if ant is None else round(l - ant)})
        ant = l
    t = lucro_mg(CARTEIRA_ESPERADA, FORA_CARTEIRA, comissao=comissao)
    out.append({"passo": "linha de fora: consórcios (21%) e conselhos sem a OAB", "lucro_ano2": round(t), "variacao": round(t - ant)})
    return out


def sensibilidade(comissao):
    """Uma troca por vez sobre a conta conferida, Minas com 2% das cidades, ano 2, só a carteira das cidades."""
    base = lucro_mg(CARTEIRA_ESPERADA, comissao=comissao)
    fmas_linha = ("fmas", "fmas", 0.01, 6, 0.30, 1)
    trocas = [
        ("câmara e SAAE de volta a 50% (as chances de 22/10, sem medição)", com_chance(CARTEIRA_ESPERADA, camara=0.50, saae=0.50), None),
        ("câmara, SAAE, RPPS e hospital nas chances da v3 publicada (50%, 50%, 25% e 25%)", com_chance(CARTEIRA_ESPERADA, camara=0.50, saae=0.50, rpps=0.25, hosp=0.25), None),
        ("co-compra limpa, lendo os objetos (câmara 11%, SAAE 9%, RPPS 5%)", com_chance(CARTEIRA_ESPERADA, camara=0.11, saae=0.09, rpps=0.05), None),
        ("câmara só no atendimento por chatbot (G1, 5 de 145, 3%)", com_chance(CARTEIRA_ESPERADA, camara=0.03), None),
        ("Saúde a 10% (a v3 publicada)", com_chance(CARTEIRA_ESPERADA, saude=0.10), None),
        ("Saúde só onde a prefeitura comprou só o 3.1 (teto da saúde somado no da prefeitura), 0,5%", com_chance(CARTEIRA_ESPERADA, saude=0.005), None),
        ("assistência social como aposta, só o módulo do CadÚnico, 1% [estimativa]", CARTEIRA_ESPERADA + [fmas_linha], None),
        ("assistente da prefeitura a 2,5% também até 20 mil (leitura estrita: implantação e 12 mensalidades no mesmo exercício)", com_chance(CARTEIRA_ESPERADA, servidor13={"ate20": 0.025, "20a100": 0.025, "mais100": 0.0}), None),
        ("hospital nas 39 cidades (com os 1031 e as fundações de rede)", CARTEIRA_ESPERADA, {("MG", "hosp"): {"ate20": 23, "20a100": 13, "mais100": 3}}),
    ]
    out = []
    for nome, cart, org in trocas:
        l = lucro_mg(cart, orgaos=org, comissao=comissao)
        out.append({"troca": nome, "lucro_ano2": round(l), "diferenca": round(l - base)})
    # linha de fora com o consórcio a 50%
    t0 = lucro_mg(CARTEIRA_ESPERADA, FORA_CARTEIRA, comissao=comissao)
    t1 = lucro_mg(CARTEIRA_ESPERADA, [("cons", "consorcio", 0.50, 6, 0.15, 1), FORA_CARTEIRA[1]], comissao=comissao)
    out.append({"troca": "consórcio a 50% na linha de fora (conta com a linha de fora)", "lucro_ano2": round(t1), "diferenca": round(t1 - t0)})
    # Brasil com as chances de Minas
    b0 = lucro_mg(CARTEIRA_BR, reg="BR", fatia=0.01, comissao=comissao)
    b1 = lucro_mg(CARTEIRA_ESPERADA, reg="BR", fatia=0.01, comissao=comissao)
    out.append({"troca": "Brasil a 1% com as chances de Minas, e não a menor entre Minas e Brasil (conta do Brasil)", "lucro_ano2": round(b1), "diferenca": round(b1 - b0)})
    return base, out


def imprime_orgaos():
    print("## Compradores por tipo e faixa (cidades com ao menos um, CNPJ próprio)\n")
    tipos = list(ORGAOS["MG"].keys())
    print("| Região | Faixa | Cidades | " + " | ".join(NOME_ORGAO[t] for t in tipos) + " | Compradores na conta por cidade |")
    print("|---" * (len(tipos) + 4) + "|")
    for reg, nome in (("MG", "Minas"), ("BR", "Brasil")):
        media, pf = compradores_por_cidade(reg)
        for f in FAIXAS:
            print(f"| {nome} | {NOME_FAIXA[f]} | {num(CIDADES[reg][f])} | " + " | ".join(num(ORGAOS[reg][t][f]) for t in tipos) + f" | {num(pf[f], 2)} |")
        print(f"| {nome} | total | {num(sum(CIDADES[reg].values()))} | " + " | ".join(num(sum(ORGAOS[reg][t].values())) for t in tipos) + f" | {num(media, 2)} |")
    sem = {reg: compradores_por_cidade(reg, [t for t in COMPRADORES if t != "saude"])[0] for reg in ("MG", "BR")}
    print(f"\nSem a Saúde (se a procuradoria somar o teto dela no da prefeitura): {num(sem['MG'], 2)} em Minas e {num(sem['BR'], 2)} no Brasil.")
    print("Distribuição inteira em Minas (compradores na conta: cidades): " + ", ".join(f"{k}: {v}" for k, v in DIST_MG.items()) + ".")
    print(f"\nFora da cidade, em linha separada: consórcios {num(FORA['MG']['consorcio'])} em Minas e {num(FORA['BR']['consorcio'])} no Brasil, conselhos profissionais sem a OAB {num(FORA['MG']['conselho'])} e {num(FORA['BR']['conselho'])}.\n")


def imprime_carteira(cart, titulo, fora=False):
    print(f"## {titulo}\n")
    print("| Produto | Quem precisa existir | Probabilidade | Atraso | Conversas em relação à prefeitura | Setup (até 20 mil, 20 a 100 mil, acima de 100 mil) | Mensalidade |")
    print("|---|---|---|---|---|---|---|")
    for prod, base, p, d, rel, nums in cart:
        s, m = PRECO[prod]
        quem = "toda cidade" if base == "cidade" else (NOME_FORA.get(base) if fora else NOME_ORGAO.get(base, base))
        print(f"| {NOME_PROD[prod]} | {quem} | {pct(p)} | {d} meses | {pct(rel)} | {brl(s['ate20'])}, {brl(s['20a100'])}, {brl(s['mais100'])} | {brl(m['ate20'])}, {brl(m['20a100'])}, {brl(m['mais100'])} |")
    print()


def imprime_regiao(reg, nome, comissao):
    cart = carteira(reg)
    media, por_faixa = mensal_por_cidade(reg, cart)
    print(f"## {nome}, carteira esperada por cidade, e a linha de fora da cidade\n")
    print(f"Mensalidade bruta média por cidade fechada no regime: {brl(media)} (até 20 mil {brl(por_faixa['ate20'])}, de 20 mil a 100 mil {brl(por_faixa['20a100'])}, acima de 100 mil {brl(por_faixa['mais100'])}).\n")
    print("| Fatia | Cidades | Órgãos por cidade (regime) | Contratos por cidade (regime) | Ano | Receita da cidade | Lucro III só da cidade | Líquido por cidade por mês (III) | Consórcios e conselhos fechados | Receita de fora | Receita total | Imposto III total | Lucro III total | Lucro V total |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for fatia in FATIAS:
        c = cenario(reg, fatia, cart, [], comissao)
        t = cenario(reg, fatia, cart, FORA_CARTEIRA, comissao)
        for ano, rot in ((1, "1"), (2, "2"), (3, "regime")):
            r, rt = c[ano], t[ano]
            print(f"| {int(round(100 * fatia))}% | {num(r['n'], 1)} | {num(c[3]['orgaos'] / r['n'], 2)} | {num(c[3]['contratos'] / r['n'], 2)} | {rot} | {brl(r['receita'])} ({r['regime_III']}) | {brl(r['lucro_III'])} | {brl(r['lucro_III'] / r['n'] / 12)} | {num(rt['fora_n'], 1)} | {brl(rt['fora_receita'])} | {brl(rt['receita'])} | {brl(rt['imposto_III'])} ({pct(rt['aliq_III'])}, {rt['regime_III']}) | {brl(rt['lucro_III'])} | {brl(rt['lucro_V'])} |")
    print()
    c2 = cenario(reg, 0.02, cart, [], comissao)[2]
    print(f"Receita do ano 2 por produto, {nome} com 2% das cidades: " + ", ".join(f"{NOME_PROD[p]} {brl(v)}" for p, v in c2["por_prod"].items()) + ".\n")


def imprime_cidade_inteira():
    print("## A cidade inteira, por faixa (prefeitura no pacote B, câmara, SAAE, RPPS e Saúde, todos fechados)\n")
    for reg, nome in (("MG", "Minas"),):
        ci = cidade_inteira(reg)
        for f in FAIXAS:
            x = ci[f]
            print(f"- Cidade com {NOME_FAIXA[f]} habitantes: {brl(x['setup'])} de implantação e {brl(x['mensal'])} por mês brutos, com {brl(x['custo'])} por mês de modelo e WhatsApp. Depois do Simples no Anexo III ({pct(x['aliquota'])} numa empresa de R$ 720 mil por ano) sobram {brl(x['liquido'])} por mês. Ponderada pela existência de cada comprador em {nome}, a mensalidade é {brl(x['mensal_ponderada'])} e o líquido {brl(x['liquido_ponderado'])}. Se a assistência social comprar, soma {brl(x['fmas_mensal'])} por mês [estimativa].")
    print()


def imprime_ponte_sens(comissao):
    print("## Ponte de 22/10 até a conta conferida (Minas, 2% das cidades, ano 2, Anexo III)\n")
    print("| Passo | Lucro do ano 2 | Variação |")
    print("|---|---|---|")
    for x in ponte(comissao):
        print(f"| {x['passo']} | {brl(x['lucro_ano2'])} | {'' if x['variacao'] is None else brl(x['variacao'])} |")
    base, sens = sensibilidade(comissao)
    print(f"\n## Sensibilidade, uma troca por vez (base: {brl(base)}, Minas, 2% das cidades, ano 2, só a carteira das cidades)\n")
    print("| Troca | Lucro do ano 2 | Diferença |")
    print("|---|---|---|")
    for x in sens:
        print(f"| {x['troca']} | {brl(x['lucro_ano2'])} | {brl(x['diferenca'])} |")
    print()


def deck_json(comissao):
    """Os números que o deck usa, com a fonte de cada um."""
    F_V3 = "dados/escopo_compradores_2026-10-24/lucro_estimado_v3.py, conferido e rodado em 24/10/2026"
    F_01 = "pesquisas/escopo_compradores_2026-10-24/01_universo_municipal.md (Receita pelo minhareceita.org, classifica_fino.py às 15:22:23)"
    F_02 = "pesquisas/escopo_compradores_2026-10-24/02_compradores_fora_do_municipio.md (Receita às 15:00 e 15:23, PNCP às 15:22)"
    F_03 = "pesquisas/escopo_compradores_2026-10-24/03_quem_compra_no_pncp.md (PNCP de 01/01/2024 a 23/10/2026, lido de 14:59 a 15:27)"
    F_04 = "pesquisas/escopo_compradores_2026-10-24/04_produto_por_comprador.md"
    F_CO = "dados/escopo_compradores_2026-10-24/conferencia_2026-10-24/co_compra_2026-10-24.json (co_compra.py, rodado em 24/10/2026 às 16:08:57)"
    F_CT = "dados/escopo_compradores_2026-10-24/conferencia_2026-10-24/contagens_2026-10-24.json (contagens.py, rodado em 24/10/2026 às 16:10:40)"
    F_RPPS = "dados/sistemas/rpps/cnpj_ente_ug_2025-07-31.csv, contada em 22/10/2026 às 14:33 e ligada pelo CNPJ do ente em 24/10/2026 às 16:10:40"
    F_PRECO = "portfolio/portfolio_prefeituras_v2_2026-10-21.md, seção 4 e tabela 5.3"
    F_JUR = "dados/portfolio/juridico_fundo_apae.md, linha 9 (certeza média para o FMS)"
    j = {"gerado_por": F_V3, "convencao": "[inf] inferência, [nv] não conferido, [estimativa] premissa sem medição"}
    medida = {
        "camara": ("Câmara (3.6)", 0.17, "co-compra medida: nas 145 cidades em que a prefeitura comprou algo do núcleo e existe câmara, 25 câmaras compraram também (17,2%). Lendo os objetos, 9 das 25 compraram coisa fora do núcleo (contabilidade, site, internet, Jusbrasil), e a co-compra limpa fica em 11%. Só 5 das 145 compraram chatbot (G1)", F_CO),
        "saude": ("Lembrete de consulta (3.4), vendido ao fundo de saúde como unidade gestora (teto próprio provável, certeza média [inf])", 0.02, "3 de 853 prefeituras compraram sistema de agendamento ou marcação (Santana do Paraíso, Além Paraíba e Monte Carmelo), razão 0,02, e nenhum fundo de saúde comprou", F_03 + " e " + F_JUR),
        "saae": ("Atendimento do SAAE (3.5 com Nível 2)", 0.14, "co-compra medida: 3 de 21 SAAEs (14,3%) nas cidades em que a prefeitura comprou. 18 dos 121 SAAEs são departamento da administração direta (natureza 1031), com teto próprio [inf]", F_CO),
        "rpps": ("Atendimento do RPPS (3.7)", 0.07, "co-compra medida: 4 de 52 (7,7%). Uma das 4 (Arceburgo) foi hospedagem de site com e-SIC, e sem ela fica 5,8%. Pela Receita, 55 RPPS de Minas são fundo ou órgão, e não autarquia, e o teto deles é [inf]", F_CO + " e " + F_RPPS),
        "hosp": ("Lembrete de consulta (3.4)", 0.12, "co-compra medida: 1 de 8 (12,5%, Varginha, comunicação multicanal). Amostra de uma compra, e o 3.4 do hospital é par B, sem compra parecida [estimativa]. Contam só os 16 com orçamento próprio (sem os 9 da natureza 1031 e as 14 fundações que tocam a rede inteira)", F_CO + " e " + F_CT),
    }
    lista = [{"tipo": "Prefeitura", "cidades_MG": 853, "cidades_BR": 5568,
              "produto": "pacote da dispensa (3.1, 3.2 e Nível 2, e acima de 100 mil só 3.1 e Nível 2) em 75% e só o 3.1 em 25%, mais o 3.13 a partir do ano 2 em 10% das cidades de até 20 mil, 2,5% das de 20 mil a 100 mil (só onde a prefeitura comprou só o 3.1) e nenhuma acima de 100 mil, pelo teto da dispensa",
              "probabilidade": 1.0, "base_da_probabilidade": "a cidade fechada é a que a prefeitura comprou. 146 de 853 prefeituras compraram algo do núcleo (17,1%)",
              "fonte": F_01 + " e " + F_03}]
    for t, (prod, p, base, fonte) in medida.items():
        lista.append({"tipo": NOME_ORGAO[t], "cidades_MG": sum(ORGAOS["MG"][t].values()), "cidades_MG_por_faixa": ORGAOS["MG"][t],
                      "cidades_BR": sum(ORGAOS["BR"][t].values()), "cidades_BR_por_faixa": ORGAOS["BR"][t], "produto": prod,
                      "probabilidade": p, "probabilidade_BR": CHANCE_BR.get(t, p), "base_da_probabilidade": base,
                      "fonte": (F_RPPS if t == "rpps" else F_01) + " e " + fonte})
    mg_m, mg_pf = compradores_por_cidade("MG")
    br_m, br_pf = compradores_por_cidade("BR")
    sem = [t for t in COMPRADORES if t != "saude"]
    mg_s, mg_spf = compradores_por_cidade("MG", sem)
    br_s, br_spf = compradores_por_cidade("BR", sem)
    j["compradores"] = {"lista": lista,
                        "por_cidade_MG": {"media": round(mg_m, 2), "ate20": round(mg_pf["ate20"], 2), "20a100": round(mg_pf["20a100"], 2), "mais100": round(mg_pf["mais100"], 2)},
                        "por_cidade_BR": {"media": round(br_m, 2), "ate20": round(br_pf["ate20"], 2), "20a100": round(br_pf["20a100"], 2), "mais100": round(br_pf["mais100"], 2)},
                        "por_cidade_sem_saude_MG": {"media": round(mg_s, 2), "ate20": round(mg_spf["ate20"], 2), "20a100": round(mg_spf["20a100"], 2), "mais100": round(mg_spf["mais100"], 2)},
                        "por_cidade_sem_saude_BR": {"media": round(br_s, 2)},
                        "distribuicao_MG": {str(k): v for k, v in DIST_MG.items()},
                        "nota": "média de compradores com CNPJ próprio que existem por cidade e entram na conta (prefeitura, câmara, Saúde, SAAE, RPPS e hospital com orçamento próprio). O teto próprio da Saúde depende de a procuradoria aceitar o fundo como unidade gestora (certeza média), e sem ele a média é a da chave por_cidade_sem_saude. Existir não é comprar: em 225 cidades de Minas algum órgão comprou algo do núcleo, em 42 dois ou mais órgãos compraram, e em 3 três órgãos compraram (" + F_03 + ")",
                        "fonte": F_01 + ", " + F_RPPS + ", " + F_CT + " e " + F_V3}
    j["fora_da_conta_no_municipio"] = [
        {"tipo": "Fundo de assistência social", "MG": sum(ORGAOS["MG"]["fmas"].values()), "BR": sum(ORGAOS["BR"]["fmas"].values()),
         "motivo": "nenhuma compra própria medida em Minas e 1 em 841 fundos no censo do 03. As duas compras usadas como prova foram feitas no CNPJ do Município: Espigão D'Oeste (RO), contrato 04695284000139/2025/60, unidade FMAS, pregão do chatbot do site, e Morro Reuter (RS), unidade Executivo Municipal. A Portaria MDS 1.041/2024 só paga sistema do Bolsa Família e do CadÚnico (art. 10, § 2, e art. 11, XII). Se entrar como aposta, é o módulo do CadÚnico a 1% [estimativa]",
         "fonte": F_01 + ", " + F_03 + " e " + F_04},
        {"tipo": "Educação (fundo ou secretaria com CNPJ)", "MG": 838, "BR": 5375, "motivo": "zero compra própria em Minas e teto próprio incerto [inf]", "fonte": F_01 + " e " + F_03},
    ]
    j["fora_da_cidade"] = [
        {"tipo": "Consórcio público", "MG": FORA["MG"]["consorcio"], "BR": FORA["BR"]["consorcio"], "entra": "sim, linha separada", "produto": "3.2 ouvidoria e e-SIC (R$ 23.020 no ano 1)", "probabilidade": "21% da fatia de cidades",
         "motivo": "co-compra medida: 17 das 78 matrizes com sede em cidade cuja prefeitura comprou também compraram (21,8%). 36 das 192 compraram algo do núcleo, mediana de R$ 21.600 por contrato. Teto de dispensa dobrado, R$ 130.984,22", "fonte": F_01 + ", " + F_03 + " e " + F_CT},
        {"tipo": "Conselho profissional", "MG": FORA["MG"]["conselho"], "BR": FORA["BR"]["conselho"], "entra": "sim, linha separada", "produto": "3.1 de 20 mil a 100 mil (R$ 30.760 no ano 1)", "probabilidade": "a mesma fatia das cidades",
         "motivo": "7 conselhos de Minas compraram chatbot ou WhatsApp em 2025 e 2026 (mediana de R$ 47.040), e 95 no Brasil (mediana de R$ 24.000). Autarquia federal sob a Lei 14.133. A OAB sai da conta (STF, ADI 3026: fora da Lei 14.133), 1 em Minas e 29 no Brasil", "fonte": F_02 + " e " + F_03},
        {"tipo": "Empresa pública municipal", "MG": 27, "BR": 201, "entra": "não",
         "motivo": "compra pela Lei 13.303, com dispensa de até R$ 50.000 por contratação de serviço (art. 29, II, citado no 04), e é comprador de cidade grande (94 das 136 cidades do Brasil passam de 100 mil). PRODABEL e CESAMA compraram valores de R$ 1,6 a 1,9 milhão", "fonte": F_01 + ", " + F_03 + " e " + F_04},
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
    ci = cidade_inteira("MG")
    j["cidade_inteira"] = {"compradores": "prefeitura no pacote B (acima de 100 mil, 3.1 com Nível 2), câmara (3.6), SAAE (3.5 com Nível 2), RPPS (3.7) e Saúde (3.4), todos fechados",
                           "por_faixa": {f: {"implantacao": ci[f]["setup"], "mensalidade": ci[f]["mensal"], "modelo_e_whatsapp_mes": round(ci[f]["custo"]),
                                             "liquido_mes": round(ci[f]["liquido"]), "mensalidade_ponderada_MG": round(ci[f]["mensal_ponderada"]),
                                             "liquido_ponderado_MG": round(ci[f]["liquido_ponderado"]),
                                             "se_assistencia_social_comprar_soma_mes": ci[f]["fmas_mensal"]} for f in FAIXAS},
                           "aliquota_anexo_III": round(ci["ate20"]["aliquota"], 4),
                           "nota": "teto: a cidade que tem os cinco compradores e fecha todos, cada um no próprio teto de dispensa (o da Saúde é provável, certeza média [inf]). A assistência social sai, porque não tem compra medida em Minas, e se comprar soma de R$ 1.360 a R$ 3.970 por mês [estimativa]. Acima de 100 mil o pacote da prefeitura é o 3.1 com Nível 2, porque o 3.1 com o 3.2 passa do teto. A ponderada multiplica cada comprador pela fração das cidades de Minas da faixa que o têm. O hospital fica fora, porque só existe em 16 cidades",
                           "fonte": F_PRECO + ", Simples no Anexo III a R$ 720 mil por ano, " + F_V3}
    for reg, chave in (("MG", "minas"), ("BR", "brasil")):
        cart = carteira(reg)
        cen = []
        for fatia in FATIAS:
            c = cenario(reg, fatia, cart, [], comissao)
            t = cenario(reg, fatia, cart, FORA_CARTEIRA, comissao)
            a2, a3, t2 = c[2], c[3], t[2]
            cen.append({"fatia": fatia, "cidades": round(a2["n"], 1),
                        "receita_bruta_ano2": round(a2["receita"]), "lucro_ano2": round(a2["lucro_III"]), "lucro_ano2_mes": round(a2["lucro_III"] / 12),
                        "regime_ano2": a2["regime_III"], "aliquota_ano2": round(a2["aliq_III"], 4),
                        "orgaos_pagantes_por_cidade": round(a3["orgaos"] / a3["n"], 2), "contratos_por_cidade": round(a3["contratos"] / a3["n"], 2),
                        "orgaos_pagantes_total": round(a3["orgaos"], 1), "contratos_total": round(a3["contratos"], 1),
                        "liquido_por_cidade_mes_ano2": round(a2["lucro_III"] / a2["n"] / 12),
                        "fora_consorcios_fechados": round(t2["fora_por_tipo"]["consorcio"]["fechados"], 1),
                        "fora_conselhos_fechados": round(t2["fora_por_tipo"]["conselho"]["fechados"], 1),
                        "fora_receita_ano2": round(t2["fora_receita"]),
                        "total_com_fora_receita_ano2": round(t2["receita"]), "total_com_fora_lucro_ano2": round(t2["lucro_III"]),
                        "total_com_fora_lucro_ano2_mes": round(t2["lucro_III"] / 12), "total_com_fora_regime": t2["regime_III"],
                        "total_com_fora_aliquota": round(t2["aliq_III"], 4)})
        media, pf = mensal_por_cidade(reg, cart)
        j[chave] = {"total_cidades": sum(CIDADES[reg].values()), "cenarios": cen, "mensalidade_media_por_cidade_regime": round(media),
                    "chances": {pr: p for pr, b, p, d, rel, n in cart},
                    "nota": "ano 2, Anexo III (Lucro Presumido acima de R$ 3,6 milhões), lucro antes do pró-labore. A conta da cidade não inclui consórcios e conselhos, que estão nas colunas fora_ e total_com_fora_",
                    "fonte": F_V3 + ", com as chances de " + F_CO + (" e a menor entre Minas e a razão do Brasil no G1 (" + F_03 + ")" if reg == "BR" else "")}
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
    c3 = cenario("MG", 0.02, CARTEIRA_ESPERADA, [], comissao)[3]
    j["dois_negocios"] = {"venda_orgaos_lucro_mes_MG_2pct_ano2": round(c["lucro_III"] / 12),
                          "venda_orgaos_lucro_ano_MG_2pct_ano2": round(c["lucro_III"]),
                          "venda_orgaos_com_fora_lucro_mes": round(t["lucro_III"] / 12),
                          "orgaos_pagantes_total_MG_2pct": round(c3["orgaos"], 1),
                          "contratos_total_MG_2pct": round(c3["contratos"], 1),
                          "liquido_por_cidade_mes": round(liq_cid),
                          "base_liquido_mes_100_assinantes": list(BASE_LIQ_MES),
                          "cidades_equivalentes_a_100_assinantes": [round(BASE_LIQ_MES[0] / liq_cid, 1), round(BASE_LIQ_MES[1] / liq_cid, 1)],
                          "fonte": F_V3 + ", e o líquido da base do slide dois-negocios de 22/10 (portfolio/produto_base_prospeccao_2026-10-22.md)"}
    j["ponte_v2_v3_MG_2pct_ano2"] = ponte(comissao)
    base_s, sens = sensibilidade(comissao)
    j["sensibilidade_MG_2pct_ano2"] = {"base": round(base_s), "trocas": sens, "fonte": F_V3}
    mg = {x["fatia"]: x for x in j["minas"]["cenarios"]}
    br = {x["fatia"]: x for x in j["brasil"]["cenarios"]}
    cif = j["cidade_inteira"]["por_faixa"]
    eq = j["dois_negocios"]["cidades_equivalentes_a_100_assinantes"]
    dn = j["dois_negocios"]
    top = max(FAIXAS, key=lambda f: cif[f]["mensalidade"])
    acima = [f for f in FATIAS if br[f]["regime_ano2"] != "Simples"]
    f_pres = acima[0] if acima else None
    nota_br = (f"Com {int(round(100 * f_pres))}% das cidades a receita passa de R$ 3,6 milhões por ano ({mil(br[f_pres]['receita_bruta_ano2'])}), e a conta troca o Simples pelo Lucro Presumido, uns {num(100 * br[f_pres]['aliquota_ano2'], 0)}% da receita. Com 1% a empresa fica no Simples, a {num(100 * br[0.01]['aliquota_ano2'], 1)}%."
               if f_pres and br[0.01]["regime_ano2"] == "Simples" else
               f"Com 1% das cidades a receita do ano 2 é {mil(br[0.01]['receita_bruta_ano2'])}, no regime {br[0.01]['regime_ano2']}.")
    sem_txt = num(mg_s, 1)
    j["frases_slide"] = {
        "cinco-orgaos": {
            "titulo": f"{num(DIST_MG[3])} das 853 cidades de Minas têm três compradores com CNPJ próprio, e a média é {num(mg_m, 1)}",
            "apoio": f"Quase sempre os três são a prefeitura, a câmara e a saúde (só uma cidade não tem câmara ativa e uma não tem fundo de saúde). {num(DIST_MG[4] + DIST_MG[5] + DIST_MG[6])} cidades têm também SAAE, RPPS ou hospital, e uma tem só dois. Prefeitura, câmara, SAAE, RPPS e hospital têm teto de dispensa próprio de R$ 65.492,11 por ano, e o da saúde depende de a procuradoria aceitar o fundo como unidade gestora (sem ele, a média cai para {sem_txt}).",
            "linha_de_fora": f"Os {FORA['MG']['consorcio']} consórcios e os {FORA['MG']['conselho']} conselhos profissionais de Minas (fora a OAB, que não segue a Lei 14.133) também compram, e entram numa conta separada da cidade.",
            "nota_assistencia_social": "O fundo de assistência social tem CNPJ em 839 cidades de Minas, mas nenhuma compra própria medida, e o dinheiro do IGD-PBF só paga sistema do Bolsa Família e do CadÚnico. Ele ficou fora da conta."},
        "cidade-inteira": {
            "titulo": f"A cidade inteira paga até R$ {num(cif[top]['mensalidade'] / 1000, 1)} mil por mês",
            "apoio": f"A cidade de até 20 mil habitantes paga R$ {num(cif['ate20']['implantacao'])} de implantação e R$ {num(cif['ate20']['mensalidade'])} por mês com prefeitura, câmara, SAAE, RPPS e saúde fechados, e sobram R$ {num(cif['ate20']['liquido_mes'])} depois do modelo, do WhatsApp e do Simples. Se a assistência social comprar, soma de R$ {num(cif['ate20']['se_assistencia_social_comprar_soma_mes'])} a R$ {num(cif['mais100']['se_assistencia_social_comprar_soma_mes'])} por mês [estimativa: nenhuma compra medida em Minas].",
            "nota_teto": "Acima de 100 mil habitantes o pacote da prefeitura é o 3.1 com Nível 2 (R$ 60.940 no ano 1), porque o 3.1 com o 3.2 passa do teto da dispensa."},
        "minas": {
            "titulo": f"Minas rende {mil(mg[0.02]['lucro_ano2'])} no ano 2 com {num(mg[0.02]['cidades'], 0)} cidades",
            "apoio": f"Cada cidade fechada deixa R$ {num(mg[0.02]['liquido_por_cidade_mes_ano2'])} líquidos por mês, e com consórcios e conselhos o ano 2 vai a {mil(mg[0.02]['total_com_fora_lucro_ano2'])}."},
        "brasil": {
            "titulo": f"No Brasil, 1% das cidades rende {mil(br[0.01]['lucro_ano2'])} no ano 2",
            "apoio": "Esses cenários são teto, e a prospecção começa pelas 853 cidades de Minas.",
            "nota": nota_br,
            "contagem": f"O Brasil tem 5.571 cidades, {num(sum(ORGAOS['BR']['camara'].values()))} câmaras, {num(sum(ORGAOS['BR']['saude'].values()))} fundos de saúde, {num(sum(ORGAOS['BR']['rpps'].values()))} RPPS municipais, {num(sum(ORGAOS['BR']['saae'].values()))} SAAEs e {num(sum(ORGAOS['BR']['hosp'].values()))} hospitais municipais com orçamento próprio."},
        "custo": {
            "titulo": f"De cada R$ 100 brutos, R$ {num(100 * j['custo']['liquido_pct'], 0)} ficam na empresa",
            "apoio": f"O imposto do Simples leva {num(100 * j['custo']['imposto_pct'], 1)}% da receita de Minas no ano 2, o WhatsApp {num(100 * j['custo']['whatsapp_pct'], 1)}% e o modelo de IA {num(100 * j['custo']['modelo_pct'], 1)}%."},
        "dois-negocios": {
            "titulo": f"A venda aos órgãos deixa R$ {num(dn['venda_orgaos_lucro_mes_MG_2pct_ano2'] / 1000, 1)} mil por mês, e a base deixa R$ 20 a 24 mil",
            "apoio": f"A venda direta deixa R$ {num(dn['venda_orgaos_lucro_mes_MG_2pct_ano2'])} por mês de lucro no ano 2 de Minas com {num(mg[0.02]['cidades'], 0)} cidades e {num(dn['orgaos_pagantes_total_MG_2pct'], 0)} órgãos pagantes, {mil(dn['venda_orgaos_lucro_ano_MG_2pct_ano2'])} no ano. Cem assinantes da base deixam o mesmo líquido que {num(eq[0], 1)} a {num(eq[1], 1)} cidades fechadas, a R$ {num(dn['liquido_por_cidade_mes'])} por cidade por mês."},
    }
    CAMPO_SLIDE = {"cinco-orgaos": "compradores e fora_da_cidade", "cidade-inteira": "cidade_inteira", "minas": "minas",
                   "brasil": "brasil", "custo": "custo", "dois-negocios": "dois_negocios"}
    for k, v in j["frases_slide"].items():
        v["fonte"] = F_V3 + ", campos " + CAMPO_SLIDE[k] + " deste JSON"
    F_DECK = ("deck Potencial do negócio de 22/10/2026, copiado em dados/escopo_compradores_2026-10-24/deck_potencial_2026-10-22_copia/ "
              "(slides cinco-orgaos, cidade-inteira, minas, brasil, custo e dois-negocios), e pesquisas/lucro_estimado_v2.py, que reproduz os números de antes")
    cu = j["custo"]
    cpf = j["compradores"]["por_cidade_MG"]
    j["antes_depois"] = [
        {"numero": "compradores por cidade", "antes": "5 órgãos", "depois": f"{num(DIST_MG[3])} das 853 cidades têm 3, média de {num(cpf['media'], 2)} ({num(cpf['ate20'], 2)}, {num(cpf['20a100'], 2)} e {num(cpf['mais100'], 2)} por faixa), e {num(mg_s, 2)} sem a Saúde. Consórcio e conselho à parte", "fonte": F_DECK + ", " + F_01 + " e " + F_CT},
        {"numero": "compradores por cidade com a régua de 22/10 (prefeitura, câmara, fundo de saúde, SAAE corrigido e RPPS oficial)", "antes": "5 órgãos", "depois": "3,40", "fonte": F_01},
        {"numero": "cidades de Minas com SAAE", "antes": 281, "depois": "121 (103 autarquias e 18 departamentos)", "fonte": F_01 + " e " + F_CT},
        {"numero": "cidades do Brasil com SAAE", "antes": "1.429 [estimativa]", "depois": "658 (contagem)", "fonte": F_01},
        {"numero": "câmaras no Brasil", "antes": 5537, "depois": 5563, "fonte": F_01},
        {"numero": "fundos de saúde no Brasil", "antes": "5.550 [estimativa]", "depois": "5.536 (contagem)", "fonte": F_01},
        {"numero": "RPPS municipais no Brasil", "antes": 2092, "depois": 2104, "fonte": F_RPPS},
        {"numero": "chance da Saúde comprar o 3.4", "antes": "40% pelo fundo", "depois": "2% (3 de 853 prefeituras compraram agendamento)", "fonte": F_03},
        {"numero": "chance da câmara", "antes": "50%", "depois": "17% (co-compra)", "fonte": F_CO},
        {"numero": "chance do SAAE", "antes": "50%", "depois": "14% (co-compra)", "fonte": F_CO},
        {"numero": "chance do RPPS", "antes": "40%", "depois": "7% (co-compra)", "fonte": F_CO},
        {"numero": "chance da ata por IA na câmara", "antes": "10%", "depois": "1%", "fonte": F_CO},
        {"numero": "chance do assistente do servidor na prefeitura", "antes": "15%", "depois": "10% até 20 mil, 2,5% de 20 mil a 100 mil (só cabe no teto com o 3.1 sozinho) e 0 acima", "fonte": F_03 + " e " + F_PRECO},
        {"numero": "pacote da prefeitura acima de 100 mil", "antes": "3.1, 3.2 e Nível 2 (R$ 83.960 no ano 1, acima do teto)", "depois": "3.1 e Nível 2 (R$ 60.940 no ano 1)", "fonte": F_PRECO},
        {"numero": "assistência social", "antes": "fora", "depois": "fora (839 cidades de Minas com CNPJ, nenhuma compra medida)", "fonte": F_01 + " e " + F_03},
        {"numero": "hospital ou fundação municipal", "antes": "fora", "depois": "16 cidades de Minas com orçamento próprio, chance de 12%", "fonte": F_CT + " e " + F_CO},
        {"numero": "assistente do servidor na câmara", "antes": "fora", "depois": "chance de 2% a partir do ano 2", "fonte": F_CO},
        {"numero": "consórcios e conselhos", "antes": "fora (consórcio só como caminho de ata)", "depois": f"linha separada: {FORA['MG']['consorcio']} consórcios a 21% e {FORA['MG']['conselho']} conselhos em Minas, {FORA['BR']['consorcio']} e {FORA['BR']['conselho']} no Brasil", "fonte": F_02 + ", " + F_03 + " e " + F_CT},
        {"numero": "mensalidade da cidade inteira", "antes": "R$ 9.930 a 13.850", "depois": f"R$ {num(cif['ate20']['mensalidade'])} a {num(cif[top]['mensalidade'])}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "implantação da cidade inteira", "antes": "R$ 32.600 a 36.600", "depois": f"R$ {num(min(cif[f]['implantacao'] for f in FAIXAS))} a {num(max(cif[f]['implantacao'] for f in FAIXAS))}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "líquido da cidade inteira por mês", "antes": "R$ 8.403 a 10.560", "depois": f"R$ {num(min(cif[f]['liquido_mes'] for f in FAIXAS))} a {num(max(cif[f]['liquido_mes'] for f in FAIXAS))}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "lucro de Minas no ano 2 com 1%, 2%, 3% e 5%", "antes": "R$ 443 mil, 868 mil, 1,28 milhão e 2,07 milhões",
         "depois": ", ".join(mil(mg[f]["lucro_ano2"]) for f in FATIAS), "fonte": F_DECK + " e " + F_V3},
        {"numero": "lucro de Minas no ano 2 com consórcios e conselhos", "antes": "não tinha",
         "depois": ", ".join(mil(mg[f]["total_com_fora_lucro_ano2"]) for f in FATIAS), "fonte": F_V3},
        {"numero": "líquido por cidade fechada por mês, Minas a 2%, ano 2", "antes": "R$ 4.242", "depois": f"R$ {num(mg[0.02]['liquido_por_cidade_mes_ano2'])}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "órgãos pagantes por cidade", "antes": "2,16 (contratos: 2,41, contando ata e assistente do servidor)", "depois": f"{num(mg[0.02]['orgaos_pagantes_por_cidade'], 2)} órgãos e {num(mg[0.02]['contratos_por_cidade'], 2)} contratos", "fonte": F_DECK + " e " + F_V3},
        {"numero": "lucro do Brasil no ano 2 com 1%, 2%, 3% e 5%", "antes": "R$ 2,72 milhões, 5,41 milhões, 8,10 milhões e 13,5 milhões",
         "depois": ", ".join(mil(br[f]["lucro_ano2"]) for f in FATIAS), "fonte": F_DECK + " e " + F_V3},
        {"numero": "receita bruta de Minas a 2% no ano 2", "antes": "R$ 1.096.924", "depois": f"R$ {num(cu['receita_bruta'])}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "partes da receita (imposto, WhatsApp, modelo, servidor, líquido)", "antes": "12,8%, 3,7%, 3,5%, 0,8% e 79,2%",
         "depois": ", ".join(num(100 * cu[k], 1) + "%" for k in ("imposto_pct", "whatsapp_pct", "modelo_pct", "servidor_pct", "liquido_pct")), "fonte": F_DECK + " e " + F_V3},
        {"numero": "lucro por mês da venda aos órgãos, Minas a 2%, ano 2", "antes": "R$ 72.361", "depois": f"R$ {num(dn['venda_orgaos_lucro_mes_MG_2pct_ano2'])}", "fonte": F_DECK + " e " + F_V3},
        {"numero": "órgãos pagantes no total, Minas a 2%", "antes": "41 (contava contrato como órgão)", "depois": f"{num(dn['orgaos_pagantes_total_MG_2pct'], 1)} órgãos e {num(dn['contratos_total_MG_2pct'], 1)} contratos", "fonte": F_DECK + " e " + F_V3},
        {"numero": "cidades fechadas que equivalem a 100 assinantes", "antes": "4,6 a 5,7", "depois": f"{num(eq[0], 1)} a {num(eq[1], 1)}", "fonte": F_DECK + " e " + F_V3},
    ]
    return j


def main():
    comissao = COMISSAO
    if "--comissao" in sys.argv:
        comissao = float(sys.argv[sys.argv.index("--comissao") + 1])
    print("# Saída de lucro_estimado_v3.py (conferida em 24/10/2026)\n")
    print(f"Dólar R$ {num(USD, 4)}. Modelo US$ {CUSTO_MODELO_RESP_USD:.5f} por resposta. Comissão de {pct(comissao)}. Um servidor de US$ {SERVIDOR_USD_MES:.0f} por mês a cada {CIDADES_POR_SERVIDOR} cidades ou compradores de fora.\n")
    imprime_orgaos()
    imprime_carteira(CARTEIRA_ESPERADA, "Carteira esperada por cidade fechada em Minas (co-compra do PNCP, ver comentários)")
    imprime_carteira(CARTEIRA_BR, "Carteira esperada por cidade fechada no Brasil (a menor entre Minas e a razão do Brasil)")
    imprime_carteira(FORA_CARTEIRA, "Linha de fora da cidade (fechados = fatia x quantos existem x probabilidade)", fora=True)
    for reg, nome in (("MG", "Minas"), ("BR", "Brasil")):
        imprime_regiao(reg, nome, comissao)
    imprime_cidade_inteira()
    imprime_ponte_sens(comissao)
    if "--json" in sys.argv:
        caminho = sys.argv[sys.argv.index("--json") + 1]
        j = deck_json(comissao)
        with open(caminho, "w", encoding="utf-8") as fh:
            json.dump(j, fh, ensure_ascii=False, indent=2)
        print(f"Números do deck gravados em {caminho}.")


if __name__ == "__main__":
    main()
