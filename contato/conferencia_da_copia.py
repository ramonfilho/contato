"""A comparação de contagem depois da cópia noturna (item 0.1.19, Decisão 80 do Ramon, 22/12/2026 às 11:24:08).

Serve para a cópia das 23:50 (carga-mapa-compras-copia) só fechar como ok quando o banco do piloto ficou com tudo o que a
captação mandou. Até aqui a rodada fechava ok pelo que a gravação respondeu, e uma linha que não chegasse ao piloto passava
sem ninguém saber.

Entrada: as chaves que a cópia mandou gravar, em três listas opcionais: contratos ([fonte, chave_origem] de cada contrato
lido), compras (chave_origem de cada compra dos órgãos da lista) e de_fora (chave_origem de cada compra de órgão fora dela).
O que acontece: a operação copia.conferir da função do banco do piloto (contato/lambdas/compras_banco.py) procura cada chave,
numa transação só de leitura. O contrato conta como presente quando a chave dele está em copia_do_contrato_do_cliente e o
contrato para onde ela aponta está em contrato_do_cliente (a gravação põe toda chave lida nas cópias, a principal também). A
compra conta quando a chave está em compra_publicada_do_orgao, e a de fora quando está em compra_de_orgao_fora_da_lista.
Saída: para cada lista mandada, quantas chaves foram enviadas, quantas estão no piloto e até LIMITE_DE_FALTAS das que faltam.
Do lado da cópia, `faltas` transforma esse resultado no texto do erro, e a cópia levanta o erro no fim da rodada, para a
invocação ficar marcada como falha e o alarme carga-mapa-compras-copia-com-erro mandar o e-mail.

Só lê. Nada muda na estrutura do banco e nenhum recurso novo nasce.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from contato import db

OP = "copia.conferir"
LIMITE_DE_FALTAS = 50
MAXIMO_DE_CHAVES = 20_000  # 2.390 contratos e 34 compras em 22/12/2026, e o pedido de uma Lambda vai até 6 MB
TIPOS = ("contratos", "compras", "de_fora")


class PedidoInvalido(ValueError):
    """O pedido não traz as listas de chaves no formato que a conferência entende."""


def validar(argumentos: Mapping[str, Any]) -> dict[str, list]:
    """As listas do pedido, conferidas. Recusa campo fora de TIPOS, pedido sem nenhuma lista e chave fora do formato."""
    if not argumentos or not set(argumentos) <= set(TIPOS):
        raise PedidoInvalido(f"{OP} recebe pelo menos um entre contratos, compras e de_fora, e nada mais")
    listas: dict[str, list] = {}
    for tipo, chaves in argumentos.items():
        if not isinstance(chaves, list) or len(chaves) > MAXIMO_DE_CHAVES:
            raise PedidoInvalido(f"{tipo} tem de ser uma lista de ate {MAXIMO_DE_CHAVES} chaves")
        if tipo == "contratos":
            if not all(isinstance(c, list) and len(c) == 2 and all(isinstance(p, str) and p for p in c) for c in chaves):
                raise PedidoInvalido("cada contrato tem de ser [fonte, chave_origem], os dois textos")
            listas[tipo] = [tuple(c) for c in chaves]
        else:
            if not all(isinstance(c, str) and c for c in chaves):
                raise PedidoInvalido(f"cada chave de {tipo} tem de ser um texto")
            listas[tipo] = list(chaves)
    return listas


def _resumo(enviadas: Sequence[Any], presentes: set) -> dict:
    unicas = list(dict.fromkeys(enviadas))
    faltam = sorted(c for c in unicas if c not in presentes)
    return {"enviadas": len(unicas), "no_piloto": len(unicas) - len(faltam),
            "faltam": [list(c) if isinstance(c, tuple) else c for c in faltam[:LIMITE_DE_FALTAS]],
            "total_que_falta": len(faltam)}


def conferir(con: db.Conexao, listas: Mapping[str, list]) -> dict:
    """Do lado do piloto: procura cada chave nas tabelas da cópia. Só lê, e só consulta a tabela da lista que veio."""
    resultado: dict[str, dict] = {}
    if "contratos" in listas:
        chaves = listas["contratos"]
        linhas = con.execute(
            "SELECT k.fonte, k.chave_origem FROM copia_do_contrato_do_cliente k "
            "JOIN contrato_do_cliente c ON c.fonte = k.contrato_fonte AND c.chave_origem = k.contrato_chave "
            "WHERE k.chave_origem = ANY(%s)", (sorted({c for _, c in chaves}),)).fetchall() if chaves else []
        resultado["contratos"] = _resumo(chaves, {(l["fonte"], l["chave_origem"]) for l in linhas})
    for tipo, tabela in (("compras", "compra_publicada_do_orgao"), ("de_fora", "compra_de_orgao_fora_da_lista")):
        if tipo in listas:
            chaves = listas[tipo]
            linhas = con.execute(f"SELECT chave_origem FROM {tabela} WHERE chave_origem = ANY(%s)",
                                 (sorted(set(chaves)),)).fetchall() if chaves else []
            resultado[tipo] = _resumo(chaves, {l["chave_origem"] for l in linhas})
    return resultado


def faltas(resultado: Mapping[str, Mapping[str, Any]]) -> str | None:
    """Do lado da cópia: o texto do erro quando alguma chave mandada não está no piloto, ou None quando está tudo lá."""
    partes = []
    for tipo in TIPOS:
        r = resultado.get(tipo)
        if r and r["total_que_falta"]:
            chaves = ", ".join("/".join(c) if isinstance(c, list) else c for c in r["faltam"])
            partes.append(f"faltam {r['total_que_falta']} de {r['enviadas']} {tipo} no piloto ({chaves})")
    return " e ".join(partes) or None
