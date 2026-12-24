#!/usr/bin/env python3
"""A lista dos programas agendados, lida da própria declaração da nuvem (Decisão 231, 24/12/2026).

Para que serve: a conferência diária dos programas agendados (contato/agendados.py) precisa saber quais programas têm horário. Uma lista à mão
deixaria o programa novo de fora, então a lista sai dos mesmos arquivos que criam os programas.
Entrada: os .tf de carga_mapa/terraform, os fluxos do Airflow sem servidor de carga_mapa/fluxos e o nome das variáveis que a publicação passa ao
plano (.github/workflows/publica.yml).
O que acontece: um leitor pequeno do HCL (a linguagem do Terraform) faz as contas de que um relógio precisa: variável, local, condição, texto com
${}, for, jsonencode e templatefile. O que só a nuvem sabe (um ARN, o número da conta) fica com o próprio nome. O que ele não sabe ler levanta
NaoSeiLer com o nome do recurso: o teste reprova a PR, e a montagem do pacote para, em vez de um programa ficar de fora calado.
Saída: uma lista em JSON, um item por relógio, na ordem do nome. Todo item tem nome, recurso (o endereço no Terraform), descricao, horario, fuso e
ligado (falso no relógio que uma variável do Terraform desliga). O relógio de função tem também funcao e evento, e paradas quando a função tem uma
variável de ambiente com o nome acabado em HORAS_PARADAS (as horas de Brasília em que ela para de propósito). O de contêiner tem conteiner. O fluxo
tem chama (as funções e os programas que ele começa) e sem_esperar (os que ele sobe sem esperar o fim).
Quem chama: scripts/aws/montar_pacote_lambda.sh compras, que põe a lista no pacote como contato/agendados.json, e os testes.
Como se prova: tests/test_lista_dos_agendados.py.

Uso:  python3 scripts/aws/lista_dos_agendados.py [pasta do repositório]
"""
from __future__ import annotations

import functools
import hashlib
import json
import re
import sys
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple

RAIZ = Path(__file__).resolve().parents[2]
# O único relógio que nasceu fora do Terraform está escrito neste local de confere_agendados.tf.
LOCAL_DE_FORA = "relogios_de_fora_do_terraform"
CAMPOS_DE_HORARIO = {"schedule", "schedule_expression"}


class NaoSeiLer(ValueError):
    """Um pedaço da declaração que este programa não sabe ler. A mensagem diz qual."""


class DaNuvem(str):
    """Um valor que só a nuvem sabe (um ARN, o número da conta): fica o nome dele na declaração."""


# ---------- os pedaços do texto ----------

class Pedaco(NamedTuple):
    tipo: str      # linha, texto, heredoc, numero, nome ou sinal
    valor: Any     # no texto, a lista das partes: texto puro, e a lista de pedaços de cada ${}
    inicio: int
    fim: int


_PEDACO = re.compile(r"""
    (?P<nada>[ \t\r]+|\#[^\n]*|//[^\n]*|/\*.*?\*/)
  | (?P<linha>\n)
  | (?P<heredoc><<-?(?P<marca>\w+)\n.*?\n[ \t]*(?P=marca)(?=\s))
  | (?P<numero>\d+(?:\.\d+)?)
  | (?P<nome>[A-Za-z_][\w-]*)
  | (?P<sinal>=>|==|!=|<=|>=|&&|\|\||[{}()\[\],.:?=<>!+\-*/%])
""", re.VERBOSE | re.DOTALL)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}


def _pedacos(fonte: str) -> list[Pedaco]:
    achados, i = [], 0
    while i < len(fonte):
        if fonte[i] == '"':
            partes, fim = _texto(fonte, i + 1, '"')
            achados.append(Pedaco("texto", partes, i, fim))
        else:
            achado = _PEDACO.match(fonte, i)
            if achado is None:
                raise NaoSeiLer(f"não sei ler {fonte[i:i + 40]!r}")
            fim = achado.end()
            if achado.lastgroup != "nada":
                achados.append(Pedaco(achado.lastgroup, achado.group(), i, fim))
        i = fim
    return achados


