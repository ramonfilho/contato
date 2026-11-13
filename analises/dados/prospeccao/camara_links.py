"""Baixa a página inicial de cada câmara e lista os links que levam aos vereadores.
Uso: python3 -I camara_links.py <pasta_das_paginas>
So faz GET, com tempo maximo curto. Nao abre perfil de rede social."""
import html, re, subprocess, sys
from pathlib import Path
from urllib.parse import urljoin

P = Path(sys.argv[1])
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15"
SITES = [
    ("governadorvaladares", "https://www.governadorvaladares.mg.leg.br/"),
    ("uberaba", "https://portal.camarauberaba.mg.gov.br/"),
    ("pocosdecaldas", "https://www.pocosdecaldas.mg.leg.br/"),
    ("caratinga", "https://www.cmcaratinga.mg.gov.br/"),
    ("manhumirim", "https://www.manhumirim.mg.leg.br/"),
    ("andradas", "https://www.andradas.mg.leg.br/"),
    ("doresdoindaia", "https://www.cmdoresdoindaia.mg.gov.br/"),
    ("santahelenademinas", "https://www.camarasantahelena.mg.gov.br/"),
    ("tapirai", "https://www.camaratapirai.mg.gov.br/"),
    ("umburatiba", "https://www.camaraumburatiba.mg.gov.br/"),
]
alvo = set(sys.argv[2:])
for slug, url in SITES:
    if alvo and slug not in alvo:
        continue
    out = P / f"{slug}_home.html"
    r = subprocess.run(["curl", "-s", "-L", "-A", UA, "--compressed", "--connect-timeout", "6",
                        "--max-time", "18", "-o", str(out), "-w", "%{http_code} %{url_effective}", url],
                       capture_output=True, text=True)
    print(f"== {slug} {r.stdout}")
    if not out.exists():
        continue
    t = out.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"<title[^>]*>(.*?)</title>", t, re.S | re.I)
    print("   title:", re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()[:120] if m else "-")
    vistos = set()
    for a in re.finditer(r"<a\b[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", t, re.S | re.I):
        href, txt = a.group(1), re.sub(r"<[^>]+>", " ", a.group(2))
        txt = re.sub(r"\s+", " ", html.unescape(txt)).strip()
        if re.search(r"vereador|parlamentar|composi|legislador|mesa-diretora|mesa diretora", href + " " + txt, re.I):
            u = urljoin(r.stdout.split(" ", 1)[-1] or url, html.unescape(href))
            if u not in vistos:
                vistos.add(u)
                print("   ", txt[:60], "|", u[:160])
            if len(vistos) >= 14:
                break
