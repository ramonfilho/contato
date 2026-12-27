"""O registro de cada chamada de IA do piloto de compras: o que o relatório de custo da tela lê.

Entrada: os mesmos campos que contato/modelo.py já entrega a todo registro (tarefa, modelo, tokens, custo, lote, itens,
hora de início, estado e erro), mais o contexto que só o piloto tem: o passo do processo, o documento e o tipo da tarefa.
Processamento: RegistroDoPiloto tem a mesma cara do Registro de contato/registro.py, então `modelo.chamar(..., registro=)`
grava aqui sem mudar uma linha do gateway. O passo e o documento vêm de quem chama, e o tipo (leitura, redacao ou
conferencia) vem da tarefa, escrita na configuração da instância em [modelo.tarefas.<nome>] (modelo.tarefas_da_instancia).
Saída: uma linha em chamada_de_ia por chamada (as que falharam também, com custo zero), o gasto do dia (que o teto
diário da instância lê) e o relatório de custo por tipo, por modelo e por passo.

Nada aqui leva o nome de uma cidade ou de um órgão: o documento é um texto livre que o sistema escolhe (o identificador
do arquivo lido, por exemplo), e a cidade é dado do cadastro.

A tabela chamada_de_ia nasce na migração 0002 do banco do piloto (contato/migracoes_compras/0002_chamada_de_ia.sql), e
as quatro operações chamadas_de_ia.* ficam na função do banco do piloto (contato/lambdas/compras_banco.py). O banco da
captação (contato/lambdas/banco.py) não conhece esta tabela.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from contato import db, nuvem
from contato import registro as registro_runs
from contato.registro import PedidoInvalido, RegistroErro
from contato.porta_do_cpf import para_o_log
from contato.respostas_guardadas import SEM_PAGAR

TIPOS = ("leitura", "redacao", "conferencia")
PADRAO_PASSO = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
TAMANHO_MAXIMO_DOCUMENTO = 200

ARQUIVO_DA_MIGRACAO = "0002_chamada_de_ia.sql"  # em contato/migracoes_compras/, a pasta do banco do piloto

COLUNAS_LIDAS = (
    "passo", "documento", "tipo", "tarefa", "modelo", "lote", "itens", "tokens_entrada", "tokens_saida",
    "tokens_cache_lidos", "tokens_cache_escritos", "custo_usd", "estado", "inicio", "fim", "erro",
)
PADRAO_DIA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Linha de prova: a prova na nuvem grava uma chamada simulada (passo "simulacao_...") para provar a gravação, e não existe
# operação para apagar linha. O gasto do dia e o relatório de custo, que o cliente vê, não somam essas linhas. O ler as devolve.
PREFIXO_DE_SIMULACAO = "simulacao_"
SEM_SIMULACAO = f"substr(passo, 1, {len(PREFIXO_DE_SIMULACAO)}) <> '{PREFIXO_DE_SIMULACAO}'"


def validar_contexto(passo: Any, documento: Any, tipo: Any) -> tuple[str, str | None, str]:
    if not isinstance(passo, str) or not PADRAO_PASSO.match(passo):
        raise PedidoInvalido("passo tem de ser texto com minusculas, numeros e sublinhado, de 2 a 40 caracteres")
    if documento is not None and (not isinstance(documento, str) or not 1 <= len(documento) <= TAMANHO_MAXIMO_DOCUMENTO):
        raise PedidoInvalido(f"documento tem de ser texto de 1 a {TAMANHO_MAXIMO_DOCUMENTO} caracteres, ou ficar de fora")
    if tipo not in TIPOS:
        raise PedidoInvalido(f"tipo fora de {list(TIPOS)}")
    return passo, documento, tipo


def validar_gravacao(campos: Mapping[str, Any]) -> dict[str, Any]:
    """Os campos da gravação de contato/registro.py, mais passo, documento e tipo. Aqui não existe run_id (somar numa linha
    de job), porque o piloto grava uma linha por chamada."""
    contexto = {"passo", "documento", "tipo"}
    if campos.get("run_id") is not None:
        raise PedidoInvalido("chamada_de_ia grava uma linha por chamada, e run_id (somar num job) nao vale aqui")
    base = registro_runs.validar_gravacao({k: v for k, v in campos.items() if k not in contexto and k != "run_id"})
    passo, documento, tipo = validar_contexto(campos.get("passo"), campos.get("documento"), campos.get("tipo"))
    return {**base, "passo": passo, "documento": documento, "tipo": tipo}


def gravar(con: db.Conexao, campos: Mapping[str, Any]) -> str:
    """Uma linha em chamada_de_ia. O run_id vem de quem chama (novo_run_id), e repetir a gravação não duplica o custo."""
    p = validar_gravacao(campos)
    uso = p["uso"]
    novo = p["novo_run_id"] or registro_runs.novo_run_id()
    with db.escrever(con):
        con.execute(
            "INSERT INTO chamada_de_ia (run_id, inicio, fim, passo, documento, tipo, tarefa, modelo, lote, itens, tokens_entrada, "
            "tokens_saida, tokens_cache_lidos, tokens_cache_escritos, custo_usd, estado, erro) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (run_id) DO NOTHING",
            (
                novo, p["inicio"], db.agora_iso(), p["passo"], p["documento"], p["tipo"], p["tarefa"], p["modelo"],
                int(p["lote"]), p["itens"], uso["entrada"], uso["saida"], uso["cache_lidos"], uso["cache_escritos"],
                p["custo"], p["estado"], p["erro"],
            ),
        )
    return novo


def gasto_hoje(con: db.Conexao) -> float:
    """O que chamada_de_ia já registrou no dia de hoje em Brasília, em dólares. É a conta do teto diário do piloto."""
    linha = con.execute(
        "SELECT COALESCE(SUM(custo_usd), 0) AS total FROM chamada_de_ia WHERE substr(inicio, 1, 10) = %s AND " + SEM_SIMULACAO,
        (db.agora_iso()[:10],),
    ).fetchone()
    return float(linha["total"])


def ler(con: db.Conexao, run_id: str) -> dict | None:
    registro_runs._run_id("run_id", run_id)
    linha = con.execute(f"SELECT {', '.join(COLUNAS_LIDAS)} FROM chamada_de_ia WHERE run_id = %s", (run_id,)).fetchone()
    return None if linha is None else {coluna: linha[coluna] for coluna in COLUNAS_LIDAS}


def _dia(campo: str, valor: Any) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not PADRAO_DIA.match(valor):
        raise PedidoInvalido(f"{campo} tem de ser uma data AAAA-MM-DD")
    return valor


AGRUPAMENTOS = {"tipo": "tipo", "modelo": "modelo", "passo": "passo"}
SEM_DOCUMENTO = "(sem documento)"


def _filtro_de_texto(campo: str, valor: Any, permitidos: tuple[str, ...] | None = None) -> str | None:
    if valor is None or valor == "":
        return None
    if not isinstance(valor, str) or len(valor) > 100 or (permitidos is not None and valor not in permitidos):
        raise PedidoInvalido(f"{campo} fora da lista" if permitidos is not None else f"{campo} tem de ser um texto de ate 100 caracteres")
    return valor


def relatorio(con: db.Conexao, desde: str | None = None, ate: str | None = None, passo: str | None = None,
              tipo: str | None = None, modelo: str | None = None) -> dict:
    """O relatório de custo: quanto custou a leitura e a redação, quantas chamadas foram feitas e em que modelo.

    Entrada: um intervalo de dias opcional (AAAA-MM-DD, os dois extremos incluídos) e, também opcionais, o passo, o tipo
    (leitura, redacao ou conferencia) e o modelo. Linha de simulação (passo "simulacao_...") nunca entra.
    Saída: {"total": {...}, "por_tipo": [...], "por_modelo": [...], "por_passo": [...], "por_linha": [...]}, cada linha com
    chamadas, as que falharam, os tokens e o custo em dólares, da mais cara para a mais barata. "por_linha" tem uma linha por
    passo, documento, tipo e modelo (documento vazio vira "(sem documento)"), e a soma das linhas é o total. Chamada que
    falhou entra com custo zero. "opcoes" traz os passos, tipos e modelos que existem no período, para os filtros da tela."""
    desde, ate = _dia("desde", desde), _dia("ate", ate)
    passo, tipo, modelo = (_filtro_de_texto("passo", passo), _filtro_de_texto("tipo", tipo, TIPOS), _filtro_de_texto("modelo", modelo))
    base, parametros = "WHERE " + SEM_SIMULACAO, []
    if desde is not None:
        base += " AND substr(inicio, 1, 10) >= %s"
        parametros.append(desde)
    if ate is not None:
        base += " AND substr(inicio, 1, 10) <= %s"
        parametros.append(ate)
    filtro, filtrados = base, list(parametros)
    for coluna, valor in (("passo", passo), ("tipo", tipo), ("modelo", modelo)):
        if valor is not None:
            filtro += f" AND {coluna} = %s"
            filtrados.append(valor)
    soma = (
        f"COUNT(*) FILTER (WHERE tarefa <> '{SEM_PAGAR}') AS chamadas, COALESCE(SUM(itens) FILTER (WHERE tarefa = '{SEM_PAGAR}'), 0) AS sem_pagar, COUNT(*) FILTER (WHERE estado = 'falhou') AS falharam, "
        "COALESCE(SUM(tokens_entrada), 0) AS tokens_entrada, COALESCE(SUM(tokens_saida), 0) AS tokens_saida, "
        "COALESCE(SUM(tokens_cache_lidos), 0) AS tokens_cache_lidos, COALESCE(SUM(tokens_cache_escritos), 0) AS tokens_cache_escritos, "
        "COALESCE(SUM(custo_usd), 0) AS custo_usd"
    )

    def linhas(sql: str, valores: list) -> list[dict]:
        return [dict(l) for l in con.execute(sql, valores).fetchall()]

    saida: dict[str, Any] = {"desde": desde, "ate": ate, "passo": passo, "tipo": tipo, "modelo": modelo}
    saida["total"] = linhas(f"SELECT {soma} FROM chamada_de_ia {filtro}", filtrados)[0]
    for nome, coluna in AGRUPAMENTOS.items():
        saida[f"por_{nome}"] = linhas(
            f"SELECT {coluna}, {soma} FROM chamada_de_ia {filtro} GROUP BY {coluna} ORDER BY SUM(custo_usd) DESC, {coluna}", filtrados)
    saida["por_linha"] = linhas(
        f"SELECT passo, COALESCE(documento, '{SEM_DOCUMENTO}') AS documento, tipo, modelo, {soma} FROM chamada_de_ia {filtro} "
        f"GROUP BY passo, COALESCE(documento, '{SEM_DOCUMENTO}'), tipo, modelo "
        f"ORDER BY SUM(custo_usd) DESC, passo, 2, tipo, modelo", filtrados)
    saida["por_linha_dia"] = linhas(  # o custo de cada linha em cada dia: a tela multiplica pelo dólar do dia (contato/cotacao_dolar.py)
        f"SELECT substr(inicio, 1, 10) AS dia, passo, COALESCE(documento, '{SEM_DOCUMENTO}') AS documento, tipo, modelo, "
        f"COALESCE(SUM(custo_usd), 0) AS custo_usd FROM chamada_de_ia {filtro} AND tarefa <> '{SEM_PAGAR}' "
        f"GROUP BY substr(inicio, 1, 10), passo, COALESCE(documento, '{SEM_DOCUMENTO}'), tipo, modelo ORDER BY 1, passo, 3, tipo, modelo", filtrados)
    saida["opcoes"] = {
        "passos": [l["passo"] for l in linhas(f"SELECT DISTINCT passo FROM chamada_de_ia {base} ORDER BY passo", parametros)],
        "tipos": [l["tipo"] for l in linhas(f"SELECT DISTINCT tipo FROM chamada_de_ia {base} ORDER BY tipo", parametros)],
        "modelos": [l["modelo"] for l in linhas(f"SELECT DISTINCT modelo FROM chamada_de_ia {base} ORDER BY modelo", parametros)],
    }
    return saida


class RegistroDoPiloto:
    """O Registro de contato/registro.py gravando em chamada_de_ia, para o passo e o documento dados.

    `tipos` diz o tipo de cada tarefa (modelo.tipos_das_tarefas). Tarefa sem tipo é recusada antes da gravação, porque o
    relatório não separa o que não tem tipo."""

    def __init__(self, con: db.Conexao, *, passo: str, documento: str | None, tipos: Mapping[str, str]):
        self.con = con
        self.passo = passo
        self.documento = documento
        self.tipos = dict(tipos)
        validar_contexto(passo, documento, "leitura")

    def _com_contexto(self, campos: Mapping[str, Any]) -> dict[str, Any]:
        tipo = self.tipos.get(campos.get("tarefa"))
        if tipo is None:
            raise PedidoInvalido(f"a tarefa {campos.get('tarefa')!r} nao tem tipo na configuracao da instancia")
        return {**campos, "passo": self.passo, "documento": self.documento, "tipo": tipo}

    def ping(self) -> None:
        registro_runs.ping(self.con)

    def gasto_hoje(self) -> float:
        return gasto_hoje(self.con)

    def gravar(self, **campos: Any) -> str:
        return gravar(self.con, self._com_contexto(campos))

    def ler(self, run_id: str) -> dict | None:
        return ler(self.con, run_id)


class RegistroDoPilotoPelaLambda(RegistroDoPiloto):
    """O mesmo registro pela Lambda do banco do piloto (contato/lambdas/compras_banco.py), para quem roda fora da VPC."""

    def __init__(self, funcao: str, *, passo: str, documento: str | None, tipos: Mapping[str, str], api: Any = None):
        self.con = None  # type: ignore[assignment]
        self.passo, self.documento, self.tipos = passo, documento, dict(tipos)
        self.funcao, self.api = funcao, api
        validar_contexto(passo, documento, "leitura")

    def _op(self, op: str, **argumentos: Any) -> Any:
        try:
            dados = nuvem.invocar(self.funcao, {"op": op, **argumentos}, api=self.api)
        except nuvem.NuvemErro as erro:
            raise RegistroErro(f"{op}: {erro}") from None
        if not isinstance(dados, dict) or dados.get("ok") is not True:
            motivo = dados.get("erro") if isinstance(dados, dict) else dados
            raise RegistroErro(f"{op} recusado por {self.funcao}: {para_o_log(motivo)[:300]}")
        return dados.get("resultado")

    def ping(self) -> None:
        self._op("ping")

    def gasto_hoje(self) -> float:
        return float(self._op("chamadas_de_ia.gasto_hoje"))

    def gravar(self, **campos: Any) -> str:
        validar_gravacao(self._com_contexto(campos))  # recusa aqui, antes de pagar uma invocação
        return str(self._op("chamadas_de_ia.gravar", **self._com_contexto(campos)))

    def ler(self, run_id: str) -> dict | None:
        registro_runs._run_id("run_id", run_id)
        return self._op("chamadas_de_ia.ler", run_id=run_id)
