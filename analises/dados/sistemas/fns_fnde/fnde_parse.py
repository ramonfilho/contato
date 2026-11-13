import re,html,sys
t=open(sys.argv[1],encoding='latin1').read()
rows=re.findall(r'<tr[^>]*>(.*?)</tr>',t,flags=re.S|re.I)
for r in rows:
    cells=[html.unescape(re.sub(r'\s+',' ',re.sub(r'<[^>]+>',' ',c))).strip() for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>',r,flags=re.S|re.I)]
    cells=[c for c in cells if c]
    if cells: print(' | '.join(cells))
