"""As compras de Contagem que têm um dos nomes da coisa pedida, no título ou nos itens (27/12/2026).

Para que serve: a coisa às vezes tem outro nome na compra (soro fisiológico e cloreto de sódio, asfalto e pavimentação), e o sentido sozinho punha os Correios na frente de quem
digitava poste. A compra entra na lista quando tem um dos nomes, e o sentido só ordena quem entrou.
O que consome: o texto do pedido, os nomes que o modelo já diz para a busca em outros órgãos (contato/juiz_da_base_de_leitura.py, nomes_da_coisa, guardados em
resposta_guardada_do_modelo), o objeto das compras e o texto dos documentos delas. Quem usa: contato/base_de_leitura.py (candidatas_de_contagem). Como se prova:
tests/test_nomes_da_coisa.py.

Medida de 27/12/2026, pelo código da página e com o rótulo do Sonnet: 53 das 63 compras mostradas servem em 40 textos, e 51 de 63 em outros 46.
"""
from __future__ import annotations

import functools
import json
import os
import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from contato import db, palavra_inteira

# Por que a compra está na lista, do que diz mais para o que diz menos: o título tem o nome inteiro, os itens dela têm o nome, as palavras do nome estão juntas num pedaço de documento que tem
# quantidade, ou o título tem duas palavras ou mais do nome.
PALAVRA, ITENS, TRECHO, PARTE = "palavra", "itens", "trecho", "parte"
ORDEM = (PALAVRA, ITENS, TRECHO, PARTE)
PERTO = "perto"     # a compra que não tem o nome: está na lista por ser uma das mais perto do pedido, pelo sentido e pelas palavras
NOMES_NO_MAXIMO, TAMANHO_DO_NOME = 6, 120
PRONTOS = Path(__file__).parent / "dados" / "nomes_da_coisa.jsonl"     # os nomes das palavras que Contagem já comprou, perguntados antes por scripts/nomes_prontos.py
SEM_A_COISA = frozenset(["prestação", "prestacao"])       # além das de palavra_inteira.DA_COMPRA: dizem que é uma contratação, e não o quê
PALAVRAS_DA_PARTE = 2
# O item: o nome começa uma descrição e, logo depois, vêm a unidade e a quantidade. No documento em que ele só é citado no meio de outro item ("pneus maciços" na cadeira de rodas), a
# maioria das vezes não é item, e a compra não entra.
VEZES_COMO_ITEM, PARTE_COMO_ITEM = 1, 0.6            # eram 3 vezes até 28/12/2026: a compra que só tem a coisa num item o escreve uma vez. Quem barra a errada é a IA, que lê o item
# O pedaço de item (31/12/2026): o documento escreve a coisa em outra ordem ou com palavras no meio, e a regra do item não a vê. Basta as palavras do nome caberem em LETRAS_DO_TRECHO, com unidade e
# quantidade por perto. De 21 buscas curtas sem compra nenhuma que servisse, 10 tinham uma na base, e assim entram na lista 6 delas. Quem barra a errada é a relação, que lê o pedaço.
LETRAS_DO_TRECHO, TRECHOS_NO_MAXIMO = 150, 6
# o item diz a coisa, e não a forma do contrato: quem pede "locação de tendas" é servido pelo item "TENDA 4 X 4 M"
DA_FORMA = frozenset(["aluguel", "compra", "conserto", "contratacao", "fornecimento", "instalacao", "locacao", "manutencao", "recarga", "reforma", "reparo"])
# O documento sem acento e em minúscula, um byte por letra, com cada letra no mesmo lugar do original. A letra que não é daqui vira "_", que ainda é parte de palavra, ou "?", que não é.
_DOBRA = bytes(ord(d) if (d := palavra_inteira.sem_acento(chr(n))) < "\x80" else ord("_") if chr(n).isalnum() else n for n in range(256))
DOCUMENTOS_LIDOS, LIDOS_PELO_TRECHO = 12, 18    # os que mais repetem o nome, e quantos quando vale o pedaço de item: com 12, a compra que só tem a coisa num item ficava depois deles. Ler todos os que têm a palavra "mesa" seriam 414
BASTAM_PELO_TITULO = 6                   # com estas já achadas pelo título, os documentos não são lidos
_UNIDADE = (r"(?:unidades?|unid|und|un|caixas?|cx|pacotes?|pct|frascos?|fr|quilos?|kg|litros?|lt|l|metros?|m2|m²|m3|m³|m|pares|par|peças?|pç|resmas?|rolos?|gal(?:ão|ões)|serviços?|sv|"
            r"m[eê]s|meses|diárias?|kits?|jogos?|conjuntos?|cj|tubos?|ampolas?|bolsas?|comprimidos?|exames?|toneladas?|ton|t|km|horas?|h|mensal|latas?|sacos?|fardos?|embalagens?|"
            r"bombonas?|cilindros?)")
