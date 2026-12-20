"""Texto por página de cada documento das duas fontes, sem IA: pdftotext no PDF com texto e tesseract local no
escaneado e no de fonte quebrada.

Entrada: o JSONL dos textos do piloto e a pasta do portfólio, que tem modelos_contagem/leitura_modelos.json e
estudos_tecnicos_contagem/. Ao lado do JSONL ficam as pastas arquivos_baixados e arquivos_baixados_completos (os
originais) e os textos_para_a_nuvem_*.jsonl, que dão o tipo do portal e o arquivo de origem de cada documento quando o
JSONL de partida não os traz. O documento cujo original não está nessas pastas fica com o texto do JSONL de partida.
Saída, na pasta de trabalho: docs.json (um registro por documento), txt/<id>.txt (o texto, páginas separadas por
\\f) e ocr/<id>/<página>.txt (a leitura do tesseract, página por página, que a segunda rodada reaproveita).
"""

import hashlib
import json
import os
import re
import subprocess
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

COMUNS = set("de da do a o e que para em no na com por dos das".split())


def _id_do_piloto(r):
    cnpj, seq = r["chave_compra"][:14], r["chave_compra"].split("-")[-1]
    n, a = seq.split("/")
    return f"pncp-{cnpj[:3]}-{int(n)}-{a}-{r['sequencial_documento']}", cnpj


def _paginas(p):
    o = subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True).stdout
    m = re.search(r"Pages:\s+(\d+)", o)
    return int(m.group(1)) if m else None


def _metadados(textos):
    """Tipo do portal e arquivo de origem de cada documento, pelos textos_para_a_nuvem_*.jsonl da mesma pasta."""
    M = {}
    for f in sorted(Path(textos).parent.glob("textos_para_a_nuvem_*.jsonl")):
        for linha in open(f):
            r = json.loads(linha)
            M.setdefault((r["chave_compra"], r["sequencial_documento"]), []).append(r)
    return M


def _original(r, M, pasta):
    """O arquivo original do documento. O texto lido do arquivo completo só vale com o original completo, porque o da
    pasta arquivos_baixados parou no limite de tamanho do download."""
    completo = "arquivo_completo" in r["metodo"]
    nomes = [r["arquivo_de_origem"]] if r.get("arquivo_de_origem") else []
    nomes += [x["arquivo_de_origem"] for x in M.get((r["chave_compra"], r["sequencial_documento"]), [])]
    for nome in nomes:
        arq = pasta / ("arquivos_baixados_completos" if completo else "arquivos_baixados") / nome
        if arq.exists():
            return arq
    return None


def manifesto(textos, portfolio):
    """Lista única dos documentos das duas fontes, com o arquivo original de cada um."""
    M = _metadados(textos)
    docs = []
    for linha in open(textos):
        r = json.loads(linha)
        i, cnpj = _id_do_piloto(r)
        rotulos = [x.get("tipo_nome") for x in M.get((r["chave_compra"], r["sequencial_documento"]), [])]
        arq = _original(r, M, Path(textos).parent)
        docs.append(
            dict(
                id=i,
                fonte="piloto",
                rotulo=r["tipo_nome"] if "tipo_nome" in r else next((x for x in rotulos if x), None),
                metodo=r["metodo"],
                arquivo=str(arq) if arq else None,
                existe=arq is not None,
                orgao=cnpj,
            )
        )
    for r in json.load(open(Path(portfolio) / "modelos_contagem" / "leitura_modelos.json"))["registros"]:
        docs.append(
            dict(
                id="mod-" + re.sub(r"\W+", "_", r["arquivo"].split("/")[-1])[:50],
                fonte="modelos",
                rotulo=r["tipo"],
                metodo=r["texto_vindo_de"],
                arquivo=r["arquivo"],
                existe=None,
                orgao=None,
            )
        )
    for d in docs:
        d["paginas"] = None
        if d["arquivo"] and Path(d["arquivo"]).is_absolute() and Path(d["arquivo"]).exists():
            d["paginas"] = _paginas(Path(d["arquivo"]))
    return docs


