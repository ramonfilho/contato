"""O que os órgãos do país já compraram de cada item do Catálogo Federal, e a conta que separa os finalistas de um pedido (item 2.1, 27/12/2026).

Para que serve: a pessoa escreve "durex" e o Catálogo escreve FITA ADESIVA. Quem já comprou a mesma coisa descreveu a compra com as palavras dela e informou o código do item. Essas compras são a
ponte entre as duas línguas, e nenhuma pergunta ao modelo é preciso para usá-las.
Entrada, na carga: compra_item_AAAA_MM.csv.zip, do repositório de dados abertos do governo federal, com o código que o órgão informou (cod_item_catalogo). Uns 25 MB por mês, desde julho de 2023.
O que a carga guarda (migração 0067), um lote por mês: o texto do órgão, sem a parte que é cópia do Catálogo; a descrição do Catálogo de cada item que alguém comprou, porque quase metade dos
órgãos não escreve nada além dela; e quantos órgãos compraram cada item no mês. Nenhum nome de órgão nem de empresa entra.
Entrada, na escolha: o texto do pedido e, quando já chegaram, os nomes que o modelo barato disse (contato/escolha_do_item.py).
Processamento: 1- as compras com as palavras mais raras do pedido dão nota aos itens. 2- As famílias delas entram na busca do Catálogo (contato/encaixe_no_catalogo.py). 3- Cada candidato ganha uma
nota por uma conta de poucos pesos (PESOS), aprendidos em 100 compras reais de prefeituras que ficaram fora da base na hora de aprender.
Saída: os finalistas em ordem, cada um com a descrição, a classe, quantos órgãos o compraram e como um deles escreveu a compra."""
from __future__ import annotations

import csv
import io
import math
import re
import zipfile
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator
from pathlib import Path
from typing import Any

from contato import db, encaixe_no_catalogo, nomes_das_familias

Chave = tuple[bool, int]            # (é serviço, código)
SEM_ACENTO = str.maketrans("áàâãäéèêëíìîïóòôõöúùûüçñ", "aaaaaeeeeiiiiooooouuuucn")
_PALAVRA = re.compile(r"[a-z]+|\d+(?:[.,/]\d+)*")
_SEM_PESO = frozenset(["de", "da", "do", "das", "dos", "e", "a", "o", "as", "os", "em", "no", "na", "nos", "nas", "para", "por", "com", "sem", "ou", "um", "uma", "ao", "aos", "que", "se", "sua", "seu", "ser", "cada", "tipo", "unidade", "material", "produto", "item", "minimo", "minima", "aproximadamente", "marca", "caracteristicas", "adicionais", "aplicacao"])
_PLURAIS = (("oes", "ao"), ("aes", "ao"), ("aos", "ao"), ("eis", "el"), ("ais", "al"), ("ois", "ol"), ("ns", "m"), ("res", "r"), ("zes", "z"), ("s", ""))
_AVISO = re.compile(r"(?i)diverg|discord|prevalec|termo de ref|edital|catmat|catser|anexo|vide |especifica|comprasnet|compras\.gov|digo br|amostra|conforme tr")
_LETRAS_E_NUMEROS = re.compile(r"[a-z0-9]+")
_NUMERO = re.compile(r"(\d+(?:[.,]\d+)?)\s*(cm|mm|m|ml|l|litros?|kg|g|mg)?\b", re.IGNORECASE)
_EM_OUTRA_UNIDADE = {"cm": (10, .01), "mm": (.1, .001), "m": (100, 1000), "l": (1000,), "ml": (.001,), "kg": (1000,), "g": (.001, 1000), "mg": (.001,)}
TEXTO_GUARDADO = 260
K1, B, PALAVRAS_NO_TEXTO = 1.2, 0.6, 15.0       # a conta da raridade (BM25), com o tamanho médio dos textos fixo, para um lote não mudar o peso dos outros
LINHAS_LIDAS = 400
LOTE_DOS_NOMES = "catalogo 0"      # os nomes do dia a dia das famílias (contato/nomes_das_familias.py), uma linha por nome. As levas de descrições do Catálogo começam no 1
LOTES_DAS_VARIEDADES = tuple(f"catalogo {n}" for n in range(9001, 9009))      # os nomes de cada variedade das famílias largas, em partes, longe da conta das levas
PELO_NOME = 2                 # quantos itens com um nome do dia a dia inteiro no pedido o modelo lê além dos finalistas
FAMILIAS_POR_TEXTO = 8
FINALISTAS = 20
FOLGA_DO_SERVICO = 4.5        # a nota a mais com que as compras dizem que "publicação de editais" é serviço. "cadeira", "pneu" e "elevador" ficam abaixo dela
SERVICOS_ENTRE_OS_LIDOS = 4
FAMILIAS_DITAS = 5            # as famílias que um nome do dia a dia achou e que entram na busca do Catálogo
POR_NOME = 40                 # os itens que cada outro nome da coisa traz, pelas compras que o usaram
PESOS = {"compraram": 2.32, "compras": 0.89, "familia": 1.02, "familia_dita": 1.7, "lugar_nas_compras": 0.82,
         "lugar_no_catalogo": 2.81, "medidas": 0.73, "na_compra": 1.92, "na_descricao": 1.49, "outra_medida": -0.93, "palavras_do_pedido": 2.27, "servico": -0.33, "tamanho": -0.49}
