"""A conferência diária dos programas agendados (Decisão 231, 24/12/2026): contato/agendados.py e contato/lambdas/confere_agendados.py.

Entrada: a lista de verdade, tirada da declaração da nuvem, e rodadas de mentira no formato que a AWS e o registro de rodada devolvem.
O que se prova: o programa que não rodou, o que falhou, o que rodou certo e o novo saem cada um no seu lugar, o e-mail é um só, em português
simples, e não sai quando não há nada a avisar. A leitura do registro roda num Postgres de verdade, pela consulta.ler.
"""
import datetime as dt
import functools
import importlib
import json
import re
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from contato import agendados, db, nuvem, registro
from contato.agendados import Relogio, Rodada
from contato.lambdas import EventoInvalido, banco
from contato.lambdas import confere_agendados as conferencia
from tests.test_lista_dos_agendados import FUNCAO_NOVA, RELOGIO_NOVO, copia, lista_dos_agendados  # noqa: F401 - copia é uma fixture

RAIZ = Path(__file__).resolve().parents[1]
TERRAFORM = RAIZ / "carga_mapa" / "terraform"
PAGAMENTOS, COPIA, LACO = "carga-mapa-compras-leitor-pagamentos", "carga-mapa-compras-rotinas", "carga-mapa-laco-pncp"
MANHA, NOITE = "carga-mapa-reserva-pncp", "carga-mapa-reserva-pncp-noite"
NASCEU = dt.datetime(2026, 1, 1, tzinfo=db.FUSO)
LISTA = lista_dos_agendados.agendados(RAIZ)
POR_NOME = {a["nome"]: a for a in LISTA}


def hora(texto: str) -> dt.datetime:
    """'24/12 05:00' na hora de Brasília. Janeiro é o de 2027, o seguinte à conferência."""
    dia, relogio = texto.split()
    d, m = map(int, dia.split("/"))
    return dt.datetime(2027 if m == 1 else 2026, m, d, *map(int, relogio.split(":")), tzinfo=db.FUSO)


AGORA = hora("18/01 12:10")   # uma segunda-feira em que todos os programas já tiveram a hora deles


def julgar(nome: str, *rodadas: tuple[str, str], agora: dt.datetime = AGORA, relogio: Relogio | None = Relogio(NASCEU, True), a: dict | None = None):
    """O veredito de um programa com estas rodadas do registro, já sem as que são de outro relógio."""
    a = a or POR_NOME[nome]
    programa = (agendados.programas(a) or [""])[0]
    achadas = [Rodada(hora(quando), estado) for quando, estado in rodadas]
    return agendados.julgar(a, [r for r in achadas if agendados.e_deste(a, LISTA, programa, r.inicio)], relogio, agora, pelo_registro=bool(programa))


# ---------- a lista e o código ----------

def test_todo_programa_agendado_tem_horario_que_se_le_nome_e_serventia():
    for a in LISTA:
        assert agendados.intervalo(a["horario"]) or next(agendados.horas_previstas(a["horario"], a["fuso"], AGORA)), a["nome"]
        nome, serventia = agendados.nome_e_serventia(a)
        assert nome and re.fullmatch(r"[A-ZÀ-Ú].{20,}\.", serventia), f"{a['nome']}: escreva a description do relógio ou o texto em TEXTOS"
    assert set(agendados.TEXTOS) <= set(POR_NOME), "texto de relógio que não existe mais"


def _programa_no_codigo(a: dict) -> str | None:
    """O nome com que o código da função registra a rodada deste relógio, tirado do decorador rodada.registrada da entrada dela."""
    declaracao = lista_dos_agendados.Declaracao(TERRAFORM, lista_dos_agendados.da_publicacao(RAIZ))
    funcao = next(b for b in declaracao.do_tipo("aws_lambda_function") if declaracao.atributo(b, "function_name", {}) == a["funcao"])
    entrada = declaracao.atributo(funcao, "handler", {}) or declaracao.atributo(funcao.dentro("image_config"), "command", {})[0]
    modulo, _, nome = entrada.rpartition(".")
    handler = getattr(importlib.import_module(modulo), nome)
    livres = dict(zip(handler.__code__.co_freevars, (celula.cell_contents for celula in handler.__closure__ or ())))
    if not {"programa", "contar"} <= set(livres):
        return None
    return livres["programa"](a["evento"]) if callable(livres["programa"]) else livres["programa"]