def _ocr_da_pagina(t):
    i, p, n, ocr = t
    b = ocr / i / f"{n:04d}"
    subprocess.run(
        ["pdftoppm", "-r", "200", "-gray", "-f", str(n), "-l", str(n), "-singlefile", str(p), str(b)],
        capture_output=True,
    )
    im = b.with_suffix(".pgm")
    subprocess.run(
        ["tesseract", str(im), str(b) + ".parte", "-l", "por"],
        capture_output=True,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
    )
    im.unlink(missing_ok=True)
    q = Path(str(b) + ".parte.txt")
    if q.exists():
        q.rename(b.with_suffix(".txt"))
        return 1
    return 0


def extrai(docs, portfolio, trabalho, revisado, prazo=None, processos=9):
    """Texto de cada documento. Devolve quantas páginas de OCR ficaram para a próxima rodada (0 quando acabou)."""
    portfolio, trabalho = Path(portfolio), Path(trabalho)
    (trabalho / "txt").mkdir(parents=True, exist_ok=True)
    (trabalho / "ocr").mkdir(parents=True, exist_ok=True)
    nf = lambda s: unicodedata.normalize("NFC", s)  # noqa: E731
    todos = {nf(p.name): p for p in (portfolio / "estudos_tecnicos_contagem").rglob("*") if p.is_file()}
    no_zip = revisado["arquivo_dentro_do_zip"]["arquivos"]
    quebrada = set(revisado["fonte_quebrada"]["documentos"])

    def acha(a):
        if a.startswith("/"):
            return Path(a)
        p = portfolio / a
        if p.is_file():
            return p
        if a in no_zip:
            return todos[no_zip[a]]
        return todos[nf(a.rstrip(")").split("/")[-1])]

    feitos, tarefas = {}, []
    for d in docs:
        if d["fonte"] == "piloto" and not d["existe"]:
            d["caminho"], d["sha"], d["extracao"] = None, None, "partida"
            continue
        p = acha(d["arquivo"])
        d["caminho"] = str(p)
        d["sha"] = hashlib.sha256(p.read_bytes()).hexdigest()
        if p.read_bytes()[:4] != b"%PDF":
            d["extracao"] = "docx"
            continue
        if not d["paginas"]:
            d["paginas"] = _paginas(p)
        if re.search(r"ocr|tesseract", d["metodo"].lower()) or d["id"] in quebrada:
            d["extracao"] = "ocr"
            if d["paginas"] < 3 or d["sha"] in feitos:
                d["igual_a"] = feitos.get(d["sha"])
                continue
            feitos[d["sha"]] = d["id"]
            (trabalho / "ocr" / d["id"]).mkdir(exist_ok=True)
            tarefas += [(d["id"], p, n, trabalho / "ocr") for n in range(1, d["paginas"] + 1)]
        else:
            d["extracao"] = "texto"
            f = trabalho / "txt" / f"{d['id']}.txt"
            if not f.exists():
                f.write_text(
                    subprocess.run(
                        ["pdftotext", "-layout", "-enc", "UTF-8", str(p), "-"], capture_output=True, text=True
                    ).stdout
                )
    pend = [t for t in tarefas if not (t[3] / t[0] / f"{t[2]:04d}.txt").exists()]
    fim = time.time() + prazo if prazo else None

    def faz(t):
        if fim and time.time() > fim:
            return 0
        return _ocr_da_pagina(t)

    with ThreadPoolExecutor(processos) as e:
        lidas = sum(e.map(faz, pend))
    print(
        f"leitura: {len(tarefas)} páginas de OCR, {len(tarefas) - len(pend)} já lidas, {lidas} lidas agora", flush=True
    )
    return len(pend) - lidas


