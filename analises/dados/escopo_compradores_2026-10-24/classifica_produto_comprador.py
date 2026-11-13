# Classifica os contratos do PNCP (busca de 24/10/2026 no Brasil e a de 18/10/2026 em MG) por
# TIPO DE COMPRADOR (pelo nome do orgao, da unidade e pela esfera) e por PRODUTO PARECIDO (pelas palavras do objeto).
# Rode: python3 -I classifica_produto_comprador.py   -> grava matriz_produto_comprador.json e .csv nesta pasta
import json, re, os, statistics, csv, unicodedata
D=os.path.dirname(os.path.abspath(__file__))
BASE="/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/dados/portfolio/q1_contratos_mg.jsonl"
def norm(s):
    s=unicodedata.normalize("NFKD",(s or "")).encode("ascii","ignore").decode().upper()
    return re.sub(r"\s+"," ",s)
rows={}
for p in [os.path.join(D,"pncp_br","contratos_br_2025_2026.jsonl"),BASE]:
    for l in open(p):
        r=json.loads(l)
        if r.get("cancelado"): continue
        rows.setdefault(r["numero_controle_pncp"],r)
# tipo de comprador
def tipo(r):
    o=norm(r.get("orgao_nome")); u=norm(r.get("unidade_nome")); e=r.get("esfera_id"); ou=o+" | "+u
    if re.search(r"CONSELHO (REGIONAL|FEDERAL)",o): return "conselho_profissional"
    if re.search(r"CONSORCIO",o): return "consorcio_saude" if re.search(r"SAUDE|SAMU|URGENCIA|CIS|HOSPITAL",o) else "consorcio_outro"
    if re.search(r"SERVICO (SOCIAL|NACIONAL) D[AEO]|SESC|SENAI|SENAC|SESI|SEBRAE|SENAR|SEST|SENAT",o): return "sistema_s"
    if re.search(r"SANTA CASA|IRMANDADE|APAE|ASSOCIACAO DE PAIS",o): return "filantropica"
    if re.search(r"CAMARA MUNICIPAL|CAMARA DE VEREADORES|PODER LEGISLATIVO MUNICIPAL|CAMARA MUN",o): return "camara"
    if re.search(r"PREVID|INSTITUTO DE PREVIDENCIA|RPPS|IPREV|IPSM|FUNDO PREVIDENCI|IPASE|IPAM",o): return "rpps" if e in (None,"M") else ("estado" if e=="E" else "federal")
    if re.search(r"SAAE|SAMAE|DMAE|SAE |AGUA E ESGOTO|AGUAS E ESGOTO|SANEAMENTO|SEMAE|DAE |DAAE|SAAEB|COPASA|SABESP|CASAN|SANEPAR|CORSAN|EMBASA|COMPESA|CAGECE",o):
        return "saae" if e in (None,"M") else "estatal_saneamento_estadual"
    if e=="F" or re.search(r"MINISTERIO D|UNIVERSIDADE FEDERAL|INSTITUTO FEDERAL|TRIBUNAL REGIONAL|TRIBUNAL SUPERIOR|JUSTICA FEDERAL|EMPRESA BRASILEIRA DE SERVICOS HOSPITALARES|EBSERH|INSS|AGENCIA NACIONAL|COMANDO D",o):
        if re.search(r"HOSPITAL|EBSERH",ou): return "hospital_federal"
        return "federal"
    if e=="E" or re.search(r"ESTADO D[EOA] |GOVERNO DO ESTADO|ASSEMBLEIA LEGISLATIVA|TRIBUNAL DE JUSTICA|TRIBUNAL DE CONTAS|MINISTERIO PUBLICO DO ESTADO|DEFENSORIA PUBLICA|DETRAN|UNIVERSIDADE ESTADUAL|POLICIA",o):
        if re.search(r"DETRAN|TRANSITO",ou): return "estado_transito"
        if re.search(r"HOSPITAL|FHEMIG|SAUDE",ou): return "estado_saude"
        return "estado"
    # municipal daqui para baixo
    if re.search(r"PROCON",ou): return "procon"
    if re.search(r"HOSPITAL",o): return "hospital_municipal"
    if re.search(r"FUNDO MUNICIPAL DE (ASSISTENCIA|DESENVOLVIMENTO SOCIAL)|FUNDO DE ASSISTENCIA SOCIAL|FMAS|ASSISTENCIA SOCIAL",o): return "fundo_assistencia"
    if re.search(r"FUNDO (MUNICIPAL )?DE SAUDE|FUNDO MUNICIPAL DA SAUDE|FMS|SECRETARIA (MUNICIPAL )?DE SAUDE|FUNDACAO .*SAUDE",o): return "fundo_saude"
    if re.search(r"FUNDO (MUNICIPAL )?DE EDUCACAO|FUNDEB|SECRETARIA (MUNICIPAL )?DE EDUCACAO|EDUCACAO",o): return "fundo_educacao"
    if re.search(r"TRANSITO|TRANSPORTE|MOBILIDADE|TRANSCON|EMTU|BHTRANS|SETTRAN",o): return "autarquia_transito"
    if re.search(r"FUNDACAO",o): return "fundacao_municipal"
    if re.search(r"AUTARQUIA|INSTITUTO MUNICIPAL|EMPRESA MUNICIPAL|COMPANHIA MUNICIPAL|SERVICO AUTONOMO",o): return "autarquia_outra"
    if re.search(r"FUNDO",o): return "fundo_outro"
    if re.search(r"SECRETARIA",o): return "secretaria_cnpj"
    if re.search(r"PREFEITURA|MUNICIPIO|MUNICIPAL",o):
        # unidade dentro da prefeitura indica a secretaria que comprou
        if re.search(r"SAUDE",u): return "prefeitura_unid_saude"
        if re.search(r"ASSISTENCIA|DESENVOLVIMENTO SOCIAL|SOCIAL",u): return "prefeitura_unid_assistencia"
        if re.search(r"EDUCACAO",u): return "prefeitura_unid_educacao"
        if re.search(r"FAZENDA|FINAN|TRIBUT",u): return "prefeitura_unid_fazenda"
        if re.search(r"PROCON",u): return "procon"
        return "prefeitura"
    return "outro"
