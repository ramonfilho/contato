#!/usr/bin/env python3
"""Mede no PNCP o prazo entre a publicacao da compra (dispensa ou edital) e a
assinatura do contrato, para os contratos de atendimento ja listados em
precos_atendimento_pncp_2026-10-20.csv, e o prazo entre a publicacao e o inicio
da ata para as atas de precos_atendimento_pncp_atas_2026-10-20.csv.

Tambem baixa os arquivos (edital, termo de referencia) de uma amostra de compras
e procura o prazo de implantacao no texto.

Uso: python3 -I prazos_pncp.py <pasta_download_vazia> <csv_saida> <txt_implantacao>
Escrito em 21/10/2026. Os downloads vao para a pasta passada no argumento 1.
"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import date

RAW = sys.argv[1]
CSV_OUT = sys.argv[2]
TXT_OUT = sys.argv[3]
AQUI = os.path.dirname(os.path.abspath(__file__))
CSV_CONTRATOS = os.path.join(AQUI, "precos_atendimento_pncp_2026-10-20.csv")
CSV_ATAS = os.path.join(AQUI, "precos_atendimento_pncp_atas_2026-10-20.csv")
API = "https://pncp.gov.br/api/pncp/v1"
os.makedirs(RAW, exist_ok=True)


def get(url, dest, binario=False):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return open(dest, "rb").read() if binario else open(dest, encoding="utf-8").read()
    for tent in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=30) as r:
                dados = r.read()
            if binario:
                open(dest, "wb").write(dados)
                return dados
            txt = dados.decode("utf-8", "replace")
            open(dest, "w", encoding="utf-8").write(txt)
            return txt
        except Exception as e:  # noqa
            erro = str(e)
            if "404" in erro or "410" in erro:
                return None
            time.sleep(1.5 * (tent + 1))
    return None


def jget(url, nome):
    txt = get(url, os.path.join(RAW, nome))
    if not txt:
        return None
    try:
        return json.loads(txt)
    except Exception:
        return None


def parse_ctrl(ctrl):
    # "04628020000162-2-000064/2025" -> (cnpj, tipo, seq, ano)
    m = re.match(r"(\d{14})-(\d)-(\d+)/(\d{4})", ctrl)
    if not m:
        return None
    return m.group(1), m.group(2), int(m.group(3)), int(m.group(4))


def d(s):
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except Exception:
        return None


def dias(a, b):
    if a and b:
        return (b - a).days
    return ""


linhas = []
compras_para_arquivos = []

# 1. Contratos
with open(CSV_CONTRATOS, encoding="utf-8") as f:
    rows = [r for r in csv.DictReader(f)]
rows = [r for r in rows if r.get("valido") == "True"]
print("contratos validos:", len(rows), file=sys.stderr)
for i, r in enumerate(rows):
    p = parse_ctrl(r["numero_controle_pncp"])
    if not p:
        continue
    cnpj, tipo, seq, ano = p
    c = jget(f"{API}/orgaos/{cnpj}/contratos/{ano}/{seq}", f"contrato_{cnpj}_{ano}_{seq}.json")
    if not c:
        continue
    cc = c.get("numeroControlePncpCompra") or ""
    pc = parse_ctrl(cc)
    compra = None
    if pc:
        ccnpj, _, cseq, cano = pc
        compra = jget(f"{API}/orgaos/{ccnpj}/compras/{cano}/{cseq}", f"compra_{ccnpj}_{cano}_{cseq}.json")
    pub = d(compra.get("dataPublicacaoPncp")) if compra else None
    abre = d(compra.get("dataAberturaProposta")) if compra else None
    fecha = d(compra.get("dataEncerramentoProposta")) if compra else None
    ass = d(c.get("dataAssinatura")) or d(r.get("data_assinatura"))
    ini = d(c.get("dataVigenciaInicio")) or d(r.get("inicio_vigencia"))
    pubc = d(c.get("dataPublicacaoPncp"))
    linhas.append({
        "tipo": "contrato",
        "orgao": r["orgao_nome"], "uf": r["uf"], "municipio": r["municipio"],
        "populacao": r["populacao_2025"], "tipo_orgao": r["tipo_orgao"],
        "classe": r["classe_objeto"], "modalidade": compra.get("modalidadeNome") if compra else r["modalidade"],
        "srp": compra.get("srp") if compra else "",
        "valor_anual": r["valor_anual"], "meses": r["meses"],
        "compra_publicada": pub, "propostas_abrem": abre, "propostas_fecham": fecha,
        "contrato_assinado": ass, "vigencia_inicio": ini, "contrato_publicado": pubc,
        "dias_publicacao_ate_assinatura": dias(pub, ass),
        "dias_fim_propostas_ate_assinatura": dias(fecha, ass),
        "dias_assinatura_ate_vigencia": dias(ass, ini),
        "url_contrato": r["url"],
        "url_compra": f"https://pncp.gov.br/app/editais/{pc[0]}/{pc[3]}/{pc[2]}" if pc else "",
    })
    if compra and pc:
        compras_para_arquivos.append((pc, r))
    if i % 25 == 0:
        print("contrato", i, file=sys.stderr)
    time.sleep(0.15)

# 2. Atas
with open(CSV_ATAS, encoding="utf-8") as f:
    atas = [r for r in csv.DictReader(f)]
for r in atas:
    m = re.match(r"(\d{14}-1-\d+/\d{4})-(\d+)", r["numero_controle_pncp"])
    if not m:
        continue
    pc = parse_ctrl(m.group(1))
    ccnpj, _, cseq, cano = pc
    compra = jget(f"{API}/orgaos/{ccnpj}/compras/{cano}/{cseq}", f"compra_{ccnpj}_{cano}_{cseq}.json")
    pub = d(compra.get("dataPublicacaoPncp")) if compra else None
    fecha = d(compra.get("dataEncerramentoProposta")) if compra else None
    ini = d(r["inicio_vigencia"])
    linhas.append({
        "tipo": "ata", "orgao": r["orgao_nome"], "uf": r["uf"], "municipio": r["municipio"],
        "populacao": "", "tipo_orgao": "", "classe": "", "modalidade": r["modalidade"], "srp": True,
        "valor_anual": "", "meses": "",
        "compra_publicada": pub, "propostas_abrem": "", "propostas_fecham": fecha,
        "contrato_assinado": "", "vigencia_inicio": ini, "contrato_publicado": "",
        "dias_publicacao_ate_assinatura": dias(pub, ini),
        "dias_fim_propostas_ate_assinatura": dias(fecha, ini),
        "dias_assinatura_ate_vigencia": "",
        "url_contrato": r["url_ata"],
        "url_compra": f"https://pncp.gov.br/app/editais/{ccnpj}/{cano}/{cseq}",
    })
    time.sleep(0.15)

with open(CSV_OUT, "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
    w.writeheader()
    w.writerows(linhas)
print("linhas gravadas:", len(linhas), file=sys.stderr)

# 3. Arquivos (edital, TR) de uma amostra: todos de MG e mais 30 dispensas de cidade ate 100 mil
amostra = [x for x in compras_para_arquivos if x[1]["uf"] == "MG"]
outros = [x for x in compras_para_arquivos if x[1]["uf"] != "MG" and x[1]["faixa_populacao"] in ("ate_20mil", "20mil_a_100mil")]
amostra += outros[:30]
tem_pdftotext = shutil.which("pdftotext") is not None
padrao = re.compile(r"(implanta\w*|instala\w*|configura\w*|ativa\w*)[^.;\n]{0,220}?(\d{1,3})\s*\(?\w*\)?\s*dias", re.I)
padrao2 = re.compile(r"(\d{1,3})\s*\(?\w*\)?\s*dias[^.;\n]{0,160}?(implanta\w*)", re.I)
saida = []
for (pc, r) in amostra:
    ccnpj, _, cseq, cano = pc
    arqs = jget(f"{API}/orgaos/{ccnpj}/compras/{cano}/{cseq}/arquivos", f"arquivos_{ccnpj}_{cano}_{cseq}.json")
    if not arqs:
        continue
    for a in arqs[:3]:
        url = a.get("url") or a.get("uri")
        if not url:
            continue
        nome = f"doc_{ccnpj}_{cano}_{cseq}_{a.get('sequencialDocumento', 0)}"
        dest = os.path.join(RAW, nome + ".bin")
        dados = get(url, dest, binario=True)
        if not dados or len(dados) > 12_000_000:
            continue
        texto = ""
        if dados[:4] == b"%PDF" and tem_pdftotext:
            try:
                subprocess.run(["pdftotext", "-layout", dest, dest + ".txt"], timeout=60, capture_output=True)
                texto = open(dest + ".txt", encoding="utf-8", errors="replace").read()
            except Exception:
                texto = ""
        elif dados[:4] != b"%PDF":
            texto = dados.decode("utf-8", "replace")
        if not texto:
            continue
        achados = set()
        for m in padrao.finditer(texto):
            achados.add(re.sub(r"\s+", " ", m.group(0))[:320])
        for m in padrao2.finditer(texto):
            achados.add(re.sub(r"\s+", " ", m.group(0))[:320])
        if achados:
            saida.append(f"## {r['orgao_nome']} ({r['municipio']}/{r['uf']}) {r['url']} | {a.get('titulo','')}")
            for s in sorted(achados)[:8]:
                saida.append("- " + s)
            saida.append("")
    time.sleep(0.15)
open(TXT_OUT, "w", encoding="utf-8").write("\n".join(saida))
print("trechos de implantacao gravados:", len(saida), file=sys.stderr)