@pytest.mark.parametrize("a", [a for a in LISTA if a.get("funcao", "contato-venda-banco") != "contato-venda-banco"], ids=lambda a: a["nome"])
def test_a_conferencia_procura_a_rodada_com_o_nome_que_o_programa_grava(a):
    """O programa que passar a gravar a rodada, ou que mudar de nome no registro, reprova aqui até a regra de contato/agendados.py saber."""
    no_codigo = _programa_no_codigo(a)
    assert agendados.programas(a) == ([no_codigo] if no_codigo else [])


def test_as_operacoes_que_um_relogio_pede_ao_banco_da_captacao_gravam_a_rodada_com_o_nome_da_conferencia(banco_url):
    """A métrica da função do banco não serve, porque todos os programas a chamam. O relógio novo dela tem de estar em OPERACOES_DO_BANCO."""
    do_banco = [a for a in LISTA if a.get("funcao") == "contato-venda-banco"]
    assert {"carga-mapa-comparacao-tce-mg", "contato-venda-batimento"} <= {a["nome"] for a in do_banco}
    con = db.conectar("venda", banco_url)
    for a in do_banco:
        banco.executar(con, a["evento"]["op"], {k: v for k, v in a["evento"].items() if k != "op"})
        gravado = con.execute(f"SELECT job, estado FROM {conferencia.TABELA} ORDER BY id DESC LIMIT 1").fetchone()
        assert ([gravado["job"]], gravado["estado"]) == (agendados.programas(a), "ok")
    con.close()


def test_os_programas_de_conteiner_e_de_fluxo_usam_o_nome_do_registro():
    from contato import leitor_da_noite

    # a AWS não guarda métrica de um contêiner: o relógio que sobe um só tem como ser conferido se ele grava a rodada
    assert all(agendados.programas(a) for a in LISTA if "conteiner" in a)
    assert agendados.programas(POR_NOME["carga-mapa-compras-leitura-imagem"]) == [leitor_da_noite.PROGRAMA]
    for a in (a for a in LISTA if "chama" in a):
        for programa in (p for p in a["chama"] if p.startswith("carga_")):
            assert importlib.import_module(f"contato.jobs.{programa}").NOME == programa and programa in registro.PROGRAMAS
    # o fluxo que espera as tarefas é julgado pela AWS. O que só sobe o contêiner é julgado pelo programa que só ele começa.
    julgam = {a["nome"]: agendados.programas_que_julgam(a, LISTA) for a in LISTA if "chama" in a}
    assert {"carga-mapa-diario": [], "carga-mapa-mensal": ["carga_cidades_dos_consorcios"],
            "carga-mapa-fontes-fechadas": ["carga_fonte_fechada"]}.items() <= julgam.items()


# ---------- o horário ----------

@pytest.mark.parametrize("horario, fuso, ate, esperadas", [
    ("cron(0 5 * * ? *)", "America/Sao_Paulo", "28/12 04:59", ["27/12 05:00", "26/12 05:00"]),
    ("cron(20/20 6-11 * * ? *)", "America/Sao_Paulo", "28/12 12:00", ["28/12 11:40", "28/12 11:20", "28/12 10:40"]),
    ("cron(0 8,14 ? * SAT,SUN *)", "America/Sao_Paulo", "28/12 12:10", ["27/12 14:00", "27/12 08:00", "26/12 14:00"]),
    ("cron(0 4 1-3 * ? *)", "America/Sao_Paulo", "28/12 12:10", ["03/12 04:00", "02/12 04:00", "01/12 04:00"]),
    ("cron(30 4 2-4 1 ? *)", "America/Sao_Paulo", "03/01 12:10", ["03/01 04:30", "02/01 04:30"]),
    ("cron(0 9 16 * ? *)", "UTC", "28/12 12:10", ["16/12 06:00", "16/11 06:00"]),
    ("cron(0 0 * * ? *)", "UTC", "28/12 12:10", ["27/12 21:00", "26/12 21:00"]),
    ("cron(*/30 12 ? DEC MON-FRI 2026)", "America/Sao_Paulo", "28/12 12:10", ["28/12 12:00", "25/12 12:30"]),
])
def test_as_horas_previstas_seguem_o_cron_da_aws(horario, fuso, ate, esperadas):
    previstas = agendados.horas_previstas(horario, fuso, hora(ate))
    assert [next(previstas) for _ in esperadas] == [hora(e) for e in esperadas]