# produto parecido
P=[("lembrete_consulta",r"LEMBRETE|CONFIRMACAO DE CONSULTA|CONFIRMACAO DE AGENDAMENTO|ABSENTEISMO|FALTAS? (EM|NAS) CONSULTA|AGENDAMENTO DE CONSULTA|AGENDAMENTO.*(SAUDE|CONSULTA|EXAME)|(SAUDE|CONSULTA).*AGENDAMENTO"),
   ("ata_legislativa",r"TRANSCRICAO|ATA(S)? D[AE]S? SESS|REDACAO LEGISLATIVA|DOCUMENTOS LEGISLATIVOS"),
   ("assistente_servidor",r"ASSISTENTE .*SERVIDOR|IA GENERATIVA|INTELIGENCIA ARTIFICIAL GENERATIVA|CHATGPT|GEMINI|COPILOT|CLAUDE|LICENCAS? DE (USO DE )?(PLATAFORMA|FERRAMENTA)S? DE INTELIGENCIA|ACESSOS? CORPORATIVOS?"),
   ("central_voz",r"\bURA\b|TELEFONIA|PABX|CALL ?CENTER|CENTRAL TELEFONICA|VOIP|CENTRAL DE ATENDIMENTO TELEF|0800|VOZ"),
   ("ouvidoria",r"OUVIDORIA|E-?SIC|PESQUISA DE SATISFACAO|ACESSO A INFORMACAO"),
   ("contribuinte",r"CONTRIBUINTE|IPTU|DIVIDA ATIVA|TRIBUT|ISS\b|ARRECADACAO"),
   ("matricula_escola",r"MATRICULA|GESTAO ESCOLAR|AGENDA ESCOLAR|COMUNICACAO ESCOLAR|PAIS E RESPONSAVEIS|PAIS OU RESPONSAVEIS|RESPONSAVEIS PELOS ALUNOS|TRANSPORTE ESCOLAR"),
   ("protocolo",r"PROTOCOLO ELETRONICO|PROCESSO (ADMINISTRATIVO )?DIGITAL|GESTAO DOCUMENTAL|TRAMITACAO|ASSINATURA ELETRONICA|PROCESSO ELETRONICO"),
   ("atendimento_chat",r"CHAT ?BOT|CHATBOT|ASSISTENTE VIRTUAL|ATENDIMENTO (VIRTUAL|AUTOMATIZADO|DIGITAL|INTELIGENTE|AO CIDADAO|VIA WHATSAPP)|WHATSAPP|AUTOATENDIMENTO|AGENTE (DE )?(IA|INTELIGENCIA)|INTELIGENCIA ARTIFICIAL|OMNICHANNEL|OMNICANAL"),
]
def prod(r):
    d=norm(r.get("description"))
    out=[k for k,rx in P if re.search(rx,d)]
    # so conta como produto parecido se for software ou servico de atendimento, nao obra nem material
    if not re.search(r"SISTEMA|SOFTWARE|PLATAFORMA|SOLUCAO|LICEN|LOCACAO|SERVICO|APLICATIVO|CHAT|WHATSAPP|INTELIGENCIA|TELEFONIA|URA|ASSISTENTE|ATENDIMENTO",d): return []
    if out and "atendimento_chat" in out and len(out)>1 and out[0]!="atendimento_chat": pass
    return out
