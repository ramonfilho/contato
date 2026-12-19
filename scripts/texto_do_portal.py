"""Texto dos documentos das compras: baixar o arquivo inteiro do portal, tirar o texto e subir por gravar_texto.

Foi o caminho da carga de 19/12/2026 (352 arquivos de Contagem, depois 21 de 6 compras sem documento e 57 escaneados
refeitos), escrito aqui para a carga poder repetir. Só biblioteca padrão e as ferramentas do Mac (pdftotext, pdfinfo,
pdftoppm, tesseract com o idioma por, sips, bsdtar e textutil). Nada pago e nada na nuvem além do gravar_texto.

Etapas e o que cada uma devolve:
- lista_de_arquivos(cnpj, ano, seq): os arquivos da compra no PNCP, um pedido, no host www.pncp.gov.br.
- baixa(...): o arquivo inteiro, sem corte nos 20 MiB, um pedido por vez com pausa de 3 segundos. Para no primeiro 429,
  401, 403 ou 451 (Bloqueio) e nunca desliga a conferência do certificado. O pncp.gov.br sem www serve um certificado
  só para o www.pncp.gov.br, então o host com www é o que passa com a conferência ligada.
- texto_do_arquivo(...): PDF por pdftotext e, quando sai vazio ou sem palavra de português, OCR página a página com a
  tentativa em 0 e em 180 graus (escaneado de máquina de escritório vem de cabeça para baixo). Zip abre e junta os
  PDFs de dentro. .doc e .docx vão por textutil. As páginas ficam separadas por "\\f" (quebra de página), que é o que
  a separação em partes usa.
- legibilidade(texto): a parte das palavras que são palavras comuns do português. Texto bom de edital fica entre 0,25
  e 0,35. Abaixo de 0,15 é lixo de OCR ou tabela de números.
- deve_enviar(antigo, novo): o envio não troca um texto bom por um pior.
"""
import argparse
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOST = "https://www.pncp.gov.br"
ROBO = "carga-mapa/1.0"  # o mesmo nome do leitor da nuvem, sem contato no User-Agent
PAUSA = 3.0
BLOQUEIOS = (401, 403, 429, 451)
PALAVRAS_COMUNS = frozenset("de da do e a o que para em os as dos das com por uma um na no ao à ser se".split())
LEGIBILIDADE_MINIMA = 0.15      # abaixo disso o texto novo não entra no lugar de um texto que existe
QUEDA_ACEITA = 0.05             # o novo pode ser um pouco menos legível se for bem maior (leu páginas que faltavam)
ENCOLHIMENTO_ACEITO = 0.9       # o novo precisa ter pelo menos 90% dos caracteres do antigo


class Bloqueio(RuntimeError):
    """O portal respondeu 429 ou negou o acesso: a carga para e não tenta de novo."""


def legibilidade(texto: str) -> float:
    palavras = re.findall(r"[a-zà-ú]+", texto.lower())
    return sum(p in PALAVRAS_COMUNS for p in palavras) / (len(palavras) + 5)


def deve_enviar(antigo: str | None, novo: str) -> tuple[bool, str]:
    """Compara antes de gravar, porque gravar_texto sobrescreve. Sem texto antigo, entra o novo se tem letra."""
    if not novo.strip():
        return False, "texto novo vazio"
    ln = legibilidade(novo)
    if not antigo or not antigo.strip():
        return True, "sem texto antigo"
    la = legibilidade(antigo)
    if len(novo) < ENCOLHIMENTO_ACEITO * len(antigo):
        return False, f"novo menor ({len(novo)} contra {len(antigo)} caracteres)"
    if ln < LEGIBILIDADE_MINIMA and ln < la:
        return False, f"novo ilegível ({ln:.3f} contra {la:.3f})"
    if ln < la - QUEDA_ACEITA and len(novo) <= len(antigo):
        return False, f"novo menos legível ({ln:.3f} contra {la:.3f}) sem ser maior"
    return True, f"novo melhor ou maior ({ln:.3f} contra {la:.3f}, {len(novo)} contra {len(antigo)} caracteres)"


def chave_da_compra(cnpj: str, ano: int, seq: int) -> str:
    return f"{cnpj}-1-{int(seq):06d}/{int(ano)}"


