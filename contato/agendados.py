"""A regra da conferência diária dos programas agendados: quem devia ter rodado, quem rodou certo e o texto do e-mail (Decisão 231, 24/12/2026).

Entrada: a lista dos programas agendados (contato/agendados.json, que scripts/aws/lista_dos_agendados.py tira da declaração da nuvem na montagem do
pacote), as rodadas de cada um, o estado do relógio dele na nuvem e a hora de agora. Quem busca as rodadas é contato/lambdas/confere_agendados.py.
O que acontece, para cada programa:
1- A hora devida é a última do horário dele que já deu tempo de acabar (o tempo máximo do programa mais 5 minutos). O programa de intervalo (de
   15 em 15 minutos, de hora em hora) não tem hora certa: ele precisa de uma rodada certa dentro do intervalo mais 2 horas, a mesma folga dos
   alarmes de programa_que_nao_rodou.tf.
2- Com uma rodada certa da hora devida em diante, ele está certo. Vale a rodada feita à mão depois. No programa chamado várias vezes seguidas
   (a reserva, de 20 em 20 minutos), vale também a chamada de menos de 2 horas antes, porque cada uma continua a anterior.
3- Sem rodada nenhuma da hora devida em diante, ele não rodou. Com rodada e nenhuma certa, ele falhou.
4- O relógio que a declaração liga e que está desligado na nuvem, ou que sumiu dela, também entra na lista.
5- O programa que ainda não teve a primeira hora depois de nascer não é julgado.
Dois relógios podem começar o mesmo programa (a reserva da manhã e a da noite). A rodada que começou na hora de um não conta para o outro.
Saída: um veredito por programa e, quando há o que avisar, o assunto e o corpo de um e-mail só.
Como se prova: tests/test_confere_agendados.py.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from contato import db, registro

ARQUIVO = Path(__file__).with_name("agendados.json")
MARGEM = dt.timedelta(minutes=5)            # o relógio da AWS atrasa até 1 minuto, e o contêiner leva uns 2 para começar
FOLGA = dt.timedelta(hours=2)
COMECO_NA_HORA = dt.timedelta(minutes=15)   # a rodada que começa até aqui depois da hora de um relógio é dele
TEMPO_PADRAO_S = 900                        # o máximo de uma função da AWS, para o programa que não está em registro.TEMPO_MAXIMO_S
# As funções da nuvem passaram a gravar a rodada na madrugada deste dia. A hora devida de antes não tem como ser conferida no registro.
O_REGISTRO_COMECOU = dt.datetime(2026, 12, 24, 2, tzinfo=db.FUSO)
FUSOS = {"America/Sao_Paulo": db.FUSO, "UTC": dt.timezone.utc}

# O nome no registro de rodada das operações da função do banco da captação que um relógio chama (contato/lambdas/banco.py).
OPERACOES_DO_BANCO = {"contratos.comparar_entre_fontes": "carga-mapa-comparacao-entre-fontes", "batimento": "vazio"}
# As chamadas que só mantêm uma função acordada. Elas não gravam rodada, e a conferência usa a métrica da AWS.
TOQUES = {"toque", "copias_do_sentido.acordar"}
GRAVAM_RODADA = registro.PROGRAMAS | set(OPERACOES_DO_BANCO.values())

# O nome e a serventia de cada programa, em português simples. O programa novo que não está aqui sai com o nome e a descrição do Terraform.
TEXTOS = {
    "carga-mapa-laco-pncp": (
        "Leitor do portal nacional", "Traz do Portal Nacional de Contratações Públicas as dispensas e os contratos novos do Brasil."),
    "carga-mapa-leitor-pregao-concorrencia-inexigibilidade": (
        "Leitor de pregão, concorrência e inexigibilidade",
        "Traz do portal nacional as compras de pregão, concorrência, inexigibilidade, credenciamento e concurso."),
    "carga-mapa-leitor-lento-contratos": (
        "Leitor dos contratos antigos", "Traz do portal nacional os contratos publicados desde 2022, um dia de cada vez."),
    "carga-mapa-reserva-pncp": (
        "Conferência de escapadas da manhã", "Confere no portal nacional se alguma compra escapou do leitor."),
    "carga-mapa-reserva-pncp-noite": (
        "Conferência de escapadas da tarde e da noite", "Relê as compras que mudaram no dia, para elas entrarem na cópia das 23:50."),
    "carga-mapa-comparacao-tce-mg": (
        "Comparação entre fontes",
        "Acha o mesmo contrato no Tribunal de Contas de Minas e no portal nacional, para ele não contar duas vezes."),
    "carga-mapa-leitura-do-modelo": (
        "Leitura dos contratos pelo modelo",
        "Pergunta ao modelo de linguagem se cada contrato suspeito é de um produto que a empresa vende."),
    "carga-mapa-conferencia-prorrogacao": (
        "Conferência de prorrogação",
        "Confere se os contratos perto do fim foram prorrogados e se as compras abertas mudaram de situação."),
    "carga-mapa-compras-rotinas": (
        "Cópia do dia", "Traz as compras e os contratos de Contagem do dia para o banco do sistema."),
    "carga-mapa-compras-leitura-imagem": (
        "Leitura do edital", "Lê o edital e os anexos das compras que Contagem publicou no dia, para a busca e o redator terem o texto."),
    "carga-mapa-compras-leitor-pagamentos": (
        "Leitor de pagamentos", "Lê no portal da prefeitura quanto ela pagou a cada fornecedor."),
    "carga-mapa-compras-leitor-plano-mensal": (
        "Conferência mensal do plano anual", "Confere se o plano anual de compras da prefeitura mudou."),
    "carga-mapa-compras-leitor-plano-anual": (
        "Leitura do plano do ano novo", "Lê em janeiro o plano anual de compras do ano que começa."),
    "carga-mapa-compras-catalogo": (
        "Catálogo Federal", "Atualiza a lista oficial de materiais e serviços, de onde sai o código de cada item."),
    "carga-mapa-compras-toque-tela": (
        "Toque da tela", "Mantém a tela do sistema acordada, para a primeira página não demorar."),
    "carga-mapa-compras-toque-banco": (
        "Toque do banco", "Mantém acordada a função que fala com o banco do sistema, para a primeira consulta não demorar."),
    "carga-mapa-compras-toque-sentido": (
        "Toque da busca por sentido", "Mantém acordado o modelo que acha compras pelo sentido das palavras."),
    "carga-mapa-compras-toque-edital-de-fora": (
        "Toque da busca em outros órgãos", "Mantém acordada a busca de compras parecidas de outros órgãos."),
    "carga-mapa-confere-agendados": (
        "Conferência dos programas agendados", "Confere uma vez por dia se todos os outros rodaram, e manda este e-mail."),
    "carga-mapa-diario": (
        "Carga diária das fontes",
        "Lê as câmaras municipais, o diário dos municípios de Minas e as assinaturas dos editais, e começa a montagem do índice da busca em "
        "outros órgãos."),
    "carga-mapa-mensal": (
        "Carga mensal da Receita e do TSE",
        "Atualiza o cadastro dos órgãos públicos, pela Receita Federal, e o dos eleitos, pelo Tribunal Superior Eleitoral."),
    "carga-mapa-fontes-fechadas": (
        "Carga das fontes fechadas",
        "Põe no banco os arquivos que o Mac baixa dos sites que só abrem pelo navegador, como o do Tribunal de Contas de Minas."),
    "contato-venda-batimento": (
        "Batimento do banco de compras do Brasil", "Confirma uma vez por dia que esse banco responde e grava."),
}


class HorarioDesconhecido(ValueError):
    """Um horário que este módulo não sabe ler. Os testes reprovam a declaração que trouxer um."""


class Rodada(NamedTuple):
    inicio: dt.datetime
    estado: str                    # ok, falhou ou rodando


class Relogio(NamedTuple):
    nasceu: dt.datetime
    ligado: bool


class Veredito(NamedTuple):
    situacao: str                  # certo, nao_rodou, falhou, sem_hora ou desligado
    devido: dt.datetime | None = None
    ultima_certa: dt.datetime | None = None
    porque: str = ""               # a frase que diz o que houve


def lista() -> list[dict]:
    """Os programas agendados que vieram no pacote."""
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))


# ---------- o horário ----------

_CAMPOS = (("minuto", 0, 59, ()), ("hora", 0, 23, ()), ("dia", 1, 31, ()),
           ("mes", 1, 12, ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")),
           ("semana", 1, 7, ("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT")), ("ano", 1970, 2199, ()))
_UNIDADES = {"minute": "minutes", "hour": "hours", "day": "days"}


def intervalo(horario: str) -> dt.timedelta | None:
    """O intervalo de um horário rate(...), ou None quando ele é de hora marcada."""
    achado = re.fullmatch(r"rate\((\d+) (minute|hour|day)s?\)", horario)
    return dt.timedelta(**{_UNIDADES[achado[2]]: int(achado[1])}) if achado else None


def _valores(texto: str, minimo: int, maximo: int, nomes: tuple[str, ...]) -> set[int]:
    """Os números de um campo do cron da AWS: *, ?, lista, faixa e passo. L, W e # não são lidos."""
    def numero(pedaco: str) -> int:
        valor = nomes.index(pedaco) + minimo if pedaco in nomes else int(pedaco)
        if not minimo <= valor <= maximo:
            raise ValueError(pedaco)
        return valor

    valores: set[int] = set()
    for parte in texto.split(","):
        faixa, _, passo = parte.partition("/")
        comeco, _, fim = faixa.partition("-")
        de = minimo if comeco in ("*", "?") else numero(comeco)
        ate = numero(fim) if fim else maximo if passo or comeco in ("*", "?") else de
        valores |= set(range(de, ate + 1, int(passo or 1)))
    return valores


