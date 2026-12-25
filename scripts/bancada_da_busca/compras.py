"""As compras da base do dia. A conta do acerto e a procura do que já foi visto só olham número de publicação aqui.

Por que existe: a mesma compra sai no portal em mais de uma publicação, cada uma com o seu número. Em 24/12/2026 duas conferências reprovaram a bancada por seis
defeitos, e cinco nasceram de comparar número de publicação em lugares diferentes, com regras diferentes. Aqui toda publicação vira a compra dela, e o resto da
bancada só compara compras.

Entrada: a junção da base do dia ({publicação: compra}), que copia.py grava pela regra da página do ar, e as publicações com documento lido.
O que acontece:
1- separa() lê o gabarito de um pedido, como as provas o escrevem, e põe cada publicação dele em um de quatro lugares: certas (a compra que deu origem ao
   pedido), aceitas (outra que o gabarito diz que vale), a_parte (a que ele diz que não conta) e parecidas (para o pedido de coisa nunca comprada). A publicação à
   parte sai da conta quando o nome do campo diz isso e também quando o valor diz ({"situacao": "a_parte"}). Em 24/12/2026 um programa que só olhava o nome do
   campo contou como certas 293 que o gabarito deixava fora. Campo que ele não conhece para o programa, em vez de virar certa. No pedido de coisa nunca comprada,
   parecidas vazia diz que Contagem não tem uma, e o gabarito que não traz o campo não diz nada: parecidas sai None.
2- Compras.gabarito() troca as publicações pelas compras e deixa cada compra num lugar só. A certa, a que vale e a parecida vencem a deixada à parte, porque a
   mesma compra não pode ser esperada e não contar.
3- Compras.resposta() faz a mesma troca com o que a versão medida respondeu. De cada cartão entra só a publicação que a tela mostra. A versão também diz que
   publicações juntou nele, e isso só serve para contar os cartões que juntam compras diferentes.
Saída: Gabarito e Resposta, só com Compra. A conta (conta.py) e o que já foi visto (conjuntos.py) comparam por eles.
"""
from __future__ import annotations

import contextlib
import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

CHAVE = re.compile(r"\d{14}-1-\d{6}/\d{4}")
A_PARTE = {"a_parte", "nao_vale"}
CERTAS = {"chave_da_compra", "linhas_da_compra", "certas", "certa", "chave_certa"}
ACEITAS = {"aceitas"}
PARECIDAS = {"parecidas", "parecida"}
COM_SITUACAO = {"outras_do_mesmo_objeto", "quase_iguais"}    # cada compra da lista diz se vale, se não vale ou se fica à parte
SO_DOCUMENTO = {"titulos_dos_documentos"}                    # a lista de arquivos repete a chave da compra, e não é outra compra
MAIOR_MARCA = 40                                             # letras: um valor mais comprido que isso é explicação, e não situação


class GabaritoEstranho(ValueError):
    """O gabarito tem uma compra que a conta não sabe pôr em nenhum dos quatro lugares, ou que está em dois que não combinam."""


# -------------------------------------------------------------------------------------------------- o gabarito, como as provas o escrevem

