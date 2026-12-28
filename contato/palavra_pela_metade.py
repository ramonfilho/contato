"""A palavra digitada pela metade é completada por regra, sem perguntar à IA (28/12/2026).

Para que serve: quem digitava "post" na Buscar via os Correios antes dos postes, e "pos" não trazia poste. Ramon, 27/12/2026: "eu digitei POST e as primeiras alternativas que
aparecem são serviço postal e de correios. Postal não devia cair no mesmo regex que POSTE". A IA dizia o que "post" queria dizer, e mudava de resposta de uma vez para outra.
O que consome: os títulos das compras de Contagem (compra_publicada_do_orgao) e o nome dos itens do catálogo federal (nome_do_item_no_catalogo).
Quem usa: a busca do alto (contato/busca_do_piloto.py) e as compras parecidas dentro dela (contato/parecidas_na_busca.py). Como se prova: tests/test_palavra_pela_metade.py.

Entrada: o texto da busca. Saída: as palavras que o completam, na ordem, ou nada quando a palavra está inteira.
A regra:
1- Está pela metade a palavra sozinha, de três letras ou mais, que nenhum título de Contagem tem, nem em outra forma, e que não é a primeira palavra do nome de nenhum item do
   catálogo ("cola", "giz"). As formas são as da busca (palavra_inteira.formas_escritas): o singular e o plural, com ou sem acento. Com menos de cinco letras a outra forma é quase
   sempre outra palavra ("lim" e o sobrenome Lins, "cadas" e "cada"). O outro gênero não conta, porque para a busca ele é outra palavra, e "posta" viraria "posto".
2- Valem as palavras que começam com ela. Vem antes a que precisa de menos letras e, no empate, a que está em mais compras de Contagem. O plural e o acento contam como a mesma.
3- A palavra com traço é uma só: em "pós-emergente" faltam dez letras para "pos", e em "poste" faltam duas.
4- No texto dos documentos vale a primeira palavra que a completa, ou a própria digitada quando um documento tem o plural dela que muda o fim ("hospital" e "hospitais").
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable
from typing import Any, NamedTuple, TypeVar

from contato import db, palavra_certa, palavra_inteira

Linha = TypeVar("Linha")
MINIMO_DE_LETRAS = 3
MINIMO_DA_FORMA = 5              # nas duas palavras, para uma ser a outra forma da outra
_COM_TRACO = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_ONDE = r"""
SELECT ARRAY(SELECT objeto FROM compra_publicada_do_orgao WHERE origem = 'contagem' AND translate(lower(objeto), %(com)s, %(sem)s) ~ ('\m' || %(nos_titulos)s) ORDER BY chave_origem) AS titulos,
       EXISTS (SELECT 1 FROM nome_do_item_no_catalogo WHERE translate(lower(nome), %(com)s, %(sem)s) ~ ('^' || %(p)s || '\M(?!-)')) AS no_catalogo"""


class Metade(NamedTuple):
    digitada: str
    compras: dict[str, int]          # em quantas compras de Contagem está cada palavra que a completa, pelo singular
    escritas: dict[str, str]         # o singular e a forma que mais aparece nos títulos

    def ordem(self, texto: str | None) -> tuple[int, int, str] | None:
        """O lugar do texto na lista, pela palavra dele que melhor completa a digitada, ou None quando nenhuma começa com ela."""
        return min(((len(s) - len(self.digitada), -self.compras.get(s, 0), s) for s in _que_comecam(self.digitada, texto, self.compras)), default=None)

    def palavras(self) -> list[str]:
        return [self.escritas[s] for s in sorted(self.compras, key=lambda s: (len(s), -self.compras[s], s))]

    def em_ordem(self, linhas: Iterable[Linha], texto: Callable[[Linha], str | None]) -> list[Linha]:
        """As linhas que têm uma palavra que completa a digitada. Entre duas que empatam, vale a ordem em que vieram."""
        com_ordem = [(self.ordem(texto(l)), l) for l in linhas]
        return [l for o, l in sorted((x for x in com_ordem if x[0] is not None), key=lambda x: x[0])]


def _escritas(digitada: str, texto: str | None) -> list[str]:
    return [p for p in _COM_TRACO.findall(palavra_inteira.sem_acento(texto or "")) if p.startswith(digitada)]


def _outras_formas(digitada: str) -> frozenset[str]:
    """O singular e o plural da palavra, sem ela mesma, pela função que a busca já usa."""
    return frozenset(f for f in palavra_inteira.formas_escritas(digitada) if f != digitada and min(len(f), len(digitada)) >= MINIMO_DA_FORMA)


def _em_outra_forma(digitada: str, titulos: Iterable[str], que_comecam: Iterable[str]) -> bool:
    """Se algum título tem outra forma da palavra. O "s" do fim não é de plural quando a palavra do título segue com outro "s": "ultras" é o começo de "ultrassom"."""
    outras = _outras_formas(digitada)
    if digitada.endswith("s") and any(p.startswith(digitada + "s") for p in que_comecam):
        return False
    return any(not outras.isdisjoint(_COM_TRACO.findall(palavra_inteira.sem_acento(t or ""))) for t in titulos) if outras else False


def _singular(palavra: str, que_existem: Iterable[str]) -> str:
    menores = sorted((s for s in palavra_inteira.singulares(palavra) if s != palavra), key=len, reverse=True)
    return next((s for s in menores if s in que_existem), menores[0] if menores else palavra)


def _que_comecam(digitada: str, texto: str | None, que_existem: Iterable[str]) -> set[str]:
    return {_singular(p, que_existem) for p in _escritas(digitada, texto)}


def pode_ser(texto: str) -> str | None:
    """A palavra que pode estar pela metade, sem acento, ou None. As que o pacote traz inteiras não vão ao banco."""
    p = palavra_inteira.sem_acento(" ".join(texto.split()))
    return p if len(p) >= MINIMO_DE_LETRAS and re.fullmatch("[a-z]+", p) and p not in palavra_inteira.PEQUENAS | palavra_inteira.DA_COMPRA | palavra_certa._do_pacote() else None


def ler(con: db.Conexao, texto: str) -> Metade | None:
    """O que completa a palavra digitada, ou None quando ela está inteira ou nenhum título tem palavra que comece com ela."""
    digitada = pode_ser(texto)
    if digitada is None:
        return None
    com, sem = palavra_inteira.ACENTOS
    achado: dict[str, Any] = con.execute(_ONDE, {"p": digitada, "nos_titulos": f"({'|'.join((digitada, *sorted(_outras_formas(digitada))))})", "com": com, "sem": sem}).fetchone()
    formas = Counter(p for t in achado["titulos"] for p in _escritas(digitada, t))
    if not formas or achado["no_catalogo"] or any(palavra_inteira.mesma(digitada, p) for p in formas) or _em_outra_forma(digitada, achado["titulos"], formas):
        return None
    compras = Counter(s for t in achado["titulos"] for s in _que_comecam(digitada, t, formas))
    escritas: dict[str, str] = {}
    for p, _ in sorted(formas.items(), key=lambda x: (-x[1], len(x[0]), x[0])):
        escritas.setdefault(_singular(p, formas), p)
    return Metade(digitada, dict(compras), escritas)


def _inteira_nos_documentos(con: db.Conexao, metade: Metade) -> bool:
    """Se a palavra digitada, escrita assim mesmo, está em mais documentos do que a que a completa, no singular ou no plural. Em 28/12/2026, "van" estava em 80 e "vans" em 13, e "post" em 7 e
    "postes" em 38."""
    conta = "(SELECT count(*) FROM texto_do_documento_da_compra WHERE palavras @@ to_tsquery('simple', %s))"
    a_que_completa = " | ".join(palavra_inteira.formas_escritas(palavra_inteira.sem_acento(metade.palavras()[0])))
    return con.execute(f"SELECT {conta} > {conta} AS inteira", (metade.digitada, a_que_completa)).fetchone()["inteira"]


def nos_documentos(con: db.Conexao, metade: Metade) -> str:
    """A palavra que se procura no texto dos documentos. É a primeira que completa a digitada: "post" está no texto de um nobreak, e quem o digita quer poste. É a própria digitada quando ela
    está sozinha em mais documentos do que a que a completa, e quando um documento tem o plural dela que muda o fim, porque só a palavra inteira tem esse plural. Sem isso, "hospital" não
    achava o documento que fala dos hospitais."""
    if _inteira_nos_documentos(con, metade):
        return metade.digitada
    plurais = [] if metade.digitada.endswith("s") else sorted(f for f in _outras_formas(metade.digitada) if not f.startswith(metade.digitada))
    if plurais and con.execute("SELECT EXISTS (SELECT 1 FROM texto_do_documento_da_compra WHERE palavras @@ to_tsquery('simple', %s)) AS tem", (" | ".join(plurais),)).fetchone()["tem"]:
        return metade.digitada
    return metade.palavras()[0]
