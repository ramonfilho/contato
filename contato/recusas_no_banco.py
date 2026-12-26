"""As filas dos leitores das compras com a regra comum do item que o portal recusa (25/12/2026, migração 0052).

Para que serve: quem decide se a rodada segue ou para é Recusas.recusou, de carga_mapa/recusa_do_portal.py, a mesma função da captação. Ela só precisa de um lugar que
guarde a marca de cada item entre as rodadas. Aqui esse lugar é uma tabela só, item_recusado_pelo_portal, e por isso as filas das compras têm uma lista visível só.
Quem usa: Fila e NoBanco são o lado de quem lê o portal (contato/leitor_da_noite.py, contato/leitura_de_imagem.py, contato/atualizacao_da_noite.py,
contato/compras_leitor.py e contato/pagamentos_do_municipio.py). ler, guardar e lista são o lado do banco (contato/lambdas/compras_banco.py).
Entrada: o nome da fila (FILAS) e o item, com o nome que o leitor dá: a chave da compra, a chave com o número do arquivo ("...#3"), o mês, o órgão com o ano.
O que acontece: NoBanco lê uma vez as marcas da fila. A recusa anota a marca nova no banco na hora, para a rodada que cai no meio não a perder, e o item que o portal
entrega perde a marca. Gravar de novo a mesma marca não muda nada.
Saída: a fila na ordem da regra, os itens que entraram na lista nesta rodada, e a lista visível de todas as filas. O item que ninguém pede há DIAS_GUARDADOS dias saiu da
fila dele e não aparece mais.
Como se prova: tests/test_recusas_no_banco.py, e cada fila tem o teste do primeiro item recusado em três rodadas."""
from __future__ import annotations

import datetime as dt
import sys
from collections.abc import Callable, Iterable
from typing import Any

from carga_mapa import recusa_do_portal as regra
from contato import db
from contato.porta_do_cpf import para_o_log

DOCUMENTOS, IMAGEM, DIARIO = "documentos_da_compra", "leitura_de_imagem", "diario_do_tce_mg"
NORMAS, NORMAS_FEDERAIS = "normas_de_contagem", "normas_da_camara"
PAGAMENTOS, PLANO, PDF_DO_PLANO = "pagamentos_do_municipio", "plano_anual", "pdf_do_plano"
FILAS = (DOCUMENTOS, IMAGEM, DIARIO, NORMAS, NORMAS_FEDERAIS, PAGAMENTOS, PLANO, PDF_DO_PLANO)
OP_LER, OP_GUARDAR = "recusas_do_portal.ler", "recusas_do_portal.guardar"
MAXIMO_DO_ITEM = 200
MAXIMO_DA_MARCA = 400
LIMITE_DA_LISTA = 200
DIAS_GUARDADOS = 60      # o item da lista volta a cada 7 dias, e a varredura das normas roda a cada 30


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


# ---------- o lado de quem lê o portal

class Fila(regra.Recusas):
    """Uma fila com a regra comum e as marcas num dicionário {item: marca}, do recusado há mais tempo para o mais novo."""

    def __init__(self, marcas: dict[str, str] | None = None, agora: str | None = None, recusou_o_anterior: bool = False) -> None:
        self.marcas = {} if marcas is None else marcas
        self.agora = agora or db.agora_iso()
        super().__init__(regra.em_dicionario(self.marcas, self.agora), recusou_o_anterior)

    def descansa(self, item: str) -> bool:
        return regra.descansa(self.marcas.get(item), self.agora)

    def por_ultimo(self, itens: Iterable[Any], nome: Callable[[Any], str] = str) -> list[Any]:
        """Todos os itens, com os já recusados no fim, do recusado há mais tempo para o mais novo."""
        lugar = {item: n for n, item in enumerate(self.marcas)}
        return sorted(itens, key=lambda i: lugar.get(nome(i), -1))

    def na_ordem(self, itens: Iterable[Any], nome: Callable[[Any], str] = str) -> list[Any]:
        """Os itens que podem ser pedidos agora, com os já recusados no fim. O que descansa fica para outra rodada."""
        return self.por_ultimo((i for i in itens if not self.descansa(nome(i))), nome)

    def entregou(self, item: str) -> None:
        """O portal respondeu este item sem recusar. A marca dele sai."""
        self.leu()
        self.marcas.pop(item, None)


