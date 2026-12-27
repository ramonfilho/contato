"""Acha sozinho o preço de cada item do pedido nas compras públicas já concluídas, e diz quais preços valem e por que os outros não (27/12/2026).

Entrada: o texto do item (o que a pessoa escreveu, com a descrição do Catálogo Federal), a unidade e o dia da pesquisa.
O que acontece:
1- As palavras do item viram radicais no próprio Postgres, e cada uma pesa mais quando é rara na base e quando vem no começo do texto.
2- A procura começa pedindo as palavras de mais peso juntas e solta uma por vez, até ter preço bastante para comparar.
3- Cada preço achado ganha uma nota de semelhança. Fica quem é quase tão parecido quanto o melhor, na mesma unidade.
4- As regras do decreto municipal 826/2023 separam o que vale: compra do último ano primeiro (art. 5º, II). Com menos de três, entram as mais antigas, com o
   valor corrigido pelo IPCA e a conta à mostra (art. 5º, § 3º). O preço longe do preço do meio sai, com o motivo escrito (art. 6º, § 3º).
Saída: a lista dos preços, cada um com usa (sim ou não) e o motivo em frase inteira, e o valor do item, que é o preço do meio dos que valem.
"""
from __future__ import annotations

import datetime as dt
import functools
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

TABELA = "preco_de_compra_concluida"
_DE, _PARA = "áàâãäéèêëíìîïóòôõöúùûüç", "aaaaaeeeeiiiiooooouuuuc"
VETOR = "to_tsvector('portuguese', translate(lower({}), '" + _DE + "', '" + _PARA + "'))"   # a MESMA expressão do índice da migração 0058
MINIMO = 3                 # preços por item (decreto 826/2023, art. 6º)
FAIXA = 2.0                # sai o preço menor que a metade ou maior que o dobro do preço do meio
PARECIDOS = 11             # quantos preços entram na conta de um item
MOSTRA_FORA = 6            # quantos dos que não valem aparecem, com o motivo
ANOS_ANTIGOS = 4           # até quantos anos para trás a segunda procura vai
POR_PROCURA = 250
LONGE = 30                 # da 31ª palavra em diante a descrição fala do detalhe, e não do produto
NOME_NO_LUGAR = (1, 0.9, 0.75)   # a nota quando o nome do produto é a primeira palavra da descrição, a segunda ou vem depois
PESO_DA_QUANTIDADE = 0.03  # quanto a nota cai a cada vez que a quantidade muda dez vezes
FOLGAS = (0.1, 0.2, 0.3)   # quanto abaixo do mais parecido um preço ainda pode ficar: a segunda e a terceira só quando a primeira não dá três preços
SEMELHANCA_MINIMA = 0.4
QUEDA = 0.6               # quanto cada palavra pesa menos que a anterior: o começo do texto diz o que é, e o fim diz o detalhe
# palavras que estão em qualquer descrição e não dizem qual é o produto
GENERICAS = frozenset("aquisica compr material materia produt tip diversos divers fornec serv servic contrataca prestaca empres especializ confec item und unidad unid "
                      "marc model conform descrica descrit especificaca caracteristic minim maxim aproxim qualidad primeir boa registr prec eventual futur licitaca global lot unic "
                      "continu cot ampl concorrent exclus reserv apresent rot regional fornecedor contrat objet execuca atend necess".split())
_UNIDADES = {
    "unidade": "un und uni unid unidade unidades uniade peca pecas pc pca cada", "par": "par pares", "caixa": "cx caixa caixas", "pacote": "pct pacote pacotes pac pcte",
    "conjunto": "cj conj conjunto conjuntos kit kits jogo jogos jg", "quilo": "kg quilo quilos quilograma quilogramas kilo kilograma kgs", "litro": "l lt litro litros lts",
    "metro": "m mt metro metros mts ml", "metro quadrado": "m2 m² metroquadrado", "metro cúbico": "m3 m³ metrocubico", "serviço": "sv serv servico servicos srv",
    "mês": "mes meses mensal", "hora": "h hr hora horas", "diária": "diaria diarias dia", "frasco": "fr frasco frascos fco", "rolo": "rl rolo rolos", "galão": "gl galao galoes",
    "saco": "sc saco sacos", "resma": "rs resma resmas", "tubo": "tb tubo tubos", "comprimido": "comp cp comprimido comprimidos cpr", "ampola": "amp ampola ampolas ap",
    "balde": "bd balde baldes", "lata": "lata latas", "fardo": "fd fardo fardos", "bloco": "bl bloco blocos", "quilômetro": "km quilometro quilometros",
}
_DA_SIGLA = {s: nome for nome, siglas in _UNIDADES.items() for s in siglas.split()}


