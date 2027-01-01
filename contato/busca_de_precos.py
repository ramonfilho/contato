"""Acha sozinho o preço de cada item do pedido nas compras públicas já concluídas, e diz quais preços valem e por que os outros não (27/12/2026).

Entrada: o texto do item (o que a pessoa escreveu, com a descrição do Catálogo Federal), a unidade e o dia da pesquisa.
O que acontece:
1- As palavras do item viram radicais no próprio Postgres, e cada uma pesa mais quando é rara na base e quando vem no começo do texto.
2- A procura começa pedindo as palavras de mais peso juntas e solta uma por vez, até ter preço bastante para comparar. Ela vai do mês mais novo para trás.
3- Cada preço achado ganha uma nota de semelhança. Os mais parecidos vão ao modelo pequeno (contato/juiz_dos_precos.py), que diz se cada um é o mesmo item na mesma unidade, o mesmo
   em outra unidade ou outro. Só os dois primeiros entram (`escolher_conferidos`). Sem a resposta dele, fica quem é quase tão parecido quanto o melhor, na mesma unidade (`achar`).
4- As regras do decreto municipal 826/2023 separam o que vale: compra do último ano primeiro (art. 5º, II). Com menos de três, entram as mais antigas, com o
   valor corrigido pelo IPCA e a conta à mostra (art. 5º, § 3º). O preço fora da faixa sai, com o motivo escrito (REGRA_DO_DESCARTE).
Saída: a lista dos preços, cada um com usa (sim ou não) e o motivo em frase inteira, e o valor do item, que é o preço do meio dos que valem.
"""
from __future__ import annotations

import datetime as dt
import functools
import json
import math
import re
import statistics
from collections.abc import Callable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

TABELA = "preco_de_compra_concluida"
_DE, _PARA = "áàâãäéèêëíìîïóòôõöúùûüç", "aaaaaeeeeiiiiooooouuuuc"
VETOR = "to_tsvector('portuguese', translate(lower({}), '" + _DE + "', '" + _PARA + "'))"   # a MESMA expressão do índice da migração 0058
# o que o índice da migração 0058 guarda: as palavras e o mês da compra, para a procura ler só os meses que pede. Sem o mês, uma palavra comum lia todas as compras dela para pôr em ordem
INDICE = VETOR.format("descricao") + " || array_to_tsvector(ARRAY['mes:' || ((extract(year FROM dia) * 12 + extract(month FROM dia))::integer)::text])"
MINIMO = 3                 # preços por item (decreto 826/2023, art. 6º)
# De onde vem: o decreto 826/2023 pede critério fundamentado e descrito no processo (art. 6º, § 3º), sem dizer qual. O guia que ele cita (art. 4º, parágrafo único, e art. 5º, V) é o
# Caderno de Logística, e o de pesquisa de preços traz este critério nas páginas 26 e 27, com o texto da Portaria nº 449/2021 do Ministério da Justiça, art. 5º, § 1º.
REGRA_DO_DESCARTE = ("Saem da conta o preço maior que a média mais o desvio padrão (excessivamente elevado) e o menor que a média menos o desvio padrão (inexequível). O critério é o do Caderno "
                     "de Logística, Pesquisa de Preços, do governo federal (versão 1.0, de 2024, páginas 26 e 27), pedido pelo art. 6º, § 3º, do decreto 826/2023. Quando os preços variam pouco (desvio padrão de até 25% da média), nenhum "
                     "sai, como orienta o Manual de pesquisa de preços do Superior Tribunal de Justiça (edição 2021, pergunta XVIII).")
VARIA_POUCO = 0.25         # até aqui o desvio padrão, dividido pela média, diz que não há preço extremo, e nenhum sai (Manual de pesquisa de preços do STJ, edição 2021, pergunta XVIII)
MEIO_CENTAVO = 0.005
PARECIDOS = 11             # quantos preços entram na conta de um item
MOSTRA_OUTROS = 20         # quantos dos que a conferência disse que são outro item ficam guardados, com o motivo
MOSTRA_FORA = 6            # quantos dos que não valem aparecem, com o motivo
ANOS_ANTIGOS = 4           # até quantos anos para trás a segunda procura vai
POR_PROCURA = 250
MESES_DE_UMA_VEZ = 3       # a procura lê os 3 meses mais novos, e só quando não bastam lê os 9 de antes, e depois os 27
CONFERE_NOVOS, CONFERE_ANTIGOS = 40, 20   # quantos preços do último ano, e quantos de antes, vão ao modelo pequeno
NOTA_PARA_CONFERIR = 0.3
MOSTRA_TIRADAS = 10
TIRA_AS_RARAS = 4          # quantas procuras um item sem nenhum achado faz, cada uma sem a palavra mais rara da anterior
PESO_DO_OUTRO_NOME = 0.6   # quanto vale a semelhança com um outro nome do item, perto da semelhança com o texto dele
LONGE = 30                 # da 31ª palavra em diante a descrição fala do detalhe, e não do produto
NOME_NO_LUGAR = (1, 0.9, 0.75)   # a nota quando o nome do produto é a primeira palavra da descrição, a segunda ou vem depois
PESO_DA_QUANTIDADE = 0.06  # quanto a nota cai a cada vez que a quantidade muda dez vezes
FOLGAS = (0.05, 0.1, 0.2, 0.3)   # quanto abaixo do mais parecido um preço ainda pode ficar: a seguinte só quando a de antes não deixa três preços que valem
SEMELHANCA_MINIMA = 0.4
ESPALHADO_SEM_DETALHE = 2.0   # o mesmo, para o pedido que só diz o nome da coisa ("tablet"): a memória e a tela mudam o preço, e o pedido não diz nenhuma
ESPALHADO = 3.0           # o maior preço que vale, dividido pelo menor: daqui para cima o valor do meio é incerto
# a frase das compras em dúvida até a conta 2 (pesquisa_de_precos.CONTA), quando o item esperava a pessoa
FALTA_A_MEDIDA = "Falta escolher a medida deste item. O preço entra na conta com a sua resposta."
MIL = 1000                # um serviço contado aos milhares é pago por uma medida, e não pelo contrato inteiro
COMPRA_CONTADA = 100      # daqui para cima a compra foi paga por unidade mesmo, e não pelo contrato inteiro
SEPARA = 1.4              # quantas vezes o preço do meio de um tipo passa o do outro, para valer a pena perguntar
QUEDA = 0.6               # quanto cada palavra pesa menos que a anterior: o começo do texto diz o que é, e o fim diz o detalhe
# palavras que estão em qualquer descrição e não dizem qual é o produto
GENERICAS = frozenset(["aquisica", "compr", "material", "materia", "produt", "tip", "diversos", "divers", "fornec", "serv", "servic", "contrataca", "prestaca", "empres", "especializ", "confec", "item", "und", "unidad", "unid", "marc", "model", "conform", "descrica", "descrit", "especificaca", "caracteristic", "minim", "maxim", "aproxim", "qualidad", "primeir", "boa", "registr", "prec", "eventual", "futur", "licitaca", "global", "lot", "unic", "continu", "cot", "ampl", "concorrent", "exclus", "reserv", "apresent", "rot", "regional", "fornecedor", "contrat", "objet", "execuca", "atend", "necess", "credenc", "trat", "municipal", "municipi", "prefeitur", "secret", "destin", "demand"])
SIGLAS = {
    "unidade": "un und uni unid unidade unidades uniade peca pecas pc pca cada", "par": "par pares", "caixa": "cx caixa caixas", "pacote": "pct pacote pacotes pac pcte",
    "conjunto": "cj conj conjunto conjuntos kit kits jogo jogos jg", "quilo": "kg quilo quilos quilograma quilogramas kilo kilograma kgs", "litro": "l lt litro litros lts",
    "metro": "m mt metro metros mts ml", "metro quadrado": "m2 m² metroquadrado", "metro cúbico": "m3 m³ metrocubico", "serviço": "sv serv servico servicos srv",
    "mês": "mes meses mensal", "hora": "h hr hora horas", "diária": "diaria diarias dia", "frasco": "fr frasco frascos fco", "rolo": "rl rolo rolos", "galão": "gl galao galoes",
    "saco": "sc saco sacos", "resma": "rs resma resmas", "tubo": "tb tubo tubos", "comprimido": "comp cp comprimido comprimidos cpr", "ampola": "amp ampola ampolas ap",
    "balde": "bd balde baldes", "lata": "lata latas", "fardo": "fd fardo fardos", "bloco": "bl bloco blocos", "quilômetro": "km quilometro quilometros kilometro kilometros",
}
_DA_SIGLA = {s: nome for nome, siglas in SIGLAS.items() for s in siglas.split()}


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


