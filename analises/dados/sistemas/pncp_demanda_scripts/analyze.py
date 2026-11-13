import sys,os,json,csv,statistics,collections
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from config import *
reg=json.load(open(BASE+'/registros.json'))
enr=json.load(open(BASE+'/enriquecimento_valor.json'))
name2ibge={}
for r in reg:
    if r['ibge']: name2ibge[norm(r['municipio'])]=r['ibge']
for r in reg:
    if not r['ibge']: r['ibge']=name2ibge.get(norm(r['municipio']),'')
sem_ibge=sum(1 for r in reg if not r['ibge'])
print('registros sem ibge apos mapeamento por nome:',sem_ibge)
import re
SIS=re.compile(r'sistema|software|plataforma|licen|aplicativo|digital|canal|portal|site\b|website|satisfacao')
OPTX=re.compile(r'grau|corretiv|oftalm|lente|saude ocular|visao|visual|armacao|armacoes')
MSG=re.compile(r'mensag|atendimento|automatiz|chat|api\b|disparo|comunicacao|omni|plataforma')
SW=re.compile(r'licenc|locacao|saas|software|informatiz|implanta|sistema integrado|assinatura|plataforma')
NOSW=re.compile(r'norma tecnica|iso 9001|abnt|tomografia')
TRN=re.compile(r'kit\W+movel|escolinha|minicidade|mini\W?cidade|transitolandia|estrutura educativa|modulos educ|parque\W+(infantil\W+)?de\W+transito|cartilha|educando para o transito')
TRN2=re.compile(r'educa\w*\W+(?:\w+\W+){0,2}transito')
def nucleo_termo(g,lab,txt):
    if g=='transito': return bool(TRN.search(txt)) or bool(TRN2.search(txt[:110]))
    if g=='oftalmologia': return bool(OPTX.search(txt)) if lab in('oculos','armacoes') else True
    if g=='satisfacao': return bool(SIS.search(txt)) if lab in('ouvidoria','ouvidoria digital') else True
    if g=='atendimento': return bool(MSG.search(txt)) if lab=='whatsapp' else True
    if g=='sistemas': return bool(SW.search(txt)) and not NOSW.search(txt)
def is_nucleo(r):
    txt=norm(r['objeto'])
    return any(nucleo_termo(r['grupo'],lab,txt) for lab in r['termos'].split(' | '))
for r in reg: r['nucleo']=1 if is_nucleo(r) else 0
def app_url(r):
    u=r['item_url'] or ''
    return 'https://pncp.gov.br/app'+u.replace('/compras/','/editais/',1)
for r in reg:
    r['url']=app_url(r)
    if r['tipo']=='edital':
        e=enr.get(r['item_url'],{})
        r['valor']=e.get('estimado') if e.get('estimado') not in(None,0) else None
        r['valor_origem']='valorTotalEstimado (API consulta)' if r['valor'] else ''
    elif r['tipo']=='contrato':
        r['valor']=r['valor_global'] if r['valor_global'] else None
        r['valor_origem']='valor_global do contrato' if r['valor'] else ''
    else: r['valor']=None; r['valor_origem']=''
def stat(v):
    v=sorted(x for x in v if x)
    if not v: return None
    return dict(n=len(v),min=round(v[0],2),mediana=round(statistics.median(v),2),max=round(v[-1],2))
