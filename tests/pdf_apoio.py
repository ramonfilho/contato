"""Escreve um PDF de teste de verdade, sem biblioteca de PDF, para provar a leitura em Python puro (18/12/2026)."""
from pathlib import Path


def pdf_de_teste(texto: str, caminho: Path) -> Path:
    """Escreve um PDF de verdade (Courier, 4 pontos por coluna) com cada linha do texto na altura e na coluna dela."""
    paginas = texto.split("\f")
    objetos: list[bytes] = []

    def novo(corpo: bytes) -> int:
        objetos.append(corpo)
        return len(objetos)

    fonte = novo(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")
    conteudos, folhas = [], []
    for pagina in paginas:
        linhas = pagina.split("\n")
        altura = 10 * len(linhas) + 40
        partes = []
        for i, linha in enumerate(linhas):
            for coluna, letra in enumerate(linha):
                if letra != " ":
                    b = letra.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
                    partes.append(b"BT /F1 6.67 Tf %d %d Td (%s) Tj ET" % (10 + 4 * coluna, altura - 20 - 10 * i, b))
        fluxo = b"\n".join(partes)
        conteudos.append((novo(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(fluxo), fluxo)), altura, max(map(len, linhas))))
    raiz = len(objetos) + len(conteudos) + 1
    for conteudo, altura, largura in conteudos:
        folhas.append(novo(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R /Resources << /Font << /F1 %d 0 R >> >> >>"
                           % (raiz, 4 * largura + 40, altura, conteudo, fonte)))
    assert novo(b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % f for f in folhas), len(folhas))) == raiz
    catalogo = novo(b"<< /Type /Catalog /Pages %d 0 R >>" % raiz)
    saida = bytearray(b"%PDF-1.4\n")
    posicoes = []
    for n, corpo in enumerate(objetos, 1):
        posicoes.append(len(saida))
        saida += b"%d 0 obj\n%s\nendobj\n" % (n, corpo)
    inicio = len(saida)
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    for p in posicoes:
        saida += b"%010d 00000 n \n" % p
    saida += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objetos) + 1, catalogo, inicio)
    caminho.write_bytes(bytes(saida))
    return caminho
