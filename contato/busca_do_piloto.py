"""A busca geral do piloto de compras (item 12 do cartão do sistema 1), 18/12/2026.

Entrada: o número do usuário que está logado e o texto digitado (de 2 a 80 caracteres).
Processamento, em três passos:
1- Dentro de `acesso_do_piloto.visao_do_usuario` (papel compras_acesso, com a regra de acesso por linha), lê as secretarias que
   esse usuário enxerga: todas para o setor central, só a dele para quem é de secretaria. Esse é o único lugar onde a permissão
   é decidida, e ela vem do banco, não da tela.
2- Procura o texto, sem acento e sem maiúscula, em três lugares (mais o texto dos documentos, no passo 4): o plano anual (descrição do item, secretaria e número do plano),
   as compras publicadas (objeto, número da compra com o ano, processo, número no portal e unidade) e os contratos (objeto,
   fornecedor, CNPJ do fornecedor, secretaria e chave). Cada busca leva dentro do WHERE a lista de secretarias do passo 1, então
   linha de outra secretaria nem sai do banco. O setor central não leva a lista e acha tudo, inclusive o que ainda não tem
   secretaria.
3- A secretaria de cada coisa vem de onde o banco a guarda: o plano usa a secretaria lida do PDF (secretaria_do_item_do_plano),
   a compra usa a unidade que a publicou ou a ligação certa a uma linha do plano daquela secretaria, e o contrato usa o nome de
   secretaria da cópia noturna. Nome que o cadastro não reconhece (nem pelos apelidos) não pertence a nenhuma secretaria, e por
   isso só o setor central o vê.
4- (18/12/2026, migração 0013) O quarto grupo, "Documentos das compras", procura no texto que o leitor guardou de cada edital, termo
   de referência, projeto básico e estudo técnico (tabela texto_do_documento_da_compra). Cada resultado traz a compra, o nome do
   documento e o trecho onde a palavra aparece. O documento herda a permissão da compra dele: a mesma condição `visivel` das compras
   (unidade da secretaria ou ligação certa a uma linha do plano dela) vai dentro do WHERE, então documento de compra de outra
   secretaria nem sai do banco.
5- Os quatro grupos acham em três níveis, e o resultado de nível menor vem antes: 0 "exato" (a palavra como foi digitada, sem
   acento e sem maiúscula), 1 "forma" (singular ou plural da mesma palavra, pela função normaliza_busca e o dicionário português
   do Postgres) e 2 "aproximado" (erro de digitação: no título pela semelhança de trigramas da extensão pg_trgm, e no texto dos
   documentos pela lista de palavras que os documentos têm, palavra_dos_documentos). A palavra que já aparece nos documentos
   não é aproximada: só a que nenhum documento tem vira candidata a erro.
6- (26/12/2026, migração 0052) Nenhuma busca passa de 3 segundos, porque o que se repetia em cada uma já vem pronto do banco. Cada plano, compra e
   contrato guarda os campos sem acento e as palavras deles (CAMPOS), e a busca só compara. Dos documentos, quem tem as palavras sai do índice, e a nota
   que os põe em ordem lê só o pedaço da lista de palavras onde estão as digitadas (palavras_do_documento_por_balde), em vez de abrir a lista inteira de
   cada um. O texto só é aberto nos que vão para a tela, uma vez cada.
7- (26/12/2026) Sem `tipo`, cada grupo traz a primeira página dele. Com `tipo`, só esse grupo traz itens, os da `pagina` pedida, e os outros três trazem só o total,
   para a tela mostrar quantos há de cada um. A ordem de cada grupo não tem empate, e por isso nenhum item aparece em duas páginas nem some entre elas.
Saída: {"termo", "tipo", "pagina", "por_pagina", "grupos": [{"tipo", "rotulo", "total", "itens": [...]}]}, com até `LIMITE_POR_GRUPO` itens por página e o
total real de cada grupo. Quando o texto tem cara de número ("42/2026", "042"), a compra ou o contrato com aquele número exato, com ou
sem zeros à esquerda, vem no topo, e os que só contêm o texto num pedaço da chave ou do processo vêm depois, como "parcial", com o
campo em que casaram. Cada item traz `acerto` ("exato", "forma" ou "aproximado"). Nada aqui chama modelo de IA, e nada conhece a
cidade: o órgão é dado das tabelas.
"""
from __future__ import annotations

import contextlib
import json
import re
import string
from collections.abc import Callable
from typing import Any

from contato import acesso_do_piloto, db, plano_pdf
from contato.cpf_no_texto import NOME_LIMPO, cpf_mal_lido_com_bolinhas, nome_sem_cpf, nomes_limpos, sem_cpf
from contato.numeros_em_duvida import com_trecho
from contato.porta_do_cpf import ponta_do_corte

LIMITE_POR_GRUPO = 10           # quantos itens tem uma página
PAGINA_MAXIMA = 100_000
TAMANHO_MINIMO = 2
TAMANHO_MAXIMO = 80
NUMERO_E_ANO = "numero_da_compra || '/' || ano_da_compra::text"
PLANO, SECRETARIA_DO_PLANO, COMPRA, CONTRATO = "item_do_plano_anual", "secretaria_do_item_do_plano", "compra_publicada_do_orgao", "contrato_do_cliente"
# O que cada tabela guarda pronto para a busca (migração 0052), nesta ordem: em textos_da_busca, o campo sem acento e em minúscula, e em palavras_da_busca, as
# palavras dos primeiros, que são os de texto livre.
CAMPOS = {PLANO: ("descricao", "categoria", "classe_nome", "id_pca"), SECRETARIA_DO_PLANO: ("nome_lido",),
          COMPRA: ("objeto", "unidade", "numero_da_compra", NUMERO_E_ANO, "processo", "chave_origem"),
          CONTRATO: ("objeto", "fornecedor", "secretaria", "chave_origem")}