_QUANTIDADE = r"\d{1,3}(?:[.,]\d{3})*(?:,\d+)?"
_COM_QUANTIDADE = re.compile(rf"\b{_UNIDADE}\b\.?\s*[|:-]?\s*{_QUANTIDADE}\b|\b{_QUANTIDADE}\s*[|:-]?\s*{_UNIDADE}\b", re.IGNORECASE)
# O que a empresa contratada tem de dar aos empregados dela não é o que a prefeitura compra: "os seus funcionários usarão crachá, 2 unidades por pessoa". No texto dobrado (_DOBRA).
_GENTE = rb"\b(?:empregad\w+|funcionari\w+|colaborador\w*|trabalhador\w*|profissiona\w+|prestador\w*|operari\w+|equipes?)\b"
_DOS_EMPREGADOS_DELA = re.compile(rb"\b(?:contratada|empresa|licitante|fornecedora)\b[^;]{0,160}\b(?:seus|sua)\b[^;]{0,60}" + _GENTE
                                  + rb"|" + _GENTE + rb"[^.;]{0,60}\b(?:uso|us(?:ar|arao|em|arem|ando)|utiliz\w*|port(?:ar|arao|ando|em|arem)|traj\w+|uniformiz\w+)\b")
_COMECA_O_ITEM = re.compile(r"(?:^|[\n|;:.)\]]|\d|\b(?:un|und|unid|unidade|item|cx|kg|pct|fr)\b)[\s\-–|]*$", re.IGNORECASE)
_ANTES, _DEPOIS, _TRECHO, _ANTES_DO_TRECHO = 14, 260, 90, 170
_LIGACAO = r"\W+(?:(?:de|da|do|das|dos|para|em|com|e|a|o)\W+){0,2}"
_TIPOS_COM_ITENS = ["termo_de_referencia", "edital", "anexo", "ata_de_registro_de_precos", "nao_identificada"]
# os documentos com todas as palavras do nome, e quantas vezes cada um repete a mais rara delas, pelos baldes da busca do alto (migração 0052). Cada palavra lê um balde de cada documento, pela chave
# da tabela. Até 31/12/2026 o banco lia os 128 e, com duas palavras, a lista inteira de palavras de todos os documentos: a lista demorava até 2,6 s, e o modelo ficava sem tempo de responder
_OS_QUE_MAIS_REPETEM = """
WITH q AS MATERIALIZED (SELECT DISTINCT p[1] AS palavra, balde_da_palavra(p[1]) AS balde
           FROM regexp_matches(to_tsquery('portuguese', normaliza_busca(%(radicais)s))::text, '''([^'']+)''', 'g') AS p),
     a AS MATERIALIZED (SELECT chave_compra, sequencial_documento FROM texto_do_documento_da_compra
                        WHERE palavras @@ to_tsquery('simple', %(formas)s) AND chave_compra = ANY(%(chaves)s::text[]))
SELECT a.chave_compra, a.sequencial_documento, min(v.vezes) AS vezes
FROM (SELECT * FROM a CROSS JOIN q OFFSET 0) a JOIN palavras_do_documento_por_balde b ON b.chave_compra = a.chave_compra AND b.sequencial_documento = a.sequencial_documento AND b.balde = a.balde
CROSS JOIN LATERAL (SELECT array_length(u.positions, 1) AS vezes FROM unnest(b.palavras) u WHERE u.lexeme = a.palavra) v
GROUP BY a.chave_compra, a.sequencial_documento HAVING min(v.vezes) >= %(vezes)s ORDER BY vezes DESC, a.chave_compra, a.sequencial_documento LIMIT %(quantos)s"""
PALAVRAS_DA_BUSCA_CURTA = 4              # até quantas palavras de mais de 2 letras o texto é uma busca, e não a descrição de uma compra


