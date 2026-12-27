"""Prepara a letra e o brasão dos documentos em PDF (contato/papel_da_prefeitura/). Roda no Mac, uma vez, e só de novo se a letra ou o brasão mudarem (27/12/2026).

Os editais, os estudos e os termos de Contagem saem na letra Calibri, que é da Microsoft. A Carlito tem as mesmas medidas, é livre (SIL Open Font License 1.1) e vem com o LibreOffice.
Entrada: a pasta com Carlito-Regular.ttf e Carlito-Bold.ttf, a licença dela e o brasão em JPEG, tirado de um edital publicado pela prefeitura.
Processamento: fica só a parte da letra que documento de compra usa (o alfabeto latino, o grego, os sinais e as setas), sem as tabelas de ajuste que o PDF não lê. A licença
pede outro nome para a letra modificada, e por isso ela se chama Documento da Compra. As medidas vão para um JSON, para a nuvem não ler a letra a cada documento.
O desenho da palavra RASCUNHO sai daqui também, como traço e não como texto: ele fica no fundo da página e não entra no que a pessoa copia.
Saída: regular.ttf, negrito.ttf, medidas.json, brasao-contagem.jpg e OFL.txt.

Uso: python scripts/papel_da_prefeitura.py PASTA_DA_CARLITO LICENCA.txt BRASAO.jpg      (pede o fonttools, que não entra no pacote da nuvem)
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

DESTINO = Path(__file__).resolve().parents[1] / "contato" / "papel_da_prefeitura"
NOME = "Documento da Compra"
FAIXAS = ((0x20, 0x7E), (0xA0, 0x17F), (0x192, 0x192), (0x218, 0x21B), (0x2C6, 0x2DD), (0x370, 0x3FF), (0x2000, 0x206F), (0x2070, 0x209F), (0x20A0, 0x20BF), (0x2100, 0x214F),
          (0x2150, 0x218F), (0x2190, 0x21FF), (0x2200, 0x22FF), (0x2300, 0x23FF), (0x2500, 0x25FF), (0x2600, 0x27BF), (0xFB00, 0xFB06))

# {a letra que a fonte não tem: a que se desenha no lugar dela}. A pessoa que copia recebe a letra certa, porque o código do texto não muda
PARECIDAS = {0x2010: 0x2D, 0x2011: 0x2D, 0x2015: 0x2014, 0x2032: 0x27, 0x2033: 0x22, **{c: 0x20 for c in (*range(0x2000, 0x200B), 0x202F, 0x205F)}}


def prepara(origem: Path, destino: Path) -> dict:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    letra = TTFont(str(origem))
    opcoes = subset.Options(layout_features=[], hinting=False, notdef_outline=True, name_IDs=[0, 1, 2, 4, 6, 13, 14], drop_tables=["GPOS", "GSUB", "GDEF", "kern", "DSIG", "FFTM", "meta"])
    corta = subset.Subsetter(opcoes)
    corta.populate(unicodes=[c for a, b in FAIXAS for c in range(a, b + 1)])
    corta.subset(letra)
    peso = "Negrito" if "Bold" in origem.name else "Regular"
    for registro in letra["name"].names:
        if registro.nameID in (1, 4, 6):
            registro.string = NOME if registro.nameID == 1 else f"{NOME} {peso}" if registro.nameID == 4 else f"DocumentoDaCompra-{peso}"
    letra.recalcTimestamp = False
    letra.save(str(destino))
    k = 1000 / letra["head"].unitsPerEm
    glifos, avancos = letra.getBestCmap(), letra["hmtx"].metrics
    cabeca, linha, os2 = letra["head"], letra["hhea"], letra["OS/2"]
    glifos = {**{c: glifos[como] for c, como in PARECIDAS.items()}, **glifos}
    return {"nome": f"DocumentoDaCompra-{peso}", "caixa": [round(v * k) for v in (cabeca.xMin, cabeca.yMin, cabeca.xMax, cabeca.yMax)], "subida": round(linha.ascent * k),
            "descida": round(linha.descent * k), "maiuscula": round(os2.sCapHeight * k), "sem_letra": round(avancos[letra.getGlyphOrder()[0]][0] * k),
            "letras": {str(c): [letra.getGlyphID(g), round(avancos[g][0] * k, 1)] for c, g in sorted(glifos.items())}}


def palavra_em_traco(origem: Path, palavra: str) -> dict:
    """O contorno da palavra em operadores do PDF, com 1000 unidades por corpo da letra."""
    from fontTools.pens.basePen import BasePen
    from fontTools.ttLib import TTFont

    class Traco(BasePen):
        def __init__(self, glifos, k):
            super().__init__(glifos)
            self.k, self.x, self.ops = k, 0.0, []

        def _p(self, *pontos):
            return " ".join(f"{(x * self.k + self.x):.0f} {y * self.k:.0f}" for x, y in pontos)

        def _moveTo(self, p):
            self.ops.append(f"{self._p(p)} m")

        def _lineTo(self, p):
            self.ops.append(f"{self._p(p)} l")

        def _curveToOne(self, a, b, c):
            self.ops.append(f"{self._p(a, b, c)} c")

        def _closePath(self):
            self.ops.append("h")

    letra = TTFont(str(origem))
    glifos, k = letra.getGlyphSet(), 1000 / letra["head"].unitsPerEm
    traco = Traco(glifos, k)
    for c in palavra:
        g = letra.getBestCmap()[ord(c)]
        glifos[g].draw(traco)
        traco.x += letra["hmtx"].metrics[g][0] * k
    return {"palavra": palavra, "largura": round(traco.x), "traco": " ".join(traco.ops) + " f"}


def tamanho_do_jpeg(dados: bytes) -> tuple[int, int]:
    i = 2
    while i < len(dados):
        sinal, comprimento = dados[i + 1], struct.unpack(">H", dados[i + 2:i + 4])[0]
        if sinal in (0xC0, 0xC1, 0xC2):
            altura, largura = struct.unpack(">HH", dados[i + 5:i + 9])
            return largura, altura
        i += 2 + comprimento
    raise ValueError("o brasão não é um JPEG")


def main(pasta: str, licenca: str, brasao: str) -> None:
    DESTINO.mkdir(exist_ok=True)
    regular, negrito = Path(pasta) / "Carlito-Regular.ttf", Path(pasta) / "Carlito-Bold.ttf"
    dados = Path(brasao).read_bytes()
    largura, altura = tamanho_do_jpeg(dados)
    medidas = {"regular": prepara(regular, DESTINO / "regular.ttf"), "negrito": prepara(negrito, DESTINO / "negrito.ttf"), "rascunho": palavra_em_traco(negrito, "RASCUNHO"),
               "brasao": {"arquivo": "brasao-contagem.jpg", "largura": largura, "altura": altura}}
    (DESTINO / "brasao-contagem.jpg").write_bytes(dados)
    (DESTINO / "OFL.txt").write_text(Path(licenca).read_text(encoding="utf-8"), encoding="utf-8")
    (DESTINO / "medidas.json").write_text(json.dumps(medidas, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    for arquivo in sorted(DESTINO.iterdir()):
        print(arquivo.name, arquivo.stat().st_size)
    print("letras", len(medidas["regular"]["letras"]), len(medidas["negrito"]["letras"]))


if __name__ == "__main__":
    main(*sys.argv[1:4])