def horas_previstas(horario: str, fuso: str, ate: dt.datetime) -> Iterator[dt.datetime]:
    """As horas de um horário cron(...) até `ate`, da mais nova para a mais velha, nos últimos dois anos."""
    achado = re.fullmatch(r"cron\((.+)\)", horario)
    partes = achado[1].split() if achado else []
    try:
        if len(partes) != len(_CAMPOS):
            raise ValueError(horario)
        campo = {nome: _valores(texto, minimo, maximo, nomes) for texto, (nome, minimo, maximo, nomes) in zip(partes, _CAMPOS)}
        zona = FUSOS[fuso]
    except (ValueError, KeyError):
        raise HorarioDesconhecido(f"não sei ler o horário {horario!r} no fuso {fuso!r}") from None
    hoje = ate.astimezone(zona).date()
    for atras in range(2 * 366):
        dia = hoje - dt.timedelta(days=atras)
        if dia.day not in campo["dia"] or dia.month not in campo["mes"] or dia.year not in campo["ano"] or dia.isoweekday() % 7 + 1 not in campo["semana"]:
            continue
        for hora in sorted(campo["hora"], reverse=True):
            for minuto in sorted(campo["minuto"], reverse=True):
                prevista = dt.datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=zona)
                if prevista <= ate:
                    yield prevista


