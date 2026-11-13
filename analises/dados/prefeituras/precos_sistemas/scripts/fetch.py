import subprocess,json,sys,os
D='/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_prefeituras/precos_sistemas/det'
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
B='https://pncp.gov.br/pncp-api/v1/orgaos/'
def get(path,out):
    subprocess.run(['curl','-sL','-A',UA,'--max-time','90','-o',out,B+path])
for p in sys.argv[1:]:
    kind,cnpj,ano,seq=p.split('/')
    p=f'{cnpj}/{kind}/{ano}/{seq}'
    tag=f'{kind}_{cnpj}_{ano}_{seq}'
    get(p,f'{D}/{tag}.json')
    if kind=='contratos':
        get(p+'/arquivos',f'{D}/{tag}_arq.json')
    else:
        get(p+'/itens',f'{D}/{tag}_itens.json'); get(p+'/arquivos',f'{D}/{tag}_arq.json')
    # download files
    try:
        arqs=json.load(open(f'{D}/{tag}_arq.json'))
    except Exception: arqs=[]
    if not isinstance(arqs,list): arqs=[]
    for a in arqs:
        n=a['sequencialDocumento']
        subprocess.run(['curl','-sL','-A',UA,'--max-time','90','-o',f'{D}/{tag}_doc{n}.pdf',B+p+f'/arquivos/{n}'])
    print(tag,len(arqs))