def _texto(fonte: str, i: int, aspas: str | None) -> tuple[list, int]:
    """As partes de um texto a partir de i, e onde ele acaba. Sem aspas é um arquivo de modelo inteiro (templatefile)."""
    partes: list = []
    atual: list[str] = []
    while i < len(fonte) and fonte[i] != aspas:
        if aspas and fonte[i] == "\\":
            atual.append(_ESCAPES.get(fonte[i + 1], fonte[i + 1]))
            i += 2
        elif fonte.startswith("$${", i):
            atual.append("${")
            i += 3
        elif fonte.startswith("${", i):
            fim = _fim_da_chave(fonte, i + 2)
            partes += ["".join(atual), _pedacos(fonte[i + 2:fim])]
            atual, i = [], fim + 1
        else:
            atual.append(fonte[i])
            i += 1
    return [*partes, "".join(atual)], i + 1


def _fim_da_chave(fonte: str, i: int) -> int:
    fundo = 1
    while i < len(fonte):
        if fonte[i] == '"':
            i = _texto(fonte, i + 1, '"')[1]
            continue
        fundo += {"{": 1, "}": -1}.get(fonte[i], 0)
        if not fundo:
            return i
        i += 1
    raise NaoSeiLer("um ${ sem o fim dele")


# ---------- os blocos ----------

class Bloco:
    """Um bloco do Terraform (resource, variable, locals, target), com os atributos ainda sem conta feita."""

    def __init__(self, tipo: str, rotulos: list[str]):
        self.tipo, self.rotulos = tipo, rotulos
        self.atributos: dict[str, list[Pedaco]] = {}
        self.blocos: list[Bloco] = []

    @property
    def endereco(self) -> str:
        return ".".join(self.rotulos) or self.tipo

    def dentro(self, tipo: str) -> Bloco:
        for bloco in self.blocos:
            if bloco.tipo == tipo:
                return bloco
        raise NaoSeiLer(f"{self.endereco} não tem o bloco {tipo}")

    def tem_horario(self) -> bool:
        return bool(CAMPOS_DE_HORARIO & set(self.atributos)) or any(b.tem_horario() for b in self.blocos)


def _ler_corpo(pedacos: list[Pedaco], i: int, dono: Bloco) -> int:
    """Põe no dono os atributos e os blocos a partir de i, até a chave que o fecha. Devolve a posição seguinte."""
    while i < len(pedacos):
        p = pedacos[i]
        if p.tipo == "sinal" and p.valor == "}":
            return i + 1
        if p.tipo != "nome":
            i += 1
            continue
        i, rotulos = i + 1, []
        while pedacos[i].tipo in ("texto", "nome"):
            rotulos.append("".join(pedacos[i].valor))
            i += 1
        if pedacos[i].valor == "{":
            filho = Bloco(p.valor, rotulos)
            dono.blocos.append(filho)
            i = _ler_corpo(pedacos, i + 1, filho)
        elif pedacos[i].valor == "=":
            i, conta = _ler_conta(pedacos, i + 1)
            dono.atributos[p.valor] = conta
        else:
            raise NaoSeiLer(f"{dono.endereco}: não sei ler o que vem depois de {p.valor}")
    return i


def _ler_conta(pedacos: list[Pedaco], i: int) -> tuple[int, list[Pedaco]]:
    """A conta de um atributo: vai até o fim da linha, ou até o fim dos parênteses, colchetes e chaves que ela abriu."""
    conta, fundo = [], 0
    while i < len(pedacos):
        p = pedacos[i]
        if p.tipo == "sinal":
            fundo += (p.valor in ("(", "[", "{")) - (p.valor in (")", "]", "}"))
            if fundo < 0:
                break
        if p.tipo == "linha" and not fundo:
            break
        if p.tipo != "linha":
            conta.append(p)
        i += 1
    return i, conta


# ---------- as contas ----------

