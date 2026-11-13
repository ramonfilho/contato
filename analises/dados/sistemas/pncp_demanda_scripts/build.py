import sys,os,json,glob,re,collections
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from config import *
RX={(g,slug(l)):re.compile(r) for g,ts in GROUPS.items() for l,q,r in ts}
LAB={(g,slug(l)):l for g,ts in GROUPS.items() for l,q,r in ts}
PROT=re.compile(r'protecao|\bepis?\b|seguranca|solda|natacao|virtual|3d')
OPT=re.compile(r'grau|oftalm|lente|corretiv|optic|visual|visao')
ARM=re.compile(r'lente|oculos|grau|oftalm|optic|visual')
def municipal_kind(it):
    n=norm(it.get('orgao_nome'));e=it.get('esfera_id')
    if e in('F','E'): return None
    if 'consorcio' in n or 'intermunicipal' in n or 'interfederativo' in n or 'cooperacao' in n: return 'consorcio'
    if e=='M': return 'municipal'
    if e=='N' and ('municip' in n or 'prefeit' in n or 'camara' in n): return 'municipal'
    return None
def strict(g,l,txt):
    if not RX[(g,l)].search(txt): return False
    if l=='oculos' and PROT.search(txt) and not OPT.search(txt): return False
    if l=='armacoes' and not ARM.search(txt): return False
    return True
rows={}  # (g,tipo,key)->row
stats=collections.Counter()
for f in sorted(glob.glob(BASE+'/raw/*.json')):
    g,l,t=os.path.basename(f)[:-5].split('__');d=json.load(open(f))
    for it in d['items']:
        txt=norm((it.get('title') or '')+' '+(it.get('description') or ''))
        if not strict(g,l,txt): stats[(g,'fora_objeto')]+=1; continue
        pub=(it.get('data_publicacao_pncp') or '')[:10]
        if not ('2023-01-01'<=pub<='2026-10-17'): stats[(g,'fora_janela')]+=1; continue
        mk=municipal_kind(it)
        if not mk: stats[(g,'nao_municipal')]+=1; continue
        desc=re.sub(r'^\s*(\[[^\]]*\]\s*-?\s*)+','',it.get('description') or '').strip()
        dk=(it['orgao_cnpj'],t,pub,re.sub(r'\W+','',norm(desc))[:80]) if t=='edital' else (it['numero_controle_pncp'],t)
        r=rows.get((g,dk))
        if r:
            r['termos'].add(LAB[(g,l)]); stats[(g,'duplicata_removida')]+=1; continue
        rows[(g,dk)]=dict(grupo=g,tipo=t,termos={LAB[(g,l)]},orgao=it['orgao_nome'],cnpj=it['orgao_cnpj'],municipio=it['municipio_nome'],ibge=it['codigo_ibge'],
          categoria_orgao=mk,objeto=re.sub(r'\s+',' ',it.get('description') or ''),modalidade=it.get('modalidade_licitacao_nome') or '',
          valor_global=it.get('valor_global'),data_publicacao=pub,data_inicio_vigencia=(it.get('data_inicio_vigencia') or '')[:10],
          data_assinatura=it.get('data_assinatura') or '',item_url=it.get('item_url'),numero_controle=it.get('numero_controle_pncp'),
          fornecedor=it.get('fornecedor_nome') or '',plataforma=it.get('usuario_nome') or '')
out=[]
for r in rows.values():
    r['termos']=' | '.join(sorted(r['termos'])); out.append(r)
json.dump(out,open(BASE+'/registros.json','w'),ensure_ascii=False)
c=collections.Counter((r['grupo'],r['tipo']) for r in out)
for k in sorted(c): print(k,c[k])
for k in sorted(stats): print(k,stats[k])
