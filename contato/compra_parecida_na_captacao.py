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
   alcançaria o limiar. As candidatas saem da tabela palavras_da_publicacao (migração 0029), que guarda o vetor de palavras de cada
   publicação que a busca pode devolver, gravada na ordem da data, e a condição vai partida em pedaços, um por palavra mais rara. Das que
   passam ficam as 6.000 mais novas (MAXIMO_DE_CANDIDATAS), e só elas vão à publicacao buscar o objeto e o resto, pela chave. As duas
   consultas ao banco (a contagem das palavras raras e a leitura das candidatas) somam no máximo 8 s (TEMPO_MAXIMO_DA_CONSULTA_MS), e
   passou disso a busca para com BuscaMuitoLonga.
4- A nota é a mesma conta da busca de dentro, a cobertura de base_de_leitura.cobertura: a soma dos pesos das palavras do pedido que a linha
   também tem, dividida pela soma dos pesos de todas as palavras do pedido, e o radical que bate sem nenhuma forma em comum vale a metade.
   Fica quem tem nota de 0,300 ou mais (LIMIAR_DE_COMPRA_PARECIDA).
Saída: as compras e os contratos parecidos em três grupos, nesta ordem: Minas (município de Minas Gerais e o Tribunal de Contas de Minas),
o resto do país (municípios) e os órgãos federais. Dentro do grupo, a nota maior vem primeiro e a data só desempata (Decisão 26). Os
contratos da mesma compra viram uma linha só. Cada linha traz o objeto, o órgão, a cidade, o valor, a data, a nota e a chave para baixar os
arquivos no portal na hora (`baixar`, no formato do endereço do portal: CNPJ do órgão, ano e sequencial da compra, e do contrato quando é
contrato). Sem chave do portal (o contrato do Tribunal de Contas de Minas não tem arquivo no portal), `baixar` vem nulo. A resposta traz o
tempo de cada etapa em milissegundos. Só lê. Nada aqui depende da modalidade da compra: o índice e a busca olham só o objeto.
Desde a migração 0033 os passos 3 e 4 são lidos do índice próprio (contato/indice_da_busca.py) quando ele está montado, com a mesma regra. Sem
ele, ou com o primeiro ano antes de 2024, vale o caminho descrito acima, e a resposta diz qual rodou em `indice_proprio`.
Como se prova: tests/test_compra_parecida_na_captacao.py, tests/test_indice_da_busca.py e scripts/prova_da_busca_na_captacao.py.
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
from contato import db, indice_da_busca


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
# O comentário que a última declaração da migração 0029 grava na tabela palavras_da_publicacao, depois de conferir que ela cobre toda a
# publicacao e de os dois índices ficarem válidos. Com outro comentário (preenchimento pela metade, índice faltando) ou sem a tabela, a
# busca lê a publicacao pelo índice da 0028, o caminho de antes, com o mesmo resultado e mais devagar.
PALAVRAS_PRONTAS = "preenchida e conferida pela migração 0029, com os índices: pronta para a busca"


_DE = "ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüçABCDEFGHIJKLMNOPQRSTUVWXYZ"
_PARA = "aaaaaeeeeiiiiooooouuuucaaaaaeeeeiiiiooooouuuucabcdefghijklmnopqrstuvwxyz"
_TABELA = str.maketrans(_DE, _PARA)
_PLURAIS = (  # as seis regras de normaliza_busca (migração 0028), na mesma ordem
    (re.compile(r"([a-z]{2,})(oes|aes)\b"), r"\1ao"), (re.compile(r"([a-z]{3,})ais\b"), r"\1al"),
    (re.compile(r"([a-z]{3,})eis\b"), r"\1el"), (re.compile(r"([a-z]{2,})ens\b"), r"\1em"),
    (re.compile(r"([a-z]{3,}[aeo]r)es\b"), r"\1"), (re.compile(r"([a-z]{3,}[aeiou])s\b"), r"\1"))
