"""A secretaria de cada linha do plano anual, lida do PDF que o órgão publica (passo 12 do sistema 1, item 8 do cartão), 18/12/2026.

Entrada: o texto do PDF do plano anual extraído com `pdftotext -layout` (uma linha de texto por linha de página, as colunas no
lugar em que o PDF as põe), e as linhas do plano que o leitor do portal federal gravou (contato/plano_anual.py): número do
item, descrição, quantidade, valor unitário, valor total e, em só parte delas, a unidade requisitante.
O que acontece:
1- ler_linhas: o PDF traz, na seção "Detalhamento do Plano", um bloco por item e, dentro dele, uma linha por pedido (DFD) com o
   nome da unidade demandante (que quebra em 2 a 5 linhas de texto), o número do DFD, a descrição, a quantidade, o valor
   unitário e o valor total. O programa acha cada linha de DFD, junta o nome da unidade das linhas coladas a ela e, quando a
   página acabou no meio do nome, pega o resto do nome no topo da página seguinte.
2- casar: o número do item do PDF não é o numeroItem do portal (o plano foi renumerado na atualização de 11/2026), e por
   isso a chave é o conteúdo: valor total, valor unitário e quantidade. Em 18/12/2026 as 580 linhas do PDF e as 580 do portal
   formam os mesmos 418 grupos de chave, com o mesmo tamanho em cada grupo. Grupo de uma linha só casa direto. Grupo maior casa
   pelo "Nº PNCP" do bloco do PDF (igual ao numeroItem do portal em 418 das 427 linhas sem secretaria no portal, e por isso só desempata), depois pela
   descrição quando ela separa as linhas, e também quando todas as linhas do grupo têm a mesma secretaria. O que sobra fica
   sem secretaria, com o motivo escrito. A secretaria que o portal já traz vale como veio, e é a prova de que o casamento
   acerta: `medir` esconde a do portal e confere o resultado contra ela.
3- no_cadastro: o nome lido é casado com o cadastro de secretarias (nome ou apelido, sem acento e sem maiúscula). Nome que o
   cadastro não tem fica sem identificador e entra na lista de faltantes. Nenhum nome é inventado nem aproximado.
Saída: um Resultado com, para cada item do plano, o nome da secretaria, de onde veio (portal ou pdf), como casou e o motivo
quando não casou. Nenhuma chamada de rede e nenhuma chamada de modelo.

Nada aqui conhece a cidade: o PDF e o cadastro dizem os nomes. O que o PDF não traz em texto (plano escaneado) não é lido, e o
programa recusa o PDF cujo número de linhas de DFD não bate com o resumo do próprio PDF.
"""
from __future__ import annotations

import re
import subprocess
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

INICIO_DO_DETALHAMENTO = re.compile(r"^\s+\d+\s+Detalhamento do Plano")
DFD = re.compile(r"(\d{1,5}/\d{4})\s")
DINHEIRO = re.compile(r"R\$\s*([\d.]+,\d{2})")
CABECALHO_DE_PAGINA = re.compile(
    r"Nº PNCP|^\s*Produto\s|^\s*Nº\s*$|^\s*PNCP\s|Unidade de|Medida\s*$|Demandante|Tipo de|Contrat\.|Valor Total|Descrição"
    r"|^\s*Unidade\s+Nº|^\s*Unidade\s*$")
CABECALHO_DE_ITEM = re.compile(r"^\s+\d+\s{2,}\S")
LINHA_DO_ITEM = re.compile(r"^\s+(\d{1,4})\s{2,}\S.*R\$\s*[\d.,]+\s*$")
SECAO = re.compile(r"^\s*6\.\d")
SO_NUMERO = re.compile(r"^[\d.,]+$")
TOTAL_DO_RESUMO = re.compile(r"Total Geral\s+(\d+)\s")
TIPO_E_PRIORIDADE = re.compile(r"\s(Nova|Prorroga\S+|Renova\S+|Nula)\s+(Alta|M.dia|Baixa)\s*$")
TIPOS_DE_CONTRATACAO = {"nova": "nova", "prorr": "prorrogacao", "renov": "renovacao", "nula": "nula"}
COLUNAS_DO_ITEM = ("numero_item", "descricao", "quantidade", "valor_unitario", "valor_total", "unidade_requisitante")


