#!/usr/bin/env python3
"""Lucro da carteira de prefeituras com todos os órgãos de cada cidade, Minas e Brasil
(pontos 3.2, 3.2.1, 3.2.2 e 2.3 do Ramon, 22/10/2026). python3 puro, sem dependência.

Rode: python3 lucro_estimado_v2.py                 (frases e tabelas em Markdown)
      python3 lucro_estimado_v2.py --comissao 0.10  (repete a conta com a comissão de quem indica)

Toda premissa está nas constantes abaixo, com a fonte e a hora em que foi lida. O que é estimativa
minha está marcado [estimativa].
"""
import math
import sys

# 1. Cidades por faixa de população. IBGE, estimativa de população 2025, SIDRA tabela 6579 variável 9324,
#    https://apisidra.ibge.gov.br/values/t/6579/n6/all/v/9324/p/2025, lida em 22/10/2026 às 14:31.
#    O SIDRA devolveu 5.571 linhas de município (o IBGE fala em 5.570, a diferença de uma linha não muda a conta).
FAIXAS = ["ate20", "20a100", "mais100"]
NOME_FAIXA = {"ate20": "até 20 mil", "20a100": "20 mil a 100 mil", "mais100": "acima de 100 mil"}
CIDADES = {"MG": {"ate20": 663, "20a100": 154, "mais100": 36},
           "BR": {"ate20": 3819, "20a100": 1414, "mais100": 338}}

# 2. Órgãos que existem, por tipo e faixa: número de cidades com ao menos um órgão ativo do tipo, com CNPJ próprio.
#    MG: cadastro CNPJ da Receita pelo espelho minhareceita.org, naturezas jurídicas 1031, 1066, 1120, 1155, 1180,
#    1210, 1228, 1244, 1279, 1309 e 1333, 8.612 estabelecimentos ativos, lido em 22/10/2026 às 14:31
#    (dados/sistemas/cnpj/mr_orgaos_municipais_MG_2026-10-22.json, contagem por orgaos_contagem.py às 14:35).
#    Câmara: natureza 1066 (852 cidades em MG, 5.537 no Brasil, Receita). FMS: razão social "FUNDO ... SAUDE".
#    SAAE: CNAE 3600-6/01, 3600-6/02, 3701-1/00 e 3702-9/00 ou razão social SAAE, DMAE, SAMAE, "AGUA E ESGOTO".
#    RPPS: lista oficial da Secretaria de Regime Próprio e Complementar, CSV "CNPJ ente x CNPJ UG atualizado até
#    31/07/2025", https://www.gov.br/previdencia/pt-br/assuntos/rpps/estatisticas-e-informacoes-dos-rpps, lido em
#    22/10/2026 às 14:33: 2.131 entes com REGIME = RPPS, 2.092 casados com o município pelo nome (27 são governos
#    estaduais e 12 têm nome antigo), 218 em Minas.
ORGAOS = {
    "MG": {"camara": {"ate20": 662, "20a100": 154, "mais100": 36},
           "fms": {"ate20": 661, "20a100": 153, "mais100": 36},
           "saae": {"ate20": 166, "20a100": 87, "mais100": 28},
           "rpps": {"ate20": 126, "20a100": 64, "mais100": 28}},
    "BR": {"camara": {"ate20": 3791, "20a100": 1409, "mais100": 337},
           "rpps": {"ate20": 1153, "20a100": 669, "mais100": 270}},
}
# Brasil, SAAE: só a natureza 1120 (autarquia) foi baixada para o país inteiro (2.483 ativas, 14:33). Em Minas a
# autarquia é 102 das 281 cidades com SAAE (as outras são departamento da prefeitura ou fundo com CNPJ próprio).
# O Brasil recebe o fator de Minas por faixa [estimativa].
SAAE_BR_SO_AUTARQUIA = {"ate20": 215, "20a100": 235, "mais100": 84}
SAAE_MG_SO_AUTARQUIA = {"ate20": 49, "20a100": 42, "mais100": 11}
ORGAOS["BR"]["saae"] = {f: round(SAAE_BR_SO_AUTARQUIA[f] * ORGAOS["MG"]["saae"][f] / SAAE_MG_SO_AUTARQUIA[f]) for f in FAIXAS}
# Brasil, FMS: a fração de Minas (661 de 663, 153 de 154, 36 de 36) aplicada às cidades do Brasil [estimativa].
ORGAOS["BR"]["fms"] = {f: round(CIDADES["BR"][f] * ORGAOS["MG"]["fms"][f] / CIDADES["MG"][f]) for f in FAIXAS}