def da_moeda(valor: float) -> float:
    """O preço de uma unidade em centavos, e o que vale menos de um real com quatro casas. 500.000 comprimidos a R$ 0,0240 são R$ 12.000, e com o centavo antes da conta seriam R$ 10.000.
    A metade vai sempre para cima. O round() manda 1,135 para 1,13 ou para 1,14 conforme a sobra do ponto flutuante, e por isso a sobra sai antes, na oitava casa."""
    exato = Decimal(str(round(valor, 8)))
    return float(exato.quantize(Decimal("0.01") if exato >= 1 else Decimal("0.0001"), ROUND_HALF_UP))


def meio(valores: Sequence[float]) -> float | None:
    s = sorted(valores)
    if not s:
        return None
    # a soma é em Decimal, sem a sobra do ponto flutuante: 1,13 e 1,14 dão 1,135
    return s[len(s) // 2] if len(s) % 2 else float((Decimal(str(s[len(s) // 2 - 1])) + Decimal(str(s[len(s) // 2]))) / 2)


def da_moeda_de_antes(valor: float) -> float:
    """O arredondamento da compra que passou da etapa dos preços com a conta 1. Não se conserta: o valor dela já está no processo (pesquisa_de_precos.CONTA)."""
    return round(valor, 2 if valor >= 1 else 4)


def meio_de_antes(valores: Sequence[float]) -> float | None:
    """O preço do meio da mesma compra, com a sobra do ponto flutuante que ele tinha: 1,13 e 1,14 davam 1,13."""
    s = sorted(valores)
    return None if not s else s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2


_COM_ACENTO_TROCADO = re.compile(r"Ã.")


def _concerta(m: re.Match[str]) -> str:
    for como in ("cp1252", "latin-1"):
        try:
            return m[0].encode(como).decode("utf-8")
        except UnicodeError:
            continue
    return m[0]


@functools.lru_cache(maxsize=4096)
def direito(texto: str) -> str:
    """O texto com o acento que a fonte trocou ("HIGIÃªNICO" é HIGIÊNICO), num espaço só."""
    return " ".join(_COM_ACENTO_TROCADO.sub(_concerta, texto or "").split())


_COLADO = re.compile(r"\b(de|com|para|em|por|ate|até)(\d)", re.IGNORECASE)   # "CAIXA DE10 LITROS"


def palavras(con: Any, texto: str, maximo: int = 14) -> list[tuple[str, float]]:
    """Os radicais do texto, na ordem em que vêm, com o peso de cada um. O primeiro que diz algo é o nome do produto."""
    texto = _COLADO.sub(r"\1 \2", direito(texto))
    linhas = con.execute(
        f"SELECT t.lexeme AS palavra, t.positions[1] AS lugar, COALESCE(p.vezes, 1) AS vezes FROM unnest({VETOR.format('%s')}) AS t "
        "LEFT JOIN palavra_dos_precos p ON p.palavra = t.lexeme ORDER BY 2", (texto,)).fetchall()
    uteis = [l for l in linhas if l["palavra"] not in GENERICAS and (len(l["palavra"]) > 1 or l["palavra"].isdigit())] or linhas
    # o número solto antes do nome é o do lote ou o do item no edital, e não o produto: "2 1 CONDICIONADOR DE AR"
    uteis = uteis[next((k for k, l in enumerate(uteis) if not l["palavra"].isdigit()), 0):]
    # raridade vezes lugar: a palavra do começo diz o que é, e a do fim diz o detalhe
    return [(l["palavra"], math.log(4_000_000 / (l["vezes"] + 20)) / (1 + QUEDA * k)) for k, l in enumerate(uteis[:maximo])]


def _janelas(de: dt.date, ate: dt.date) -> list[tuple[int, int]]:
    """Os meses entre os dois dias, do mais novo para o mais velho, em pedaços cada vez maiores. O mês é o ano vezes 12 mais o mês."""
    primeiro, fim, tamanho, saida = de.year * 12 + de.month, ate.year * 12 + ate.month, MESES_DE_UMA_VEZ, []
    while fim >= primeiro:
        saida.append((max(fim - tamanho + 1, primeiro), fim))
        fim, tamanho = fim - tamanho, tamanho * 3
    return saida


def _procura(con: Any, pedidas: Sequence[str], de: dt.date, ate: dt.date, ja: Sequence[int] = ()) -> list[dict]:
    """As compras mais novas com todas as palavras pedidas, até POR_PROCURA. As de `ja` voltam sem os radicais, que quem chama já tem.
    Cada ida ao banco relê a lista de espera do índice, que uma carga recente deixa com até 4 MB. Por isso os meses que faltam vão juntos quando os primeiros trouxeram pouco."""
    juntas = " & ".join("'" + p.replace("'", "''") + "'" for p in pedidas)
    achadas: list[dict] = []
    janelas, ultimo = _janelas(de, ate), ate.year * 12 + ate.month
    while janelas:
        comeco, fim = janelas.pop(0)
        if janelas and fim < ultimo and len(achadas) / (ultimo - fim) * (fim - janelas[-1][0] + 1) < POR_PROCURA:
            comeco, janelas = janelas[-1][0], []      # o ritmo dos meses já lidos diz que o resto cabe numa ida só
        meses = " | ".join(f"'mes:{m}'" for m in range(comeco, fim + 1))
        achadas += con.execute(
            f"SELECT p.id, p.dia, p.quantidade, p.preco::float8 AS preco, p.unidade, p.compra, p.descricao, p.orgao_id, p.empresa_id, CASE WHEN p.id <> ALL(%s::bigint[]) THEN "
            f"(SELECT array_agg(t.lexeme ORDER BY t.positions[1]) FROM unnest({VETOR.format('p.descricao')}) AS t) END AS radicais "
            f"FROM {TABELA} p WHERE ({INDICE}) @@ %s::tsquery AND p.dia > %s AND p.dia <= %s ORDER BY p.dia DESC, p.id DESC LIMIT {POR_PROCURA}",
            (list(ja), f"{juntas} & ({meses})", de, ate)).fetchall()
        if len(achadas) >= POR_PROCURA:
            break
    return achadas[:POR_PROCURA]


SIGLA_DA_MEDIDA = (r"(?:litros?|lts?|l|ml|kgs?|quilos?|gramas?|grs?|g|mg|cm|mm|metros?|mts?|m|polegadas?|pol|folhas?|fls?|btus?|watts?|w|lugares|passageiros|gb|tb|"
                    r"paginas?|gavetas?|portas?|bocas?|torneiras?|furos?|vias?|velocidades?|canais|hp|cv|kva|volts?|v)")
_MEDIDA = re.compile(rf"(\d+(?:[.,]\d+)?)\s*({SIGLA_DA_MEDIDA})\b")
# "06 (SEIS) BOCAS", "03 TRES TORNEIRAS" e "DUAS PORTAS": o número por extenso é o mesmo número. "Uma" só conta com o que se conta, porque "de uma folha" não é medida
_EXTENSO = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "doze": 12, "quinze": 15, "vinte": 20, "cem": 100, "cento": 100, "duzentos": 200,
            "quinhentos": 500, "quinhentas": 500, "mil": 1000}
