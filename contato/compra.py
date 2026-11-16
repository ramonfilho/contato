"""A compra do PNCP anotada no banco (migração 0003, 16/11/2026).

Entrada: uma lista de compras, cada uma com os campos de CAMPOS, como o laço do PNCP (carga_mapa/laco.py) as monta a
partir do que leu. Na nuvem a lista chega pela operação compras.gravar da Lambda banco (contato/lambdas/banco.py).
O que acontece: cada compra é conferida (só os campos de CAMPOS, o número de controle obrigatório e cada campo com o
tipo dele), e todas entram numa transação só. A compra nova ganha lido_em e atualizado_em com a hora de agora. A
compra que já existe (o mesmo número de controle, lido de novo numa rodada que repetiu ou na rota atualizacao) troca
os campos pelos novos e só o atualizado_em, e o lido_em fica o da primeira leitura.
Saída: quantas compras foram gravadas. Uma compra fora da regra recusa a lista inteira com PedidoInvalido, e nada entra.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from contato import db

CAMPOS_TEXTO = ("cnpj_orgao", "orgao", "uf", "ibge", "municipio", "modo_disputa", "objeto", "link_origem")
CAMPOS_HORA = ("publicada_em", "abre_em", "encerra_em")
CAMPOS = ("numero_controle", *CAMPOS_TEXTO, "modalidade", "valor_estimado", *CAMPOS_HORA)
MAXIMO_POR_PEDIDO = 500  # o laço manda lotes de 100, e o limite segura um pedido grande demais para a Lambda banco


class PedidoInvalido(ValueError):
    """Compra fora da regra: campo desconhecido, número de controle vazio ou campo com o tipo errado."""


def _conferir(numero: int, compra: Any) -> dict:
    if not isinstance(compra, Mapping):
        raise PedidoInvalido(f"compra {numero}: tem de ser um objeto")
    sobra = sorted(set(compra) - set(CAMPOS))
    if sobra:
        raise PedidoInvalido(f"compra {numero}: campos desconhecidos {sobra}")
    controle = compra.get("numero_controle")
    if not isinstance(controle, str) or not controle.strip():
        raise PedidoInvalido(f"compra {numero}: numero_controle tem de ser texto")
    for campo in (*CAMPOS_TEXTO, *CAMPOS_HORA):
        valor = compra.get(campo)
        if valor is not None and not isinstance(valor, str):
            raise PedidoInvalido(f"compra {numero}: {campo} tem de ser texto ou nulo")
    modalidade = compra.get("modalidade")
    if modalidade is not None and (isinstance(modalidade, bool) or not isinstance(modalidade, int)):
        raise PedidoInvalido(f"compra {numero}: modalidade tem de ser inteiro ou nulo")
    valor = compra.get("valor_estimado")
    if valor is not None and (isinstance(valor, bool) or not isinstance(valor, (int, float))):
        raise PedidoInvalido(f"compra {numero}: valor_estimado tem de ser número ou nulo")
    return {campo: compra.get(campo) for campo in CAMPOS}


def conferir(compras: Any) -> list[dict]:
    """A lista conferida, ou PedidoInvalido com o número da primeira compra fora da regra."""
    if not isinstance(compras, Sequence) or isinstance(compras, (str, bytes)):
        raise PedidoInvalido("compras tem de ser uma lista")
    if len(compras) > MAXIMO_POR_PEDIDO:
        raise PedidoInvalido(f"no maximo {MAXIMO_POR_PEDIDO} compras por pedido, e vieram {len(compras)}")
    return [_conferir(numero, compra) for numero, compra in enumerate(compras, start=1)]


_COLUNAS = (*CAMPOS, "lido_em", "atualizado_em")
_GRAVAR = (
    f"INSERT INTO compra ({', '.join(_COLUNAS)}) VALUES ({', '.join(['%s'] * len(_COLUNAS))}) "
    "ON CONFLICT (numero_controle) DO UPDATE SET "
    + ", ".join(f"{campo} = EXCLUDED.{campo}" for campo in (*CAMPOS[1:], "atualizado_em"))
)


def gravar(con: db.Conexao, compras: Any) -> int:
    """Grava a lista numa transação e devolve quantas compras entraram ou foram atualizadas."""
    linhas = conferir(compras)
    if not linhas:
        return 0
    agora = db.agora_iso()
    with db.escrever(con), con.cursor() as cursor:
        cursor.executemany(_GRAVAR, [(*(linha[c] for c in CAMPOS), agora, agora) for linha in linhas])
    return len(linhas)