PESOS_COM_NOMES = {"compraram": 1.85, "compras": 0.65, "compras_do_nome": 0.06, "em_quantos_nomes": 1.56, "familia": 0.94, "familia_dita": 1.09, "lugar_nas_compras": 0.5, "lugar_nas_do_nome": 0.39,
                   "lugar_no_catalogo": 2.82, "medidas": 0.94, "mesmo_jeito": 0.85, "na_compra": 1.22, "na_descricao": 1.9, "nome_dito": 1.19, "outra_medida": -0.8, "palavras_do_pedido": 1.82, "servico": -0.5, "tamanho": -0.48}


def palavras(texto: str) -> list[str]:
    """As palavras que contam, sem acento e no singular. O número fica como foi escrito."""
    saida = []
    for palavra in _PALAVRA.findall(texto.lower().translate(SEM_ACENTO)):
        if palavra in _SEM_PESO or (len(palavra) < 2 and not palavra.isdigit()):
            continue
        if len(palavra) > 3 and not palavra[0].isdigit():
            palavra = next((palavra[:-len(fim)] + singular for fim, singular in _PLURAIS if palavra.endswith(fim)), palavra)
        saida.append(palavra)
    return saida


def medidas(texto: str) -> set[float]:
    """Os números do texto, cada um também nas unidades vizinhas: 50 cm são 500 mm."""
    achados = set()
    for numero, unidade in _NUMERO.findall(texto):
        valor = float(numero.replace(".", "").replace(",", ".") if "," in numero or re.fullmatch(r"\d{1,3}(\.\d{3})+", numero) else numero)
        unidade = unidade.lower()
        achados |= {round(valor * vezes, 3) for vezes in (1, *_EM_OUTRA_UNIDADE.get("l" if unidade.startswith("lit") else unidade, ()))}
    return achados


# ---------- a carga ----------

def so_o_do_orgao(texto: str, descricao: str) -> str:
    """O que o órgão escreveu além da descrição do Catálogo, sem as frases de aviso ("em caso de divergência, vale o edital"). Vazio quando nada sobra."""
    def simples(t: str) -> str:
        return t.lower().translate(SEM_ACENTO)
    do_item = _LETRAS_E_NUMEROS.findall(simples(descricao))
    onde = fim = 0
    voltou = False
    for achado in _LETRAS_E_NUMEROS.finditer(simples(texto)):
        palavra = achado.group()
        k = next((k for k in range(onde, min(onde + 5, len(do_item))) if do_item[k] == palavra or (len(palavra) > 3 and do_item[k].startswith(palavra))), None)
        if k is None:
            if voltou or not do_item or palavra != do_item[0]:      # o nome repetido no começo: Bloco De Concreto Bloco De Concreto
                break
            voltou = True
            k = 0
        onde, fim = k + 1, achado.end()
    resto = texto[fim:].strip(" .,;:-/")[:600]
    if _AVISO.search(resto):
        resto = " ".join(f.strip() for f in re.split(r"(?<=[.;])\s+", resto) if not _AVISO.search(f))
    ditas = _LETRAS_E_NUMEROS.findall(simples(resto)[:200])
    colada = "".join(do_item)
    novas = sum(len(p) > 2 and p not in colada for p in ditas)
    copia = novas < 1 or (novas == 1 and len(ditas) > 5) or (len(ditas) > 12 and novas < 0.25 * len(ditas))
    return "" if copia or len(resto) < 4 else resto


def _linhas_do_arquivo(arquivo: Path, fora: Collection[str]) -> Iterator[tuple[Chave, str, str]]:
    with zipfile.ZipFile(arquivo) as pacote, pacote.open(pacote.namelist()[0]) as f:
        leitor = csv.reader(io.TextIOWrapper(f, "utf-8-sig", newline=""), delimiter=";")
        titulos = next(leitor)
        tipo, codigo, orgao, longa, curta = (titulos.index(n) for n in ("material_ou_servico", "cod_item_catalogo", "orgao_entidade_cnpj", "descricao_detalhada", "descricao_resumida"))
        for linha in leitor:
            if len(linha) == len(titulos) and linha[tipo] in ("M", "S") and linha[codigo].isdigit() and len(linha[codigo]) < 10 and linha[orgao] not in fora:
                yield (linha[tipo] == "S", int(linha[codigo])), linha[orgao], linha[longa] or linha[curta]