_PEDACO = re.compile(r"[0-9A-Za-z\u00aa\u00b5\u00ba\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f]+")
# As seis regras numa passada só. Cada regra troca o fim de um trecho de letras de a a z que termina numa fronteira de palavra, e o que
# ela deixa no fim (ao, al, el, em, ar, er, or) nenhuma regra seguinte pega, porque todas pedem um s no fim. Por isso aplicar as seis em
# sequência no texto inteiro é o mesmo que dar a cada trecho a primeira regra que serve: a passada acha só os trechos que terminam em
# vogal ou n mais s, e o _singular escolhe a regra pelo tamanho e pelo fim do trecho (o mínimo de letras de cada expressão de _PLURAIS).
_TERMINA_EM_PLURAL = re.compile(r"[a-z]+[aeioun]s\b")
_LETRA = "0-9A-Za-z\u00aa\u00b5\u00ba\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f"
# O pedaço de _PEDACO que conta (base_de_leitura._palavra_que_conta: três letras ou mais e nenhum algarismo), achado direto: um trecho
# sem algarismo de três ou mais letras que não encosta em outra letra nem em algarismo dos dois lados.
_PEDACO_QUE_CONTA = re.compile(rf"(?<![{_LETRA}])[A-Za-z\u00aa\u00b5\u00ba\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f]{{3,}}(?![{_LETRA}])")
_SEPARADOR = "\x00"   # o texto do banco nunca tem o caractere nulo, e ele não é letra: a fronteira de palavra continua no mesmo lugar


def _singular(casou: re.Match[str]) -> str:
    p = casou.group()
    n = len(p)
    if n >= 5 and p.endswith(("oes", "aes")):
        return p[:-3] + "ao"
    if n >= 6 and p.endswith("ais"):
        return p[:-3] + "al"
    if n >= 6 and p.endswith("eis"):
        return p[:-3] + "el"
    if n >= 5 and p.endswith("ens"):
        return p[:-3] + "em"
    if n >= 7 and p.endswith("res") and p[-4] in "aeo":
        return p[:-2]
    if n >= 5 and p[-2] in "aeiou":
        return p[:-1]
    return p


def _formas_de_varios(textos: list[str]) -> list[frozenset[str]]:
    """formas_do_objeto de cada texto, com as expressões rodando uma vez no lote inteiro em vez de uma vez por linha (uns 45
    microssegundos por linha a menos, medidos em 6.000 candidatas). Dá exatamente o mesmo que formas_do_objeto_uma_a_uma."""
    juntos = _SEPARADOR.join(t.lower() if t.isascii() else t.translate(_TABELA) for t in (texto or "" for texto in textos))
    juntos = _TERMINA_EM_PLURAL.sub(_singular, juntos)
    return [frozenset(p if p.isascii() else p.lower() for p in _PEDACO_QUE_CONTA.findall(t)) for t in juntos.split(_SEPARADOR)]


def formas_do_objeto(texto: str) -> frozenset[str]:
    """As formas das palavras do objeto, sem acento e no singular, como a normaliza_busca as deixa, feitas aqui para a linha candidata não
    pagar as seis expressões regulares dentro do banco (59 microssegundos por linha medidos, o grosso do tempo da busca). Pedaço com
    algarismo e pedaço de menos de três letras ficam de fora, como em base_de_leitura._palavra_que_conta."""
    return _formas_de_varios([texto])[0]


def formas_do_objeto_uma_a_uma(texto: str) -> frozenset[str]:
    """A conta de formas_do_objeto escrita como a normaliza_busca: o translate e as seis expressões, uma depois da outra. Fica como a
    referência que os testes comparam com a passada única."""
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
def _so_pelo_indice(con: db.Conexao, prazo: float | None = None):
    """A consulta roda numa transação de leitura com a varredura da tabela inteira desligada. O índice de expressão só ganha estatística na
    primeira ANALYZE depois de criado, e sem ela o Postgres escolhia varrer as 3,4 milhões de linhas refazendo a normalização de cada uma
    (mais de 8 minutos medidos numa contagem). Com a varredura desligada ele só tem o índice para usar.
    O prazo (time.monotonic) é o fim do tempo da busca inteira: a contagem das palavras raras e a leitura das candidatas dividem os mesmos
    TEMPO_MAXIMO_DA_CONSULTA_MS, e a segunda só ganha o que a primeira deixou. Sem prazo, o bloco tem o tempo inteiro."""
    resta = TEMPO_MAXIMO_DA_CONSULTA_MS if prazo is None else int((prazo - time.monotonic()) * 1000)
    if resta < 1:
        raise BuscaMuitoLonga(f"a busca passou de {TEMPO_MAXIMO_DA_CONSULTA_MS} ms no banco e parou")
    with con.transaction():
        con.execute("SET LOCAL enable_seqscan = off")
        con.execute(f"SET LOCAL statement_timeout = {resta}")
        try:
            yield
        except QueryCanceled as erro:
            raise BuscaMuitoLonga(f"a busca passou de {TEMPO_MAXIMO_DA_CONSULTA_MS} ms no banco e foi cancelada") from erro