# ---------- o que cada relógio começa ----------

def programas(a: dict) -> list[str]:
    """Os nomes com que o que este relógio começa grava a rodada no registro. Lista vazia é o programa que não grava."""
    if "chama" in a:
        return [programa for programa in a["chama"] if programa in GRAVAM_RODADA]
    if "conteiner" in a:
        candidatos = [a["conteiner"]]
    else:
        op = a["evento"].get("op")
        if "toque" in a["evento"] or op in TOQUES:
            return []
        candidatos = [f"{a['funcao']} {op}", a["funcao"], OPERACOES_DO_BANCO.get(op, "")]
    return [programa for programa in candidatos if programa in GRAVAM_RODADA][:1]


def programas_que_julgam(a: dict, todos: list[dict]) -> list[str]:
    """Os programas do registro que dizem se este relógio cumpriu a hora. No fluxo do Airflow são os que ele sobe sem esperar o fim e que só ele
    começa: o resto do fluxo a própria AWS diz se acabou bem."""
    if "chama" not in a:
        return programas(a)
    dos_outros = {programa for outro in todos if outro["nome"] != a["nome"] for programa in programas(outro)}
    return [programa for programa in programas(a) if programa in a["sem_esperar"] and programa not in dos_outros]


def e_deste(a: dict, todos: list[dict], programa: str, inicio: dt.datetime) -> bool:
    """A rodada do programa conta para este relógio? Só não conta a que começou na hora de outro relógio do mesmo programa."""
    def na_hora(relogio: dict) -> bool:
        if intervalo(relogio["horario"]):
            return False
        prevista = next(horas_previstas(relogio["horario"], relogio["fuso"], inicio), None)
        return prevista is not None and inicio - prevista < COMECO_NA_HORA

    irmaos = [outro for outro in todos if outro["nome"] != a["nome"] and programa in programas(outro)]
    return na_hora(a) or not any(na_hora(irmao) for irmao in irmaos)