class PdfIlegivel(RuntimeError):
    """O PDF não tem o texto esperado (escaneado, outro modelo) ou o número de linhas não bate com o resumo dele."""


@dataclass
class LinhaDoPdf:
    posicao: int                 # a linha de texto do DFD, para achar a linha no PDF
    dfd: str
    unidade: str                 # o nome da unidade demandante, como o PDF escreve
    descricao: str
    quantidade: float | None
    valor_unitario: float
    valor_total: float
    numero_pdf: int | None = None  # o "Nº PNCP" do bloco: quase sempre igual ao numeroItem do portal, e só desempata
    tipo_de_contratacao: str | None = None  # nova, prorrogacao, renovacao ou nula: a coluna "Tipo de Contrat." do PDF
    prioridade: str | None = None  # alta, media ou baixa


@dataclass
class Casamento:
    numero_item: int
    secretaria: str | None       # o nome da secretaria, nulo quando não casou
    origem: str                  # "portal", "pdf" ou "nenhuma"
    como: str                    # portal, pdf_unico, pdf_numero, pdf_descricao, pdf_unidade_unica ou nao_casou
    motivo: str | None = None
    dfd: str | None = None       # o DFD do PDF que casou (só quando a origem é o PDF)
    tipo_de_contratacao: str | None = None  # o do PDF, também quando a secretaria veio do portal
    prioridade: str | None = None


@dataclass
class Resultado:
    casamentos: list[Casamento] = field(default_factory=list)
    linhas_do_pdf: int = 0
    conflitos_com_o_portal: list[str] = field(default_factory=list)

    def por_como(self) -> dict[str, int]:
        return dict(Counter(c.como for c in self.casamentos))

    def por_tipo(self) -> dict[str, int]:
        return dict(Counter(c.tipo_de_contratacao or "nao_lido" for c in self.casamentos))

    def com_secretaria(self) -> int:
        return sum(1 for c in self.casamentos if c.secretaria)


# ---------- o texto do PDF ----------

LARGURA_DA_COLUNA = 4.0  # pontos do PDF por coluna de texto (o espaco medio de uma letra pequena)
LACUNA_DE_COLUNA = 8.0  # pontos de vazio entre trechos a partir dos quais sao colunas diferentes da tabela
SALTO_DE_BLOCO = 14.0  # pontos de distancia entre duas linhas a partir dos quais ha uma linha em branco
TOLERANCIA_DA_LINHA = 2.0  # pontos de diferenca em y que ainda contam como a mesma linha


def _letras(pagina) -> list[tuple[float, float, float, str]]:
    from pdfminer.layout import LTChar  # biblioteca em Python puro, fixada em requirements.txt

    achadas: list[tuple[float, float, float, str]] = []

    def andar(obj):
        for filho in obj:
            if isinstance(filho, LTChar):
                achadas.append((filho.y0, filho.x0, filho.x1, filho.get_text()))
            elif hasattr(filho, "__iter__"):
                andar(filho)

    andar(pagina)
    return achadas


def _texto_da_pagina(pagina) -> str:
    """As letras de uma pagina em linhas, com cada trecho na coluna da sua posicao (como o `pdftotext -layout`)."""
    letras = sorted(_letras(pagina), key=lambda x: (-x[0], x[1]))
    linhas: list[list[tuple[float, float, float, str]]] = []
    for letra in letras:
        if linhas and abs(linhas[-1][0][0] - letra[0]) <= TOLERANCIA_DA_LINHA:
            linhas[-1].append(letra)
        else:
            linhas.append([letra])
    saida = []
    anterior = None
    for linha in linhas:
        if anterior is not None and anterior - linha[0][0] > SALTO_DE_BLOCO:
            saida.append("")  # linha em branco onde a pagina da um salto, como o pdftotext
        anterior = linha[0][0]
        linha.sort(key=lambda x: x[1])
        texto = ""
        fim = 0.0
        for _y, x0, x1, c in linha:
            coluna = int(round(x0 / LARGURA_DA_COLUNA))
            if c.isspace():
                continue
            if texto and x0 - fim <= max(1.5, 0.35 * (x1 - x0)):
                coluna = len(texto)  # letra colada na anterior: mesma palavra
            elif texto and x0 - fim < LACUNA_DE_COLUNA:
                coluna = len(texto) + 1  # espaco entre palavras da mesma celula
            else:
                coluna = max(coluna, len(texto) + 2 if texto else 0)  # outra coluna: duas ou mais colunas de espaco
            if coluna > len(texto):
                texto += " " * (coluna - len(texto))
            texto += c
            fim = x1
        saida.append(texto.rstrip())
    return "\n".join(saida)