def busca_curta(texto: str) -> bool:
    """A página (contato/tela_compras_parecidas.py) e a lista que o modelo lê (contato/base_de_leitura.py) usam a mesma conta."""
    return sum(len(p) > 2 for p in texto.split()) <= PALAVRAS_DA_BUSCA_CURTA


def marca_da_pergunta() -> str:
    """Muda junto com o modelo ou com a pergunta dos nomes. A resposta dada para outra pergunta não serve."""
    from contato import juiz_da_base_de_leitura as juiz      # só aqui: a função do banco abre sem ele nas buscas
    return juiz.chave_dos_nomes("")


def linhas_prontas(arquivo: Path = PRONTOS) -> list[dict[str, Any]]:
    """O que o arquivo do pacote traz: [{"palavra", "nomes", "comum"}], ou nada quando ele não existe ou responde a outra pergunta."""
    linhas = [json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines() if x.strip()] if arquivo.exists() else []
    return linhas[1:] if linhas and linhas[0].get("pergunta") == marca_da_pergunta() else []


def respostas_prontas(arquivo: Path = PRONTOS) -> dict[str, dict[str, Any]]:
    """{chave da resposta: os nomes} de cada palavra do arquivo, no singular e no plural, como a página guarda quando o modelo acaba de responder."""
    from contato import juiz_da_base_de_leitura as juiz
    prontas: dict[str, dict[str, Any]] = {}
    for x in linhas_prontas(arquivo):
        for forma in (x["palavra"], *palavra_inteira.formas_escritas(x["palavra"])):
            prontas.setdefault(juiz.chave_dos_nomes(forma), {"nomes": x["nomes"], "comum": x["comum"], "custo_usd": 0.0})
    return prontas


@functools.lru_cache(maxsize=1)
def _de_cada_palavra() -> dict[str, list[str]]:
    """{palavra sem acento, no singular e no plural: os nomes dela} do arquivo do pacote, lido uma vez."""
    de_cada: dict[str, list[str]] = {}
    for x in linhas_prontas():
        for forma in (x["palavra"], *palavra_inteira.formas_escritas(x["palavra"])):
            de_cada.setdefault(palavra_inteira.sem_acento(forma), [*x["nomes"], *([x["comum"]] if x["comum"] else [])])
    return de_cada


def da_palavra_principal(objeto: str) -> list[str]:
    """Os nomes já prontos da coisa pedida numa busca curta, sem perguntar ao modelo: os da primeira palavra que diz a coisa ("uniforme", em "uniforme de guarda"). Vazia quando ela não está no arquivo.
    A lista sai já com eles (31/12/2026): perguntar os nomes do texto inteiro antes de perguntar da lista somava 0,7 s a cada busca. Quem barra a compra do outro uso da palavra é o modelo, que lê a lista."""
    da_coisa = [p for p in map(palavra_inteira.sem_acento, palavras_do_nome(objeto)) if p not in DA_FORMA] if busca_curta(objeto) else []
    return _de_cada_palavra().get(da_coisa[0], [])[:NOMES_NO_MAXIMO] if da_coisa else []


def palavras_do_nome(nome: str) -> list[str]:
    """As palavras do nome que dizem a coisa: sem o número, que muda de uma compra para a outra, e sem "aquisição", "serviços" e "prestação"."""
    contam = [p for p in palavra_inteira.que_contam(nome) if not p.isdigit()]
    return [p for p in contam if p not in SEM_A_COISA] or contam


