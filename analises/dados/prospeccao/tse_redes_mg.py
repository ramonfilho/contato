"""Conta quantos candidatos de Minas em 2024 declararam rede social ao TSE (20/10/2026).

Entrada: a pasta onde estao consulta_cand_2024.zip e rede_social_candidato_2024.zip, baixados de
https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/ (o script le os CSV de MG direto do zip,
sem extrair). Saida, na pasta deste script: so contagem agregada, nenhum nome e nenhum link.
  tse_redes_mg_contagem_<data>.csv   recorte, categoria, candidatos do recorte, candidatos com a categoria, %
  tse_redes_mg_municipios_<data>.csv um municipio por linha, so com contagens
  tse_redes_mg_<data>.json           metadados dos arquivos e os numeros de cabeca
Rodar com: python3 -I tse_redes_mg.py <pasta_do_download>
Nenhum perfil de rede social e acessado: a classificacao sai so do texto do link no arquivo do TSE.
"""
import csv, hashlib, io, json, os, re, sys, unicodedata, zipfile, collections, datetime
from urllib.parse import urlparse, parse_qs, unquote

PASTA = sys.argv[1]
AQUI = os.path.dirname(os.path.abspath(__file__))
HOJE = datetime.date.today().isoformat()
ZIP_CAND = os.path.join(PASTA, 'consulta_cand_2024.zip')
ZIP_REDE = os.path.join(PASTA, 'rede_social_candidato_2024.zip')

# 7 comissoes provisorias municipais da DC vigentes em MG no SGIP em 17/10/2026 (item 13 da pesquisa)
DC_ORGAO = {'UBERLANDIA', 'GOVERNADOR VALADARES', 'BETIM', 'LAVRAS', 'VARGINHA', 'PADRE PARAISO', 'ANDRADAS'}