_REPETE_POR_EXTENSO = re.compile(rf"(?<=\d)\s*\(?\s*(?:{'|'.join(_EXTENSO)})(?:\s+e\s+[a-z]+)?\s*\)?(?=\s*{SIGLA_DA_MEDIDA}\b)")
_SO_POR_EXTENSO = re.compile(rf"\b(?:(um|uma)(?=\s+(?:gavetas?|portas?|bocas?|torneiras?)\b)|({'|'.join(n for n in _EXTENSO if n not in ('um', 'uma'))})(?=\s+{SIGLA_DA_MEDIDA}\b))")
_POR_CENTO = re.compile(r"(\d{1,3}(?:[.,]\d+)?)\s*(?:%|por cento\b)")      # "proteína mínima de 21%", "álcool 70%"
_MILHAR = re.compile(r"(?<![\d.,])[1-9]\d{0,2}(?:(?:\.\d{3})+| 000)(?!\d)")      # "12.000 BTUs", e o "12 000 BTUS" do Tribunal, que tira a pontuação: os dois são 12000
# "250 A 300 LITROS", "200 G A 400 G" e "ENTRE 75 E 85 L". Com o traço, "300-500 ML" é faixa e "12-500 ML" é o número do modelo
_FAIXA = re.compile(rf"(?:(?P<entre>\bentre\s+)|(?<![\d.,x/]))(?P<de>\d+(?:[.,]\d+)?)\s*(?:(?P<dela>{SIGLA_DA_MEDIDA})\b)?\s*(?P<liga>\ba\b|\bate\b|\be\b|[-–])\s*(?P<ate>\d+(?:[.,]\d+)?)\s*(?P<sigla>{SIGLA_DA_MEDIDA})\b")
_CALIBRE = re.compile(r"\bn(?:[ºo°]|umero|r)?\.?\s*[ºo°]?\s*(\d{1,2}(?:[.,]\d)?)\b(?!\s*(?:mm|cm|ml|mg|kg|g|l|m|x))")     # "SONDA N 14", "BOTA Nº 39"
_DO_EDITAL = re.compile(r"\b(?:lotes?|item|itens|grupo|cota|preg[ãa]o|processo|edital|contrato|ata|anexo|lei|decreto|portaria|resolu[çc][ãa]o|norma|nbr|rdc|catmat|catser|c[óo]d(?:igo)?)\b\W{0,3}(?:n(?:[ºo°]|r|umero)?\W{0,2})?\d+(?:[./]\d+)*\b", re.IGNORECASE)
_PAPEL = re.compile(r"\b(?:papel |formato |tamanho |tam\.? )?a([2-6])\b")
# o grupo da medida e quantas vezes ela cabe na unidade do grupo: 2 L e 2000 ML são a mesma coisa
_GRUPO = {"litro": ("volume", 1000), "lt": ("volume", 1000), "l": ("volume", 1000), "ml": ("volume", 1), "kg": ("peso", 1000), "quilo": ("peso", 1000), "grama": ("peso", 1), "gr": ("peso", 1),
          "g": ("peso", 1), "mg": ("peso", .001), "cm": ("tamanho", 10), "mm": ("tamanho", 1), "metro": ("tamanho", 1000), "mt": ("tamanho", 1000), "m": ("tamanho", 1000), "pol": ("tela", 1),
          "polegada": ("tela", 1), "fl": ("folha", 1), "watt": ("potencia", 1), "w": ("potencia", 1), "volt": ("volt", 1), "v": ("volt", 1), "lugare": ("lugar", 1), "passageiro": ("lugar", 1)}
# o pedido que diz um lado não aceita, com a mesma nota, o preço de quem diz o outro
CONTRARIOS = ((r"\bcolorid", r"\b(p ?[&/]? ?b|preto e branco|monocrom)"), (r"\bindustria", r"\bdomestic"), (r"\badult", r"\b(infanti|mirim|juveni|pediatric)"), (r"\bmasculin", r"\bfeminin"),
              (r"\bdiurn", r"\bnoturn"), (r"\bcom acessib|\badaptad", r"\bsem acessib"), (r"\bcom gas\b", r"\bsem gas\b"), (r"\bmanua", r"\b(automatic|eletric)"))