def _numero_de_linhas(con: db.Conexao) -> int:
    estimado = con.execute("SELECT coalesce(c.reltuples, -1)::bigint AS n FROM pg_class c WHERE c.oid = 'publicacao'::regclass").fetchone()["n"]
    if estimado >= TABELA_PEQUENA:
        return int(estimado)
    return int(con.execute("SELECT count(*) AS n FROM publicacao").fetchone()["n"])


def _frequencias(con: db.Conexao, palavras: list[str], n: int = 0, prazo: float | None = None) -> dict[str, int]:
    """Em quantas linhas da publicacao cada palavra aparece. As palavras comuns saem da estatística que a ANALYZE guarda para o índice (as
    1.000 palavras mais frequentes, cada uma com a fração de linhas que a têm): contar uma palavra de 800 mil linhas pelo índice obriga a
    visitar cada linha da tabela, e foram mais de 4 minutos medidos nas 3,4 milhões de linhas. As outras, que são raras, são contadas pelo
    índice na hora. Palavra que o índice não conhece fica com 0. Sem estatística (índice recém-criado e sem ANALYZE) todas são contadas.
    A estatística vem pela função palavras_comuns_do_objeto() da migração 0031, que roda com os direitos do dono: a pg_stats só mostra
    estatística de índice ao dono dele, e no ar a busca roda com o usuário restrito (em 21/12/2026 ele lia zero linhas, contava tudo e
    a busca caía no teto de 8 s)."""
    estatistica: dict[str, float] = {}
    linha = con.execute("SELECT palavras, fracoes FROM palavras_comuns_do_objeto()").fetchone()
    if linha and linha["palavras"] and linha["fracoes"]:
        estatistica = dict(zip(linha["palavras"], linha["fracoes"]))
    df = {p: int(round(estatistica[p] * n)) for p in palavras if p in estatistica and n > 0}
    faltam = [p for p in palavras if p not in df]
    if faltam:
        with _so_pelo_indice(con, prazo):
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


def _palavras_guardadas_prontas(con: db.Conexao) -> bool:
    """Se a tabela da 0029 terminou de ser preenchida e conferida (o comentário final dela). Uma leitura do catálogo, sem tocar em linha."""
    linha = con.execute("SELECT obj_description(to_regclass('palavras_da_publicacao'), 'pg_class') = %s AS pronta",
                        (PALAVRAS_PRONTAS,)).fetchone()
    return bool(linha["pronta"])


def _tsquery_dos_conjuntos(conjuntos: list[list[str]]) -> str:
    return " | ".join("(" + " & ".join(_aspas(p) for p in c) + ")" for c in conjuntos)


def _tsquery_ou(palavras: list[str]) -> str:
    return " | ".join(_aspas(p) for p in palavras)


def _aspas(palavra: str) -> str:
    return "'" + palavra.replace("'", "''").replace("\\", "\\\\") + "'"


def _arvore(listas: list[list[str]]) -> str | None:
    """As listas de palavras (cada uma pede todas as suas palavras) juntas num OU fatorado pela primeira palavra: 'a' & ('b' | 'c') em vez de
    ('a' & 'b') | ('a' & 'c'). É a mesma condição, com cada palavra escrita uma vez por ramo. None quando alguma lista é vazia: a
    condição já vale sem mais nada."""
    if any(not lista for lista in listas):
        return None
    ramos: dict[str, list[list[str]]] = {}
    for lista in listas:
        ramos.setdefault(lista[0], []).append(lista[1:])
    partes = []
    for palavra, restos in ramos.items():
        resto = _arvore(restos)
        partes.append(_aspas(palavra) if resto is None else f"{_aspas(palavra)} & ({resto})")
    return partes[0] if len(partes) == 1 else " | ".join(f"({p})" for p in partes)