def unidade(texto: str | None) -> str | None:
    """O nome comum de uma unidade de medida ("UND", "UNIDADE" e "PÇ" são unidade). A que está fora da lista volta como veio, e None é a fonte que não diz.
    Um serviço contratado por "unidade" ou por "serviço" é a mesma coisa: uma execução."""
    limpo = (texto or "").lower().translate(str.maketrans(_DE, _PARA)).split("(")[0].strip()
    nome = _DA_SIGLA.get(limpo.replace(" ", "").strip(".-/")) or _DA_SIGLA.get((limpo.split() or [""])[0].strip(".,-/")) or limpo or None
    return "unidade" if nome == "serviço" else nome


@functools.lru_cache(maxsize=1)
def _ipca() -> dict[str, float]:
    return json.loads((Path(__file__).parent / "dados" / "ipca.json").read_text(encoding="utf-8"))["indice"]


def correcao(de: dt.date, ate: dt.date) -> dict[str, Any]:
    """A conta da inflação entre dois dias: o número do IPCA no mês da compra e no último mês publicado até o dia da pesquisa, e quantas vezes ele cresceu."""
    indice = _ipca()
    meses = sorted(indice)
    ultimo = max((m for m in meses if m < ate.strftime("%Y-%m")), default=meses[0])
    comeco = max(min(de.strftime("%Y-%m"), ultimo), meses[0])
    return {"de": comeco, "ate": ultimo, "indice_de": indice[comeco], "indice_ate": indice[ultimo], "vezes": max(indice[ultimo] / indice[comeco], 1.0)}


def meio(valores: Sequence[float]) -> float | None:
    s = sorted(valores)
    if not s:
        return None
    return s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2


def palavras(con: Any, texto: str, maximo: int = 14) -> list[tuple[str, float]]:
    """Os radicais do texto, na ordem em que vêm, com o peso de cada um. O primeiro que diz algo é o nome do produto."""
    linhas = con.execute(
        f"SELECT t.lexeme AS palavra, t.positions[1] AS lugar, COALESCE(p.vezes, 1) AS vezes FROM unnest({VETOR.format('%s')}) AS t "
        "LEFT JOIN palavra_dos_precos p ON p.palavra = t.lexeme ORDER BY 2", (texto,)).fetchall()
    uteis = [l for l in linhas if l["palavra"] not in GENERICAS and (len(l["palavra"]) > 1 or l["palavra"].isdigit())] or linhas
    # raridade vezes lugar: a palavra do começo diz o que é, e a do fim diz o detalhe
    return [(l["palavra"], math.log(4_000_000 / (l["vezes"] + 20)) / (1 + QUEDA * k)) for k, l in enumerate(uteis[:maximo])]


def _procura(con: Any, pedidas: Sequence[str], de: dt.date, ate: dt.date) -> list[dict]:
    consulta = " & ".join("'" + p.replace("'", "''") + "'" for p in pedidas)
    return con.execute(
        f"SELECT p.id, p.dia, p.quantidade, p.preco::float8 AS preco, p.unidade, p.compra, p.descricao, p.orgao_id, p.empresa_id, "
        f"(SELECT array_agg(t.lexeme ORDER BY t.positions[1]) FROM unnest({VETOR.format('p.descricao')}) AS t) AS radicais "
        f"FROM {TABELA} p WHERE {VETOR.format('p.descricao')} @@ %s::tsquery AND p.dia > %s AND p.dia <= %s ORDER BY p.dia DESC LIMIT {POR_PROCURA}",
        (consulta, de, ate)).fetchall()


def _semelhanca(pesos: Sequence[tuple[str, float]], linha: Mapping[str, Any]) -> float:
    """De 0 a 1: quanto do peso das palavras do item a descrição tem. A palavra que só aparece no fim da descrição vale metade."""
    uteis = [w for w in linha["radicais"] if w not in GENERICAS]
    lugar = {w: k for k, w in enumerate(uteis)}
    nota = sum(p * (1 if lugar[w] < LONGE else 0.5) for w, p in pesos if w in lugar) / (sum(p for _, p in pesos) or 1)
    # "REDE para trave" não é trave: o nome do produto vem no começo da descrição, fora os números e os códigos do órgão
    nome = lugar.get(pesos[0][0], 99) - sum(1 for w in uteis[:lugar.get(pesos[0][0], 0)] if any(c.isdigit() for c in w))
    return nota * NOME_NO_LUGAR[min(nome, 2)]


def candidatos(con: Any, pesos: Sequence[tuple[str, float]], de: dt.date, ate: dt.date, bastam: int = 40) -> dict[int, dict]:
    """Os preços que têm as palavras do item. Começa com as de mais peso juntas e solta uma por vez, sem nunca soltar o nome do produto."""
    if not pesos:
        return {}
    nome, resto = pesos[0][0], sorted(pesos[1:], key=lambda x: -x[1])
    achados: dict[int, dict] = {}
    for quantas in [n for n in (6, 4, 3, 2, 1) if n <= len(resto)] or [0]:
        for linha in _procura(con, [nome, *(w for w, _ in resto[:quantas])], de, ate):
            achados.setdefault(linha["id"], dict(linha))
        if len(achados) >= bastam:
            break
    for linha in achados.values():
        linha["nota"] = _semelhanca(pesos, linha)
    return achados