Conta = Callable[[dict], Any]   # recebe o que vale ali (each, count e os nomes do for) e devolve o valor
_ORDEM = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, ">": 4, "<=": 4, ">=": 4, "+": 5, "-": 5, "*": 6, "/": 6, "%": 6}
_SINAIS: dict[str, Callable[[Conta, Conta, dict], Any]] = {
    "||": lambda a, b, e: a(e) or b(e), "&&": lambda a, b, e: a(e) and b(e),
    "==": lambda a, b, e: a(e) == b(e), "!=": lambda a, b, e: a(e) != b(e),
    "<": lambda a, b, e: a(e) < b(e), ">": lambda a, b, e: a(e) > b(e),
    "<=": lambda a, b, e: a(e) <= b(e), ">=": lambda a, b, e: a(e) >= b(e),
    "+": lambda a, b, e: a(e) + b(e), "-": lambda a, b, e: a(e) - b(e),
    "*": lambda a, b, e: a(e) * b(e), "/": lambda a, b, e: a(e) / b(e), "%": lambda a, b, e: a(e) % b(e),
}
_FIXOS = {"true": True, "false": False, "null": None}


def _em_texto(valor: Any) -> str:
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, (str, int, float)):
        return str(valor)
    raise NaoSeiLer(f"não sei pôr {valor!r} dentro de um texto")


class _Leitor:
    """Transforma os pedaços de uma conta numa função que faz a conta."""

    def __init__(self, pedacos: list[Pedaco], nuvem: Declaracao):
        self.pedacos = [p for p in pedacos if p.tipo != "linha"]
        self.i, self.nuvem = 0, nuvem

    def ve(self, valor: str) -> bool:
        return self.i < len(self.pedacos) and self.pedacos[self.i].tipo in ("sinal", "nome") and self.pedacos[self.i].valor == valor

    def toma(self, valor: str) -> bool:
        achou = self.ve(valor)
        self.i += achou
        return achou

    def exige(self, valor: str) -> None:
        if not self.toma(valor):
            raise NaoSeiLer(f"faltou {valor!r} na conta")

    def proximo(self) -> Pedaco:
        if self.i >= len(self.pedacos):
            raise NaoSeiLer("a conta acabou no meio")
        self.i += 1
        return self.pedacos[self.i - 1]

    def inteira(self) -> Conta:
        conta = self.condicao()
        if self.i != len(self.pedacos):
            raise NaoSeiLer(f"sobrou {self.pedacos[self.i].valor!r} na conta")
        return conta

    def condicao(self) -> Conta:
        teste = self.com_sinal(1)
        if not self.toma("?"):
            return teste
        sim = self.condicao()
        self.exige(":")
        nao = self.condicao()
        return lambda e: sim(e) if teste(e) else nao(e)

    def com_sinal(self, minimo: int) -> Conta:
        esquerda = self.valor()
        while self.i < len(self.pedacos) and self.pedacos[self.i].tipo == "sinal" and _ORDEM.get(self.pedacos[self.i].valor, 0) >= minimo:
            sinal = self.proximo().valor
            esquerda = functools.partial(_SINAIS[sinal], esquerda, self.com_sinal(_ORDEM[sinal] + 1))
        return esquerda

    def valor(self) -> Conta:
        p = self.proximo()
        if p.tipo == "numero":
            numero = float(p.valor) if "." in p.valor else int(p.valor)
            return lambda e: numero
        if p.tipo == "texto":
            return self.nuvem.modelo(p.valor)
        if p.tipo == "nome":
            return self.nome(p)
        if p.valor == "!":
            negada = self.valor()
            return lambda e: not negada(e)
        if p.valor == "(":
            conta = self.condicao()
            self.exige(")")
            return conta
        if p.valor == "[":
            return self.lista()
        if p.valor == "{":
            return self.objeto()
        raise NaoSeiLer(f"não sei ler {p.valor!r} numa conta")

    def nome(self, p: Pedaco) -> Conta:
        if p.valor in _FIXOS:
            return lambda e: _FIXOS[p.valor]
        if self.ve("(") and self.pedacos[self.i].inicio == p.fim:
            self.i += 1
            pedidos = self.itens(")")
            return lambda e: self.nuvem.funcao(p.valor, [pedido(e) for pedido in pedidos])
        passos: list[Conta] = []
        while True:
            if self.toma("."):
                passos.append(functools.partial(lambda passo, e: passo, self.proximo().valor))
            elif self.toma("["):
                passos.append(self.condicao())
                self.exige("]")
            else:
                return lambda e: self.nuvem.referencia(p.valor, [passo(e) for passo in passos], e)

    def itens(self, fim: str) -> list[Conta]:
        contas = []
        while not self.toma(fim):
            contas.append(self.condicao())
            self.toma(",")
        return contas

    def lista(self) -> Conta:
        if self.toma("for"):
            return self.repeticao("]")
        contas = self.itens("]")
        return lambda e: [conta(e) for conta in contas]

    def objeto(self) -> Conta:
        if self.toma("for"):
            return self.repeticao("}")
        pares: list[tuple[Conta, Conta]] = []
        while not self.toma("}"):
            if self.pedacos[self.i].tipo == "nome":
                chave: Conta = functools.partial(lambda nome, e: nome, self.proximo().valor)
            else:
                chave = self.valor()
            if not self.toma("="):
                self.exige(":")
            pares.append((chave, self.condicao()))
            self.toma(",")
        return lambda e: {chave(e): valor(e) for chave, valor in pares}

    def repeticao(self, fim: str) -> Conta:
        """for nome, arquivo in local.fluxos : nome => arquivo if nome != "x", dentro de chaves ou de colchetes."""
        nomes = [self.proximo().valor]
        if self.toma(","):
            nomes.append(self.proximo().valor)
        self.exige("in")
        colecao = self.condicao()
        self.exige(":")
        primeira = self.condicao()
        segunda = self.condicao() if self.toma("=>") else None
        filtro = self.condicao() if self.toma("if") else None
        self.exige(fim)

        def repete(e: dict) -> Any:
            itens = colecao(e)
            saida = []
            for chave, valor in itens.items() if isinstance(itens, dict) else enumerate(itens):
                dentro = {**e, **dict(zip(nomes, (chave, valor) if len(nomes) == 2 else (valor,)))}
                if filtro is None or filtro(dentro):
                    saida.append((primeira(dentro), segunda(dentro) if segunda else None))
            return dict(saida) if segunda else [item for item, _ in saida]
        return repete


