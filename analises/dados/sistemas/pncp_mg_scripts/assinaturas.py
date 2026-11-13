import re,sys,os,glob
D="/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_editais/"
CARGO=re.compile(r"^\s*(prefeit[oa]|vice-prefeit|secret[aá]ri[oa]|ordenador|pregoeir[oa]|agente de contrata|presidente da|autoridade|gestor|diretor|responsável)",re.I)
d=sys.argv[1]
for f in sorted(glob.glob(D+d+"/*.txt")):
    L=open(f,errors='ignore').read().split("\n")
    print("=== ",os.path.basename(f),len(L),"linhas")
    shown=0
    for i,l in enumerate(L):
        s=l.strip()
        if 3<len(s)<=75 and CARGO.match(s) and not re.search(r"\b(será|deverá|poderá|que|para|dos|das|de cada)\b.*\b(será|deverá|poderá)",s):
            ctx=[x.strip() for x in L[max(0,i-3):i] if x.strip()]
            print(f"L{i}: {' | '.join(ctx[-2:])}  ==> {s}")
            shown+=1
            if shown>=14: break