ROTULOS = {"plano": "Plano anual", "compra": "Compras publicadas", "contrato": "Contratos", "documento": "Documentos das compras"}
ACERTOS = ("exato", "forma", "aproximado")   # e "parcial", só na busca por número: casou num pedaço da chave, do processo ou do CNPJ
SEMELHANCA_DO_TITULO = 0.6      # word_similarity mínima entre o termo e o texto do título (pg_trgm), no nível "aproximado". É também o corte do operador %>
SEMELHANCA_DA_PALAVRA = 0.5     # similarity mínima entre a palavra digitada e uma palavra dos documentos
TAMANHO_MINIMO_DO_ERRO = 5      # palavra com menos letras que isto não ganha tolerância a erro, porque casaria com tudo
VIZINHAS_POR_PALAVRA = 5        # quantas palavras parecidas, no máximo, entram na busca de cada palavra digitada
TRECHO_ANTES = 110
TRECHO_TOTAL = 280
TAMANHO_DO_TITULO_GUARDADO = 120   # MAXIMO_DO_TITULO de contato/documentos_da_compra.py
FOLGA_DO_CPF = 120   # caracteres lidos a mais de cada lado do trecho: a palavra CPF e o começo do número podem ter ficado antes do corte
PG_TRGM = "public"                # o esquema onde a migração 0013 instala a extensão pg_trgm
_COM_ACENTO = "ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüç"
_SEM_ACENTO = "aaaaaeeeeiiiiooooouuuuc" * 2
CHAVE_DO_CONTRATO = "fonte || ' ' || chave_origem"


class TermoInvalido(ValueError):
    """O texto da busca é curto ou longo demais."""


def _plano(coluna: str) -> str:
    """A coluna sem acento e em minúscula, para comparar com o texto já limpo."""
    return f"lower(translate(COALESCE({coluna}, ''), '{_COM_ACENTO}', '{_SEM_ACENTO}'))"


def limpar(texto: Any) -> str:
    termo = " ".join(texto.split()) if isinstance(texto, str) else ""
    if not TAMANHO_MINIMO <= len(termo) <= TAMANHO_MAXIMO:
        raise TermoInvalido(f"o texto da busca tem de ter de {TAMANHO_MINIMO} a {TAMANHO_MAXIMO} caracteres")
    return termo


def _padrao(termo: str) -> str:
    chao = termo.translate(str.maketrans(_COM_ACENTO, _SEM_ACENTO)).lower()
    return "%" + re.sub(r"([\\%_])", r"\\\1", chao) + "%"


def _secretarias_visiveis(con: db.Conexao, usuario_id: int, visao: Callable = acesso_do_piloto.visao_do_usuario) -> tuple[bool, list[dict]]:
    quem = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if quem is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    with visao(con, usuario_id) as v:
        lista = [dict(l) for l in v.execute("SELECT id, slug, nome, apelidos FROM secretaria ORDER BY nome").fetchall()]
    return quem.papel == "central", [{"id": int(s["id"]), "slug": s["slug"], "nome": s["nome"],
                                      "apelidos": json.loads(s["apelidos"] or "[]")} for s in lista]


def _nomes_da_secretaria(nomes: list[str | None], secretarias: list[dict]) -> list[str]:
    """Os textos de `nomes` (unidade da compra ou secretaria do contrato) que o cadastro reconhece como alguma destas secretarias."""
    return sorted({n for n in nomes if n and plano_pdf.no_cadastro(n, secretarias) is not None})


def _nome_no_cadastro(texto: str | None, secretarias: list[dict]) -> str | None:
    """O nome de cadastro da secretaria a que o texto se refere, ou o próprio texto quando o cadastro não o reconhece."""
    achada = plano_pdf.no_cadastro(texto, secretarias) if texto else None
    return achada["nome"] if achada is not None else texto


def _ids_pelo_nome(termo: str, secretarias: list[dict]) -> list[int]:
    """As secretarias cujo nome ou apelido tem o texto buscado, para achar o plano pela secretaria sem juntar com a tabela dela."""
    alvo = plano_pdf.normalizar(termo)
    return [s["id"] for s in secretarias if alvo and any(alvo in plano_pdf.normalizar(n) for n in [s["nome"], *s["apelidos"]])]


def _tokens(chao: str) -> list[str]:
    """As palavras do termo já sem acento e em minúscula (letras e números), no máximo oito."""
    return re.findall(r"[a-z0-9]+", chao)[:8]


def _dobrar(texto: str) -> str:
    """Sem acento e em minúscula, letra a letra: o mesmo tamanho do original (é a conta da função dobra_texto do banco)."""
    return texto.translate(str.maketrans(_COM_ACENTO + string.ascii_uppercase, _SEM_ACENTO + string.ascii_lowercase))


@contextlib.contextmanager
def _so_pelos_indices(con: db.Conexao):
    """O Postgres não conta quanto custa ler do disco a lista de palavras de cada documento, e com palavra comum trocava o índice pela leitura de todas."""
    with con.transaction():
        con.execute("SET LOCAL enable_seqscan = off")
        yield