# ---------- a declaração inteira ----------

_FUNCOES: dict[str, Callable[..., Any]] = {
    "jsonencode": lambda valor: json.dumps(valor, ensure_ascii=False), "tostring": _em_texto, "tonumber": int, "toset": list,
    "min": min, "max": max, "lower": str.lower, "upper": str.upper, "concat": lambda *listas: [item for lista in listas for item in lista],
    "merge": lambda *mapas: {chave: valor for mapa in mapas for chave, valor in mapa.items()}, "keys": lambda mapa: sorted(mapa),
    "lookup": lambda mapa, chave, padrao: mapa.get(chave, padrao), "contains": lambda lista, item: item in lista,
    "trimsuffix": lambda texto, fim: texto.removesuffix(fim), "substr": lambda texto, i, n: texto[i:i + n],
    "md5": lambda texto: hashlib.md5(texto.encode("utf-8"), usedforsecurity=False).hexdigest(),
}
_NOME_NO_ARN = {"aws_lambda_function": ("function_name", "arn:aws:lambda:regiao:conta:function:"),
                "aws_ecs_task_definition": ("family", "arn:aws:ecs:regiao:conta:task-definition/")}


class Declaracao:
    """Os .tf de uma pasta. valores troca o padrão das variáveis, como o -var da publicação."""

    def __init__(self, pasta: Path, valores: dict[str, Any] | None = None):
        self.pasta, self.valores = pasta, valores or {}
        self.recursos: dict[tuple[str, str], Bloco] = {}
        self.variaveis: dict[str, Bloco] = {}
        self.locais: dict[str, list[Pedaco]] = {}
        for arquivo in sorted(pasta.glob("*.tf")):
            solto = Bloco(arquivo.name, [])
            _ler_corpo(_pedacos(arquivo.read_text(encoding="utf-8")), 0, solto)
            for bloco in solto.blocos:
                if bloco.tipo == "resource":
                    self.recursos[(bloco.rotulos[0], bloco.rotulos[1])] = bloco
                elif bloco.tipo == "variable":
                    self.variaveis[bloco.rotulos[0]] = bloco
                elif bloco.tipo == "locals":
                    self.locais.update(bloco.atributos)

    def do_tipo(self, tipo: str) -> list[Bloco]:
        return [bloco for (este, _), bloco in self.recursos.items() if este == tipo]

    def conta(self, pedacos: list[Pedaco], escopo: dict | None = None) -> Any:
        return _Leitor(pedacos, self).inteira()(escopo or {})

    def atributo(self, bloco: Bloco, nome: str, escopo: dict, padrao: Any = None) -> Any:
        return self.conta(bloco.atributos[nome], escopo) if nome in bloco.atributos else padrao

    def copias(self, bloco: Bloco) -> Iterator[dict]:
        """O escopo de cada cópia que o Terraform cria do recurso: uma por item do for_each, ou tantas quanto o count disser."""
        if "for_each" in bloco.atributos:
            itens = self.conta(bloco.atributos["for_each"])
            for chave, valor in itens.items() if isinstance(itens, dict) else ((item, item) for item in itens):
                yield {"each": {"key": chave, "value": valor}}
        else:
            for indice in range(self.atributo(bloco, "count", {}, 1)):
                yield {"count": {"index": indice}}

    def modelo(self, partes: list) -> Conta:
        """O texto com cada ${} já com a conta feita."""
        contas = [parte if isinstance(parte, str) else _Leitor(parte, self).inteira() for parte in partes]
        return lambda e: "".join(c if isinstance(c, str) else _em_texto(c(e)) for c in contas)

    def funcao(self, nome: str, pedidos: list) -> Any:
        if nome == "templatefile":
            texto = Path(pedidos[0]).read_text(encoding="utf-8")
            if "%{" in texto:
                raise NaoSeiLer(f"{pedidos[0]} usa %{{, que este programa não sabe ler")
            return self.modelo(_texto(texto, 0, None)[0])(pedidos[1])
        if nome not in _FUNCOES:
            raise NaoSeiLer(f"não conheço a função {nome}")
        return _FUNCOES[nome](*pedidos)

    def referencia(self, raiz: str, passos: list, escopo: dict) -> Any:
        """O valor de var.x, local.x, each.value.x, um nome do for ou um atributo de recurso."""
        if raiz in escopo:
            valor = escopo[raiz]
        elif raiz == "var":
            valor, passos = self.variavel(passos[0]), passos[1:]
        elif raiz == "local":
            if passos[0] not in self.locais:
                raise NaoSeiLer(f"local.{passos[0]} não existe")
            valor, passos = self.conta(self.locais[passos[0]]), passos[1:]
        elif raiz == "path":
            return str(self.pasta)
        elif passos and (raiz, passos[0]) in self.recursos:
            return self.do_recurso(self.recursos[(raiz, passos[0])], passos[1:])
        else:
            return DaNuvem(".".join([raiz, *map(str, passos)]))
        for passo in passos:
            if isinstance(valor, DaNuvem):
                valor = DaNuvem(f"{valor}.{passo}")
            else:
                try:
                    valor = valor[passo]
                except (KeyError, IndexError, TypeError):
                    raise NaoSeiLer(f"{raiz} não tem {passo!r}") from None
        return valor

    def variavel(self, nome: str) -> Any:
        if nome in self.valores:
            return self.valores[nome]
        if nome not in self.variaveis:
            raise NaoSeiLer(f"var.{nome} não existe")
        padrao = self.variaveis[nome].atributos.get("default")
        return DaNuvem(f"var.{nome}") if padrao is None else self.conta(padrao)

    def do_recurso(self, bloco: Bloco, passos: list) -> Any:
        """O atributo de outro recurso, quando a declaração o traz. O ARN de função e de tarefa vem com o nome dela no fim."""
        escopo: dict = {"count": {"index": 0}}
        if "for_each" in bloco.atributos and passos:
            copias = {copia["each"]["key"]: copia for copia in self.copias(bloco)}
            if passos[0] not in copias:
                raise NaoSeiLer(f"{bloco.endereco} não tem a cópia {passos[0]!r}")
            escopo, passos = copias[passos[0]], passos[1:]
        elif passos and isinstance(passos[0], int):
            escopo, passos = {"count": {"index": passos[0]}}, passos[1:]
        if len(passos) == 1 and passos[0] in bloco.atributos:
            return self.conta(bloco.atributos[passos[0]], escopo)
        if passos == ["arn"] and bloco.rotulos[0] in _NOME_NO_ARN:
            campo, comeco = _NOME_NO_ARN[bloco.rotulos[0]]
            return comeco + self.conta(bloco.atributos[campo], escopo)
        return DaNuvem(".".join([bloco.endereco, *map(str, passos)]))


