import sys,re,html
t=open(sys.argv[1],errors='ignore').read()
t=re.sub(r'(?is)<(script|style|noscript)[^>]*>.*?</\1>','',t)
t=re.sub(r'(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>','\n',t)
t=re.sub(r'<[^>]+>','',t)
t=html.unescape(t)
t=re.sub(r'\n\s*\n+','\n',t)
print(t)
