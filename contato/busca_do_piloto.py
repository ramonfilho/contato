"""A busca geral do piloto de compras (item 12 do cartão do sistema 1), 18/12/2026.

Entrada: o número do usuário que está logado e o texto digitado (de 2 a 500 caracteres, como no pedido).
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
5- (27/12/2026) Quem decide a ordem dos títulos é a regra da palavra inteira (contato/palavra_inteira.py), a mesma do Novo pedido: a palavra inteira vem na
   frente, contando plural e acento, e a parecida por letras só aparece quando nada na página tem a inteira. Antes a conta era por pedaços de três letras, e "poste"
   trazia serviço postal. O texto dos documentos continua no índice do Postgres, em três níveis: 0 "exato", 1 "forma" (singular ou plural, pelo dicionário português) e
   2 "aproximado" (erro de digitação, pela lista palavra_dos_documentos, e só para a palavra que nenhum documento tem).
   As compras em andamento que a pessoa pode ver são o primeiro grupo.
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

from contato import acesso_do_piloto, compra_em_andamento, db, etapas_da_compra, nome_da_compra, palavra_inteira, palavra_pela_metade, plano_pdf
from contato.cpf_no_texto import NOME_LIMPO, cpf_mal_lido_com_bolinhas, nome_sem_cpf, nomes_limpos, sem_cpf
from contato.numeros_em_duvida import com_trecho
from contato.porta_do_cpf import ponta_do_corte

LIMITE_POR_GRUPO = 10           # quantos itens tem uma página
PAGINA_MAXIMA = 100_000
TAMANHO_MINIMO = 2
TAMANHO_MAXIMO = 500            # o do pedido: o mesmo texto dá as mesmas compras parecidas nos dois lugares (27/12/2026)
MAXIMO_DE_PALAVRAS = 8          # quantas palavras digitadas um documento precisa ter, todas elas
NUMERO_E_ANO = "numero_da_compra || '/' || ano_da_compra::text"
PLANO, SECRETARIA_DO_PLANO, COMPRA, CONTRATO = "item_do_plano_anual", "secretaria_do_item_do_plano", "compra_publicada_do_orgao", "contrato_do_cliente"
# O que cada tabela guarda pronto para a busca (migração 0052), nesta ordem: em textos_da_busca, o campo sem acento e em minúscula, e em palavras_da_busca, as
# palavras dos primeiros, que são os de texto livre.
CAMPOS = {PLANO: ("descricao", "categoria", "classe_nome", "id_pca"), SECRETARIA_DO_PLANO: ("nome_lido",),
          COMPRA: ("objeto", "unidade", "numero_da_compra", NUMERO_E_ANO, "processo", "chave_origem"),
          CONTRATO: ("objeto", "fornecedor", "secretaria", "chave_origem")}
ROTULOS = {"andamento": "Compras em andamento", "plano": "Plano anual", "compra": "Compras publicadas", "contrato": "Contratos", "documento": "Documentos das compras"}
ACERTOS = ("exato", "forma", "aproximado")   # e "parcial", só na busca por número: casou num pedaço da chave, do processo ou do CNPJ
SEMELHANCA_DA_PALAVRA = 0.5     # similarity mínima entre a palavra digitada e uma palavra dos documentos
TAMANHO_MINIMO_DO_ERRO = 5      # palavra com menos letras que isto não ganha tolerância a erro, porque casaria com tudo
VIZINHAS_POR_PALAVRA = 5        # quantas palavras parecidas, no máximo, entram na busca de cada palavra digitada
POUCOS_DOCUMENTOS = 60          # até aqui a nota pode sair da lista inteira de palavras de cada documento, uns 63 KB cada uma
TRECHO_ANTES = 110
TRECHO_TOTAL = 280
TAMANHO_DO_TITULO_GUARDADO = 120   # MAXIMO_DO_TITULO de contato/documentos_da_compra.py
FOLGA_DO_CPF = 120   # caracteres lidos a mais de cada lado do trecho: a palavra CPF e o começo do número podem ter ficado antes do corte
PG_TRGM = "public"                # o esquema onde a migração 0013 instala a extensão pg_trgm
_COM_ACENTO = "ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüç"
_SEM_ACENTO = "aaaaaeeeeiiiiooooouuuuc" * 2
CHAVE_DO_CONTRATO = "k.fonte || ' ' || k.chave_origem"
CHAVE_DO_PLANO = "i.id_pca || ' ' || i.numero_item"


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
    """As secretarias cujo nome ou apelido tem o texto buscado, para achar o plano pela secretaria sem juntar com a tabela dela. O texto vale do começo de uma palavra:
    quem procurava "maca" recebia o plano da Comunicação, porque "comunicacao" e "informacao" têm as letras no meio."""
    alvo = plano_pdf.normalizar(termo)
    return [s["id"] for s in secretarias if alvo and any(f" {alvo}" in f" {plano_pdf.normalizar(n)}" for n in [s["nome"], *s["apelidos"]])]


def _tokens(chao: str) -> list[str]:
    """As palavras do termo já sem acento e em minúscula (letras e números), no máximo oito. De um texto maior ficam as oito primeiras que dizem o que se procura: o começo de um pedido
    ("contratação de empresa especializada para a prestação de") está em quase todo documento, e procurar por ele achava mais da metade deles."""
    todas = re.findall(r"[a-z0-9]+", chao)
    return todas if len(todas) <= MAXIMO_DE_PALAVRAS else palavra_inteira.que_contam(chao)[:MAXIMO_DE_PALAVRAS]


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
    """Para cada palavra digitada que nenhum documento tem (no singular nem no plural), as palavras dos documentos que se
    parecem com ela (erro de digitação). Palavra curta, com número, ou que já aparece nos documentos, não entra."""
    achadas: dict[str, list[str]] = {}
    with _so_pelos_indices(con):
        em_nenhum = [p for p in dict.fromkeys(tokens) if len(p) >= TAMANHO_MINIMO_DO_ERRO and p.isalpha() and not con.execute(
            "SELECT EXISTS (SELECT 1 FROM texto_do_documento_da_compra WHERE palavras @@ to_tsquery('simple', %s)) AS tem", (_inteiras([p]),)).fetchone()["tem"]]
    for palavra in em_nenhum:
        linhas = con.execute(
            f"SELECT palavra FROM palavra_dos_documentos WHERE length(palavra) BETWEEN %(a)s AND %(b)s "
            f"AND {PG_TRGM}.similarity(palavra, %(p)s) >= %(minimo)s ORDER BY {PG_TRGM}.similarity(palavra, %(p)s) DESC, palavra LIMIT %(n)s",
            {"a": len(palavra) - 2, "b": len(palavra) + 2, "p": palavra, "minimo": SEMELHANCA_DA_PALAVRA, "n": VIZINHAS_POR_PALAVRA}).fetchall()
        if linhas:
            achadas[palavra] = [l["palavra"] for l in linhas]
    return achadas


def _inteiras(tokens: list[str], vizinhas: dict[str, list[str]] | None = None) -> str:
    """A consulta (to_tsquery) de cada palavra no singular ou no plural, e das parecidas com ela, no índice das palavras como foram escritas. "poste" acha "postes", e não "posto".
    Só com palavra pequena ("de a") ela fica vazia, e não acha nada."""
    contam = [t for t in tokens if t not in palavra_inteira.PEQUENAS]
    return " & ".join("(" + " | ".join(dict.fromkeys(f for p in (t, *(vizinhas or {}).get(t, ())) for f in palavra_inteira.formas_escritas(p))) + ")" for t in contam)


def _consultas_de_texto(tokens: list[str], vizinhas: dict[str, list[str]]) -> dict[str, str | None]:
    """As consultas do Postgres (to_tsquery) que o texto dos documentos usa: `exato` (as palavras digitadas), `formas` (elas no singular ou no plural), `aproximado`
    (cada palavra, ou as parecidas com ela) e `radicais`, que só dá a nota. Sem palavra nenhuma, todas são None."""
    if not tokens:
        return {"exato": None, "formas": None, "aproximado": None, "radicais": None}
    return {"exato": " & ".join(tokens), "formas": _inteiras(tokens), "aproximado": _inteiras(tokens, vizinhas),
            "radicais": " & ".join(f"({' | '.join([t, *vizinhas[t]])})" if t in vizinhas else t for t in tokens)}


def _padrao_do_trecho(tokens: list[str], vizinhas: dict[str, list[str]], nivel: int) -> str | None:
    """A expressão regular que acha, no texto sem acento, a palavra a mostrar no trecho: no nível exato a digitada, no de forma também o singular e o plural dela, e no
    aproximado também as parecidas."""
    if not tokens:
        return None
    uteis = [t for t in tokens if len(t) >= 3 and t not in palavra_inteira.PEQUENAS] or tokens
    partes = dict.fromkeys(f for t in uteis for p in (t, *(vizinhas.get(t, ()) if nivel == 2 else ())) for f in (palavra_inteira.formas_escritas(p) if nivel else (p,)))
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
    palavras sai do índice das palavras escritas, e a nota, só dos baldes do radical delas (migração 0052), porque ler a lista inteira de palavras de cada documento custa
    caro no disco. A lista inteira só é lida quando falta o balde, ou quando o radical também é o de outra palavra ("posto", para "poste") e os documentos são até POUCOS_DOCUMENTOS."""
    achar, inteiras = "to_tsquery('portuguese', normaliza_busca(%(radicais)s))", "to_tsquery('simple', %(aproximado)s)"
    tem_as_palavras = "SELECT chave_compra, sequencial_documento FROM texto_do_documento_da_compra WHERE"
    pedidas = con.execute("SELECT array_agg(DISTINCT p[1]) AS palavras, array_agg(DISTINCT balde_da_palavra(p[1])) AS baldes "
                          f"FROM regexp_matches({achar}::text, '''([^'']+)''', 'g') AS p", parametros).fetchone()
    return [dict(l) for l in con.execute(
        f"WITH com_as_palavras AS MATERIALIZED ({tem_as_palavras} palavras @@ {inteiras}), "
        "com_as_palavras_n AS MATERIALIZED (SELECT count(*) AS n FROM com_as_palavras), "
        f"exatos AS MATERIALIZED ({tem_as_palavras} palavras @@ to_tsquery('simple', %(exato)s)), "
        f"formas AS MATERIALIZED ({tem_as_palavras} palavras @@ to_tsquery('simple', %(formas)s)), "
        "achados AS MATERIALIZED (SELECT a.chave_compra, a.sequencial_documento, "
        f"(ts_rank(string_agg(p.com_lugares, ' ')::tsvector, {achar}) / (ln((min(b.posicoes) + 1)::float8) / ln(2::float8)))::real AS peso "
        "FROM com_as_palavras a LEFT JOIN palavras_do_documento_por_balde b ON b.balde = ANY(%(baldes)s::smallint[]) "
        "AND b.chave_compra = a.chave_compra AND b.sequencial_documento = a.sequencial_documento "
        "LEFT JOIN LATERAL (SELECT u.lexeme || ':' || array_to_string(u.positions, ',') AS com_lugares FROM unnest(b.palavras) u "
        "WHERE u.lexeme = ANY(%(palavras)s::text[])) p ON TRUE GROUP BY a.chave_compra, a.sequencial_documento) "
        "SELECT a.chave_compra, a.sequencial_documento, d.titulo, d.tipo_nome, c.objeto, c.numero_da_compra, c.ano_da_compra, c.unidade, "
        "c.chave_origem, c.modalidade_nome, c.valor_estimado, c.valor_final, c.publicada_em, c.link_do_portal, "
        "CASE WHEN e.chave_compra IS NOT NULL THEN 0 WHEN f.chave_compra IS NOT NULL THEN 1 ELSE 2 END AS nivel, "
        f"COALESCE(CASE WHEN (SELECT n FROM com_as_palavras_n) NOT BETWEEN 1 AND LEAST({POUCOS_DOCUMENTOS}, (SELECT count(*) - 1 FROM texto_do_documento_da_compra WHERE busca @@ {achar})) THEN a.peso END, (SELECT ts_rank(t.palavras, {inteiras}, 1) "
        "FROM texto_do_documento_da_compra t WHERE t.chave_compra = a.chave_compra AND t.sequencial_documento = a.sequencial_documento)) AS peso, count(*) OVER () AS total "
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
        regras.append(("\\m" + _com_acentos(padrao) + "\\M") if padrao else "^")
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
        achou = re.search(r"\b" + padrao + r"\b", _dobrar(limpo)) if padrao else None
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


def _texto_pronto(apelido: str, tabela: str, campo: str) -> str:
    """O campo sem acento e em minúscula, como a migração 0052 o guardou na linha."""
    return f"{apelido}.textos_da_busca[{CAMPOS[tabela].index(campo) + 1}]"


def _contem(texto: str) -> str:
    """O texto tem o que a pessoa digitou (%(p)s). O %, o _ e a barra que ela digitou valem como letra."""
    return f"{texto} LIKE %(p)s ESCAPE '\\'"


NUMERO_DE_COMPRA = re.compile(r"(\d{1,9})(?:/(\d{4}))?")


def _numero_buscado(termo: str) -> tuple[int, int | None] | None:
    """(número, ano) quando o texto buscado tem cara de número de compra ou de contrato ("42/2026", "042", "0042/2026"), senão None."""
    achou = NUMERO_DE_COMPRA.fullmatch(termo.replace(" ", ""))
    return (int(achou.group(1)), int(achou.group(2)) if achou.group(2) else None) if achou else None


def _escolhidas(con: db.Conexao, termo: str, em_andamento: list[dict], consultas: dict[str, tuple[str, dict]], nos_documentos: bool,
                metade: palavra_pela_metade.Metade | None = None) -> dict[str, dict[str, int]]:
    """O que a página mostra de cada tipo, na ordem: {tipo: {chave: nível}}, com 0 para o texto como digitado, 1 para a mesma palavra em outra forma e 2 para a parecida.
    A regra olha todos os títulos juntos, porque a parecida de um tipo não pode aparecer quando outro tipo tem a palavra inteira."""
    linhas = [*em_andamento, *({"tipo": tipo, **l} for tipo, (sql, valores) in consultas.items() for l in con.execute(sql, valores).fetchall())]
    if metade is not None:                       # a ordem é a de quem completa a palavra, igual em todos os tipos (contato/palavra_pela_metade.py)
        pela_metade: dict[str, dict[str, int]] = {tipo: {} for tipo in ("andamento", *consultas)}
        for l in metade.em_ordem(linhas, lambda l: l["texto"]):
            pela_metade[l["tipo"]][l["chave"]] = 1
        return pela_metade
    digitado = _dobrar(termo)
    como_digitado = re.compile(rf"(?<![a-z0-9]){re.escape(digitado)}(?![a-z0-9])")
    procuradas = palavra_inteira.que_contam(termo)
    um_codigo = palavra_inteira.codigo(termo)
    if um_codigo is not None:                    # um pedaço do código ("TESTE", "2026") está em outra compra, e quem digitou o código inteiro quer só a dele
        valem = [l for l in linhas if um_codigo.search(_dobrar(l["texto"] or ""))]
    elif any(p.isalpha() for p in procuradas):
        valem = palavra_inteira.em_ordem(termo, linhas, lambda l: l["texto"], achadas=procuradas if nos_documentos else ())
    else:                                        # um número só vale escrito igual. O número da compra e a chave têm a conta deles em buscar
        valem = [l for l in linhas if como_digitado.search(_dobrar(l["texto"] or ""))]
    saida: dict[str, dict[str, int]] = {tipo: {} for tipo in ("andamento", *consultas)}
    com_quantas = list(zip(valem, palavra_inteira.quantas_inteiras(procuradas, (l["texto"] for l in valem))))
    if nos_documentos or any(n == len(procuradas) for _, n in com_quantas):      # com uma linha ou um documento que tem todas as palavras, a que só tem parte sai, seja qual for o tipo
        com_quantas = [(l, n) for l, n in com_quantas if n == len(procuradas)]
    for l, n in com_quantas:
        saida[l["tipo"]][l["chave"]] = 2 if not n else 0 if como_digitado.search(_dobrar(l["texto"])) else 1
    return saida


def _em_andamento(con: db.Conexao, usuario_id: int, visao: Callable) -> list[dict]:
    """As compras em andamento que a pessoa pode ver, com o texto onde a busca procura: o nome, o número do pedido e o que foi escrito em cada item."""
    with visao(con, usuario_id) as v:
        processos = [dict(l) for l in v.execute(
            f"SELECT {acesso_do_piloto.COLUNAS_DO_PROCESSO} FROM {acesso_do_piloto.TABELAS_DO_PROCESSO} ORDER BY p.criado_em DESC, p.id DESC LIMIT %s",
            (compra_em_andamento.LIMITE_DA_LISTA,)).fetchall()]
        nome_da_compra.nas_linhas(v, processos)
        itens = {l["processo_id"]: l["textos"] for l in v.execute(
            "SELECT processo_id, string_agg(texto || ' | ' || COALESCE(descricao, ''), ' | ' ORDER BY id) AS textos FROM item_do_pedido WHERE processo_id = ANY(%s) GROUP BY 1",
            ([p["id"] for p in processos],)).fetchall()}
    return [{"tipo": "andamento", "chave": str(p["id"]), "texto": f"{p['titulo']} | {p['referencia']} | {itens.get(p['id'], '')}", "processo": p} for p in processos]


def _grupo_em_andamento(con: db.Conexao, usuario_id: int, visao: Callable, linhas: list[dict], niveis: dict[str, int], limite: int, depois: int) -> dict:
    """O grupo das compras em andamento, com a etapa em que cada uma está."""
    por_chave = {l["chave"]: l["processo"] for l in linhas}
    da_pagina = [por_chave[c] for c in list(niveis)[depois:depois + limite]]
    with visao(con, usuario_id) as v:
        etapas = {i: etapas_da_compra.situar(c) for i, c in compra_em_andamento._das_compras(v, [p["id"] for p in da_pagina]).items()} if da_pagina else {}
    itens = [{"tipo": "andamento", "titulo": sem_cpf(p["titulo"]), "secretaria": p["secretaria"], "valor": None, "numero": p["referencia"], "processo": p["id"], "data": p["criado_em"],
              "situacao": f"Etapa {etapas[p['id']]['numero']} de {len(etapas_da_compra.ETAPAS)}: {etapas[p['id']]['nome']}", "acerto": ACERTOS[niveis[str(p["id"])]], "link": None} for p in da_pagina]
    return {"tipo": "andamento", "rotulo": ROTULOS["andamento"], "total": len(niveis), "itens": itens}


def _nivel(outros: str) -> str:
    """0 quando o número, a chave ou a secretaria batem, 1 quando a regra da palavra inteira escolheu a linha, e nulo quando ela não entra."""
    return f"CASE WHEN {outros} THEN 0 WHEN o.lugar IS NOT NULL THEN 1 END"


def _escolhidas_em(qual: str, chave: str) -> str:
    """A lista das escolhidas, com o lugar de cada uma, ligada à tabela pela chave."""
    return f"LEFT JOIN unnest(%(escolhidas_{qual})s::text[]) WITH ORDINALITY AS o(chave, lugar) ON o.chave = {chave}"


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
    metade = palavra_pela_metade.ler(con, termo)
    tokens = _tokens(chao)
    if metade is not None:                       # a palavra que a completa, ou a digitada quando os documentos provam que ela é inteira
        with _so_pelos_indices(con):
            tokens = [_dobrar(palavra_pela_metade.nos_documentos(con, metade))]
    unidades = [l["unidade"] for l in con.execute("SELECT DISTINCT unidade FROM compra_publicada_do_orgao WHERE origem = 'contagem'").fetchall()]
    nomes = [l["secretaria"] for l in con.execute("SELECT DISTINCT secretaria FROM contrato_do_cliente WHERE absorvido_por_fonte IS NULL").fetchall()]
    vizinhas = _vizinhas(con, tokens)
    consultas = _consultas_de_texto(tokens, vizinhas)
    numero = _numero_buscado(termo)
    parametros: dict[str, Any] = {"numerico": numero is not None, "num": numero[0] if numero else None, "ano": numero[1] if numero else None,
                                  "rx_chave": (f"-0*{numero[0]}/" + (str(numero[1]) if numero[1] else "[0-9]{4}") + "$") if numero else None,
                                  "p": padrao, "ids": ids, "do_nome": _ids_pelo_nome(termo, secretarias),
                                  "unidades": _nomes_da_secretaria(unidades, secretarias), "nomes": _nomes_da_secretaria(nomes, secretarias),
                                  "nomes_limpos": nomes_limpos(con), "chao": chao}
    visivel_plano = "" if central else " AND s.secretaria_id = ANY(%(ids)s::int[])"
    visivel_compra = "" if central else (
        " AND (c.unidade = ANY(%(unidades)s::text[]) OR c.chave_origem IN ("
        "SELECT l.chave_alvo FROM ligacao_do_plano_anual l JOIN secretaria_do_item_do_plano s "
        "ON s.id_pca = l.id_pca AND s.numero_item = l.numero_item "
        "WHERE l.tipo_alvo = 'compra' AND l.situacao = 'certa' AND s.secretaria_id = ANY(%(ids)s::int[])))")
    visivel_contrato = "" if central else " AND k.secretaria = ANY(%(nomes)s::text[])"

    # --- documentos das compras (o texto que o leitor guardou), com a permissão da compra
    documentos: list[dict] = []
    trechos: dict[tuple[str, int], dict] = {}
    if consultas["exato"] is not None:
        parametros.update({**consultas, **corte("documento")})
        with _so_pelos_indices(con):
            documentos = _documentos(con, parametros, visivel_compra)
            trechos = {} if tipo not in (None, "documento") else _trechos(con, documentos, [_padrao_do_trecho(tokens, vizinhas, d["nivel"]) for d in documentos])

    # --- o que a regra da palavra inteira escolhe, dos títulos que a pessoa pode ver
    em_andamento = _em_andamento(con, usuario_id, visao)
    escolhidas = _escolhidas(con, termo, em_andamento, {
        "plano": (f"SELECT {CHAVE_DO_PLANO} AS chave, concat_ws(' | ', i.descricao, i.categoria, i.classe_nome, s.nome_lido) AS texto FROM item_do_plano_anual i "
                  f"LEFT JOIN secretaria_do_item_do_plano s ON s.id_pca = i.id_pca AND s.numero_item = i.numero_item WHERE i.retirado_em IS NULL{visivel_plano} "
                  "ORDER BY i.valor_total DESC NULLS LAST, i.id_pca, i.numero_item", parametros),
        "compra": ("SELECT c.chave_origem AS chave, concat_ws(' | ', c.objeto, c.unidade) AS texto FROM compra_publicada_do_orgao c "
                   f"WHERE c.origem = 'contagem'{visivel_compra} ORDER BY c.publicada_em DESC NULLS LAST, c.chave_origem", parametros),
        "contrato": (f"SELECT {CHAVE_DO_CONTRATO} AS chave, concat_ws(' | ', k.objeto, CASE WHEN %(nomes_limpos)s::jsonb ? k.fornecedor THEN {NOME_LIMPO} ELSE k.fornecedor END, k.secretaria) AS texto "
                     f"FROM contrato_do_cliente k WHERE k.absorvido_por_fonte IS NULL{visivel_contrato} ORDER BY k.assinada_em DESC NULLS LAST, k.fonte, k.chave_origem", parametros)},
        any(d["nivel"] < 2 for d in documentos), metade)
    parametros.update({f"escolhidas_{qual}": list(escolhidas[qual]) for qual in ("plano", "compra", "contrato")})
    if any(nivel < 2 for niveis in escolhidas.values() for nivel in niveis.values()):
        documentos = [d for d in documentos if d["nivel"] < 2]      # a parecida não aparece quando um título tem a palavra inteira

    # --- plano anual
    outros = f"({_contem(_texto_pronto('i', PLANO, 'id_pca'))} OR s.secretaria_id = ANY(%(do_nome)s::int[]))"
    plano = [dict(l) for l in con.execute(
        "SELECT *, count(*) OVER () AS total FROM ("
        f"SELECT i.id_pca, i.numero_item, i.descricao, i.valor_total, i.data_desejada, s.secretaria_id, s.nome_lido, o.lugar, {_nivel(outros)} AS nivel "
        "FROM item_do_plano_anual i LEFT JOIN secretaria_do_item_do_plano s ON s.id_pca = i.id_pca AND s.numero_item = i.numero_item "
        f"{_escolhidas_em('plano', CHAVE_DO_PLANO)} WHERE i.retirado_em IS NULL{visivel_plano} OFFSET 0) i WHERE nivel IS NOT NULL "
        "ORDER BY nivel, lugar, valor_total DESC NULLS LAST, id_pca, numero_item LIMIT %(limite)s OFFSET %(depois)s", {**parametros, **corte("plano")}).fetchall()]

    # --- compras publicadas
    numero_so, numero_e_ano, processo, chave = (_contem(_texto_pronto("c", COMPRA, c)) for c in ("numero_da_compra", NUMERO_E_ANO, "processo", "chave_origem"))
    numero_da_compra = f"({numero_so} OR {numero_e_ano})"
    numero_exato = ("(%(numerico)s AND (CASE WHEN c.numero_da_compra ~ '^[0-9]{1,9}$' THEN c.numero_da_compra::bigint END = %(num)s "
                    "AND (%(ano)s::int IS NULL OR c.ano_da_compra = %(ano)s::int)))")
    campo = f"CASE WHEN {numero_da_compra} THEN 'número da compra' WHEN {processo} THEN 'processo' WHEN {chave} THEN 'chave da compra' END"
    compras = [dict(l) for l in con.execute(
        "SELECT *, count(*) OVER () AS total FROM ("
        f"SELECT {numero_exato} AS numero_exato, {campo} AS campo, c.chave_origem, c.objeto, c.numero_da_compra, c.ano_da_compra, c.processo, c.unidade, c.modalidade_nome, "
        f"c.valor_estimado, c.valor_final, c.situacao, c.publicada_em, c.link_do_portal, o.lugar, {_nivel(f'{numero_da_compra} OR {processo} OR {chave}')} AS nivel "
        f"FROM compra_publicada_do_orgao c {_escolhidas_em('compra', 'c.chave_origem')} WHERE c.origem = 'contagem'{visivel_compra} OFFSET 0) c WHERE nivel IS NOT NULL "
        "ORDER BY numero_exato DESC, nivel, lugar, publicada_em DESC NULLS LAST, chave_origem LIMIT %(limite)s OFFSET %(depois)s", {**parametros, **corte("compra")}).fetchall()]

    # --- contratos (os da visão contrato_do_cliente_sem_duplicado)
    parametros["d"] = f"%{digitos}%"
    chave = _contem(_texto_pronto("k", CONTRATO, "chave_origem"))
    cnpj = "regexp_replace(COALESCE(k.fornecedor_cnpj, ''), '[^0-9]', '', 'g') LIKE %(d)s" if len(digitos) >= 4 else "FALSE"
    numero_exato = "(%(numerico)s AND k.chave_origem ~ %(rx_chave)s)"
    contratos = [dict(l) for l in con.execute(
        "SELECT *, (SELECT string_agg(c.link, ' | ' ORDER BY c.fonte, c.chave_origem) FROM copia_do_contrato_do_cliente c "
        "WHERE c.contrato_fonte = k.fonte AND c.contrato_chave = k.chave_origem AND c.link IS NOT NULL) AS links FROM ("
        "SELECT *, count(*) OVER () AS total FROM ("
        f"SELECT {numero_exato} AS numero_exato, CASE WHEN {chave} THEN 'chave do contrato' WHEN {cnpj} THEN 'CNPJ do fornecedor' END AS campo, "
        "k.fonte, k.chave_origem, k.objeto, k.valor, k.fornecedor, k.fornecedor_cnpj, k.secretaria, k.assinada_em, "
        "COALESCE(k.fim_da_vigencia_corrigido, k.vigencia_fim) AS vigencia_fim, k.situacao, k.cancelada, k.rescindido, k.rescindido_em, k.aditivos, "
        f"o.lugar, {_nivel(f'{chave} OR {cnpj}')} AS nivel "
        f"FROM contrato_do_cliente k {_escolhidas_em('contrato', CHAVE_DO_CONTRATO)} WHERE k.absorvido_por_fonte IS NULL{visivel_contrato} OFFSET 0) k WHERE nivel IS NOT NULL "
        "ORDER BY numero_exato DESC, nivel, lugar, assinada_em DESC NULLS LAST, fonte, chave_origem LIMIT %(limite)s OFFSET %(depois)s) k "
        "ORDER BY numero_exato DESC, nivel, lugar, assinada_em DESC NULLS LAST, fonte, chave_origem", {**parametros, **corte("contrato")}).fetchall()]

    for tipo_, linhas_, chave_ in (("plano", plano, lambda l: f"{l['id_pca']} {l['numero_item']}"), ("compra", compras, lambda l: l["chave_origem"]),
                                   ("contrato", contratos, lambda l: f"{l['fonte']} {l['chave_origem']}")):
        for l in linhas_:
            l["nivel"] = min(escolhidas[tipo_].get(chave_(l), 0), 2) if l["nivel"] else 0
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
    de = corte("andamento")
    grupos = [_grupo_em_andamento(con, usuario_id, visao, em_andamento, escolhidas["andamento"], de["limite"], de["depois"]), _grupo("plano", plano, itens_plano), _grupo("compra", compras, itens_compra),
              _grupo("contrato", contratos, itens_contrato), _grupo("documento", documentos, itens_documento)]
    if tipo is not None:
        do_tipo = next(g for g in grupos if g["tipo"] == tipo)
        if pagina > 1 and not do_tipo["itens"]:      # passou do fim: a primeira página diz quantas há
            primeira = buscar(con, usuario_id, texto, limite, visao, tipo)
            total = next(g["total"] for g in [primeira["em_andamento"], *primeira["grupos"]] if g["tipo"] == tipo)
            return buscar(con, usuario_id, texto, limite, visao, tipo, max(1, -(-total // limite)))
        for g in grupos:
            g["itens"] = g["itens"] if g is do_tipo else []
    return {"termo": termo, "central": central, "tipo": tipo, "pagina": pagina, "por_pagina": limite, "em_andamento": grupos[0], "grupos": grupos[1:]}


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