@pytest.mark.parametrize("horario, fuso", [("cron(0 5 L * ? *)", "UTC"), ("cron(0 25 * * ? *)", "UTC"), ("cron(0 5 * * *)", "UTC"), ("at(2027-01-01T00:00:00)", "UTC"),
                                           ("cron(0 5 * * ? *)", "Asia/Tokyo")])
def test_o_horario_que_a_conferencia_nao_sabe_ler_levanta_erro(horario, fuso):
    with pytest.raises(agendados.HorarioDesconhecido):
        next(agendados.horas_previstas(horario, fuso, AGORA))


def test_as_12_10_toda_rotina_da_madrugada_e_da_manha_ja_acabou():
    """Em qualquer dia, a hora devida de cada programa é a última antes da conferência: nenhuma ainda pode estar rodando, contado o tempo máximo
    dela. Antes das 12:05 a carga das 06:00, que pode durar 6 horas, ficaria para o dia seguinte."""
    propria = POR_NOME["carga-mapa-confere-agendados"]
    assert (propria["horario"], propria["fuso"]) == ("cron(10 12 * * ? *)", "America/Sao_Paulo")
    ficam = set()
    for dias in range(400):
        agora = AGORA + dt.timedelta(days=dias)
        for a in LISTA:
            if a is propria or agendados.intervalo(a["horario"]):
                continue
            assert agendados.janela(a, agora)[0] == next(agendados.horas_previstas(a["horario"], a["fuso"], agora)), (a["nome"], agora)
            if agendados.janela(a, agora - dt.timedelta(minutes=10))[0] != agendados.janela(a, agora)[0]:
                ficam.add(a["nome"])
    assert {"carga-mapa-diario", "carga-mapa-mensal"} <= ficam


# ---------- os casos ----------

def test_o_programa_que_nao_rodou():
    v = julgar(PAGAMENTOS, ("16/01 05:00", "ok"), ("17/01 05:00", "ok"))
    assert (v.situacao, v.devido, v.ultima_certa) == ("nao_rodou", hora("18/01 05:00"), hora("17/01 05:00"))
    assert v.porque == "Devia ter rodado em 18/01/2027, às 05:00, e não rodou."


def test_o_programa_que_rodou_e_falhou():
    v = julgar(PAGAMENTOS, ("17/01 05:00", "ok"), ("18/01 05:00", "falhou"), ("18/01 05:16", "falhou"))
    assert (v.situacao, v.ultima_certa) == ("falhou", hora("17/01 05:00"))
    assert v.porque == "Devia ter rodado em 18/01/2027, às 05:00. Rodou, e terminou com erro."
    assert julgar(PAGAMENTOS, ("18/01 05:00", "rodando")).porque.endswith("Rodou, e não chegou ao fim.")


def test_o_programa_que_rodou_certo_na_hora_ou_a_mao_depois():
    assert julgar(PAGAMENTOS, ("18/01 05:00", "ok")).situacao == "certo"
    assert julgar(PAGAMENTOS, ("18/01 05:00", "falhou"), ("18/01 09:30", "ok")).situacao == "certo"
    assert julgar(PAGAMENTOS, ("18/01 05:00", "ok"), ("18/01 09:30", "falhou")).situacao == "certo"
    assert julgar(PAGAMENTOS, ("17/01 22:00", "ok")).situacao == "nao_rodou"     # a rodada de antes da hora não vale por ela
    assert julgar(PAGAMENTOS, ("18/01 13:00", "ok")).situacao == "nao_rodou"     # nem a de depois da conferência


def test_o_programa_novo_so_e_cobrado_depois_da_primeira_hora_dele():
    novo = {"nome": "carga-mapa-novo", "descricao": "Confere os prazos do dia. Disparo simulado: {}", "horario": "cron(15 7 * * ? *)",
            "fuso": "America/Sao_Paulo", "ligado": True, "funcao": "carga-mapa-novo", "evento": {}}
    assert agendados.programas(novo) == []        # não grava rodada: vale a métrica da AWS
    nasceu_hoje, nasceu_ontem = Relogio(hora("18/01 09:00"), True), Relogio(hora("17/01 18:00"), True)
    assert julgar("", a=novo, relogio=nasceu_hoje).situacao == "sem_hora"
    v = julgar("", a=novo, relogio=nasceu_ontem)
    assert (v.situacao, v.porque) == ("nao_rodou", "Devia ter rodado em 18/01/2027, às 07:15, e não rodou.")
    _, corpo = agendados.email([(novo, v)], [], AGORA)
    assert "1. carga-mapa-novo\n   Confere os prazos do dia.\n" in corpo and "Não há nenhuma rodada certa registrada." in corpo
    # o plano anual nasceu em 18/12/2026, e a primeira hora dele é em 02/01/2027
    anual, relogio = "carga-mapa-compras-leitor-plano-anual", Relogio(hora("18/12 13:39"), True)
    assert julgar(anual, relogio=relogio, agora=hora("28/12 12:10")).situacao == "sem_hora"
    assert julgar(anual, relogio=relogio, agora=hora("02/01 12:10")).situacao == "nao_rodou"


