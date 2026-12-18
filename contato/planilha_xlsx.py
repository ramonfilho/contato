"""Escreve uma planilha XLSX (Excel e LibreOffice abrem) só com a biblioteca padrão, sem pacote novo na função da tela.

Entrada: uma lista de abas. Cada aba tem `nome`, `cabecalho` (os títulos das colunas), `linhas` (listas de células) e `larguras`.
Uma célula é texto (str), número (int ou Decimal, mostrado como valor em R$ quando a coluna pede) ou data (datetime.date).
Processamento: monta os arquivos XML do formato (planilhas, estilos, livro) e os põe num zip. Texto vai como texto em linha, e
nunca como fórmula. Quem chama ainda passa o texto pela mesma proteção do CSV (aspa antes de = + - @), para a célula ficar igual nos dois.
Datas viram número de série com formato de data, valores viram número com formato de moeda, e a primeira linha de cada aba fica fixa.
Saída: os bytes do arquivo .xlsx.
"""
import io
import re
import zipfile
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

TIPO = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DATA, MOEDA, INTEIRO = "data", "moeda", "inteiro"   # os formatos de coluna que a aba pode pedir
_ESTILO = {None: 0, DATA: 1, MOEDA: 2, INTEIRO: 3}   # índice em cellXfs de _ESTILOS
_ESTILO_CABECALHO = 4
_ILEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")  # caractere que o XML não aceita nem escapado

_ESTILOS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="2"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="&quot;R$&quot; #,##0.00"/></numFmts>'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFDCE8F3"/></patternFill></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="1" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def _coluna(n: int) -> str:
    letras = ""
    n += 1
    while n:
        n, resto = divmod(n - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


def _celula(ref: str, valor, formato: str | None) -> str:
    if valor is None or valor == "":
        return ""
    if isinstance(valor, date):
        return f'<c r="{ref}" s="{_ESTILO[DATA]}"><v>{(valor - date(1899, 12, 30)).days}</v></c>'
    if isinstance(valor, (int, Decimal)) and not isinstance(valor, bool):
        texto = str(valor.quantize(Decimal("0.01"))) if isinstance(valor, Decimal) else str(valor)
        return f'<c r="{ref}" s="{_ESTILO[formato if formato in (MOEDA, INTEIRO) else None]}"><v>{texto}</v></c>'
    texto = escape(_ILEGAL.sub("", str(valor)))
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{texto}</t></is></c>'


def _aba(a: dict) -> str:
    formatos = a.get("formatos") or [None] * len(a["cabecalho"])
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(a.get("larguras") or []))
    cab = "".join(f'<c r="{_coluna(i)}1" s="{_ESTILO_CABECALHO}" t="inlineStr"><is><t>{escape(t)}</t></is></c>' for i, t in enumerate(a["cabecalho"]))
    linhas = [f'<row r="1">{cab}</row>']
    for n, linha in enumerate(a["linhas"], start=2):
        celulas = "".join(_celula(f"{_coluna(i)}{n}", v, formatos[i]) for i, v in enumerate(linha))
        linhas.append(f'<row r="{n}">{celulas}</row>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            '<selection pane="bottomLeft"/></sheetView></sheetViews>'
            f'<cols>{cols}</cols><sheetData>{"".join(linhas)}</sheetData></worksheet>')


def escrever(abas: list[dict]) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(1, len(abas) + 1)) + '</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{escape(a["nome"][:31])}" sheetId="{i}" r:id="rId{i}"/>' for i, a in enumerate(abas, start=1))
                   + '</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, len(abas) + 1))
                   + f'<Relationship Id="rId{len(abas) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", _ESTILOS)
        for i, a in enumerate(abas, start=1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _aba(a))
    return saida.getvalue()