def url_do_arquivo(cnpj: str, ano: int, seq: int, n: int | None = None) -> str:
    base = f"{HOST}/api/pncp/v1/orgaos/{cnpj}/compras/{int(ano)}/{int(seq)}/arquivos"
    return base if n is None else f"{base}/{int(n)}"


def _pede(url: str, abrir=None, pausa: float = PAUSA, dormir=time.sleep) -> bytes:
    """Um pedido, com a conferência de certificado do Python ligada, e a pausa antes dele."""
    abrir = abrir or (lambda r: urllib.request.urlopen(r, timeout=180, context=ssl.create_default_context()))
    dormir(pausa)
    pedido = urllib.request.Request(url, headers={"User-Agent": ROBO})
    for tentativa in range(3):
        try:
            with abrir(pedido) as r:
                corpo = r.read()
            if corpo[:15].lower().startswith((b"<!doctype html", b"<html")):
                raise Bloqueio(f"o portal devolveu uma página no lugar do arquivo: {url}")
            return corpo
        except urllib.error.HTTPError as e:
            if e.code in BLOQUEIOS:
                raise Bloqueio(f"o portal respondeu {e.code} em {url}") from e
            if e.code == 204:
                return b""
            raise
        except (urllib.error.URLError, TimeoutError):
            if tentativa == 2:
                raise
            dormir(20)
    return b""


def lista_de_arquivos(cnpj: str, ano: int, seq: int, abrir=None, pausa: float = PAUSA, dormir=time.sleep) -> list[dict]:
    corpo = _pede(url_do_arquivo(cnpj, ano, seq), abrir, pausa, dormir)
    return json.loads(corpo) if corpo.strip() else []


def baixa(cnpj: str, ano: int, seq: int, n: int, pasta: Path, abrir=None, pausa: float = PAUSA, dormir=time.sleep) -> Path:
    destino = Path(pasta) / f"{cnpj}_{ano}_{seq}_{n}.bin"
    destino.write_bytes(_pede(url_do_arquivo(cnpj, ano, seq, n), abrir, pausa, dormir))
    return destino


def _roda(comando: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(comando, capture_output=True, text=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}, **kw)


def paginas_do_pdf(pdf: Path, roda=_roda) -> int:
    m = re.search(r"Pages:\s+(\d+)", roda(["pdfinfo", str(pdf)]).stdout)
    if m:
        return int(m.group(1))
    return max(1, roda(["pdftotext", "-layout", str(pdf), "-"]).stdout.count("\f"))


def ocr_da_pagina(pdf: Path, p: int, pasta: Path, roda=_roda) -> str:
    """OCR de uma página em 150 dpi. Se menos de 25% das palavras são comuns, tenta de cabeça para baixo e fica com a melhor."""
    base = str(Path(pasta) / f"p{p}")
    roda(["pdftoppm", "-r", "150", "-gray", "-f", str(p), "-l", str(p), "-png", "-singlefile", str(pdf), base])

    def le(img: str) -> str:
        return roda(["tesseract", img, "-", "-l", "por", "--psm", "3"]).stdout

    melhor = le(base + ".png")
    if legibilidade(melhor) < 0.25:
        roda(["sips", "-r", "180", base + ".png", "--out", base + "r.png"])
        girada = le(base + "r.png")
        if legibilidade(girada) > legibilidade(melhor):
            melhor = girada
    return melhor.strip()


def ocr_do_pdf(pdf: Path, processos: int = 8, roda=_roda) -> tuple[str, int]:
    n = paginas_do_pdf(pdf, roda)
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(processos) as ex:
        paginas = list(ex.map(lambda p: ocr_da_pagina(pdf, p, Path(tmp), roda), range(1, n + 1)))
    return "\f".join(paginas), n


def texto_do_pdf(pdf: Path, roda=_roda, processos: int = 8) -> tuple[str, str]:
    """(texto, método). O pdftotext vale quando tem palavra de verdade, e sem isso o arquivo é escaneado."""
    t = roda(["pdftotext", "-layout", str(pdf), "-"]).stdout
    n = max(1, t.count("\f"))
    corpo = t.replace("\f", "").strip()
    if len(corpo) >= 150 * n or (len(corpo) >= 3000 and legibilidade(t) > 0.15):
        return t.rstrip("\f"), "pdftotext"
    return ocr_do_pdf(pdf, processos, roda)[0], "tesseract_por_0_180"


