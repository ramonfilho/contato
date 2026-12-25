"""Separa em partes os PDFs baixados das compras de Contagem e conta o resultado (item 0.1.3 do fluxo da compra, 19/12/2026).

Entrada: a pasta da cópia local da leitura (arquivos_baixados/ e carga_documentos_para_a_nuvem.jsonl, de
~/Desktop/bring_data/leitura_do_piloto_2026-12-18). A pasta só é lida, nunca gravada. Nenhum dado vai para a nuvem e nenhum modelo é chamado.
O que acontece: cada PDF vira texto página a página, pelo pdftotext do Mac (a pdfminer do leitor, contato/referencia_ao_plano.py, devolve
"(cid:12)" no lugar das letras em 7 dos 327 PDFs de Contagem e recusa outros 6, medido em 19/12/2026, e é só o plano B quando o pdftotext não existe). A página sem texto
é lida por imagem com o tesseract e o pdftoppm do próprio Mac (--ocr), e o resultado fica na pasta --cache-ocr, para não ler de novo.
Depois o texto passa por contato/partes_do_documento_da_compra.py, com a correção de contato/correcao_das_partes.py. Arquivo que não é PDF (zip, rar, doc) sai sem partes, com o formato.
Saída: um JSON por linha em --saida (arquivo, compra, tipo no portal, páginas e as partes) e, no terminal, a contagem por tipo.

Uso: ~/.venvs/contato/bin/python scripts/separa_partes_dos_pdfs.py --saida partes.jsonl [--ocr --cache-ocr DIR] [--so TEXTO]
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contato import correcao_das_partes
from contato import partes_do_documento_da_compra as partes
from contato import referencia_ao_plano as leitura

PASTA = Path.home() / "Desktop/bring_data/leitura_do_piloto_2026-12-18"
NOME = re.compile(r"orgaos_(\d+)_compras_(\d+)_(\d+)_arquivos_(\d+)\.bin$")


def ler_por_imagem(pdf: Path, pagina: int, cache: Path | None) -> str:
    """O texto de uma página pelo tesseract (português, páginas inteiras). Vazio se o programa não existe ou falha."""
    guardado = cache / f"{pdf.name}.pagina{pagina}.txt" if cache else None
    if guardado and guardado.exists():
        return guardado.read_text(encoding="utf-8", errors="replace")
    if not (shutil.which("pdftoppm") and shutil.which("tesseract")):
        return ""
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "p"
        subprocess.run(["pdftoppm", "-r", "200", "-gray", "-f", str(pagina), "-l", str(pagina), "-png", str(pdf), str(base)],
                       capture_output=True, timeout=120, check=False)
        imagens = sorted(Path(tmp).glob("p*.png"))
        if not imagens:
            return ""
        feito = subprocess.run(["tesseract", str(imagens[0]), "-", "-l", "por", "--psm", "3"], capture_output=True, timeout=300,
                               check=False, env={"OMP_THREAD_LIMIT": "1", "PATH": "/usr/bin:/bin:/opt/homebrew/bin"})
    texto = feito.stdout.decode("utf-8", errors="replace")
    if guardado:
        guardado.parent.mkdir(parents=True, exist_ok=True)
        guardado.write_text(texto, encoding="utf-8")
    return texto


def _texto_pelo_pdftotext(caminho: Path) -> str | None:
    if not shutil.which("pdftotext"):
        return None
    feito = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(caminho), "-"], capture_output=True, timeout=300, check=False)
    return feito.stdout.decode("utf-8", errors="replace") if feito.returncode == 0 else None


def texto_do_arquivo(caminho: Path, ocr: bool, cache: Path | None) -> str | None:
    """O texto do PDF com \\f entre as páginas, ou None quando o arquivo não é PDF."""
    corpo = caminho.read_bytes()
    if corpo[:4] != b"%PDF":
        return None
    texto = _texto_pelo_pdftotext(caminho)
    paginas = partes.paginas_do_texto(texto if texto is not None else leitura.texto_do_pdf(corpo))
    if ocr:
        for i, pagina in enumerate(paginas):
            if len("".join(pagina.split())) < partes.CARACTERES_DE_PAGINA_SEM_TEXTO or partes.pagina_ilegivel(pagina):
                paginas[i] = ler_por_imagem(caminho, i + 1, cache)
    return "\f".join(paginas)


def metadados(pasta: Path) -> dict[tuple[str, int], dict]:
    achados = {}
    for linha in (pasta / "carga_documentos_para_a_nuvem.jsonl").read_text(encoding="utf-8").splitlines():
        compra = json.loads(linha)
        for arquivo in compra["arquivos"]:
            achados[(compra["chave_compra"], arquivo["sequencial_documento"])] = arquivo
    return achados


def _precisou_de_imagem(caminho: Path, cache: Path | None) -> bool:
    """Verdadeiro quando alguma página do arquivo foi lida por imagem (há página dele no cache do OCR)."""
    return bool(cache) and next(cache.glob(f"{caminho.name}.pagina*.txt"), None) is not None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pasta", type=Path, default=PASTA)
    ap.add_argument("--saida", type=Path, required=True)
    ap.add_argument("--ocr", action="store_true", help="lê por imagem (tesseract do Mac) a página sem texto")
    ap.add_argument("--cache-ocr", type=Path, default=None)
    ap.add_argument("--lote", type=Path, default=None,
                    help="grava também, uma linha por arquivo, o lote pronto para partes_do_documento_da_compra.gravar (com o texto de cada "
                         "parte) e o texto inteiro com \\f entre as páginas dos arquivos que precisaram de leitura por imagem")
    ap.add_argument("--textos", type=Path, action="append", default=[],
                    help="JSONL com chave_compra, sequencial_documento e texto (com \\f entre as páginas) já lido por outro programa: vale "
                         "no lugar da leitura do arquivo, e o que não tem arquivo na pasta entra também")
    ap.add_argument("--so", default="", help="só os arquivos cujo nome contém este texto")
    args = ap.parse_args()
    conhecidos = metadados(args.pasta)
    saida = []
    lote = []
    externos = {}
    for arquivo in args.textos:
        for linha_do_texto in arquivo.read_text(encoding="utf-8").splitlines():
            d = json.loads(linha_do_texto)
            externos[(d["chave_compra"], int(d["sequencial_documento"]))] = d["texto"]
    vistos = set()
    # a versão inteira (arquivos_baixados_completos) vale no lugar da cortada em 20 MiB, e entra o que não tinha sido baixado
    escolhidos = {c.name: c for c in (args.pasta / "arquivos_baixados").iterdir()}
    completos = args.pasta / "arquivos_baixados_completos"
    if completos.is_dir():
        escolhidos.update({c.name: c for c in completos.iterdir()})
    for caminho in sorted(escolhidos.values(), key=lambda c: c.name):
        if args.so not in caminho.name:
            continue
        achou = NOME.search(caminho.name)
        if not achou:
            continue
        cnpj, ano, numero, sequencial = achou.groups()
        chave = f"{cnpj}-1-{int(numero):06d}/{ano}"
        portal = conhecidos.get((chave, int(sequencial)), {})
        linha = {"arquivo": caminho.name, "chave_compra": chave, "sequencial_documento": int(sequencial),
                 "tipo_no_portal": portal.get("tipo_nome"), "titulo_no_portal": portal.get("titulo")}
        vistos.add((chave, int(sequencial)))
        try:
            texto = externos.get((chave, int(sequencial)))
            if texto is None:
                texto = texto_do_arquivo(caminho, args.ocr, args.cache_ocr)
        except leitura.ArquivoIlegivel as erro:
            linha.update(paginas=None, partes=[], formato="pdf_ilegivel", motivo=str(erro))
            saida.append(linha)
            continue
        if texto is None:
            linha.update(paginas=None, partes=[], formato="nao_e_pdf")
        else:
            achadas = correcao_das_partes.separar_documento(chave, int(sequencial), texto)
            linha.update(paginas=len(partes.paginas_do_texto(texto)), formato="pdf", partes=[p.como_dicionario() for p in achadas])
            lote.append({"chave_compra": chave, "sequencial_documento": int(sequencial), "versao_da_regra": partes.VERSAO_DA_REGRA,
                         "partes": [{**p.como_dicionario(), "texto": partes.texto_da_parte(texto, p)} for p in achadas],
                         "texto_com_paginas": texto if args.ocr and _precisou_de_imagem(caminho, args.cache_ocr) else None})
        saida.append(linha)
    for (chave, sequencial), texto in sorted(externos.items()):
        if (chave, sequencial) in vistos or args.so not in chave:
            continue
        portal = conhecidos.get((chave, sequencial), {})
        achadas = correcao_das_partes.separar_documento(chave, sequencial, texto)
        saida.append({"arquivo": None, "chave_compra": chave, "sequencial_documento": sequencial, "tipo_no_portal": portal.get("tipo_nome"),
                      "titulo_no_portal": portal.get("titulo"), "paginas": len(partes.paginas_do_texto(texto)), "formato": "pdf",
                      "partes": [p.como_dicionario() for p in achadas]})
        lote.append({"chave_compra": chave, "sequencial_documento": sequencial, "versao_da_regra": partes.VERSAO_DA_REGRA,
                     "partes": [{**p.como_dicionario(), "texto": partes.texto_da_parte(texto, p)} for p in achadas], "texto_com_paginas": None})
    if args.lote:
        args.lote.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lote), encoding="utf-8")
    args.saida.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in saida), encoding="utf-8")
    por_tipo = collections.Counter(p["tipo"] for l in saida for p in l["partes"])
    por_separacao = collections.Counter(p["separacao"] for l in saida for p in l["partes"])
    print(f"{len(saida)} arquivos, {sum(1 for l in saida if l['formato'] == 'pdf')} PDFs, {sum(len(l['partes']) for l in saida)} partes")
    for tipo in partes.TIPOS:
        print(f"  {tipo}: {por_tipo.get(tipo, 0)}")
    print(f"  segura: {por_separacao.get('segura', 0)}, duvidosa: {por_separacao.get('duvidosa', 0)}")
    print(f"  sem partes porque não é PDF: {sum(1 for l in saida if l['formato'] == 'nao_e_pdf')}, "
          f"porque o PDF não abriu: {sum(1 for l in saida if l['formato'] == 'pdf_ilegivel')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