def _pedacos_da_consulta(conjuntos: list[list[str]] | None, decisivas: list[str], df: dict[str, int]) -> list[str]:
    """A condição das candidatas (algum dos conjuntos inteiro, ou alguma das palavras que decidem) partida em pedaços, um por palavra mais
    rara de cada conjunto: o pedaço da palavra w pede w e o resto de algum conjunto em que w é a mais rara. A linha é candidata quando
    satisfaz algum pedaço, a mesma condição de antes. Com um pedaço por palavra rara, o índice anda só pela lista dessa palavra em cada
    pedaço, em vez de andar pela de todas as palavras de uma vez (caso 7 do gabarito: 3,0 s numa expressão só e 0,4 s em pedaços, com 3,4
    milhões de linhas)."""
    listas = [sorted(c, key=lambda p: (df.get(p, 0), p)) for c in conjuntos] if conjuntos else [[p] for p in decisivas]
    ramos: dict[str, list[list[str]]] = {}
    for lista in listas:
        ramos.setdefault(lista[0], []).append(lista[1:])
    pedacos = []
    for palavra, restos in ramos.items():
        resto = _arvore(restos)
        pedacos.append(_aspas(palavra) if resto is None else f"{_aspas(palavra)} & ({resto})")
    return pedacos


def buscar(con: db.Conexao, *, objeto: Any, limite: Any = LIMITE_PADRAO_POR_GRUPO, primeiro_ano: Any = PRIMEIRO_ANO) -> dict[str, Any]:
    if not isinstance(objeto, str) or not leitura.TAMANHO_MINIMO_DO_OBJETO <= len(objeto.strip()) <= leitura.TAMANHO_MAXIMO_DO_OBJETO:
        raise EntradaInvalida(f"objeto tem de ser um texto de {leitura.TAMANHO_MINIMO_DO_OBJETO} a {leitura.TAMANHO_MAXIMO_DO_OBJETO} caracteres")
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO_POR_GRUPO:
        raise EntradaInvalida(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO_POR_GRUPO}")
    if isinstance(primeiro_ano, bool) or not isinstance(primeiro_ano, int) or not 2000 <= primeiro_ano <= 2100:
        raise EntradaInvalida("primeiro_ano tem de ser um ano de 2000 a 2100")
    inicio = time.perf_counter()
    prazo = time.monotonic() + TEMPO_MAXIMO_DA_CONSULTA_MS / 1000
    objeto = objeto.strip()
    pedido = leitura.palavras_do_pedido(con, objeto)
    if not pedido:
        raise EntradaInvalida("o objeto nao tem nenhuma palavra que a busca entenda (so numeros ou palavras curtas)")
    formas_do_pedido = leitura.formas_do_pedido(con, objeto)
    t_montagem = time.perf_counter()
    n = _numero_de_linhas(con)
    pelo_indice = indice_da_busca.buscar(con, pedido=pedido, formas_do_pedido=formas_do_pedido, limite=limite, primeiro_ano=primeiro_ano,
                                         linhas_na_tabela=n, prazo=prazo)
    if pelo_indice is not None:
        return _resposta_do_indice(pelo_indice, objeto, limite, primeiro_ano, n, inicio, t_montagem)
    prontas = _palavras_guardadas_prontas(con)
    df = _frequencias(con, sorted(pedido), n, prazo)
    peso = {p: math.log((n + 1) / (df.get(p, 0) + 0.5)) for p in pedido}
    # Palavra que nenhuma linha tem (df 0) pesa no total do pedido, mas não pode ajudar nenhuma linha a chegar ao limiar.
    existentes = {p: w for p, w in peso.items() if df.get(p, 0) > 0}
    total = sum(peso.values())
    sem_chance = sum(existentes.values()) < leitura.LIMIAR_DE_COMPRA_PARECIDA * total
    conjuntos = None if sem_chance else _conjuntos_que_bastam(existentes, total)
    decisivas = [] if sem_chance else _palavras_que_decidem(existentes, total)
    pedacos = [] if sem_chance else _pedacos_da_consulta(conjuntos, decisivas, df)
    de, ate = f"{primeiro_ano}-01-01", f"{dt.date.today().year + 1}-01-01"
    # As candidatas saem da tabela ao lado (migração 0029): o vetor guardado não refaz a normalização, a linha estreita só leva a chave e
    # a data, e a tabela gravada na ordem da data deixa a leitura da mais nova para a mais velha andar em sequência. Só as 6.001 mais novas
    # vão à publicacao buscar o resto, pela chave, e o filtro da busca (não cancelada, município, federal ou Tribunal de Minas) é conferido
    # de novo nela.
    # Sem o sinal da 0029 (tabela pela metade ou sem índice), as candidatas saem da publicacao pelo índice da 0028, a consulta de antes da
    # tabela ao lado: as mesmas linhas, na mesma ordem, mais devagar. A resposta diz qual dos dois caminhos rodou (palavras_guardadas).
    with _so_pelo_indice(con, prazo):
        if pedacos and not prontas:
            linhas = con.execute(
                "SELECT fonte, etapa, chave_origem, chave_compra, cnpj_orgao, orgao, municipio, uf, esfera, objeto, valor_estimado, "
                "valor_final, publicada_em, assinada_em, situacao "
                f"FROM publicacao WHERE {EXPRESSAO} @@ %s::tsquery AND cancelada = 0 AND (esfera IN ('M', 'F') OR fonte = 'tce_mg') "
                "AND coalesce(publicada_em, assinada_em) >= %s AND coalesce(publicada_em, assinada_em) < %s "
                "ORDER BY coalesce(publicada_em, assinada_em) DESC, chave_origem LIMIT %s",
                (_tsquery_dos_conjuntos(conjuntos) if conjuntos else _tsquery_ou(decisivas), de, ate, MAXIMO_DE_CANDIDATAS + 1)).fetchall()
        else:
            linhas = [] if not pedacos else con.execute(
                "SELECT p.fonte, p.etapa, p.chave_origem, p.chave_compra, p.cnpj_orgao, p.orgao, p.municipio, p.uf, p.esfera, p.objeto, "
                "p.valor_estimado, p.valor_final, p.publicada_em, p.assinada_em, p.situacao "
                "FROM (SELECT s.fonte, s.chave_origem, s.data FROM palavras_da_publicacao s "
                f"WHERE s.vetor IS NOT NULL AND ({' OR '.join(['s.vetor @@ %s::tsquery'] * len(pedacos))}) AND s.data >= %s AND s.data < %s "
                "ORDER BY s.data DESC, s.chave_origem LIMIT %s) AS c "
                "JOIN publicacao p ON p.fonte = c.fonte AND p.chave_origem = c.chave_origem "
                "WHERE p.cancelada = 0 AND (p.esfera IN ('M', 'F') OR p.fonte = 'tce_mg') "
                "ORDER BY c.data DESC, c.chave_origem",
                (*pedacos, de, ate, MAXIMO_DE_CANDIDATAS + 1)).fetchall()
    t_consulta = time.perf_counter()
    cortada = len(linhas) > MAXIMO_DE_CANDIDATAS
    por_compra: dict[tuple[str, str], dict[str, Any]] = {}
    lidas = 0
    lidas_agora = linhas[:MAXIMO_DE_CANDIDATAS]
    formas_de = _formas_de_varios([linha["objeto"] for linha in lidas_agora])
    radical = radicais_das_formas(con, set().union(*formas_de) if formas_de else set())
    # Só o radical que é palavra do pedido muda a nota (a cobertura soma as palavras do pedido que a linha também tem), então cada forma
    # vai direto ao radical do pedido que ela dá, e a linha leva só essas palavras: a nota é a mesma, com menos conta por linha.
    do_pedido = {f: r for f, r in radical.items() if r in pedido and leitura._palavra_que_conta(r)}
    t_radicais = time.perf_counter()
    for linha, formas in zip(lidas_agora, formas_de):
        grupo = _grupo(linha)
        if grupo is None:
            continue
        palavras = frozenset(do_pedido[f] for f in formas & do_pedido.keys())
        nota = leitura.cobertura(pedido, palavras, lambda p: peso[p], formas_do_pedido=formas_do_pedido, formas_do_outro=formas)
        lidas += 1
        if nota < leitura.LIMIAR_DE_COMPRA_PARECIDA:
            continue
        e_contrato = linha["etapa"] == "contrato"
        chave_compra = linha["chave_compra"] if e_contrato else linha["chave_origem"]
        identidade = (linha["fonte"], chave_compra or linha["chave_origem"])
        atual = por_compra.get(identidade)
        if atual is not None:
            atual["contratos_da_compra"] += 1 if e_contrato else 0
            if nota <= atual["semelhanca"]:
                continue
            contratos = atual["contratos_da_compra"]
        else:
            contratos = 1 if e_contrato else 0
        por_compra[identidade] = _compra_da_resposta(linha, grupo, nota, contratos)
    compras = _em_grupos(list(por_compra.values()), limite)
    fim = time.perf_counter()
    ms = lambda a, b: round((b - a) * 1000, 1)  # noqa: E731
    return {
        "objeto": objeto, "limiar": leitura.LIMIAR_DE_COMPRA_PARECIDA, "primeiro_ano": primeiro_ano, "compras": compras,
        "palavras_do_pedido": {p: round(peso[p], leitura.CASAS) for p in sorted(pedido, key=lambda p: -peso[p])},
        "palavras_que_decidem": decisivas, "linhas_na_tabela": n, "candidatas_lidas": lidas, "candidatas_cortadas": cortada,
        "palavras_guardadas": prontas, "indice_proprio": False,
        "tempos_ms": {"montagem_do_pedido": ms(inicio, t_montagem), "consulta_ao_banco": ms(t_montagem, t_consulta),
                      "radicais_e_formas": ms(t_consulta, t_radicais), "nota_de_parecenca": ms(t_radicais, fim), "total": ms(inicio, fim)}}