def texto_do_pdf(caminho: Path | str) -> str:
    """O texto do PDF com as colunas no lugar, lido em Python puro com a pdfminer.six (sem poppler, roda na funcao Lambda)."""
    try:
        from pdfminer.high_level import extract_pages
        from pdfminer.layout import LAParams
        from pdfminer.pdfparser import PDFSyntaxError
    except ImportError:
        raise PdfIlegivel("a biblioteca pdfminer.six nao esta instalada") from None
    try:
        paginas = [_texto_da_pagina(p) for p in extract_pages(str(caminho), laparams=LAParams())]
    except (PDFSyntaxError, ValueError, OSError) as erro:
        raise PdfIlegivel(f"a pdfminer recusou o arquivo: {str(erro)[:200]!r}") from None
    return "\f".join(paginas)


def _dinheiro(texto: str) -> float:
    return round(float(texto.replace(".", "").replace(",", ".")), 2)


def _indent(linha: str) -> int:
    return len(linha) - len(linha.lstrip())


def _primeira_coluna(linha: str) -> str:
    return re.split(r"\s{2,}", linha.strip())[0]


def _colunas(linha: str) -> list[str]:
    return re.split(r"\s{2,}", linha.strip())


def _limpa_unidade(texto: str) -> str:
    texto = re.sub(r"\s+", " ", texto).strip()
    return re.sub(r"-\s+(?=[A-ZÀ-Ú])", "-", texto)  # "Procuradoria- Geral" vem de uma quebra de linha depois do hífen


def tipo_e_prioridade(linha_de_dfd: str) -> tuple[str | None, str | None]:
    """As duas últimas colunas da linha de DFD. O portal não publica este dado, e ele separa a compra nova do contrato que já existe."""
    m = TIPO_E_PRIORIDADE.search(linha_de_dfd)
    if not m:
        return None, None
    tipo, prioridade = normalizar(m.group(1)), normalizar(m.group(2))
    return TIPOS_DE_CONTRATACAO.get(tipo) or TIPOS_DE_CONTRATACAO[tipo[:5]], "media" if prioridade.startswith("m") else prioridade