def _pgm(arquivo):
    """(largura, altura, bytes) de um PGM binário de 8 bits, como o pdftoppm -gray grava."""
    b = Path(arquivo).read_bytes()
    campos, i = [], 2
    while len(campos) < 3:
        while b[i : i + 1].isspace():
            i += 1
        if b[i : i + 1] == b"#":
            i = b.index(b"\n", i) + 1
            continue
        j = i
        while not b[j : j + 1].isspace():
            j += 1
        campos.append(int(b[i:j]))
        i = j
    w, h, maximo = campos
    if b[:2] != b"P5" or maximo > 255:
        raise ValueError(f"{arquivo} não é PGM binário de 8 bits")
    return w, h, b[i + 1 : i + 1 + w * h]


def gira_pgm(w, h, px, graus):
    """Gira a imagem no sentido anti-horário, como o Image.rotate(graus, expand=True) do Pillow."""
    if graus == 180:
        return w, h, px[::-1]
    if graus == 90:
        return h, w, b"".join(px[w - 1 - r :: w] for r in range(w))
    if graus == 270:
        return h, w, b"".join(px[(h - 1) * w + r :: -w] for r in range(w))
    raise ValueError(graus)


def _nota(t):
    w = t.lower().split()
    return sum(x in COMUNS for x in w) / max(1, len(w))


def gira(docs, trabalho, revisado, processos=9):
    """Relê nas outras três posições cada página dos documentos de paginas_giradas e fica com a melhor leitura. O
    documento sem original na pasta usa o texto da partida e não tem página para girar."""
    trabalho = Path(trabalho)
    por_id = {d["id"]: d for d in docs}
    for i in revisado["paginas_giradas"]["documentos"]:
        d, o = por_id[i], trabalho / "ocr" / i
        marca = o / "girado"
        if marca.exists() or d.get("extracao") == "partida":
            continue

        def faz(n):
            b = o / f"{n:04d}"
            subprocess.run(
                ["pdftoppm", "-r", "200", "-gray", "-f", str(n), "-l", str(n), "-singlefile", d["caminho"], str(b)]
            )
            w, h, px = _pgm(b.with_suffix(".pgm"))
            atual = b.with_suffix(".txt").read_text()
            melhor = (_nota(atual), atual, 0)
            for g in (180, 90, 270):
                gw, gh, gp = gira_pgm(w, h, px, g)
                im = Path(str(b) + f".{g}.pgm")
                im.write_bytes(b"P5\n%d %d\n255\n" % (gw, gh) + gp)
                t = subprocess.run(
                    ["tesseract", str(im), "-", "-l", "por"],
                    capture_output=True,
                    text=True,
                    env={**os.environ, "OMP_THREAD_LIMIT": "1"},
                ).stdout
                im.unlink()
                if _nota(t) > melhor[0]:
                    melhor = (_nota(t), t, g)
                if melhor[0] > 0.25:
                    break
            b.with_suffix(".pgm").unlink()
            b.with_suffix(".txt").write_text(melhor[1])
            return n, melhor[2]

        with ThreadPoolExecutor(processos) as e:
            giradas = [n for n, g in e.map(faz, range(1, d["paginas"] + 1)) if g]
        marca.write_text(json.dumps(giradas))
        print(f"leitura: {i}, {len(giradas)} páginas giradas", flush=True)


def junta(docs, textos, trabalho):
    """Monta txt/<id>.txt do OCR página por página, e usa o texto do JSONL no docx, no escaneado curto e no documento
    sem original na pasta."""
    trabalho = Path(trabalho)
    J = {}
    for linha in open(textos):
        r = json.loads(linha)
        J[_id_do_piloto(r)[0]] = r["texto"]
    for d in docs:
        f = trabalho / "txt" / f"{d['id']}.txt"
        if d.get("extracao") == "ocr":
            src = d.get("igual_a") or d["id"]
            ps = sorted((trabalho / "ocr" / src).glob("????.txt"))
            f.write_text("\f".join(p.read_text() for p in ps) if ps else J.get(d["id"], ""))
        elif d.get("extracao") in ("docx", "partida") and d["id"] in J:
            f.write_text(J[d["id"]])
        elif not f.exists():
            f.write_text("")
        d["car"] = len(f.read_text())