def test_a_hora_de_antes_do_registro_de_rodada_nao_e_cobrada():
    """As funções passaram a gravar a rodada na madrugada de 24/12/2026, e a última hora do catálogo antes disso foi em 20/12."""
    catalogo = "carga-mapa-compras-catalogo"
    assert julgar(catalogo, agora=hora("25/12 12:10")).situacao == "sem_hora"
    assert julgar(catalogo, agora=hora("26/12 12:10")).situacao == "nao_rodou"


def test_o_relogio_desligado_ou_sumido_na_nuvem_entra_na_lista_e_o_desligado_na_declaracao_nao():
    certa = ("18/01 05:00", "ok")
    v = julgar(PAGAMENTOS, certa, relogio=Relogio(NASCEU, False))
    assert (v.situacao, v.porque) == ("nao_rodou", "O relógio que chama este programa está desligado na nuvem.")
    assert julgar(PAGAMENTOS, certa, relogio=None).porque == "O relógio que chama este programa não existe na nuvem."
    desligado = {**POR_NOME[PAGAMENTOS], "ligado": False}
    assert julgar(PAGAMENTOS, a=desligado, relogio=None).situacao == "desligado"
    assert julgar(PAGAMENTOS, a=desligado, relogio=Relogio(NASCEU, False)).situacao == "desligado"
    assert julgar(PAGAMENTOS, a=desligado).situacao == "nao_rodou"      # ligado na nuvem apesar da declaração: continua sendo conferido


def test_o_programa_de_intervalo_tem_o_intervalo_e_duas_horas_de_folga():
    assert julgar(LACO, ("18/01 09:56", "ok"), ("18/01 11:53", "falhou")).situacao == "certo"
    v = julgar(LACO, ("18/01 09:40", "ok"), ("18/01 11:53", "falhou"))
    assert (v.situacao, v.porque) == ("falhou", "Devia rodar de 15 em 15 minutos. Nas últimas 2 horas nenhuma rodada terminou certa.")
    v = julgar("carga-mapa-leitor-lento-contratos", ("18/01 08:50", "ok"))
    assert (v.situacao, v.porque) == ("nao_rodou", "Devia rodar de hora em hora, e não rodou nas últimas 3 horas.")


def test_na_reserva_vale_a_chamada_certa_das_duas_horas_anteriores():
    """Cada chamada continua a de antes, e a que não tem nada a fazer sai em segundos. Uma falha solta na última não vira e-mail."""
    assert julgar(MANHA, ("18/01 10:40", "ok"), ("18/01 11:20", "falhou"), ("18/01 11:40", "falhou")).situacao == "certo"
    assert julgar(MANHA, ("18/01 09:20", "ok"), ("18/01 11:20", "falhou"), ("18/01 11:40", "falhou")).situacao == "falhou"


def test_a_rodada_de_um_relogio_nao_encobre_a_falta_do_outro_que_chama_o_mesmo_programa():
    da_manha = [(f"18/01 {h}", "ok") for h in ("06:01", "06:20", "06:40", "10:20", "11:40")]   # a das 06:01 é do fluxo diário
    assert julgar(MANHA, *da_manha).situacao == "certo"
    assert julgar(NOITE, *da_manha).situacao == "nao_rodou"
    assert julgar(NOITE, ("17/01 20:20", "falhou"), ("17/01 22:20", "ok"), *da_manha).situacao == "certo"
    # as da noite ficam a 2 horas uma da outra, e é a última que chega à cópia das 23:50
    assert julgar(NOITE, ("17/01 20:20", "ok"), ("17/01 22:20", "falhou"), *da_manha).situacao == "falhou"
    assert julgar(NOITE, ("18/01 08:07", "ok"), *da_manha).situacao == "certo"                 # feita à mão, fora da hora dos outros
    # o plano mensal (dias 1 a 3, às 04:00) e o anual (2 a 4 de janeiro, às 04:30) dividem o nome no registro
    mensal, anual = "carga-mapa-compras-leitor-plano-mensal", "carga-mapa-compras-leitor-plano-anual"
    agora = hora("03/01 12:10")
    assert julgar(mensal, ("03/01 04:30", "ok"), agora=agora).situacao == "nao_rodou"
    assert julgar(anual, ("03/01 04:30", "ok"), agora=agora).situacao == "certo"