def ler_o_mes(arquivo: Path, descricoes: Callable[[list[Chave]], dict[Chave, str]], fora: Collection[str] = ()) -> list[tuple[bool, int, int, str | None]]:
    """[(é serviço, código, quantos órgãos, o texto do órgão)] de um arquivo do governo. O texto vazio (None) traz o total de órgãos que compraram o item no mês.
    O arquivo é lido duas vezes, porque a parte copiada do Catálogo só se reconhece com a descrição, e guardar o mês inteiro na memória passa de 1 GB."""
    csv.field_size_limit(10 ** 8)
    compraram: dict[Chave, set[str]] = defaultdict(set)
    for chave, orgao, _ in _linhas_do_arquivo(arquivo, fora):
        compraram[chave].add(orgao)
    do_catalogo = descricoes(list(compraram))
    escritos: dict[tuple[Chave, str], set[str]] = defaultdict(set)
    vistos = set()
    for chave, orgao, texto in _linhas_do_arquivo(arquivo, fora):
        descricao = do_catalogo.get(chave)
        if not descricao or (chave, orgao, texto[:400]) in vistos:
            continue
        vistos.add((chave, orgao, texto[:400]))
        resto = so_o_do_orgao(re.sub(r"\s+", " ", texto), descricao)
        if resto:
            nome = "" if chave[0] else descricao.split(",")[0] + " "
            escritos[chave, (nome + resto)[:TEXTO_GUARDADO].lower()].add(orgao)
    return [*((*chave, len(orgaos), None) for chave, orgaos in compraram.items() if chave in do_catalogo),
            *((*chave, len(orgaos), texto) for (chave, texto), orgaos in escritos.items())]


def descricoes_do_catalogo(con: db.Conexao, chaves: Iterable[Chave]) -> dict[Chave, str]:
    """A descrição de cada item ativo do Catálogo. O item desativado não vai para a tela, e as compras dele não entram."""
    chaves = list(chaves)
    return {(l["servico"], l["codigo"]): l["descricao"] for l in con.execute(
        "SELECT a.servico, a.codigo, c.descricao FROM unnest(%s::boolean[], %s::int[]) AS p(servico, codigo) JOIN item_ativo_do_catalogo a USING (servico, codigo) "
        "JOIN item_do_catalogo_federal c ON c.codigo = a.codigo AND c.tipo = CASE WHEN a.servico THEN 'servico' ELSE 'material' END",
        ([s for s, _ in chaves], [c for _, c in chaves])).fetchall()}


def ja_lidos(con: db.Conexao) -> dict[str, int]:
    """{mês: o tamanho do arquivo que já entrou}."""
    return {l["lote"]: l["tamanho"] for l in con.execute("SELECT lote, tamanho FROM lote_das_compras_por_item WHERE tamanho > 0").fetchall()}


def _pela_raridade(texto: str) -> dict[str, int]:
    contagem = Counter(palavras(texto))
    tamanho = sum(contagem.values())
    return {p: round(1000 * vezes * (K1 + 1) / (vezes + K1 * (1 - B + B * tamanho / PALAVRAS_NO_TEXTO))) for p, vezes in contagem.items()}