def _nome(texto: Any) -> str:
    """"À parte" e "a_parte" são o mesmo nome."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", str(texto)) if not unicodedata.combining(c))
    return re.sub(r"[\s\-]+", "_", sem_acento.strip().lower())


def _achadas(valor: Any, campos: tuple[str, ...] = (), marcas: tuple[str, ...] = ()) -> Iterator[tuple[str, tuple[str, ...], frozenset[str]]]:
    """(a chave, os campos até ela, os valores curtos escritos ao lado dela e do que a envolve). A chave citada no meio de uma frase não conta."""
    if isinstance(valor, str):
        if CHAVE.fullmatch(valor.strip()):
            yield valor.strip(), campos, frozenset(marcas)
    elif isinstance(valor, dict):
        ao_lado = marcas + tuple(_nome(v) for v in valor.values() if isinstance(v, str) and len(v) <= MAIOR_MARCA)
        for campo, v in valor.items():
            if CHAVE.fullmatch(str(campo).strip()):          # {chave: situação}, ou {chave: {"situacao": ...}}
                dela = [v] if isinstance(v, str) else [x for x in v.values() if isinstance(x, str)] if isinstance(v, dict) else []
                yield str(campo).strip(), campos, frozenset(marcas + tuple(_nome(x) for x in dela if len(x) <= MAIOR_MARCA))
            else:
                yield from _achadas(v, (*campos, _nome(campo)), ao_lado)
    elif isinstance(valor, (list, tuple)):
        for v in valor:
            yield from _achadas(v, campos, marcas)


def _lugar(campos: tuple[str, ...], marcas: frozenset[str]) -> str | None:
    nomes = set(campos)
    if A_PARTE & (nomes | marcas):
        return "a_parte"
    if SO_DOCUMENTO & nomes:
        return None
    if PARECIDAS & nomes:
        return "parecidas"
    if COM_SITUACAO & nomes:
        if "vale" in marcas:
            return "aceitas"
        raise GabaritoEstranho(f"uma compra de {'.'.join(campos)} não diz se vale, se não vale ou se fica à parte")
    if ACEITAS & nomes:
        return "aceitas"
    if CERTAS & nomes:
        return "certas"
    raise GabaritoEstranho(f"não sei o que é a compra que está no campo {'.'.join(campos) or '(sem nome)'}")


def _fala_de_parecida(valor: Any) -> bool:
    """Se o gabarito traz o campo das parecidas, mesmo vazio."""
    if isinstance(valor, dict):
        return any((_nome(campo) in PARECIDAS and v is not None) or _fala_de_parecida(v) for campo, v in valor.items())
    return isinstance(valor, (list, tuple)) and any(map(_fala_de_parecida, valor))


def separa(gabarito: dict[str, Any]) -> dict[str, list[str] | None]:
    """{"certas", "aceitas", "a_parte", "parecidas"}: as publicações de cada lugar. Sem compra certa e sem o campo das parecidas, parecidas é None: o gabarito não
    diz se Contagem tem uma, e o pedido não pode virar nem certo nem errado."""
    lugares: dict[str, set[str]] = {"certas": set(), "aceitas": set(), "a_parte": set(), "parecidas": set()}
    for chave, campos, marcas in _achadas(gabarito):
        lugar = _lugar(campos, marcas)
        if lugar is not None:
            lugares[lugar].add(chave)
    for nome in ("certas", "aceitas", "parecidas"):
        if lugares[nome] & lugares["a_parte"]:
            raise GabaritoEstranho(f"a mesma compra está nas {nome} e nas que ficam à parte")
    lugares["aceitas"] -= lugares["certas"]
    if lugares["aceitas"] and not lugares["certas"]:
        raise GabaritoEstranho("ele diz que outra compra vale, e não diz qual é a certa")
    esperado = {"compra_real": True, "nunca_comprada": False}.get(_nome(gabarito.get("conjunto", "")))
    if esperado is not None and esperado != bool(lugares["certas"]):
        raise GabaritoEstranho(f"o conjunto do pedido é {gabarito['conjunto']}, e ele tem {len(lugares['certas'])} compra certa")
    return {**{nome: sorted(chaves) for nome, chaves in lugares.items()}, **({} if lugares["certas"] or _fala_de_parecida(gabarito) else {"parecidas": None})}


def alvos(registro: Any) -> set[str]:
    """As publicações que um registro qualquer dá como certas, como as que valem ou como parecidas. O campo que a conta não conhece não é gabarito, e não entra."""
    achadas = set()
    for chave, campos, marcas in _achadas(registro):
        with contextlib.suppress(GabaritoEstranho):
            if _lugar(campos, marcas) in ("certas", "aceitas", "parecidas"):
                achadas.add(chave)
    return achadas


# ------------------------------------------------------------------------------------------------------------- a compra, e não a publicação

class Compra:
    """Uma compra, seja qual for a publicação. Só Compras cria uma. Ela não mostra o número, e compará-la com um texto é erro, em vez de "diferente"."""
    __slots__ = ("_primeira",)

    def __init__(self, primeira: str) -> None:
        self._primeira = primeira

    def __eq__(self, outra: object) -> bool:
        if not isinstance(outra, Compra):
            raise TypeError("compra só se compara com compra: passe a publicação por Compras")
        return self._primeira == outra._primeira

    def __hash__(self) -> int:
        return hash(("compra", self._primeira))

    def __repr__(self) -> str:
        return "Compra"


def _so_compras(*grupos: Iterable[Any]) -> None:
    if not all(isinstance(c, Compra) for grupo in grupos for c in grupo):
        raise TypeError("a conta só recebe compras: passe a publicação por Compras")


@dataclass(frozen=True)
class Gabarito:
    n: str
    origem: frozenset[Compra]            # a compra que deu origem ao pedido
    certas: frozenset[Compra]            # ela e as outras do mesmo objeto que o gabarito diz que valem (Decisão 133)
    a_parte: frozenset[Compra]
    parecidas: frozenset[Compra] | None  # vazia quando o gabarito diz que Contagem não tem uma, e None quando ele não diz
    a_parte_que_sao_certas: int          # quantas compras o gabarito deixava à parte e são, pela base do dia, uma das que ele espera

    def __post_init__(self) -> None:
        _so_compras(self.origem, self.certas, self.a_parte, self.parecidas or ())


@dataclass(frozen=True)
class Resposta:
    cartoes: tuple[Compra, ...]          # a compra que cada cartão mostra, na ordem da tela
    lista: tuple[Compra, ...]            # as que o modelo leu, na ordem da busca
    selecionada: Compra | None
    disse: str
    juntam_outra: int                    # em quantos cartões a versão juntou publicações que a base do dia separa

    def __post_init__(self) -> None:
        _so_compras(self.cartoes, self.lista, [] if self.selecionada is None else [self.selecionada])


class Compras:
    """A troca de publicação por compra, pela junção da base do dia. A publicação que a base não conhece é uma compra só dela."""

    def __init__(self, juncao: dict[str, str] | None = None, com_documento: Iterable[str] | None = None) -> None:
        self._juncao, self._com_documento = juncao or {}, None if com_documento is None else sorted(com_documento)
        self.com_documento = None if com_documento is None else self.de(self._com_documento)

    @staticmethod
    def desta(base: Compras | dict[str, str] | None) -> Compras:
        return base if isinstance(base, Compras) else Compras(base)

    def __bool__(self) -> bool:
        return bool(self._juncao)

    def da(self, publicacao: str) -> Compra:
        return Compra(self._juncao.get(publicacao, publicacao))

    def de(self, publicacoes: Iterable[str]) -> frozenset[Compra]:
        return frozenset(map(self.da, publicacoes))

    def publicacoes(self) -> dict[Compra, list[str]]:
        """{compra: as publicações dela com documento lido}."""
        saida: dict[Compra, list[str]] = {}
        for publicacao in self._com_documento or []:
            saida.setdefault(self.da(publicacao), []).append(publicacao)
        return saida

    def esperadas(self, caso: dict[str, Any]) -> frozenset[Compra]:
        """Toda compra que o gabarito do pedido espera ver na tela: a certa, a que vale e a parecida."""
        return self.de([*caso["certas"], *caso["aceitas"], *(caso["parecidas"] or ())])

    def gabarito(self, caso: dict[str, Any]) -> Gabarito:
        origem, a_parte, esperadas = self.de(caso["certas"]), self.de(caso["a_parte"]), self.esperadas(caso)
        certas = origem | self.de(caso["aceitas"])
        return Gabarito(caso["n"], origem, certas, a_parte - esperadas, None if caso["parecidas"] is None else self.de(caso["parecidas"]) - certas, len(a_parte & esperadas))

    def resposta(self, resposta: dict[str, Any]) -> Resposta:
        """Cada cartão chega como uma lista de publicações, e a primeira é a que a tela mostra. A selecionada e as da lista do modelo chegam do mesmo jeito."""
        cartoes, selecionada = [c for c in resposta["cartoes"][:3] if c], resposta.get("selecionada")
        return Resposta(tuple(self.da(c[0]) for c in cartoes), tuple(self.da(c[0]) for c in resposta.get("lista") or []), self.da(selecionada[0]) if selecionada else None,
                        resposta["disse"], sum(len(self.de(c)) > 1 for c in cartoes))