OUTRA_MEDIDA = 0.8        # a nota de quem diz outra medida ou o lado contrário


def sem_acento(texto: str) -> str:
    return texto.lower().translate(str.maketrans(_DE, _PARA))


def sem_numero_do_edital(texto: str) -> str:
    """O texto sem "LOTE 4", "ITEM 12" e "EDITAL 30/2025": esse número é do papel da compra, e já foi lido como tamanho (a agenda escolar do "LOTE 4" virou pacote de 4)."""
    return _DO_EDITAL.sub(" ", texto)


def em_algarismos(texto: str) -> str:
    """ "DUAS PORTAS" vira "2 portas", e "06 (SEIS) BOCAS" vira "06 bocas". O texto vem sem acento e em minúsculas."""
    return _SO_POR_EXTENSO.sub(lambda m: str(_EXTENSO[m[0]]), _REPETE_POR_EXTENSO.sub("", texto))


def _no_grupo(numero: str, sigla: str) -> tuple[str, float]:
    grupo, vezes = _GRUPO.get(sigla) or _GRUPO.get(sigla.rstrip("s")) or (sigla.rstrip("s"), 1)
    return grupo, round(float(numero.replace(",", ".")) * vezes, 3)


def _e_faixa(m: re.Match[str]) -> tuple[str, float, float] | None:
    """(o que ela mede, o menor e o maior), ou None quando são dois números soltos: "100 LITROS - 2 TORNEIRAS" e "12-500 ML"."""
    (grupo, de), (outro, ate) = _no_grupo(m["de"], m["dela"] or m["sigla"]), _no_grupo(m["ate"], m["sigla"])
    if grupo != outro or not 0 < de < ate or (m["liga"] == "e" and not m["entre"]) or (m["liga"] in "-–" and ate > 3 * de):
        return None
    return grupo, de, ate


@functools.lru_cache(maxsize=4096)
def faixas(texto: str) -> Mapping[str, frozenset[tuple[float, float]]]:
    """As medidas escritas no texto, por grupo e na mesma unidade, do menor ao maior valor que cada uma aceita: "2 L" vira volume (2000, 2000), "250 A 300 LITROS" vira (250000, 300000), e "A3" vira papel (3, 3)."""
    achadas: dict[str, set[tuple[float, float]]] = {}
    limpo = _MILHAR.sub(lambda m: re.sub(r"[. ]", "", m[0]), sem_acento(sem_numero_do_edital(texto)))
    limpo = em_algarismos(limpo)

    def da_faixa(m: re.Match[str]) -> str:
        if not (achada := _e_faixa(m)):
            return m[0]
        achadas.setdefault(achada[0], set()).add(achada[1:])
        return " | "
    for numero, sigla in _MEDIDA.findall(_FAIXA.sub(da_faixa, limpo)):
        grupo, quanto = _no_grupo(numero, sigla)
        if quanto:       # "000 ML" não é medida, e a conta por ela dividiria por zero. O "nº 0" do pincel é, e fica logo abaixo
            achadas.setdefault(grupo, set()).add((quanto, quanto))
    for grupo, numeros in (("calibre", _CALIBRE), ("por cento", _POR_CENTO), ("papel", _PAPEL)):
        if ditos := numeros.findall(limpo):
            achadas[grupo] = {(float(n.replace(",", ".")),) * 2 for n in ditos}
    return {g: frozenset(v) for g, v in achadas.items()}


@functools.lru_cache(maxsize=4096)
def medidas(texto: str) -> Mapping[str, frozenset[float]]:
    """As medidas escritas no texto, por grupo e na mesma unidade: "2 L" vira volume 2000, e "A3" vira papel 3. A faixa entra com as duas pontas."""
    return {g: frozenset(ponta for par in v for ponta in par) for g, v in faixas(texto).items()}


def sem_as_medidas(texto: str) -> str:
    """O texto sem os números com medida, para saber se ele diz mais alguma coisa. Ele vem sem acento e em minúsculas."""
    return _MEDIDA.sub(" ", _FAIXA.sub(" ", texto))


def apaga_as_medidas(texto: str) -> str:
    """O texto com espaços no lugar dos números com medida, do mesmo tamanho, para o lugar de cada palavra não mudar. Ele vem sem acento e em minúsculas."""
    return _MEDIDA.sub(lambda m: " " * len(m[0]), _FAIXA.sub(lambda m: " " * len(m[0]), texto))


_FIM_DA_SIGLA = re.compile(rf"\s+{SIGLA_DA_MEDIDA}\b")


def medidas_escritas(texto: str) -> list[str]:
    """As medidas como a compra as escreveu: "400 LITROS" e "250 A 300 L"."""
    limpo = sem_acento(texto)
    achadas = {m.start(): m.end() for numeros in (_PAPEL, _CALIBRE, _POR_CENTO, _MEDIDA, _FAIXA) for m in numeros.finditer(limpo) if numeros is not _FAIXA or _e_faixa(m)}
    achadas |= {m.start(): _FIM_DA_SIGLA.match(limpo, m.end()).end() for m in _SO_POR_EXTENSO.finditer(limpo)}
    return [texto[a:b].strip() for a, b in sorted(achadas.items())]


def no_comeco(texto: str) -> str:
    """A medida com que o texto começa, com a faixa inteira ("200 g a 400 g"), ou "". O texto vem sem acento e em minúsculas."""
    achada = _FAIXA.match(texto) or _MEDIDA.match(texto)
    return achada[0] if achada else ""


def se_cruzam(umas: frozenset[tuple[float, float]], outras: frozenset[tuple[float, float]]) -> bool:
    """Duas faixas que só se encostam na ponta não são a mesma: "250 A 300 LITROS" e "300 A 350 LITROS"."""
    return any(min(a[1], b[1]) > max(a[0], b[0]) if a[0] < a[1] and b[0] < b[1] else a[1] >= b[0] and b[1] >= a[0] for a in umas for b in outras)


def combinam(umas: frozenset[tuple[float, float]], outras: frozenset[tuple[float, float]], folga: float = 0) -> bool:
    """Alguma medida de um texto cabe em alguma do outro: 260 litros cabem em "250 a 300 litros". `folga` é quanto a maior pode passar da menor, em parte dela."""
    return any(a[1] >= b[0] * (1 - folga) and b[1] >= a[0] * (1 - folga) for a in umas for b in outras)


