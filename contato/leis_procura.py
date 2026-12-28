"""Os dois caminhos que chegam na norma sem depender de fato: a procura direta nas obrigações e as normas que outros órgãos citaram (28/12/2026).

Para que serve: em duas provas às cegas a lei achou 66% das obrigações que dariam prejuízo, e em 14 das 40 que escaparam nenhum fato abriu a norma. A botina de segurança saiu sem a NR-6.
Entrada: as frases da compra (o objeto, os itens e o que a IA mandou procurar), com o vetor de sentido de cada uma, e o texto dos editais parecidos de outros órgãos.
O que acontece:
1- procurar: cada frase olha todas as obrigações lidas, por palavra (a palavra rara pesa mais) e por sentido (quantos dos 768 sinais são iguais). As listas entram em rodízio: a primeira de cada
   uma, depois a segunda, e assim nenhuma frase fica sem resposta porque outra tem muitas.
2- normas_citadas: acha no texto do edital o nome e o número de cada norma, e os artigos que ele cita dela. registros_pedidos acha o registro que ele pede pela sigla (Renasem, Ibama), mesmo sem a lei.
3- dos_editais: a norma que quase todo edital cita não diz nada desta compra, e sai pela frequência medida em contato/dados/leis/citadas_em_editais.json. A que está na base abre as obrigações dela, e a
   que não está vira aviso, com o nome dela e o órgão que citou.
Saída: obrigações no formato de leis_obrigacoes.candidatas, e a lista de avisos. Não chama IA e não grava nada.
Os sinais de cada obrigação vêm prontos no pacote: scripts/sentido_das_obrigacoes.py calcula no Mac, e a carga da noite os grava com a obrigação.
Quem usa: contato/leis_obrigacoes.py, pela operação leis.procuradas do banco. Como se prova: tests/test_leis_procura.py.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from functools import lru_cache
from pathlib import Path

from contato import db, leis_obrigacoes
from contato.leis_citadas import _simples
from contato.leis_corte import so_espacos
from contato.leis_guardadas import PedidoInvalido
from contato.leis_obrigacoes import _leitura_que_vale

SINAIS = 768
POR_LISTA = 40                      # quantas obrigações cada frase traz por palavra, e quantas por sentido
LIMITE = 150                        # e quantas ficam depois do rodízio
RESPONDE_ATE = 6                    # a obrigação responde à frase quando está entre as seis primeiras dela
PRIMEIRAS = 1                       # e a primeira por palavra e a primeira por sentido chegam à escolha sem passar pelo filtro
POR_NORMA_CITADA = 6                # quantas obrigações entram de cada norma que um edital parecido citou sem dizer o artigo
DAS_CITADAS = 60                    # e quantas no total
GERAL_DEMAIS = 0.20                 # a norma que um em cada cinco editais cita, de qualquer objeto, não diz nada desta compra
CITADAS = Path(__file__).parent / "dados" / "leis" / "citadas_em_editais.json"
COMUM_DEMAIS = 0.15                 # a palavra que está em mais de 15% das obrigações não escolhe nada
MAXIMO_DE_FRASES = 40


def sinais(vetor: Sequence[float], centro: Sequence[float]) -> str:
    """O vetor do pedido em 768 sinais: 1 no número que passa da média dos pedidos."""
    if len(vetor) != SINAIS or len(centro) != SINAIS:
        raise PedidoInvalido(f"o vetor da frase tem de ter {SINAIS} números")
    return "".join("1" if v > c else "0" for v, c in zip(vetor, centro, strict=True))


def frases_da_compra(objeto: str, itens: str, ficha: dict) -> list[str]:
    """O que se procura: o objeto, cada item, o resumo e as exigências que a IA mandou procurar."""
    partes = [so_espacos(objeto), *(so_espacos(x) for x in re.split(r";|\n", itens)), f"{ficha['objeto']}, {ficha['uso']}", ficha.get("itens") or "", *ficha.get("procurar", ())]
    return list(dict.fromkeys(x[:300] for x in partes if len(x) > 3))[:MAXIMO_DE_FRASES]


_PROCURA = """
WITH f AS MATERIALIZED (SELECT ord, texto, sinais FROM unnest(%(textos)s::text[], %(sinais)s::text[]) WITH ORDINALITY AS u(texto, sinais, ord)),
     olhadas AS MATERIALIZED (SELECT id, palavras, sentido FROM obrigacao_da_lei WHERE %(leis)s::text[] IS NULL OR lei = ANY(%(leis)s::text[])),
     raiz AS MATERIALIZED (SELECT DISTINCT f.ord, w.lexeme FROM f, unnest(to_tsvector('portuguese'::regconfig, normaliza_busca(f.texto))) w),
     tem AS MATERIALIZED (SELECT o.id, w.lexeme FROM olhadas o, unnest(o.palavras) w WHERE w.lexeme IN (SELECT lexeme FROM raiz)),
     peso AS MATERIALIZED (SELECT lexeme, ln((t.n + 1) / (count(*) + 0.5)) AS vale FROM tem CROSS JOIN (SELECT count(*)::float AS n FROM olhadas) t
                           GROUP BY lexeme, t.n HAVING count(*) <= greatest(t.n * %(comum)s, 20)),
     palavra AS (SELECT r.ord, tem.id, sum(p.vale) AS nota FROM raiz r JOIN peso p USING (lexeme) JOIN tem USING (lexeme) GROUP BY r.ord, tem.id),
     listas AS (SELECT ord, id, row_number() OVER (PARTITION BY ord ORDER BY nota DESC, id) AS posto FROM palavra
                UNION ALL
                SELECT f.ord, s.id, s.posto FROM f, LATERAL (SELECT d.id, row_number() OVER (ORDER BY d.longe, d.id) AS posto FROM (
                    SELECT o.id, bit_count(f.sinais::bit(768) # o.sentido) AS longe FROM olhadas o WHERE o.sentido IS NOT NULL ORDER BY longe, o.id LIMIT %(por_lista)s) d) s
                WHERE f.sinais <> '')
SELECT l.id, min(l.posto)::int AS posto, sum(1.0 / (20 + l.posto))::float AS soma, o.lei, o.artigo,
       coalesce(array_agg(DISTINCT l.ord::int - 1) FILTER (WHERE l.posto <= %(responde)s), '{}') AS frases,
       coalesce(array_agg(DISTINCT l.ord::int - 1) FILTER (WHERE l.posto <= %(primeiras)s), '{}') AS primeiras
FROM listas l JOIN obrigacao_da_lei o USING (id) WHERE l.posto <= %(por_lista)s GROUP BY l.id, o.lei, o.artigo ORDER BY posto, soma DESC, l.id"""


def postos(con: db.Conexao, frases: Sequence[dict], por_lista: int = POR_LISTA, leis: Sequence[str] | None = None) -> list[dict]:
    """[{id, posto, soma, lei, artigo, frases, primeiras}], do melhor para o pior. A frase sem os sinais procura só por palavra, e `leis` olha só essas normas."""
    if not isinstance(frases, (list, tuple)) or not 0 < len(frases) <= MAXIMO_DE_FRASES or not all(
            isinstance(x, dict) and isinstance(x.get("texto"), str) and re.fullmatch(r"(?:[01]{768})?", str(x.get("sinais") or "")) for x in frases):
        raise PedidoInvalido(f"as frases têm de ser de 1 a {MAXIMO_DE_FRASES}, cada uma com o texto e os {SINAIS} sinais, ou sem eles")
    return [dict(x) for x in con.execute(_PROCURA, {"textos": [x["texto"][:300] for x in frases], "sinais": [x.get("sinais") or "" for x in frases],
                                                    "comum": COMUM_DEMAIS, "por_lista": por_lista, "responde": RESPONDE_ATE, "primeiras": PRIMEIRAS, "leis": None if leis is None else list(leis)}).fetchall()]


_COLUNAS = """SELECT o.id, o.lei, l.nome, l.vale_em, l.endereco, o.artigo, o.dispositivos, o.trecho, o.obriga, o.quem, o.quando, o.quando_nao, o.fatos, o.frase, o.impressao, h.leitura_anterior
FROM ({hoje}) h JOIN obrigacao_da_lei o USING (lei, artigo, impressao) JOIN lei_guardada l ON l.chave = o.lei WHERE (l.vale_em = 'Brasil' OR l.vale_em = ANY(%s)) AND """


def _linhas(con: db.Conexao, achadas: Sequence[dict], onde: Sequence[str], limite: int) -> list[dict]:
    """As obrigações achadas, com o texto da lei de hoje, na ordem em que foram achadas."""
    achadas = [x for x in achadas if x["lei"] not in leis_obrigacoes.a_conferir()][:limite * 2]        # a folga cobre a que mudou de texto e a que vale em outro lugar
    if not achadas:
        return []
    linhas = {x["id"]: dict(x) for x in con.execute(_COLUNAS.format(hoje=_leitura_que_vale()) + "o.id = ANY(%s)",
                                                    (sorted({x["lei"] for x in achadas}), list(onde), [x["id"] for x in achadas])).fetchall()}
    return [{**linhas[x["id"]], "frases": x["frases"], "primeiras": x["primeiras"]} for x in achadas if x["id"] in linhas][:limite]


def procurar(con: db.Conexao, frases: Sequence[dict], *, onde: Sequence[str] = (), limite: int = LIMITE) -> list[dict]:
    """As obrigações do texto de hoje que mais parecem com as frases da compra, em rodízio entre as frases."""
    return _linhas(con, postos(con, frases), onde, limite)


# ---------- as normas que outros órgãos citaram em compras parecidas ----------

_ORGAOS = (r"anvisa|inmetro|conama|contran|confea|cau/?br|cofen|cfm|cfmv|coffito|cmed|cnen|antt|anp|anatel|aneel|abnt|copam|fnde|cd/fnde|gm/ms|ms|svs/ms|svs|sas/ms|sas|gm|mte|mtp|mtb|mapa|sda|"
           r"seges/me|seges/mgi|seges|slti|rfb|srf|stn|cnas|ibama|cgu|me|mgi|mpog|mj|dpf|dg/pf|pf|sesmt|seplag|ses|semad|igam|ief|cvs")
_CITADA = re.compile(rf"\b(lei complementar|lei|decreto[- ]lei|decreto|medida provisoria|portaria(?: (?:interministerial|conjunta|normativa|de consolidacao))?|resolucao(?: (?:da diretoria colegiada|normativa|re))?"
                     rf"(?:[ -]*\(?rdc\)?)?|rdc|instrucao normativa|in|deliberacao normativa|decisao normativa|instrucao tecnica|norma regulamentadora|nr|(?:abnt )?(?:nbr|iso)(?: (?:iso|iec|nm|en))*)\b"
                     rf"((?:[ ,/-]+(?:da|do|dos|de|n|federal|estadual|municipal|distrital|{_ORGAOS})\b)*)[ /.:-]*(?:n(?:umero|r|[.ºo°])* ?[.ºo°]* ?)?0*(\d{{1,3}}(?:\.\d{{3}})+|\d{{1,6}})"
                     rf"(?: ?[/-] ?(\d{{4}}|\d\d)\b|,? de (?:\d{{1,2}}[ºo°]? ?(?:de|/|\.) ?)?(?:[a-z]{{3,9}}|\d\d)? ?(?:de|/|\.)? ?(\d{{4}})\b)?")
_FAMILIA = {"lei": "lei", "lei complementar": "lei complementar", "decreto": "decreto", "decreto lei": "decreto lei", "rdc": "resolucao", "in": "instrucao normativa", "nr": "nr",
            "norma regulamentadora": "nr", "instrucao tecnica": "instrucao tecnica"}
_ESCRITO = {"lei": "Lei", "lei complementar": "Lei Complementar", "decreto": "Decreto", "decreto lei": "Decreto-Lei", "nr": "NR", "nbr": "ABNT NBR", "resolucao": "Resolução", "portaria": "Portaria",
            "instrucao normativa": "Instrução Normativa", "medida provisoria": "Medida Provisória", "deliberacao normativa": "Deliberação Normativa", "decisao normativa": "Decisão Normativa",
            "instrucao tecnica": "Instrução Técnica"}


def _familia(tipo: str) -> str:
    """O tipo da norma, como o edital ou a base escreve, numa palavra só para os dois."""
    tipo = re.sub(r"[_\- ]+", " ", tipo).strip()
    if tipo in _FAMILIA:
        return _FAMILIA[tipo]
    return "nbr" if re.search(r"\b(nbr|iso)\b", tipo) else next((f for f in ("resolucao", "portaria", "instrucao normativa", "deliberacao normativa", "decisao normativa", "medida provisoria") if tipo.startswith(f)),
                                                                 "deliberacao normativa" if tipo.startswith("deliberacao") else tipo)


_REGISTRO = re.compile(r"\b([Rr]egistr[oa]|[Ii]nscri[çc][ãa]o|[Cc]adastr[oa]|[Ll]icen[çc]a|[Aa]lvar[áa]|[Aa]utoriza[çc][ãa]o|[Cc]ertificad[oa]|[Cc]ertifica[çc][ãa]o|[Ll]audo|[Cc]redenciamento|[Ss]elo|[Hh]abilita[çc][ãa]o)\b"
                       r"([^.;:]{0,50}?)\b([A-Z]{3,12})\b")


def registros_pedidos(texto: str) -> dict[str, dict]:
    """{"registro RENASEM": {nome, artigos, trecho}}: o registro, a licença ou o certificado que o edital pede pelo nome do cadastro ou do órgão, mesmo sem citar a lei. A palavra escrita em
    maiúscula só por enfeite, que o mesmo edital também escreve em minúscula, não é sigla."""
    texto = re.sub(r"\s+", " ", texto)
    minusculas = set(re.findall(r"[a-zà-ú]{3,12}", texto))
    saida: dict[str, dict] = {}
    for m in _REGISTRO.finditer(texto):
        sigla = m.group(3)
        if sigla.lower() not in minusculas:
            saida.setdefault(f"registro {sigla}", {"nome": f"{m.group(1).capitalize()} {sigla}", "artigos": [], "trecho": so_espacos(texto[max(0, m.start() - 60):m.end() + 110])})
    return saida


def normas_citadas(texto: str) -> dict[str, dict]:
    """{"lei 10711/2003": {nome, artigos, trecho}}. A norma municipal e a estadual de outro lugar não valem aqui e ficam de fora, e a que não diz o ano só entra quando é NR ou NBR."""
    texto = re.sub(r"\s+", " ", texto)                          # o PDF traz espaços e quebras de linha no meio do nome da norma
    simples = _simples(texto)
    saida: dict[str, dict] = {}
    for m in _CITADA.finditer(simples):
        familia, onde = _familia(m.group(1)), m.group(2)
        numero, ano = int(m.group(3).replace(".", "")), m.group(4) or m.group(5)
        if re.search(r"municipal|estadual|distrital", onde + simples[m.end():m.end() + 14]) or (not ano and familia not in ("nr", "nbr")) or not numero:
            continue
        ano = (ano if len(ano) == 4 else ("20" if int(ano) < 50 else "19") + ano) if ano and familia not in ("nr", "nbr") else ""
        if familia == "nr" and numero > 38 or (ano and not 1910 <= int(ano) <= 2100):
            continue
        chave = f"{familia} {numero}" + (f"/{ano}" if ano else "")
        orgao = next(iter(re.findall(rf"\b({_ORGAOS})\b", onde)), "")
        escrito = f"{numero:,}".replace(",", ".") if familia not in ("nr", "nbr") else str(numero)
        a = saida.setdefault(chave, {"nome": " ".join(x for x in ("RDC" if "rdc" in m.group(1) else _ESCRITO.get(familia, familia.capitalize()), orgao.upper(), escrito) if x) + (f"/{ano}" if ano else ""),
                                     "artigos": [], "trecho": so_espacos(texto[max(0, m.start() - 110):m.end() + 60])})
        antes = simples[max(0, m.start() - 60):m.start()]
        for x in re.findall(r"\bart(?:igo|s)?\b\.? *(\d+)", antes[antes.rfind(";") + 1:]) + re.findall(r"^[ ,.(]*(?:em seu |no )?art(?:igo|s)?\b\.? *(\d+)", simples[m.end():m.end() + 30]):
            if x not in a["artigos"]:
                a["artigos"].append(x)
    return saida


@lru_cache(maxsize=1)
def frequencia() -> dict[str, float]:
    """{norma: a parte dos editais, de qualquer objeto, que a cita}. Quem refaz: scripts/normas_citadas_em_editais.py."""
    return json.loads(CITADAS.read_text(encoding="utf-8"))["normas"]


def juntar_citadas(editais: Iterable[dict], geral: dict[str, float] | None = None) -> list[dict]:
    """[{norma, nome, artigos, trecho, orgaos}] das normas e dos registros que os editais parecidos citam e que não são de toda compra. Cada edital é {orgao, texto}, e o que mais órgãos citam vem primeiro."""
    geral, juntas = frequencia() if geral is None else geral, {}
    for e in editais:
        for norma, x in (normas_citadas(e["texto"]) | registros_pedidos(e["texto"])).items():
            if geral.get(norma, 0) < GERAL_DEMAIS:
                y = juntas.setdefault(norma, {"norma": norma, "nome": x["nome"], "artigos": [], "trecho": x["trecho"], "orgaos": []})
                y["artigos"] = sorted({*y["artigos"], *x["artigos"]}, key=int)
                y["orgaos"] += [e["orgao"]] if e["orgao"] not in y["orgaos"] else []
    return sorted(juntas.values(), key=lambda y: (-len(y["orgaos"]), geral.get(y["norma"], 0), y["norma"]))


def das_citadas(con: db.Conexao, citadas: Sequence[dict], frases: Sequence[dict], *, onde: Sequence[str] = ()) -> dict:
    """As obrigações das normas citadas que estão na base, e a lista das que não estão. Do artigo citado vem tudo, e da norma citada inteira vêm as mais próximas da compra."""
    if not isinstance(citadas, (list, tuple)) or not all(isinstance(x, dict) and isinstance(x.get("norma"), str) and isinstance(x.get("artigos"), list) for x in citadas):
        raise PedidoInvalido("citadas tem de ser uma lista de {norma, artigos}")
    base: dict[str, list[str]] = {}
    for x in con.execute("SELECT chave, tipo, numero, ano FROM lei_guardada WHERE em_vigor").fetchall():
        familia = _familia(x["tipo"])
        base.setdefault(f"{familia} {x['numero']}" + ("" if familia == "nr" else f"/{x['ano']}"), []).append(x["chave"])
    dentro = {lei: {str(a) for a in x["artigos"]} for x in citadas for lei in base.get(x["norma"], ())}
    por_norma: dict[str, int] = {}
    achadas = []
    for x in postos(con, frases, por_lista=400, leis=sorted(dentro)) if dentro else []:
        pedido = re.match(r"\d+", x["artigo"]) and re.match(r"\d+", x["artigo"]).group() in dentro[x["lei"]]
        por_norma[x["lei"]] = por_norma.get(x["lei"], 0) + (not pedido)
        if pedido or por_norma[x["lei"]] <= POR_NORMA_CITADA:
            achadas.append(x)
    return {"obrigacoes": _linhas(con, achadas, onde, DAS_CITADAS), "fora": [x["norma"] for x in citadas if x["norma"] not in base]}