M={}; ex={}
for r in rows.values():
    t=tipo(r)
    for p in prod(r):
        M.setdefault(t,{}).setdefault(p,[]).append(r.get("valor_global") or 0)
        ex.setdefault((t,p),[]).append(r)
res={}
for t,dp in M.items():
    for p,v in dp.items():
        vv=[x for x in v if x and x>0]
        es=sorted(ex[(t,p)],key=lambda r:-(r.get("valor_global") or 0))
        mg=sum(1 for r in ex[(t,p)] if (r.get("uf")=="MG") or (r.get("uf") is None))
        disp=sum(1 for r in ex[(t,p)] if "Dispensa" in (r.get("modalidade_licitacao_nome") or ""))
        res[t+"|"+p]={"tipo":t,"produto":p,"n":len(v),"n_mg":mg,"n_dispensa":disp,"mediana":round(statistics.median(vv),2) if vv else None,
            "exemplos":[{"orgao":r.get("orgao_nome"),"unidade":r.get("unidade_nome"),"municipio":r.get("municipio_nome"),"uf":r.get("uf") or "MG","valor":r.get("valor_global"),"modalidade":r.get("modalidade_licitacao_nome"),"data":r.get("data_assinatura"),"objeto":(r.get("description") or "")[:220],"url":"https://pncp.gov.br/app"+(r.get("item_url") or "")} for r in es[:6]]}
json.dump(res,open(os.path.join(D,"matriz_produto_comprador.json"),"w"),ensure_ascii=False,indent=1)
with open(os.path.join(D,"matriz_produto_comprador.csv"),"w",newline="") as f:
    w=csv.writer(f); w.writerow(["tipo","produto","n_contratos","n_mg","n_dispensa","mediana_valor_global"])
    for k in sorted(res): w.writerow([res[k]["tipo"],res[k]["produto"],res[k]["n"],res[k]["n_mg"],res[k]["n_dispensa"],res[k]["mediana"]])
tipos=sorted(M); prods=[k for k,_ in P]
print("contratos unicos:",len(rows))
print("tipo".ljust(30)+"".join(p[:10].rjust(11) for p in prods))
for t in tipos: print(t.ljust(30)+"".join(str(len(M[t].get(p,[]))).rjust(11) for p in prods))
from collections import Counter
print(Counter(tipo(r) for r in rows.values()).most_common())
