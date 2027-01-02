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
import sys
import uuid
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from contato import __version__, db, nuvem
from contato.guarda import sem_senha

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


# Quanto uma rodada de cada programa pode durar, em segundos: o limite da função na AWS (o timeout do Terraform) ou o teto de tempo do
# contêiner. A linha que continua "rodando" depois do dobro disso é de uma rodada que morreu sem fechar. As funções estão conferidas contra o
# Terraform em tests/test_registro_de_rodada.py. Programa fora da lista não tem linha fechada sozinha.
TEMPO_MAXIMO_S = {
    "carga-mapa-laco-pncp": 600,
    "carga-mapa-reserva-pncp": 900,
    "carga-mapa-reserva-pncp hoje": 900,  # as chamadas da tarde e da noite, que leem o dia de hoje
    "carga-mapa-historico-contratos": 900,
    "carga-mapa-leitor-pregao-concorrencia-inexigibilidade": 900,
    "carga-mapa-leitor-lento-contratos": 900,
    "carga-mapa-conferencia-prorrogacao": 900,
    "carga-mapa-leitura-do-modelo": 300,
    "carga-mapa-compras-copia": 600,
    "carga-mapa-compras-catalogo": 900,
    "carga-mapa-compras-leitor pagamentos.ler": 900,
    "carga-mapa-compras-leitor pagamentos.ler desde": 900,  # a leitura do passado, à mão: ela não conta como a do dia
    "carga-mapa-compras-leitor plano.rotina mensal": 900,
    "carga-mapa-compras-leitor plano.rotina anual": 900,
    "carga-mapa-compras-leitor plano.ler": 900,
    "carga-mapa-compras-leitor intencoes.copiar": 900,   # à mão. A do dia roda dentro de pagamentos.ler
    "carga-mapa-compras-leitor plano.secretarias": 900,
    "carga-mapa-compras-leitor compras.documentos": 900,
    "carga-mapa-compras-leitura-imagem": 6300 + 8100,   # a noite inteira e as 2 h e 15 min a mais da carga de 2024 e 2025
    "carga-mapa-comparacao-entre-fontes": 15,
    "carga_pncp_assinatura": 3600,        # o serviço derruba a tarefa do fluxo diário com 1 hora
    "carga_fonte_fechada": 3 * 3600,      # teto_fontes_fechadas_horas
    "chegada_dos_precos": 3600,           # o timeout do comando, em carga_mapa/fluxos/carga_tce_mg.yaml.tftpl
    "carga_fontes": 6 * 3600,             # teto_receita_horas, o maior dos fluxos que a chamam
    "carga_cidades_dos_consorcios": 6 * 3600,  # roda dentro da carga da Receita
    "varredura_receita": 6 * 3600,        # teto_receita_horas: a varredura inteira, do download à última carga (carga_mapa/fontes.py)
    "varredura_tse": 3600,                # teto_tse_horas
}
PROGRAMAS = frozenset(TEMPO_MAXIMO_S)
TAMANHO_MAXIMO_ERRO_DA_RODADA = 8000  # as até 50 chaves que faltaram em cada lista da cópia cabem inteiras


def fechar_presas(con: db.Conexao) -> int:
    """A linha "rodando" há mais do dobro do tempo máximo do programa vira falha (eram 8 presas desde 13/12/2026). Devolve quantas."""
    nomes = sorted(TEMPO_MAXIMO_S)
    return con.execute(
        "UPDATE historico_de_execucao_dos_programas_com_custo_e_erro h SET estado = 'falhou', fim = %s, "
        "erro = 'a rodada nao fechou: passou do dobro do tempo maximo do programa (' || t.maximo || ' s)' "
        "FROM unnest(%s::text[], %s::int[]) AS t(programa, maximo) "
        "WHERE h.job = t.programa AND h.estado = 'rodando' AND h.inicio::timestamptz < now() - make_interval(secs => 2 * t.maximo)",
        (db.agora_iso(), nomes, [TEMPO_MAXIMO_S[n] for n in nomes])).rowcount


