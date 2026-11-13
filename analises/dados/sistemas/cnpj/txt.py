import sys,re,html
t=open(sys.argv[1],errors='ignore').read()
t=re.sub(r'(?is)<(script|style).*?</\1>',' ',t); t=re.sub(r'<[^>]+>','\n',t); t=html.unescape(t)
t=re.sub(r'\n\s*\n+','\n',t); open(sys.argv[2],'w').write(t)
