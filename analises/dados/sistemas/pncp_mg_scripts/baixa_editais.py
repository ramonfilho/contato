import json,os,time,subprocess,urllib.request,urllib.error,zipfile,shutil
D="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_editais/"
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
cand=json.load(open(D+'candidatos.json'))
MAXB=15*1024*1024
def req(url,limit=None):
    for a in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":UA}),timeout=90) as r:
                cl=r.headers.get('Content-Length')
                if limit and cl and int(cl)>limit: return r.status,None,int(cl),r.headers
                b=r.read(); 
                return r.status,b,len(b),r.headers
        except urllib.error.HTTPError as e:
            if e.code==429: time.sleep(5+5*a); continue
            return e.code,None,0,None
        except Exception as e: time.sleep(2)
    return -1,None,0,None
out=[]
n=0
for r in cand:
    if n>=12: break
    rot=f"{r['mun'].replace(' ','_')}_{r['ano']}_{r['seq']}"
    d=D+rot+"/"; os.makedirs(d,exist_ok=True)
    t0=time.time()
    code,b,_,_=req(f"https://pncp.gov.br/api/pncp/v1/orgaos/{r['cnpj']}/compras/{r['ano']}/{r['seq']}/arquivos")
    if code!=200: out.append({'rot':rot,'erro_lista':code}); print(rot,'lista erro',code); continue
    arqs=json.loads(b)
    reg={'rot':rot,'mun':r['mun'],'cnpj':r['cnpj'],'arquivos':[]}
    for a in arqs:
        if not a.get('statusAtivo',True): continue
        code,b2,sz,h=req(a['uri'],MAXB)
        ent={'tipo':a['tipoDocumentoNome'],'titulo':a['titulo'],'http':code,'bytes':sz}
        if b2 is None:
            ent['pulado']= 'acima de 15 MB' if sz>MAXB else 'erro'; reg['arquivos'].append(ent); continue
        p=d+f"doc{a['sequencialDocumento']}.bin"; open(p,'wb').write(b2)
        ent['magic']=b2[:4].hex()
        reg['arquivos'].append(ent)
        time.sleep(0.4)
    # extrai texto
    txt=''
    for f in sorted(os.listdir(d)):
        if not f.endswith('.bin'): continue
        raw=open(d+f,'rb').read()
        if raw[:4]==b'%PDF':
            subprocess.run(['/opt/homebrew/bin/pdftotext','-layout',d+f,d+f+'.txt'],capture_output=True)
        elif raw[:2]==b'PK':
            try:
                z=zipfile.ZipFile(d+f); 
                for i,nm in enumerate(z.namelist()):
                    if nm.lower().endswith('.pdf'):
                        pp=d+f"{f}_z{i}.pdf"; open(pp,'wb').write(z.read(nm))
                        subprocess.run(['/opt/homebrew/bin/pdftotext','-layout',pp,pp+'.txt'],capture_output=True)
            except Exception as e: reg['zip_erro']=str(e)
    reg['tempo_s']=round(time.time()-t0,2)
    reg['txt_files']=[f for f in os.listdir(d) if f.endswith('.txt')]
    out.append(reg); n+=1
    print(rot,reg['tempo_s'],[(x['tipo'],x['bytes'],x.get('pulado')) for x in reg['arquivos']],flush=True)
json.dump(out,open(D+'resumo_download.json','w'),ensure_ascii=False,indent=1)