# 3. Preços da tabela v2 (seção 4 de portfolio/portfolio_prefeituras_v2_2026-10-21.md, lida em 22/10/2026 às 14:25).
#    pref_A = só o atendimento (3.1). pref_B = pacote da dispensa (3.1 + 3.2 ouvidoria + um sistema no Nível 2).
#    camara = 3.6 por faixa. ata = 3.10 ata e redação legislativa. saae = 3.5 com Nível 2 (3.000 + 7.300 de setup).
#    rpps = 3.7. fms = 3.4 lembrete de consulta (as mensagens de utilidade são repassadas ao fundo, fora da conta).
#    servidor13 = 3.13 assistente do servidor.
PRECO = {
    "pref_A": ({"ate20": 3000, "20a100": 4000, "mais100": 6000}, {"ate20": 1360, "20a100": 2230, "mais100": 3970}),
    "pref_B": ({"ate20": 12800, "20a100": 13800, "mais100": 15800}, {"ate20": 3070, "20a100": 3940, "mais100": 5680}),
    "camara": ({"ate20": 2000, "20a100": 3000, "mais100": 3000}, {"ate20": 770, "20a100": 2080, "mais100": 2080}),
    "ata": ({f: 6000 for f in FAIXAS}, {f: 3500 for f in FAIXAS}),
    "saae": ({f: 10300 for f in FAIXAS}, {f: 950 for f in FAIXAS}),
    "rpps": ({f: 2500 for f in FAIXAS}, {f: 2510 for f in FAIXAS}),
    "fms": ({f: 5000 for f in FAIXAS}, {f: 2630 for f in FAIXAS}),
    "servidor13": ({f: 3000 for f in FAIXAS}, {f: 2250 for f in FAIXAS}),
}
NOME_PROD = {"pref_A": "Prefeitura, só atendimento (3.1)", "pref_B": "Prefeitura, pacote da dispensa (3.1, 3.2, Nível 2)",
             "camara": "Câmara (3.6)", "ata": "Câmara, ata por IA (3.10)", "saae": "SAAE (3.5 com Nível 2)",
             "rpps": "RPPS (3.7)", "fms": "Fundo de Saúde (3.4)", "servidor13": "Assistente do servidor (3.13)"}
TETO_DISPENSA = 65492.11  # Decreto 12.807/2025, seção 5.1 do portfólio. Cada órgão com CNPJ próprio tem o seu.

# 4. Carteira por cidade fechada [estimativa]. Cada linha: produto, quem precisa existir na cidade ("cidade" vale
#    para toda cidade), probabilidade de fechar dado que o órgão existe, atraso em meses depois da prefeitura,
#    conversas do órgão em relação às da prefeitura, e número de WhatsApp próprio (0 = não usa WhatsApp).
#    A prefeitura entra primeiro e compra o pacote B em 75% das vezes e só o atendimento em 25% (ontem a mistura era
#    60% B, 25% A e 15% cidade inteira, e a cidade inteira agora é modelada órgão por órgão). A câmara fecha em
#    metade das cidades 6 meses depois, SAAE e RPPS onde existem, o fundo de saúde em 40% das cidades, a ata por
#    IA em 20% das câmaras fechadas, e o assistente do servidor em 15% das prefeituras só a partir do ano 2, porque
#    no ano 1 ele estoura o teto da dispensa junto com o pacote (R$ 49.640 + R$ 30.000 > R$ 65.492,11).
CARTEIRA_ESPERADA = [
    ("pref_A", "cidade", 0.25, 0, 1.00, 1),
    ("pref_B", "cidade", 0.75, 0, 1.00, 1),
    ("camara", "camara", 0.50, 6, 0.15, 1),
    ("ata", "camara", 0.10, 9, 0.00, 0),
    ("saae", "saae", 0.50, 6, 0.40, 1),
    ("rpps", "rpps", 0.40, 6, 0.15, 1),
    ("fms", "fms", 0.40, 6, 0.50, 1),
    ("servidor13", "cidade", 0.15, 12, 0.20, 0),
]
# Carteira cheia: cada órgão que existe na cidade compra o seu produto (prefeitura no pacote B, câmara, SAAE, RPPS e
# fundo de saúde), com os mesmos atrasos. Responde "o líquido por cidade com todos os órgãos".
CARTEIRA_CHEIA = [
    ("pref_B", "cidade", 1.00, 0, 1.00, 1),
    ("camara", "camara", 1.00, 6, 0.15, 1),
    ("saae", "saae", 1.00, 6, 0.40, 1),
    ("rpps", "rpps", 1.00, 6, 0.15, 1),
    ("fms", "fms", 1.00, 6, 0.50, 1),
]

