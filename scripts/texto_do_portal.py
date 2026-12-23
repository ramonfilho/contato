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
  tentativa em 0, 180, 90 e 270 graus (escaneado de máquina de escritório vem de cabeça para baixo ou de lado). Página
  que o pdftotext devolve como lixo (fonte Type 3, "(cid:N)", caracteres de controle) também vai para o OCR, só ela. Zip abre e junta os
  PDFs de dentro. .doc e .docx vão por textutil. As páginas ficam separadas por "\\f" (quebra de página), que é o que
  a separação em partes usa.
- legibilidade, lixo, medida e deve_enviar vêm de contato/qualidade_do_texto.py (o mesmo código da guarda da nuvem).
- legibilidade(texto): a parte das palavras que são palavras comuns do português. Texto bom de edital fica entre 0,25
  e 0,35. Tabela de números dá 0,10 a 0,15 e continua legível, por isso o lixo (parte dos caracteres que não são letra,
  número nem pontuação, de 0 a 1) é medido à parte: acima de 0,3 o texto é lixo.
- medida(texto): legibilidade, lixo, páginas, páginas ruins e se o texto é ilegível, para gravar junto do texto.
- deve_enviar(antigo, novo): o envio não troca um texto bom por um pior, e troca sempre um texto antigo ilegível.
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

# A medida e o comparador moram em contato/qualidade_do_texto.py desde 19/12/2026, para a nuvem usar o mesmo código ao gravar.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from contato.qualidade_do_texto import (  # noqa: F401
    ENCOLHIMENTO_ACEITO,
    GANHO_MINIMO_DO_GIRO,
    GIROS,
    LEGIBILIDADE_MINIMA,
    LIXO_MAXIMO,
    PALAVRAS_COMUNS,
    QUEDA_ACEITA,
    deve_enviar,
    legibilidade,
    lixo,
    medida,
    pagina_ruim,
)

HOST = "https://www.pncp.gov.br"
ROBO = "carga-mapa/1.0"  # o mesmo nome do leitor da nuvem, sem contato no User-Agent
PAUSA = 3.0
BLOQUEIOS = (401, 403, 429, 451)


class Bloqueio(RuntimeError):
    """O portal respondeu 429 ou negou o acesso: a carga para e não tenta de novo."""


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
    """OCR de uma página em 150 dpi. Se menos de 25% das palavras são comuns, tenta 180, 90 e 270 graus.

    A girada só troca a em pé com GANHO_MINIMO_DO_GIRO a mais de legibilidade, a mesma regra da leitura de imagem da nuvem."""
    base = str(Path(pasta) / f"p{p}")
    roda(["pdftoppm", "-r", "150", "-gray", "-f", str(p), "-l", str(p), "-png", "-singlefile", str(pdf), base])

    def le(img: str) -> str:
        return roda(["tesseract", img, "-", "-l", "por", "--psm", "3"]).stdout

    melhor = le(base + ".png")
    piso_da_girada = legibilidade(melhor) + GANHO_MINIMO_DO_GIRO   # conta sempre a partir da leitura em pé
    for giro in GIROS:
        if legibilidade(melhor) >= 0.25:
            break
        roda(["sips", "-r", str(giro), base + ".png", "--out", f"{base}_{giro}.png"])
        girada = le(f"{base}_{giro}.png")
        if legibilidade(girada) >= piso_da_girada and legibilidade(girada) > legibilidade(melhor):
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
        paginas = t.rstrip("\f").split("\f")
        ruins = [i for i, p in enumerate(paginas) if lixo(p) > LIXO_MAXIMO and len(p.strip()) >= 150 or "(cid:" in p]
        if not ruins:
            return t.rstrip("\f"), "pdftotext"
        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(processos) as ex:
            novas = list(ex.map(lambda i: ocr_da_pagina(pdf, i + 1, Path(tmp), roda), ruins))
        for i, nova in zip(ruins, novas):
            if legibilidade(nova) > legibilidade(paginas[i]) + 0.02 or lixo(nova) < lixo(paginas[i]) - 0.1:
                paginas[i] = nova
        return "\f".join(paginas), "pdftotext+ocr_das_paginas_ilegiveis"
    return ocr_do_pdf(pdf, processos, roda)[0], "tesseract_por_0_90_180_270"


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


def envia(chave_compra: str, sequencial: int, texto: str, antigo: str | None = None, perfil: str = "agentes", roda=_roda,
          metodo: str | None = None) -> dict:
    """gravar_texto pela função da carga, depois de deve_enviar. O texto vai em arquivo (fileb) por causa do limite de argumento.
    O método vai junto (desde 19/12/2026) e a nuvem o guarda ao lado da medida. A nuvem mede de novo e recusa o texto pior:
    enviado diz que a função respondeu, e gravado diz que o texto entrou."""
    ok, motivo = deve_enviar(antigo, texto)
    if not ok:
        return {"enviado": False, "motivo": motivo}
    with tempfile.TemporaryDirectory() as tmp:
        entrada, saida = Path(tmp) / "in.json", Path(tmp) / "out.json"
        entrada.write_text(json.dumps({"op": "documentos_da_compra.gravar_texto", "chave_compra": chave_compra,
                                       "sequencial_documento": int(sequencial), "texto": texto,
                                       **({"metodo": metodo} if metodo else {})}))
        roda(["aws", "lambda", "invoke", "--profile", perfil, "--region", "us-east-1", "--function-name", "carga-mapa-compras-banco",
              "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "120", "--payload", f"fileb://{entrada}", str(saida)])
        resposta = json.loads(saida.read_text()) if saida.exists() else {"ok": False, "erro": "sem resposta"}
    resultado = resposta.get("resultado") if isinstance(resposta.get("resultado"), dict) else {}
    return {"enviado": bool(resposta.get("ok")), "gravado": bool(resultado.get("gravado")), "motivo": motivo, "medida": medida(texto),
            "resposta": resposta.get("resultado") or resposta.get("erro")}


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
                print(json.dumps({"metodo": metodo, "caracteres": len(texto), **medida(texto)}))
            else:
                print(json.dumps(envia(args.chave_compra, args.sequencial, texto, metodo=metodo), ensure_ascii=False))
    except Bloqueio as e:
        print(f"PAROU: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(principal())
