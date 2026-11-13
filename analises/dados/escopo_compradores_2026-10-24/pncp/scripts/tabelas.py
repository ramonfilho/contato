#!/usr/bin/env python3
"""Monta as tabelas em markdown a partir de resultado.json e resultado_br_core.json (24/10/2026)."""
import json
R = json.load(open("resultado.json")); B = json.load(open("resultado_br_core.json"))
NOME = {"G1_atendimento_chatbot_whatsapp": "G1 Atendimento por chatbot, assistente virtual ou WhatsApp (3.1, 3.5, 3.6, 3.7)",
        "G2_central_voz_ura": "G2 Central de voz, URA e call center (3.9)", "G3_ouvidoria_esic_satisfacao": "G3 Ouvidoria, e-SIC, pesquisa de satisfacao e Carta de Servicos (3.2)",
        "G4_agendamento_lembrete": "G4 Agendamento, lembrete e confirmacao de consulta (3.4)", "G5_transcricao_ata": "G5 Transcricao de sessao e ata (3.10)",
        "G6_protocolo_processo_digital": "G6 Protocolo eletronico, processo digital e gestao documental (3.11)", "G7_divida_ativa_cobranca": "G7 Divida ativa e cobranca (3.3, 3.12)",
        "G8_ia_generativa_servidor": "G8 IA generativa e assistente do servidor (3.13)", "G9_qualquer_software_com_ia": "G9 Qualquer software com IA no objeto (fora camera, imagem medica, kit escolar e curso)",
        "NUCLEO_G1_a_G8": "Nucleo: qualquer compra de G1 a G8"}


def rs(v):
    if v is None:
        return "-"
    return "R$ " + f"{v:,.0f}".replace(",", ".")


def mod(m):
    tot = sum(m.values()) or 1
    ordem = ["dispensa", "pregao", "adesao", "inexigibilidade", "concorrencia", "outra_ou_sem", "sem_modalidade"]
    return ", ".join(f"{k} {m[k]}" for k in ordem if m.get(k))


out = []
for g in NOME:
    out.append(f"\n### {NOME[g]}\n")
    out.append("| Tipo de comprador | Compradores distintos (CNPJ) | Cidades | Documentos (contratos + contratacoes) | Mediana do contrato | Faixa dos contratos | Mediana da contratacao | Modalidade (documentos) |")
    out.append("|---|---|---|---|---|---|---|---|")
    for tp, v in R["mg"][g].items():
        out.append(f"| {tp} | {v['compradores']} | {v['cidades'] or '-'} | {v['docs']} ({v['contratos']} + {v['contratacoes']}) | {rs(v['contrato_mediana'])} | {rs(v['contrato_min'])} a {rs(v['contrato_max'])} | {rs(v['contratacao_mediana'])} | {mod(v['modalidade'])} |")
out.append("\n### Os 3 maiores exemplos de cada tipo que nao e prefeitura (nucleo G1 a G8, Minas)\n")
for tp, v in R["mg"]["NUCLEO_G1_a_G8"].items():
    if tp == "prefeitura":
        continue
    out.append(f"**{tp}**\n")
    for e in v["top3"]:
        out.append(f"- {e['orgao']} ({e['mun']}), {rs(e['valor'])}, {e['modal']}, {e['data']}: {e['objeto'][:160]}. {e['url']}")
    out.append("")
out.append("\n### Brasil, palavras principais (G1 e G2)\n")
for g in B:
    out.append(f"\n**{NOME[g]}**\n")
    out.append("| Tipo de comprador | Compradores distintos | UFs | Documentos | Contratos | Mediana do contrato | Faixa dos contratos |")
    out.append("|---|---|---|---|---|---|---|")
    for tp, v in B[g].items():
        out.append(f"| {tp} | {v['compradores']} | {v['ufs']} | {v['docs']} | {v['contratos']} | {rs(v['contrato_mediana'])} | {rs(v['contrato_min'])} a {rs(v['contrato_max'])} |")
out.append("\n**Exemplos do Brasil, G1, tipos municipais que nao sao prefeitura**\n")
for tp in ["camara", "saae", "fundo_saude", "rpps", "consorcio", "hospital_municipal", "educacao_municipal", "fundo_assistencia", "secretaria_cnpj_proprio"]:
    v = B["G1_atendimento_chatbot_whatsapp"].get(tp)
    if not v:
        continue
    out.append(f"*{tp}*: " + " | ".join(f"{e['orgao']} ({e['mun']}/{e['uf']}), {rs(e['v'])}, {e['mod']}: {e['objeto'][:110]} {e['url']}" for e in v["top3"]))
    out.append("")
open("tabelas.md", "w").write("\n".join(out))
print(len(out))
