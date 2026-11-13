#!/usr/bin/env python3
"""Lucro por mes do portfolio de prefeituras (E.1, ponto 3.2 de 21/10/2026). python3 puro, sem dependencia.

Rode: python3 lucro_estimado.py            (frases e tabela em Markdown)
      python3 lucro_estimado.py --csv      (uma linha por cenario)

Toda premissa esta nas constantes abaixo, com a fonte e a data em que foi lida.
"""
import re
import sys

# 1. Cidades de Minas por faixa de populacao (IBGE 2025, pela secao 10 de
#    portfolio/portfolio_prefeituras_v2_2026-10-21.md, lida em 21/10/2026). Soma 853.
CIDADES = {"ate20": 663, "20a100": 154, "mais100": 36}
TOTAL_CIDADES = sum(CIDADES.values())

# 2. Precos da tabela v2 (secao 4 do mesmo arquivo, lida em 21/10/2026), em R$.
#    A = so o atendimento (3.1). B = pacote da dispensa (3.1 + 3.2 + um sistema no Nivel 2).
#    C = cidade inteira (B + Camara 3.6 + Fundo de Saude 3.4). Setup e mensalidade por faixa.
SETUP = {"A": {"ate20": 3000, "20a100": 4000, "mais100": 6000},
         "B": {"ate20": 12800, "20a100": 13800, "mais100": 15800},
         "C": {"ate20": 19800, "20a100": 21800, "mais100": 23800}}
MENSAL = {"A": {"ate20": 1360, "20a100": 2230, "mais100": 3970},
          "B": {"ate20": 3070, "20a100": 3940, "mais100": 5680},
          "C": {"ate20": 6470, "20a100": 8650, "mais100": 10390}}

# 3. Mistura por cidade fechada (premissa da tarefa de 21/10): 60% pacote da dispensa,
#    25% so atendimento, 15% cidade inteira.
MIX = {"B": 0.60, "A": 0.25, "C": 0.15}

# 4. Fatias de mercado ao fim de 12 meses (premissa da tarefa), entrada linear no ano 1
#    (cada cidade fica ativa em media MESES_ATIVOS_ANO1 meses no ano 1) e carteira cheia no ano 2.
FATIAS = [0.01, 0.02, 0.03, 0.05]
MESES_ATIVOS_ANO1 = 6.0

# 5. Dolar: serie 1 do SGS do Banco Central (PTAX venda), 21/10/2026,
#    https://api.bcb.gov.br/dados/serie/bcdata.sgs.1/dados/ultimos/1?formato=json, lida em 21/10/2026.
USD = 5.0277

# 6. Modelo de linguagem, precos por milhao de tokens em US$,
#    https://docs.anthropic.com/en/docs/about-claude/pricing, lida em 21/10/2026.
#    Haiku 5.5 classifica cada mensagem (prompt ate 100 mil tokens): 0,10 entrada e 0,50 saida.
#    Sonnet 5.5 escreve a resposta: 2,00 entrada e 10,00 saida. Sem cache (conta conservadora).
HAIKU_IN, HAIKU_OUT = 0.10, 0.50
SONNET_IN, SONNET_OUT = 2.00, 10.00
TOK_IN, TOK_OUT = 1500, 150          # por resposta (premissa da tarefa)
TOK_OUT_CLASSIF = 20                 # a classificacao devolve um rotulo curto (estimativa)
RESP_POR_CONVERSA = 7.6              # decisao 33 de decisoes_base_2026-10-19.md (medido na clinica), estimativa para a prefeitura

# 7. Conversas por mes por cidade: a tarefa fixa a faixa de 600 a 2.000. A distribuicao por
#    tamanho de cidade e estimativa minha. A cidade inteira (C) tem tres numeros (prefeitura,
#    camara e fundo de saude) e 1,5 vez as conversas (estimativa).
CONVERSAS = {"ate20": 600, "20a100": 1200, "mais100": 2000}
NUMEROS = {"A": 1, "B": 1, "C": 3}
MULT_CONVERSAS = {"A": 1.0, "B": 1.0, "C": 1.5}