# ---------- os programas agendados ----------

_CHAMA_PYTHON = re.compile(r"python3? -m ([\w.]+)(?: +([\w-]+))?")


def _relogio(nuvem: Declaracao, bloco: Bloco, escopo: dict) -> dict:
    """Um relógio do EventBridge Scheduler, com o que ele chama."""
    item = {
        "nome": nuvem.atributo(bloco, "name", escopo),
        "recurso": bloco.endereco,
        "descricao": nuvem.atributo(bloco, "description", escopo, ""),
        "horario": nuvem.atributo(bloco, "schedule_expression", escopo),
        "fuso": nuvem.atributo(bloco, "schedule_expression_timezone", escopo, "UTC"),
        "ligado": nuvem.atributo(bloco, "state", escopo, "ENABLED") == "ENABLED",
    }
    alvo = bloco.dentro("target")
    arn = nuvem.atributo(alvo, "arn", escopo)
    if ":function:" in arn:
        funcao = arn.split(":")[-1]
        return {**item, "funcao": funcao, "evento": json.loads(nuvem.atributo(alvo, "input", escopo, "{}")), **_horas_paradas(nuvem, funcao)}
    if arn.startswith("aws_ecs_cluster."):
        tarefa = nuvem.atributo(alvo.dentro("ecs_parameters"), "task_definition_arn", escopo)
        return {**item, "conteiner": tarefa.split("/")[-1]}
    raise NaoSeiLer(f"ele chama {arn}, e a conferência não sabe achar a rodada desse tipo de alvo")