def _por_em(con: db.Conexao, lote: str, linhas: list[tuple[bool, int, bool, int, str]], pesos_das: list[dict[str, int]] | None = None) -> int:
    """Grava as linhas do lote e o índice das palavras delas. Devolve quantas palavras entraram. O usuário do ar grava e troca, mas não apaga linha: a linha velha do lote dá lugar à nova,
    a que sobra fica vazia, e a palavra que saiu fica sem linha nenhuma. A busca só chega a uma linha pelas palavras dela, e por isso nunca vê a que sobrou."""
    velhas = [l["id"] for l in con.execute("SELECT id FROM compra_do_item WHERE lote = %s ORDER BY id", (lote,)).fetchall()]
    primeiro = con.execute("SELECT coalesce(max(id), 0) + 1 AS id FROM compra_do_item").fetchone()["id"]
    numeros = [*velhas[:len(linhas)], *range(primeiro, primeiro + len(linhas) - len(velhas))]
    colunas = [list(c) for c in zip(*linhas, strict=True)] if linhas else [[], [], [], [], []]
    con.execute("INSERT INTO compra_do_item (id, lote, servico, codigo, do_catalogo, orgaos, texto) SELECT n, %s, s, c, d, q, t "
                "FROM unnest(%s::int[], %s::boolean[], %s::int[], %s::boolean[], %s::int[], %s::text[]) AS l(n, s, c, d, q, t) "
                "ON CONFLICT (id) DO UPDATE SET servico = EXCLUDED.servico, codigo = EXCLUDED.codigo, orgaos = EXCLUDED.orgaos, texto = EXCLUDED.texto", (lote, numeros, *colunas))
    con.execute("UPDATE compra_do_item SET orgaos = 0, texto = '' WHERE id = ANY(%s)", (velhas[len(linhas):],))
    ditas, onde, pesos = [], [], []
    for n, das in zip(numeros, pesos_das or (_pela_raridade(linha[4]) for linha in linhas), strict=True):
        for palavra, peso in das.items():
            ditas.append(palavra)
            onde.append(n)
            pesos.append(peso)
    con.execute("INSERT INTO palavra_das_compras (palavra, lote, quantas, linhas, pesos) SELECT p, %s, count(*), array_agg(l ORDER BY l), array_agg(q ORDER BY l) "
                "FROM unnest(%s::text[], %s::int[], %s::smallint[]) AS t(p, l, q) GROUP BY p "
                "ON CONFLICT (palavra, lote) DO UPDATE SET quantas = EXCLUDED.quantas, linhas = EXCLUDED.linhas, pesos = EXCLUDED.pesos", (lote, ditas, onde, pesos))
    con.execute("UPDATE palavra_das_compras c SET quantas = 0, linhas = '{}', pesos = '{}' WHERE lote = %s AND quantas > 0 "
                "AND NOT EXISTS (SELECT 1 FROM unnest(%s::text[]) AS n(p) WHERE n.p = c.palavra)", (lote, ditas))
    return len(ditas)


_LOTE_NOVO = ("INSERT INTO lote_das_compras_por_item (lote, tamanho, com_texto, servicos, codigos, orgaos) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (lote) DO UPDATE SET "
              "tamanho = EXCLUDED.tamanho, com_texto = EXCLUDED.com_texto, servicos = EXCLUDED.servicos, codigos = EXCLUDED.codigos, orgaos = EXCLUDED.orgaos, carregado_em = now()")


def gravar_os_itens(con: db.Conexao, chaves: Iterable[Chave]) -> dict[str, int]:
    """Põe na busca a descrição do Catálogo dos itens que ainda não estão nela. A chegada manda os itens do mês em levas antes do mês, porque os 40 mil do primeiro não cabem nos 30 segundos da função
    do banco (24,6 s no Mac, tudo numa gravação só, contra 0,8 s a leva de 5 mil)."""
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(hashtext('compras_por_item'))")
        ja_tem = {(l["servico"], l["codigo"]) for l in con.execute("SELECT servico, codigo FROM compra_do_item WHERE do_catalogo").fetchall()}
        descricoes = descricoes_do_catalogo(con, set(chaves) - ja_tem)
        if descricoes:
            leva = f"catalogo {con.execute('SELECT count(*) + 1 AS n FROM lote_das_compras_por_item WHERE tamanho = 0').fetchone()['n']}"
            con.execute(_LOTE_NOVO, (leva, 0, len(descricoes), [], [], []))
            _por_em(con, leva, [(s, c, True, 0, " ".join(d.split())[:600].lower()) for (s, c), d in sorted(descricoes.items())])
    return {"itens_novos": len(descricoes)}


def gravar_o_mes(con: db.Conexao, lote: str, tamanho: int, linhas: list[tuple[bool, int, int, str | None]]) -> dict[str, int]:
    """Troca o mês inteiro numa transação: quem está escolhendo um item vê o mês antigo ou o novo, nunca metade."""
    totais = [(s, c, q) for s, c, q, texto in linhas if texto is None]
    do_mes = [(s, c, False, q, texto) for s, c, q, texto in linhas if texto is not None]
    servicos, codigos, orgaos = ([t[k] for t in totais] for k in range(3))
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(hashtext('compras_por_item'))")
        novos = gravar_os_itens(con, [(s, c) for s, c, _ in totais])["itens_novos"]
        con.execute("WITH mudou AS (SELECT s, c, sum(q)::int AS q FROM (SELECT a.s, a.c, -a.q FROM lote_das_compras_por_item l, unnest(l.servicos, l.codigos, l.orgaos) AS a(s, c, q) WHERE l.lote = %s "
                    "UNION ALL SELECT * FROM unnest(%s::boolean[], %s::int[], %s::int[])) AS t(s, c, q) GROUP BY s, c HAVING sum(q) <> 0) "
                    "UPDATE compra_do_item i SET orgaos = i.orgaos + m.q FROM mudou m WHERE i.do_catalogo AND i.servico = m.s AND i.codigo = m.c", (lote, servicos, codigos, orgaos))
        con.execute(_LOTE_NOVO, (lote, tamanho, len(do_mes), servicos, codigos, orgaos))
        ditas = _por_em(con, lote, do_mes)
    return {"itens": len(totais), "textos": len(do_mes), "itens_novos": novos, "palavras": ditas}


