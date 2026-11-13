#!/usr/bin/env python3
"""Busca no PNCP (api/search) contratos de MG por termo e guarda so os de esfera estadual (E) ou federal (F).
O filtro esferas= da API devolve corpo vazio (testado em 24/10/2026), entao o filtro e feito aqui pelo campo esfera_id.
Uso: python3 -I pncp_busca_fora.py <saida.json>"""
import json, sys, time, urllib.request, urllib.parse
TERMOS = ["chatbot", "whatsapp", "agendamento", "ouvidoria", "central de atendimento", "transcrição", "assistente virtual",
          "URA", "atendimento automatizado", "lembrete", "inteligência artificial atendimento", "telefonia em nuvem"]
if len(sys.argv) > 2:
    TERMOS = sys.argv[2].split(",")
out, seen = [], set()
for t in TERMOS:
    for pg in range(1, 5):
        u = "https://pncp.gov.br/api/search/?q=%s&tipos_documento=contrato&ufs=MG&ordenacao=-data&pagina=%d&tam_pagina=50" % (urllib.parse.quote(t), pg)
        d = None
        for a in range(3):
            try:
                b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read()
                if b:
                    d = json.loads(b); break
            except Exception:
                pass
            time.sleep(2 + 2 * a)
        if not d or not d.get("items"):
            break
        for it in d["items"]:
            if it.get("esfera_id") in ("E", "F") and it["numero_controle_pncp"] not in seen and (it.get("data_assinatura") or "")[:4] in ("2025", "2026"):
                seen.add(it["numero_controle_pncp"]); it["_termo"] = t
                out.append({k: it.get(k) for k in ["numero_controle_pncp", "orgao_nome", "orgao_cnpj", "unidade_nome", "esfera_id", "municipio_nome", "modalidade_licitacao_nome", "amparo_legal_nome", "valor_global", "data_assinatura", "data_fim_vigencia", "description", "item_url", "fornecedor_nome", "_termo"]})
        time.sleep(0.4)
    print(t, len(out), flush=True)
json.dump({"lido_em": time.strftime("%Y-%m-%d %H:%M"), "fonte": "https://pncp.gov.br/api/search/", "itens": out}, open(sys.argv[1], "w"), ensure_ascii=False)