def _sem_repetir(linhas: Sequence[dict]) -> list[dict]:
    """O mesmo órgão com o mesmo preço é uma compra só, escrita em mais de um contrato."""
    vistos, saida = set(), []
    for l in linhas:
        chave = (l["orgao_id"], round(l["preco"], 2))
        if chave not in vistos:
            vistos.add(chave)
            saida.append(l)
    return saida


def _motivo(l: dict, quer: str | None, corte: float, um_ano: dt.date) -> str:
    if quer and unidade(l["unidade"]) not in (quer, None):
        return f"A unidade é outra: {(l['unidade'] or '').lower()}, e o pedido é por {quer}."
    if l["nota"] < corte:
        return "Há outros preços de um produto mais parecido com o pedido."
    if l["dia"] <= um_ano:
        return "A compra tem mais de um ano, e já há três preços do último ano."
    return "Já há preços bastantes do mesmo produto."


def _que_servem(mesma: Sequence[dict], um_ano: dt.date) -> tuple[list[dict], float]:
    """Os preços do produto, primeiro os do último ano, e a nota mínima que valeu. A folga só cresce quando a menor não dá três preços."""
    novos, antigos, corte = [], [], 1.0
    for folga in FOLGAS:
        corte = max(mesma[0]["nota"] - folga, SEMELHANCA_MINIMA)
        parecidos = [l for l in mesma if l["nota"] >= corte]
        novos = [l for l in parecidos if l["dia"] > um_ano][:PARECIDOS]
        antigos = [l for l in parecidos if l["dia"] <= um_ano]
        if len(novos) >= MINIMO:
            return novos, corte
        if len(novos) + len(antigos) >= MINIMO:
            break
    return [*novos, *antigos[:PARECIDOS - len(novos)]], corte


def escolher(linhas: Sequence[dict], hoje: dt.date, quer: str | None, quantidade: float | None = None) -> list[dict]:
    """Separa os preços que valem dos que não valem. Cada um sai com usa, motivo, antigo, vale (o preço que entra na conta) e a correção, quando há."""
    if not linhas:
        return []
    um_ano = hoje - dt.timedelta(days=365)
    if quantidade and PESO_DA_QUANTIDADE:
        linhas = [{**l, "nota": l["nota"] - PESO_DA_QUANTIDADE * (abs(math.log10(l["quantidade"] / quantidade)) if l["quantidade"] else 1)} for l in linhas]
    ordem = _sem_repetir(sorted(linhas, key=lambda l: (-round(l["nota"], 2), -l["dia"].toordinal())))
    mesma = [l for l in ordem if unidade(l["unidade"]) in (quer, None)] if quer else ordem
    servem, corte = _que_servem(mesma, um_ano) if mesma else ([], SEMELHANCA_MINIMA)
    saida = []
    for l in servem:
        conta = correcao(l["dia"], hoje) if l["dia"] <= um_ano else None
        saida.append({**l, "antigo": conta is not None, "conta": conta, "vale": round(l["preco"] * (conta["vezes"] if conta else 1), 2), "usa": True, "motivo": ""})
    centro = meio([l["vale"] for l in saida])
    if len(saida) >= MINIMO and centro:
        for l in saida:
            if not centro / FAIXA <= l["vale"] <= centro * FAIXA:
                l["usa"] = False
                l["motivo"] = f"O preço é {'menor que a metade' if l['vale'] < centro else 'maior que o dobro'} do preço do meio dos outros."
    dentro = {l["id"] for l in saida}
    fora = [l for l in ordem if l["id"] not in dentro and l["nota"] >= SEMELHANCA_MINIMA]
    for l in fora[:MOSTRA_FORA]:
        saida.append({**l, "antigo": l["dia"] <= um_ano, "conta": None, "vale": None, "usa": False, "motivo": _motivo(l, quer, corte, um_ano)})
    return saida


def achar(con: Any, texto: str, quer: str | None, hoje: dt.date, quantidade: float | None = None) -> list[dict]:
    """Os preços de um item, já separados. Procura no último ano, e só vai às compras antigas quando não há três preços que valem."""
    pesos = palavras(con, texto)
    um_ano, quer = hoje - dt.timedelta(days=365), unidade(quer)
    linhas = candidatos(con, pesos, um_ano, hoje)
    escolhidos = escolher(list(linhas.values()), hoje, quer, quantidade)
    if sum(l["usa"] for l in escolhidos) < MINIMO:
        linhas |= candidatos(con, pesos, hoje - dt.timedelta(days=365 * (1 + ANOS_ANTIGOS)), um_ano)
        escolhidos = escolher(list(linhas.values()), hoje, quer, quantidade)
    return escolhidos
