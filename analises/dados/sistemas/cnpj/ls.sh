#!/bin/zsh
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
curl -sS -A "$UA" -L --max-time 60 -X PROPFIND -u "gn672Ad4CF8N6TK:" -H "Depth: 1" "https://arquivos.receitafederal.gov.br/public.php/webdav/$1" | python3 -I -c "
import sys,re
t=sys.stdin.read()
for r in re.findall(r'<d:response>(.*?)</d:response>',t,re.S):
    h=re.search(r'<d:href>(.*?)</d:href>',r).group(1)
    m=re.search(r'getlastmodified>(.*?)<',r); s=re.search(r'getcontentlength>(.*?)<',r)
    print(h, m.group(1) if m else '', s.group(1) if s else '')
"