def _vizinhas(con: db.Conexao, tokens: list[str]) -> dict[str, list[str]]:
    """Para cada palavra digitada que nenhum documento tem (em nenhuma forma de singular ou plural), as palavras dos documentos que se
    parecem com ela (erro de digitação). Palavra curta, com número, ou que já aparece nos documentos, não entra."""
    achadas: dict[str, list[str]] = {}
    with _so_pelos_indices(con):
        em_nenhum = [p for p in dict.fromkeys(tokens) if len(p) >= TAMANHO_MINIMO_DO_ERRO and p.isalpha() and not con.execute(
            "SELECT EXISTS (SELECT 1 FROM texto_do_documento_da_compra WHERE busca @@ to_tsquery('portuguese', normaliza_busca(%s))) AS tem", (p,)).fetchone()["tem"]]
    for palavra in em_nenhum:
        linhas = con.execute(
            f"SELECT palavra FROM palavra_dos_documentos WHERE length(palavra) BETWEEN %(a)s AND %(b)s "
            f"AND {PG_TRGM}.similarity(palavra, %(p)s) >= %(minimo)s ORDER BY {PG_TRGM}.similarity(palavra, %(p)s) DESC, palavra LIMIT %(n)s",
            {"a": len(palavra) - 2, "b": len(palavra) + 2, "p": palavra, "minimo": SEMELHANCA_DA_PALAVRA, "n": VIZINHAS_POR_PALAVRA}).fetchall()
        if linhas:
            achadas[palavra] = [l["palavra"] for l in linhas]
    return achadas


def _consultas_de_texto(tokens: list[str], vizinhas: dict[str, list[str]]) -> dict[str, str | None]:
    """As consultas do Postgres (to_tsquery) que o texto dos documentos usa: `exato` e `forma` (as palavras digitadas, e a forma
    singular ou plural delas) e `aproximado` (cada palavra, ou as parecidas com ela). Sem palavra nenhuma, todas são None."""
    if not tokens:
        return {"exato": None, "aproximado": None}
    return {"exato": " & ".join(tokens),
            "aproximado": " & ".join(f"({' | '.join([t, *vizinhas[t]])})" if t in vizinhas else t for t in tokens)}


def _padrao_do_trecho(con: db.Conexao, tokens: list[str], vizinhas: dict[str, list[str]], nivel: int) -> str | None:
    """A expressão regular (começo de palavra mais o resto dela) que acha, no texto sem acento, a palavra a mostrar no trecho: a digitada
    no nível exato, o radical dela (menos a última letra) no nível de forma, e o radical mais as parecidas no aproximado."""
    if not tokens:
        return None
    uteis = [t for t in tokens if len(t) >= 3] or tokens
    if nivel == 0:
        partes = uteis
    else:
        radicais = []
        for t in uteis:
            r = con.execute("SELECT ts_lexize('portuguese_stem', normaliza_busca(%s)) AS r", (t,)).fetchone()["r"]
            radical = r[0] if r else t
            radicais.append(radical[:-1] if len(radical) >= 6 else radical)
        partes = radicais if nivel == 1 else [*radicais, *(w for t in uteis for w in vizinhas.get(t, []))]
    return "(" + "|".join(re.escape(p) for p in partes) + ")"


def _com_acentos(alternativas: str) -> str:
    """A expressão de palavras sem acento com cada letra trocada pela classe das suas variantes acentuadas ("a" vira [aáàâãä]), para o
    Postgres achar a palavra no texto original sem precisar tirar o acento do texto inteiro (que custa 1,5 s em 25 editais)."""
    variantes: dict[str, str] = {}
    for com, sem in zip(_COM_ACENTO, _SEM_ACENTO):
        if com.islower():
            variantes[sem] = variantes.get(sem, sem) + com
    return "".join(f"[{variantes[c]}]" if c in variantes else c for c in alternativas)


