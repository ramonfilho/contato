"""A pesquisa de preços como documento do processo, em planilha e em texto para colar (27/12/2026).

Entrada: a compra, a pesquisa de preços com as empresas consultadas (contato/empresas_consultadas.py), o nome de quem pesquisou e o dia.
Processamento: monta os oito conteúdos que o decreto municipal 826/2023 pede no documento da pesquisa (art. 3º, I a VIII). Nenhum número nasce aqui: tudo vem da pesquisa.
Saída: o mesmo documento de duas formas. `em_html` é o que a pessoa copia e cola no processo, e `em_planilha` é o arquivo .xlsx, escrito aqui porque o repositório não tem biblioteca de planilha.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import zipfile
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from html import escape
from typing import Any

from contato.busca_de_precos import REGRA_DO_DESCARTE, fora_do_total
from contato.fornecedores_na_tela import _cnpj
from contato.pesquisa_de_precos import TRIBUNAL, mesma_empresa

MINIMO = 3
FORA_DO_PRAZO = "Fora do prazo, só com justificativa"      # o preço de mais de um ano, com as palavras da Decisão 52
PORTAL_DO_TRIBUNAL = "dadosabertos.tce.mg.gov.br"      # de onde vêm os contratos do Tribunal, aberto a qualquer pessoa
METODO = ("O valor de cada item é a mediana dos preços que valem, que é o preço do meio quando eles ficam em ordem. Não entraram na conta os preços de outro item e de outra unidade, e os que a "
          f"pessoa tirou com o motivo escrito (decreto 826/2023, art. 6º). {REGRA_DO_DESCARTE} O preço com mais de um ano só entrou quando o último ano não tinha três, e com o valor corrigido pelo "
          "IPCA (art. 5º, § 3º).")
Celula = Any     # texto, Decimal (dinheiro), int ou float (quantidade) ou date


def _dia(iso: str | None) -> dt.date | str:
    return dt.date.fromisoformat(iso[:10]) if iso else ""


def _dinheiro(v: Any) -> Decimal | str:
    """Em centavos. O preço de menos de um real guarda as quatro casas que entram na conta."""
    return "" if v is None else Decimal(str(v)).quantize(Decimal("0.01") if not 0 < abs(Decimal(str(v))) < 1 or Decimal(str(v)) == round(Decimal(str(v)), 2) else Decimal("0.0001"), ROUND_HALF_UP)


def _precos(item: dict) -> list[dict]:
    return sorted([*item["precos"], *item["cotacoes"]], key=lambda p: (not p["usa"], p["dia"]))


def _origem(p: dict) -> str:
    if "anexo" in p:
        return "Resposta ao pedido de preço da prefeitura" + (f' (arquivo {p["anexo"]})' if p["anexo"] else "")
    onde = ", ".join(x for x in (p.get("cidade"), p.get("uf")) if x)
    return ", ".join(x for x in (p.get("orgao"), onde, p.get("compra")) if x)


def onde_conferir(p: dict) -> str:
    """Onde quem lê a pesquisa acha a compra de origem: o endereço da página dela no portal nacional ou, no Tribunal de Contas de Minas, que não tem página por contrato, o portal dele e o
    número do contrato. Sai do número da compra, e por isso serve também ao preço que já estava guardado. A resposta de empresa não tem."""
    compra = "" if "anexo" in p else p.get("compra") or ""
    if m := re.fullmatch(r"(\d{14})-1-(\d+)/(\d{4})", compra):
        return f"https://pncp.gov.br/app/editais/{m[1]}/{m[3]}/{int(m[2])}"
    return f"{PORTAL_DO_TRIBUNAL}, {compra}" if compra and p["fonte"] == TRIBUNAL else ""


def _escolha(item: dict, empresa: dict) -> str:
    """Por que esta empresa foi consultada (art. 3º, VIII)."""
    ja = any(mesma_empresa(empresa, e) for e in item["quem_vendeu"])
    return "Já vendeu o mesmo produto a um órgão público" if ja else "Escolhida por quem fez a pesquisa"


def documento(compra: dict, pesquisa: dict, quem: str, prefeitura: str) -> dict[str, Any]:
    """{titulo, quadros: [(titulo, frases, colunas, linhas)]}, na ordem do art. 3º do decreto."""
    itens, processo = pesquisa["itens"], compra["processo"]
    fontes = Counter(p["fonte"] for i in itens for p in _precos(i))
    feita = max((i["pesquisado_em"] for i in itens if i.get("pesquisado_em")), default=None)
    resumo = [[n, i["texto"], (i["descricao"] or "") if i["descricao"] != i["texto"] else "", float(i["quantidade"]), i["unidade"], i["valem"], _dinheiro(i["unitario"]), _dinheiro(i["total"])]
              for n, i in enumerate(itens, 1)]
    serie, calculo, justificativas, consultadas = [], [], [], []
    for n, i in enumerate(itens, 1):
        valem = sorted(_dinheiro(p["vale"]) for p in _precos(i) if p["usa"])
        calculo.append([n, i["texto"], ", ".join(_escrito(v) for v in valem) or "Nenhum preço", _dinheiro(i["unitario"]), float(i["quantidade"]), _dinheiro(i["total"])])
        if texto := i["justificativa"] or i["justificativa_do_sistema"]:
            justificativas.append([n, i["texto"], texto])
        for p in _precos(i):
            motivo = p["motivo"] or ("" if p["usa"] else "Ficou de fora da conta")
            if p.get("conversao") and p.get("vale"):
                motivo = " ".join(x for x in (f'Vale {_escrito(_dinheiro(p["vale"]))} na unidade do item: {p["conversao"]["conta"].rstrip(".")}.'
                                              + (" O valor já está corrigido pelo IPCA." if p.get("conta") else ""), motivo) if x)
            elif p.get("conta") and p.get("vale"):
                motivo = " ".join(x for x in (f'{FORA_DO_PRAZO}. Corrigido pelo IPCA de {_escrito(_dinheiro(p["preco"]))} para {_escrito(_dinheiro(p["vale"]))}.', motivo) if x)
            serie.append([n, i["texto"], p.get("descricao") or "", _origem(p), p.get("empresa") or "", _cnpj(p.get("cnpj") or ""), _dia(p["dia"]), p["fonte"], onde_conferir(p), _dinheiro(p["preco"]), "Sim" if p["usa"] else "Não", motivo])
        for e in i.get("consultadas", ()):
            consultadas.append([n, i["texto"], e["empresa"], _cnpj(e["cnpj"] or ""), _dia(e["pedido_em"]) or "Dia não anotado", _dia(e["respondeu_em"]) or "Não respondeu", _escolha(i, e)])
    # a medida que o pedido não diz, a que entrou no valor e quem escolheu, e o valor incerto: o processo mostra o que a tela mostrou
    medidas = [f'Item {n} ({i["texto"]}): {i["escolha"]["frase"]} '
               + ("Ninguém escolheu a medida ainda, e as compras achadas não estão no valor." if i["escolha"].get("pendente") else
                  f'O valor usa {i["escolha"]["escolhida"]}, {"escolhida por quem fez a pesquisa" if i["escolha"]["da_pessoa"] else "como ele pede" if i["escolha"].get("o_pedido_diz") else "a medida mais provável" if i["escolha"].get("provavel") else "a medida da maioria das compras achadas"}.')
               for n, i in enumerate(itens, 1) if i.get("escolha") and not i.get("a_cotar")]
    medidas += [f'Item {n} ({i["texto"]}): {i.get("a_cotar") or i["incerto"]["frase"]}' for n, i in enumerate(itens, 1) if i.get("a_cotar") or i.get("incerto")]
    provisorios = [f'{n} ({i["texto"]})' for n, i in enumerate(itens, 1) if i.get("provisorio") and i["unitario"] is not None]      # quem não passou pela tela não tem a marca
    quadros = [
        ("Objeto e valor estimado", [f'{processo["titulo"]}. {processo["referencia"]}, {processo["secretaria"]}.', " ".join(f for f in (f'Valor estimado da compra: {_escrito(_dinheiro(pesquisa["total"]))}.', fora_do_total(pesquisa["itens"])) if f),
                                     *([f'Preço provisório, porque as compras achadas ainda não foram conferidas: {"item" if len(provisorios) == 1 else "itens"} {", ".join(provisorios)}.'] if provisorios else [])],
         ["Item", "Nome", "Descrição", "Quantidade", "Unidade", "Preços que valem", "Preço de cada um", "Total"], resumo),
        ("Quem fez a pesquisa", [f'{quem}.' + (f" Pesquisa feita em {_escrito(_dia(feita))}." if feita else "")], [], []),
        ("Fontes consultadas", [], ["Fonte", "Preços achados"], [[f, n] for f, n in sorted(fontes.items())]),
        ("Preços coletados", [], ["Item", "Nome", "Produto como foi vendido", "Compra de origem", "Empresa", "CNPJ", "Data", "Fonte", "Onde conferir", "Preço", "Vale", "Motivo"], serie),
        ("Como o valor foi calculado", [METODO, *medidas], [], []),
        ("Justificativas", [] if justificativas else [f"Todos os itens têm {MINIMO} preços ou mais do último ano, e nenhum precisou de justificativa."], ["Item", "Nome", "Justificativa"] if justificativas else [], justificativas),
        ("Memória de cálculo", [], ["Item", "Nome", "Preços que valem, em ordem", "Preço do meio", "Quantidade", "Total"], calculo),
        ("Empresas consultadas", [] if consultadas else ["Nenhuma empresa foi consultada diretamente. Os preços vieram de compras públicas."],
         ["Item", "Nome", "Empresa", "CNPJ", "Pedido mandado em", "Respondeu em", "Por que foi escolhida"] if consultadas else [], consultadas)]
    return {"titulo": f"Pesquisa de preços, {prefeitura}", "quadros": quadros}


def _na_pagina(texto: str) -> str:
    """O texto da célula na página e no que se copia dela. O endereço vira link, em outra aba."""
    return f'<a href="{escape(texto)}" target="_blank" rel="noopener noreferrer">{escape(texto)}</a>' if texto.startswith("https://") else escape(texto)


def _escrito(v: Celula) -> str:
    """O valor como a pessoa lê: dinheiro em reais, data no formato brasileiro e quantidade com vírgula. O que não existe fica em branco, e nunca como a palavra None."""
    if v is None:
        return ""
    if isinstance(v, Decimal):
        return "R$ " + f"{v:,.{2 if v == round(v, 2) else 4}f}".translate(str.maketrans(",.", ".,"))
    if isinstance(v, dt.date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, float):
        return f"{v:,.4f}".rstrip("0").rstrip(".").translate(str.maketrans(",.", ".,"))
    return str(v)


def em_html(doc: dict[str, Any]) -> str:
    saida = f'<h2>{escape(doc["titulo"])}</h2>'
    for n, (titulo, frases, colunas, linhas) in enumerate(doc["quadros"], 1):
        saida += f"<h3>{n}. {escape(titulo)}</h3>" + "".join(f"<p>{escape(f)}</p>" for f in frases)
        if colunas:
            numero = [any(isinstance(l[c], (Decimal, float, int)) for l in linhas) for c in range(len(colunas))]
            classe = [' class="num"' if sim else "" for sim in numero]
            saida += ('<div class="rola"><table border="1"><thead><tr>' + "".join(f"<th{classe[c]}>{escape(t)}</th>" for c, t in enumerate(colunas)) + "</tr></thead><tbody>"
                      + "".join("<tr>" + "".join(f"<td{classe[c]}>{_na_pagina(_escrito(v))}</td>" for c, v in enumerate(l)) + "</tr>" for l in linhas) + "</tbody></table></div>")
    return saida


# ---------------------------------------------------------------------------------------------------------
# A planilha. Cada quadro é uma aba. O número entra como número, para a pessoa poder somar.

_ESTILOS = ('<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="3"><numFmt numFmtId="170" formatCode="&quot;R$&quot;\\ #,##0.00"/><numFmt numFmtId="171" formatCode="dd/mm/yyyy"/><numFmt numFmtId="172" formatCode="&quot;R$&quot;\\ #,##0.0000"/></numFmts>'
            '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font><font><b/><sz val="14"/><name val="Calibri"/></font></fonts>'
            '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF0B3B66"/></patternFill></fill></fills>'
            '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="7">'
            + "".join(f'<xf numFmtId="{fmt}" fontId="{fonte}" fillId="{fundo}" applyNumberFormat="1" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
                      for fmt, fonte, fundo in ((0, 0, 0), (0, 1, 2), (170, 0, 0), (4, 0, 0), (171, 0, 0), (0, 2, 0), (172, 0, 0))) + "</cellXfs></styleSheet>")
_NORMAL, _CABECA, _REAIS, _QUANTIDADE, _DATA, _TITULO, _REAIS_COM_QUATRO_CASAS = range(7)
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_LARGURAS = {"Item": 7, "Nome": 34, "Descrição": 46, "Produto como foi vendido": 46, "Compra de origem": 46, "Onde conferir": 58, "Empresa": 34, "Motivo": 46, "Justificativa": 90, "CNPJ": 20, "Por que foi escolhida": 40,
             "Preços que valem, em ordem": 60, "Fonte": 28}


def _celula(lugar: str, v: Celula, estilo: int | None = None) -> str:
    if isinstance(v, (Decimal, float, int)):
        reais = _REAIS if isinstance(v, Decimal) and v == round(v, 2) else _REAIS_COM_QUATRO_CASAS      # o preço de menos de um real aparece inteiro, como entrou na conta
        s = estilo if estilo is not None else reais if isinstance(v, Decimal) else _QUANTIDADE if isinstance(v, float) and v != int(v) else _NORMAL
        return f'<c r="{lugar}" s="{s}"><v>{int(v) if isinstance(v, float) and v == int(v) else v}</v></c>'
    if isinstance(v, dt.date):
        return f'<c r="{lugar}" s="{_DATA}"><v>{(v - dt.date(1899, 12, 30)).days}</v></c>'
    texto = escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", "" if v is None else str(v))[:32_000], quote=False)
    return f'<c r="{lugar}" s="{estilo or _NORMAL}" t="inlineStr"><is><t xml:space="preserve">{texto}</t></is></c>'


def _aba(titulo: str, frases: list[str], colunas: list[str], linhas: list[list[Celula]]) -> str:
    todas = [([titulo], _TITULO), *(([f], None) for f in frases), *([(colunas, _CABECA)] if colunas else []), *((l, None) for l in linhas)]
    corpo = "".join(f'<row r="{n}">' + "".join(_celula(f"{chr(65 + c)}{n}", v, estilo) for c, v in enumerate(valores)) + "</row>" for n, (valores, estilo) in enumerate(todas, 1))
    larguras = "".join(f'<col min="{c}" max="{c}" width="{_LARGURAS.get(nome, 18)}" customWidth="1"/>' for c, nome in enumerate(colunas, 1)) or '<col min="1" max="1" width="110" customWidth="1"/>'
    # o título e as frases ocupam a largura da tabela, em vez de crescer dentro da primeira coluna
    juntas = "".join(f'<mergeCell ref="A{n}:{chr(64 + len(colunas))}{n}"/>' for n in range(1, len(frases) + 2)) if len(colunas) > 1 else ""
    return (f'{_XML}<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cols>{larguras}</cols><sheetData>{corpo}</sheetData>'
            + (f'<mergeCells count="{len(frases) + 1}">{juntas}</mergeCells>' if juntas else "") + "</worksheet>")


def em_planilha(doc: dict[str, Any]) -> bytes:
    abas = [(titulo, _aba(titulo, frases, colunas, linhas)) for titulo, frases, colunas, linhas in doc["quadros"]]
    tipo = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    arquivos = {
        "[Content_Types].xml": f'{_XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               f'<Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="{tipo}.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="{tipo}.styles+xml"/>'
                               + "".join(f'<Override PartName="/xl/worksheets/sheet{n}.xml" ContentType="{tipo}.worksheet+xml"/>' for n in range(1, len(abas) + 1)) + "</Types>",
        "_rels/.rels": f'{_XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'{_XML}<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{rel}"><sheets>'
                           + "".join(f'<sheet name="{escape(t[:31])}" sheetId="{n}" r:id="rId{n}"/>' for n, (t, _) in enumerate(abas, 1)) + "</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": f'{_XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                      + "".join(f'<Relationship Id="rId{n}" Type="{rel}/worksheet" Target="worksheets/sheet{n}.xml"/>' for n in range(1, len(abas) + 1))
                                      + f'<Relationship Id="rId{len(abas) + 1}" Type="{rel}/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": _XML + _ESTILOS, **{f"xl/worksheets/sheet{n}.xml": x for n, (_, x) in enumerate(abas, 1)}}
    guarda = io.BytesIO()
    with zipfile.ZipFile(guarda, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, texto in arquivos.items():
            z.writestr(zipfile.ZipInfo(nome, (2026, 1, 1, 0, 0, 0)), texto.encode("utf-8"), zipfile.ZIP_DEFLATED)
    return guarda.getvalue()