# 8. WhatsApp Cloud API, https://developers.facebook.com/docs/whatsapp/pricing, lida em 21/10/2026.
#    Desde 01/10/2026 a Meta cobra por mensagem de servico (a resposta dentro da janela de 24 h)
#    a partir da 1.001a mensagem entregue por numero por mes. As primeiras 1.000 sao gratis e nao
#    acumulam. A mensagem do cidadao para a prefeitura nunca e cobrada. A tarifa de servico do
#    Brasil fica num CSV que a pagina nao serve fora do navegador. A propria pagina cita 0,68
#    centavo de dolar por mensagem como a tarifa atual de utilidade e autenticacao no Brasil, e
#    esse e o numero usado aqui para a mensagem de servico (estimativa marcada).
WA_USD_POR_MSG = 0.0068
WA_GRATIS_POR_NUMERO = 1000

# 9. Servidor AWS Sao Paulo compartilhado pela carteira inteira: US$ 100 a 200 por mes
#    (estimativa da tarefa). Uso o meio da faixa.
SERVIDOR_USD_MES = 150.0

# 10. Comissao de 10% sobre fatura paga em metade das cidades (parametro da tarefa).
COMISSAO = 0.10
FRACAO_CIDADES_COM_COMISSAO = 0.5

# 11. Imposto. O regime da Bring Data nao esta escrito em OFF/ nem em bringdata/ (grep de
#     21/10/2026 por "Simples", "anexo", "lucro presumido", "fator R"). A decisao 61 de
#     decisoes_base_2026-10-19.md so diz que um contador confirma o Simples e o fator R.
#     Por isso a conta mostra o Simples Nacional nos Anexos III e V lado a lado. Tabelas da
#     LC 123/2006 com a redacao da LC 155/2016 (vigencia 01/01/2018), lidas em 21/10/2026 em
#     https://www2.camara.leg.br/legin/fed/leicom/2006/leicomplementar-123-14-dezembro-2006-548099-normaatualizada-pl.html
#     (a pagina anota a LC 214/2025 e a LC 227/2026 sobre os anexos, e as faixas e aliquotas
#     continuam as de 2018). Cada linha: (teto da receita bruta em 12 meses, aliquota nominal, parcela a deduzir).
#     Aliquota efetiva = (RBT12 x aliquota - parcela a deduzir) / RBT12 (art. 18, par. 1o-A).
#     Fator R (art. 18, par. 5o-J e 5o-M): folha de salarios dos ultimos 12 meses dividida pela
#     receita bruta dos ultimos 12 meses. Com 28% ou mais, o servico cai no Anexo III. Abaixo, no V.
ANEXO_III = [(180000, 0.060, 0), (360000, 0.112, 9360), (720000, 0.135, 17640),
             (1800000, 0.160, 35640), (3600000, 0.210, 125640), (4800000, 0.330, 648000)]
ANEXO_V = [(180000, 0.155, 0), (360000, 0.180, 4500), (720000, 0.195, 9900),
           (1800000, 0.205, 17100), (3600000, 0.230, 62100), (4800000, 0.305, 540000)]


def aliquota_efetiva(rbt12, tabela):
    """Aliquota efetiva do Simples para uma receita bruta de 12 meses. Acima de R$ 4,8 milhoes a empresa sai do Simples."""
    if rbt12 <= 0:
        return 0.0
    for teto, aliq, deduz in tabela:
        if rbt12 <= teto:
            return (rbt12 * aliq - deduz) / rbt12
    return None


def peso(faixa):
    return CIDADES[faixa] / TOTAL_CIDADES