def que_valem(objeto: str, nomes: Iterable[str], textos: list[str], no_catalogo: Iterable[str]) -> list[str]:
    """Os nomes que servem para este pedido. Quando a pessoa errou uma letra, valem os que têm a palavra certa: para "post" o modelo diz poste e também postagem, e as compras de
    Contagem dizem que a palavra é poste."""
    nomes = [n for n in dict.fromkeys(nomes) if palavras_do_nome(n)]
    for certas in palavra_inteira.as_certas(palavra_inteira.que_contam(objeto), textos, no_catalogo):
        nomes = [n for n in nomes if any(palavra_inteira.mesma(c, p) for c in certas for p in palavra_inteira.palavras(n))] or nomes
    return nomes


def no_titulo(objeto: str, nomes: list[str], textos: dict[str, str], no_catalogo: list[str], *, com_o_digitado: bool) -> dict[str, str]:
    """{chave da compra: PALAVRA ou PARTE} das que têm no título um dos nomes. `textos` é o título de cada compra. O que a pessoa digitou também é um nome, com a letra errada
    perdoada, quando `com_o_digitado`: num pedido comprido, "rede municipal" também são duas palavras dele."""
    achadas: dict[str, str] = {}
    procurados = ([(palavras_do_nome(objeto), no_catalogo)] if com_o_digitado else []) + [(p, p) for p in map(palavras_do_nome, nomes)]
    for contam, certas in procurados:
        quantas = dict(zip(textos, palavra_inteira.quantas_valem(contam, textos.values(), certas)))
        for chave in palavra_inteira.em_ordem(" ".join(contam), textos, textos.__getitem__, achadas=certas, so_com_a_metade=True):
            if contam and quantas[chave] == len(contam):
                achadas[chave] = PALAVRA
            elif quantas[chave] >= PALAVRAS_DA_PARTE:
                achadas.setdefault(chave, PARTE)
    return achadas


def _uma_das_formas(palavra: str) -> str:
    return "(?:" + "|".join(map(re.escape, palavra_inteira.formas_escritas(palavra))) + ")"


def _coisas_do_nome(nome: str) -> list[tuple[str, ...]]:
    """As palavras que o pedaço de item precisa ter: as do nome sem as da forma do contrato, e cada coisa por si quando o nome tem duas ("tendas e palco")."""
    def sem_a_forma(texto: str) -> tuple[str, ...]:
        return tuple(p for p in palavras_do_nome(texto) if palavra_inteira.sem_acento(p) not in DA_FORMA)
    partes = [x for x in re.split(r"\s+e\s+|,", nome) if x.strip()]
    return [x for x in dict.fromkeys([sem_a_forma(nome) or tuple(palavras_do_nome(nome)), *(sem_a_forma(x) for x in partes if len(partes) > 1)]) if x]