# 5. Fatias de cidades fechadas ao fim do ano 1 e entrada linear ao longo do ano 1.
FATIAS = [0.01, 0.02, 0.03, 0.05]

# 6. Custos. Dólar: série 1 do SGS do Banco Central (PTAX venda) de 22/10/2026,
#    https://api.bcb.gov.br/dados/serie/bcdata.sgs.1/dados/ultimos/1?formato=json, lida em 22/10/2026 às 14:31.
USD = 5.0383
# Modelo por resposta, como ontem (lucro_estimado.py de 21/10/2026): Haiku 5.5 classifica (1.500 tokens de entrada,
# 20 de saída, US$ 0,10 e 0,50 por milhão) e Sonnet 5.5 responde (1.500 de entrada e 150 de saída, US$ 2,00 e
# 10,00 por milhão), sem cache. Preços lidos em 21/10/2026 em https://docs.anthropic.com/en/docs/about-claude/pricing.
CUSTO_MODELO_RESP_USD = (1500 * 0.10 + 20 * 0.50 + 1500 * 2.00 + 150 * 10.00) / 1e6
RESP_POR_CONVERSA = 7.6  # medido na clínica (decisão 33 de decisoes_base_2026-10-19.md), estimativa para o órgão
CONVERSAS_PREFEITURA = {"ate20": 600, "20a100": 1200, "mais100": 2000}  # por mês [estimativa], como ontem
# WhatsApp Cloud API (https://developers.facebook.com/docs/whatsapp/pricing, lida em 21/10/2026): desde 01/10/2026 a
# mensagem de serviço é cobrada a partir da 1.001ª entregue por número por mês, US$ 0,0068 cada [estimativa, tarifa
# de utilidade do Brasil que a página cita, o CSV da tarifa de serviço não abre fora do navegador].
WA_USD_POR_MSG = 0.0068
WA_GRATIS_POR_NUMERO = 1000
ATA_CUSTO_USD_MES = 15.0  # [estimativa] transcrição de 4 sessões de 3 h por mês e redação pelo Sonnet
SERVIDOR_USD_MES = 150.0  # AWS São Paulo [estimativa da tarefa de 21/10]
CIDADES_POR_SERVIDOR = 20  # [estimativa] o limite 3 de ontem: 43 cidades pedem dois ou três servidores
# Comissão de quem indica. Ontem a conta levava 10% sobre a fatura paga em metade das cidades, que era a premissa de
# um contrato com a Rita (indicação). Hoje (22/10, ponto 3.3.2) esse contrato foi para a gaveta, então o padrão é zero.
COMISSAO = 0.0
FRACAO_CIDADES_COM_COMISSAO = 0.5

# 7. Imposto. Simples Nacional, Anexos III e V (LC 123/2006 com a redação da LC 155/2016, lida em 21/10/2026 na
#    Câmara dos Deputados). Acima do sublimite de R$ 3,6 milhões o ISS sai do Simples, e acima de R$ 4,8 milhões a
#    empresa sai do Simples. A conta troca para o Lucro Presumido acima de R$ 3,6 milhões, por prudência:
#    IRPJ 15% sobre a base presumida de 32% mais adicional de 10% sobre o que passa de R$ 240 mil por ano, CSLL 9%
#    sobre 32%, PIS 0,65% e COFINS 3% sobre a receita, e ISS de 5% [estimativa, teto da LC 116, a alíquota de BH
#    para o serviço não foi lida].
ANEXO_III = [(180000, 0.060, 0), (360000, 0.112, 9360), (720000, 0.135, 17640),
             (1800000, 0.160, 35640), (3600000, 0.210, 125640), (4800000, 0.330, 648000)]
ANEXO_V = [(180000, 0.155, 0), (360000, 0.180, 4500), (720000, 0.195, 9900),
           (1800000, 0.205, 17100), (3600000, 0.230, 62100), (4800000, 0.305, 540000)]
SUBLIMITE = 3600000.0
ISS_PRESUMIDO = 0.05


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
    """Entrada linear das cidades no ano 1. Devolve (fração dos setups que cai no ano, meses ativos em média no ano)
    para um órgão que entra `atraso` meses depois da prefeitura. Ano 3 é o regime: 12 meses, sem setup."""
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