def _horas_paradas(nuvem: Declaracao, funcao: str) -> dict:
    """{"paradas": [6, 12]} na função que não trabalha das 6 às 12 de Brasília. A rodada dessas horas sai certa sem fazer nada."""
    for bloco in nuvem.do_tipo("aws_lambda_function"):
        ambiente = next((b.atributos.get("variables", []) for b in bloco.blocos if b.tipo == "environment"), [])
        nome = next((p.valor for p in ambiente if p.tipo == "nome" and p.valor.endswith("HORAS_PARADAS")), None)
        if nome is None or nuvem.atributo(bloco, "function_name", {"count": {"index": 0}}) != funcao:
            continue
        horas = nuvem.conta(ambiente)[nome].strip()
        if not horas:   # vazio é a função que não para
            return {}
        de, ate = map(int, horas.split("-")) if re.fullmatch(r"\d+-\d+", horas) else (0, 0)
        if not 0 <= de < ate <= 24 or ate - de == 24:
            raise NaoSeiLer(f"não sei ler as horas paradas {horas!r} de {nome}")
        return {"paradas": [de, ate]}
    return {}


def _programas_do_comando(comando: list[str]) -> list[str]:
    """Os programas que um comando de contêiner roda, pelo nome que cada um grava no registro de rodada."""
    from carga_mapa import fontes  # só a biblioteca padrão: diz quais programas a varredura de cada fonte chama

    programas = []
    for modulo, fonte in _CHAMA_PYTHON.findall(" ".join(comando)):
        if modulo != "carga_mapa.fontes":
            programas.append(modulo)
        elif fonte in fontes.NO_REGISTRO:   # a varredura inteira tem uma linha, certa só quando nenhum comando dela falhou
            programas.append(fontes.NO_REGISTRO[fonte])
        elif fonte in fontes.FONTES:
            programas += [c[2] for c in fontes.comandos(fonte, "", date.today(), ("MG",)) if c[2].startswith("contato.jobs.")]
    return [programa.rsplit(".", 1)[-1] for programa in dict.fromkeys(programas)]