@functools.lru_cache(maxsize=4096)
def _lados(texto: str) -> tuple[int, ...]:
    limpo = sem_acento(texto)
    pares = [(bool(re.search(a, limpo)), bool(re.search(b, limpo))) for a, b in CONTRARIOS]
    return tuple(0 if um == outro else 1 if um else 2 for um, outro in pares)


def _e_outra_coisa(pedido: str, descricao: str) -> bool:
    """O pedido diz uma medida ou um lado, e a descrição diz outro. Quem não diz nada não perde nota."""
    minhas, meus_lados = faixas(pedido), _lados(pedido)
    dela = faixas(descricao) if minhas else {}
    # comprimento, largura e altura vêm juntos e em outra ordem, e por isso o tamanho não diz sozinho que é outro produto
    if any(not combinam(minhas[g], dela[g]) for g in minhas if g in dela and g != "tamanho"):
        return True
    return any(meus_lados) and any(a and b and a != b for a, b in zip(meus_lados, _lados(descricao), strict=True))


def _semelhanca(pesos: Sequence[tuple[str, float]], linha: Mapping[str, Any], pedido: str = "") -> float:
    """De 0 a 1: quanto do peso das palavras do item a descrição tem. A palavra que só aparece no fim da descrição vale metade."""
    uteis = [w for w in linha["radicais"] if w not in GENERICAS]
    lugar = {w: k for k, w in enumerate(uteis)}
    nota = sum(p * (1 if lugar[w] < LONGE else 0.5) for w, p in pesos if w in lugar) / (sum(p for _, p in pesos) or 1)
    # "REDE para trave" não é trave: o nome do produto vem no começo da descrição, fora os números e os códigos do órgão
    nome = lugar.get(pesos[0][0], 99) - sum(1 for w in uteis[:lugar.get(pesos[0][0], 0)] if any(c.isdigit() for c in w))
    return nota * NOME_NO_LUGAR[min(nome, 2)] * (OUTRA_MEDIDA if pedido and _e_outra_coisa(pedido, linha["descricao"]) else 1)


def candidatos(con: Any, pesos: Sequence[tuple[str, float]], de: dt.date, ate: dt.date, pedido: str = "", bastam: int = 40) -> dict[int, dict]:
    """Os preços que têm as palavras do item. Começa com as de mais peso juntas e solta uma por vez, sem nunca soltar o nome do produto.
    A procura mais larga vai primeiro ao banco. Quando ela cabe inteira em POR_PROCURA, as outras são pedaços dela e saem daqui mesmo, e uma ida serve no lugar de cinco. Era onde
    ia o tempo da compra com 10 itens: 221 idas ao banco (27/12/2026)."""
    if not pesos:
        return {}
    nome, resto = pesos[0][0], sorted(pesos[1:], key=lambda x: -x[1])
    achados: dict[int, dict] = {}
    passos = [n for n in (6, 4, 3, 2, 1) if n <= len(resto)] or [0]
    larga = [dict(l) for l in _procura(con, [nome, *(w for w, _ in resto[:passos[-1]])], de, ate)]
    conhecidas = {l["id"]: l for l in larga}
    for quantas in passos:
        pedidas = [nome, *(w for w, _ in resto[:quantas])]
        if quantas == passos[-1]:
            linhas = larga
        elif len(larga) < POR_PROCURA:
            linhas = [l for l in larga if set(pedidas) <= set(l["radicais"] or ())]
        else:
            linhas = [conhecidas.setdefault(l["id"], dict(l)) for l in _procura(con, pedidas, de, ate, list(conhecidas))]
        for linha in linhas:
            achados.setdefault(linha["id"], linha)
        if len(achados) >= bastam:
            break
    for linha in achados.values():
        linha["radicais"] = linha["radicais"] or []
        linha["nota"] = _semelhanca(pesos, linha, pedido)
    return achados


def _sem_repetir(linhas: Sequence[dict]) -> list[dict]:
    """O mesmo órgão com o mesmo preço é uma compra só, escrita em mais de um contrato."""
    vistos, saida = set(), []
    for l in linhas:
        chave = (l["orgao_id"], da_moeda(l["preco"]))
        if chave not in vistos:
            vistos.add(chave)
            saida.append(l)
    return saida


def _motivo(l: dict, quer: str | None, corte: float, um_ano: dt.date, ha_tres_novos: bool) -> str:
    if quer and unidade(l["unidade"]) not in (quer, None):
        return f"A unidade é outra: {(l['unidade'] or '').lower()}, e o pedido é por {quer}."
    if l["nota"] < corte:
        return "Há outros preços de um produto mais parecido com o pedido."
    if l["dia"] <= um_ano and ha_tres_novos:
        return "A compra tem mais de um ano, e já há três preços do último ano."
    return "Já há preços bastantes do mesmo produto."


def _com_a_conta(l: dict, hoje: dt.date, um_ano: dt.date) -> dict:
    conta = correcao(l["dia"], hoje) if l["dia"] <= um_ano else None
    vezes = conta["vezes"] if conta else 1
    leituras = {"leituras": {medida: {"cabem": n, "vale": da_moeda(l["preco"] / n * vezes)} for medida, n in l["leituras"].items()}} if l.get("leituras") else {}
    return {**l, **leituras, "antigo": conta is not None, "conta": conta, "vale": da_moeda(l["preco"] / (l.get("cabem") or 1) * vezes), "usa": True, "motivo": ""}


def _que_servem(mesma: Sequence[dict], hoje: dt.date, um_ano: dt.date) -> tuple[list[dict], float]:
    """Os preços do produto, já sem os fora da faixa, e a nota mínima que valeu. Começa pelos quase iguais ao mais parecido. Quando não sobram três preços do último ano,
    entram os antigos do mesmo produto, e só depois a procura aceita um produto um pouco menos parecido."""
    saida, corte = [], SEMELHANCA_MINIMA
    for folga in FOLGAS:
        corte = mesma[0]["nota"] - folga
        parecidos = [_com_a_conta(l, hoje, um_ano) for l in mesma if l["nota"] >= corte and l["texto_igual"] >= SEMELHANCA_MINIMA]
        novos = [l for l in parecidos if not l["antigo"]][:PARECIDOS]
        antigos = [l for l in parecidos if l["antigo"]][:PARECIDOS - len(novos)]
        for tentativa in ([novos, [dict(l) for l in (*novos, *antigos)]] if antigos else [novos]):
            _descartar(tentativa)
            if sum(l["usa"] for l in tentativa) >= MINIMO:
                return tentativa, corte
            saida = tentativa if sum(l["usa"] for l in tentativa) >= sum(l["usa"] for l in saida) else saida
    return saida, corte


