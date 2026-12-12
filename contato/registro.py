"""O registro do custo de modelo em historico_de_execucao_dos_programas_com_custo_e_erro: o único lugar que contato/modelo.py usa para ping, gasto do dia e gravação.

Tarefa 3 da captação, bloqueio 2 do plano de 06/11/2026. A Lambda porta roda fora da VPC e não alcança o RDS, então a
gravação dela passa pela Lambda banco. Este módulo tem as duas versões, com a mesma cara:

1- RegistroDireto(con): o SQL de sempre, numa conexão aberta. É o que o Mac, os testes e a própria Lambda banco usam.
2- RegistroLambda(funcao): cada operação vira uma invocação síncrona da Lambda banco (contato/lambdas/banco.py), que
   aceita só a lista fechada de operações e roda o mesmo SQL do RegistroDireto do lado de lá.

Entrada: os tokens, o custo e a hora de uma chamada ao modelo (ou o run_id de uma linha para ler).
O que acontece: os campos passam por validar_gravacao (tipo, faixa e formato) antes de qualquer SQL, nas duas versões.
Saída: o run_id da linha gravada, o gasto de hoje em dólares, ou a linha lida de volta como dicionário.

A linha nova recebe o run_id escolhido por quem chama (novo_run_id) e entra com ON CONFLICT DO NOTHING, então repetir a
mesma gravação não duplica o custo. Somar numa linha de job (run_id) não se repete sozinho, porque o cliente da AWS sai
sem nova tentativa (contato/nuvem.py).
"""
from __future__ import annotations

import math
import re
import uuid
from collections.abc import Mapping
from typing import Any, Protocol

from contato import __version__, db, nuvem

PADRAO_RUN_ID = re.compile(r"^[0-9a-f]{32}$")
PADRAO_TAREFA = re.compile(r"^[a-z][a-z_]{1,39}$")
ESTADOS = ("ok", "falhou")
CAMPOS_USO = ("entrada", "saida", "cache_lidos", "cache_escritos")
COLUNAS_LIDAS = (
    "job",
    "estado",
    "modelo",
    "itens",
    "tokens_entrada",
    "tokens_saida",
    "tokens_cache_lidos",
    "tokens_cache_escritos",
    "lote",
    "custo_usd",
    "inicio",
    "fim",
    "erro",
)
TAMANHO_MAXIMO_ERRO = 4000
TAMANHO_MAXIMO_TEXTO = 80


class RegistroErro(RuntimeError):
    """A gravação ou a leitura em historico_de_execucao_dos_programas_com_custo_e_erro não aconteceu. A mensagem nunca traz a URL com senha nem chave."""


class PedidoInvalido(RegistroErro):
    """Um campo fora da regra: o pedido é recusado antes de qualquer SQL."""


class Registro(Protocol):
    def ping(self) -> None: ...

    def gasto_hoje(self) -> float: ...

    def gravar(self, **campos: Any) -> str: ...

    def ler(self, run_id: str) -> dict | None: ...


def novo_run_id() -> str:
    return uuid.uuid4().hex


def _texto(campo: str, valor: Any, *, obrigatorio: bool = True, maximo: int = TAMANHO_MAXIMO_TEXTO) -> str | None:
    if valor is None and not obrigatorio:
        return None
    if not isinstance(valor, str) or not valor or len(valor) > maximo:
        raise PedidoInvalido(f"{campo} tem de ser texto de 1 a {maximo} caracteres")
    return valor


def _inteiro(campo: str, valor: Any) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        raise PedidoInvalido(f"{campo} tem de ser inteiro maior ou igual a zero")
    return valor


def _run_id(campo: str, valor: Any) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not PADRAO_RUN_ID.match(valor):
        raise PedidoInvalido(f"{campo} tem de ter 32 caracteres hexadecimais minusculos")
    return valor


def validar_gravacao(campos: Mapping[str, Any]) -> dict[str, Any]:
    """Confere e normaliza os campos de uma gravação. Campo a mais, a menos ou fora da regra levanta PedidoInvalido."""
    permitidos = {"tarefa", "modelo", "uso", "custo", "lote", "itens", "inicio", "run_id", "novo_run_id", "estado", "erro"}
    obrigatorios = {"tarefa", "modelo", "uso", "custo", "lote", "itens", "inicio"}
    sobra = set(campos) - permitidos
    falta = obrigatorios - set(campos)
    if sobra or falta:
        raise PedidoInvalido(f"campos fora da regra: sobram {sorted(sobra)}, faltam {sorted(falta)}")
    tarefa = _texto("tarefa", campos["tarefa"], maximo=40)
    if not PADRAO_TAREFA.match(tarefa):
        raise PedidoInvalido("tarefa so com minusculas e sublinhado")
    uso = campos["uso"]
    if not isinstance(uso, Mapping) or set(uso) != set(CAMPOS_USO):
        raise PedidoInvalido(f"uso tem de ter exatamente {list(CAMPOS_USO)}")
    custo = campos["custo"]
    if isinstance(custo, bool) or not isinstance(custo, (int, float)) or not math.isfinite(custo) or custo < 0:
        raise PedidoInvalido("custo tem de ser numero finito maior ou igual a zero")
    if not isinstance(campos["lote"], bool):
        raise PedidoInvalido("lote tem de ser verdadeiro ou falso")
    estado = campos.get("estado", "ok")
    if estado not in ESTADOS:
        raise PedidoInvalido(f"estado fora de {list(ESTADOS)}")
    erro = campos.get("erro")
    if erro is not None and not isinstance(erro, str):
        raise PedidoInvalido("erro tem de ser texto")
    run_id = _run_id("run_id", campos.get("run_id"))
    novo = _run_id("novo_run_id", campos.get("novo_run_id"))
    if run_id is not None and novo is not None:
        raise PedidoInvalido("run_id (somar num job) e novo_run_id (linha nova) nao vem juntos")
    return {
        "tarefa": tarefa,
        "modelo": _texto("modelo", campos["modelo"]),
        "uso": {nome: _inteiro(f"uso.{nome}", uso[nome]) for nome in CAMPOS_USO},
        "custo": float(custo),
        "lote": campos["lote"],
        "itens": _inteiro("itens", campos["itens"]),
        "inicio": _texto("inicio", campos["inicio"], maximo=40),
        "run_id": run_id,
        "novo_run_id": novo,
        "estado": estado,
        "erro": None if erro is None else erro[:TAMANHO_MAXIMO_ERRO],
    }