# ---------- a nuvem de mentira ----------

class Aws:
    """Os quatro serviços que a conferência usa, com as respostas no formato do boto3, em páginas de dois itens."""

    def __init__(self, relogios=(), fluxos=(), execucoes=None, chamadas=None, erros=None):
        self.paginas = {"list_schedules": ("Schedules", list(relogios)), "list_workflows": ("Workflows", list(fluxos))}
        self.execucoes, self.chamadas, self.erros = execucoes or {}, chamadas or {}, erros or {}
        self.pedidos, self.emails, self.fora = [], [], set()

    def __call__(self, servico, tentativas=3):
        return SimpleNamespace(**{nome: functools.partial(self.pedir, servico, nome) for nome in (
            "list_schedules", "list_workflows", "list_workflow_runs", "get_metric_data", "publish")})

    def pedir(self, servico, operacao, **pedido):
        self.pedidos.append((servico, operacao))
        if servico in self.fora:
            raise RuntimeError(f"An error occurred (AccessDenied) when calling {operacao}")
        if operacao == "publish":
            self.emails.append(pedido)
            return {"MessageId": "1"}
        if operacao == "get_metric_data":
            return self.metrica(**pedido)
        campo, itens = ("WorkflowRuns", self.execucoes[pedido["WorkflowArn"]]) if operacao == "list_workflow_runs" else self.paginas[operacao]
        de = int(pedido.get("NextToken") or 0)
        return {campo: itens[de:de + 2], **({"NextToken": str(de + 2)} if de + 2 < len(itens) else {})}

    def metrica(self, MetricDataQueries, StartTime, EndTime, NextToken=None):  # noqa: N803 - os nomes são os do boto3
        """A primeira página traz as chamadas, e a segunda os erros."""
        consulta = MetricDataQueries[1 if NextToken else 0]
        metrica = consulta["MetricStat"]["Metric"]
        assert consulta["MetricStat"]["Period"] == 300 and StartTime.minute % 5 == StartTime.second == 0
        valores = (self.erros if metrica["MetricName"] == "Errors" else self.chamadas).get(metrica["Dimensions"][0]["Value"], {})
        dentro = {t.astimezone(dt.timezone.utc): v for t, v in valores.items() if StartTime <= t < EndTime}
        return {"MetricDataResults": [{"Id": consulta["Id"], "Timestamps": list(dentro), "Values": list(dentro.values())}],
                **({} if NextToken else {"NextToken": "2"})}


def _execucao(quando: str, estado: str) -> dict:
    return {"RunDetailSummary": {"Status": estado, "CreatedOn": hora(quando), "StartedAt": hora(quando)}}