def _compra_da_resposta(linha: Any, grupo: str, nota: float, contratos: int) -> dict[str, Any]:
    e_contrato = linha["etapa"] == "contrato"
    chave_compra = linha["chave_compra"] if e_contrato else linha["chave_origem"]
    data = linha["publicada_em"] or linha["assinada_em"]
    return {
        "grupo": grupo, "semelhanca": round(nota, leitura.CASAS), "fonte": linha["fonte"], "etapa": linha["etapa"],
        "chave_origem": linha["chave_origem"], "objeto": linha["objeto"], "orgao": linha["orgao"], "cnpj_orgao": linha["cnpj_orgao"],
        "municipio": linha["municipio"], "uf": linha["uf"], "esfera": linha["esfera"],
        "valor": linha["valor_final"] if linha["valor_final"] is not None else linha["valor_estimado"], "data": data[:10] if data else None,
        "situacao": linha["situacao"], "contratos_da_compra": contratos,
        "baixar": _chave_para_baixar(chave_compra, linha["chave_origem"] if e_contrato else None) if linha["fonte"] == "pncp" else None}


def _em_grupos(compras: list[dict[str, Any]], limite: int) -> list[dict[str, Any]]:
    """Minas, resto do Brasil e federal, nesta ordem. Dentro do grupo a nota maior vem primeiro, e a data e a chave só desempatam."""
    ordem = lambda c: (-c["semelhanca"], _de_cabeca_para_baixo(c["data"]), c["chave_origem"])  # noqa: E731
    saida: list[dict[str, Any]] = []
    for grupo in GRUPOS:
        saida += sorted((c for c in compras if c["grupo"] == grupo), key=ordem)[:limite]
    return saida