def yr(r): return r['data_publicacao'][:4]
summ={}
for g in GROUPS:
    rs=[r for r in reg if r['grupo']==g]
    with open(f'{BASE}/{g}.csv','w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['grupo','tipo','orgao','municipio','ibge','categoria_orgao','objeto','modalidade','valor','valor_origem','data_publicacao','data_abertura_proposta_ou_inicio_vigencia','data_assinatura','nucleo','termos_encontrados','URL_PNCP','numero_controle'])
        for r in sorted(rs,key=lambda r:(r['tipo'],r['data_publicacao'])):
            w.writerow([r['grupo'],r['tipo'],r['orgao'],r['municipio'],r['ibge'],r['categoria_orgao'],r['objeto'],r['modalidade'],r['valor'] if r['valor'] else '',r['valor_origem'],r['data_publicacao'],r['data_inicio_vigencia'],r['data_assinatura'],r['nucleo'],r['termos'],r['url'],r['numero_controle']])
    S={}
    ed=[r for r in rs if r['tipo']=='edital']
    S['processos_edital_total']=len(ed)
    S['edital_por_ano']=dict(sorted(collections.Counter(yr(r) for r in ed).items()))
    S['contrato_por_ano']=dict(sorted(collections.Counter(yr(r) for r in rs if r['tipo']=='contrato').items()))
    S['ata_por_ano']=dict(sorted(collections.Counter(yr(r) for r in rs if r['tipo']=='ata').items()))
    mun=lambda L,cat=None:{r['ibge'] for r in L if r['ibge'] and (cat is None or r['categoria_orgao']==cat)}
    S['municipios_edital']=len(mun(ed,'municipal'))
    S['municipios_contrato']=len(mun([r for r in rs if r['tipo']=='contrato'],'municipal'))
    S['municipios_ata']=len(mun([r for r in rs if r['tipo']=='ata'],'municipal'))
    S['municipios_qualquer_tipo']=len(mun(rs,'municipal'))
    S['municipios_so_prefeitura_edital']=len({r['ibge'] for r in ed if r['categoria_orgao']=='municipal' and (r['orgao'].upper().startswith('MUNICIPIO') or 'PREFEITURA' in r['orgao'].upper())})
    S['consorcios_distintos_cnpj']=len({r['cnpj'] for r in rs if r['categoria_orgao']=='consorcio'})
    S['processos_edital_de_consorcio']=sum(1 for r in ed if r['categoria_orgao']=='consorcio')
    S['modalidade_edital_top']=collections.Counter(r['modalidade'] for r in ed).most_common(4)
    S['modalidade_contrato_top']=collections.Counter(r['modalidade'] for r in rs if r['tipo']=='contrato').most_common(3)
    S['valor_edital_estimado']=stat([r['valor'] for r in ed]); S['valor_edital_n_com_valor_de_n']=f"{sum(1 for r in ed if r['valor'])}/{len(ed)}"
    S['valor_contrato']=stat([r['valor'] for r in rs if r['tipo']=='contrato'])
    pm=collections.Counter(r['data_publicacao'][5:7] for r in ed); am=collections.Counter(r['data_inicio_vigencia'][5:7] for r in ed if r['data_inicio_vigencia'])
    S['mes_publicacao_edital']={m:pm.get(m,0) for m in ['%02d'%i for i in range(1,13)]}
    S['mes_abertura_edital']={m:am.get(m,0) for m in ['%02d'%i for i in range(1,13)]}
    # recorrencia
    cm=collections.defaultdict(list)
    for r in ed:
        if r['categoria_orgao']=='municipal' and r['ibge']: cm[r['ibge']].append(r)
    S['recorrencia_edital_2ou_mais']=sum(1 for v in cm.values() if len(v)>=2)
    S['recorrencia_edital_3ou_mais']=sum(1 for v in cm.values() if len(v)>=3)
    S['recorrencia_edital_anos_distintos_2ou_mais']=sum(1 for v in cm.values() if len({yr(x) for x in v})>=2)
    S['top_municipios_edital']=[(v[0]['municipio'],len(v)) for v in sorted(cm.values(),key=len,reverse=True)[:8]]
    cc=collections.defaultdict(int)
    for r in rs:
        if r['tipo']=='contrato' and r['categoria_orgao']=='municipal': cc[r['ibge']]+=1
    S['recorrencia_contrato_2ou_mais']=sum(1 for v in cc.values() if v>=2)
    # por termo
    T={}
    for lab in [l for l,_,_ in GROUPS[g]]:
        e=[r for r in ed if lab in r['termos'].split(' | ')]
        c=[r for r in rs if r['tipo']=='contrato' and lab in r['termos'].split(' | ')]
        a=[r for r in rs if r['tipo']=='ata' and lab in r['termos'].split(' | ')]
        T[lab]=dict(edital=len(e),mun_edital=len(mun(e,'municipal')),contrato=len(c),mun_contrato=len(mun(c,'municipal')),ata=len(a),mun_ata=len(mun(a,'municipal')),
                    mun_qualquer=len(mun(e+c+a,'municipal')),edital_por_ano=dict(sorted(collections.Counter(yr(r) for r in e).items())))
    S['por_termo']=T
    N={}
    nr=[r for r in rs if r['nucleo']]; ne=[r for r in nr if r['tipo']=='edital']; nc=[r for r in nr if r['tipo']=='contrato']
    N['edital']=len(ne); N['contrato']=len(nc); N['ata']=sum(1 for r in nr if r['tipo']=='ata')
    N['edital_por_ano']=dict(sorted(collections.Counter(yr(r) for r in ne).items()))
    N['municipios_edital']=len(mun(ne,'municipal')); N['municipios_contrato']=len(mun(nc,'municipal')); N['municipios_qualquer_tipo']=len(mun(nr,'municipal'))
    cn=collections.Counter(r['ibge'] for r in ne if r['categoria_orgao']=='municipal')
    N['recorrencia_edital_2ou_mais']=sum(1 for v in cn.values() if v>=2)
    N['modalidade_edital_top']=collections.Counter(r['modalidade'] for r in ne).most_common(3)
    N['valor_edital_estimado']=stat([r['valor'] for r in ne]); N['valor_edital_n_com_valor_de_n']=f"{sum(1 for r in ne if r['valor'])}/{len(ne)}"
    N['valor_contrato']=stat([r['valor'] for r in nc])
    pm2=collections.Counter(r['data_publicacao'][5:7] for r in ne); am2=collections.Counter(r['data_inicio_vigencia'][5:7] for r in ne if r['data_inicio_vigencia'])
    N['mes_publicacao_edital']=[pm2.get('%02d'%i,0) for i in range(1,13)]; N['mes_abertura_edital']=[am2.get('%02d'%i,0) for i in range(1,13)]
    S['NUCLEO']=N
    summ[g]=S
json.dump(summ,open(BASE+'/resumo.json','w'),ensure_ascii=False,indent=1)
print(json.dumps(summ,ensure_ascii=False,indent=1))