def fora_do_total(itens: Sequence[Mapping[str, Any]]) -> str:
    """O total soma só os itens que têm preço, e a frase diz quantos ficaram de fora. Sem ela, um total pela metade, ou R$ 0,00, parecia o valor da compra."""
    n = sum(i["total"] is None for i in itens)
    if n and n == len(itens):
        return "O item ainda não tem preço." if n == 1 else f"Nenhum dos {n} itens tem preço ainda."
    return "" if not n else "1 item ainda está sem preço e não entra neste valor." if n == 1 else f"{n} itens ainda estão sem preço e não entram neste valor."


def reais(valor: float) -> str:
    return "R$ " + f"{da_moeda(valor):,.{2 if valor >= 1 else 4}f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def _descartar(precos: Sequence[dict]) -> None:
    """Tira da conta o preço fora da faixa, com o motivo escrito (a regra e de onde ela vem estão em REGRA_DO_DESCARTE)."""
    if len(precos) < MINIMO:
        return
    valores = [l["vale"] for l in precos]
    media, desvio = statistics.fmean(valores), statistics.stdev(valores)
    if desvio <= VARIA_POUCO * media:
        return
    # a folga é metade da última casa que a frase escreve: a do centavo a partir de um real, e a da quarta casa abaixo dele
    teto, piso = (x + lado * (MEIO_CENTAVO if x >= 1 else MEIO_CENTAVO / 100) for x, lado in ((media + desvio, 1), (media - desvio, -1)))
    for l in precos:
        if l["vale"] > teto:
            l["usa"], l["extremo"], l["motivo"] = False, True, f"Preço excessivamente elevado: passa de {reais(media + desvio)}, que é a média dos preços achados mais o desvio padrão."
        elif l["vale"] < piso:
            l["usa"], l["extremo"], l["motivo"] = False, True, f"Preço inexequível: fica abaixo de {reais(media - desvio)}, que é a média dos preços achados menos o desvio padrão."


def escolher(linhas: Sequence[dict], hoje: dt.date, quer: str | None, quantidade: float | None = None) -> list[dict]:
    """Separa os preços que valem dos que não valem. Cada um sai com usa, motivo, antigo, vale (o preço que entra na conta) e a correção, quando há."""
    if not linhas:
        return []
    um_ano = hoje - dt.timedelta(days=365)
    # a quantidade muda a ordem entre os parecidos, e não faz de outro produto o mesmo nem do mesmo outro
    linhas = [{**l, "texto_igual": l["nota"], "nota": l["nota"] - (PESO_DA_QUANTIDADE * (abs(math.log10(l["quantidade"] / quantidade)) if l["quantidade"] else 1) if quantidade else 0)}
              for l in linhas]
    ordem = _sem_repetir(sorted(linhas, key=lambda l: (-round(l["nota"], 2), -l["dia"].toordinal(), -l["id"])))
    mesma = [l for l in ordem if unidade(l["unidade"]) in (quer, None)] if quer else ordem
    saida, corte = _que_servem(mesma, hoje, um_ano) if mesma else ([], SEMELHANCA_MINIMA)
    dentro, ha_tres_novos = {l["id"] for l in saida}, sum(l["usa"] and not l["antigo"] for l in saida) >= MINIMO      # é o que a frase do motivo diz
    fora = [l for l in ordem if l["id"] not in dentro and l["texto_igual"] >= SEMELHANCA_MINIMA]
    for l in fora[:MOSTRA_FORA]:
        saida.append({**l, "antigo": l["dia"] <= um_ano, "conta": None, "vale": None, "usa": False, "motivo": _motivo(l, quer, corte, um_ano, ha_tres_novos)})
    return saida


def _de_antes(hoje: dt.date) -> dt.date:
    return hoje - dt.timedelta(days=365 * (1 + ANOS_ANTIGOS))


def _sem_a_mais_rara(pesos: Sequence[tuple[str, float]]) -> list[tuple[str, float]]:
    """As palavras do item sem a mais rara delas, fora a primeira, que é o nome do produto."""
    rara = max(range(1, len(pesos)), key=lambda k: pesos[k][1])
    return [p for k, p in enumerate(pesos) if k != rara]


def para_conferir(con: Any, texto: str, hoje: dt.date, nomes: Sequence[str] = (), escrito: str = "", serve: Callable[[Mapping[str, Any]], bool] = lambda _: True,
                  bastam: Callable[[list[dict]], bool] = lambda _: False) -> list[dict]:
    """Os preços que o modelo pequeno vai conferir, do mais parecido ao menos: os do último ano e, depois, os antigos. A unidade não separa ninguém aqui, porque quem converte
    é a conferência. `nomes` são outros nomes da mesma coisa, e cada um faz a sua procura. `escrito` é o que a pessoa escreveu, quando `texto` traz também a descrição do Catálogo Federal: a compra
    igual a um dos dois tem a mesma nota, porque no Tribunal quase ninguém escreve "detergente saneante, aspecto físico líquido". `serve` diz se o programa tira a compra (contato/leitura_das_compras.py):
    a tirada não ocupa o lugar de quem pode servir, e as MOSTRA_TIRADAS mais parecidas vão junto, para a página mostrar o motivo. Num aluguel de freezer, 40 das 60 eram compras de freezer.
    `bastam` recebe as do último ano e diz se elas já dão o preço. Aí as antigas, que levam mais da metade do tempo, não se procuram.
    A palavra que nenhuma compra tem junto do nome ("kit vegano"), ou que veio com erro de digitação, zerava a procura. Sem nenhum achado, a mais rara sai e a procura recomeça."""
    pesos = palavras(con, texto)
    for _ in range(TIRA_AS_RARAS):
        saida = _parecidos(con, texto, pesos, hoje, nomes, palavras(con, escrito) if escrito and escrito != texto else (), serve, bastam)
        if saida or len(pesos) < 3:
            break
        pesos = _sem_a_mais_rara(pesos)
    return saida


