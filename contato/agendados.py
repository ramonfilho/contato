"""A regra da conferência diária dos programas agendados: quem devia ter rodado, quem rodou certo e o texto do e-mail (Decisão 231, 24/12/2026).

Entrada: a lista dos programas agendados (contato/agendados.json, que scripts/aws/lista_dos_agendados.py tira da declaração da nuvem na montagem do
pacote), as rodadas de cada um, o estado do relógio dele na nuvem e a hora de agora. Quem busca as rodadas é contato/lambdas/confere_agendados.py.
O que acontece, para cada programa:
1- A hora devida é a última do horário dele que já deu tempo de acabar (o tempo máximo do programa mais 5 minutos). O programa de intervalo (de
   15 em 15 minutos, de hora em hora) não tem hora certa: ele precisa de uma rodada certa dentro do intervalo mais 2 horas, a mesma folga dos
   alarmes de programa_que_nao_rodou.tf. A hora em que ele para de propósito (o leitor dos contratos antigos, das 6 às 12) não entra na conta,
   porque a rodada dela sai certa sem ler nada.
2- Com uma rodada certa da hora devida em diante, ele está certo. Vale a rodada feita à mão depois. No programa chamado várias vezes seguidas
   (a reserva, de 20 em 20 minutos), vale também a chamada de menos de 2 horas antes, porque cada uma continua a anterior.
3- O programa de intervalo que não grava rodada (os toques) é visto pela métrica da AWS, que soma a chamada do relógio com o uso das pessoas.
   Uma chamada só não prova nada: ele precisa de chamada certa em 4 de cada 5 janelas de 5 minutos, que são 20 das 25.
4- A carga de mais de uma parte (a mensal, da Receita e do TSE) só está certa com todas as partes certas, e o e-mail diz qual falhou.
5- Sem rodada nenhuma da hora devida em diante, ele não rodou. Com rodada e nenhuma certa, ele falhou. A rodada que ainda está dentro do tempo
   máximo dela não conta a favor nem contra.
6- O relógio que a declaração liga e que está desligado na nuvem, ou que sumiu dela, também entra na lista.
7- O programa que ainda não teve a primeira hora depois de nascer não é julgado.
Cada relógio tem no registro um nome só dele. Dois relógios que chamam a mesma função (a reserva da manhã e a da noite, o plano mensal e o
anual) gravam nomes diferentes, e por isso a rodada de um não encobre a falta do outro.
O que ela não vê: ela acredita no estado que o programa grava. A rodada que ele grava certa sem ter lido nada sai certa aqui também, e a rodada
certa cuja linha não entrou no registro sai como se não tivesse rodado.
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
PROPRIA = "carga-mapa-confere-agendados"    # o relógio desta conferência
MARGEM = dt.timedelta(minutes=5)            # o relógio da AWS atrasa até 1 minuto, e o contêiner leva uns 2 para começar
FOLGA = dt.timedelta(hours=2)
JANELA_DA_METRICA = dt.timedelta(minutes=5)
TEMPO_PADRAO_S = 900                        # o máximo de uma função da AWS, para o programa que não está em registro.TEMPO_MAXIMO_S
# As funções da nuvem passaram a gravar a rodada na madrugada deste dia. A hora devida de antes não tem como ser conferida no registro.
O_REGISTRO_COMECOU = dt.datetime(2026, 12, 24, 2, tzinfo=db.FUSO)
# Os nomes que só passam a ser gravados quando esta conferência entra no ar. A hora devida de antes de ela nascer não tem linha com eles.
NOMES_NOVOS = frozenset({"carga-mapa-reserva-pncp hoje", "carga-mapa-compras-leitor plano.rotina mensal",
                         "carga-mapa-compras-leitor plano.rotina anual", "varredura_receita", "varredura_tse"})
FUSOS = {"America/Sao_Paulo": db.FUSO, "UTC": dt.timezone.utc}

# O nome no registro de rodada das operações da função do banco da captação que um relógio chama (contato/lambdas/banco.py).
OPERACOES_DO_BANCO = {"contratos.comparar_entre_fontes": "carga-mapa-comparacao-entre-fontes", "batimento": "vazio"}
# As chamadas que só mantêm uma função acordada. Elas não gravam rodada, e a conferência usa a métrica da AWS.
TOQUES = {"toque", "copias_do_sentido.acordar"}
GRAVAM_RODADA = registro.PROGRAMAS | set(OPERACOES_DO_BANCO.values())
# As partes da carga que só está certa com todas certas, como o e-mail as chama.
PARTES = {"varredura_receita": "a parte da Receita", "varredura_tse": "a parte do TSE", "carga_fonte_fechada": "a carga dos arquivos do Mac",
          "chegada_dos_precos": "a chegada dos preços ao sistema de compras"}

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
        "Leitor de pagamentos", "Lê no portal da prefeitura quanto ela pagou a cada fornecedor, e copia do governo quem está abrindo registro de preços."),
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
        "Toque das cinco cópias",
        "Mantém prontas cinco cópias da tela, do banco, da busca em outros órgãos e do modelo que compara compras, para cinco pessoas ao mesmo tempo."),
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
        "Põe no banco os arquivos que o Mac baixa dos sites que só abrem pelo navegador, como o do Tribunal de Contas de Minas, e manda ao sistema de compras os preços novos."),
    "contato-venda-batimento": (
        "Batimento do banco de compras do Brasil", "Confirma uma vez por dia que esse banco responde e grava."),
}


class HorarioDesconhecido(ValueError):
    """Um horário que este módulo não sabe ler. Os testes reprovam a declaração que trouxer um."""


class Rodada(NamedTuple):
    inicio: dt.datetime
    estado: str                    # ok, falhou ou rodando
    programa: str = ""             # o nome no registro. A métrica e a execução do fluxo não têm um, e valem pelo relógio inteiro


class Relogio(NamedTuple):
    nasceu: dt.datetime
    ligado: bool


class Veredito(NamedTuple):
    situacao: str                  # certo, rodando, nao_rodou, falhou, sem_hora ou desligado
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
        evento, op = a["evento"], a["evento"].get("op", "")
        if "toque" in evento or op in TOQUES:
            return []
        # A função que mais de um relógio chama grava cada chamada com um nome: a operação, o modo e a leitura do dia de hoje vão depois do dela.
        chamada = " ".join(filter(None, (a["funcao"], op, evento.get("modo"), "hoje" if evento.get("hoje") else "")))
        candidatos = [chamada, a["funcao"], OPERACOES_DO_BANCO.get(op, "")]
    return [programa for programa in candidatos if programa in GRAVAM_RODADA][:1]


def programas_que_julgam(a: dict) -> list[str]:
    """Os programas do registro que dizem se este relógio cumpriu a hora, e todos têm de estar certos. No fluxo do Airflow são os que ele sobe sem
    esperar o fim: o resto do fluxo a própria AWS diz se acabou bem."""
    return [programa for programa in programas(a) if "chama" not in a or programa in a["sem_esperar"]]


# ---------- o veredito ----------

CERTO, RODANDO, NAO_RODOU, COM_ERRO, SEM_FIM = "certo", "rodando", "não rodou", "terminou com erro", "não chegou ao fim"


def tempo_maximo(a: dict) -> dt.timedelta:
    return dt.timedelta(seconds=max((registro.TEMPO_MAXIMO_S.get(programa, TEMPO_PADRAO_S) for programa in programas(a)), default=TEMPO_PADRAO_S))


def em_andamento(a: dict, rodada: Rodada, agora: dt.datetime) -> bool:
    """A rodada ainda está dentro do tempo máximo dela. As partes de uma carga rodam uma depois da outra no mesmo contêiner, e por isso a execução
    do fluxo que só o sobe tem o tempo das partes somadas."""
    das_partes = [rodada.programa] if rodada.programa else programas_que_julgam(a)
    maximo = sum(registro.TEMPO_MAXIMO_S.get(programa, TEMPO_PADRAO_S) for programa in das_partes) or tempo_maximo(a).total_seconds()
    return rodada.estado == "rodando" and agora - rodada.inicio <= dt.timedelta(seconds=maximo) + MARGEM


def parado(a: dict, hora: dt.datetime) -> bool:
    """O programa para nesta hora de propósito, e a rodada dela sai certa sem fazer nada."""
    de, ate = a.get("paradas") or (0, 0)
    return de <= hora.astimezone(db.FUSO).hour < ate


def trabalho_antes(a: dict, hora: dt.datetime, falta: dt.timedelta) -> dt.datetime:
    """A hora que fica este tempo de trabalho antes da dada, sem contar as horas em que o programa para."""
    while True:
        comeco = (hora - dt.timedelta(microseconds=1)).replace(minute=0, second=0, microsecond=0)
        if not parado(a, comeco):
            if hora - comeco >= falta:
                return hora - falta
            falta -= hora - comeco
        hora = comeco


def janela(a: dict, agora: dt.datetime) -> tuple[dt.datetime | None, dt.datetime | None]:
    """A hora devida e de quando em diante uma rodada certa vale. O programa de intervalo não tem hora devida."""
    passo = intervalo(a["horario"])
    if passo:
        return None, trabalho_antes(a, agora, passo + FOLGA)
    previstas = horas_previstas(a["horario"], a["fuso"], agora - tempo_maximo(a) - MARGEM)
    devido = desde = next(previstas, None)
    for prevista in previstas:
        if devido - prevista >= FOLGA:
            break
        desde = prevista
    return devido, desde


def chamadas_esperadas(a: dict) -> int:
    """No programa de intervalo que a conferência vê pela métrica, em quantas janelas de 5 minutos o relógio dele chama a função. Nos outros, 1."""
    passo = intervalo(a["horario"])
    if not passo or "funcao" not in a or programas(a):
        return 1
    return (passo + FOLGA) // max(passo, JANELA_DA_METRICA)


def o_que_houve(a: dict, rodadas: list[Rodada], agora: dt.datetime) -> str:
    """O que as rodadas da janela dizem, da mais velha para a mais nova. Uma certa basta, menos no programa que a conferência vê pela métrica."""
    precisa = chamadas_esperadas(a) * 4 // 5 or 1
    if sum(rodada.estado == "ok" for rodada in rodadas) >= precisa:
        return CERTO
    acabadas = [rodada for rodada in rodadas if not em_andamento(a, rodada, agora)]
    if rodadas and not acabadas:
        return RODANDO
    if len(acabadas) < precisa:
        return NAO_RODOU
    return SEM_FIM if acabadas[-1].estado == "rodando" else COM_ERRO


def julgar(a: dict, rodadas: list[Rodada], relogio: Relogio | None, agora: dt.datetime) -> Veredito:
    """O veredito de um programa. relogio é o estado do relógio dele na nuvem, e None é o relógio que não existe lá."""
    if not a["ligado"] and not (relogio and relogio.ligado):   # o que a nuvem roda é conferido, mesmo desligado na declaração
        return Veredito("desligado")
    devido, desde = janela(a, agora)
    partes = programas_que_julgam(a) or [""]
    rodadas = sorted(rodada for rodada in rodadas if rodada.inicio <= agora and not parado(a, rodada.inicio))
    de_cada = {parte: [rodada for rodada in rodadas if rodada.programa in ("", parte)] for parte in partes}
    certas = [max((rodada.inicio for rodada in dela if rodada.estado == "ok"), default=None) for dela in de_cada.values()]
    ultima_certa = None if None in certas else min(certas)     # a carga esteve certa pela última vez quando a parte mais atrasada esteve
    if relogio is None or not relogio.ligado:
        onde = "não existe na nuvem" if relogio is None else "está desligado na nuvem"
        return Veredito("nao_rodou", devido, ultima_certa, f"O relógio que chama este programa {onde}.")
    referencia = devido or desde
    if referencia is None or relogio.nasceu > referencia or (partes != [""] and referencia < O_REGISTRO_COMECOU):
        return Veredito("sem_hora", devido, ultima_certa)
    na_janela = {parte: [rodada for rodada in dela if rodada.inicio >= desde - MARGEM] for parte, dela in de_cada.items()}
    houve = {parte: o_que_houve(a, dela, agora) for parte, dela in na_janela.items()}
    ruins = {parte: o for parte, o in houve.items() if o not in (CERTO, RODANDO)}
    if not ruins:
        return Veredito("rodando" if RODANDO in houve.values() else "certo", devido, ultima_certa)
    situacao = "nao_rodou" if set(ruins.values()) == {NAO_RODOU} else "falhou"
    porque = _na_hora_marcada(devido, houve, ruins) if devido else _de_intervalo(a, situacao, next(iter(na_janela.values())))
    return Veredito(situacao, devido, ultima_certa, porque)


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


def _na_hora_marcada(devido: dt.datetime, houve: dict[str, str], ruins: dict[str, str]) -> str:
    """A frase do programa com hora devida. Quando as partes de uma carga acabaram de jeitos diferentes, ela diz o que houve com cada parte ruim."""
    previsto = f"Devia ter rodado em {em_texto(devido)}"
    if len(set(houve.values())) > 1:
        partes = ", e ".join(f"{PARTES.get(parte, f'a parte {parte}')} {o}" for parte, o in ruins.items())
        return f"{previsto}. {partes[0].upper()}{partes[1:]}."
    o = next(iter(ruins.values()))
    return f"{previsto}, e não rodou." if o == NAO_RODOU else f"{previsto}. Rodou, e {o}."


def _de_intervalo(a: dict, situacao: str, rodadas: list[Rodada]) -> str:
    """A frase do programa de intervalo, que conta o que houve nas últimas horas."""
    previsto, horas = f"Devia rodar {de_quanto_em_quanto(a['horario'])}", (intervalo(a["horario"]) + FOLGA) // dt.timedelta(hours=1)
    ultimas = f"nas últimas {horas} horas"
    if a.get("paradas"):
        de, ate = a["paradas"]
        previsto, ultimas = f"{previsto}, menos das {de} às {ate} horas", f"{ultimas} de trabalho"
    vezes, certas = chamadas_esperadas(a), sum(rodada.estado == "ok" for rodada in rodadas)
    if not rodadas:
        return f"{previsto}, e não rodou {ultimas}."
    if situacao == "nao_rodou":
        return f"{previsto}. N{ultimas[1:]} só houve chamada em {len(rodadas)} das {vezes} vezes."
    if certas:
        return f"{previsto}. N{ultimas[1:]} a chamada só terminou certa em {certas} das {vezes} vezes."
    return f"{previsto}. N{ultimas[1:]} nenhuma rodada terminou certa."


def nome_e_serventia(a: dict) -> tuple[str, str]:
    """O nome e para que serve. Sem texto próprio, vale o nome do relógio e a primeira frase da descrição que o Terraform traz."""
    if a["nome"] in TEXTOS:
        return TEXTOS[a["nome"]]
    descricao = a["descricao"].strip().split(". ")[0].rstrip(".")
    return a["nome"], f"{descricao}." if descricao else ""


def _item(numero: int, a: dict, v: Veredito) -> str:
    nome, serventia = nome_e_serventia(a)
    # a métrica não diz se a última chamada certa foi do relógio
    ultima = "A última chamada certa, do relógio ou do uso das pessoas, foi" if chamadas_esperadas(a) > 1 else "A última rodada certa foi"
    certa = f"{ultima} em {em_texto(v.ultima_certa)}." if v.ultima_certa else "A conferência não achou nenhuma rodada certa dele."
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
