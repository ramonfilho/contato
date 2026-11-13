#!/usr/bin/env python3
"""Preço anual de chatbot e atendimento digital em órgão municipal, medido no PNCP (20/10/2026).

Uso (roda isolado, sem importar nada da pasta):
  python3 -I precos_atendimento_pncp.py <pasta_bruta> <saida_contratos.csv> <saida_resumo.csv> \
      <saida_atas.csv> [--populacao <pop_ibge.json>] [--offline]

Entrada: a busca pública do PNCP (https://pncp.gov.br/api/search/), contratos e atas, para os
termos de TERMOS, e (opcional) a estimativa de população do IBGE, tabela 6579
(https://servicodados.ibge.gov.br/api/v3/agregados/6579/periodos/2025/variaveis/9324?localidades=N6[all]).
As páginas cruas ficam em <pasta_bruta>, uma pasta nova fora do projeto.

Processamento:
1- fica só o órgão municipal ou o consórcio cujo título ou descrição contém o termo (o "núcleo");
2- sai o cancelado, o valor zero e o repetido (mesmo numero_controle_pncp);
3- o valor anual é valor_global x 12 / meses de vigência (o contrato de 11 a 13 meses fica como está);
4- cada contrato ganha uma classe pelas palavras da descrição do objeto, na ordem de REGRAS: o que não é software
   de atendimento (imóvel, brinde, telemedicina, consultoria) sai como "fora"; telefonia é "voz";
   plataforma de arrecadação e domicílio eletrônico é "relacionamento_tributario"; sistema largo
   (prontuário, gestão documental, gestão escolar, site) é "pacote_amplo"; o resto é atendimento,
   com as subclasses ouvidoria, agendamento e assistente_legislativo.
Saída: um CSV por contrato, um CSV com p25, mediana e p75 do valor anual por grupo (com o n) e um
CSV das atas com o valor homologado da compra e o preço do item de atendimento.
O quartil é o do statistics.quantiles(method="inclusive"), o mesmo da interpolação linear do numpy.
"""
import csv
import json
import os
import re
import statistics
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import date

S = "https://pncp.gov.br/api/search/"
TERMOS = ["chatbot", '"atendimento virtual"', '"assistente virtual"', '"atendimento digital"']
TIPOS = ["contrato", "ata"]
PAUSA = 3.0
TETO_DISPENSA_2026 = 65492.11  # Decreto 12.807/2025, art. 75 II da Lei 14.133/2021

REGRAS = [  # (classe, palavras no objeto sem acento), a primeira que bate decide
    ("fora_imovel", ["imovel", "salas comerciais"]),
    ("fora_bens", ["brindes", "premiacao", "aparelho celular", "certificados digitais",
                   "certificado digital", "equipamentos eletronicos"]),
    ("fora_saude_assistencial", ["telessaude", "telemedicina", "teleatendimento", "pronto atendimento",
                                 "saude mental", "espectro autista", "neurodesenvolvimento", "teleconsulta"]),
    ("fora_servico_profissional", ["consultoria juridica", "consultoria contabil", "assessoria e consultoria contabil",
                                   "consultoria e assessoria na comunicacao", "analise de sistemas, por profissional",
                                   "credenciamento de estabelecimentos bancarios",
                                   "comunicacao institucional, marketing", "link dedicado", "banda larga"]),
    ("fora_ia_interna", ["acessos corporativos"]),
    ("relacionamento_tributario", ["domicilio eletronico", "arrecadacao tributaria", "cobranca extrajudicial",
                                   "gestao tributaria", "bb gov 360", "plataforma gove", "divida ativa",
                                   "enriquecimento cadastral", "enriquecimento de dados", "bases cadastrais",
                                   "centralizacao cadastral"]),
    ("voz", ["telefonia", "voip", "pabx", " ura ", "(ura)", "#0800", "comunicacao unificada",
             "voz sobre ip", "tronco sip"]),
    ("pacote_amplo", ["prontuario", "gestao da saude", " erp", "sistema integrado", "sistemas integrados",
                      "gestao publica", "governanca", "transformacao digital", " ecm", " bpm",
                      "gestao documental", "gestao de documentos", "gestao de processos", "arquivistic",
                      "gestao de rpps", "gestao escolar", "gestao educacional", "plataforma escolar",
                      "website institucional", "fiscalizacao", "contabil", "folha de pagamento",
                      "faturamento de contas", "plataforma integrada de inteligencia artificial",
                      "assessoria tecnica", "nota fiscal"]),
]
ESCOPO = {"atendimento", "ouvidoria", "agendamento"}
ITEM_ATENDIMENTO = ["chatbot", "whatsapp", "atendimento virtual", "assistente virtual",
                    "atendimento digital", "omnichannel", "omnicanal", "chat bot"]