def _parecidos(con: Any, texto: str, pesos: Sequence[tuple[str, float]], hoje: dt.date, nomes: Sequence[str], da_pessoa: Sequence[tuple[str, float]] = (),
               serve: Callable[[Mapping[str, Any]], bool] = lambda _: True, bastam: Callable[[list[dict]], bool] = lambda _: False) -> list[dict]:
    um_ano = hoje - dt.timedelta(days=365)
    saida: list[dict] = []
    for de, ate, quantos in ((um_ano, hoje, CONFERE_NOVOS), (_de_antes(hoje), um_ano, CONFERE_ANTIGOS)):
        achados = candidatos(con, pesos, de, ate, texto)
        if da_pessoa:
            for id_, linha in {**achados, **candidatos(con, da_pessoa, de, ate, texto, bastam=quantos)}.items():
                linha["nota"] = max(_semelhanca(pesos, linha, texto), _semelhanca(da_pessoa, linha, texto))
                achados[id_] = linha
        for nome in nomes:
            for id_, linha in candidatos(con, palavras(con, nome), de, ate, texto, bastam=quantos).items():
                # o outro nome traz quem as palavras do item não acham, e não passa na frente de quem se parece com o texto inteiro
                linha["nota"] = max(_semelhanca(pesos, linha, texto) if pesos else 0, PESO_DO_OUTRO_NOME * linha["nota"])
                if id_ not in achados or achados[id_]["nota"] < linha["nota"]:
                    achados[id_] = linha
        ordem = _sem_repetir(sorted(achados.values(), key=lambda l: (-round(l["nota"], 2), -l["dia"].toordinal(), -l["id"])))
        servem, tiradas = [], []
        for l in ordem:
            if l["nota"] >= NOTA_PARA_CONFERIR and len(servem) < quantos:
                (servem if serve(l) else tiradas).append(l)
        saida += servem + tiradas[:MOSTRA_TIRADAS]
        if de == um_ano and bastam(saida):
            break
    return saida


def pelos_numeros(con: Any, ids: Sequence[int]) -> dict[int, dict]:
    return {l["id"]: dict(l) for l in con.execute(
        f"SELECT p.id, p.dia, p.quantidade, p.preco::float8 AS preco, p.unidade, p.compra, p.descricao, p.orgao_id, p.empresa_id FROM {TABELA} p WHERE p.id = ANY(%s)", (list(ids),)).fetchall()}


def _que_entram(podem: Sequence[dict]) -> list[dict]:
    """Os preços que entram na conta, já sem os extremos. Primeiro as compras que dizem tudo o que o item pede, as do último ano antes das antigas, e só quando faltam três as que não dizem."""
    valem: list[dict] = []
    for falta, antigo in ((False, False), (False, True), (True, False), (True, True)):
        mais = [l for l in podem if bool(l.get("falta")) == falta and l["antigo"] == antigo]
        if mais and sum(l["usa"] for l in valem) < MINIMO:
            valem = [{**l, "usa": True, "extremo": False, "motivo": ""} for l in (*valem, *mais)][:PARECIDOS]
            _descartar(valem)
    return valem


def escolher_conferidos(linhas: Sequence[dict], hoje: dt.date, quantidade: float | None = None) -> list[dict]:
    """O valor sai só do mesmo item. Cada linha traz a resposta da conferência: `veredito` (mesmo, outra_unidade, reserva, duvida ou outro), `cabem` (quantas unidades do item vêm em uma da compra), `falta` (a medida
    que o item pede e a compra não diz), `por` (a medida da compra, quando o item não diz a dele) e `porque`. Valem primeiro as que dizem tudo, do último ano e depois as antigas, corrigidas pelo IPCA. A que
    não diz só entra quando faltam três, e a de outra medida nunca entra sem a escolha da pessoa. O outro item fica fora, com o motivo que a conferência deu."""
    um_ano, mesmas, fora = hoje - dt.timedelta(days=365), [], []
    for l in linhas:
        if l["veredito"] in ("outro", "duvida"):
            dito = l["porque"] if l["veredito"] == "duvida" else f"É outro item: {l['porque'].rstrip('.')}." if l["porque"] else "É outro item."
            fora.append({**l, "antigo": l["dia"] <= um_ano, "conta": None, "vale": None, "usa": False, "motivo": dito})
            continue
        quantas = (l["quantidade"] or 0) * (l["cabem"] or 1)
        longe = (abs(math.log10(quantas / quantidade)) if quantas else 1) if quantidade else 0
        mesmas.append(_com_a_conta({**l, "ordem": l["nota"] - PESO_DA_QUANTIDADE * longe}, hoje, um_ano))
    mesmas = _sem_repetir(sorted(mesmas, key=lambda l: (-round(l["ordem"], 2), -l["dia"].toordinal(), -l["id"])))
    sugerida = next((l["sugerida"] for l in mesmas if l.get("leituras")), None)
    if sugerida:       # as compras têm duas leituras do preço, e o valor já sai com a mais provável. A pessoa troca se quiser (da_faixa)
        mesmas = [{**_na_leitura(l, sugerida), "sugerida": sugerida in (l.get("leituras") or {})} for l in mesmas]
    podem = [l for l in mesmas if l["veredito"] != "reserva" and not l.get("por") and not (sugerida and l.get("faixa") != sugerida)]
    valem = _que_entram(podem)
    dentro, ha_tres_novos = {l["id"] for l in valem}, sum(l["usa"] and not l["antigo"] for l in valem) >= MINIMO      # é o que a frase do motivo diz

    def motivo(l: dict) -> str:
        if l.get("leituras") and sugerida not in l["leituras"]:
            return l["porque"]
        if l.get("por"):
            return f"A compra é por {l['por']}, e o pedido não diz a medida."
        return "A compra tem mais de um ano, e já há três preços do último ano." if l["antigo"] and ha_tres_novos else "Já há preços bastantes do mesmo produto."
    sobram = [{**l, "usa": False, "motivo": motivo(l)} for l in mesmas if l["id"] not in dentro]
    return [*valem, *sobram, *sorted(fora, key=lambda l: (-l["nota"], -l["id"]))[:MOSTRA_OUTROS]]


def em_duvida(precos: Sequence[Mapping[str, Any]]) -> bool:
    """As compras têm duas leituras do preço, e o valor sai com a sugerida (bom_senso_dos_precos.reler)."""
    return any(p.get("leituras") for p in precos)


def pela_medida(linhas: Sequence[Mapping[str, Any]]) -> bool:
    """O preço de cada compra foi lido por uma medida, que a pessoa escolhe ou que a prefeitura já pagou. Aqui entram as compras por metro e por rolo, e não só as da unidade do pedido."""
    return any(l.get("leituras") or l.get("medida") for l in linhas)


def _na_leitura(p: Mapping[str, Any], medida: str) -> dict:
    """A compra em dúvida, com o preço que ela dá nesta medida. A que não tem esta leitura fica como está."""
    if medida not in (p.get("leituras") or {}):
        return {**p, "faixa": None} if p.get("leituras") else dict(p)
    cabem = p["leituras"][medida]["cabem"]
    conta = f"o preço é o da embalagem inteira, que tem {f'{cabem:,g}'.translate(str.maketrans(',.', '.,'))} {medida.removeprefix('por ')}s" if cabem != 1 else ""
    return {**p, "faixa": medida, "vale": p["leituras"][medida]["vale"], "cabem": None if cabem == 1 else cabem, "conversao": {"cabem": cabem, "conta": conta} if conta else None}