class NoBanco(Fila):
    """A fila com as marcas na tabela do banco. A falha do banco nunca esconde a recusa: ela vai ao registro, e a marca vale na memória até o fim da rodada."""

    def __init__(self, pedir: Callable[[str, dict], Any], fila: str, recusou_o_anterior: bool = False) -> None:
        self._pedir, self._fila = pedir, fila
        super().__init__(dict((self._tenta(OP_LER, {"fila": fila}) or {}).get("marcas") or {}), None, recusou_o_anterior)
        na_memoria = self._anotar

        def anotar(item: str, motivo: str, seguida: bool) -> tuple[str | None, str]:
            antes, marca = na_memoria(item, para_o_log(motivo), seguida)
            self._tenta(OP_GUARDAR, {"fila": fila, "item": item, "marca": marca})
            return antes, marca
        self._anotar = anotar

    def _tenta(self, op: str, argumentos: dict) -> Any:
        try:
            return self._pedir(op, argumentos)
        except Exception as erro:  # noqa: BLE001 - a recusa do portal é a notícia, e a falha em anotá-la não pode escondê-la
            print(para_o_log(f"[{op}] {self._fila}: a marca da recusa nao foi lida nem guardada ({type(erro).__name__}: {para_o_log(erro)[:120]})"), file=sys.stderr, flush=True)
            return None

    def entregou(self, item: str) -> None:
        if item in self.marcas:
            self._tenta(OP_GUARDAR, {"fila": self._fila, "item": item, "marca": None})
        super().entregou(item)


# ---------- o lado do banco

def _conferir(fila: Any, item: Any = "x") -> None:
    if fila not in FILAS:
        raise EntradaInvalida(f"fila tem de ser uma de {list(FILAS)}")
    if not isinstance(item, str) or not 1 <= len(item) <= MAXIMO_DO_ITEM:
        raise EntradaInvalida(f"item tem de ser um texto de 1 a {MAXIMO_DO_ITEM} caracteres")


def _guardadas(con: db.Conexao, filtro: str, valores: tuple) -> list[Any]:
    """As marcas de quem ainda está em alguma fila, da recusa mais velha para a mais nova."""
    corte = (dt.datetime.now(db.FUSO) - dt.timedelta(days=DIAS_GUARDADOS)).isoformat(timespec="seconds")
    quando = regra.quando_no_banco("marca")
    return con.execute(f"SELECT fila, item, marca FROM item_recusado_pelo_portal WHERE marca IS NOT NULL AND {quando} > %s AND {filtro} ORDER BY {quando}, fila, item",
                       (corte, *valores)).fetchall()


def ler(con: db.Conexao, fila: Any) -> dict:
    """Só lê: a marca de cada item desta fila que o portal recusou e ainda não entregou."""
    _conferir(fila)
    return {"fila": fila, "marcas": {l["item"]: l["marca"] for l in _guardadas(con, "fila = %s", (fila,))}}


def guardar(con: db.Conexao, *, fila: Any, item: Any, marca: Any) -> dict:
    """Guarda a marca como ela veio, ou a tira quando é nula. Repetir dá no mesmo. A linha fica, porque a função do banco não apaga."""
    _conferir(fila, item)
    if marca is not None and (not isinstance(marca, str) or len(marca) > MAXIMO_DA_MARCA or not regra.quantas(marca)):
        raise EntradaInvalida("marca tem de ser nula ou a que carga_mapa/recusa_do_portal.py escreve")
    with db.escrever(con):
        con.execute("INSERT INTO item_recusado_pelo_portal (fila, item, marca) VALUES (%s, %s, %s) ON CONFLICT (fila, item) DO UPDATE SET marca = EXCLUDED.marca",
                    (fila, item, marca))
    return {"fila": fila, "item": item, "recusas": regra.quantas(marca), "na_lista": regra.na_lista(marca)}


def lista(con: db.Conexao) -> dict:
    """Só lê: a lista visível, com os itens de todas as filas que o portal recusou duas vezes ou mais, do mais novo para o mais velho."""
    itens = [l for l in reversed(_guardadas(con, "TRUE", ())) if regra.na_lista(l["marca"])]
    return {"total": len(itens), "itens": [{"fila": l["fila"], "chave_do_item": l["item"], "marca": l["marca"]} for l in itens[:LIMITE_DA_LISTA]]}