def cenario(reg, fatia, carteira, comissao):
    total_cidades = sum(CIDADES[reg].values())
    n_cid = fatia * total_cidades
    out = {}
    for ano in (1, 2, 3):
        r = {"n": n_cid, "setups": 0.0, "mensal": 0.0, "modelo": 0.0, "whatsapp": 0.0, "orgaos": 0.0, "por_prod": {}}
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
                if ano == 3:
                    r["orgaos"] += n
            r["por_prod"][prod] = rec_p
        r["receita"] = r["setups"] + r["mensal"]
        r["servidor"] = math.ceil(n_cid / CIDADES_POR_SERVIDOR) * SERVIDOR_USD_MES * USD * 12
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


def mensal_por_cidade(reg, carteira):
    """Mensalidade bruta média por cidade fechada no regime, e por faixa."""
    tot = {f: 0.0 for f in FAIXAS}
    for prod, base, p, d, rel, nums in carteira:
        for f in FAIXAS:
            tot[f] += existe(reg, base, f) * p * PRECO[prod][1][f]
    n = sum(CIDADES[reg].values())
    media = sum(tot[f] * CIDADES[reg][f] for f in FAIXAS) / n
    return media, tot


def imprime_regiao(reg, nome, carteira, comissao, rotulo):
    total = sum(CIDADES[reg].values())
    print(f"## {nome}, {rotulo}\n")
    media, por_faixa = mensal_por_cidade(reg, carteira)
    print(f"Mensalidade bruta média por cidade fechada no regime: {brl(media)} (cidade de até 20 mil {brl(por_faixa['ate20'])}, de 20 mil a 100 mil {brl(por_faixa['20a100'])}, acima de 100 mil {brl(por_faixa['mais100'])}).\n")
    for fatia in FATIAS:
        c = cenario(reg, fatia, carteira, comissao)
        a1, a2, a3 = c[1], c[2], c[3]
        print(f"### {int(round(100 * fatia))}% das {num(total)} cidades ({num(a1['n'], 1)} cidades, {num(a3['orgaos'], 1)} órgãos pagantes no regime)\n")
        for ano, r, rot in ((1, a1, "Ano 1, entrada linear, prefeitura ativa 6 meses em média, com os setups"),
                            (2, a2, "Ano 2, carteira cheia de prefeituras, os órgãos secundários terminam de entrar"),
                            (3, a3, "Regime (ano 3 em diante), todos pagam 12 mensalidades")):
            liq = r["lucro_III"] / r["n"] / 12
            print(f"- {rot}: receita bruta de {brl(r['receita'])} ({brl(r['setups'])} de setups e {brl(r['mensal'])} de mensalidades). "
                  f"Custos: modelo {brl(r['modelo'])}, WhatsApp {brl(r['whatsapp'])}, servidor {brl(r['servidor'])}, comissão {brl(r['comissao'])}. "
                  f"Imposto no Anexo III: {brl(r['imposto_III'])} ({pct(r['aliq_III'])}, {r['regime_III']}). No Anexo V: {brl(r['imposto_V'])} ({pct(r['aliq_V'])}). "
                  f"Lucro antes do trabalho dele: {brl(r['lucro_III'])} no Anexo III ({brl(r['lucro_III'] / 12)} por mês) e {brl(r['lucro_V'])} no Anexo V. "
                  f"Líquido por cidade por mês no Anexo III: {brl(liq)}.")
        print()
    print("| Fatia | Cidades | Órgãos no regime | Ano | Receita bruta | Setups | Mensalidades | Modelo | WhatsApp | Servidor | Comissão | Imposto III | Lucro III | Imposto V | Lucro V | Líquido por cidade por mês (III) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for fatia in FATIAS:
        c = cenario(reg, fatia, carteira, comissao)
        for ano, rot in ((1, "1"), (2, "2"), (3, "regime")):
            r = c[ano]
            print(f"| {int(round(100 * fatia))}% | {num(r['n'], 1)} | {num(c[3]['orgaos'], 1)} | {rot} | {brl(r['receita'])} | {brl(r['setups'])} | {brl(r['mensal'])} | {brl(r['modelo'])} | {brl(r['whatsapp'])} | {brl(r['servidor'])} | {brl(r['comissao'])} | {brl(r['imposto_III'])} | {brl(r['lucro_III'])} | {brl(r['imposto_V'])} | {brl(r['lucro_V'])} | {brl(r['lucro_III'] / r['n'] / 12)} |")
    print()


def imprime_orgaos():
    print("## Órgãos por tipo e faixa (cidades com ao menos um órgão do tipo, com CNPJ próprio e teto próprio de R$ 65.492,11)\n")
    print("| Região | Faixa | Cidades | Câmara | Fundo de Saúde | SAAE | RPPS |")
    print("|---|---|---|---|---|---|---|")
    for reg, nome in (("MG", "Minas"), ("BR", "Brasil")):
        for f in FAIXAS:
            o = ORGAOS[reg]
            print(f"| {nome} | {NOME_FAIXA[f]} | {num(CIDADES[reg][f])} | {num(o['camara'][f])} | {num(o['fms'][f])} | {num(o['saae'][f])} | {num(o['rpps'][f])} |")
        tot = sum(CIDADES[reg].values())
        print(f"| {nome} | total | {num(tot)} | {num(sum(ORGAOS[reg]['camara'].values()))} | {num(sum(ORGAOS[reg]['fms'].values()))} | {num(sum(ORGAOS[reg]['saae'].values()))} | {num(sum(ORGAOS[reg]['rpps'].values()))} |")
    print("\nNo Brasil, SAAE e Fundo de Saúde são [estimativa] escalados de Minas (ver as constantes). Câmara e RPPS são contagem.\n")


def imprime_carteira(carteira, titulo):
    print(f"## {titulo}\n")
    print("| Produto | Quem precisa existir | Probabilidade dado que existe | Atraso depois da prefeitura | Conversas em relação à prefeitura | Setup (até 20 mil, 20 a 100 mil, acima de 100 mil) | Mensalidade |")
    print("|---|---|---|---|---|---|---|")
    for prod, base, p, d, rel, nums in carteira:
        s, m = PRECO[prod]
        print(f"| {NOME_PROD[prod]} | {'toda cidade' if base == 'cidade' else base} | {pct(p)} | {d} meses | {pct(rel)} | {brl(s['ate20'])}, {brl(s['20a100'])}, {brl(s['mais100'])} | {brl(m['ate20'])}, {brl(m['20a100'])}, {brl(m['mais100'])} |")
    print()


def imprime_cidade_cheia():
    print("## A cidade com todos os órgãos, por faixa (prefeitura no pacote B, câmara, SAAE, RPPS e fundo de saúde, todos fechados)\n")
    for f in FAIXAS:
        setup = sum(PRECO[p][0][f] for p in ("pref_B", "camara", "saae", "rpps", "fms"))
        mensal = sum(PRECO[p][1][f] for p in ("pref_B", "camara", "saae", "rpps", "fms"))
        custo = 0.0
        for prod, base, p, d, rel, nums in CARTEIRA_CHEIA:
            m, w = custo_mes(prod, f, rel, nums)
            custo += m + w
        al = imposto(720000, ANEXO_III)[1]
        print(f"- Cidade de {NOME_FAIXA[f]} habitantes: {brl(setup)} de setups no total e {brl(mensal)} por mês brutos, com {brl(custo)} por mês de modelo e WhatsApp. "
              f"Depois do Simples no Anexo III (alíquota efetiva de {pct(al)} numa empresa de R$ 720 mil por ano) sobram {brl(mensal - custo - al * mensal)} por mês.")
    print()


def main():
    comissao = COMISSAO
    if "--comissao" in sys.argv:
        comissao = float(sys.argv[sys.argv.index("--comissao") + 1])
    print("# Saída de lucro_estimado_v2.py\n")
    print(f"Dólar R$ {num(USD, 4)}. Modelo US$ {CUSTO_MODELO_RESP_USD:.5f} por resposta. Comissão de {pct(comissao)} sobre a fatura paga em {pct(FRACAO_CIDADES_COM_COMISSAO)} das cidades. Um servidor de US$ {SERVIDOR_USD_MES:.0f} por mês a cada {CIDADES_POR_SERVIDOR} cidades.\n")
    imprime_orgaos()
    imprime_carteira(CARTEIRA_ESPERADA, "Carteira esperada por cidade fechada [estimativa]")
    for reg, nome in (("MG", "Minas"), ("BR", "Brasil")):
        imprime_regiao(reg, nome, CARTEIRA_ESPERADA, comissao, "carteira esperada")
    imprime_cidade_cheia()
    for reg, nome in (("MG", "Minas"), ("BR", "Brasil")):
        imprime_regiao(reg, nome, CARTEIRA_CHEIA, comissao, "carteira cheia (todo órgão que existe compra)")


if __name__ == "__main__":
    main()