def custo_modelo_resposta_usd():
    haiku = (TOK_IN * HAIKU_IN + TOK_OUT_CLASSIF * HAIKU_OUT) / 1e6
    sonnet = (TOK_IN * SONNET_IN + TOK_OUT * SONNET_OUT) / 1e6
    return haiku + sonnet


def custo_variavel_cidade_mes_brl(cenario, faixa):
    """Modelo mais WhatsApp, por cidade por mes, em R$."""
    conversas = CONVERSAS[faixa] * MULT_CONVERSAS[cenario]
    respostas = conversas * RESP_POR_CONVERSA
    modelo = respostas * custo_modelo_resposta_usd()
    cobradas = max(0.0, respostas - WA_GRATIS_POR_NUMERO * NUMEROS[cenario])
    whatsapp = cobradas * WA_USD_POR_MSG
    return modelo * USD, whatsapp * USD, respostas


def medias_ponderadas():
    """Setup, mensalidade e custo variavel medios por cidade fechada, ponderados por faixa e pela mistura."""
    setup = mensal = modelo = wa = resp = 0.0
    for cen, frac in MIX.items():
        for faixa in CIDADES:
            w = frac * peso(faixa)
            setup += w * SETUP[cen][faixa]
            mensal += w * MENSAL[cen][faixa]
            m, a, r = custo_variavel_cidade_mes_brl(cen, faixa)
            modelo += w * m
            wa += w * a
            resp += w * r
    return setup, mensal, modelo, wa, resp


def cenario(fatia):
    n = fatia * TOTAL_CIDADES
    setup, mensal, modelo, wa, resp = medias_ponderadas()
    out = {}
    for ano, meses, com_setup in (("ano1", MESES_ATIVOS_ANO1, True), ("ano2", 12.0, False)):
        rec_setup = n * setup if com_setup else 0.0
        rec_mensal = n * mensal * meses
        receita = rec_setup + rec_mensal
        c_modelo = n * modelo * meses
        c_wa = n * wa * meses
        c_serv = SERVIDOR_USD_MES * USD * 12
        c_com = receita * COMISSAO * FRACAO_CIDADES_COM_COMISSAO
        custos_sem_imposto = c_modelo + c_wa + c_serv + c_com
        r = {"n": n, "receita": receita, "rec_setup": rec_setup, "rec_mensal": rec_mensal,
             "modelo": c_modelo, "whatsapp": c_wa, "servidor": c_serv, "comissao": c_com}
        for nome, tab in (("III", ANEXO_III), ("V", ANEXO_V)):
            al = aliquota_efetiva(receita, tab)
            imposto = receita * al if al is not None else None
            r["aliq_" + nome] = al
            r["imposto_" + nome] = imposto
            r["lucro_" + nome] = receita - custos_sem_imposto - imposto if imposto is not None else None
        out[ano] = r
    return out


def brl(v):
    if v is None:
        return "fora do Simples"
    s = f"{v:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "R$ " + s


def pct(v):
    return "fora do Simples" if v is None else f"{100 * v:.2f}%".replace(".", ",")