def gravar_os_nomes(con: db.Conexao) -> dict[str, int]:
    """Põe no banco os nomes do dia a dia que vêm no pacote (contato/nomes_das_familias.py), um lote por chamada, para caber no tempo da função do banco. Zero quando os arquivos são os mesmos, e quem
    chama repete até lá (os_nomes_do_pacote, em contato/jobs/chegada_das_compras_por_item.py). Cada nome de família é uma linha com o nome dela no texto, a ordem dela no código e, no lugar dos órgãos, o
    peso do nome inteiro. Cada item de uma variedade é uma linha, com os outros nomes dela no texto."""
    das_familias, das_variedades = (a.stat().st_size for a in (nomes_das_familias.ARQUIVO, nomes_das_familias.ARQUIVO_DAS_VARIEDADES))
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(hashtext('compras_por_item'))")
        gravados = ja_lidos(con)
        if gravados.get(LOTE_DOS_NOMES) != das_familias:
            nomes = nomes_das_familias.do_arquivo()
            con.execute(_LOTE_NOVO, (LOTE_DOS_NOMES, das_familias, 0, [], [], []))
            _por_em(con, LOTE_DOS_NOMES, [(servico, ordem, False, sum(pesos.values()), familia) for servico, ordem, familia, pesos in nomes], [n[3] for n in nomes])
            return {"nomes": len(nomes)}
        for n, lote in enumerate(LOTES_DAS_VARIEDADES):
            if gravados.get(lote) != das_variedades:
                linhas = [(False, codigo, False, 0, texto) for codigo, texto in nomes_das_familias.das_variedades()[n::len(LOTES_DAS_VARIEDADES)]]
                con.execute(_LOTE_NOVO, (lote, das_variedades, 0, [], [], []))
                _por_em(con, lote, linhas, [dict.fromkeys(re.split(r"[ |]", linha[4]), 1) for linha in linhas])
                return {"nomes": len(linhas)}
    return {"nomes": 0}


# ---------- a conta ----------

def parecidas(con: db.Conexao, texto: str) -> list[tuple[Chave, float, str, float, float]]:
    """[(o item, a nota, o texto da compra mais parecida, quanto ela se parece e quanto a descrição do Catálogo se parece, de 0 a 1)], do mais para o menos provável, pelas compras que usaram as palavras do pedido. A palavra rara vale mais."""
    ditas = list(dict.fromkeys(palavras(texto)))
    total = con.execute("SELECT coalesce(sum(com_texto), 0)::int AS n FROM lote_das_compras_por_item").fetchone()["n"] if ditas else 0
    if not total:
        return []
    linhas = con.execute(
        "WITH p AS MATERIALIZED (SELECT palavra, quantas, linhas, pesos FROM palavra_das_compras WHERE palavra = ANY(%s) AND lote <> ALL(%s)), "
        "r AS (SELECT palavra, ln(1 + (%s::float8 - sum(quantas) + .5) / (sum(quantas) + .5))::real AS raridade FROM p GROUP BY palavra), "
        "pontos AS (SELECT l.linha, sum(l.peso * r.raridade) AS pontos FROM r JOIN p USING (palavra), unnest(p.linhas, p.pesos) AS l(linha, peso) GROUP BY l.linha ORDER BY pontos DESC, l.linha LIMIT %s) "
        "SELECT i.servico, i.codigo, i.orgaos, i.do_catalogo, i.texto, p.pontos FROM pontos p JOIN compra_do_item i ON i.id = p.linha ORDER BY p.pontos DESC, i.id",
        (ditas, [LOTE_DOS_NOMES, *LOTES_DAS_VARIEDADES], total, LINHAS_LIDAS)).fetchall()
    notas: Counter = Counter()
    fortes: Counter = Counter()
    exemplo: dict[Chave, str] = {}
    de_perto: dict[tuple[Chave, bool], float] = {}
    for l in linhas:
        parte = l["pontos"] / linhas[0]["pontos"]
        chave = (l["servico"], l["codigo"])
        if parte > 0.25:
            notas[chave] += parte ** 3 * (1 if l["do_catalogo"] else 1 + 0.3 * math.log(max(1, l["orgaos"])))
            if not l["do_catalogo"]:
                exemplo.setdefault(chave, l["texto"])
        de_perto.setdefault((chave, l["do_catalogo"]), parte)
        fortes[chave] += parte >= 0.6
    compraram = quantos_compraram(con, notas)
    maior = max(notas.values(), default=1.0)
    for chave, vezes in fortes.items():       # o item em que quase toda compra usa estas palavras passa na frente do que as usou uma vez
        if vezes >= 2:
            notas[chave] += maior * vezes / (compraram.get(chave, 0) + 2)
    return [(chave, nota, exemplo.get(chave, ""), de_perto.get((chave, False), 0.0), de_perto.get((chave, True), 0.0)) for chave, nota in notas.most_common()]