class _Lidos:
    """Os textos dos documentos que esta busca abriu, e onde cada palavra está neles. Os nomes da coisa repetem as palavras, e cada uma é procurada uma vez em cada texto.
    A procura é no texto dobrado (_DOBRA), porque o nome chega sem acento e o documento o escreve com. São uns 2,5 milhões de letras por busca."""

    def __init__(self) -> None:
        self.textos: dict[tuple[str, int], list[str]] = {}
        self._dobrados: dict[tuple[tuple[str, int], int], bytes] = {}
        self._onde: dict[tuple[tuple[str, int], int, str], list[tuple[int, int]]] = {}
        self._regras: dict[str, tuple[bytes, re.Pattern[bytes]]] = {}

    def dobrado(self, documento: tuple[str, int], parte: int) -> bytes:
        if (documento, parte) not in self._dobrados:
            self._dobrados[documento, parte] = self.textos[documento][parte].encode("latin-1", "replace").translate(_DOBRA)
        return self._dobrados[documento, parte]

    def onde(self, documento: tuple[str, int], parte: int, palavra: str) -> list[tuple[int, int]]:
        """[(começo, fim)] da palavra no texto, em qualquer das formas dela."""
        if palavra not in self._regras:
            self._regras[palavra] = (os.path.commonprefix(palavra_inteira.formas_escritas(palavra)).encode(), re.compile(rf"\b{_uma_das_formas(palavra)}\b".encode()))
        chave = (documento, parte, palavra)
        if chave not in self._onde:
            (comeco, regra), texto, achados = self._regras[palavra], self.dobrado(documento, parte), []
            lugar = texto.find(comeco)          # o começo que as formas da palavra têm em comum é o que se acha depressa, e a regra confere cada lugar
            while lugar >= 0:
                if m := regra.match(texto, lugar):
                    achados.append(m.span())
                lugar = texto.find(comeco, m.end() if m else lugar + 1)
            self._onde[chave] = achados
        return self._onde[chave]

    def com_todas(self, documento: tuple[str, int], contam: tuple[str, ...]) -> Iterator[tuple[int, str]]:
        """(número, texto) das partes do documento que têm todas as palavras. A mais comprida é procurada antes, porque é a que mais falta."""
        for parte, texto in enumerate(self.textos[documento]):
            if all(self.onde(documento, parte, p) for p in sorted(contam, key=len, reverse=True)):
                yield parte, texto


def _nos_trechos(texto: str, dobrado: bytes, lugares: list[list[tuple[int, int]]]) -> list[str]:
    """Os pedaços do texto em que as palavras do nome estão juntas, em qualquer ordem, com unidade e quantidade por perto. `lugares` diz onde cada palavra está.
    A obrigação da empresa com os empregados dela não é item comprado: em 62 compras mostradas pelo pedaço em 31/12/2026, tirar essa frase tirou 3 das 14 erradas e nenhuma das 48 certas."""
    achados: list[str] = []
    ate = 0
    primeira, *outras = sorted(lugares, key=len)          # a mais rara diz onde olhar
    for lugar in primeira:
        if lugar[0] < ate:
            continue
        onde = [lugar, *(min(uma, key=lambda x: abs(x[0] - lugar[0])) for uma in outras)]
        comeco, fim = min(x[0] for x in onde), max(x[1] for x in onde)
        volta = slice(max(0, comeco - _ANTES_DO_TRECHO), fim + _TRECHO)
        if fim - comeco <= LETRAS_DO_TRECHO and _COM_QUANTIDADE.search(texto[volta.start:fim + _DEPOIS]) and not _DOS_EMPREGADOS_DELA.search(dobrado[volta]):
            achados.append(" ".join(texto[comeco:comeco + max(_TRECHO, fim - comeco)].split()))
            ate = fim + LETRAS_DO_TRECHO
    return achados


def _os_documentos(con: db.Conexao, contam: tuple[str, ...], chaves: str, lidos: _Lidos, quantos: int) -> list[tuple[str, int]]:
    """Os `quantos` documentos que mais repetem estas palavras, com o texto deles em `lidos`. `chaves` é a lista das compras já escrita para o Postgres, porque ela é a mesma em cada nome."""
    formas = [palavra_inteira.formas_escritas(p) for p in contam]
    documentos = [(l["chave_compra"], l["sequencial_documento"]) for l in con.execute(_OS_QUE_MAIS_REPETEM, {
        "radicais": " & ".join(contam), "formas": " & ".join("(" + " | ".join(dict.fromkeys(map(palavra_inteira.sem_acento, f))) + ")" for f in formas),
        "chaves": chaves, "vezes": VEZES_COMO_ITEM, "quantos": quantos}).fetchall()]
    faltam = [d for d in documentos if d not in lidos.textos]
    if faltam:
        lidos.textos.update({d: [] for d in faltam})
        for l in con.execute("SELECT chave_compra, sequencial_documento, texto FROM parte_do_documento_da_compra WHERE vigente AND tipo = ANY(%s) "
                             "AND (chave_compra, sequencial_documento) IN (SELECT * FROM unnest(%s::text[], %s::int[]))",
                             (_TIPOS_COM_ITENS, [d[0] for d in faltam], [d[1] for d in faltam])).fetchall():
            lidos.textos[l["chave_compra"], l["sequencial_documento"]].append(l["texto"])
    return documentos