def ler_linhas(texto: str) -> list[LinhaDoPdf]:
    """As linhas de DFD do detalhamento do plano, com a unidade demandante inteira."""
    linhas = texto.replace("\f", "\n").split("\n")
    inicio = next((i for i, l in enumerate(linhas) if INICIO_DO_DETALHAMENTO.match(l)), None)
    if inicio is None:
        raise PdfIlegivel("nao achei a secao 'Detalhamento do Plano' no texto do PDF")

    def vazia(l: str) -> bool:
        return not l.strip() or l.strip() == "null"

    def grupo(i: int) -> tuple[int, int]:
        a = i
        while a > inicio and not vazia(linhas[a - 1]):
            a -= 1
        b = i
        while b + 1 < len(linhas) and not vazia(linhas[b + 1]):
            b += 1
        return a, b

    def de_dfd(l: str):
        m = DFD.search(l)
        return m if m and len(DINHEIRO.findall(l)) >= 2 else None

    achadas: list[LinhaDoPdf] = []
    for i in range(inicio, len(linhas)):
        m = de_dfd(linhas[i])
        if not m:
            continue
        a, b = grupo(i)
        bloco = linhas[a:b + 1]
        recuo = min(_indent(s) for s in bloco)
        unidade: list[str] = []
        descricao: list[str] = []
        for s in bloco:
            mm = de_dfd(s)
            if mm:
                antes = s[:mm.start()].strip()
                if antes:
                    unidade.append(antes)
                partes = []
                for c in _colunas(s[mm.end():]):
                    if SO_NUMERO.match(c) or c.startswith("R$"):
                        break
                    partes.append(c)
                descricao.extend(partes)
                continue
            colunas = _colunas(s)
            if _indent(s) <= recuo + 1:
                unidade.append(colunas[0])
                colunas = colunas[1:]
            fala = [c for c in colunas[:1] if not SO_NUMERO.match(c) and "R$" not in c]
            descricao.extend(fala)
        # o nome da unidade pode continuar no topo da página seguinte, depois do cabeçalho repetido
        prox = b + 1
        while prox < len(linhas) and not linhas[prox].strip():
            prox += 1
        if prox < len(linhas) and linhas[prox].strip() == "null":
            j = prox + 1
            while j < len(linhas) and j < prox + 14 and (not linhas[j].strip() or CABECALHO_DE_PAGINA.search(linhas[j])):
                j += 1
            if j < len(linhas) and linhas[j].strip() and not CABECALHO_DE_ITEM.match(linhas[j]) \
                    and "R$" not in linhas[j] and not SECAO.match(linhas[j]):
                _, gb = grupo(j)
                sobra = linhas[j:gb + 1]
                recuo2 = min(_indent(s) for s in sobra)
                if all(len(_colunas(s)) == 1 for s in sobra):
                    unidade.extend(_primeira_coluna(s) for s in sobra if _indent(s) <= recuo2 + 1)
        numero_pdf = None
        for j in range(a - 1, max(inicio, a - 30), -1):
            if de_dfd(linhas[j]):
                break  # chegou na linha de DFD do item anterior: o cabeçalho deste ficou na página de cima
            h = LINHA_DO_ITEM.match(linhas[j])
            if h and "/" not in linhas[j][:h.end(1) + 3]:
                numero_pdf = int(h.group(1))
                break
        resto = linhas[i][m.end():]
        dinheiro = DINHEIRO.findall(resto)
        antes_do_valor = resto.split("R$")[0].split()
        quantidade = None
        if antes_do_valor and SO_NUMERO.match(antes_do_valor[-1]):
            quantidade = float(antes_do_valor[-1].replace(".", "").replace(",", "."))
        tipo, prioridade = tipo_e_prioridade(linhas[i])
        achadas.append(LinhaDoPdf(
            posicao=i + 1, dfd=m.group(1), unidade=_limpa_unidade(" ".join(unidade)),
            descricao=re.sub(r"\s+", " ", " ".join(descricao)).strip(),
            quantidade=quantidade, valor_unitario=_dinheiro(dinheiro[0]), valor_total=_dinheiro(dinheiro[1]),
            numero_pdf=numero_pdf, tipo_de_contratacao=tipo, prioridade=prioridade))
    esperado = TOTAL_DO_RESUMO.search(texto)
    if esperado and len(achadas) != int(esperado.group(1)):
        raise PdfIlegivel(f"o resumo do PDF diz {esperado.group(1)} itens e achei {len(achadas)} linhas de DFD")
    return achadas


# ---------- o casamento ----------

def normalizar(texto: str | None) -> str:
    """Sem acento, sem maiúscula, hífen e pontuação viram espaço: 'Procuradoria-Geral' e 'procuradoria geral' ficam iguais."""
    if not texto:
        return ""
    chao = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", chao).split())


def _juntado(texto: str | None) -> str:
    return normalizar(texto).replace(" ", "")


def _mesma_descricao(a: str | None, b: str | None) -> bool:
    x, y = _juntado(a), _juntado(b)
    return bool(x) and bool(y) and (x == y or x in y or y in x)


def _chave(valor_total, valor_unitario, quantidade) -> tuple:
    def r(v):
        return None if v is None else round(float(v), 2)
    return (r(valor_total), r(valor_unitario), r(quantidade))