def quantos_compraram(con: db.Conexao, chaves: Iterable[Chave]) -> dict[Chave, int]:
    """Quantos órgãos compraram cada item, somados mês a mês. O órgão que comprou em dois meses conta duas vezes, e é assim que o item comum fica na frente do raro."""
    return {(l["servico"], l["codigo"]): l["n"] for l in con.execute(
        "SELECT servico, codigo, orgaos AS n FROM compra_do_item WHERE do_catalogo AND codigo = ANY(%s)", ([c for _, c in chaves],)).fetchall()}


def _nome(servico: bool, descricao: str) -> str:
    return (f"serviço {descricao[:60].lower()}" if servico else descricao.partition(",")[0]).strip().strip('"')


def _chave(item: dict[str, Any]) -> Chave:
    return item["tipo"] == "servico", item["codigo"]


def familias_dos_textos(con: db.Conexao, textos: list[str]) -> dict[tuple[bool, str], float]:
    """{a família do Catálogo: de 0 a 1 o quanto um dos nomes do dia a dia dela está num dos textos}. O primeiro texto é o pedido, e os outros são os nomes que o modelo barato disse. O nome inteiro
    no texto vale mais do que um pedaço dele: em "pasta de dente infantil", "pasta de dente" está inteiro e "dente de resina" está pela metade."""
    ditas = [(n, p) for n, texto in enumerate(textos) for p in dict.fromkeys(palavras(texto))]
    notas: dict[tuple[bool, str], float] = {}
    for l in con.execute(
            "WITH pontos AS (SELECT t.n, l.linha, sum(l.peso)::float8 AS valor FROM unnest(%s::int[], %s::text[]) AS t(n, palavra) JOIN palavra_das_compras c ON c.palavra = t.palavra AND c.lote = %s, "
            "unnest(c.linhas, c.pesos) AS l(linha, peso) GROUP BY t.n, l.linha), "
            "notas AS (SELECT p.n, i.servico, i.codigo, i.texto, max(p.valor * (p.valor / i.orgaos) ^ 2) AS nota FROM pontos p JOIN compra_do_item i ON i.id = p.linha WHERE i.orgaos > 0 GROUP BY 1, 2, 3, 4), "
            "em_ordem AS (SELECT *, nota / max(nota) OVER (PARTITION BY n) AS parte, row_number() OVER (PARTITION BY n ORDER BY nota DESC, codigo) AS lugar FROM notas) "
            "SELECT servico, texto, parte FROM em_ordem WHERE lugar <= %s ORDER BY n, lugar", ([n for n, _ in ditas], [p for _, p in ditas], LOTE_DOS_NOMES, FAMILIAS_POR_TEXTO)).fetchall():
        familia = (l["servico"], l["texto"])
        notas[familia] = max(notas.get(familia, 0.0), float(l["parte"]))
    return notas


def itens_pelo_nome(con: db.Conexao, texto: str) -> list[tuple[Chave, list[str]]]:
    """[(o item, as palavras do nome do dia a dia dele que está inteiro no pedido)], o nome mais comprido primeiro: "muda de três marias" tem "três marias", que é a BUGANVÍLIA. Pedaço de nome não conta."""
    ditas = list(dict.fromkeys(palavras(texto)))
    return [((False, l["codigo"]), l["nome"]) for l in con.execute(
        "WITH linhas AS (SELECT DISTINCT unnest(linhas) AS id FROM palavra_das_compras WHERE palavra = ANY(%s) AND lote = ANY(%s)), "
        "ditos AS (SELECT i.codigo, string_to_array(n.nome, ' ') AS nome FROM linhas JOIN compra_do_item i USING (id), string_to_table(i.texto, '|') AS n(nome)) "
        "SELECT codigo, nome FROM ditos WHERE nome <@ %s::text[] ORDER BY cardinality(nome) DESC, codigo, nome LIMIT %s", (ditas, list(LOTES_DAS_VARIEDADES), ditas, POR_NOME)).fetchall()]


def pelos_nomes(con: db.Conexao, nomes: list[str]) -> dict[Chave, tuple[float, int, int, str]]:
    """{o item: a melhor nota dele, o melhor lugar, em quantos nomes ele apareceu e o texto de uma compra}, pelas compras que usaram cada outro nome da coisa."""
    achados: dict[Chave, tuple[float, int, int, str]] = {}
    for nome in nomes:
        lista = parecidas(con, re.sub(r"(?i)^serviços? (?:de )?", "", nome))[:POR_NOME]
        for lugar, (chave, nota, exemplo, *_) in enumerate(lista):
            antes = achados.get(chave, (0.0, lugar, 0, ""))
            achados[chave] = (max(antes[0], nota / lista[0][1]), min(antes[1], lugar), antes[2] + 1, antes[3] or exemplo)
    return achados