# ---------------------------------------------------------------------------------------------------------
# O SQL, numa conexão aberta. A Lambda banco chama estas mesmas funções.


def ping(con: db.Conexao) -> None:
    con.execute("SELECT 1").fetchone()


def gasto_hoje(con: db.Conexao) -> float:
    """O que historico_de_execucao_dos_programas_com_custo_e_erro já registrou no dia de hoje em Brasília, em dólares."""
    linha = con.execute(
        "SELECT COALESCE(SUM(custo_usd), 0) AS total FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE substr(inicio, 1, 10) = %s",
        (db.agora_iso()[:10],),
    ).fetchone()
    return float(linha["total"])


def gravar(con: db.Conexao, campos: Mapping[str, Any]) -> str:
    """Com run_id, soma na linha do job que está rodando. Sem ele, escreve uma linha nova com job modelo.<tarefa>."""
    p = validar_gravacao(campos)
    uso = p["uso"]
    with db.escrever(con):
        if p["run_id"] is not None:
            cursor = con.execute(
                "UPDATE historico_de_execucao_dos_programas_com_custo_e_erro SET modelo = %s, lote = %s, custo_usd = custo_usd + %s, "
                "tokens_entrada = tokens_entrada + %s, tokens_saida = tokens_saida + %s, "
                "tokens_cache_lidos = tokens_cache_lidos + %s, tokens_cache_escritos = tokens_cache_escritos + %s "
                "WHERE run_id = %s",
                (
                    p["modelo"],
                    int(p["lote"]),
                    p["custo"],
                    uso["entrada"],
                    uso["saida"],
                    uso["cache_lidos"],
                    uso["cache_escritos"],
                    p["run_id"],
                ),
            )
            if cursor.rowcount != 1:
                raise RegistroErro(f"run {p['run_id'][:8]} nao existe em historico_de_execucao_dos_programas_com_custo_e_erro, e o custo nao foi somado")
            return p["run_id"]
        novo = p["novo_run_id"] or novo_run_id()
        con.execute(
            "INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (job, run_id, versao, inicio, fim, estado, itens, modelo, tokens_entrada, tokens_saida, "
            "tokens_cache_lidos, tokens_cache_escritos, lote, custo_usd, erro) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (run_id) DO NOTHING",
            (
                f"modelo.{p['tarefa']}",
                novo,
                f"v{__version__}",
                p["inicio"],
                db.agora_iso(),
                p["estado"],
                p["itens"],
                p["modelo"],
                uso["entrada"],
                uso["saida"],
                uso["cache_lidos"],
                uso["cache_escritos"],
                int(p["lote"]),
                p["custo"],
                p["erro"],
            ),
        )
        return novo


def ler(con: db.Conexao, run_id: str) -> dict | None:
    """A linha de historico_de_execucao_dos_programas_com_custo_e_erro como dicionário (só as colunas de COLUNAS_LIDAS), ou None quando não existe."""
    _run_id("run_id", run_id)
    linha = con.execute(f"SELECT {', '.join(COLUNAS_LIDAS)} FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE run_id = %s", (run_id,)).fetchone()
    if linha is None:
        return None
    return {coluna: linha[coluna] for coluna in COLUNAS_LIDAS}


class RegistroDireto:
    """O registro numa conexão aberta: o Mac, os testes e a Lambda banco."""

    def __init__(self, con: db.Conexao):
        self.con = con

    def ping(self) -> None:
        ping(self.con)

    def gasto_hoje(self) -> float:
        return gasto_hoje(self.con)

    def gravar(self, **campos: Any) -> str:
        return gravar(self.con, campos)

    def ler(self, run_id: str) -> dict | None:
        return ler(self.con, run_id)


class RegistroLambda:
    """O registro pela Lambda banco: cada operação é uma invocação síncrona, sem nova tentativa automática."""

    def __init__(self, funcao: str, *, api: Any = None):
        self.funcao = funcao
        self.api = api

    def _op(self, op: str, **argumentos: Any) -> Any:
        try:
            dados = nuvem.invocar(self.funcao, {"op": op, **argumentos}, api=self.api)
        except nuvem.NuvemErro as erro:
            raise RegistroErro(f"{op}: {erro}") from None
        if not isinstance(dados, dict) or dados.get("ok") is not True:
            motivo = dados.get("erro") if isinstance(dados, dict) else dados
            raise RegistroErro(f"{op} recusado por {self.funcao}: {str(motivo)[:300]}")
        return dados.get("resultado")

    def ping(self) -> None:
        self._op("ping")

    def gasto_hoje(self) -> float:
        return float(self._op("runs.gasto_hoje"))

    def gravar(self, **campos: Any) -> str:
        validar_gravacao(campos)  # recusa aqui mesmo, antes de pagar uma invocação
        return str(self._op("runs.gravar", **campos))

    def ler(self, run_id: str) -> dict | None:
        _run_id("run_id", run_id)
        return self._op("runs.ler", run_id=run_id)