def texto_do_arquivo(arquivo: Path, roda=_roda, processos: int = 8) -> tuple[str, str]:
    """PDF, zip de PDFs, .doc e .docx. O arquivo baixado é dado de terceiro: só é lido, nunca executado."""
    arquivo = Path(arquivo)
    cabeca = arquivo.read_bytes()[:4]
    if cabeca == b"%PDF":
        return texto_do_pdf(arquivo, roda, processos)
    if cabeca == b"PK\x03\x04" and "word/document.xml" not in roda(["bsdtar", "-tf", str(arquivo)]).stdout:
        with tempfile.TemporaryDirectory() as tmp:
            roda(["bsdtar", "-xf", str(arquivo), "-C", tmp])
            textos = [texto_do_pdf(q, roda, processos)[0] for q in sorted(Path(tmp).rglob("*.pdf"))]
        return "\f".join(textos), "arquivo_compactado"
    return roda(["textutil", "-convert", "txt", "-stdout", str(arquivo)]).stdout, "textutil"


def envia(chave_compra: str, sequencial: int, texto: str, antigo: str | None = None, perfil: str = "agentes", roda=_roda) -> dict:
    """gravar_texto pela função da carga, depois de deve_enviar. O texto vai em arquivo (fileb) por causa do limite de argumento."""
    ok, motivo = deve_enviar(antigo, texto)
    if not ok:
        return {"enviado": False, "motivo": motivo}
    with tempfile.TemporaryDirectory() as tmp:
        entrada, saida = Path(tmp) / "in.json", Path(tmp) / "out.json"
        entrada.write_text(json.dumps({"op": "documentos_da_compra.gravar_texto", "chave_compra": chave_compra,
                                       "sequencial_documento": int(sequencial), "texto": texto}))
        roda(["aws", "lambda", "invoke", "--profile", perfil, "--region", "us-east-1", "--function-name", "carga-mapa-compras-banco",
              "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "120", "--payload", f"fileb://{entrada}", str(saida)])
        resposta = json.loads(saida.read_text()) if saida.exists() else {"ok": False, "erro": "sem resposta"}
    return {"enviado": bool(resposta.get("ok")), "motivo": motivo, "resposta": resposta.get("resultado") or resposta.get("erro")}


def principal(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("lista", help="lista os arquivos de uma compra no portal")
    a.add_argument("cnpj"), a.add_argument("ano", type=int), a.add_argument("seq", type=int)
    b = sub.add_parser("baixa", help="baixa um arquivo inteiro")
    b.add_argument("cnpj"), b.add_argument("ano", type=int), b.add_argument("seq", type=int), b.add_argument("n", type=int)
    b.add_argument("pasta", type=Path)
    c = sub.add_parser("texto", help="mostra o método, as páginas e a legibilidade do texto de um arquivo")
    c.add_argument("arquivo", type=Path)
    d = sub.add_parser("envia", help="tira o texto de um arquivo e sobe por gravar_texto, se deve_enviar deixar")
    d.add_argument("arquivo", type=Path), d.add_argument("chave_compra"), d.add_argument("sequencial", type=int)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "lista":
            for x in lista_de_arquivos(args.cnpj, args.ano, args.seq):
                print(x["sequencialDocumento"], x["tipoDocumentoNome"], x["titulo"], sep="\t")
        elif args.cmd == "baixa":
            print(baixa(args.cnpj, args.ano, args.seq, args.n, args.pasta))
        else:
            texto, metodo = texto_do_arquivo(args.arquivo)
            if args.cmd == "texto":
                print(json.dumps({"metodo": metodo, "paginas": texto.count("\f") + 1, "caracteres": len(texto),
                                  "legibilidade": round(legibilidade(texto), 3)}))
            else:
                print(json.dumps(envia(args.chave_compra, args.sequencial, texto), ensure_ascii=False))
    except Bloqueio as e:
        print(f"PAROU: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(principal())
