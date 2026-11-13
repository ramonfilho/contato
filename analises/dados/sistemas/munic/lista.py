import re,sys,urllib.request
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
u=sys.argv[1]
t=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=60).read().decode('latin-1')
for m in re.finditer(r'<a href="([^"?]+)">[^<]*</a>\s*</td><td[^>]*>\s*([\d-]+ [\d:]+)?\s*</td><td[^>]*>\s*([^<]*?)\s*</td>',t):
    if m.group(1) not in ('/Perfil_Municipios/','/'): print(m.group(1),m.group(2),m.group(3))