def get(url, tentativas=6):
    ultimo = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (pesquisa)",
                                                       "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read()
        except Exception as e:  # a conexão do PNCP cai de vez em quando
            ultimo = e
            time.sleep(4 + 3 * i)
    raise RuntimeError(f"falhou {url}: {ultimo}")


def sem_acento(s):
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def slug(termo):
    return sem_acento(termo).replace('"', "").replace(" ", "_")


def baixa_busca(pasta, offline):
    paginas = []
    for tipo in TIPOS:
        for termo in TERMOS:
            pagina = 1
            while True:
                caminho = os.path.join(pasta, f"busca_{tipo}_{slug(termo)}_p{pagina}.json")
                if not os.path.exists(caminho):
                    if offline:
                        break
                    url = (f"{S}?q={urllib.parse.quote(termo)}&tipos_documento={tipo}"
                           f"&ordenacao=-data&tam_pagina=50&status=todos&pagina={pagina}")
                    dados = get(url)
                    with open(caminho, "wb") as f:
                        f.write(dados)
                    time.sleep(PAUSA)
                with open(caminho, encoding="utf-8") as f:
                    d = json.load(f)
                total = d.get("total", 0) or 0
                paginas.append((tipo, termo, d))
                print(f"{tipo:8s} {termo:24s} pagina {pagina} total {total}", flush=True)
                if pagina * 50 >= total:
                    break
                pagina += 1
    return paginas


def tipo_orgao(orgao, unidade):
    o = sem_acento(orgao)
    t = sem_acento(f"{orgao} | {unidade}")
    if "consorcio" in o:
        return "consorcio"
    if "camara" in t:
        return "camara"
    if any(k in t for k in ["agua e esgoto", "aguas e esgotos", "saae", "saneamento", "demae",
                            "semae", "dmae", "servico autonomo"]):
        return "agua_esgoto"
    if any(k in t for k in ["previd", "rpps", "instituto de prev", "aposent", "ipsm"]):
        return "previdencia"
    if "hospital" in t:
        return "hospital"
    if "saude" in t:
        return "saude"
    if o.startswith("municipio") or o.startswith("prefeitura") or "prefeitura" in t:
        return "prefeitura"
    return "outro"


def meses_de(inicio, fim):
    try:
        a = date.fromisoformat(inicio[:10])
        b = date.fromisoformat(fim[:10])
    except Exception:
        return None
    dias = (b - a).days
    return round(dias / 30.4375, 2) if dias > 0 else None


def tem(palavra, t):
    if palavra == "#0800":  # o 0800 só conta como número de telefone, nunca dentro de outro número
        return re.search(r"(?<!\d)0800(?!\d)", t) is not None
    return palavra in t


def classe_objeto(texto):
    t = f" {texto} "
    for classe, palavras in REGRAS:
        achou = [k.strip().lstrip("#") for k in palavras if tem(k, t)]
        if achou:
            return classe, "|".join(achou)
    if "documentos legislativos" in t or "elaboracao de documentos" in t or "proposicoes" in t:
        return "assistente_legislativo", ""
    if "ouvidoria" in t or "e-sic" in t or "acesso a informacao" in t:
        return "ouvidoria", ""
    if any(k in t for k in ["agendamento", "regulacao", "marcacao", "lembrete"]):
        return "agendamento", ""
    return "atendimento", ""