def sem_acento(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn').upper().strip()

def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def le_csv(zpath, nome):
    z = zipfile.ZipFile(zpath)
    info = z.getinfo(nome)
    with z.open(nome) as f:
        for d in csv.DictReader(io.TextIOWrapper(f, encoding='latin1', newline=''), delimiter=';'):
            yield d
    z.close()

KW = [
    ('whatsapp', ['wa.me', 'whatsapp', 'whastsapp', 'whatsap', 'w.app', 'wa.link']),
    ('instagram', ['instag', 'instragr', 'instrag', 'instrgr', 'intagr', 'inatagr', 'isntagr', 'istagr', 'instgr', 'ig.me', 'instagr.am']),
    ('facebook', ['faceb', 'facbo', 'facdb', 'dacebook', 'fecebook', 'fb.com', 'fb.me', 'fb.watch']),
    ('tiktok', ['tiktok', 'tictok', 'tictoc', 'titok', 'tik tok', 'tiktoc', 'ktok.com']),
    ('youtube', ['youtube', 'youtu.be', 'yotube', 'youtub']),
    ('x_twitter', ['twitter', 'twiter', 'twiiter']),
    ('threads', ['threads.net', 'threads.com', 'threands']),
    ('linkedin', ['linkedin', 'lnkd.in']),
    ('kwai', ['kwai']),
    ('telegram', ['telegram', 'telegran']),
    ('outra_rede', ['flickr', 'spotify', 'gettr', 'snapchat', 'bsky.app', 'pinterest', 'pin.it', 'soundcloud', 'twitch', 'discord', 'tumblr', 'vimeo', 'twibbonize']),
    ('agregador_links', ['linktr', 'linkr.bio', 'link.ee', 'linklist', 'taplink', 'beacons.ai', 'bio.link', 'lnk.bio', 'linkbio']),
]
PARTIDO = re.compile(r'(^|\.)(avante70|avate70|novo|partidonovo|pstu|pt|psd|psdb|mdb|psol50|pdt|psb40|pcdob|republicanos10|uniaobrasil|progressistas|pl22|podemos|solidariedade|cidadania23|pv|redesustentabilidade|agir36|democraciacrista|dc27|mobiliza|prd|pco|pcb|unidadepopular|prtb)\.(org|net|com)\.br$')
EMAIL = re.compile(r'[\w.+-]+@[\w-]+(\.[\w-]+)+')
TLD = {'com', 'net', 'org', 'info', 'site', 'online', 'app', 'art', 'blog', 'live', 'store', 'shop', 'link', 'bio', 'page', 'digital', 'tech', 'social', 'club', 'xyz', 'top', 'website', 'space', 'pro', 'vip', 'ong', 'adv', 'eco', 'edu', 'mobi', 'biz', 'adm', 'land'}
ARQUIVO = {'drive.google.com', 'docs.google.com', 'maps.app.goo.gl', 'we.tl', 'canva.com', 'meta.com'}

def host_de(v):
    i = v.find('http')
    s = v[i:] if i >= 0 else 'http://' + v.lstrip("*'¿ -")
    s = s.split()[0] if s.split() else s
    try:
        h = (urlparse(s).hostname or '').lower()
    except Exception:
        h = ''
    return re.sub(r'^(www\d?|ww|m|mobile|web|pt-br|pt|br|l|mbasic)\.', '', h).rstrip('.'), s

def classifica(url):
    v = url.strip().lower()
    if not v:
        return 'sem_endereco_reconhecivel'
    h, s = host_de(v)
    if 'safelinks.protection.outlook.com' in h:
        q = parse_qs(urlparse(s).query).get('url')
        if q:
            return classifica(unquote(q[0]))
    if EMAIL.fullmatch(v) or h in ('gmail.com', 'hotmail.com', 'yahoo.com.br', 'outlook.com'):
        return 'email_no_campo'
    if h in ('m.me', 'fb'):
        return 'facebook'
    if h in ('threads', 'threads.net', 'threads.com'):
        return 'threads'
    if h == 't.me':
        return 'telegram'
    if h in ('x.com', 'twitter.com') or h.endswith('.x.com'):
        return 'x_twitter'
    for cat, kws in KW:
        if any(k in v for k in kws):
            return cat
    if PARTIDO.search(h):
        return 'site_partido'
    if re.search(r'\.(gov|leg|jus|mp|def)\.br$', h):
        return 'site_publico'
    if h in ARQUIVO:
        return 'arquivo_ou_mapa'
    if re.fullmatch(r'([a-z0-9-]+\.)+[a-z]{2,}', h or '') and (h.rsplit('.', 1)[-1] in TLD or len(h.rsplit('.', 1)[-1]) == 2):
        return 'site_proprio'
    return 'sem_endereco_reconhecivel'

CATS = ['pelo_menos_um_link', 'instagram', 'facebook', 'tiktok', 'youtube', 'x_twitter', 'site_proprio',
        'whatsapp', 'threads', 'linkedin', 'kwai', 'telegram', 'outra_rede', 'agregador_links', 'site_partido',
        'site_publico', 'arquivo_ou_mapa', 'email_no_campo', 'sem_endereco_reconhecivel', 'nenhum_link']
ELEITO = {'ELEITO', 'ELEITO POR QP', 'ELEITO POR MÉDIA'}

# 1. candidaturas de MG: uma linha por SQ_CANDIDATO, com a situacao do ultimo turno
final = {}; linhas = 0; cpf = collections.Counter(); email = collections.Counter(); geracao = None
for d in le_csv(ZIP_CAND, 'consulta_cand_2024_MG.csv'):
    linhas += 1
    geracao = geracao or (d['DT_GERACAO'], d['HH_GERACAO'])
    v = d['NR_CPF_CANDIDATO']; cpf['-4' if v == '-4' else ('outro' if not v.isdigit() else 'numero')] += 1
    e = d['DS_EMAIL']; email['NÃO DIVULGÁVEL' if e == 'NÃO DIVULGÁVEL' else ('tem_arroba' if '@' in e else 'outro')] += 1
    k = d['SQ_CANDIDATO']
    if k not in final or int(d['NR_TURNO']) > int(final[k]['turno']):
        final[k] = {'ue': d['SG_UE'], 'nm_ue': d['NM_UE'], 'cargo': d['CD_CARGO'], 'sit': d['DS_SIT_TOT_TURNO'],
                    'turno': d['NR_TURNO'], 'partido': d['SG_PARTIDO'], 'tipo': d['CD_TIPO_ELEICAO']}

# 2. redes de MG: categorias por SQ_CANDIDATO
cat_sq = collections.defaultdict(set); links = 0; links_cat = collections.Counter(); sq_rede = set(); geracao_rede = None
for d in le_csv(ZIP_REDE, 'rede_social_candidato_2024_MG.csv'):
    links += 1
    geracao_rede = geracao_rede or (d['DT_GERACAO'], d['HH_GERACAO'])
    c = classifica(d['DS_URL'])
    links_cat[c] += 1
    cat_sq[d['SQ_CANDIDATO']].add(c)
    sq_rede.add(d['SQ_CANDIDATO'])
fora = sq_rede.difference(final)

def recorte(nome, pred):
    sqs = [k for k, v in final.items() if pred(v)]
    n = len(sqs); out = []
    for c in CATS:
        if c == 'pelo_menos_um_link':
            m = sum(1 for k in sqs if k in cat_sq)
        elif c == 'nenhum_link':
            m = sum(1 for k in sqs if k not in cat_sq)
        else:
            m = sum(1 for k in sqs if c in cat_sq.get(k, ()))
        out.append({'recorte': nome, 'categoria': c, 'candidatos_no_recorte': n, 'candidatos_com_categoria': m,
                    'pct': round(100 * m / n, 1) if n else ''})
    return out

def eleito(v):
    return v['sit'] in ELEITO

R = []
R += recorte('todos_os_candidatos_mg', lambda v: True)
R += recorte('foram_a_urna', lambda v: v['sit'] != '#NULO')
R += recorte('eleitos_prefeito_vice_vereador', eleito)
R += recorte('prefeitos_eleitos', lambda v: eleito(v) and v['cargo'] == '11')
R += recorte('vices_eleitos', lambda v: eleito(v) and v['cargo'] == '12')
R += recorte('vereadores_eleitos', lambda v: eleito(v) and v['cargo'] == '13')
R += recorte('nao_eleitos_e_suplentes', lambda v: v['sit'] not in ELEITO and v['sit'] != '#NULO')
R += recorte('candidatos_nos_846_sem_orgao_dc', lambda v: sem_acento(v['nm_ue']) not in DC_ORGAO)
R += recorte('candidatos_da_dc_mg', lambda v: v['partido'] == 'DC')

with open(os.path.join(AQUI, 'tse_redes_mg_contagem_%s.csv' % HOJE), 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=list(R[0].keys())); w.writeheader(); w.writerows(R)

# 3. municipio por municipio (so contagem)
mun = {}
for k, v in final.items():
    m = mun.setdefault(v['ue'], {'sg_ue': v['ue'], 'nm_ue': v['nm_ue'], 'tem_orgao_dc_17out': int(sem_acento(v['nm_ue']) in DC_ORGAO),
                                 'candidatos': 0, 'candidatos_com_link': 0, 'eleitos': 0, 'eleitos_com_link': 0,
                                 'prefeito_eleito_com_link': 0, 'nao_eleitos_com_link': 0})
    m['candidatos'] += 1
    tem = k in cat_sq
    m['candidatos_com_link'] += tem
    if eleito(v):
        m['eleitos'] += 1; m['eleitos_com_link'] += tem
        if v['cargo'] == '11':
            m['prefeito_eleito_com_link'] = int(tem)
    elif v['sit'] != '#NULO':
        m['nao_eleitos_com_link'] += tem
M = sorted(mun.values(), key=lambda x: x['nm_ue'])
with open(os.path.join(AQUI, 'tse_redes_mg_municipios_%s.csv' % HOJE), 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=list(M[0].keys())); w.writeheader(); w.writerows(M)

def faixa(lista, campo):
    c = collections.Counter()
    for m in lista:
        x = m[campo]
        c['0' if x == 0 else '1 a 2' if x <= 2 else '3 a 4' if x <= 4 else '5 ou mais'] += 1
    return dict(c)
sem_dc = [m for m in M if not m['tem_orgao_dc_17out']]
meta = {
    'medido_em': datetime.datetime.now().strftime('%d/%m/%Y %H:%M'),
    'arquivos': {os.path.basename(p): {'bytes': os.path.getsize(p), 'sha256': sha256(p)} for p in (ZIP_CAND, ZIP_REDE)},
    'geracao_consulta_cand_mg': geracao, 'geracao_rede_social_mg': geracao_rede,
    'linhas_consulta_cand_mg': linhas, 'candidatos_unicos_mg': len(final), 'municipios': len(mun),
    'cpf': dict(cpf), 'email': dict(email),
    'links_rede_mg': links, 'candidatos_com_link_no_arquivo_de_redes': len(sq_rede),
    'candidatos_com_link_sem_linha_na_consulta_cand': len(fora),
    'links_por_categoria': dict(links_cat.most_common()),
    'municipios_853_por_faixa_de_nao_eleitos_com_link': faixa([m for m in M], 'nao_eleitos_com_link'),
    'municipios_846_sem_orgao_dc_por_faixa_de_nao_eleitos_com_link': faixa(sem_dc, 'nao_eleitos_com_link'),
    'municipios_846_sem_orgao_dc_por_faixa_de_candidatos_com_link': faixa(sem_dc, 'candidatos_com_link'),
    'municipios_com_orgao_dc_casados': [m['nm_ue'] for m in M if m['tem_orgao_dc_17out']],
    'municipios_sem_prefeito_eleito': [m['nm_ue'] for m in M if not any(eleito(v) and v['cargo'] == '11' and v['ue'] == m['sg_ue'] for v in final.values())],
    'prefeitos_eleitos_por_tipo_de_eleicao': dict(collections.Counter(v['tipo'] for v in final.values() if eleito(v) and v['cargo'] == '11')),
}
with open(os.path.join(AQUI, 'tse_redes_mg_%s.json' % HOJE), 'w', encoding='utf-8') as f:
    json.dump(meta, f, ensure_ascii=False, indent=1)
print(json.dumps(meta, ensure_ascii=False, indent=1))
for r in R:
    if r['categoria'] in ('pelo_menos_um_link', 'instagram', 'facebook', 'tiktok', 'youtube', 'x_twitter', 'site_proprio', 'whatsapp', 'nenhum_link'):
        print(r['recorte'], r['categoria'], r['candidatos_com_categoria'], '/', r['candidatos_no_recorte'], r['pct'])
