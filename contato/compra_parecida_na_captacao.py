"""A compra ou o contrato mais parecido com o objeto de um pedido, procurado no banco da captação (item 0.1.12 do fluxo da compra).

Para que serve: o pedido novo de documento (termo de referência, estudo técnico, edital, contrato) precisa de exemplo de compra de outro órgão.
Antes a busca ia ao portal nacional na hora e levava de 10 a 63 s. O banco da captação já guarda, na tabela publicacao, o objeto, o órgão, a
cidade, o valor e a chave de cada compra e contrato do portal (3,39 milhões de linhas em 20/12/2026), então a busca roda aqui, sem baixar nada.
Critério do Ramon, 20/12/2026: "uma busca deve levar até 2 segundos. Preferencialmente menos de 1 segundo." e "Mas a gente já subiu tudo.
Ficaram vários dias subindo coisas no banco de dados. Por que vamos precisar subir tudo novamente?"

Entrada: o objeto do pedido (3 a 2.000 caracteres), o limite de compras por grupo (padrão 5, o teto de compras tentadas por etapa da busca de
fora) e o primeiro ano (padrão 2024, o mesmo corte da busca de fora).
O que acontece, em quatro passos:
1- As palavras do pedido saem pela mesma normalização da base de leitura (contato/base_de_leitura.py): sem endereço, sem acento, plural no
   singular, radical do dicionário português, sem palavra curta nem com algarismo.
2- O peso de cada palavra é ln((N + 1) / (df + 0,5)), a mesma raridade da base de leitura. N é o número de linhas da publicacao (a estimativa
   do próprio Postgres, e a contagem exata quando a tabela é pequena) e df é quantas linhas têm a palavra, contadas pelo índice GIN da
   migração 0028. A raridade, portanto, é a das publicações do portal, e não a dos documentos de Contagem.
3- Candidatas: só as linhas que têm alguma das palavras mais pesadas. Uma linha só chega a 0,300 de cobertura se tiver pelo menos uma das
   palavras que, somadas, pesam mais de 70% do pedido, porque as demais juntas pesam menos de 30%. A regra não perde nenhuma linha que
   alcançaria o limiar.
4- A nota é a mesma conta da busca de dentro, a cobertura de base_de_leitura.cobertura: a soma dos pesos das palavras do pedido que a linha
   também tem, dividida pela soma dos pesos de todas as palavras do pedido, e o radical que bate sem nenhuma forma em comum vale a metade.
   Fica quem tem nota de 0,300 ou mais (LIMIAR_DE_COMPRA_PARECIDA).
Saída: as compras e os contratos parecidos em três grupos, nesta ordem: Minas (município de Minas Gerais e o Tribunal de Contas de Minas),
o resto do país (municípios) e os órgãos federais. Dentro do grupo, a nota maior vem primeiro e a data só desempata (Decisão 26). Os
contratos da mesma compra viram uma linha só. Cada linha traz o objeto, o órgão, a cidade, o valor, a data, a nota e a chave para baixar os
arquivos no portal na hora (`baixar`, no formato do endereço do portal: CNPJ do órgão, ano e sequencial da compra, e do contrato quando é
contrato). Sem chave do portal (o contrato do Tribunal de Contas de Minas não tem arquivo no portal), `baixar` vem nulo. A resposta traz o
tempo de cada etapa em milissegundos. Só lê. Nada aqui depende da modalidade da compra: o índice e a busca olham só o objeto.
Como se prova: tests/test_compra_parecida_na_captacao.py e scripts/prova_da_busca_na_captacao.py.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import itertools
import math
import re
import time
from typing import Any

from psycopg.errors import QueryCanceled

from contato import base_de_leitura as leitura
from contato import db


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


class BuscaMuitoLonga(RuntimeError):
    """A consulta ao índice passou de TEMPO_MAXIMO_DA_CONSULTA_MS e o banco a cancelou (pedido de palavras comuns demais, em tabela grande)."""


LIMITE_PADRAO_POR_GRUPO = 5
LIMITE_MAXIMO_POR_GRUPO = 20
PRIMEIRO_ANO = 2024
TEMPO_MAXIMO_DA_CONSULTA_MS = 8000
MAXIMO_DE_CANDIDATAS = 6000
TABELA_PEQUENA = 100_000                   # abaixo disto a contagem de linhas é exata, porque custa pouco
GRUPOS = ("minas", "brasil", "federal")
PADRAO_DA_CHAVE = re.compile(r"^([0-9A-Z]{14})-([12])-(\d+)/(\d{4})$")
EXPRESSAO = "to_tsvector('portuguese', normaliza_busca(objeto))"   # a mesma do índice idx_publicacao_palavras_do_objeto (migração 0028)


_DE = "ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüçABCDEFGHIJKLMNOPQRSTUVWXYZ"
_PARA = "aaaaaeeeeiiiiooooouuuucaaaaaeeeeiiiiooooouuuucabcdefghijklmnopqrstuvwxyz"
_TABELA = str.maketrans(_DE, _PARA)
_PLURAIS = (  # as seis regras de normaliza_busca (migração 0028), na mesma ordem
    (re.compile(r"([a-z]{2,})(oes|aes)\b"), r"\1ao"), (re.compile(r"([a-z]{3,})ais\b"), r"\1al"),
    (re.compile(r"([a-z]{3,})eis\b"), r"\1el"), (re.compile(r"([a-z]{2,})ens\b"), r"\1em"),
    (re.compile(r"([a-z]{3,}[aeo]r)es\b"), r"\1"), (re.compile(r"([a-z]{3,}[aeiou])s\b"), r"\1"))
_PEDACO = re.compile(r"[0-9A-Za-z\u00aa\u00b5\u00ba\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f]+")


def formas_do_objeto(texto: str) -> frozenset[str]:
    """As formas das palavras do objeto, sem acento e no singular, como a normaliza_busca as deixa, feitas aqui para a linha candidata não
    pagar as seis expressões regulares dentro do banco (59 microssegundos por linha medidos, o grosso do tempo da busca). Pedaço com
    algarismo e pedaço de menos de três letras ficam de fora, como em base_de_leitura._palavra_que_conta."""
    t = (texto or "").translate(_TABELA)
    for padrao, troca in _PLURAIS:
        t = padrao.sub(troca, t)
    return frozenset(p.lower() for p in _PEDACO.findall(t) if leitura._palavra_que_conta(p))


_RADICAIS_JA_VISTOS: dict[str, str | None] = {}   # forma -> radical (None: palavra que o dicionário descarta), vale enquanto a Lambda estiver quente
MAXIMO_DE_RADICAIS_GUARDADOS = 300_000


def radicais_das_formas(con: db.Conexao, formas: set[str]) -> dict[str, str]:
    """O radical que o dicionário português do Postgres dá a cada forma (palavra de pouco uso, a stopword, não tem). Só as formas ainda não
    vistas vão ao banco, numa chamada (20 microssegundos cada, medidos): o vocabulário das compras públicas se repete, e a segunda busca
    de uma Lambda quente quase não pergunta nada."""
    novas = sorted(f for f in formas if f not in _RADICAIS_JA_VISTOS)
    if novas:
        if len(_RADICAIS_JA_VISTOS) + len(novas) > MAXIMO_DE_RADICAIS_GUARDADOS:
            _RADICAIS_JA_VISTOS.clear()
        for linha in con.execute(
                "SELECT x.f AS forma, (ts_lexize('portuguese_stem', x.f))[1] AS radical FROM unnest(%s::text[]) AS x(f)", (novas,)).fetchall():
            _RADICAIS_JA_VISTOS[linha["forma"]] = linha["radical"]
    return {f: _RADICAIS_JA_VISTOS[f] for f in formas if _RADICAIS_JA_VISTOS.get(f)}


def _chave_para_baixar(chave_compra: str | None, chave_contrato: str | None) -> dict[str, Any] | None:
    """Os pedaços da chave do portal que montam o endereço dos arquivos: {"compra": {...}, "contrato": {...} ou None}."""
    def partes(chave: str | None) -> dict[str, Any] | None:
        casou = PADRAO_DA_CHAVE.match(chave or "")
        return {"chave": chave, "cnpj": casou[1], "ano": int(casou[4]), "sequencial": int(casou[3])} if casou else None
    compra, contrato = partes(chave_compra), partes(chave_contrato)
    return {"compra": compra, "contrato": contrato} if compra or contrato else None


def _grupo(linha: dict[str, Any]) -> str | None:
    if linha["esfera"] == "F":
        return "federal"
    if linha["fonte"] == "tce_mg" or linha["esfera"] == "M":
        return "minas" if linha["uf"] == "MG" or (linha["fonte"] == "tce_mg" and not linha["uf"]) else "brasil"
    return None


@contextlib.contextmanager
def _so_pelo_indice(con: db.Conexao):
    """A consulta roda numa transação de leitura com a varredura da tabela inteira desligada. O índice de expressão só ganha estatística na
    primeira ANALYZE depois de criado, e sem ela o Postgres escolhia varrer as 3,4 milhões de linhas refazendo a normalização de cada uma
    (mais de 8 minutos medidos numa contagem). Com a varredura desligada ele só tem o índice para usar."""
    with con.transaction():
        con.execute("SET LOCAL enable_seqscan = off")
        con.execute(f"SET LOCAL statement_timeout = {TEMPO_MAXIMO_DA_CONSULTA_MS}")
        try:
            yield
        except QueryCanceled as erro:
            raise BuscaMuitoLonga(f"a consulta passou de {TEMPO_MAXIMO_DA_CONSULTA_MS} ms e foi cancelada") from erro


def _numero_de_linhas(con: db.Conexao) -> int:
    estimado = con.execute("SELECT coalesce(c.reltuples, -1)::bigint AS n FROM pg_class c WHERE c.oid = 'publicacao'::regclass").fetchone()["n"]
    if estimado >= TABELA_PEQUENA:
        return int(estimado)
    return int(con.execute("SELECT count(*) AS n FROM publicacao").fetchone()["n"])


def _frequencias(con: db.Conexao, palavras: list[str], n: int = 0) -> dict[str, int]:
    """Em quantas linhas da publicacao cada palavra aparece. As palavras comuns saem da estatística que a ANALYZE guarda para o índice (as
    1.000 palavras mais frequentes, cada uma com a fração de linhas que a têm): contar uma palavra de 800 mil linhas pelo índice obriga a
    visitar cada linha da tabela, e foram mais de 4 minutos medidos nas 3,4 milhões de linhas. As outras, que são raras, são contadas pelo
    índice na hora. Palavra que o índice não conhece fica com 0. Sem estatística (índice recém-criado e sem ANALYZE) todas são contadas."""
    estatistica: dict[str, float] = {}
    linha = con.execute(
        "SELECT most_common_elems::text::text[] AS palavras, most_common_elem_freqs AS fracoes FROM pg_stats "
        "WHERE schemaname = current_schema() AND tablename = 'idx_publicacao_palavras_do_objeto' LIMIT 1").fetchone()
    if linha and linha["palavras"] and linha["fracoes"]:
        estatistica = dict(zip(linha["palavras"], linha["fracoes"]))
    df = {p: int(round(estatistica[p] * n)) for p in palavras if p in estatistica and n > 0}
    faltam = [p for p in palavras if p not in df]
    if faltam:
        with _so_pelo_indice(con):
            linhas = con.execute(
                f"SELECT x.l AS palavra, (SELECT count(*) FROM publicacao WHERE {EXPRESSAO} @@ quote_literal(x.l)::tsquery) AS df "
                "FROM unnest(%s::text[]) AS x(l)", (faltam,)).fetchall()
        df.update({linha["palavra"]: int(linha["df"]) for linha in linhas})
    return df


def _palavras_que_decidem(pesos: dict[str, float], total: float | None = None) -> list[str]:
    """As palavras mais pesadas, em número mínimo, cuja soma passa de (1 - limiar) do peso total: quem não tem nenhuma delas não chega ao limiar."""
    total = sum(pesos.values()) if total is None else total
    escolhidas: list[str] = []
    soma = 0.0
    for palavra, peso in sorted(pesos.items(), key=lambda par: (-par[1], par[0])):
        escolhidas.append(palavra)
        soma += peso
        if soma > (1 - leitura.LIMIAR_DE_COMPRA_PARECIDA) * total:
            break
    return escolhidas


MAXIMO_DE_CONJUNTOS = 300
FOLGA_DAS_LEVES = 0.12


def _conjuntos_que_bastam(pesos: dict[str, float], total: float | None = None) -> list[list[str]] | None:
    """Os conjuntos de palavras pesadas que, juntos com todas as leves, chegam ao limiar: linha que não tem nenhum deles não chega a 0,300
    nem com o crédito inteiro de cada palavra (a conta real dá só metade para o radical, então esta condição só pode sobrar candidata, nunca
    faltar). Devolve None quando são conjuntos demais, e aí vale a regra das palavras que decidem."""
    total = sum(pesos.values()) if total is None else total
    ordem = sorted(pesos.items(), key=lambda par: (-par[1], par[0]))
    folga, cabe = 0.0, len(ordem)
    while cabe > 0 and folga + ordem[cabe - 1][1] <= FOLGA_DAS_LEVES * total:
        folga += ordem[cabe - 1][1]
        cabe -= 1
    pesadas = ordem[:cabe]
    falta = leitura.LIMIAR_DE_COMPRA_PARECIDA * total - folga - 1e-9
    if falta <= 0 or not pesadas:
        return None
    resto = [0.0] * (len(pesadas) + 1)
    for i in range(len(pesadas) - 1, -1, -1):
        resto[i] = resto[i + 1] + pesadas[i][1]
    achados: list[list[str]] = []

    def anda(inicio: int, escolhidas: list[str], soma: float) -> bool:
        for j in range(inicio, len(pesadas)):
            if soma + resto[j] < falta:
                return True
            if soma + pesadas[j][1] >= falta:
                achados.append(escolhidas + [pesadas[j][0]])
                if len(achados) > MAXIMO_DE_CONJUNTOS:
                    return False
            elif not anda(j + 1, escolhidas + [pesadas[j][0]], soma + pesadas[j][1]):
                return False
        return True

    if anda(0, [], 0.0) and achados:
        return achados
    return _combinacoes_do_menor_tamanho(pesadas, falta)


def _combinacoes_do_menor_tamanho(pesadas: list[tuple[str, float]], falta: float) -> list[list[str]] | None:
    """Quando os conjuntos exatos são demais: todo conjunto que chega ao limiar tem pelo menos k palavras pesadas (k é o menor número de
    palavras cuja soma passa de `falta`, tomadas da mais pesada para a mais leve), então tem alguma combinação de k delas. Linha sem
    nenhuma combinação de k palavras pesadas não chega ao limiar. Só vale com k de 2 em diante."""
    soma, k = 0.0, 0
    for _palavra, peso in pesadas:
        soma += peso
        k += 1
        if soma >= falta:
            break
    while k >= 2 and math.comb(len(pesadas), k) > MAXIMO_DE_CONJUNTOS:
        k -= 1
    if k < 2:
        return None
    return [list(c) for c in itertools.combinations([p for p, _ in pesadas], k)]


def _tsquery_dos_conjuntos(conjuntos: list[list[str]]) -> str:
    return " | ".join("(" + " & ".join(_aspas(p) for p in c) + ")" for c in conjuntos)


def _aspas(palavra: str) -> str:
    return "'" + palavra.replace("'", "''").replace("\\", "\\\\") + "'"


def _tsquery_ou(palavras: list[str]) -> str:
    return " | ".join("'" + p.replace("'", "''").replace("\\", "\\\\") + "'" for p in palavras)


def buscar(con: db.Conexao, *, objeto: Any, limite: Any = LIMITE_PADRAO_POR_GRUPO, primeiro_ano: Any = PRIMEIRO_ANO) -> dict[str, Any]:
    if not isinstance(objeto, str) or not leitura.TAMANHO_MINIMO_DO_OBJETO <= len(objeto.strip()) <= leitura.TAMANHO_MAXIMO_DO_OBJETO:
        raise EntradaInvalida(f"objeto tem de ser um texto de {leitura.TAMANHO_MINIMO_DO_OBJETO} a {leitura.TAMANHO_MAXIMO_DO_OBJETO} caracteres")
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO_POR_GRUPO:
        raise EntradaInvalida(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO_POR_GRUPO}")
    if isinstance(primeiro_ano, bool) or not isinstance(primeiro_ano, int) or not 2000 <= primeiro_ano <= 2100:
        raise EntradaInvalida("primeiro_ano tem de ser um ano de 2000 a 2100")
    inicio = time.perf_counter()
    objeto = objeto.strip()
    pedido = leitura.palavras_do_pedido(con, objeto)
    if not pedido:
        raise EntradaInvalida("o objeto nao tem nenhuma palavra que a busca entenda (so numeros ou palavras curtas)")
    formas_do_pedido = leitura.formas_do_pedido(con, objeto)
    t_montagem = time.perf_counter()
    n = _numero_de_linhas(con)
    df = _frequencias(con, sorted(pedido), n)
    peso = {p: math.log((n + 1) / (df.get(p, 0) + 0.5)) for p in pedido}
    # Palavra que nenhuma linha tem (df 0) pesa no total do pedido, mas não pode ajudar nenhuma linha a chegar ao limiar.
    existentes = {p: w for p, w in peso.items() if df.get(p, 0) > 0}
    total = sum(peso.values())
    sem_chance = sum(existentes.values()) < leitura.LIMIAR_DE_COMPRA_PARECIDA * total
    conjuntos = None if sem_chance else _conjuntos_que_bastam(existentes, total)
    decisivas = [] if sem_chance else _palavras_que_decidem(existentes, total)
    consulta = _tsquery_dos_conjuntos(conjuntos) if conjuntos else _tsquery_ou(decisivas)
    de, ate = f"{primeiro_ano}-01-01", f"{dt.date.today().year + 1}-01-01"
    with _so_pelo_indice(con):
        linhas = [] if not consulta else con.execute(
            "SELECT fonte, etapa, chave_origem, chave_compra, cnpj_orgao, orgao, municipio, uf, esfera, objeto, valor_estimado, valor_final, "
            "publicada_em, assinada_em, situacao "
            f"FROM publicacao WHERE {EXPRESSAO} @@ %s::tsquery AND cancelada = 0 AND (esfera IN ('M', 'F') OR fonte = 'tce_mg') "
            "AND coalesce(publicada_em, assinada_em) >= %s AND coalesce(publicada_em, assinada_em) < %s "
            "ORDER BY coalesce(publicada_em, assinada_em) DESC, chave_origem LIMIT %s",
            (consulta, de, ate, MAXIMO_DE_CANDIDATAS + 1)).fetchall()
    t_consulta = time.perf_counter()
    cortada = len(linhas) > MAXIMO_DE_CANDIDATAS
    por_compra: dict[tuple[str, str], dict[str, Any]] = {}
    lidas = 0
    lidas_agora = linhas[:MAXIMO_DE_CANDIDATAS]
    formas_de = [formas_do_objeto(linha["objeto"]) for linha in lidas_agora]
    radical = radicais_das_formas(con, set().union(*formas_de) if formas_de else set())
    t_radicais = time.perf_counter()
    for linha, formas in zip(lidas_agora, formas_de):
        grupo = _grupo(linha)
        if grupo is None:
            continue
        palavras = frozenset(r for r in (radical.get(f) for f in formas) if r and leitura._palavra_que_conta(r))
        nota = leitura.cobertura(pedido, palavras, lambda p: peso[p], formas_do_pedido=formas_do_pedido, formas_do_outro=formas)
        lidas += 1
        if nota < leitura.LIMIAR_DE_COMPRA_PARECIDA:
            continue
        e_contrato = linha["etapa"] == "contrato"
        chave_compra = linha["chave_compra"] if e_contrato else linha["chave_origem"]
        identidade = (linha["fonte"], chave_compra or linha["chave_origem"])
        data = linha["publicada_em"] or linha["assinada_em"]
        atual = por_compra.get(identidade)
        if atual is not None:
            atual["contratos_da_compra"] += 1 if e_contrato else 0
            if nota <= atual["semelhanca"]:
                continue
            contratos = atual["contratos_da_compra"]
        else:
            contratos = 1 if e_contrato else 0
        por_compra[identidade] = {
            "grupo": grupo, "semelhanca": round(nota, leitura.CASAS), "fonte": linha["fonte"], "etapa": linha["etapa"],
            "chave_origem": linha["chave_origem"], "objeto": linha["objeto"], "orgao": linha["orgao"], "cnpj_orgao": linha["cnpj_orgao"],
            "municipio": linha["municipio"], "uf": linha["uf"], "esfera": linha["esfera"],
            "valor": linha["valor_final"] if linha["valor_final"] is not None else linha["valor_estimado"], "data": data[:10] if data else None,
            "situacao": linha["situacao"], "contratos_da_compra": contratos,
            "baixar": _chave_para_baixar(chave_compra, linha["chave_origem"] if e_contrato else None) if linha["fonte"] == "pncp" else None}
    ordem = lambda c: (-c["semelhanca"], _de_cabeca_para_baixo(c["data"]), c["chave_origem"])  # noqa: E731
    compras: list[dict[str, Any]] = []
    for grupo in GRUPOS:
        compras += sorted((c for c in por_compra.values() if c["grupo"] == grupo), key=ordem)[:limite]
    fim = time.perf_counter()
    ms = lambda a, b: round((b - a) * 1000, 1)  # noqa: E731
    return {
        "objeto": objeto, "limiar": leitura.LIMIAR_DE_COMPRA_PARECIDA, "primeiro_ano": primeiro_ano, "compras": compras,
        "palavras_do_pedido": {p: round(peso[p], leitura.CASAS) for p in sorted(pedido, key=lambda p: -peso[p])},
        "palavras_que_decidem": decisivas, "linhas_na_tabela": n, "candidatas_lidas": lidas, "candidatas_cortadas": cortada,
        "tempos_ms": {"montagem_do_pedido": ms(inicio, t_montagem), "consulta_ao_banco": ms(t_montagem, t_consulta),
                      "radicais_e_formas": ms(t_consulta, t_radicais), "nota_de_parecenca": ms(t_radicais, fim), "total": ms(inicio, fim)}}


def _de_cabeca_para_baixo(data: str | None) -> str:
    """A data mais recente primeiro dentro de uma ordenação crescente: cada dígito vira o complemento a 9. Sem data, por último."""
    return "z" if not data else "".join(str(9 - int(c)) if c.isdigit() else c for c in data)