# ---------- o veredito ----------

def tempo_maximo(a: dict) -> dt.timedelta:
    return dt.timedelta(seconds=max((registro.TEMPO_MAXIMO_S.get(programa, TEMPO_PADRAO_S) for programa in programas(a)), default=TEMPO_PADRAO_S))


def janela(a: dict, agora: dt.datetime) -> tuple[dt.datetime | None, dt.datetime | None]:
    """A hora devida e de quando em diante uma rodada certa vale. O programa de intervalo não tem hora devida."""
    passo = intervalo(a["horario"])
    if passo:
        return None, agora - passo - FOLGA
    previstas = horas_previstas(a["horario"], a["fuso"], agora - tempo_maximo(a) - MARGEM)
    devido = desde = next(previstas, None)
    for prevista in previstas:
        if devido - prevista >= FOLGA:
            break
        desde = prevista
    return devido, desde


def julgar(a: dict, rodadas: list[Rodada], relogio: Relogio | None, agora: dt.datetime, *, pelo_registro: bool) -> Veredito:
    """O veredito de um programa. relogio é o estado do relógio dele na nuvem, e None é o relógio que não existe lá."""
    if not a["ligado"] and not (relogio and relogio.ligado):   # o que a nuvem roda é conferido, mesmo desligado na declaração
        return Veredito("desligado")
    devido, desde = janela(a, agora)
    rodadas = [rodada for rodada in rodadas if rodada.inicio <= agora]
    ultima_certa = max((rodada.inicio for rodada in rodadas if rodada.estado == "ok"), default=None)
    na_janela = sorted(rodada for rodada in rodadas if desde is not None and rodada.inicio >= desde - MARGEM)
    certa = any(rodada.estado == "ok" for rodada in na_janela)
    if relogio is None or not relogio.ligado:
        onde = "não existe na nuvem" if relogio is None else "está desligado na nuvem"
        return Veredito("nao_rodou", devido, ultima_certa, f"O relógio que chama este programa {onde}.")
    referencia = devido or desde
    if referencia is None or relogio.nasceu > referencia or (pelo_registro and referencia < O_REGISTRO_COMECOU):
        return Veredito("sem_hora", devido, ultima_certa)
    if certa:
        return Veredito("certo", devido, ultima_certa)
    if devido is not None:
        previsto = f"Devia ter rodado em {em_texto(devido)}"
        if not na_janela:
            return Veredito("nao_rodou", devido, ultima_certa, f"{previsto}, e não rodou.")
        fim = "não chegou ao fim" if na_janela[-1].estado == "rodando" else "terminou com erro"
        return Veredito("falhou", devido, ultima_certa, f"{previsto}. Rodou, e {fim}.")
    previsto, horas = f"Devia rodar {de_quanto_em_quanto(a['horario'])}", int((agora - desde) / dt.timedelta(hours=1))
    if not na_janela:
        return Veredito("nao_rodou", None, ultima_certa, f"{previsto}, e não rodou nas últimas {horas} horas.")
    return Veredito("falhou", None, ultima_certa, f"{previsto}. Nas últimas {horas} horas nenhuma rodada terminou certa.")