# As duas gravações abaixo são um comando só cada uma, na linha do próprio run_id, e por isso não pegam a trava única de escrita
# (db.escrever): a rodada que só quer deixar a linha dela esperaria outra carga e morreria no limite de 15 s da função do banco.


def abrir_rodada(con: db.Conexao, programa: Any, run_id: Any) -> dict:
    """A rodada que começou, como "rodando". Repetir o mesmo run_id não duplica. Antes, fecha as que ficaram presas."""
    if programa not in PROGRAMAS:
        raise PedidoInvalido(f"programa fora da lista: {str(programa)[:80]!r}")
    if _run_id("run_id", run_id) is None:
        raise PedidoInvalido("run_id e obrigatorio")
    presas = fechar_presas(con)
    con.execute(
        "INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (job, run_id, versao, inicio, estado) "
        "VALUES (%s, %s, %s, %s, 'rodando') ON CONFLICT (run_id) DO NOTHING", (programa, run_id, f"v{__version__}", db.agora_iso()))
    return {"run_id": run_id, "presas_fechadas": presas}


def fechar_rodada(con: db.Conexao, *, run_id: Any, estado: Any, lidas: Any = None, gravadas: Any = None, tentativas: Any = 1,
                  erro: Any = None) -> dict:
    """O fim da rodada: ok ou falhou, com as contagens, as tentativas e o erro."""
    if _run_id("run_id", run_id) is None:
        raise PedidoInvalido("run_id e obrigatorio")
    if estado not in ESTADOS:
        raise PedidoInvalido(f"estado fora de {list(ESTADOS)}")
    contagens = [None if valor is None else _inteiro(campo, valor) for campo, valor in (("lidas", lidas), ("gravadas", gravadas))]
    if _inteiro("tentativas", tentativas) < 1:
        raise PedidoInvalido("tentativas comeca em 1")
    if erro is not None and not isinstance(erro, str):
        raise PedidoInvalido("erro tem de ser texto")
    texto = None if erro is None else sem_senha(erro)[:TAMANHO_MAXIMO_ERRO_DA_RODADA]
    mudou = con.execute(
        "UPDATE historico_de_execucao_dos_programas_com_custo_e_erro SET fim = %s, estado = %s, itens = %s, lidas = %s, gravadas = %s, "
        "tentativas = %s, erro = %s WHERE run_id = %s",
        (db.agora_iso(), estado, contagens[1] or 0, *contagens, tentativas, texto, run_id)).rowcount
    if mudou != 1:
        raise RegistroErro(f"run {run_id[:8]} nao existe em historico_de_execucao_dos_programas_com_custo_e_erro, e a rodada nao foi fechada")
    return {"run_id": run_id, "estado": estado}


def rodada_de_uma_vez(con: db.Conexao, programa: str, corpo: Callable[[], Any], contar: Callable[[Any], tuple[int, int]]) -> Any:
    """A rodada que roda dentro da própria função do banco (a comparação entre fontes, chamada pelo relógio): a linha entra no fim, numa
    gravação só, para não gastar o pouco tempo dela. O registro que falha vira uma linha no log e não troca o resultado."""
    inicio, estado, texto, contagens = db.agora_iso(), "ok", None, (None, None)
    try:
        resultado = corpo()
        contagens = contar(resultado)
        return resultado
    except Exception as erro:
        estado, texto = "falhou", sem_senha(f"{type(erro).__name__}: {erro}")[:TAMANHO_MAXIMO_ERRO_DA_RODADA]
        raise
    finally:
        try:
            con.execute(
                "INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (job, run_id, versao, inicio, fim, estado, itens, lidas, "
                "gravadas, tentativas, erro) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1, %s)",
                (programa, novo_run_id(), f"v{__version__}", inicio, db.agora_iso(), estado, contagens[1] or 0, *contagens, texto))
        except Exception as erro:  # noqa: BLE001
            print(f"[contato-banco] a linha da rodada de {programa} nao foi gravada: {type(erro).__name__}", file=sys.stderr, flush=True)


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
