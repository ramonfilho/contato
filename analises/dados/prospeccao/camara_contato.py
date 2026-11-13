"""Baixa paginas de vereador e diz se ha e-mail ou telefone que nao esta na pagina inicial.
Uso: python3 -I camara_contato.py <pasta_das_paginas> <slug> <url> [<url> ...]
Imprime so contagens e valores mascarados. Nao salva lista de contato fora da pasta."""
import html, re, subprocess, sys
from pathlib import Path

P = Path(sys.argv[1]); slug = sys.argv[2]; urls = sys.argv[3:]
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15"
EM = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
TEL = re.compile(r"\(?\b(\d{2})\)?[\s.-]*(9?\d{4})[\s.-]?(\d{4})\b")

def cf(h):
    k = int(h[:2], 16)
    return "".join(chr(int(h[i:i + 2], 16) ^ k) for i in range(2, len(h), 2))

def texto(t):
    for h in re.findall(r"data-cfemail=[\"']([0-9a-fA-F]+)[\"']", t) + re.findall(r"email-protection#([0-9a-fA-F]+)", t):
        try:
            t += " " + cf(h) + " "
        except ValueError:
            pass
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", t)
    mails = set(EM.findall(html.unescape(t)))  # inclui mailto
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    return re.sub(r"\s+", " ", t), mails

def contatos(t):
    s, mails = texto(t)
    mails |= set(EM.findall(s))
    mails = {m.lower() for m in mails if not m.lower().endswith((".png", ".jpg", ".svg", ".webp", ".gif"))}
    tels = {"".join(m) for m in TEL.findall(s) if m[0] not in ("00",)}
    return s, mails, tels

def mask_mail(m):
    loc, dom = m.split("@", 1)
    return f"{loc[:2]}***@{dom}"

def mask_tel(t):
    return f"({t[:2]}) {t[2:4]}**-****"

home = P / f"{slug}_home.html"
_, hm, ht = contatos(home.read_text(encoding="utf-8", errors="replace")) if home.exists() else ("", set(), set())
print(f"home {slug}: {len(hm)} e-mails, {len(ht)} telefones ->", sorted(mask_mail(m) for m in hm)[:6], sorted(mask_tel(t) for t in ht)[:6])
for i, url in enumerate(urls, 1):
    out = P / f"{slug}_p{i}.html"
    r = subprocess.run(["curl", "-s", "-L", "-A", UA, "--compressed", "--connect-timeout", "6", "--max-time", "18",
                        "-o", str(out), "-w", "%{http_code}", url], capture_output=True, text=True)
    if not out.exists():
        print(f"p{i} {r.stdout} sem arquivo {url}"); continue
    s, m, t = contatos(out.read_text(encoding="utf-8", errors="replace"))
    nm, nt = m - hm, t - ht
    rot = sorted({m.group(0) for m in re.finditer(r"(?i)\b(e-?mail|telefone|fone|celular|whatsapp|gabinete|ramal)\s*:", s)})
    print(f"p{i} {r.stdout} {len(s)} chars | e-mails novos {len(nm)} {sorted(mask_mail(x) for x in nm)[:5]} | telefones novos {len(nt)} {sorted(mask_tel(x) for x in nt)[:5]} | rotulos {rot} | {url}")
