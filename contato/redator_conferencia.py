"""A conferência do redator, feita só por programa: o que não pode passar da compra antiga, o que a lei pede e a forma do texto.

Para que serve: nenhum documento sai com número, ano, data, nome, contrato, lugar ou quantidade da compra que serviu de modelo, e cada
exigência da lei é procurada no texto, com o artigo e o lugar em que está. Nada aqui pergunta a um modelo de linguagem.
Entrada: o texto de cada parte escrita, o que o pedido diz (os fatos), o texto da compra antiga e a lista de contato/exigencias_da_compra.py.
O que acontece:
1- mascarar() tira do texto antigo os números, datas, valores, contratos, contatos, endereços e assinaturas ANTES de o modelo ler. O que ele não vê
   ele não copia. Só ficam as citações de lei.
2- problemas() confere o texto escrito: todo número precisa estar nos fatos, no texto fixo de Contagem ou na lei, e nenhum nome próprio, endereço
   ou secretaria da compra antiga pode aparecer. O número escrito por extenso com unidade ("dez dias") conta como número, e o campo a preencher tem de dizer o que falta.
3- limpar() é a última barreira: o que sobrou depois das reescritas vira [FALTA: ...] na marra, e o documento nunca sai com o vazamento.
4- por_parte() diz o que cada parte tem de responder pela lei. Quem confere se ela respondeu é a leitura (contato/redator_leitura.py), e não a palavra.
Quem usa: contato/redator.py. Como se prova: tests/test_redator_conferencia.py.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from contato import modelo_de_documento, redator_fala

FALTA = re.compile(r"\[FALTA:[^\]\n]{2,300}\]")
# Os números que a lei fixa e que o texto pode dizer sem estarem no pedido, com a unidade em que ela os diz e o artigo.
NUMEROS_DA_LEI = {
    (25, "%"): "Lei 14.133/2021, art. 125 (acréscimo ou supressão) e LC 123/2006, art. 48, III (cota reservada)",
    (50, "%"): "Lei 14.133/2021, art. 125 (reforma de edifício ou de equipamento)",
    (10, "%"): "LC 123/2006, art. 44, § 1º (empate ficto)", (5, "%"): "LC 123/2006, art. 44, § 2º (empate no pregão)",
    (5, "ano"): "Lei 14.133/2021, arts. 105 e 106", (10, "ano"): "Lei 14.133/2021, art. 107 (prorrogação decenal)",
    (80000, "R$"): "LC 123/2006, art. 48, I (exclusividade para micro e pequena empresa)",
}
LEIS_CONHECIDAS = frozenset({
    "14133", "123", "13709", "12305", "12846", "8078", "4320", "101", "12527", "10406", "8429", "9605", "6938", "12187", "11462", "8666",
    "832", "847", "902", "973", "361", "65", "147", "13146", "10741", "8069", "5452", "6514", "7746", "14026", "11445", "9503"})
_LEI = re.compile(
    r"(?i)\b(?:lei|leis|decreto|decretos|decreto-lei|instru[cç][aã]o\s+normativa|in|portaria|resolu[cç][aã]o|s[uú]mula|ac[oó]rd[aã]o|emenda|"
    r"constitui[cç][aã]o)\b(?:\s+(?:municipal|federal|estadual|complementar|normativa|constitucional|seges(?:/\w+)?|conjunta|n[º°o.]*|n\.\s*º|da\s+rep[uú]blica|de))*"
    r"\s*(\d[\d.]*)(?:\s*[/,]?\s*(?:de\s+)?(?:\d{1,2}[º°]?\s+de\s+\w+\s+de\s+)?((?:19|20)\d\d))?")
_ARTIGO = re.compile(r"(?i)\b(?:arts?\.?|artigos?|incisos?|inc\.|al[ií]neas?|§+|par[aá]grafos?|cap[ií]tulo|se[cç][aã]o|subitens?|itens?|item|cl[aá]usulas?|"
                     r"anexos?|parte|etapa|fase|lote|quadro|tabela)\s*(?:n[º°o.]*\s*)?\d[\d.]*[º°ªa]?(?:\s*(?:,|e|a|ao|ou)\s*(?:§\s*)?\d[\d.]*[º°ª]?)*(?:-[A-Z])?")
_NUMERO = re.compile(r"(?<![\w\[])\d[\d.]*(?:,\d+)?(?![\w])")
_DATA = re.compile(r"\b\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)?\d\d\b|\b\d{1,2}[º°]?\s+de\s+(?:janeiro|fevereiro|mar[cç]o|abril|maio|junho|julho|agosto|setembro|"
                   r"outubro|novembro|dezembro)(?:\s+de\s+(?:19|20)\d\d)?\b", re.IGNORECASE)
_CODIGO = re.compile(r"(?<![\d.])\d{1,10}(?:\.\d{1,10}){3,}(?![\d.]*\d)(?!-\d)")          # dotação e natureza da despesa: 10.302.0021.2120.3.3.90.34.00 não é a data 3.3.90 com um 34 sobrando
_NUMERO_DE_PROCESSO = re.compile(r"\b\d{1,6}\s*/\s*(?:19|20)\d\d\b")
_CONTATO = re.compile(r"[\w.\-]+@[\w\-]+\.[\w.\-]+|\(\s*\d\d\s*\)\s*\d{4,5}-?\d{4}|\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
_NORMA_TECNICA = re.compile(r"\b(?:ABNT\s*)?(?:NBR|ISO|IEC|ASTM|NR|INMETRO)(?:[\s/]*(?:NBR|ISO|IEC|n[º°o.]*))*[\s-]*\d[\d.:-]*", re.IGNORECASE)
_ENDERECO = re.compile(r"(?i:\b(?:rua|avenida|av\.|pra[cç]a|rodovia|alameda|travessa|estrada))\s+(?:(?:de|da|do|das|dos|e)\s+)?[A-ZÀ-Ý][\wÀ-ÿ'.]+(?:\s+(?:de|da|do|das|dos|e|[A-ZÀ-Ý][\wÀ-ÿ'.]+))*"
                       r"(?:\s*,\s*(?:n[º°o.]*\s*)?\d[\d.]*)?")
_NOME = re.compile(r"\b[A-ZÀ-Ý][A-Za-zÀ-ÿ']+(?:\s+(?:de|da|do|das|dos|e)\s+[A-ZÀ-Ý][A-Za-zÀ-ÿ']+|\s+[A-ZÀ-Ý][A-Za-zÀ-ÿ']+)+")
_SECRETARIA = re.compile(r"\b(?i:secretaria(?:\s+municipal)?(?:\s+adjunta)?|subsecretaria|superintend[eê]ncia|diretoria|coordenadoria)\s+(?:de|da|do|das|dos)\s+"
                         r"[A-ZÀ-Ý][\wÀ-ÿ]+(?:(?:\s*,\s*|\s+e\s+|\s+(?:de|da|do|das|dos)\s+|\s+)[A-ZÀ-Ý][\wÀ-ÿ]+)*")
_POR_EXTENSO = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11,
                "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15, "dezesseis": 16, "dezoito": 18, "vinte": 20, "trinta": 30, "quarenta": 40,
                "quarenta e cinco": 45, "cinquenta": 50, "sessenta": 60, "noventa": 90, "cem": 100, "cento e vinte": 120, "cento e oitenta": 180, "mil": 1000}
_UNIDADES = (r"dias?|horas?|minutos?|meses|m[eê]s|anos?|semanas?|unidades?|pe[cç]as?|caixas?|pacotes?|kits?|pares|litros?|quilos?|kg|g|km|metros?|m2|m²|cm|mm|"
             r"pessoas?|servidores|alunos?|pacientes?|fam[ií]lias|vagas|postos|visitas|vezes|parcelas|por\s+cento|%")
_EXTENSO = re.compile(r"\b(" + "|".join(sorted((k.replace(" ", r"\s+") for k in _POR_EXTENSO), key=len, reverse=True)) + r")\s+(?:\(\d+\)\s*)?"
                      r"(" + _UNIDADES + r")(?!\w)")
_COM_UNIDADE = re.compile(r"(\d[\d.]*(?:,\d+)?)\s*(?:\([^)]{2,40}\)\s*)?(" + _UNIDADES + r")(?!\w)", re.IGNORECASE)
_FORMA = (
    (re.compile(r"\*\*|^#{1,6}\s|```|^\s*\|", re.MULTILINE), "marca de formatação que não existe na tela"),
    (re.compile(r"\[(?:n|data|valor|nome|contrato|contato|endere[cç]o|assinatura)\]"), "marca do texto antigo que ficou no texto novo"),
    (re.compile(r"_{3,}|\bX{2,}\b|\.{4,}|\(\s*\.\.\.\s*\)|<[^>\n]{2,60}>|\{\{?\w+\}?\}"), "lacuna sem dizer o que falta"),
    (redator_fala.INTERNA, "o texto fala do jeito como foi escrito"),
)

_SEM_NOME = re.compile(r"(?i)\[FALTA:\s*(?:(?:o|a|os|as|um|uma)\s+)?(?:texto|n[uú]mero|data|hora|hor[aá]rio|valor|nome|e-?mail|telefone|matr[ií]cula|cargo|cpf|prazo|percentual|dados?|quantidade|"
                       r"informa[cç](?:[aã]o|[oõ]es)|n[º°.]|\.{2,})(?:\s+(?:cert[oa]|corret[oa]))?\s*[.\]]")


def simples(texto: str) -> str:
    """Sem acento, em minúscula e com um espaço só: a forma em que dois textos se comparam."""
    sem = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sem).strip().lower()


def valor(bruto: str) -> float | None:
    """O número escrito à brasileira: 1.000 é mil, e 1.000,50 é mil e cinquenta centésimos."""
    limpo = bruto.strip(" .")
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", limpo):
        limpo = limpo.replace(".", "")
    try:
        return float(limpo)
    except ValueError:
        return None


@dataclass(frozen=True)
class Problema:
    tipo: str      # numero, nome, lugar, contato, norma ou forma
    trecho: str
    porque: str


def _da_lei(v: float, texto: str, inicio: int, fim: int) -> bool:
    """O número é um dos que a lei fixa, na unidade em que ela o diz."""
    depois, antes = texto[fim:fim + 30].lower().lstrip(), texto[max(0, inicio - 4):inicio]
    depois = re.sub(r"^\([^)]{2,30}\)\s*", "", depois)
    unidade = "R$" if "R$" in antes else "%" if depois.startswith(("%", "por cento")) else "ano" if re.match(r"\(?anos?\b", depois) else ""
    return (int(v), unidade) in NUMEROS_DA_LEI and v == int(v)


def _tapar(texto: str, *padroes: re.Pattern) -> str:
    """O mesmo texto com o que os padrões acham trocado por espaços, para as posições não mudarem."""
    for padrao in padroes:
        texto = padrao.sub(lambda m: " " * len(m.group(0)), texto)
    return texto


def _leis_desconhecidas(texto: str) -> list[str]:
    return [m.group(0) for m in _LEI.finditer(texto) if re.sub(r"\D", "", m.group(1)) not in LEIS_CONHECIDAS and len(re.sub(r"\D", "", m.group(1))) > 1]


@lru_cache(maxsize=1)
def _nomes_genericos() -> frozenset[str]:
    """Os nomes próprios que estão nos modelos de Contagem (títulos e frases fixas): são da prefeitura, e não de uma compra."""
    achados: set[str] = set()
    for m in modelo_de_documento.carregar()["modelos"]:
        textos = [m["nome"], *(f["texto"] for f in m["abertura"]["frases"])]
        for s in m["secoes"]:
            textos += [s["titulo"], *(t["titulo"] for t in s["titulos_vistos"]), *(f["texto"] for f in s["frases"])]
        for t in textos:
            achados.update(simples(n.group(0)) for n in _NOME.finditer(t))
    return frozenset(achados | {simples(n) for n in (
        "Município de Contagem", "Prefeitura Municipal de Contagem", "Prefeitura de Contagem", "Administração Pública", "Estudo Técnico Preliminar", "Termo de Referência",
        "Plano de Contratações Anual", "Plano Anual de Contratações", "Sistema de Registro de Preços", "Ata de Registro de Preços", "Pregão Eletrônico", "Diário Oficial",
        "Portal Nacional de Contratações Públicas", "Minas Gerais", "Estado de Minas Gerais", "Nota Fiscal", "Ordem de Fornecimento", "Ordem de Serviço", "Tribunal de Contas",
        "Lei Complementar", "Lei Federal", "Decreto Municipal", "Lei Geral de Proteção de Dados", "Código de Defesa do Consumidor", "Poder Público", "Microempresas e Empresas de Pequeno Porte",
        "Mapa de Riscos", "Levantamento de Mercado", "Sistema Único de Saúde", "Atenção Primária", "Guarda Civil", "Defesa Civil", "Secretaria Requisitante", "Setor de Compras")})


@dataclass
class Fatos:
    """O que o texto novo pode dizer: o pedido, o que o sistema sugeriu, o texto fixo de Contagem e o ano da escrita."""
    textos: list[str]
    ano: int
    numeros: set[float] = field(default_factory=set)
    corrido: str = ""

    def __post_init__(self) -> None:
        self.corrido = simples(" \n ".join(self.textos))
        for t in self.textos:
            self.numeros.update(v for v in (valor(m.group(0)) for m in _NUMERO.finditer(_tapar(t, _LEI))) if v is not None)
            self.numeros.update(float(_POR_EXTENSO[re.sub(r"\s+", " ", m.group(1))]) for m in _EXTENSO.finditer(simples(t)))
        self.numeros.update((float(self.ano), float(self.ano + 1)))

    def tem(self, trecho: str) -> bool:
        return simples(trecho) in self.corrido


def _nomes_do_antigo(antigo: str) -> set[str]:
    """Os nomes próprios da compra antiga que não são da prefeitura: pessoas, empresas, bairros, escolas. Os de uma palavra só ficam de fora."""
    genericos = _nomes_genericos()
    return {s for s in (simples(m.group(0)) for m in _NOME.finditer(antigo)) if s not in genericos and len(s) > 7}


@dataclass
class Antigo:
    """O que a compra que serviu de modelo tem de só dela."""
    texto: str
    nomes: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.nomes = _nomes_do_antigo(self.texto) if self.texto else set()


def mascarar(texto: str) -> str:
    """O texto da compra antiga sem o que é só dela. As citações de lei ficam, e todo outro número sai."""
    linhas = []
    for linha in texto.replace("\x00", "").split("\n"):
        if re.search(r"(?i)matr[ií]cula|assinad[oa]\s+(?:eletr|digital)|\bcpf\b|elaborad[oa]\s+por|respons[aá]vel\s*(?:t[eé]cnico|pela\s+elabora[cç][aã]o)?\s*:", linha):
            linhas.append("[assinatura]")
            continue
        guardadas: list[str] = []

        def guardar(m: re.Match, onde: list[str] = guardadas) -> str:
            onde.append(m.group(0))
            return f"\x01{chr(0xE000 + len(onde) - 1)}\x01"
        linha = _CONTATO.sub("[contato]", linha)
        linha = _NOME.sub(lambda m, l=linha: "[nome]" if simples(m.group(0)) not in _nomes_genericos()
                          and re.search(r"(?i)\b(?:fisca(?:l|is)|gestor(?:a|es)?|servidor(?:a|es)?|sra?\.|dra?\.|titular|suplente|secret[aá]ri[oa]|diretora?)\b[^.;]{0,40}$", l[:m.start()]) else m.group(0), linha)
        linha = _LEI.sub(lambda m: guardar(m) if re.sub(r"\D", "", m.group(1)) in LEIS_CONHECIDAS else "[n]", linha)
        linha = re.sub(r"(?i)\b(?:art\.|artigos?|incisos?|§)\s*\d+[º°]?(?:-[A-Z])?", guardar, linha)
        linha = _ENDERECO.sub("[endereço]", linha)
        linha = re.sub(r"R\$\s*[\d.,]+", "[valor]", _DATA.sub("[data]", linha))
        linha = _NUMERO_DE_PROCESSO.sub("[contrato]", linha)
        linha = re.sub(r"\d[\d.,:/-]*", "[n]", linha)
        linhas.append(re.sub(r"\x01(.)\x01", lambda m, g=guardadas: g[ord(m.group(1)) - 0xE000], linha))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"(?:\[n\][\s,;]*){3,}", "[n] ", "\n".join(linhas)))


def sem_pessoas(texto: str) -> str:
    """O texto da compra antiga para a ficha: sem assinatura, contato, endereço, data nem valor, mas com as medidas, os prazos e as normas."""
    linhas = [l for l in texto.replace("\x00", "").split("\n") if not re.search(r"(?i)matr[ií]cula|assinad[oa]|\bcpf\b|elaborad[oa]\s+por|respons[aá]vel", l)]
    return "\n".join(re.sub(r"R\$\s*[\d.,]+", "[valor]", _DATA.sub("[data]", _ENDERECO.sub("[endereço]", _CONTATO.sub("[contato]", l)))) for l in linhas)


def problemas(texto: str, fatos: Fatos, antigo: Antigo | None = None) -> list[Problema]:
    """Tudo o que o texto escrito não pode ter, com o trecho e o porquê. Lista vazia quer dizer que passou."""
    achados: list[Problema] = []
    corpo = FALTA.sub(lambda m: " " * len(m.group(0)), texto)

    def achar(tipo: str, trecho: str, porque: str) -> None:
        trecho = re.sub(r"\s+", " ", trecho).strip()
        if trecho and all((p.tipo, p.trecho) != (tipo, trecho) for p in achados):
            achados.append(Problema(tipo, trecho, porque))
    for padrao, porque in _FORMA:
        for m in padrao.finditer(corpo):
            achar("forma", m.group(0), porque)
    for m in _SEM_NOME.finditer(texto):
        achar("campo", m.group(0), "campo que não diz o que falta")
    for m in _CONTATO.finditer(corpo):
        if not fatos.tem(m.group(0)):
            achar("contato", m.group(0), "contato, CPF ou CNPJ que não está no pedido")
    for m in _NORMA_TECNICA.finditer(corpo):
        if not fatos.tem(m.group(0)):
            achar("norma", m.group(0), "número de norma técnica que ninguém conferiu")
    for lei in _leis_desconhecidas(corpo):
        if not fatos.tem(lei):
            achar("norma", lei, "lei ou decreto fora da lista conferida")
    for m in _ENDERECO.finditer(corpo):
        if not fatos.tem(m.group(0)):
            achar("lugar", m.group(0), "endereço que não está no pedido")
    for m in _SECRETARIA.finditer(corpo):
        s = simples(m.group(0))
        if not fatos.tem(m.group(0)) and s not in _nomes_genericos() and (antigo is not None and s in simples(antigo.texto)):
            achar("nome", m.group(0), "secretaria ou setor da compra que serviu de modelo")
    if antigo is not None and antigo.nomes:
        for m in _NOME.finditer(corpo):
            s = simples(m.group(0))
            if s in antigo.nomes and not fatos.tem(s):
                achar("nome", m.group(0), "nome próprio que só existe na compra que serviu de modelo")
    # números: primeiro as datas e os números de processo inteiros, depois cada número que sobra fora das citações de lei e de item
    limpo = _tapar(corpo, _LEI, _NORMA_TECNICA, _CONTATO)
    for m in _CODIGO.finditer(limpo):
        if not fatos.tem(m.group(0)):
            achar("numero", m.group(0), "dotação ou código da despesa que não está no pedido")
    limpo = _tapar(limpo, _CODIGO)
    for padrao, porque in ((_DATA, "data que não está no pedido"), (_NUMERO_DE_PROCESSO, "número de processo, contrato ou ata que não está no pedido")):
        for m in padrao.finditer(limpo):
            if not fatos.tem(m.group(0)):
                achar("numero", m.group(0), porque)
        limpo = _tapar(limpo, padrao)
    com_unidade = {m.start(1) for m in _COM_UNIDADE.finditer(limpo)}
    limpo = _tapar(limpo, _ARTIGO)
    for m in _NUMERO.finditer(limpo):
        v = valor(m.group(0))
        if v is None or v in fatos.numeros or _da_lei(v, limpo, m.start(), m.end()) or (v < 10 and v == int(v) and m.start() not in com_unidade):
            continue
        fim = min(len(limpo), m.end() + 18)
        achar("numero", limpo[m.start():fim].split("\n")[0], "número que não está no pedido, no texto fixo de Contagem nem na lei")
    corrido = simples(limpo)
    for m in _EXTENSO.finditer(corrido):
        v = float(_POR_EXTENSO[re.sub(r"\s+", " ", m.group(1))])
        if v > 1 and v not in fatos.numeros and not _da_lei(v, corrido, m.start(1), m.end(1)):
            achar("numero", m.group(0), "número por extenso que não está no pedido, no texto fixo de Contagem nem na lei")
    return achados


_O_QUE_FALTA = {"nome": "o nome", "lugar": "o endereço", "contato": "o contato", "norma": "a norma", "campo": "o dado"}


def _campo(texto: str, inicio: int, fim: int, tipo: str) -> str:
    """O campo que entra no lugar do que saiu, com o nome tirado das palavras em volta: [FALTA: quantos dias úteis em "substituir o item recusado em até"]."""
    antes = re.sub(r"\s+", " ", FALTA.sub(" ", re.split(r"[.;:\n\]]\s", texto[:inicio])[-1])).strip(" ([,-\"")
    antes = " ".join(antes.replace("[", "").replace('"', "").split()[-7:])
    if tipo == "numero":
        unidade = re.match(r"\s*(?:\([^)]{2,40}\)\s*)?(" + _UNIDADES + r")(\s+(?:úteis|corridos))?(?!\w)", texto[fim:], re.IGNORECASE)
        depois = "o percentual" if unidade and unidade.group(1) in ("%", "por cento") else f"quantos {unidade.group(1)}{unidade.group(2) or ''}" if unidade else "o número"
        if unidade and re.match(r"(?i)(?:horas?|unidades?|pe[cç]as?|caixas?|pessoas?|semanas?|vagas|visitas|vezes|parcelas|fam)", unidade.group(1)):
            depois = depois.replace("quantos", "quantas")
    else:
        depois = _O_QUE_FALTA.get(tipo, "o dado")
    return f'[FALTA: {depois} em "{antes}"]' if antes else f"[FALTA: {depois} que falta nesta linha]"


def limpar(texto: str, fatos: Fatos, antigo: Antigo | None = None) -> tuple[str, list[Problema]]:
    """Tira na marra o que sobrou depois das correções, e devolve o que foi trocado. O campo que entra diz o que falta. Depois daqui problemas() não acha mais nada."""
    trocados: list[Problema] = []
    for _ in range(6):
        achados = problemas(texto, fatos, antigo)
        if not achados:
            break
        for p in achados:
            padrao = re.compile(r"\s+".join(re.escape(x) for x in p.trecho.split()))
            if p.tipo == "forma":
                novo = re.sub(r"\*\*|```", "", texto) if p.trecho in ("**", "```") else padrao.sub("", texto)
            else:
                if p.tipo == "numero" and re.match(r"[\d.,]+", p.trecho):
                    numero = re.match(r"[\d.,]*\d(?:\s*/\s*\d+)*", p.trecho).group(0)  # type: ignore[union-attr]
                    padrao = re.compile(r"(?<![\w.,/\[])" + re.escape(numero) + r"(?![\w/])(?:\s*\([a-zà-ÿ ]{2,40}\))?")
                elif not padrao.search(texto):   # o trecho veio da forma simples (sem acento): procura palavra por palavra, sem ligar para o acento
                    padrao = re.compile(r"\s+".join(r"\w*" if len(x) < 2 else "".join(f"[{re.escape(c)}{re.escape(c.upper())}àáâãéêíóôõúüçÀÁÂÃÉÊÍÓÔÕÚÜÇ]" for c in x) for x in p.trecho.split()))
                novo = texto
                for m in reversed(list(padrao.finditer(texto))):
                    if p.tipo != "campo" and any(f.start() <= m.start() < f.end() for f in FALTA.finditer(novo)):
                        continue
                    novo = novo[:m.start()] + _campo(novo, m.start(), m.end(), p.tipo) + ("" if p.trecho.endswith("]") or p.tipo != "campo" else " ") + novo[m.end():]
            if novo != texto:
                texto = novo
                trocados.append(p)
    return texto, trocados


# --- as exigências da lei ---------------------------------------------------------------------------------------------------------------------------

# Para cada dispositivo, as seções que respondem por ele e as palavras que o parágrafo tem de dizer. O fim da chave é a parte que se compara.
_REGRAS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    # estudo técnico: art. 18, § 1º, da Lei 14.133 e art. 6º do Decreto 832/2023, inciso por inciso
    (r"(?:art-18-par1|art-6)-i-estudo", ("necessidade", "introducao"), r"necessidade|problema"),
    (r"art-18-i-estudo", ("necessidade", "resultados"), r"interesse publico|populacao|cidad|servico publico|atendimento"),
    (r"(?:art-18-par1|art-6)-ii-estudo", ("alinhamento_ao_plano_anual",), r"plano (?:anual )?de contratac|plano anual"),
    (r"(?:art-18-par1|art-6)-iii-estudo", ("requisitos",), r"requisit"),
    (r"(?:art-18-par1|art-6)-iv-estudo", ("quantidades",), r"quantidade|quantitativ|memoria de calculo"),
    (r"(?:art-18-par1|art-6)-v-estudo|art-6-par2-estudo", ("levantamento_de_mercado",), r"alternativa|solucoes|opcoes|opcao"),
    (r"(?:art-18-par1|art-6)-vi-estudo", ("valor_estimado",), r"valor|preco|estimativa"),
    (r"(?:art-18-par1|art-6)-vii-estudo", ("solucao",), r"solucao"),
    (r"(?:art-18-par1|art-6)-viii-estudo", ("parcelamento",), r"parcel|por item|lote|itens"),
    (r"(?:art-18-par1|art-6)-ix-estudo", ("resultados",), r"resultado|economi|eficien|melhor"),
    (r"(?:art-18-par1|art-6)-x-estudo|art-8-par3-estudo", ("providencias",), r"providenc|capacit|fiscal|designa"),
    (r"(?:art-18-par1|art-6)-xi-estudo", ("contratacoes_correlatas",), r"correlat|interdepend"),
    (r"(?:art-18-par1|art-6)-xii-estudo", ("impactos_ambientais",), r"ambient|residuo|descarte|sustentab"),
    (r"(?:art-18-par1|art-6)-xiii-estudo|art-18-par1-estudo|art-6-caput-estudo", ("viabilidade",), r"viavel|viabilidade|adequad"),
    (r"art-18-par3-estudo", ("requisitos", "solucao"), r"desempenho|qualidade"),
    (r"art-44-caput-estudo|art-6-par3-estudo", ("levantamento_de_mercado",), r"locac|alug"),
    # termo de referência: art. 6º, XXIII, e art. 40, § 1º, da Lei 14.133
    (r"xxiii-a-termo|art-18-ii-termo", ("objeto",), r"objeto|aquisicao|contratacao|fornecimento|prestacao"),
    (r"xxiii-b-termo", ("justificativa", "objeto", "solucao"), r"estudo tecnico"),
    (r"xxiii-c-termo", ("solucao", "requisitos", "justificativa"), r"solucao|ciclo de vida|vida util"),
    (r"xxiii-d-termo", ("requisitos", "especificacoes"), r"requisit|exig|dever"),
    (r"xxiii-e-termo", ("execucao", "local_e_condicoes_de_entrega", "prazos_de_execucao_e_vigencia_do_contrato", "requisitos"), r"entrega|execu|inicio|prazo"),
    (r"xxiii-f-termo", ("gestao_e_fiscalizacao", "medicao_e_pagamento"), r"fiscal|gestor|acompanh"),
    (r"xxiii-g-termo", ("medicao_e_pagamento", "gestao_e_fiscalizacao", "execucao"), r"pagamento|medicao|liquidac"),
    (r"xxiii-h-termo", ("selecao_do_fornecedor", "documentos_de_habilitacao", "proposta_de_precos"), r"julgamento|selec|menor preco|criterio|habilitac"),
    (r"xxiii-i-termo", ("valor_estimado", "formacao_do_orcamento", "proposta_de_precos"), r"valor|preco"),
    (r"xxiii-j-termo", ("orcamento",), r"dotac|orcament"),
    (r"art-40-par1-i-termo", ("requisitos", "especificacoes", "objeto"), r"qualidade|desempenho|durab|resist|compativ|seguranca"),
    (r"art-40-par1-ii-termo", ("execucao", "local_e_condicoes_de_entrega", "gestao_e_fiscalizacao"), r"entrega|recebimento"),
    (r"art-40-par1-iii-termo", ("garantia_do_objeto", "requisitos", "execucao", "obrigacoes"), r"garantia|assistencia|manutenc|substitui"),
    (r"art-11-caput-termo", ("formacao_do_orcamento", "valor_estimado", "orcamento"), r"orcament|planilha"),
)
# As que valem para o documento inteiro, e a conta que o programa faz para cada uma.
_INTEIRAS = (r"art-18-par2-estudo|art-6-par1-estudo", r"art-10-(?:caput|paru-i{1,3})-estudo", r"art-12-ii-termo")
_JUSTIFICATIVAS = ("necessidade", "levantamento_de_mercado", "solucao", "parcelamento", "resultados", "justificativa", "viabilidade")


def vale_para(exigencia: Mapping[str, Any], *, natureza: str) -> bool:
    """Se a exigência se aplica a esta compra. As que dependem de escolha que ninguém fez (técnica e preço, mão de obra local) ficam de fora."""
    chave, quando = exigencia["chave"], exigencia["quando_se_aplica"]
    if quando == "sempre" or re.search("|".join(_INTEIRAS), chave) or "art-8-par3" in chave:
        return True
    if exigencia["norma"] not in ("lei", "decreto"):
        return True
    if re.search(r"art-18-par3|art-11-caput", chave):
        return natureza == "obra"
    if re.search(r"art-40-par1|art-44-caput|art-6-par3", chave):
        return natureza == "material"
    return False


_COMUNS = frozenset(["contratacao", "contrato", "licitacao", "documento", "quando", "quanto", "exigencia", "estabelece", "justifica", "apresenta", "prefeitura", "administracao", "empresa", "servico", "servicos"])


def _pelas_palavras(partes: Sequence[Mapping[str, Any]], exigencia: str) -> dict[str, Any] | None:
    """Para as exigências dos tribunais: o parágrafo que diz a maior parte das palavras de conteúdo da regra."""
    radicais = {p[:6] for p in re.findall(r"[a-z]{6,}", simples(exigencia)) if p not in _COMUNS}
    melhor, nota = None, 0.0
    for parte in partes:
        for n, paragrafo in enumerate((p for p in re.split(r"\n\s*\n", parte.get("texto") or "") if p.strip()), start=1):
            ditas = {p[:6] for p in re.findall(r"[a-z]{6,}", simples(paragrafo))}
            parecida = len(radicais & ditas) / len(radicais) if radicais else 0.0
            if parecida > nota:
                melhor, nota = {"ordem": parte["ordem"], "titulo": parte["titulo"], "paragrafo": n, "trecho": re.sub(r"\s+", " ", paragrafo).strip()[:160]}, parecida
    return melhor if nota >= 0.6 else None


def fonte_da_lei(e: Mapping[str, Any]) -> str:
    if e["norma"] in ("lei", "decreto"):
        numero = f"{e['numero']:,}".replace(",", ".") if e["numero"] >= 1000 else str(e["numero"])
        nome = "Lei" if e["norma"] == "lei" else "Decreto Municipal"
        return f"{nome} {numero}/{e['ano']}, {e['artigo']}, {e['dispositivo']}" if e.get("artigo") else f"{nome} {numero}/{e['ano']}, {e['dispositivo']}"
    return f"{e.get('tribunal') or 'Tribunal de Contas'}, {e['dispositivo']}"


def _de_justificar(chave: str) -> bool:
    return "art-10-" in chave


CONCRETA = ("A justificativa desta parte explica o motivo concreto deste caso: não só cita ou repete a norma, não usa conceito vago (interesse público, eficiência, qualidade) sem dizer "
            "o que ele quer dizer aqui, e não serviria para qualquer outra compra.")


def por_parte(partes: Sequence[Mapping[str, Any]], todas: Sequence[Mapping[str, Any]], lista: Sequence[Mapping[str, Any]], *, natureza: str) -> list[dict[str, Any]]:
    """O que cada uma das `partes` tem de responder, para a leitura conferir: {"id", "ordem", "texto", "opcional", "itens": [{"id", "texto", "fonte"}]}. A lei e o decreto
    que pedem a mesma coisa viram uma pergunta só. `todas` são as partes do documento inteiro, que dizem qual seção responde quando a primeira não existe. A dos tribunais
    entra como opcional, só na parte que tem as palavras dela: a leitura confirma ou ela fica fora do relatório."""
    existem, desta = {p["chave"]: p["ordem"] for p in reversed(todas)}, {p["ordem"]: p for p in partes}
    grupos: dict[str, dict[str, Any]] = {}

    def juntar(chave: str, ordem: int, texto: str, e: Mapping[str, Any], opcional: bool = False) -> None:
        g = grupos.setdefault(chave, {"id": chave, "ordem": ordem, "texto": texto, "opcional": opcional, "itens": []})
        g["texto"] = max(g["texto"], texto, key=len)
        g["itens"].append({"id": e["chave"], "texto": e["exigencia"], "fonte": fonte_da_lei(e)})
    for e in lista:
        if not vale_para(e, natureza=natureza):
            continue
        if e["norma"] not in ("lei", "decreto"):
            onde = _pelas_palavras(partes, e["exigencia"])
            if onde:
                juntar(e["chave"], onde["ordem"], e["exigencia"], e, True)
        elif _de_justificar(e["chave"]):
            for ordem, p in desta.items():
                if p["chave"] in _JUSTIFICATIVAS:
                    juntar(f"concreta-{ordem}", ordem, CONCRETA, e)
        elif not any(re.search(x, e["chave"]) for x in _INTEIRAS):
            regra = next(((n, secoes) for n, (padrao, secoes, _) in enumerate(_REGRAS) if re.search(padrao, e["chave"])), None)
            ordem = next((existem[s] for s in regra[1] if s in existem), None) if regra else None
            if ordem in desta:
                juntar(f"regra-{regra[0]}-{ordem}", ordem, e["exigencia"], e)  # type: ignore[index,arg-type]
    return list(grupos.values())


def do_documento_inteiro(partes: Sequence[Mapping[str, Any]], lista: Sequence[Mapping[str, Any]], cumpridas: Iterable[str], *, natureza: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(cumpridas, faltando) das que o programa sabe responder sozinho: a que manda justificar o elemento ausente vale quando nenhum falta, e a que ficou sem parte que
    responda por ela falta. `cumpridas` são as que a leitura confirmou."""
    feitas, boas, faltando = set(cumpridas), [], []
    for e in lista:
        if e["norma"] not in ("lei", "decreto") or e["chave"] in feitas or not vale_para(e, natureza=natureza):
            continue
        item = {"id": e["chave"], "texto": e["exigencia"], "fonte": fonte_da_lei(e)}
        (boas if any(re.search(x, e["chave"]) for x in _INTEIRAS) and not _de_justificar(e["chave"]) else faltando).append(item)
    if faltando:                # o elemento que falta também derruba a que manda ter todos
        return [], faltando + boas
    alvo = next((p for p in partes if p["chave"] in ("viabilidade", "objeto")), None)
    return [{**b, "onde": {"ordem": alvo["ordem"], "titulo": alvo["titulo"], "paragrafo": 1}} for b in boas] if alvo else [], []