def nos_itens(con: db.Conexao, nomes: Iterable[str], chaves: Iterable[str], com_trechos: bool = False) -> dict[str, tuple[str, str]]:
    """{chave da compra: (ITENS ou TRECHO, o começo do item)} das que têm um dos nomes como item de um documento e, `com_trechos`, das que têm as palavras dele juntas num pedaço com quantidade."""
    with con.transaction():
        con.execute("SET LOCAL enable_seqscan = off")          # sem isto o Postgres troca o índice pela leitura das palavras de todos os documentos (busca_do_piloto.py, _so_pelos_indices)
        return _nos_itens(con, nomes, chaves, com_trechos)


def _nos_itens(con: db.Conexao, nomes: Iterable[str], chaves: Iterable[str], com_trechos: bool) -> dict[str, tuple[str, str]]:
    nomes, chaves, quantos = list(nomes), "{" + ",".join(f'"{k}"' for k in chaves) + "}", LIDOS_PELO_TRECHO if com_trechos else DOCUMENTOS_LIDOS
    achadas: dict[str, tuple[str, str]] = {}
    trechos: dict[str, list[str]] = {}
    lidos = _Lidos()
    documentos: dict[tuple[str, ...], list[tuple[str, int]]] = {}
    inteiros = [c for c in (tuple(palavras_do_nome(n)) for n in nomes) if c]
    # também o começo do nome comprido: para "cloreto de sódio solução", o item diz "CLORETO DE SÓDIO 0,9% FRASCO 500 ML"
    for contam in dict.fromkeys([*inteiros, *(c[:PALAVRAS_DA_PARTE] for c in inteiros)]):
        documentos[contam] = _os_documentos(con, contam, chaves, lidos, quantos)
        regra = re.compile((r"\b" + _LIGACAO.join(map(_uma_das_formas, contam)) + r"\b").encode())
        contas: dict[str, list[Any]] = {}
        for documento in documentos[contam]:
            conta = contas.setdefault(documento[0], [0, 0, ""])          # quantas vezes como item, quantas ao todo e o começo do primeiro item
            for parte, texto in lidos.com_todas(documento, contam):
                dobrado = lidos.dobrado(documento, parte)
                for m in filter(None, (regra.match(dobrado, comeco) for comeco, _ in lidos.onde(documento, parte, contam[0]))):
                    conta[1] += 1
                    if _COMECA_O_ITEM.search(texto[max(0, m.start() - _ANTES):m.start()]) and _COM_QUANTIDADE.search(texto[m.end():m.end() + _DEPOIS]):
                        conta[0] += 1
                        conta[2] = conta[2] or " ".join(texto[m.start():m.end() + _TRECHO].split())
        for chave, (como_item, vezes, trecho) in contas.items():
            if como_item >= VEZES_COMO_ITEM and como_item >= vezes * PARTE_COMO_ITEM:
                achadas.setdefault(chave, (ITENS, trecho))
    for contam in dict.fromkeys(c for n in (nomes if com_trechos else []) for c in _coisas_do_nome(n)):
        for documento in documentos[contam] if contam in documentos else _os_documentos(con, contam, chaves, lidos, quantos):
            for parte, texto in lidos.com_todas(documento, contam):
                trechos.setdefault(documento[0], []).extend(_nos_trechos(texto, lidos.dobrado(documento, parte), [lidos.onde(documento, parte, p) for p in contam]))
    so_no_trecho = sorted((c for c, t in trechos.items() if t and c not in achadas), key=lambda c: (-len(trechos[c]), c))
    return {**achadas, **{c: (TRECHO, trechos[c][0]) for c in so_no_trecho[:TRECHOS_NO_MAXIMO]}}
