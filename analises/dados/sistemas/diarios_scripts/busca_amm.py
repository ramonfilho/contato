import urllib.request, urllib.parse, re, time, html, sys, json, csv
base='/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/diarios/'
UA='Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36'
def busca(texto='',titulo='',ini='2026-10-01',fim='2026-10-16',pag=1,ordem='recente'):
    q={'busca_avancada[texto]':texto,'busca_avancada[titulo]':titulo,'busca_avancada[entidade]':'','busca_avancada[orgao]':'','busca_avancada[dataInicio]':ini,'busca_avancada[dataFim]':fim,'busca_avancada[ordenacao]':ordem,'busca_avancada[pagina]':str(pag)}
    u='https://www.diariomunicipal.com.br/amm-mg/pesquisar?'+urllib.parse.urlencode(q)
    r=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':UA}),timeout=90)
    return r.read().decode('utf-8','replace')
def parse(h):
    tot=re.search(r'de\s*<strong>([\d\.]+)</strong>\s*mat',h)
    tot=int(tot.group(1).replace('.','')) if tot else None
    cards=[]
    for c in re.findall(r'<li class="materia-card">(.*?)</li>',h,flags=re.S):
        g=lambda rx: html.unescape(re.sub(r'<[^>]+>','',(re.search(rx,c,re.S) or [None,''])[1])).strip()
        cards.append({'titulo':g(r'materia-card__titulo">(.*?)</h2>'),'entidade':g(r'materia-card__entidade">(.*?)</span>'),'orgao':g(r'materia-card__orgao">(.*?)</span>'),'trecho':re.sub(r'\s+',' ',g(r'materia-card__trecho">(.*?)</p>')),'circulacao':g(r'Circulação</dt>\s*<dd>(.*?)</dd>'),'edicao':g(r'Edição</dt>\s*<dd>(.*?)</dd>'),'codigo':g(r'<code>(.*?)</code>')})
    return tot,cards
if __name__=='__main__':
    tests=[('pregao','', '2026-10-01','2026-10-16'),('Secretaria Municipal de Saúde','','2026-10-01','2026-10-16'),('secretário','nomeia','2026-10-01','2026-10-16'),('','nomeia','2026-10-01','2026-10-16'),('','exonera','2026-10-01','2026-10-16'),('','designa','2026-10-01','2026-10-16'),('Transitolândia','','2026-01-01','2026-10-16'),('','portaria','2026-10-01','2026-10-16'),('','decreto','2026-10-01','2026-10-16')]
    allc=[]
    for t,ti,a,b in tests:
        h=busca(t,ti,a,b); tot,c=parse(h)
        print(f'texto={t!r} titulo={ti!r} {a}..{b}: total={tot} cards_pag1={len(c)}')
        for x in c[:2]: print('   ',x['circulacao'],'|',x['entidade'],'|',x['titulo'][:70])
        time.sleep(0.4)