def _documentos(con: db.Conexao, parametros: dict[str, Any], visivel_compra: str) -> list[dict]:
    """Os documentos que têm as palavras, na ordem do nível e da nota (ts_rank com a norma 1, que divide pelo tamanho do documento). Quem tem as
    palavras sai dos índices, e a nota, só dos baldes delas (migração 0052). A lista inteira de palavras de um documento só é lida se faltar o balde dele."""
    achar = "to_tsquery('portuguese', normaliza_busca(%(aproximado)s))"
    tem_as_palavras = "SELECT chave_compra, sequencial_documento FROM texto_do_documento_da_compra WHERE"
    pedidas = con.execute("SELECT array_agg(DISTINCT p[1]) AS palavras, array_agg(DISTINCT balde_da_palavra(p[1])) AS baldes "
                          f"FROM regexp_matches({achar}::text, '''([^'']+)''', 'g') AS p", parametros).fetchone()
    return [dict(l) for l in con.execute(
        f"WITH com_as_palavras AS MATERIALIZED ({tem_as_palavras} busca @@ {achar}), "
        f"exatos AS MATERIALIZED ({tem_as_palavras} palavras @@ to_tsquery('simple', %(exato)s)), "
        f"formas AS MATERIALIZED ({tem_as_palavras} busca @@ to_tsquery('portuguese', normaliza_busca(%(q)s))), "
        "achados AS MATERIALIZED (SELECT a.chave_compra, a.sequencial_documento, "
        f"(ts_rank(string_agg(p.com_lugares, ' ')::tsvector, {achar}) / (ln((min(b.posicoes) + 1)::float8) / ln(2::float8)))::real AS peso "
        "FROM com_as_palavras a LEFT JOIN palavras_do_documento_por_balde b ON b.balde = ANY(%(baldes)s::smallint[]) "
        "AND b.chave_compra = a.chave_compra AND b.sequencial_documento = a.sequencial_documento "
        "LEFT JOIN LATERAL (SELECT u.lexeme || ':' || array_to_string(u.positions, ',') AS com_lugares FROM unnest(b.palavras) u "
        "WHERE u.lexeme = ANY(%(palavras)s::text[])) p ON TRUE GROUP BY a.chave_compra, a.sequencial_documento) "
        "SELECT a.chave_compra, a.sequencial_documento, d.titulo, d.tipo_nome, c.objeto, c.numero_da_compra, c.ano_da_compra, c.unidade, "
        "c.chave_origem, c.modalidade_nome, c.valor_estimado, c.valor_final, c.publicada_em, c.link_do_portal, "
        "CASE WHEN e.chave_compra IS NOT NULL THEN 0 WHEN f.chave_compra IS NOT NULL THEN 1 ELSE 2 END AS nivel, "
        f"COALESCE(a.peso, (SELECT ts_rank(t.busca, {achar}, 1) FROM texto_do_documento_da_compra t "
        "WHERE t.chave_compra = a.chave_compra AND t.sequencial_documento = a.sequencial_documento)) AS peso, count(*) OVER () AS total "
        "FROM achados a "
        "JOIN documento_da_compra d ON d.chave_compra = a.chave_compra AND d.sequencial_documento = a.sequencial_documento "
        "JOIN compra_publicada_do_orgao c ON c.chave_origem = a.chave_compra "
        "LEFT JOIN exatos e ON e.chave_compra = a.chave_compra AND e.sequencial_documento = a.sequencial_documento "
        "LEFT JOIN formas f ON f.chave_compra = a.chave_compra AND f.sequencial_documento = a.sequencial_documento "
        f"WHERE c.origem = 'contagem'{visivel_compra} "
        "ORDER BY nivel, peso DESC, c.publicada_em DESC NULLS LAST, a.chave_compra, a.sequencial_documento LIMIT %(limite)s OFFSET %(depois)s",
        {**parametros, "baldes": pedidas["baldes"], "palavras": pedidas["palavras"]}).fetchall()]


def _trechos(con: db.Conexao, linhas: list[dict], padroes: list[str | None]) -> dict[tuple[str, int], dict]:
    """Para cada documento achado, a janela do texto em volta da primeira ocorrência (com o acento do original) e o lugar da palavra nela."""
    if not linhas:
        return {}
    por_chave = {(l["chave_compra"], int(l["sequencial_documento"])): p for l, p in zip(linhas, padroes)}
    chaves, sequenciais, regras = [], [], []
    for (chave, sequencial), padrao in por_chave.items():
        chaves.append(chave)
        sequenciais.append(sequencial)
        regras.append(("\\m" + _com_acentos(padrao) + "[[:alnum:]]*") if padrao else "^")
    brutos = con.execute(
        "SELECT x.chave, x.seq, GREATEST(p.pos - %(antes)s, 1) AS inicio, substr(d.texto, GREATEST(p.pos - %(antes)s, 1), %(total)s) AS janela, "
        "substr(d.texto, GREATEST(p.pos - %(antes)s - %(folga)s, 1), %(total)s + 2 * %(folga)s) AS com_folga, "
        "length(d.texto) AS tamanho, t.conferencia_dos_numeros AS conferencia, "
        "CASE WHEN t.conferencia_dos_numeros IS NOT NULL THEN d.texto END AS texto_conferido FROM unnest(%(chaves)s::text[], %(seqs)s::int[], %(regras)s::text[]) AS x(chave, seq, regra) "
        "JOIN texto_do_documento_da_compra t ON t.chave_compra = x.chave AND t.sequencial_documento = x.seq "
        # o OFFSET 0 faz o texto ser aberto e percorrido uma vez só: sem ele, o Postgres refaz as duas contas em cada coluna que as usa
        "CROSS JOIN LATERAL (SELECT t.texto || '' AS texto OFFSET 0) d "
        "CROSS JOIN LATERAL (SELECT regexp_instr(d.texto, x.regra, 1, 1, 0, 'i') AS pos OFFSET 0) p",
        {"antes": TRECHO_ANTES, "total": TRECHO_TOTAL, "folga": FOLGA_DO_CPF, "chaves": chaves, "seqs": sequenciais, "regras": regras}).fetchall()
    saida: dict[tuple[str, int], dict] = {}
    for b in brutos:
        padrao = por_chave[(b["chave"], int(b["seq"]))]
        pula = int(b["inicio"]) - max(int(b["inicio"]) - FOLGA_DO_CPF, 1)   # quantos caracteres da folga vieram antes da janela
        limpo = " ".join(cpf_mal_lido_com_bolinhas(b["com_folga"])[pula:pula + len(b["janela"])].split())
        achou = re.search(r"\b" + padrao + "[a-z0-9]*", _dobrar(limpo)) if padrao else None
        antes = "… " if int(b["inicio"]) > 1 else ""
        depois = " …" if int(b["inicio"]) - 1 + len(b["janela"]) < int(b["tamanho"]) else ""
        saida[(b["chave"], int(b["seq"]))] = {
            "trecho": antes + limpo + depois,
            "destaque": [achou.start() + len(antes), achou.end() + len(antes)] if achou else None,
            **_numeros_em_duvida(b["conferencia"], b["texto_conferido"], int(b["inicio"]) - 1, int(b["inicio"]) - 1 + len(b["janela"]))}
    return saida


