"""O registro de cada chamada de IA do piloto de compras: o que o relatório de custo da tela lê.

Entrada: os mesmos campos que contato/modelo.py já entrega a todo registro (tarefa, modelo, tokens, custo, lote, itens,
hora de início, estado e erro), mais o contexto que só o piloto tem: o passo do processo, o documento e o tipo da tarefa.
Processamento: RegistroDoPiloto tem a mesma cara do Registro de contato/registro.py, então `modelo.chamar(..., registro=)`
grava aqui sem mudar uma linha do gateway. O passo e o documento vêm de quem chama, e o tipo (leitura, redacao ou
conferencia) vem da tarefa, escrita na configuração da instância em [modelo.tarefas.<nome>] (modelo.tarefas_da_instancia).
Saída: uma linha em chamada_de_ia por chamada (as que falharam também, com o que gastaram até ali), o gasto do dia (que o teto
diário da instância lê) e o relatório de custo por tipo, por modelo e por passo.

Nada aqui leva o nome de uma cidade ou de um órgão: o documento é um texto livre que o sistema escolhe (o identificador
do arquivo lido, por exemplo), e a cidade é dado do cadastro.

A tabela chamada_de_ia nasce na migração 0002 do banco do piloto (contato/migracoes_compras/0002_chamada_de_ia.sql), e
as quatro operações chamadas_de_ia.* ficam na função do banco do piloto (contato/lambdas/compras_banco.py). O banco da
captação (contato/lambdas/banco.py) não conhece esta tabela.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Mapping
from typing import Any

import psycopg

from contato import db, nuvem
from contato import registro as registro_runs
from contato.aviso_de_lentidao import DA_IA, FALHOU, PASSOU_DO_CUSTO
from contato.registro import PedidoInvalido, RegistroErro
from contato.porta_do_cpf import para_o_log, texto_sem_cpf
from contato.respostas_guardadas import SEM_PAGAR

TIPOS = ("leitura", "redacao", "conferencia")
PADRAO_PASSO = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
TAMANHO_MAXIMO_DOCUMENTO = 200
LINHAS_POR_IDA = 200

ARQUIVO_DA_MIGRACAO = "0002_chamada_de_ia.sql"  # em contato/migracoes_compras/, a pasta do banco do piloto

COLUNAS_LIDAS = (
    "passo", "documento", "tipo", "tarefa", "modelo", "lote", "itens", "tokens_entrada", "tokens_saida",
    "tokens_cache_lidos", "tokens_cache_escritos", "custo_usd", "estado", "inicio", "fim", "erro",
)
PADRAO_DIA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Linha de prova: a prova na nuvem grava uma chamada simulada (passo "simulacao_...") para provar a gravação, e não existe
# operação para apagar linha. O gasto do dia e o relatório de custo, que o cliente vê, não somam essas linhas. O ler as devolve.
PREFIXO_DE_SIMULACAO = "simulacao_"
TETO_DA_CONSULTA_USD = 0.01    # Ramon, 22/12/2026: "Uma consulta de servidor não pode custar mais do que 1 centavo de dólar para ser feito com qualidade."
# as partes em que um envio é uma consulta. A pesquisa de preços (vários itens num envio), o redator e a leitura da noite não têm esse teto por envio
CONSULTAS = frozenset({"novo_pedido", "compras_parecidas", "compras_de_outros_orgaos"})
# {o campo que chega de carga_mapa/rodada.py: a coluna da migração 0080}. Nenhuma operação daqui devolve estas colunas
COLUNAS_DO_RASTRO = {"instrucao": "versao_da_instrucao", "pergunta": "resumo_do_que_a_ia_recebeu", "recebeu": "o_que_a_ia_recebeu", "respondeu": "o_que_a_ia_respondeu"}
_rastro_pronto = False         # se a migração 0080 já rodou. Só o sim fica guardado, e a cópia que nasceu antes dela pergunta de novo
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
    contexto = {"passo", "documento", "tipo", "rastro"}
    if campos.get("run_id") is not None:
        raise PedidoInvalido("chamada_de_ia grava uma linha por chamada, e run_id (somar num job) nao vale aqui")
    base = registro_runs.validar_gravacao({k: v for k, v in campos.items() if k not in contexto and k != "run_id"})
    passo, documento, tipo = validar_contexto(campos.get("passo"), campos.get("documento"), campos.get("tipo"))
    return {**base, "passo": passo, "documento": documento, "tipo": tipo, "rastro": _rastro(campos.get("rastro"))}


def _rastro(veio: Any) -> dict[str, str]:
    """{coluna: texto} do que a IA recebeu e respondeu, sem CPF e sem o que o banco não aceita. O rastro estranho fica vazio, e a linha do custo entra do mesmo jeito."""
    try:
        return {coluna: texto_sem_cpf(veio[campo]).replace("\x00", "").encode("utf-8", "replace").decode("utf-8")
                for campo, coluna in COLUNAS_DO_RASTRO.items() if veio.get(campo)} if veio else {}
    except Exception:  # noqa: BLE001
        return {}


def _tem_as_colunas(con: db.Conexao) -> bool:
    global _rastro_pronto
    _rastro_pronto = _rastro_pronto or bool(con.execute(
        "SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('chamada_de_ia') AND attname = 'o_que_a_ia_respondeu' AND NOT attisdropped").fetchone())
    return _rastro_pronto


def gravar(con: db.Conexao, campos: Mapping[str, Any]) -> str:
    """Uma linha em chamada_de_ia. O run_id vem de quem chama (novo_run_id), e repetir a gravação não duplica o custo."""
    p = validar_gravacao(campos)
    with db.escrever(con):
        novo, entrou = _inserir(con, p)
    if entrou:
        _avisar([p])
    return novo


def _avisar(gravadas: list[dict[str, Any]]) -> None:
    """Uma linha curta no registro da função para cada chamada que falhou e para a consulta que passou do teto de custo. Quem lê é o e-mail (contato/aviso_de_lentidao.py).
    Ela leva só a parte, a hora e o estado: nem o documento, nem o texto do erro. A linha que não sai não atrapalha ninguém, porque a chamada já está gravada."""
    try:
        reais = [p for p in gravadas if not p["passo"].startswith(PREFIXO_DE_SIMULACAO)]
        linhas = [{"passo": p["passo"], "tarefa": p["tarefa"], "hora": p["inicio"], "estado": FALHOU} for p in reais if p["estado"] == "falhou"]
        for passo, documento in dict.fromkeys((p["passo"], p["documento"]) for p in reais if p["passo"] in CONSULTAS):
            dela = [p for p in reais if (p["passo"], p["documento"]) == (passo, documento)]
            if (custo := math.fsum(p["custo"] for p in dela)) > TETO_DA_CONSULTA_USD:
                cara = max(dela, key=lambda p: p["custo"])
                linhas.append({"passo": passo, "tarefa": cara["tarefa"], "hora": cara["inicio"], "estado": PASSOU_DO_CUSTO, "usd": round(custo, 5)})
        for linha in linhas:
            print(f"{DA_IA} {json.dumps(linha)}", flush=True)
    except Exception:  # noqa: BLE001 - o aviso nunca derruba a gravação nem a tela
        pass


def _inserir(con: db.Conexao, p: Mapping[str, Any]) -> tuple[str, bool]:
    """O número da linha, e se ela entrou agora. A repetida não entra, e não avisa de novo. O rastro entra junto depois da migração 0080. Se ele falhar, a linha entra sem ele."""
    global _rastro_pronto
    if p.get("rastro") and _tem_as_colunas(con):
        try:
            with db.escrever(con):
                return _por_a_linha(con, p, p["rastro"])
        except psycopg.Error as erro:
            _rastro_pronto = False
            print(json.dumps({"rastro_sem_registro": type(erro).__name__}), flush=True)
    return _por_a_linha(con, p, {})


def _por_a_linha(con: db.Conexao, p: Mapping[str, Any], rastro: Mapping[str, str]) -> tuple[str, bool]:
    uso, novo = p["uso"], p["novo_run_id"] or registro_runs.novo_run_id()
    feito = con.execute(
        "INSERT INTO chamada_de_ia (run_id, inicio, fim, passo, documento, tipo, tarefa, modelo, lote, itens, tokens_entrada, "
        f"tokens_saida, tokens_cache_lidos, tokens_cache_escritos, custo_usd, estado, erro{''.join(f', {c}' for c in rastro)}) "
        f"VALUES ({', '.join(['%s'] * (17 + len(rastro)))}) ON CONFLICT (run_id) DO NOTHING",
        (
            novo, p["inicio"], db.agora_iso(), p["passo"], p["documento"], p["tipo"], p["tarefa"], p["modelo"],
            int(p["lote"]), p["itens"], uso["entrada"], uso["saida"], uso["cache_lidos"], uso["cache_escritos"],
            p["custo"], p["estado"], p["erro"], *rastro.values(),
        ),
    )
    return novo, feito.rowcount > 0


def gravar_varias(con: db.Conexao, linhas: Any) -> dict[str, int]:
    """As linhas que carga_mapa/rodada.py juntou num pedido, numa transação só. Linha fora da regra não segura as outras: ela é contada em recusadas, e o motivo sai no registro da
    função. A repetida (a nuvem pode entregar o pedido duas vezes) não entra de novo, pelo número que ela traz da anotação."""
    if not isinstance(linhas, list) or not 1 <= len(linhas) <= LINHAS_POR_IDA or not all(isinstance(l, dict) for l in linhas):
        raise PedidoInvalido(f"chamadas_de_ia.gravar_varias recebe de 1 a {LINHAS_POR_IDA} linhas")
    boas, motivos = [], []
    for linha in linhas:
        try:
            boas.append(validar_gravacao(linha))
        except (PedidoInvalido, TypeError, ValueError) as erro:
            motivos.append(para_o_log(erro)[:200])
    if motivos:
        print(json.dumps({"custo_recusado": len(motivos), "motivo": motivos[0]}, ensure_ascii=False), flush=True)
    with db.escrever(con):
        novas = [p for p in boas if _inserir(con, p)[1]]
    _avisar(novas)
    return {"gravadas": len(boas), "recusadas": len(motivos)}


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


TOKENS = ("tokens_entrada", "tokens_saida", "tokens_cache_lidos", "tokens_cache_escritos")
SOMADOS = ("chamadas", "sem_pagar", "falharam", *TOKENS, "custo_usd")


def _somas(grupos: list[dict], campos: tuple[str, ...]) -> dict[str, Any]:
    return {c: math.fsum(g[c] for g in grupos) if c == "custo_usd" else int(sum(g[c] for g in grupos)) for c in campos}


def relatorio(con: db.Conexao, desde: str | None = None, ate: str | None = None, passo: str | None = None,
              tipo: str | None = None, modelo: str | None = None) -> dict:
    """O relatório de custo: quanto custou a leitura e a redação, quantas chamadas foram feitas e em que modelo.

    Entrada: um intervalo de dias opcional (AAAA-MM-DD, os dois extremos incluídos) e, também opcionais, o passo, o tipo
    (leitura, redacao ou conferencia) e o modelo. Linha de simulação (passo "simulacao_...") nunca entra.
    Saída: {"total": {...}, "por_tipo": [...], "por_modelo": [...], "por_passo": [...], "por_linha": [...]}, cada linha com
    chamadas, as que falharam, os tokens e o custo em dólares, da mais cara para a mais barata. "por_linha" tem uma linha por
    passo, documento, tipo e modelo (documento vazio vira "(sem documento)"), e a soma das linhas é o total. Chamada que
    falhou entra com o que gastou até ali, que pode ser zero. "opcoes" traz os passos, tipos e modelos que existem no período, para os filtros da tela."""
    desde, ate = _dia("desde", desde), _dia("ate", ate)
    passo, tipo, modelo = (_filtro_de_texto("passo", passo), _filtro_de_texto("tipo", tipo, TIPOS), _filtro_de_texto("modelo", modelo))
    base, parametros = "WHERE " + SEM_SIMULACAO, []
    if desde is not None:
        base += " AND substr(inicio, 1, 10) >= %s"
        parametros.append(desde)
    if ate is not None:
        base += " AND substr(inicio, 1, 10) <= %s"
        parametros.append(ate)
    # uma leitura só da tabela, já somada por dia, passo, documento, tipo e modelo. O resto sai dessas linhas: com 200 mil chamadas, as nove somas no banco passavam de 1 segundo
    grupos = [dict(l) for l in con.execute(
        f"SELECT substr(inicio, 1, 10) AS dia, passo, COALESCE(documento, '{SEM_DOCUMENTO}') AS documento, tipo, modelo, "
        f"COUNT(*) FILTER (WHERE tarefa <> '{SEM_PAGAR}') AS chamadas, COALESCE(SUM(itens) FILTER (WHERE tarefa = '{SEM_PAGAR}'), 0) AS sem_pagar, COUNT(*) FILTER (WHERE estado = 'falhou') AS falharam, " + ", ".join(f"SUM({c}) AS {c}" for c in (*TOKENS, "custo_usd"))
        + f" FROM chamada_de_ia {base} GROUP BY 1, 2, 3, 4, 5", parametros).fetchall()]
    escolhidos = [g for g in grupos if all(valor is None or g[coluna] == valor for coluna, valor in (("passo", passo), ("tipo", tipo), ("modelo", modelo)))]

    def somar(colunas: tuple[str, ...], ordem: Callable[[dict], Any], campos: tuple[str, ...] = SOMADOS, de: list[dict] | None = None) -> list[dict]:
        juntas: dict[tuple, list[dict]] = {}
        for g in escolhidos if de is None else de:
            juntas.setdefault(tuple(g[c] for c in colunas), []).append(g)
        return sorted(({**dict(zip(colunas, chave, strict=True)), **_somas(gs, campos)} for chave, gs in juntas.items()), key=ordem)

    saida: dict[str, Any] = {"desde": desde, "ate": ate, "passo": passo, "tipo": tipo, "modelo": modelo, "total": _somas(escolhidos, SOMADOS)}
    for nome, coluna in AGRUPAMENTOS.items():
        saida[f"por_{nome}"] = somar((coluna,), lambda l, coluna=coluna: (-l["custo_usd"], l[coluna]))
    linha = ("passo", "documento", "tipo", "modelo")
    saida["por_linha"] = somar(linha, lambda l: (-l["custo_usd"], *(l[c] for c in linha)))
    # o custo de cada linha em cada dia: a tela multiplica pelo dólar do dia (contato/cotacao_dolar.py)
    saida["por_linha_dia"] = somar(("dia", *linha), lambda l: tuple(l[c] for c in ("dia", *linha)), ("custo_usd",), [g for g in escolhidos if g["chamadas"]])
    saida["opcoes"] = {plural: sorted({g[coluna] for g in grupos}) for plural, coluna in (("passos", "passo"), ("tipos", "tipo"), ("modelos", "modelo"))}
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