def _tudo_certo() -> tuple[Aws, dict[str, list[tuple[dt.datetime, str]]]]:
    """A nuvem e o registro de um dia em que todos os programas rodaram certo na última hora deles."""
    chamadas, no_registro, execucoes = {}, {}, {}
    for a in LISTA:
        devido, desde = agendados.janela(a, AGORA)
        inicio = (devido or AGORA - dt.timedelta(minutes=10)) + dt.timedelta(seconds=20)
        for programa in agendados.programas(a):
            no_registro.setdefault(programa, []).append((inicio, "ok"))
        if "funcao" in a:
            redondo = inicio.replace(minute=inicio.minute // 5 * 5, second=0)
            chamadas.setdefault(a["funcao"], {})[redondo] = 1.0
        if "chama" in a:
            execucoes[a["nome"]] = [{"RunDetailSummary": {"Status": "SUCCESS", "CreatedOn": inicio, "StartedAt": inicio}}]
    relogios = [{"Name": a["nome"], "CreationDate": NASCEU, "State": "ENABLED"} for a in LISTA if "chama" not in a]
    fluxos = [{"Name": a["nome"], "CreatedAt": NASCEU, "WorkflowStatus": "READY", "WorkflowArn": a["nome"]} for a in LISTA if "chama" in a]
    return Aws(relogios, fluxos, execucoes, chamadas), no_registro


@pytest.fixture
def roda(monkeypatch, banco_url, capsys):
    """Roda a entrada da função com a AWS de mentira e o registro de rodada num Postgres de verdade, pela função do banco da captação."""
    con = db.conectar("venda", banco_url)
    monkeypatch.setenv(nuvem.VARIAVEL_LAMBDA, "carga-mapa-confere-agendados")
    monkeypatch.setenv(conferencia.VARIAVEL_DO_TOPICO, "arn:do-topico-do-alerta")

    def invocar(funcao, evento, **_):
        assert funcao == "contato-venda-banco" and evento["op"] == "consulta.ler"     # nenhuma outra operação: a conferência só lê
        return {"ok": True, "resultado": banco.executar(con, evento["op"], {"sql": evento["sql"]})}

    def rodar(aws, no_registro, agora=AGORA, lista=None):
        monkeypatch.setattr(agendados, "lista", lambda: lista or LISTA)
        for programa, rodadas in no_registro.items():
            for inicio, estado in rodadas:
                con.execute(f"INSERT INTO {conferencia.TABELA} (job, run_id, inicio, estado) VALUES (%s, %s, %s, %s)",
                            (programa, registro.novo_run_id(), inicio.astimezone(db.FUSO).isoformat(timespec="seconds"), estado))
        monkeypatch.setattr(nuvem, "invocar", invocar)
        monkeypatch.setattr(conferencia, "_cliente", aws)
        return conferencia.handler({"agora": agora.isoformat()})["resultado"]
    yield rodar
    con.close()


def test_com_tudo_certo_nenhum_email_sai(roda):
    aws, no_registro = _tudo_certo()
    resultado = roda(aws, no_registro)
    assert aws.emails == [] and resultado["email"] is None
    assert resultado["programas"] == len(LISTA) and set(resultado["situacoes"].values()) == {"certo"}


def test_um_email_so_com_o_que_nao_rodou_e_o_que_falhou(roda, capsys):
    aws, no_registro = _tudo_certo()
    del no_registro["carga-mapa-compras-copia"]
    no_registro["carga-mapa-compras-leitor pagamentos.ler"] = [(hora("17/01 05:00"), "ok"), (hora("18/01 05:00"), "falhou")]
    tela = "carga-mapa-compras-tela"                                                       # a métrica: chamada nas 2 horas, todas com erro
    aws.chamadas[tela] = {hora("10/01 10:00"): 2.0, hora("18/01 12:00"): 3.0}
    aws.erros[tela] = {hora("18/01 12:00"): 3.0}
    resultado = roda(aws, no_registro)
    assert {nome: s for nome, s in resultado["situacoes"].items() if s != "certo"} == {
        COPIA: "nao_rodou", PAGAMENTOS: "falhou", "carga-mapa-compras-toque-tela": "falhou"}
    (email,) = aws.emails
    assert email["TopicArn"] == "arn:do-topico-do-alerta" and len(email["Subject"]) < 100
    assert email["Subject"] == "PROVA. Programas agendados: 1 não rodou e 2 falharam, em 18/01/2027"
    assert email["Message"] == f"""\
Esta é a conferência de 18/01/2027, às 12:10, dos {len(LISTA)} programas agendados do sistema de compras de Contagem.

NÃO RODARAM

1. Cópia do dia
   Traz as compras e os contratos de Contagem do dia para o banco do sistema.
   Devia ter rodado em 17/01/2027, às 23:50, e não rodou.
   Não há nenhuma rodada certa registrada.
   O nome na nuvem é carga-mapa-compras-rotinas.

RODARAM E FALHARAM

2. Leitor de pagamentos
   Lê no portal da prefeitura quanto ela pagou a cada fornecedor.
   Devia ter rodado em 18/01/2027, às 05:00. Rodou, e terminou com erro.
   A última rodada certa foi em 17/01/2027, às 05:00.
   O nome na nuvem é carga-mapa-compras-leitor-pagamentos.

3. Toque da tela
   Mantém a tela do sistema acordada, para a primeira página não demorar.
   Devia rodar de 5 em 5 minutos. Nas últimas 2 horas nenhuma rodada terminou certa.
   A última rodada certa foi em 10/01/2027, às 10:00.
   O nome na nuvem é carga-mapa-compras-toque-tela.

O programa sai desta lista quando roda certo de novo. No dia em que não há nada a avisar, este e-mail não sai."""
    log = [json.loads(linha) for linha in capsys.readouterr().out.splitlines() if linha.startswith("{")]
    assert log[-1]["confere_agendados"]["situacoes"][COPIA] == "nao_rodou"


def test_o_programa_novo_entra_na_conferencia_sem_ninguem_mexer_nela(roda, copia):
    """Só o arquivo do Terraform muda: o relógio novo sai na lista, a métrica da função dele é lida, e o e-mail diz que ele não rodou."""
    lista = list(copia(FUNCAO_NOVA + RELOGIO_NOVO).values())
    aws, no_registro = _tudo_certo()
    aws.paginas["list_schedules"][1].append({"Name": "carga-mapa-novo", "CreationDate": hora("17/01 18:00"), "State": "ENABLED"})
    aws.chamadas["carga-mapa-novo"] = {hora("18/01 07:15"): 1.0}
    assert roda(aws, no_registro, lista=lista)["situacoes"]["carga-mapa-novo"] == "certo" and aws.emails == []
    aws.chamadas["carga-mapa-novo"] = {}
    resultado = roda(aws, {}, lista=lista)
    assert {nome for nome, s in resultado["situacoes"].items() if s != "certo"} == {"carga-mapa-novo"}
    assert "1. carga-mapa-novo\n   Confere os prazos do dia.\n   Devia ter rodado em 18/01/2027, às 07:15, e não rodou.\n" in resultado["corpo"]


def test_o_fluxo_que_espera_as_tarefas_e_o_que_so_sobe_o_conteiner(roda):
    aws, no_registro = _tudo_certo()
    aws.execucoes["carga-mapa-diario"] = [_execucao("17/01 06:00", "SUCCESS"), _execucao("18/01 06:00", "FAILED"), _execucao("16/01 06:00", "SUCCESS")]
    del no_registro["carga_fonte_fechada"]                                                  # o contêiner subiu e não deixou a linha dele
    no_registro["carga_cidades_dos_consorcios"], aws.execucoes["carga-mapa-mensal"] = [], []   # e este fluxo nem começou
    resultado = roda(aws, no_registro)
    assert {nome: s for nome, s in resultado["situacoes"].items() if s != "certo"} == {
        "carga-mapa-diario": "falhou", "carga-mapa-fontes-fechadas": "falhou", "carga-mapa-mensal": "nao_rodou"}
    assert "Rodou, e terminou com erro.\n   A última rodada certa foi em 17/01/2027, às 06:00." in resultado["corpo"]
    assert "Devia ter rodado em 17/01/2027, às 21:00. Rodou, e não chegou ao fim." in resultado["corpo"]


def test_a_leitura_que_falha_nao_esconde_os_outros_e_nao_e_tentada_em_cada_programa(roda, capsys):
    aws, no_registro = _tudo_certo()
    aws.fora = {"cloudwatch"}
    del no_registro["carga-mapa-compras-copia"]
    resultado = roda(aws, no_registro)
    sem_conferir = {nome for nome, s in resultado["situacoes"].items() if s == "sem_conferir"}
    assert sem_conferir == {a["nome"] for a in LISTA if "funcao" in a and not agendados.programas(a)}
    assert aws.pedidos.count(("cloudwatch", "get_metric_data")) == 1
    assert aws.emails[0]["Subject"] == f"PROVA. Programas agendados: 1 não rodou e {len(sem_conferir)} ficaram sem conferir, em 18/01/2027"
    assert re.search(r"FICARAM SEM CONFERIR\n\n.+\n\n2\. (.+\n)*\d+\. Toque da busca por sentido\n", resultado["corpo"])
    assert "carga-mapa-compras-toque-tela: RuntimeError: An error occurred (AccessDenied)" in capsys.readouterr().err


def test_o_email_que_nao_sai_vira_erro_da_funcao_para_o_alarme_avisar(roda):
    aws, no_registro = _tudo_certo()
    del no_registro["carga-mapa-compras-copia"]
    aws.fora = {"sns"}
    with pytest.raises(RuntimeError, match="publish"):
        roda(aws, no_registro)
    assert aws.pedidos.count(("sns", "publish")) == 1


def test_a_ultima_rodada_certa_aparece_mesmo_depois_de_muitas_falhas(roda):
    aws, no_registro = _tudo_certo()
    no_registro["carga-mapa-laco-pncp"] = [(hora("10/01 05:00"), "ok")] + [
        (AGORA - n * dt.timedelta(minutes=12), "falhou") for n in range(500, 0, -1)]
    resultado = roda(aws, no_registro)
    assert resultado["situacoes"][LACO] == "falhou" and "A última rodada certa foi em 10/01/2027, às 05:00." in resultado["corpo"]


def test_o_evento_do_relogio_e_vazio_e_so_o_campo_agora_e_aceito(monkeypatch):
    monkeypatch.delenv(nuvem.VARIAVEL_LAMBDA, raising=False)
    agora, prova = conferencia._agora({})
    assert not prova and abs(agora - dt.datetime.now(db.FUSO)) < dt.timedelta(minutes=1)
    for errado in ({"op": "conferir"}, {"agora": "2026-12-26T12:10:00"}, "texto"):
        with pytest.raises((EventoInvalido, ValueError)):
            conferencia._agora(errado)
    with pytest.raises(RuntimeError, match="so roda na nuvem"):
        conferencia.handler({})


def test_as_leituras_sao_tentadas_de_novo_e_o_email_nao(monkeypatch):
    """O e-mail repetido depois de um tempo esgotado sairia duas vezes. No boto3, total_max_attempts conta a primeira vez."""
    clientes = []
    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(client=lambda servico, config: clientes.append((servico, config))))
    monkeypatch.setitem(sys.modules, "botocore", ModuleType("botocore"))
    monkeypatch.setitem(sys.modules, "botocore.config", SimpleNamespace(Config=lambda **campos: campos["retries"]["total_max_attempts"]))
    conferencia._cliente("scheduler")
    conferencia._cliente("sns", tentativas=1)
    assert clientes == [("scheduler", 3), ("sns", 1)]