def sao_claras(precos: Sequence[Mapping[str, Any]]) -> bool:
    """Três das compras usadas o programa leu e achou claras: os preços longe um do outro são da mesma coisa, e não há tipo para a pessoa escolher."""
    return sum(bool(p["usa"] and p.get("lido") == "entra" and not p.get("falta")) for p in precos) >= MINIMO


def espalhou(precos: Sequence[Mapping[str, Any]], vezes: float = ESPALHADO) -> dict[str, float] | None:
    """O menor e o maior preço do mesmo item, quando são tão diferentes que o valor do meio é incerto. None quando não são. Conta também o preço que o descarte tirou, porque é ele que denuncia dois
    produtos no mesmo texto. Com cinco preços ou mais, um só em cada ponta não basta."""
    todos = sorted(p["vale"] for p in precos if p["usa"] or p.get("extremo"))
    ponta = 1 if len(todos) >= 5 else 0
    return {"menor": todos[0], "maior": todos[-1]} if len(todos) >= 2 and todos[-1 - ponta] > vezes * todos[ponta] else None


def pergunta_a_medida(precos: Sequence[Mapping[str, Any]], quantidade: float | None) -> bool:
    """O pedido não diz por qual medida o preço é pago, e isso decide o valor: faltam três compras na unidade dele, ou ele é contado aos milhares e a maioria das compras é paga por uma medida."""
    por, valem = sum(bool(p.get("por")) for p in precos if p["veredito"] != "reserva"), [p for p in precos if p["usa"]]
    return por > 0 and (len(valem) < MINIMO or ((quantidade or 0) >= MIL and por >= sum(_contada(p) for p in valem)))


def _contada(preco: Mapping[str, Any]) -> bool:
    """A compra de muitas unidades. A de uma, de um serviço, é o contrato inteiro, e o preço dela vezes 22.500 lavagens passaria de bilhões."""
    return (preco.get("quantidade") or 0) >= COMPRA_CONTADA


def _juntar_as_parecidas(grupos: Mapping[str, list[dict]]) -> dict[str, list[dict]]:
    """Dois tipos de preço parecido viram um, com os dois nomes: escolher entre eles não mudaria o valor."""
    juntos: list[tuple[list[str], list[dict]]] = []
    for nome, dela in sorted(grupos.items(), key=lambda g: (statistics.median(p["vale"] for p in g[1]), g[0])):
        if juntos and statistics.median(p["vale"] for p in dela) < SEPARA * statistics.median(p["vale"] for p in juntos[-1][1]):
            juntos[-1][0].append(nome)
            juntos[-1][1].extend(dela)
        else:
            juntos.append(([nome], list(dela)))
    return {" ou ".join(nomes): dela for nomes, dela in juntos}


def dar_faixas(precos: Sequence[dict], de_cada: Mapping[Any, str], quantidade: float | None = None, por_medida: bool = False) -> list[dict]:
    """Os preços com a `faixa` de cada um, e a conta já feita com a sugerida. A faixa é o tipo que o modelo deu ou, com `por_medida`, a medida da compra. Sem dois preços diferentes de verdade não há o que
    escolher, e eles voltam como vieram. A sugerida é a da maioria das compras e, no empate, a das mais parecidas com o pedido. O pedido de poucas unidades fica com as compras na unidade dele, quando há."""
    servem = [p for p in precos if p.get("vale") is not None and p["veredito"] != "reserva"]
    grupos: dict[str, list[dict]] = {}
    for p in servem:
        if por_medida and (quantidade or 0) >= MIL and not p.get("por") and not _contada(p):
            continue
        if nome := (f"por {p.get('por') or 'unidade'}" if por_medida else de_cada.get(p["id"])):
            grupos.setdefault(nome, []).append(p)
    if not por_medida:
        grupos = _juntar_as_parecidas(grupos)
        # a compra que ficou sozinha num tipo não faz uma escolha: quase sempre é o preço escrito errado, e a pergunta à pessoa seria sobre ele
        grupos = {n: dela for n, dela in grupos.items() if len(dela) > 1}
        if len(grupos) < 2:
            return list(precos)
    na_unidade_dele = por_medida and (quantidade or 0) < MIL and "por unidade" in grupos
    sugerida = "por unidade" if na_unidade_dele else max(grupos, key=lambda n: (len(grupos[n]), sum(p["nota"] for p in grupos[n]), n))
    faixa = {p["id"]: nome for nome, dela in grupos.items() for p in dela}
    return da_faixa([{**p, "faixa": faixa.get(p["id"]), "sugerida": faixa.get(p["id"]) == sugerida} for p in precos], sugerida)


def da_faixa(precos: Sequence[dict], faixa: str) -> list[dict]:
    """Os preços com a conta refeita só com os da faixa, na mesma ordem e com o mesmo descarte dos extremos. Os das outras ficam na lista, com o motivo. A compra em dúvida entra com a leitura desta faixa."""
    precos = [_na_leitura(p, faixa) for p in precos]
    feitos = {p["id"]: p for p in _que_entram([p for p in precos if p.get("faixa") == faixa and p.get("vale") is not None])}
    return [feitos.get(p["id"]) or ({**p, "usa": False, "extremo": False, "motivo": f"É de outro tipo: o valor deste item usa {faixa}."} if p.get("faixa") not in (None, faixa) or p["usa"] else p)
            for p in precos]


def achar(con: Any, texto: str, quer: str | None, hoje: dt.date, quantidade: float | None = None, reler: Callable[[Sequence[dict]], list[dict]] = list,
          falta_ver_as_antigas: Callable[[Sequence[dict]], bool] = lambda _: False) -> list[dict]:
    """Os preços de um item, já separados. Procura no último ano, e só vai às compras antigas quando não há três preços que valem, ou quando a leitura do preço depende delas. `reler` acerta a leitura do
    preço de cada compra antes da conta."""
    pesos = palavras(con, texto)
    um_ano, quer = hoje - dt.timedelta(days=365), unidade(quer)
    linhas = candidatos(con, pesos, um_ano, hoje, texto)

    def escolhe() -> list[dict]:
        lidas = reler(list(linhas.values()))
        return escolher_conferidos(lidas, hoje, quantidade) if pela_medida(lidas) else escolher(lidas, hoje, quer, quantidade)
    escolhidos = escolhe()
    if sum(l["usa"] for l in escolhidos) < MINIMO or falta_ver_as_antigas(list(linhas.values())):
        linhas |= candidatos(con, pesos, _de_antes(hoje), um_ano, texto)
        escolhidos = escolhe()
    return escolhidos