def candidatos(con: db.Conexao, texto: str, nomes: list[str] | None = None) -> list[dict[str, Any]]:
    """Os itens que podem servir, cada um com as contas que a nota soma ("contas"), os nomes do dia a dia dele que estão inteiros no pedido ("pelo_nome") e se a busca chegou a ele
    sem o nome ("da_busca")."""
    achados = parecidas(con, texto)[:100]
    maior = achados[0][1] if achados else 1.0
    descricoes = descricoes_do_catalogo(con, [a[0] for a in achados])
    achados = [a for a in achados if a[0] in descricoes]
    familias: Counter = Counter()
    for chave, nota, *_ in achados:
        familias[_nome(chave[0], descricoes[chave])] += nota / maior
    ditas = familias_dos_textos(con, [texto, *(nomes or [])])
    primeiras = [_nome(*f) for f, _ in sorted(ditas.items(), key=lambda x: -x[1])[:FAMILIAS_DITAS]]
    do_catalogo = encaixe_no_catalogo.para_o_modelo(con, texto, [f[:80] for f in dict.fromkeys([*primeiras, *(f for f, _ in familias.most_common(7))])])
    dos_nomes = pelos_nomes(con, nomes or [])
    faltam = [chave for chave in dos_nomes if chave not in descricoes]
    descricoes |= descricoes_do_catalogo(con, faltam)
    dos_nomes = {chave: x for chave, x in dos_nomes.items() if chave in descricoes}
    pede_servico = sum(n.lower().startswith("serviço") for n in nomes) / len(nomes) if nomes else 0.5
    lidos = {_chave(i): i for i in do_catalogo}
    for n, i in enumerate(do_catalogo):
        familias[_nome(i["tipo"] == "servico", i["descricao"])] += .35 / (1 + n / 8)
    lugar_da_familia = {f: n for n, (f, _) in enumerate(familias.most_common())}
    nas_compras = {chave: (nota / maior, n, *resto) for n, (chave, nota, *resto) in enumerate(achados)}
    no_catalogo = {_chave(i): n for n, i in enumerate(do_catalogo)}
    pelo_nome: dict[Chave, list[list[str]]] = defaultdict(list)
    for chave, nome in itens_pelo_nome(con, texto):
        pelo_nome[chave].append(nome)
    descricoes |= descricoes_do_catalogo(con, [chave for chave in pelo_nome if chave not in descricoes])
    pelo_nome = {chave: ditos for chave, ditos in pelo_nome.items() if chave in descricoes}
    da_busca = dict.fromkeys([*[a[0] for a in achados[:60]], *list(no_catalogo)[:60], *dos_nomes])
    entram = list(da_busca | dict.fromkeys(pelo_nome))
    compraram = quantos_compraram(con, entram)
    classes = {_chave(dict(l)): l["classe"] for l in con.execute(
        "SELECT tipo, codigo, coalesce(classe_nome, '') AS classe FROM item_do_catalogo_federal WHERE codigo = ANY(%s)", ([c for s, c in entram if (s, c) not in lidos],)).fetchall()}
    do_pedido, numeros = set(palavras(texto)), medidas(texto)
    dos_ditos = set(palavras(" ".join(nomes or [])))
    saida = []
    for chave in entram:
        descricao = " ".join((lidos[chave]["descricao"] if chave in lidos else descricoes[chave]).split())
        do_item, do_item_em_numero = set(palavras(descricao)), medidas(descricao)
        nota, lugar, exemplo, na_compra, na_descricao = nas_compras.get(chave, (0.0, None, "", 0.0, 0.0))
        do_nome_dito = dos_nomes.get(chave, (0.0, 0, 0, ""))
        nome = _nome(chave[0], descricao)
        do_nome = set(palavras(nome))
        iguais = numeros.intersection(do_item_em_numero)
        contas = {
            "compras": nota, "na_compra": na_compra, "na_descricao": na_descricao, "lugar_nas_compras": 1 / (1 + lugar / 3) if lugar is not None else 0.0, "familia": 1 / (1 + lugar_da_familia[nome] / 3) if nome in lugar_da_familia else 0.0,
            "lugar_no_catalogo": 1 / (1 + no_catalogo[chave] / 5) if chave in no_catalogo else 0.0, "palavras_do_pedido": len(do_pedido.intersection(do_item)) / max(1, len(do_pedido)),
            "medidas": len(iguais) / len(numeros) if numeros else 0.0, "compraram": math.log1p(compraram.get(chave, 0)) / 7, "tamanho": math.log1p(len(do_item)) / 4, "servico": float(chave[0]),
            "outra_medida": float(bool(numeros and do_item_em_numero and not iguais)), "compras_do_nome": do_nome_dito[0], "lugar_nas_do_nome": 1 / (1 + do_nome_dito[1] / 3) if do_nome_dito[2] else 0.0,
            "em_quantos_nomes": do_nome_dito[2] / max(1, len(nomes or [])), "nome_dito": len(dos_ditos.intersection(do_nome)) / max(1, len(do_nome)),
            "familia_dita": ditas.get((chave[0], (descricao if chave[0] else descricao.partition(",")[0]).strip().upper()), 0.0),
            "mesmo_jeito": abs(pede_servico - (not chave[0])) if nomes else 0.0}
        saida.append({"tipo": "servico" if chave[0] else "material", "codigo": chave[1], "descricao": descricao, "classe": lidos[chave]["classe"] if chave in lidos else classes.get(chave, ""),
                      "orgaos": compraram.get(chave, 0), "exemplo": (exemplo or do_nome_dito[3])[:120], "contas": contas,
                      "pelo_nome": pelo_nome.get(chave, []), "da_busca": chave in da_busca})
    return saida