def _main():
    setup, mensal, modelo, wa, resp = medias_ponderadas()
    cmr = custo_modelo_resposta_usd()
    if "--csv" in sys.argv:
        print("fatia,cidades,ano,receita,setups,mensalidades,modelo,whatsapp,servidor,comissao,imposto_III,lucro_III,imposto_V,lucro_V")
        for f in FATIAS:
            c = cenario(f)
            for ano in ("ano1", "ano2"):
                r = c[ano]
                print(",".join(str(round(x, 2)) if isinstance(x, float) else str(x) for x in
                      (f, r["n"], ano, r["receita"], r["rec_setup"], r["rec_mensal"], r["modelo"], r["whatsapp"],
                       r["servidor"], r["comissao"], r["imposto_III"], r["lucro_III"], r["imposto_V"], r["lucro_V"])))
        return
    print("## Premissas por cidade fechada (media ponderada pelas 853 cidades e pela mistura 60/25/15)\n")
    print(f"- A cidade fechada media paga {brl(setup)} de setup e {brl(mensal)} por mes, pela tabela v2 e pela mistura de 60% pacote da dispensa, 25% so atendimento e 15% cidade inteira.")
    print(f"- Ela gera {resp:,.0f} respostas do bot por mes (conversas por faixa vezes {RESP_POR_CONVERSA} respostas por conversa).".replace(",", "."))
    print(f"- Cada resposta custa US$ {cmr:.5f} de modelo (Haiku 5.5 classifica e Sonnet 5.5 escreve, {TOK_IN} tokens de entrada e {TOK_OUT} de saida, sem cache), o que da {brl(modelo)} por cidade por mes a R$ {USD:.4f} por dolar.")
    print(f"- O WhatsApp custa {brl(wa)} por cidade por mes: a Meta cobra US$ {WA_USD_POR_MSG} por mensagem de servico a partir da 1.001a por numero por mes, desde 01/10/2026.")
    print(f"- O servidor compartilhado custa US$ {SERVIDOR_USD_MES:.0f} por mes para a carteira inteira, e a comissao e de {COMISSAO:.0%} sobre a fatura paga em metade das cidades (5% da receita).\n")
    print("## Resultado por cenario\n")
    for f in FATIAS:
        c = cenario(f)
        a1, a2 = c["ano1"], c["ano2"]
        print(f"### Fatia de {f:.0%} das 853 cidades ({a1['n']:.1f} cidades ao fim do ano 1)\n".replace(".", ",", 1) if False else f"### Fatia de {int(round(100*f))}% das 853 cidades ({a1['n']:.1f} cidades ao fim do ano 1)\n")
        print(f"- Ano 1 (entrada linear, {MESES_ATIVOS_ANO1:.0f} meses ativos em media, com os setups): receita bruta de {brl(a1['receita'])}, sendo {brl(a1['rec_setup'])} de setups e {brl(a1['rec_mensal'])} de mensalidades. Custos: modelo {brl(a1['modelo'])}, WhatsApp {brl(a1['whatsapp'])}, servidor {brl(a1['servidor'])}, comissao {brl(a1['comissao'])}. Imposto no Anexo III: {brl(a1['imposto_III'])} (aliquota efetiva {pct(a1['aliq_III'])}). No Anexo V: {brl(a1['imposto_V'])} ({pct(a1['aliq_V'])}). Lucro antes do trabalho dele: {brl(a1['lucro_III'])} no Anexo III, ou {brl(a1['lucro_V'])} no Anexo V, no ano.")
        print(f"- Ano 2 (carteira cheia, so recorrente): receita bruta de {brl(a2['receita'])}. Custos: modelo {brl(a2['modelo'])}, WhatsApp {brl(a2['whatsapp'])}, servidor {brl(a2['servidor'])}, comissao {brl(a2['comissao'])}. Imposto no Anexo III: {brl(a2['imposto_III'])} ({pct(a2['aliq_III'])}). No Anexo V: {brl(a2['imposto_V'])} ({pct(a2['aliq_V'])}). Lucro antes do trabalho dele: {brl(a2['lucro_III'])} no Anexo III, ou {brl(a2['lucro_V'])} no Anexo V, no ano, o que da {brl(a2['lucro_III'] / 12 if a2['lucro_III'] is not None else None)} por mes no Anexo III.")
        liq3 = a2["lucro_III"] / a2["n"] / 12 if a2["lucro_III"] is not None else None
        liq5 = a2["lucro_V"] / a2["n"] / 12 if a2["lucro_V"] is not None else None
        print(f"- Em uma frase: no ano 2 cada cidade fechada deixa {brl(liq3)} liquidos por mes no Anexo III ({brl(liq5)} no Anexo V), de uma mensalidade media de {brl(mensal)}.\n")
    print("## Tabela (R$ por ano, arredondado)\n")
    print("| Fatia | Cidades | Ano | Receita bruta | Setups | Mensalidades | Modelo | WhatsApp | Servidor | Comissao | Imposto III | Lucro III | Imposto V | Lucro V | Liquido por cidade por mes (III) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for f in FATIAS:
        c = cenario(f)
        for ano, rot in (("ano1", "1"), ("ano2", "2")):
            r = c[ano]
            liq = r["lucro_III"] / r["n"] / (MESES_ATIVOS_ANO1 if ano == "ano1" else 12) if r["lucro_III"] is not None else None
            print(f"| {int(round(100*f))}% | {r['n']:.1f} | {rot} | {brl(r['receita'])} | {brl(r['rec_setup'])} | {brl(r['rec_mensal'])} | {brl(r['modelo'])} | {brl(r['whatsapp'])} | {brl(r['servidor'])} | {brl(r['comissao'])} | {brl(r['imposto_III'])} | {brl(r['lucro_III'])} | {brl(r['imposto_V'])} | {brl(r['lucro_V'])} | {brl(liq)} |")
    print("\n## Simples Nacional, Anexo III e Anexo V lado a lado (LC 123, redacao da LC 155/2016)\n")
    print("| Faixa | Receita bruta em 12 meses | Anexo III, aliquota nominal | Anexo III, parcela a deduzir | Anexo V, aliquota nominal | Anexo V, parcela a deduzir |")
    print("|---|---|---|---|---|---|")
    piso = 0
    for i, ((t3, a3, d3), (t5, a5, d5)) in enumerate(zip(ANEXO_III, ANEXO_V), 1):
        print(f"| {i} | de {brl(piso + 0.01 if piso else 0)} a {brl(t3)} | {a3:.2%} | {brl(d3)} | {a5:.2%} | {brl(d5)} |".replace("%", "%").replace(".", ",", 0))
        piso = t3
    print("\nAliquota efetiva = (receita de 12 meses x aliquota nominal - parcela a deduzir) / receita de 12 meses. O Anexo III vale quando a folha de salarios (com o pro-labore) dos ultimos 12 meses e 28% ou mais da receita bruta dos ultimos 12 meses (fator R, art. 18, par. 5o-J e 5o-M da LC 123). Abaixo de 28%, o servico de licenciamento ou de desenvolvimento de software cai no Anexo V.")


FRASES = [("comissao e de ", "comissao é de "), ("12 meses e 28%", "12 meses é 28%"), ("o que da ", "o que dá "),
          ("1.001a", "1.001ª"), ("par. 5o-J e 5o-M", "§ 5º-J e § 5º-M")]
PALAVRAS = {"media": "média", "mes": "mês", "so": "só", "saida": "saída", "dolar": "dólar", "servico": "serviço",
            "numero": "número", "comissao": "comissão", "Comissao": "Comissão", "liquidos": "líquidos",
            "Liquido": "Líquido", "cenario": "cenário", "aliquota": "alíquota", "Aliquota": "Alíquota",
            "redacao": "redação", "salarios": "salários", "pro-labore": "pró-labore", "ultimos": "últimos"}


def acentua(texto):
    """Poe acento e virgula decimal no texto impresso. O codigo fica em ASCII e o leitor recebe portugues."""
    for a, b in FRASES:
        texto = texto.replace(a, b)
    for a, b in PALAVRAS.items():
        texto = re.sub(r"\b" + re.escape(a) + r"\b", b, texto)
    texto = texto.replace("Haiku 5.5", "Haiku 5@5").replace("Sonnet 5.5", "Sonnet 5@5")
    texto = re.sub(r"(?<=\d)\.(\d{1,2}|\d{4,5})(?!\d)", r",\1", texto)
    return texto.replace("5@5", "5.5")


def main():
    if "--csv" in sys.argv:
        _main()
        return
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        _main()
    sys.stdout.write(acentua(buf.getvalue()))


if __name__ == "__main__":
    main()