# ---------- o e-mail ----------

def em_texto(hora: dt.datetime) -> str:
    return hora.astimezone(db.FUSO).strftime("%d/%m/%Y, às %H:%M")


def de_quanto_em_quanto(horario: str) -> str:
    passo = intervalo(horario)
    for unidade, singular, plural in ((dt.timedelta(days=1), "todo dia", "dias"), (dt.timedelta(hours=1), "de hora em hora", "horas")):
        if passo % unidade == dt.timedelta(0):
            n = passo // unidade
            return singular if n == 1 else f"de {n} em {n} {plural}"
    n = passo // dt.timedelta(minutes=1)
    return "de minuto em minuto" if n == 1 else f"de {n} em {n} minutos"


def nome_e_serventia(a: dict) -> tuple[str, str]:
    """O nome e para que serve. Sem texto próprio, vale o nome do relógio e a primeira frase da descrição que o Terraform traz."""
    if a["nome"] in TEXTOS:
        return TEXTOS[a["nome"]]
    descricao = a["descricao"].strip().split(". ")[0].rstrip(".")
    return a["nome"], f"{descricao}." if descricao else ""


def _item(numero: int, a: dict, v: Veredito) -> str:
    nome, serventia = nome_e_serventia(a)
    certa = f"A última rodada certa foi em {em_texto(v.ultima_certa)}." if v.ultima_certa else "Não há nenhuma rodada certa registrada."
    return "\n   ".join(linha for linha in (f"{numero}. {nome}", serventia, v.porque, certa, f"O nome na nuvem é {a['nome']}.") if linha)


def _quantos(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def email(vereditos: list[tuple[dict, Veredito]], sem_conferir: list[dict], agora: dt.datetime, *, prova: bool = False) -> tuple[str, str] | None:
    """O assunto e o corpo do e-mail, ou None quando não há o que avisar."""
    parados = [(a, v) for a, v in vereditos if v.situacao == "nao_rodou"]
    falhos = [(a, v) for a, v in vereditos if v.situacao == "falhou"]
    contas = [_quantos(len(itens), um, varios) for itens, um, varios in (
        (parados, "não rodou", "não rodaram"), (falhos, "falhou", "falharam"), (sem_conferir, "ficou sem conferir", "ficaram sem conferir")) if itens]
    if not contas:
        return None
    assunto = f"{'PROVA. ' if prova else ''}Programas agendados: {' e '.join(contas)}, em {agora.astimezone(db.FUSO):%d/%m/%Y}"
    total = len(vereditos) + len(sem_conferir)
    partes = [f"Esta é a conferência de {em_texto(agora)}, dos {total} programas agendados do sistema de compras de Contagem."]
    numero = 0
    for titulo, itens in (("NÃO RODARAM", parados), ("RODARAM E FALHARAM", falhos)):
        if itens:
            partes.append(titulo)
        for a, v in itens:
            numero += 1
            partes.append(_item(numero, a, v))
    if sem_conferir:
        partes += ["FICARAM SEM CONFERIR", "A conferência não conseguiu ler as rodadas destes programas. O motivo está no registro da função "
                   "carga-mapa-confere-agendados."]
        partes.append("\n".join(f"{numero + n}. {nome_e_serventia(a)[0]}" for n, a in enumerate(sem_conferir, 1)))
    partes.append("O programa sai desta lista quando roda certo de novo. No dia em que não há nada a avisar, este e-mail não sai.")
    return assunto, "\n\n".join(partes)