def _numeros_em_duvida(conferencia: dict | None, texto: str | None, inicio: int, fim: int) -> dict[str, list[dict] | None]:
    """Os números do documento em que as duas leituras discordam (23/12/2026, Decisão 190), cada um com a página, as duas leituras e o pedaço
    de texto em volta dele. Em numeros_em_duvida vão os das páginas que o trecho achado toca, e no_trecho diz se o número aparece nele. None
    quando nenhuma dessas páginas foi conferida. Em numeros_em_duvida_fora_do_trecho vão os das outras páginas do documento, e None quando o
    documento nunca foi conferido. O CPF não sai: com_trecho o tira das duas leituras e do trecho."""
    if conferencia is None or texto is None:
        return {"numeros_em_duvida": None, "numeros_em_duvida_fora_do_trecho": None}
    paginas = {p["pagina"] for p in conferencia["paginas_conferidas"] if p["inicio"] < fim and p["fim"] > inicio}
    perto, longe = [], []
    for n in com_trecho(conferencia, texto):
        numero = {"pagina": n["pagina"], "primeira": n["primeira"], "segunda": n["segunda"], "trecho": n["trecho"]}
        if n["pagina"] in paginas:
            perto.append({**numero, "no_trecho": n["inicio"] is not None and n["inicio"] < fim and n["fim"] > inicio})
        else:
            longe.append(numero)
    return {"numeros_em_duvida": perto if paginas else None, "numeros_em_duvida_fora_do_trecho": longe}


def _grupo(tipo: str, linhas: list[dict], itens: list[dict]) -> dict:
    return {"tipo": tipo, "rotulo": ROTULOS[tipo], "total": int(linhas[0]["total"]) if linhas else 0, "itens": itens}


def _objetos_parecidos(con: db.Conexao, chave: str, tabela: str, chao: str) -> list[str]:
    """As chaves de quem tem o objeto parecido com o texto digitado, pelo índice de trigramas da migração 0052. O operador %> compara com o corte padrão do
    pg_trgm, 0,6, o mesmo de SEMELHANCA_DO_TITULO. Esta conta, feita no objeto de cada linha, era metade do tempo que sobrava na busca."""
    with _so_pelos_indices(con):
        return [l["chave"] for l in con.execute(f"SELECT {chave} AS chave FROM {tabela} WHERE textos_da_busca[1] OPERATOR({PG_TRGM}.%%>) %s", (chao,)).fetchall()]


def _texto_pronto(apelido: str, tabela: str, campo: str) -> str:
    """O campo sem acento e em minúscula, como a migração 0052 o guardou na linha."""
    return f"{apelido}.textos_da_busca[{CAMPOS[tabela].index(campo) + 1}]"


def _palavras_prontas(apelido: str, tabela: str, campo: str) -> str:
    """As palavras do campo, na forma do dicionário português, como a migração 0052 as guardou na linha."""
    return f"{apelido}.palavras_da_busca[{CAMPOS[tabela].index(campo) + 1}]"


def _contem(texto: str) -> str:
    """O texto tem o que a pessoa digitou (%(p)s). O %, o _ e a barra que ela digitou valem como letra."""
    return f"{texto} LIKE %(p)s ESCAPE '\\'"


def _campos(textos: list[str], palavras: list[str], objeto_parecido: str | None = None) -> tuple[str, str, str]:
    """As três condições dos campos de texto livre: a palavra como digitada (LIKE), a mesma em outra forma de singular ou plural, e a
    parecida com erro de digitação. `textos` são os campos já sem acento e em minúscula, e `palavras`, as palavras deles. Cada condição é um
    pedaço de SQL que usa os parâmetros %(p)s, %(q)s e %(chao)s. `objeto_parecido` é a condição que entra no lugar da semelhança do primeiro
    campo, quando ele é o objeto e quem se parece já foi achado pelo índice (_objetos_parecidos)."""
    exato = " OR ".join(_contem(t) for t in textos)
    forma = " OR ".join(f"{p} @@ to_tsquery('portuguese', normaliza_busca(%(q)s))" for p in palavras)
    parecidos = [f"{PG_TRGM}.word_similarity(%(chao)s, {t}) >= {SEMELHANCA_DO_TITULO}" for t in textos]
    erro = " OR ".join([objeto_parecido, *parecidos[1:]] if objeto_parecido else parecidos)
    return f"({exato})", f"(%(q)s::text IS NOT NULL AND ({forma}))", f"(%(erro)s AND ({erro}))"


NUMERO_DE_COMPRA = re.compile(r"(\d{1,9})(?:/(\d{4}))?")


def _numero_buscado(termo: str) -> tuple[int, int | None] | None:
    """(número, ano) quando o texto buscado tem cara de número de compra ou de contrato ("42/2026", "042", "0042/2026"), senão None."""
    achou = NUMERO_DE_COMPRA.fullmatch(termo.replace(" ", ""))
    return (int(achou.group(1)), int(achou.group(2)) if achou.group(2) else None) if achou else None


def _nivel(exato: str, forma: str, erro: str, outros: str = "FALSE") -> str:
    """O nível do acerto de uma linha: 0 exato (o texto ou o número como digitado), 1 forma (singular ou plural), 2 aproximado e nulo quando ela não bate."""
    return f"CASE WHEN {exato} OR {outros} THEN 0 WHEN {forma} THEN 1 WHEN {erro} THEN 2 END"