def test_o_maior_assunto_cabe_no_limite_do_email():
    v = agendados.Veredito("nao_rodou"), agendados.Veredito("falhou")
    assunto, _ = agendados.email([(a, x) for a in LISTA for x in v], LISTA, AGORA, prova=True)
    assert len(assunto) < 100 and "\n" not in assunto


# ---------- o Terraform da peça ----------

TF = (TERRAFORM / "confere_agendados.tf").read_text(encoding="utf-8")


def test_a_permissao_e_so_de_leitura_e_de_envio_ao_topico_do_alerta():
    politica = re.search(r'data "aws_iam_policy_document" "confere_agendados" \{(.+?)\n\}', TF, re.DOTALL).group(1)
    acoes = set(re.findall(r'"([a-z-]+:[A-Za-z]+)"', politica))
    assert acoes == {"logs:CreateLogStream", "logs:PutLogEvents", "lambda:InvokeFunction", "cloudwatch:GetMetricData", "scheduler:ListSchedules",
                     "airflow-serverless:ListWorkflows", "airflow-serverless:ListWorkflowRuns", "sns:Publish"}
    invoca = politica[politica.index('"lambda:InvokeFunction"'):]
    assert "resources = [local.arn_da_funcao_banco]" in invoca[:120] and "resources = [aws_sns_topic.alerta.arn]" in politica


def test_a_conferencia_que_nao_roda_ou_que_falha_avisa_pelo_mesmo_email():
    tipos = re.findall(r'^resource "(\w+)" "(\w+)"', TF, re.MULTILINE)
    assert [nome for tipo, nome in tipos if tipo == "aws_cloudwatch_metric_alarm"] == ["confere_agendados_com_erro", "confere_agendados_nao_rodou"]
    alarme = re.search(r'"confere_agendados_nao_rodou" \{(.+?)\n\}', TF, re.DOTALL).group(1)
    for linha in ('metric_name         = "Invocations"', "period              = 3600", "evaluation_periods  = 26", "datapoints_to_alarm = 26",
                  'comparison_operator = "LessThanThreshold"', 'treat_missing_data  = "breaching"', "alarm_actions       = [aws_sns_topic.alerta.arn]"):
        assert linha in alarme
    assert TF.count("maximum_retry_attempts = 0") == 2       # nem o relógio nem a AWS repetem: o e-mail é um só
    assert not {"aws_db_instance", "aws_dynamodb_table", "aws_sns_topic", "aws_sns_topic_subscription"} & {tipo for tipo, _ in tipos}