def faixa(pop):
    if pop is None:
        return "sem_dado"
    if pop <= 20000:
        return "ate_20mil"
    if pop <= 100000:
        return "20mil_a_100mil"
    return "acima_100mil"


def quartis(v):
    v = sorted(v)
    if not v:
        return None
    if len(v) == 1:
        return v[0], v[0], v[0]
    q = statistics.quantiles(v, n=4, method="inclusive")
    return q[0], q[1], q[2]


def le_populacao(caminho):
    if not caminho:
        return {}
    with open(caminho, encoding="utf-8") as f:
        d = json.load(f)
    pop = {}
    for s in d[0]["resultados"][0]["series"]:
        valor = list(s["serie"].values())[0]
        try:
            pop[str(s["localidade"]["id"])] = int(valor)
        except (TypeError, ValueError):
            pass
    return pop


def main():
    if len(sys.argv) < 5:
        print(__doc__)
        sys.exit(2)
    pasta, saida_c, saida_r, saida_a = sys.argv[1:5]
    offline = "--offline" in sys.argv
    caminho_pop = sys.argv[sys.argv.index("--populacao") + 1] if "--populacao" in sys.argv else None
    pop = le_populacao(caminho_pop)
    os.makedirs(pasta, exist_ok=True)
    paginas = baixa_busca(pasta, offline)

    vistos = {}
    atas = {}
    for tipo, termo, d in paginas:
        nucleo = sem_acento(termo).replace('"', "")
        for i in d.get("items", []):
            texto = sem_acento(f"{i.get('title') or ''} {i.get('description') or ''}")
            if nucleo not in texto:
                continue
            orgao = i.get("orgao_nome") or ""
            municipal = (i.get("esfera_id") == "M" or (i.get("esfera_nome") or "").startswith("Munic")
                         or "consorcio" in sem_acento(orgao))
            if not municipal:
                continue
            chave = i.get("numero_controle_pncp") or i.get("id")
            alvo = atas if tipo == "ata" else vistos
            if chave in alvo:
                alvo[chave]["termos"].add(nucleo)
                continue
            alvo[chave] = {"item": i, "termos": {nucleo}, "texto": texto,
                           "objeto": sem_acento(i.get("description") or "")}

    linhas = []
    for chave, r in vistos.items():
        i = r["item"]
        valor = i.get("valor_global")
        meses = meses_de(i.get("data_inicio_vigencia") or "", i.get("data_fim_vigencia") or "")
        classe, motivo = classe_objeto(r["objeto"])
        anual = None
        if valor and valor > 0 and meses and meses >= 1:
            anual = round(valor * 12 / meses, 2)
        valido = bool(anual) and not i.get("cancelado")
        ibge = str(i.get("codigo_ibge") or "")
        p = pop.get(ibge)
        amparo = i.get("amparo_legal_nome")
        linhas.append({
            "numero_controle_pncp": chave,
            "termos": "|".join(sorted(r["termos"])),
            "orgao_nome": i.get("orgao_nome"),
            "unidade_nome": i.get("unidade_nome"),
            "tipo_orgao": tipo_orgao(i.get("orgao_nome") or "", i.get("unidade_nome") or ""),
            "municipio": i.get("municipio_nome"),
            "uf": i.get("uf"),
            "codigo_ibge": ibge,
            "populacao_2025": p if p is not None else "",
            "faixa_populacao": faixa(p),
            "fornecedor_nome": i.get("fornecedor_nome"),
            "fornecedor_ni": i.get("fornecedor_ni"),
            "modalidade": i.get("modalidade_licitacao_nome"),
            "amparo_legal": "|".join(amparo) if isinstance(amparo, list) else amparo,
            "tipo_contrato": i.get("tipo_contrato_nome"),
            "data_assinatura": i.get("data_assinatura"),
            "inicio_vigencia": i.get("data_inicio_vigencia"),
            "fim_vigencia": i.get("data_fim_vigencia"),
            "meses": meses,
            "valor_global": valor,
            "valor_anual": anual,
            "cancelado": i.get("cancelado"),
            "valido": valido,
            "classe_objeto": classe,
            "palavras_da_classe": motivo,
            "url": "https://pncp.gov.br/app" + (i.get("item_url") or ""),
            "descricao": " ".join((i.get("description") or "").split())[:400],
        })
    linhas.sort(key=lambda x: (x["uf"] or "", x["municipio"] or "", x["data_assinatura"] or ""))
    with open(saida_c, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
        w.writeheader()
        w.writerows(linhas)

    ok = [x for x in linhas if x["valido"]]
    escopo = [x for x in ok if x["classe_objeto"] in ESCOPO]
    doze = lambda xs: [x for x in xs if 11 <= x["meses"] <= 13]
    mg = [x for x in escopo if x["uf"] == "MG"]
    grupos = [
        ("brasil_nucleo_todas_as_classes", ok),
        ("brasil_escopo_atendimento", escopo),
        ("brasil_escopo_atendimento_11a13meses", doze(escopo)),
        ("mg_escopo_atendimento", mg),
        ("mg_escopo_atendimento_11a13meses", doze(mg)),
    ]
    for fx in ["ate_20mil", "20mil_a_100mil", "acima_100mil"]:
        grupos.append((f"brasil_escopo_pop_{fx}", [x for x in escopo if x["faixa_populacao"] == fx]))
        grupos.append((f"brasil_escopo_pop_{fx}_11a13meses", doze([x for x in escopo if x["faixa_populacao"] == fx])))
    for t in ["prefeitura", "camara", "agua_esgoto", "saude", "previdencia", "hospital", "consorcio", "outro"]:
        grupos.append((f"brasil_escopo_orgao_{t}", [x for x in escopo if x["tipo_orgao"] == t]))
    for c in ["atendimento", "ouvidoria", "agendamento", "assistente_legislativo", "relacionamento_tributario",
              "voz", "pacote_amplo"]:
        grupos.append((f"brasil_classe_{c}", [x for x in ok if x["classe_objeto"] == c]))
    fazenda = ["contribuinte", "tribut", "fazenda", "iptu", "arrecada", "financas"]
    grupos.append(("brasil_escopo_fazenda_contribuinte",
                   [x for x in escopo if any(k in sem_acento(x["descricao"] + " " + (x["unidade_nome"] or ""))
                                             for k in fazenda)]))
    for m, rot in [("Dispensa", "dispensa"), ("Pregão", "pregao"), ("Inexigibilidade", "inexigibilidade")]:
        grupos.append((f"brasil_escopo_modalidade_{rot}", [x for x in escopo if (x["modalidade"] or "").startswith(m)]))
    for ano in ["2024", "2025", "2026"]:
        grupos.append((f"brasil_escopo_assinado_{ano}", [x for x in escopo if (x["data_assinatura"] or "").startswith(ano)]))

    resumo = []
    for nome, xs in grupos:
        v = [x["valor_anual"] for x in xs]
        q = quartis(v)
        resumo.append({
            "grupo": nome,
            "n_contratos": len(v),
            "municipios_distintos": len({x["codigo_ibge"] for x in xs}),
            "p25_anual": round(q[0], 2) if q else "",
            "mediana_anual": round(q[1], 2) if q else "",
            "p75_anual": round(q[2], 2) if q else "",
            "mediana_mensal_equivalente": round(q[1] / 12, 2) if q else "",
            "minimo_anual": round(min(v), 2) if v else "",
            "maximo_anual": round(max(v), 2) if v else "",
            "fracao_ate_teto_dispensa_2026": round(sum(1 for a in v if a <= TETO_DISPENSA_2026) / len(v), 3) if v else "",
        })
    with open(saida_r, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(resumo[0].keys()))
        w.writeheader()
        w.writerows(resumo)
    for r in resumo:
        print(r, flush=True)

    # Atas: o valor da compra e o preço do item de atendimento (só órgão municipal ou consórcio)
    linhas_a = []
    for chave, r in atas.items():
        i = r["item"]
        partes = (i.get("item_url") or "").strip("/").split("/")  # atas/cnpj/ano/seq/seqAta
        if len(partes) < 4:
            continue
        cnpj, ano, seq = partes[1], partes[2], partes[3]
        base = {
            "numero_controle_pncp": chave,
            "orgao_nome": i.get("orgao_nome"),
            "uf": i.get("uf"),
            "municipio": i.get("municipio_nome"),
            "inicio_vigencia": i.get("data_inicio_vigencia"),
            "fim_vigencia": i.get("data_fim_vigencia"),
            "cancelado": i.get("cancelado"),
            "url_ata": "https://pncp.gov.br/app" + (i.get("item_url") or ""),
            "descricao": " ".join((i.get("description") or "").split())[:300],
        }
        comp_cam = os.path.join(pasta, f"compra_{cnpj}_{ano}_{seq}.json")
        itens_cam = os.path.join(pasta, f"itens_{cnpj}_{ano}_{seq}.json")
        try:
            if not os.path.exists(comp_cam) and not offline:
                with open(comp_cam, "wb") as f:
                    f.write(get(f"https://pncp.gov.br/api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{seq}"))
                time.sleep(PAUSA)
            if not os.path.exists(itens_cam) and not offline:
                with open(itens_cam, "wb") as f:
                    f.write(get(f"https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens?pagina=1&tamanhoPagina=100"))
                time.sleep(PAUSA)
            with open(comp_cam, encoding="utf-8") as f:
                comp = json.load(f)
            with open(itens_cam, encoding="utf-8") as f:
                itens = json.load(f)
        except Exception as e:
            linhas_a.append({**base, "erro": str(e)[:200]})
            continue
        base["valor_total_estimado_compra"] = comp.get("valorTotalEstimado")
        base["valor_total_homologado_compra"] = comp.get("valorTotalHomologado")
        base["modalidade"] = comp.get("modalidadeNome")
        achou = False
        for it in itens if isinstance(itens, list) else []:
            desc = sem_acento(it.get("descricao") or "")
            if not any(k in desc for k in ITEM_ATENDIMENTO):
                continue
            achou = True
            res_cam = os.path.join(pasta, f"resultado_{cnpj}_{ano}_{seq}_{it.get('numeroItem')}.json")
            homolog = None
            fornecedor = None
            try:
                if not os.path.exists(res_cam) and not offline:
                    with open(res_cam, "wb") as f:
                        f.write(get(f"https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens/{it.get('numeroItem')}/resultados"))
                    time.sleep(PAUSA)
                with open(res_cam, encoding="utf-8") as f:
                    res = json.load(f)
                if isinstance(res, list) and res:
                    homolog = res[0].get("valorUnitarioHomologado")
                    fornecedor = res[0].get("nomeRazaoSocialFornecedor")
            except Exception:
                pass
            linhas_a.append({**base, "item": it.get("numeroItem"),
                             "item_descricao": " ".join((it.get("descricao") or "").split())[:200],
                             "quantidade": it.get("quantidade"),
                             "unidade_medida": it.get("unidadeMedida"),
                             "valor_unitario_estimado": it.get("valorUnitarioEstimado"),
                             "valor_unitario_homologado": homolog,
                             "fornecedor": fornecedor})
        if not achou:
            linhas_a.append({**base, "item": "", "item_descricao": "nenhum item com termo de atendimento"})
    campos = ["numero_controle_pncp", "orgao_nome", "uf", "municipio", "inicio_vigencia", "fim_vigencia",
              "cancelado", "modalidade", "valor_total_estimado_compra", "valor_total_homologado_compra",
              "item", "item_descricao", "quantidade", "unidade_medida", "valor_unitario_estimado",
              "valor_unitario_homologado", "fornecedor", "url_ata", "descricao", "erro"]
    with open(saida_a, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for x in linhas_a:
            w.writerow({k: x.get(k, "") for k in campos})
    print(f"contratos no núcleo municipal: {len(linhas)}, válidos: {len(ok)}, "
          f"escopo atendimento: {len(escopo)}, linhas de ata: {len(linhas_a)}")


if __name__ == "__main__":
    main()