def _do_tipo(candidatas: Sequence[LinhaDoPdf], numero_item: int) -> dict[str, str | None]:
    """O tipo e a prioridade das linhas do PDF que podem ser a do item. Quando elas discordam, vale a que tem o mesmo número, e sem
    ela o dado fica nulo."""
    mesmo_numero = [l for l in candidatas if l.numero_pdf == numero_item]
    pares = {(l.tipo_de_contratacao, l.prioridade) for l in (mesmo_numero if len(mesmo_numero) == 1 else candidatas)}
    tipo, prioridade = next(iter(pares)) if len(pares) == 1 else (None, None)
    return {"tipo_de_contratacao": tipo, "prioridade": prioridade}


def casar(itens: Sequence[Mapping], linhas: Sequence[LinhaDoPdf], *, ignorar_portal: bool = False) -> Resultado:
    """Casa cada item do plano com a linha de DFD do PDF e devolve a secretaria de cada um. `ignorar_portal` esconde a unidade
    que o portal trouxe, para `medir` conferir o casamento contra ela."""
    res = Resultado(linhas_do_pdf=len(linhas))
    grupos_de_linhas: dict[tuple, list[LinhaDoPdf]] = defaultdict(list)
    for l in linhas:
        grupos_de_linhas[_chave(l.valor_total, l.valor_unitario, l.quantidade)].append(l)
    grupos_de_itens: dict[tuple, list[Mapping]] = defaultdict(list)
    for it in itens:
        grupos_de_itens[_chave(it["valor_total"], it["valor_unitario"], it["quantidade"])].append(it)

    feitos: dict[int, Casamento] = {}
    for chave, doc in grupos_de_itens.items():
        ls = list(grupos_de_linhas.get(chave, []))
        sobra = list(doc)
        if not ignorar_portal:
            for it in doc:
                nome = (it.get("unidade_requisitante") or "").strip()
                if not nome:
                    continue
                da_secretaria = [l for l in grupos_de_linhas.get(chave, []) if normalizar(l.unidade) == normalizar(nome)]
                feitos[it["numero_item"]] = Casamento(it["numero_item"], nome, "portal", "portal", **_do_tipo(da_secretaria, it["numero_item"]))
                sobra.remove(it)
                # tira da lista a linha de mesmo número, senão outro item do mesmo valor ficaria com o tipo de contratação deste
                achada = next((l for l in sorted(ls, key=lambda l: l.numero_pdf != it["numero_item"])
                               if normalizar(l.unidade) == normalizar(nome)), None)
                if achada is not None:
                    ls.remove(achada)
                else:
                    res.conflitos_com_o_portal.append(
                        f"item {it['numero_item']}: o portal diz {nome!r} e nenhuma linha do PDF com o mesmo valor diz isso")
        if not sobra:
            continue
        if len(ls) != len(sobra):
            for it in sobra:
                feitos[it["numero_item"]] = Casamento(
                    it["numero_item"], None, "nenhuma", "nao_casou",
                    f"o PDF tem {len(ls)} linha(s) com o valor total, o valor unitario e a quantidade deste item, e o plano tem {len(sobra)} sem secretaria")
            continue
        if len(sobra) == 1:
            feitos[sobra[0]["numero_item"]] = Casamento(
                sobra[0]["numero_item"], ls[0].unidade, "pdf", "pdf_unico", dfd=ls[0].dfd, **_do_tipo(ls, sobra[0]["numero_item"]))
            continue
        _casar_grupo(sobra, ls, feitos)
    for it in itens:
        res.casamentos.append(feitos[it["numero_item"]])
    return res