def _fluxo(nuvem: Declaracao, bloco: Bloco, escopo: dict) -> dict:
    """Um fluxo do Airflow sem servidor. O horário e as tarefas estão no arquivo que o Terraform manda ao S3."""
    chave = nuvem.atributo(bloco, "definition_s3_location", escopo)["object_key"]
    textos = [nuvem.atributo(objeto, "content", copia) for objeto in nuvem.do_tipo("aws_s3_object") for copia in nuvem.copias(objeto)
              if nuvem.atributo(objeto, "key", copia) == chave]
    if len(textos) != 1:
        raise NaoSeiLer(f"achei {len(textos)} arquivos para {chave}")
    horario = re.search(r"^  schedule: *((?:cron|rate)\(.+\)) *$", textos[0], re.MULTILINE)
    if horario is None or "\n  tasks:\n" not in textos[0]:
        raise NaoSeiLer(f"não achei o horário ou as tarefas em {chave}")
    chama: list[str] = []
    sem_esperar: list[str] = []
    for tarefa in re.split(r"^    (?=\w+: *$)", textos[0].split("\n  tasks:\n")[1], flags=re.MULTILINE):
        programas = re.findall(r"^ +function_name: *(\S+)", tarefa, re.MULTILINE)
        comandos = re.findall(r"^ +command: *(\[.+\]) *$", tarefa, re.MULTILINE)
        if len(programas) + len(comandos) != len(re.findall(r"^ +(?:function_name|command):", tarefa, re.MULTILINE)):
            raise NaoSeiLer(f"em {chave} há uma tarefa com o comando ou a função em outra forma: {tarefa[:40]!r}")
        for comando in comandos:
            programas += _programas_do_comando(json.loads(comando))
        chama += programas
        if re.search(r"^ +wait_for_completion: *false *$", tarefa, re.MULTILINE):
            sem_esperar += programas
    return {
        "nome": nuvem.atributo(bloco, "name", escopo), "recurso": bloco.endereco, "descricao": nuvem.atributo(bloco, "description", escopo, ""),
        "horario": horario.group(1), "fuso": "UTC", "ligado": True, "chama": list(dict.fromkeys(chama)), "sem_esperar": list(dict.fromkeys(sem_esperar)),
    }


_TIPOS = {"aws_scheduler_schedule": _relogio, "awscc_mwaaserverless_workflow": _fluxo}


def da_publicacao(raiz: Path) -> dict[str, str]:
    """As variáveis que a publicação passa ao plano. O endereço de cada imagem é uma delas, e sem ele o Terraform não cria os relógios que
    dependem da imagem."""
    nomes = re.findall(r'-var "(\w+)=', (raiz / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8"))
    if not nomes:
        raise NaoSeiLer("não achei nenhum -var no plano da publicação")
    return dict.fromkeys(nomes, "no-ar")


def agendados(raiz: Path = RAIZ) -> list[dict]:
    """Todos os programas agendados da declaração, na ordem do nome. O que o Terraform não cria (count 0) sai como desligado."""
    if str(raiz) not in sys.path:
        sys.path.insert(0, str(raiz))
    nuvem = Declaracao(raiz / "carga_mapa" / "terraform", da_publicacao(raiz))
    lista = [{"nome": nome, "recurso": f"local.{LOCAL_DE_FORA}", "ligado": True, **dados}
             for nome, dados in (nuvem.conta(nuvem.locais[LOCAL_DE_FORA]) if LOCAL_DE_FORA in nuvem.locais else {}).items()]
    for (tipo, _), bloco in nuvem.recursos.items():
        try:
            if tipo in _TIPOS:
                copias = list(nuvem.copias(bloco))
                itens = [_TIPOS[tipo](nuvem, bloco, escopo) for escopo in copias or [{"count": {"index": 0}}]]
                lista += itens if copias else [{**item, "ligado": False} for item in itens]
            elif bloco.tem_horario():
                raise NaoSeiLer("ele tem horário, e a conferência não conhece esse tipo de relógio")
        except NaoSeiLer as erro:
            raise NaoSeiLer(f"{bloco.endereco}: {erro}") from None
    nomes = [item["nome"] for item in lista]
    if not lista or len(set(nomes)) != len(nomes):
        raise NaoSeiLer(f"a lista saiu vazia ou com nome repetido: {sorted(nomes)}")
    return sorted(lista, key=lambda item: item["nome"])


if __name__ == "__main__":
    pasta = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else RAIZ
    sys.stdout.buffer.write(json.dumps(agendados(pasta), ensure_ascii=False, indent=1).encode("utf-8"))
