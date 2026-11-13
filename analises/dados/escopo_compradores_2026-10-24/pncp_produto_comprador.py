# Busca no PNCP (API de busca publica) contratos de 2025 e 2026 parecidos com os 13 produtos,
# no Brasil inteiro, para ver QUE TIPO de comprador ja compra cada produto.
# Escrito em 24/10/2026 para 04_produto_por_comprador.md. Rode com: python3 -I pncp_produto_comprador.py
import json, time, urllib.request, urllib.parse, os, sys
D=os.path.dirname(os.path.abspath(__file__))
OUT=os.path.join(D,"pncp_br","contratos_br_2025_2026.jsonl")
UA="Mozilla/5.0"
TERMS=["chatbot","assistente virtual","atendimento virtual","atendimento automatizado","inteligência artificial atendimento",
"whatsapp atendimento","whatsapp api oficial","lembrete consulta","confirmação de consulta","agendamento whatsapp",
"ouvidoria sistema","pesquisa de satisfação","URA atendimento","central telefônica nuvem","transcrição sessões","ata sessão inteligência artificial",
"matrícula online","comunicação escolar aplicativo","agendamento CRAS","cadastro único agendamento","atendimento procon","protocolo eletrônico",
"assistente inteligência artificial servidores","plataforma inteligência artificial generativa"]
PAGES=int(sys.argv[1]) if len(sys.argv)>1 else 6
KEEP=["numero_controle_pncp","orgao_nome","orgao_cnpj","unidade_nome","municipio_nome","uf","esfera_id","poder_id","modalidade_licitacao_nome","amparo_legal_nome","valor_global","data_assinatura","data_inicio_vigencia","data_fim_vigencia","description","item_url","fornecedor_nome","cancelado"]
seen=set()
if os.path.exists(OUT):
    for l in open(OUT): seen.add(json.loads(l)["numero_controle_pncp"])
def get(u):
    for a in range(5):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=60))
        except urllib.error.HTTPError as e:
            time.sleep(5*(a+1) if e.code==429 else 2+2*a)
        except Exception:
            time.sleep(2+2*a)
    return None
n=0
with open(OUT,"a") as f:
    for t in TERMS:
        tot=None
        for pg in range(1,PAGES+1):
            u="https://pncp.gov.br/api/search/?q=%s&tipos_documento=contrato&ordenacao=-data&pagina=%d&tam_pagina=50"%(urllib.parse.quote(t),pg)
            d=get(u)
            if not d or not d.get("items"): break
            tot=d.get("total")
            old=0
            for it in d["items"]:
                if (it.get("data_assinatura") or "")[:4] not in ("2025","2026"): old+=1; continue
                if it.get("numero_controle_pncp") in seen: continue
                seen.add(it["numero_controle_pncp"])
                r={k:it.get(k) for k in KEEP}; r["_termo"]=t
                f.write(json.dumps(r,ensure_ascii=False)+"\n"); n+=1
            if old==len(d["items"]): break
            time.sleep(0.4)
        print(t,"total_api=",tot,"acumulado=",n,flush=True)