def _produto_antes(texto: str, itens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Quem escreve só o nome de uma coisa quer a coisa (contato/encaixe_no_catalogo.py), menos quando as compras do país dizem, com folga, que aquele nome é de um serviço: "publicação de editais"
    e "oficina de dança" tinham o serviço certo na frente, e ele caía para o fim da lista. Quando o produto vai para a frente, os melhores serviços ficam entre os que o modelo lê."""
    melhor = {tipo: next((i["nota"] for i in itens if i["tipo"] == tipo), -9.0) for tipo in ("servico", "material")}
    if melhor["servico"] - melhor["material"] >= FOLGA_DO_SERVICO:
        return itens
    ordem = encaixe_no_catalogo.produto_antes(texto, itens)
    if ordem == itens:
        return itens
    servicos, corte = [i for i in ordem if i["tipo"] == "servico"][:SERVICOS_ENTRE_OS_LIDOS], FINALISTAS - SERVICOS_ENTRE_OS_LIDOS
    resto = [i for i in ordem if i not in servicos]
    return [*resto[:corte], *servicos, *resto[corte:]]


def _com_os_do_nome(lidos: list[dict[str, Any]], outros: list[dict[str, Any]], pelo_nome: dict[Chave, list[list[str]]]) -> list[dict[str, Any]]:
    """Os lidos e, depois deles, até PELO_NOME dos outros, com um nome do dia a dia inteiro no pedido. Eles vêm a mais e não tiram ninguém: a "manga" de "manga comprida protetor solar" traz uma muda de
    mangueira, e a camisa do lugar 20 continua lida. O nome que um dos lidos da mesma família já diz não conta, porque a busca já chegou à coisa: "caderno capa dura" não traz outro caderno. O de outra
    família conta: o biscoito de maizena não responde por quem pede maizena, que é o AMIDO."""
    dizem: dict[str, list[set[str]]] = defaultdict(list)
    for i in lidos:
        dizem[_nome(i["tipo"] == "servico", i["descricao"])].append(set(palavras(i["descricao"])))
    novos = {_chave(i): max((len(n) for n in pelo_nome.get(_chave(i), []) if not any(d.issuperset(n) for d in dizem[_nome(i["tipo"] == "servico", i["descricao"])])), default=0) for i in outros}
    return [*lidos, *sorted((i for i in outros if novos[_chave(i)]), key=lambda i: -novos[_chave(i)])[:PELO_NOME]]


def finalistas(con: db.Conexao, texto: str, nomes: list[str] | None = None) -> list[dict[str, Any]]:
    """Os FINALISTAS de maior nota, do mais para o menos provável, e os que só o nome do dia a dia achou. O primeiro é a sugestão que fica quando nenhum modelo responde."""
    pesos, todos = PESOS_COM_NOMES if nomes else PESOS, candidatos(con, texto, nomes)
    lista = [{**{k: v for k, v in c.items() if k not in ("contas", "pelo_nome", "da_busca")}, "nota": round(sum(pesos.get(k, 0.0) * v for k, v in c["contas"].items()), 3)} for c in todos]
    ordem, da_busca = sorted(lista, key=lambda i: (-i["nota"], i["codigo"])), {_chave(c) for c in todos if c["da_busca"]}
    lidos = _produto_antes(texto, [i for i in ordem if _chave(i) in da_busca])[:FINALISTAS]
    return _com_os_do_nome(lidos, [i for i in ordem if i not in lidos], {_chave(c): c["pelo_nome"] for c in todos if c["pelo_nome"]})