def _resposta_do_indice(achado: dict[str, Any], objeto: str, limite: int, primeiro_ano: int, n: int, inicio: float, t_montagem: float) -> dict[str, Any]:
    """A mesma resposta da busca, montada com o que o índice próprio (contato/indice_da_busca.py) escolheu."""
    compras = _em_grupos([_compra_da_resposta(c["linha"], c["grupo"], c["semelhanca"], c["contratos_da_compra"]) for c in achado["linhas"]], limite)
    peso = achado["peso"]
    total = (time.perf_counter() - inicio) * 1000
    montagem = (t_montagem - inicio) * 1000
    return {
        "objeto": objeto, "limiar": leitura.LIMIAR_DE_COMPRA_PARECIDA, "primeiro_ano": primeiro_ano, "compras": compras,
        "palavras_do_pedido": {p: round(peso[p], leitura.CASAS) for p in sorted(peso, key=lambda p: -peso[p])},
        "palavras_que_decidem": achado["decisivas"], "linhas_na_tabela": n, "candidatas_lidas": achado["lidas"], "candidatas_cortadas": achado["cortada"],
        "palavras_guardadas": True, "indice_proprio": True, "indice_atualizado_em": achado["indice_de"], "blocos_lidos": achado["blocos"],
        # As formas e os radicais já vêm prontos do índice, e o tempo deles é zero.
        "tempos_ms": {"montagem_do_pedido": round(montagem, 1), "consulta_ao_banco": round(achado["ms_no_banco"], 1), "radicais_e_formas": 0.0,
                      "nota_de_parecenca": round(total - montagem - achado["ms_no_banco"], 1), "total": round(total, 1)}}


def _de_cabeca_para_baixo(data: str | None) -> str:
    """A data mais recente primeiro dentro de uma ordenação crescente: cada dígito vira o complemento a 9. Sem data, por último."""
    return "z" if not data else "".join(str(9 - int(c)) if c.isdigit() else c for c in data)
