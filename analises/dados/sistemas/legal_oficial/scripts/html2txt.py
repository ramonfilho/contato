import sys, re, html
from html.parser import HTMLParser
class P(HTMLParser):
    def __init__(s):
        super().__init__(); s.out=[]; s.skip=0
    def handle_starttag(s,t,a):
        if t in ('script','style'): s.skip+=1
        if t in ('p','br','div','tr','li','h1','h2','h3','h4'): s.out.append('\n')
    def handle_endtag(s,t):
        if t in ('script','style'): s.skip=max(0,s.skip-1)
        if t in ('p','div','tr','li'): s.out.append('\n')
    def handle_data(s,d):
        if not s.skip: s.out.append(d)
raw=open(sys.argv[1],'rb').read()
for enc in ('utf-8','cp1252','latin-1'):
    try: txt=raw.decode(enc); break
    except: pass
p=P(); p.feed(txt)
t=''.join(p.out)
t=re.sub(r'[ \t\xa0]+',' ',t)
t=re.sub(r'\n\s*\n+','\n',t)
open(sys.argv[2],'w',encoding='utf-8').write(t)
print(len(t.split()), 'palavras')