def _casar_grupo(sobra: list[Mapping], ls: list[LinhaDoPdf], feitos: dict[int, Casamento]) -> None:
    """Um grupo com várias linhas de mesmo valor e quantidade: a descrição separa, ou todas dizem a mesma secretaria."""
    restantes = list(ls)
    pendentes = []
    for it in sobra:
        mesmo_numero = [l for l in restantes if l.numero_pdf == it["numero_item"]]
        if len(mesmo_numero) == 1 and sum(1 for o in sobra if o["numero_item"] == it["numero_item"]) == 1:
            feitos[it["numero_item"]] = Casamento(it["numero_item"], mesmo_numero[0].unidade, "pdf", "pdf_numero", dfd=mesmo_numero[0].dfd,
                                                  **_do_tipo(mesmo_numero, it["numero_item"]))
            restantes.remove(mesmo_numero[0])
            continue
        candidatas = [l for l in restantes if _mesma_descricao(it.get("descricao"), l.descricao)]
        iguais = [it2 for it2 in sobra if _mesma_descricao(it.get("descricao"), it2.get("descricao"))]
        if len(candidatas) == 1 and len(iguais) == 1:
            feitos[it["numero_item"]] = Casamento(it["numero_item"], candidatas[0].unidade, "pdf", "pdf_descricao", dfd=candidatas[0].dfd,
                                                  **_do_tipo(candidatas, it["numero_item"]))
            restantes.remove(candidatas[0])
        else:
            pendentes.append(it)
    for it in pendentes:
        candidatas = [l for l in restantes if _mesma_descricao(it.get("descricao"), l.descricao)] or restantes
        unidades = {normalizar(l.unidade) for l in candidatas}
        if len(unidades) == 1:
            feitos[it["numero_item"]] = Casamento(it["numero_item"], candidatas[0].unidade, "pdf", "pdf_unidade_unica", dfd=candidatas[0].dfd,
                                                  **_do_tipo(candidatas, it["numero_item"]))
        else:
            nomes = sorted({l.unidade for l in candidatas})
            feitos[it["numero_item"]] = Casamento(
                it["numero_item"], None, "nenhuma", "nao_casou",
                f"{len(candidatas)} linhas do PDF com o mesmo valor e a mesma quantidade (e descricao que nao separa) "
                f"dizem {len(nomes)} secretarias: {'; '.join(nomes)}")


# ---------- o cadastro de secretarias ----------

def no_cadastro(nome: str | None, cadastro: Iterable[Mapping]) -> Mapping | None:
    """A secretaria do cadastro cujo nome ou apelido é igual ao nome lido (sem acento e sem maiúscula). Nada aproximado."""
    alvo = normalizar(nome)
    if not alvo:
        return None
    for sec in cadastro:
        if alvo == normalizar(sec["nome"]) or alvo in {normalizar(a) for a in sec.get("apelidos") or ()}:
            return sec
    return None


def faltantes(resultado: Resultado, cadastro: Sequence[Mapping]) -> dict[str, int]:
    """Os nomes lidos que o cadastro não tem, com quantas linhas do plano cada um tem."""
    c: Counter[str] = Counter()
    for cas in resultado.casamentos:
        if cas.secretaria and no_cadastro(cas.secretaria, cadastro) is None:
            c[cas.secretaria.strip()] += 1
    return dict(sorted(c.items(), key=lambda kv: (-kv[1], kv[0])))


# ---------- a medida (sem banco) ----------

def medir(itens: Sequence[Mapping], linhas: Sequence[LinhaDoPdf]) -> dict:
    """Cobertura do casamento e a prova contra as unidades que o portal já traz: esconde-as, casa só pelo PDF e confere."""
    completo = casar(itens, linhas)
    cego = casar(itens, linhas, ignorar_portal=True)
    do_portal = {i["numero_item"]: (i.get("unidade_requisitante") or "").strip() for i in itens if (i.get("unidade_requisitante") or "").strip()}
    certos = errados = sem = 0
    erros = []
    for c in cego.casamentos:
        if c.numero_item not in do_portal:
            continue
        if c.secretaria is None:
            sem += 1
        elif normalizar(c.secretaria) == normalizar(do_portal[c.numero_item]):
            certos += 1
        else:
            errados += 1
            erros.append((c.numero_item, c.secretaria, do_portal[c.numero_item]))
    return {
        "itens": len(itens), "linhas_do_pdf": len(linhas), "do_portal": len(do_portal),
        "com_secretaria": completo.com_secretaria(), "sem_secretaria": len(itens) - completo.com_secretaria(),
        "por_como": completo.por_como(), "conflitos_com_o_portal": completo.conflitos_com_o_portal,
        "prova_contra_o_portal": {"conferidas": len(do_portal), "certas": certos, "erradas": errados, "sem_resposta": sem, "erros": erros},
        "resultado": completo,
    }
