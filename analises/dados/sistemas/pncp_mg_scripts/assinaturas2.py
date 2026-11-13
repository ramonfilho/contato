import re,sys,os,glob
D="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_editais/"
CARGO=re.compile(r"(prefeit[oa]|secret[aá]ri[oa]|ordenador|pregoeir[oa]|agente de contrata|presidente da|autoridade competente|gestor|diretor)",re.I)
NAME=re.compile(r"^[A-ZÁÉÍÓÚÂÊÔÃÕÇ][A-Za-zÀ-ÿ'\.]+(\s+(d[aeo]s?|e|[A-ZÁÉÍÓÚÂÊÔÃÕÇ][A-Za-zÀ-ÿ'\.]*)){1,6}$")
for dd in sys.argv[1:]:
    print("####",dd)
    for f in sorted(glob.glob(D+dd+"/*.txt")):
        L=[x.strip() for x in open(f,errors='ignore').read().split("\n")]
        hits=[]
        for i,s in enumerate(L):
            if 3<len(s)<=90 and CARGO.search(s):
                for j in (i-1,i-2,i-3,i+1,i+2):
                    if 0<=j<len(L) and L[j] and NAME.match(L[j]) and not CARGO.search(L[j]) and len(L[j].split())>=2:
                        hits.append((i,L[j],s)); break
        print("==",os.path.basename(f),"linhas",len(L),"pares nome+cargo:",len(hits))
        seen=set()
        for h in hits:
            if (h[1],h[2]) in seen: continue
            seen.add((h[1],h[2])); print(f"   L{h[0]}: {h[1]}  ==>  {h[2]}")
            if len(seen)>=8: break