def buscar(con: db.Conexao, usuario_id: int, texto: Any, limite: int = LIMITE_POR_GRUPO,
           visao: Callable = acesso_do_piloto.visao_do_usuario, tipo: str | None = None, pagina: int = 1) -> dict:
    """`visao` só muda na prova desfeita (contato/isolamento_pelo_plano.py), que busca dentro da transação dela. A página que passa do fim vira a última."""
    termo = limpar(texto)
    if tipo is not None and tipo not in ROTULOS:
        raise TermoInvalido(f"tipo tem de ser um de {list(ROTULOS)}")
    if isinstance(pagina, bool) or not isinstance(pagina, int) or not 1 <= pagina <= PAGINA_MAXIMA or (tipo is None and pagina != 1):
        raise TermoInvalido("pagina tem de ser um inteiro a partir de 1, e so vale com o tipo")
    # do tipo que não vai para a tela basta uma linha, que traz o total dele
    corte = lambda qual: {"limite": limite if tipo in (None, qual) else 1, "depois": (pagina - 1) * limite if tipo == qual else 0}  # noqa: E731
    central, secretarias = _secretarias_visiveis(con, usuario_id, visao)
    por_id = {s["id"]: s for s in secretarias}
    ids = sorted(por_id)
    padrao = _padrao(termo)
    chao = _dobrar(termo)
    digitos = re.sub(r"\D", "", termo)
    tokens = _tokens(chao)
    com_erro = len(chao) >= TAMANHO_MINIMO_DO_ERRO and not re.search(r"\d", chao)
    # estas duas leem a tabela inteira, em sequência. Elas vêm antes da procura dos parecidos, que pediria as mesmas páginas ao disco uma a uma
    unidades = [l["unidade"] for l in con.execute("SELECT DISTINCT unidade FROM compra_publicada_do_orgao WHERE origem = 'contagem'").fetchall()]
    nomes = [l["secretaria"] for l in con.execute("SELECT DISTINCT secretaria FROM contrato_do_cliente WHERE absorvido_por_fonte IS NULL").fetchall()]
    vizinhas = _vizinhas(con, tokens)
    consultas = _consultas_de_texto(tokens, vizinhas)
    numero = _numero_buscado(termo)
    parametros: dict[str, Any] = {"numerico": numero is not None, "num": numero[0] if numero else None, "ano": numero[1] if numero else None,
                                  "rx_chave": (f"-0*{numero[0]}/" + (str(numero[1]) if numero[1] else "[0-9]{4}") + "$") if numero else None,
                                  "p": padrao, "ids": ids, "do_nome": _ids_pelo_nome(termo, secretarias),
                                  "chao": chao, "q": consultas["exato"], "erro": com_erro,
                                  "unidades": _nomes_da_secretaria(unidades, secretarias), "nomes": _nomes_da_secretaria(nomes, secretarias),
                                  "compras_parecidas": _objetos_parecidos(con, "chave_origem", COMPRA, chao) if com_erro else [],
                                  "contratos_parecidos": _objetos_parecidos(con, CHAVE_DO_CONTRATO, CONTRATO, chao) if com_erro else []}

    # --- plano anual
    livres = [("i", PLANO, "descricao"), ("i", PLANO, "categoria"), ("i", PLANO, "classe_nome"), ("s", SECRETARIA_DO_PLANO, "nome_lido")]
    exato, forma, erro = _campos([_texto_pronto(*c) for c in livres], [_palavras_prontas(*c) for c in livres])
    outros = f"({_contem(_texto_pronto('i', PLANO, 'id_pca'))} OR s.secretaria_id = ANY(%(do_nome)s::int[]))"
    visivel = "" if central else " AND s.secretaria_id = ANY(%(ids)s::int[])"
    plano = [dict(l) for l in con.execute(
        "SELECT *, count(*) OVER () AS total FROM ("
        f"SELECT i.id_pca, i.numero_item, i.descricao, i.valor_total, i.data_desejada, s.secretaria_id, s.nome_lido, {_nivel(exato, forma, erro, outros)} AS nivel "
        "FROM item_do_plano_anual i LEFT JOIN secretaria_do_item_do_plano s ON s.id_pca = i.id_pca AND s.numero_item = i.numero_item "
        f"WHERE i.retirado_em IS NULL{visivel} OFFSET 0) i WHERE nivel IS NOT NULL "
        "ORDER BY nivel, valor_total DESC NULLS LAST, id_pca, numero_item LIMIT %(limite)s OFFSET %(depois)s", {**parametros, **corte("plano")}).fetchall()]

    # --- compras publicadas
    livres = [("c", COMPRA, "objeto"), ("c", COMPRA, "unidade")]
    exato, forma, erro = _campos([_texto_pronto(*c) for c in livres], [_palavras_prontas(*c) for c in livres], "c.chave_origem = ANY(%(compras_parecidas)s::text[])")
    numero_so, numero_e_ano, processo, chave = (_contem(_texto_pronto("c", COMPRA, c)) for c in ("numero_da_compra", NUMERO_E_ANO, "processo", "chave_origem"))
    numero_da_compra = f"({numero_so} OR {numero_e_ano})"
    visivel_compra = "" if central else (
        " AND (c.unidade = ANY(%(unidades)s::text[]) OR c.chave_origem IN ("
        "SELECT l.chave_alvo FROM ligacao_do_plano_anual l JOIN secretaria_do_item_do_plano s "
        "ON s.id_pca = l.id_pca AND s.numero_item = l.numero_item "
        "WHERE l.tipo_alvo = 'compra' AND l.situacao = 'certa' AND s.secretaria_id = ANY(%(ids)s::int[])))")
    numero_exato = ("(%(numerico)s AND (CASE WHEN c.numero_da_compra ~ '^[0-9]{1,9}$' THEN c.numero_da_compra::bigint END = %(num)s "
                    "AND (%(ano)s::int IS NULL OR c.ano_da_compra = %(ano)s::int)))")
    campo = f"CASE WHEN {numero_da_compra} THEN 'número da compra' WHEN {processo} THEN 'processo' WHEN {chave} THEN 'chave da compra' END"
    compras = [dict(l) for l in con.execute(
        "SELECT *, count(*) OVER () AS total FROM ("
        f"SELECT {numero_exato} AS numero_exato, {campo} AS campo, c.chave_origem, c.objeto, c.numero_da_compra, c.ano_da_compra, c.processo, c.unidade, c.modalidade_nome, "
        f"c.valor_estimado, c.valor_final, c.situacao, c.publicada_em, c.link_do_portal, {_nivel(exato, forma, erro, f'{numero_da_compra} OR {processo} OR {chave}')} AS nivel "
        f"FROM compra_publicada_do_orgao c WHERE c.origem = 'contagem'{visivel_compra} OFFSET 0) c WHERE nivel IS NOT NULL "
        "ORDER BY numero_exato DESC, nivel, publicada_em DESC NULLS LAST, chave_origem LIMIT %(limite)s OFFSET %(depois)s", {**parametros, **corte("compra")}).fetchall()]

    # --- contratos (os da visão contrato_do_cliente_sem_duplicado)
    parametros["d"] = f"%{digitos}%"
    parametros["nomes_limpos"] = nomes_limpos(con)
    com_cpf = "%(nomes_limpos)s::jsonb ? k.fornecedor"     # o nome com CPF é comparado já limpo, e só ele é calculado na hora
    nome = f"CASE WHEN {com_cpf} THEN {_plano(NOME_LIMPO)} ELSE {_texto_pronto('k', CONTRATO, 'fornecedor')} END"
    palavras_do_nome = f"CASE WHEN {com_cpf} THEN palavras_para_a_busca({NOME_LIMPO}) ELSE {_palavras_prontas('k', CONTRATO, 'fornecedor')} END"
    exato, forma, erro = _campos([_texto_pronto("k", CONTRATO, "objeto"), nome, _texto_pronto("k", CONTRATO, "secretaria")],
                                 [_palavras_prontas("k", CONTRATO, "objeto"), palavras_do_nome, _palavras_prontas("k", CONTRATO, "secretaria")],
                                 f"{CHAVE_DO_CONTRATO} = ANY(%(contratos_parecidos)s::text[])")
    chave = _contem(_texto_pronto("k", CONTRATO, "chave_origem"))
    cnpj = "regexp_replace(COALESCE(k.fornecedor_cnpj, ''), '[^0-9]', '', 'g') LIKE %(d)s" if len(digitos) >= 4 else "FALSE"
    visivel = "" if central else " AND k.secretaria = ANY(%(nomes)s::text[])"
    numero_exato = "(%(numerico)s AND k.chave_origem ~ %(rx_chave)s)"
    contratos = [dict(l) for l in con.execute(
        "SELECT *, (SELECT string_agg(c.link, ' | ' ORDER BY c.fonte, c.chave_origem) FROM copia_do_contrato_do_cliente c "
        "WHERE c.contrato_fonte = k.fonte AND c.contrato_chave = k.chave_origem AND c.link IS NOT NULL) AS links FROM ("
        "SELECT *, count(*) OVER () AS total FROM ("
        f"SELECT {numero_exato} AS numero_exato, CASE WHEN {chave} THEN 'chave do contrato' WHEN {cnpj} THEN 'CNPJ do fornecedor' END AS campo, "
        "k.fonte, k.chave_origem, k.objeto, k.valor, k.fornecedor, k.fornecedor_cnpj, k.secretaria, k.assinada_em, "
        "COALESCE(k.fim_da_vigencia_corrigido, k.vigencia_fim) AS vigencia_fim, k.situacao, k.cancelada, k.rescindido, k.rescindido_em, k.aditivos, "
        f"{_nivel(exato, forma, erro, f'{chave} OR {cnpj}')} AS nivel "
        f"FROM contrato_do_cliente k WHERE k.absorvido_por_fonte IS NULL{visivel} OFFSET 0) k WHERE nivel IS NOT NULL "
        "ORDER BY numero_exato DESC, nivel, assinada_em DESC NULLS LAST, fonte, chave_origem LIMIT %(limite)s OFFSET %(depois)s) k "
        "ORDER BY numero_exato DESC, nivel, assinada_em DESC NULLS LAST, fonte, chave_origem", {**parametros, **corte("contrato")}).fetchall()]

    # --- documentos das compras (o texto que o leitor guardou), com a permissão da compra
    documentos: list[dict] = []
    trechos: dict[tuple[str, int], dict] = {}
    if consultas["exato"] is not None:
        parametros.update({"exato": consultas["exato"], "aproximado": consultas["aproximado"], **corte("documento")})
        with _so_pelos_indices(con):
            documentos = _documentos(con, parametros, visivel_compra)
            trechos = {} if tipo not in (None, "documento") else _trechos(con, documentos, [_padrao_do_trecho(con, tokens, vizinhas, d["nivel"]) for d in documentos])

    itens_plano = [{"tipo": "plano", "titulo": cpf_mal_lido_com_bolinhas(l["descricao"] or "(sem descrição)"), "secretaria": _nome_do_plano(l, por_id),
                    "valor": l["valor_total"], "numero": f"{l['id_pca']}, item {l['numero_item']}", "data": l["data_desejada"],
                    "acerto": ACERTOS[l["nivel"]], "link": None} for l in plano]
    itens_compra = [{"tipo": "compra", "titulo": sem_cpf(l["objeto"]) or "(sem objeto)",
                     "secretaria": _nome_no_cadastro(l["unidade"], secretarias),
                     "valor": l["valor_final"] if l["valor_final"] is not None else l["valor_estimado"],
                     "numero": _numero_da_compra(l), "modalidade": l["modalidade_nome"], "situacao": l["situacao"],
                     "data": l["publicada_em"], "acerto": _acerto(l, numero), "campo": _campo(l, numero),
                     "link": _so_http(l["link_do_portal"])} for l in compras]
    itens_contrato = [{"tipo": "contrato", "titulo": sem_cpf(l["objeto"]) or "(sem objeto)",
                       "secretaria": _nome_no_cadastro(l["secretaria"], secretarias),
                       "valor": l["valor"], "numero": l["chave_origem"], "fornecedor": nome_sem_cpf(l["fornecedor"]),
                       "fornecedor_cnpj": l["fornecedor_cnpj"], "situacao": l["situacao"], "data": l["assinada_em"],
                       "vigencia_fim": l["vigencia_fim"], **{c: l[c] for c in ("cancelada", "rescindido", "rescindido_em", "aditivos")}, "acerto": _acerto(l, numero), "campo": _campo(l, numero),
                       "link": _primeiro_link(l["links"])} for l in contratos]
    itens_documento = [{"tipo": "documento", "titulo": _titulo_do_documento(l["titulo"]) or l["tipo_nome"] or "(documento sem nome)",
                        "tipo_do_documento": l["tipo_nome"], "compra": sem_cpf(l["objeto"]) or "(sem objeto)",
                        "secretaria": _nome_no_cadastro(l["unidade"], secretarias),
                        "valor": l["valor_final"] if l["valor_final"] is not None else l["valor_estimado"],
                        "numero": _numero_da_compra(l), "modalidade": l["modalidade_nome"], "data": l["publicada_em"],
                        "trecho": trechos.get((l["chave_compra"], int(l["sequencial_documento"])), {}).get("trecho"),
                        "destaque": trechos.get((l["chave_compra"], int(l["sequencial_documento"])), {}).get("destaque"),
                        "numeros_em_duvida": trechos.get((l["chave_compra"], int(l["sequencial_documento"])), {}).get("numeros_em_duvida"),
                        "numeros_em_duvida_fora_do_trecho":
                            trechos.get((l["chave_compra"], int(l["sequencial_documento"])), {}).get("numeros_em_duvida_fora_do_trecho"),
                        "acerto": ACERTOS[l["nivel"]], "link": _so_http(l["link_do_portal"])} for l in documentos]
    grupos = [_grupo("plano", plano, itens_plano), _grupo("compra", compras, itens_compra),
              _grupo("contrato", contratos, itens_contrato), _grupo("documento", documentos, itens_documento)]
    if tipo is not None:
        do_tipo = next(g for g in grupos if g["tipo"] == tipo)
        if pagina > 1 and not do_tipo["itens"]:      # passou do fim: a primeira página diz quantas há
            total = next(g["total"] for g in buscar(con, usuario_id, texto, limite, visao, tipo)["grupos"] if g["tipo"] == tipo)
            return buscar(con, usuario_id, texto, limite, visao, tipo, max(1, -(-total // limite)))
        for g in grupos:
            g["itens"] = g["itens"] if g is do_tipo else []
    return {"termo": termo, "central": central, "tipo": tipo, "pagina": pagina, "por_pagina": limite, "grupos": grupos}


def _titulo_do_documento(titulo: str | None) -> str | None:
    """O título sem CPF, nem o começo de um no fim do título que o banco guardou cortado em 120 letras."""
    limpo = cpf_mal_lido_com_bolinhas(titulo or "")
    return ponta_do_corte(limpo) if len(limpo) == TAMANHO_DO_TITULO_GUARDADO else limpo


def _acerto(linha: dict, numero: tuple[int, int | None] | None) -> str:
    """Quando o texto buscado é um número, só o número exato é "exato", e o casamento por pedaço de chave, processo ou CNPJ é "parcial"."""
    if numero is not None:
        return "exato" if linha["numero_exato"] else "parcial"
    return ACERTOS[linha["nivel"]]


def _campo(linha: dict, numero: tuple[int, int | None] | None) -> str | None:
    """Em qual campo o número casou por pedaço (só para o resultado parcial de uma busca por número)."""
    return linha["campo"] if numero is not None and not linha["numero_exato"] else None


def _nome_do_plano(linha: dict, por_id: dict[int, dict]) -> str | None:
    if linha["secretaria_id"] is not None and linha["secretaria_id"] in por_id:
        return por_id[linha["secretaria_id"]]["nome"]
    return None


def _numero_da_compra(l: dict) -> str:
    numero = l["numero_da_compra"] or l["chave_origem"]
    return f"{numero}/{l['ano_da_compra']}" if l["numero_da_compra"] and l["ano_da_compra"] else str(numero)


def _so_http(url: Any) -> str | None:
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else None


def _primeiro_link(links: Any) -> str | None:
    for parte in str(links or "").split(" | "):
        if _so_http(parte.strip()):
            return parte.strip()
    return None
