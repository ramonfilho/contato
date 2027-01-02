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
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from carga_mapa import fontes, leitor_lento
from contato import agendados, db, nova_tentativa, nuvem, registro
from contato.agendados import Relogio, Rodada
from contato.lambdas import EventoInvalido, banco
from contato.lambdas import confere_agendados as conferencia
from tests.test_lista_dos_agendados import FUNCAO_NOVA, RELOGIO_NOVO, copia, lista_dos_agendados  # noqa: F401 - copia é uma fixture

RAIZ = Path(__file__).resolve().parents[1]
TERRAFORM = RAIZ / "carga_mapa" / "terraform"
PAGAMENTOS, COPIA, LACO = "carga-mapa-compras-leitor-pagamentos", "carga-mapa-compras-rotinas", "carga-mapa-laco-pncp"
MANHA, NOITE = "carga-mapa-reserva-pncp", "carga-mapa-reserva-pncp-noite"
MENSAL, CONTRATOS_ANTIGOS = "carga-mapa-mensal", "carga-mapa-leitor-lento-contratos"
CINCO_MINUTOS = dt.timedelta(minutes=5)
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
    """O veredito de um programa com estas rodadas dele."""
    a = a or POR_NOME[nome]
    programa = (agendados.programas_que_julgam(a) or [""])[0]
    return agendados.julgar(a, [Rodada(hora(quando), estado, programa) for quando, estado in rodadas], relogio, agora)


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
    # o fluxo que espera as tarefas é julgado pela AWS. O que só sobe o contêiner é julgado pelo que roda dentro dele.
    julgam = {a["nome"]: agendados.programas_que_julgam(a) for a in LISTA if "chama" in a}
    assert {"carga-mapa-diario": [], MENSAL: ["varredura_receita", "varredura_tse"],
            "carga-mapa-fontes-fechadas": ["carga_fonte_fechada", "chegada_dos_precos"]}.items() <= julgam.items()
    assert set(fontes.NO_REGISTRO.values()) <= set(agendados.PARTES) <= registro.PROGRAMAS


def test_cada_relogio_tem_no_registro_um_nome_so_dele():
    """Com um nome para dois relógios, a rodada de um conta para o outro. A função que ganhar um segundo relógio cai aqui até gravar cada chamada
    com um nome, como a reserva (carga_mapa/laco.py) e a rotina do plano (contato/lambdas/compras_leitor.py)."""
    donos = [(programa, a["nome"]) for a in LISTA for programa in agendados.programas_que_julgam(a)]
    assert {nome for programa, nome in donos if dict(donos)[programa] != nome} == set(), "dois relógios com o mesmo nome no registro"
    assert {dict((n, p) for p, n in donos)[nome] for nome in (MANHA, NOITE)} == {"carga-mapa-reserva-pncp", "carga-mapa-reserva-pncp hoje"}


def test_o_tempo_maximo_das_varreduras_e_o_teto_do_terraform():
    declaracao = lista_dos_agendados.Declaracao(TERRAFORM)
    assert {programa: registro.TEMPO_MAXIMO_S[programa] for programa in fontes.NO_REGISTRO.values()} == {
        f"varredura_{fonte}": 3600 * declaracao.variavel(f"teto_{fonte}_horas") for fonte in ("receita", "tse")}


def test_as_horas_paradas_sao_as_que_a_propria_funcao_le():
    assert [a["nome"] for a in LISTA if "paradas" in a] == [CONTRATOS_ANTIGOS]
    da_funcao = leitor_lento.opcoes_do_ambiente({"CARGA_LENTO_HORAS_PARADAS": lista_dos_agendados.Declaracao(TERRAFORM).variavel(
        "horas_paradas_leitor_lento_contratos")})
    a = POR_NOME[CONTRATOS_ANTIGOS]
    for minutos in range(0, 24 * 60, 5):
        quando = hora("18/01 00:00") + dt.timedelta(minutes=minutos)
        assert agendados.parado(a, quando) == agendados.parado(a, quando.astimezone(dt.timezone.utc)) == leitor_lento.hora_parada(da_funcao, quando)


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


@pytest.mark.parametrize("horario, fuso", [
    ("cron(0 5 L * ? *)", "UTC"), ("cron(0 25 * * ? *)", "UTC"), ("cron(0 5 * * *)", "UTC"), ("at(2027-01-01T00:00:00)", "UTC"),
    ("cron(0 5 * * ? *)", "Asia/Tokyo")])
def test_o_horario_que_a_conferencia_nao_sabe_ler_levanta_erro(horario, fuso):
    with pytest.raises(agendados.HorarioDesconhecido):
        next(agendados.horas_previstas(horario, fuso, AGORA))


def test_as_12_10_toda_rotina_da_madrugada_e_da_manha_ja_acabou():
    """Em qualquer dia, a hora devida de cada programa é a última antes da conferência: nenhuma ainda pode estar rodando, contado o tempo máximo
    dela. Antes das 12:05 a carga das 06:00, que pode durar 6 horas, ficaria para o dia seguinte. A parte do TSE, no dia 16, é a exceção
    (test_as_duas_varreduras_no_dia_16_as_12_10)."""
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
    v = julgar(PAGAMENTOS, ("16/01 11:00", "ok"), ("17/01 11:00", "ok"))
    assert (v.situacao, v.devido, v.ultima_certa) == ("nao_rodou", hora("18/01 11:00"), hora("17/01 11:00"))
    assert v.porque == "Devia ter rodado em 18/01/2027, às 11:00, e não rodou."


def test_o_programa_que_rodou_e_falhou():
    v = julgar(PAGAMENTOS, ("17/01 11:00", "ok"), ("18/01 11:00", "falhou"), ("18/01 11:16", "falhou"))
    assert (v.situacao, v.ultima_certa) == ("falhou", hora("17/01 11:00"))
    assert v.porque == "Devia ter rodado em 18/01/2027, às 11:00. Rodou, e terminou com erro."
    assert julgar(PAGAMENTOS, ("18/01 11:00", "rodando")).porque.endswith("Rodou, e não chegou ao fim.")


def test_o_programa_que_rodou_certo_na_hora_ou_a_mao_depois():
    assert julgar(PAGAMENTOS, ("18/01 11:00", "ok")).situacao == "certo"
    assert julgar(PAGAMENTOS, ("18/01 11:00", "falhou"), ("18/01 11:50", "ok")).situacao == "certo"
    assert julgar(PAGAMENTOS, ("18/01 11:00", "ok"), ("18/01 11:50", "falhou")).situacao == "certo"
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
    assert "1. carga-mapa-novo\n   Confere os prazos do dia.\n" in corpo and "A conferência não achou nenhuma rodada certa dele." in corpo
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
    v = julgar("carga-mapa-leitor-pregao-concorrencia-inexigibilidade", ("18/01 08:50", "ok"))
    assert (v.situacao, v.porque) == ("nao_rodou", "Devia rodar de hora em hora, e não rodou nas últimas 3 horas.")


def test_na_reserva_vale_a_chamada_certa_das_duas_horas_anteriores():
    """Cada chamada continua a de antes, e a que não tem nada a fazer sai em segundos. Uma falha solta na última não vira e-mail."""
    assert julgar(MANHA, ("18/01 10:40", "ok"), ("18/01 11:20", "falhou"), ("18/01 11:40", "falhou")).situacao == "certo"
    assert julgar(MANHA, ("18/01 09:20", "ok"), ("18/01 11:20", "falhou"), ("18/01 11:40", "falhou")).situacao == "falhou"


def test_na_reserva_da_noite_vale_a_ultima_chamada():
    """As da noite ficam a 2 horas uma da outra, e é a das 22:20 que leva a compra do dia à cópia das 23:50."""
    assert julgar(NOITE, ("17/01 20:20", "falhou"), ("17/01 22:20", "ok")).situacao == "certo"
    assert julgar(NOITE, ("17/01 20:20", "ok"), ("17/01 22:20", "falhou")).situacao == "falhou"
    assert julgar(NOITE, ("17/01 20:20", "ok")).situacao == "nao_rodou"


def test_a_rodada_em_andamento_nao_conta_a_favor_nem_contra():
    """A rodada à mão que ainda está dentro dos 15 minutos da função não vira falha, e também não esconde a falha da madrugada."""
    assert julgar(PAGAMENTOS, ("18/01 12:05", "rodando")).situacao == "rodando"
    v = julgar(PAGAMENTOS, ("18/01 11:00", "falhou"), ("18/01 12:05", "rodando"))
    assert (v.situacao, v.porque) == ("falhou", "Devia ter rodado em 18/01/2027, às 11:00. Rodou, e terminou com erro.")
    assert julgar(PAGAMENTOS, ("18/01 11:49", "rodando")).porque.endswith("Rodou, e não chegou ao fim.")
    assert julgar(LACO, ("18/01 12:08", "rodando")).situacao == "rodando"


@pytest.mark.parametrize("certas, com_erro, situacao, porque", [
    (25, 0, "certo", ""), (20, 5, "certo", ""), (20, 0, "certo", ""),
    (19, 0, "nao_rodou", "Nas últimas 2 horas só houve chamada em 19 das 25 vezes."),
    (1, 0, "nao_rodou", "Nas últimas 2 horas só houve chamada em 1 das 25 vezes."),
    (0, 0, "nao_rodou", "e não rodou nas últimas 2 horas."),
    (19, 6, "falhou", "Nas últimas 2 horas a chamada só terminou certa em 19 das 25 vezes."),
    (0, 25, "falhou", "Nas últimas 2 horas nenhuma rodada terminou certa."),
])
def test_o_toque_precisa_de_chamada_certa_em_20_das_25_janelas(certas, com_erro, situacao, porque):
    """De 21 a 24/12/2026, com o toque ligado, as 25 janelas tinham chamada. Só com o uso das pessoas seriam no máximo 13."""
    rodadas = [Rodada(AGORA - (n + 1) * CINCO_MINUTOS, "ok" if n < certas else "falhou") for n in range(certas + com_erro)]
    for a in (a for a in LISTA if a["horario"] == "rate(5 minutes)"):
        v = agendados.julgar(a, rodadas, Relogio(NASCEU, True), AGORA)
        assert v.situacao == situacao and v.porque.endswith(porque) and v.porque.startswith("Devia rodar de 5 em 5 minutos" if porque else "")


def test_o_programa_de_intervalo_maior_visto_pela_metrica_tem_a_mesma_regra():
    novo = {"nome": "carga-mapa-novo", "descricao": "Lê.", "fuso": "UTC", "ligado": True, "funcao": "carga-mapa-novo", "evento": {}}
    assert {horario: agendados.chamadas_esperadas({**novo, "horario": horario}) for horario in (
        "rate(1 minute)", "rate(15 minutes)", "rate(1 hour)", "rate(1 day)", "cron(0 5 * * ? *)")} == {
        "rate(1 minute)": 24, "rate(15 minutes)": 9, "rate(1 hour)": 3, "rate(1 day)": 1, "cron(0 5 * * ? *)": 1}
    assert all(agendados.chamadas_esperadas(a) == (25 if a["horario"] == "rate(5 minutes)" else 1) for a in LISTA)


def _do_leitor_antigo(estado: str, ate: dt.datetime) -> list[Rodada]:
    """As rodadas de 5 dias do leitor dos contratos antigos, aos 30 minutos de cada hora. A da hora parada sai certa sem ler nada."""
    (programa,) = agendados.programas_que_julgam(POR_NOME[CONTRATOS_ANTIGOS])
    comeco = ate.replace(minute=30) - dt.timedelta(days=5)
    horas = [comeco + dt.timedelta(hours=n) for n in range(5 * 24 + 1)]
    return [Rodada(h, "ok" if leitor_lento.hora_parada(leitor_lento.Opcoes(), h) else estado, programa) for h in horas if h <= ate]


def test_o_leitor_dos_contratos_antigos_e_julgado_so_pelas_horas_de_trabalho():
    """Em qualquer hora do dia: com o trabalho falhando ele falhou, e com tudo certo não há aviso falso."""
    a, relogio = POR_NOME[CONTRATOS_ANTIGOS], Relogio(NASCEU, True)
    for minutos in range(0, 24 * 60, 7):
        agora = AGORA + dt.timedelta(minutes=minutos)
        assert agendados.julgar(a, _do_leitor_antigo("ok", agora), relogio, agora).situacao == "certo", agora
        assert agendados.julgar(a, _do_leitor_antigo("falhou", agora), relogio, agora).situacao == "falhou", agora
        so_as_paradas = [r for r in _do_leitor_antigo("falhou", agora) if r.estado == "ok"]
        assert agendados.julgar(a, so_as_paradas, relogio, agora).situacao == "nao_rodou", agora
    assert agendados.janela(a, AGORA) == (None, hora("18/01 03:10"))      # 10 minutos depois das 12:00, e 2 h 50 min até as 06:00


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
        devido, _ = agendados.janela(a, AGORA)
        inicio = (devido or AGORA - dt.timedelta(minutes=10)) + dt.timedelta(seconds=20)
        for programa in agendados.programas(a):
            no_registro.setdefault(programa, []).append((inicio, "ok"))
        if "funcao" in a:   # uma chamada por janela de 5 minutos no programa de intervalo, como a do toque
            redondo = inicio.replace(minute=inicio.minute // 5 * 5, second=0)
            chamadas.setdefault(a["funcao"], {}).update({redondo: 1.0} if devido else {AGORA - n * CINCO_MINUTOS: 1.0 for n in range(1, 26)})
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



def test_dos_pagamentos_vale_a_ultima_das_quatro_horas_do_dia():
    """26/12/2026: o relógio chama às 5, 7, 9 e 11 horas, e a rodada que acha o dia já lido sai certa. A queda que a rodada seguinte resolve não vira e-mail."""
    caiu, leu, ja_lido = ("18/01 05:00", "falhou"), ("18/01 07:00", "ok"), (("18/01 09:00", "ok"), ("18/01 11:00", "ok"))
    assert julgar(PAGAMENTOS, caiu, leu, *ja_lido).situacao == "certo"
    v = julgar(PAGAMENTOS, *((f"18/01 {h:02d}:00", "falhou") for h in (5, 7, 9, 11)))
    assert (v.situacao, v.porque) == ("falhou", "Devia ter rodado em 18/01/2027, às 11:00. Rodou, e terminou com erro.")


def test_um_email_so_com_o_que_nao_rodou_e_o_que_falhou(roda, capsys):
    aws, no_registro = _tudo_certo()
    del no_registro["carga-mapa-compras-copia"]
    no_registro["carga-mapa-compras-leitor pagamentos.ler"] = [(hora("17/01 11:00"), "ok"), (hora("18/01 11:00"), "falhou")]
    tela = "carga-mapa-compras-tela"                                                       # a métrica: chamada nas 2 horas, todas com erro
    aws.erros[tela] = dict(aws.chamadas[tela])
    aws.chamadas[tela][hora("10/01 10:00")] = 2.0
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
   A conferência não achou nenhuma rodada certa dele.
   O nome na nuvem é carga-mapa-compras-rotinas.

RODARAM E FALHARAM

2. Leitor de pagamentos
   Lê no portal da prefeitura quanto ela pagou a cada fornecedor, e copia do governo quem está abrindo registro de preços.
   Devia ter rodado em 18/01/2027, às 11:00. Rodou, e terminou com erro.
   A última rodada certa foi em 17/01/2027, às 11:00.
   O nome na nuvem é carga-mapa-compras-leitor-pagamentos.

3. Toque da tela
   Mantém a tela do sistema acordada, para a primeira página não demorar.
   Devia rodar de 5 em 5 minutos. Nas últimas 2 horas nenhuma rodada terminou certa.
   A última chamada certa, do relógio ou do uso das pessoas, foi em 10/01/2027, às 10:00.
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
    no_registro["varredura_receita"], no_registro["varredura_tse"], aws.execucoes[MENSAL] = [], [], []   # e este fluxo nem começou
    resultado = roda(aws, no_registro)
    assert {nome: s for nome, s in resultado["situacoes"].items() if s != "certo"} == {
        "carga-mapa-diario": "falhou", "carga-mapa-fontes-fechadas": "falhou", MENSAL: "nao_rodou"}
    assert "Rodou, e terminou com erro.\n   A última rodada certa foi em 17/01/2027, às 06:00." in resultado["corpo"]
    assert "Devia ter rodado em 17/01/2027, às 21:00. A carga dos arquivos do Mac não chegou ao fim." in resultado["corpo"]


def test_a_chegada_dos_precos_que_nao_rodou_no_mesmo_conteiner_sai_no_e_mail(roda):
    aws, no_registro = _tudo_certo()
    del no_registro["chegada_dos_precos"]
    resultado = roda(aws, no_registro)
    assert {nome for nome, s in resultado["situacoes"].items() if s != "certo"} == {"carga-mapa-fontes-fechadas"}
    assert "às 21:00. A chegada dos preços ao sistema de compras não chegou ao fim." in resultado["corpo"]


# ---------- os cinco achados da conferência independente de 24/12/2026, pela entrada da função ----------

def _rodou(no_registro: dict, nome: str, *rodadas: tuple[str, str]) -> None:
    """Põe no registro as rodadas de um relógio, com o nome que o código da função dele grava."""
    no_registro.setdefault(_programa_no_codigo(POR_NOME[nome]), []).extend((hora(quando), estado) for quando, estado in rodadas)


@pytest.fixture
def varre(monkeypatch, banco_url, tmp_path):
    """Uma varredura do fluxo mensal, chamada como o contêiner a chama, com os comandos de mentira e a hora dada."""
    monkeypatch.setenv(nova_tentativa.VARIAVEL_DO_CONTEINER, "http://169.254.170.2/v4/conteiner")
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", banco_url)
    monkeypatch.delenv("CARGA_BALDE", raising=False)
    padroes = fontes.rodar.__defaults__

    def varrer(fonte, quando, *mais, falha=lambda modulo: False):
        monkeypatch.setattr(fontes.rodar, "__defaults__", (*padroes[:-1], lambda comando: int(falha(comando[2]))))
        monkeypatch.setattr(db, "agora_iso", lambda: hora(quando).isoformat(timespec="seconds"))
        return fontes.main([fonte, "--pasta", str(tmp_path), *mais])
    return varrer


def _sem_a_mensal() -> tuple[Aws, dict]:
    """Tudo certo, menos a carga mensal, que ainda não tem a linha de nenhuma varredura. A das cidades dos consórcios, que roda no fim da
    varredura da Receita e só lê o banco, está certa."""
    aws, no_registro = _tudo_certo()
    for programa in agendados.programas(POR_NOME[MENSAL]):
        del no_registro[programa]
    return aws, {**no_registro, "carga_cidades_dos_consorcios": [(hora("16/01 09:20"), "ok")]}


def test_achado_1_a_carga_mensal_com_a_receita_inteira_em_falha_sai_no_email(roda, varre):
    """agendados-A1: 29 dos 30 comandos da Receita falharam, e a conferência dizia certo, porque só olhava o último."""
    aws, no_registro = _sem_a_mensal()
    assert varre("receita", "16/12 06:02") == varre("tse", "16/12 09:10") == 0
    assert varre("receita", "16/01 06:02", falha=lambda modulo: modulo != "contato.jobs.carga_cidades_dos_consorcios") == 1
    assert varre("tse", "16/01 09:30") == 0
    resultado = roda(aws, no_registro)
    assert {nome for nome, s in resultado["situacoes"].items() if s != "certo"} == {MENSAL}
    assert resultado["email"] == "PROVA. Programas agendados: 1 falhou, em 18/01/2027"
    assert ("Devia ter rodado em 16/01/2027, às 06:00. A parte da Receita terminou com erro.\n"
            "   A última rodada certa foi em 16/12/2026, às 06:02.") in resultado["corpo"]


def test_a_carga_mensal_so_sai_do_email_com_as_duas_partes_certas(roda, varre):
    aws, no_registro = _sem_a_mensal()
    assert varre("receita", "16/01 06:02") == 0 and varre("tse", "16/01 09:30", falha=lambda modulo: True) == 1
    assert "Devia ter rodado em 16/01/2027, às 06:00. A parte do TSE terminou com erro.\n" in roda(aws, no_registro)["corpo"]
    assert varre("tse", "17/01 10:00", "--ufs", "MG") == varre("tse", "17/01 11:00", "--mes", "2026-12") == 0
    assert roda(aws, {})["situacoes"][MENSAL] == "falhou"                              # uma UF ou outro mês não prova a carga do mês
    assert varre("tse", "17/01 12:00") == 0                                             # refeita à mão, só a parte que falhou
    assert roda(aws, {})["situacoes"][MENSAL] == "certo"


def test_as_duas_varreduras_no_dia_16_as_12_10(roda):
    """A Receita tem até as 12:00, e o TSE roda depois dela, por até 1 hora: a parte que ainda roda só é julgada no dia seguinte."""
    dia_16, dia_17 = hora("16/01 12:10"), hora("17/01 12:10")

    def situacao(agora, **linhas):
        aws, no_registro = _sem_a_mensal()
        no_registro.update({f"varredura_{fonte}": [(hora(quando), estado)] for fonte, (quando, estado) in linhas.items()})
        v = next(v for a, v in conferencia.conferir([POR_NOME[MENSAL]], conferencia.Leituras(aws, lambda pedido: {"linhas": [
            [inicio.isoformat(), estado] for programa, rodadas in no_registro.items() if f"job = '{programa}'" in pedido["sql"]
            for inicio, estado in rodadas]}), agora)[0])
        return v.situacao, v.porque.partition("às 06:00")[2]
    assert situacao(dia_16, receita=("16/01 06:02", "ok"), tse=("16/01 11:50", "rodando")) == ("rodando", "")
    assert situacao(dia_17, receita=("16/01 06:02", "ok"), tse=("16/01 11:50", "rodando")) == ("falhou", ". A parte do TSE não chegou ao fim.")
    # o teto de 6 horas matou a Receita, e a linha dela ficou aberta
    assert situacao(dia_16, receita=("16/01 06:02", "rodando"), tse=("16/01 12:02", "rodando")) == ("falhou", ". A parte da Receita não chegou ao fim.")
    # o contêiner subiu e nenhuma linha entrou
    assert situacao(dia_16) == ("rodando", "") and situacao(dia_17) == ("falhou", ". Rodou, e não chegou ao fim.")


def test_a_varredura_grava_a_linha_so_com_os_arquivos_que_a_imagem_das_fontes_leva(tmp_path, banco_url):
    """O contêiner tem de carga_mapa só o que o Dockerfile copia. Um arquivo que faltasse viraria "sem registro" no log, sem erro, e a carga mensal
    sairia no e-mail como se não tivesse chegado ao fim. O usuário do contêiner é o restrito, que não cria tabela."""
    db.conectar("venda", banco_url).close()
    da_imagem, = [linha.split()[1:-1] for linha in (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8").splitlines()
                  if linha.startswith("COPY __init__.py") and linha.endswith(" /app/carga_mapa/")]
    for pasta in ("carga_mapa", "bin"):
        (tmp_path / pasta).mkdir()
    for arquivo in da_imagem:
        shutil.copy2(RAIZ / "carga_mapa" / arquivo, tmp_path / "carga_mapa")
    comando = tmp_path / "bin" / "python"          # os 29 comandos da varredura do TSE, que aqui não fazem nada
    comando.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    comando.chmod(0o755)
    ambiente = {"PATH": f"{comando.parent}:/usr/bin:/bin", "HOME": str(tmp_path), "PYTHONPATH": str(RAIZ), "CONTATO_VENDA_BANCO_URL": banco_url,
                "CONTATO_INSTANCIA": "venda", "CONTATO_BANCO_RESTRITO": "1", nova_tentativa.VARIAVEL_DO_CONTEINER: "http://169.254.170.2/v4/conteiner"}
    saida = subprocess.run([sys.executable, "-m", "carga_mapa.fontes", "tse", "--pasta", str(tmp_path / "dados")], cwd=tmp_path, env=ambiente,
                           capture_output=True, text=True, timeout=60)
    assert saida.returncode == 0 and saida.stderr == "", saida.stderr[-600:]
    con = db.conectar("venda", banco_url)
    linhas = [tuple(linha) for linha in con.execute(f"SELECT job, estado, erro FROM {conferencia.TABELA}")]
    con.close()
    assert linhas == [("varredura_tse", "ok", None)]


def test_a_varredura_do_mac_e_a_do_fluxo_diario_nao_deixam_linha(varre, monkeypatch, banco_url):
    assert varre("sapl", "16/01 06:02") == 0 and varre("dom_amm", "16/01 06:02", falha=lambda modulo: True) == 1
    monkeypatch.delenv(nova_tentativa.VARIAVEL_DO_CONTEINER)
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", "postgresql://ninguem@127.0.0.1:1/banco_do_ar")
    assert varre("receita", "16/01 06:02") == 0 and varre("tse", "16/01 06:02", falha=lambda modulo: True) == 1
    con = db.conectar("venda", banco_url)
    assert con.execute(f"SELECT count(*) AS n FROM {conferencia.TABELA}").fetchone()["n"] == 0
    con.close()


@pytest.mark.parametrize("nome", [a["nome"] for a in LISTA if a["horario"] == "rate(5 minutes)"])
def test_achado_2_o_toque_parado_com_gente_usando_a_funcao_sai_no_email(roda, nome):
    """agendados-A2 e o primeiro limite do A5: uma chamada qualquer nas 2 horas bastava. 13 janelas com uso é o máximo medido de 21 a 24/12/2026."""
    aws, no_registro = _tudo_certo()
    com_uso = (1, 2, 3, 4, 8, 9, 10, 13, 14, 18, 19, 20, 24)
    aws.chamadas[POR_NOME[nome]["funcao"]] = {hora("18/01 09:50"): 1.0, **{AGORA - n * CINCO_MINUTOS: 4.0 for n in com_uso}}
    resultado = roda(aws, no_registro)
    assert {n: s for n, s in resultado["situacoes"].items() if s != "certo"} == {nome: "nao_rodou"}
    assert "Devia rodar de 5 em 5 minutos. Nas últimas 2 horas só houve chamada em 13 das 25 vezes.\n" in resultado["corpo"]


def test_achado_3_a_chamada_atrasada_da_manha_nao_encobre_a_noite_que_falhou(roda):
    """agendados-A3: com um nome só no registro, a chamada das 09:20 que começava às 09:35 contava como se fosse da noite."""
    aws, no_registro = _tudo_certo()
    for nome in (MANHA, NOITE):
        no_registro.pop(_programa_no_codigo(POR_NOME[nome]), None)
    _rodou(no_registro, NOITE, *((f"17/01 {h}:20", "falhou") for h in (16, 18, 20, 22)))
    _rodou(no_registro, MANHA, ("18/01 06:01", "ok"), ("18/01 09:35", "ok"), ("18/01 11:40", "ok"))
    resultado = roda(aws, no_registro)
    assert {n: s for n, s in resultado["situacoes"].items() if s != "certo"} == {NOITE: "falhou"}
    assert "Devia ter rodado em 17/01/2027, às 22:20. Rodou, e terminou com erro." in resultado["corpo"]


def test_achado_3_a_noite_refeita_a_mao_de_manha_sai_do_email(roda):
    """agendados-A16: a rodada à mão das 09:24, 4 minutos depois de uma chamada da manhã, contava como da manhã, e a noite seguia no e-mail."""
    aws, no_registro = _tudo_certo()
    for nome in (MANHA, NOITE):
        no_registro.pop(_programa_no_codigo(POR_NOME[nome]), None)
    _rodou(no_registro, NOITE, ("17/01 22:20", "falhou"), ("18/01 09:24", "ok"))
    _rodou(no_registro, MANHA, ("18/01 09:20", "ok"), ("18/01 11:40", "ok"))
    resultado = roda(aws, no_registro)
    assert resultado["situacoes"][NOITE] == "certo" and aws.emails == []


def test_achado_4_o_leitor_dos_contratos_antigos_que_so_acerta_na_hora_parada_sai_no_email(roda):
    """agendados-A13: às 12:10 as 3 últimas horas só têm rodada da hora parada, que sai certa sem ler nada. A falha de 5 dias não aparecia."""
    aws, no_registro = _tudo_certo()
    comeco = hora("13/01 12:30")
    horas = [comeco + dt.timedelta(hours=n) for n in range(5 * 24)]
    no_registro[_programa_no_codigo(POR_NOME[CONTRATOS_ANTIGOS])] = [(hora("13/01 05:30"), "ok")] + [
        (h, "ok" if leitor_lento.hora_parada(leitor_lento.Opcoes(), h) else "falhou") for h in horas]
    resultado = roda(aws, no_registro)
    assert {n: s for n, s in resultado["situacoes"].items() if s != "certo"} == {CONTRATOS_ANTIGOS: "falhou"}
    assert ("Devia rodar de hora em hora, menos das 6 às 12 horas. Nas últimas 3 horas de trabalho nenhuma rodada terminou certa.\n"
            "   A última rodada certa foi em 13/01/2027, às 05:30.") in resultado["corpo"]


def test_achado_5_a_conferencia_recusa_toda_operacao_do_banco_que_nao_seja_a_de_leitura():
    """agendados-A4: a permissão da AWS alcança as operações da função do banco da captação inteira, e muitas gravam."""
    passaram = []
    leituras = conferencia.Leituras(Aws(), lambda pedido: passaram.append(pedido) or {"linhas": []})
    assert len(banco.OPERACOES) > 50 and "runs.fechar" in banco.OPERACOES
    for op in banco.OPERACOES:
        if op != "consulta.ler":
            with pytest.raises(PermissionError, match="so pede consulta.ler"):
                leituras.pedir({"op": op})
    assert passaram == []
    assert leituras.do_registro("carga-mapa-laco-pncp") == [] and [pedido["op"] for pedido in passaram] == ["consulta.ler"]


def test_o_nome_novo_no_registro_so_e_cobrado_depois_de_a_conferencia_nascer(roda):
    """Publicada às 10:00, ela não tem a rodada das 22:20 da véspera com o nome novo. O e-mail do primeiro dia diria que a noite não rodou."""
    aws, no_registro = _tudo_certo()
    del no_registro[_programa_no_codigo(POR_NOME[NOITE])]
    propria = next(r for r in aws.paginas["list_schedules"][1] if r["Name"] == agendados.PROPRIA)
    propria["CreationDate"] = hora("18/01 10:00")
    situacoes = roda(aws, no_registro)["situacoes"]
    assert (situacoes[NOITE], situacoes[MANHA], situacoes[MENSAL]) == ("sem_hora", "certo", "sem_hora")
    propria["CreationDate"] = hora("17/01 21:00")
    assert roda(aws, {})["situacoes"][NOITE] == "nao_rodou"


def test_a_leitura_que_falha_nao_esconde_os_outros_e_nao_e_tentada_em_cada_programa(roda, capsys):
    aws, no_registro = _tudo_certo()
    aws.fora = {"cloudwatch"}
    del no_registro["carga-mapa-compras-copia"]
    resultado = roda(aws, no_registro)
    sem_conferir = {nome for nome, s in resultado["situacoes"].items() if s == "sem_conferir"}
    assert sem_conferir == {a["nome"] for a in LISTA if "funcao" in a and not agendados.programas(a)}
    assert aws.pedidos.count(("cloudwatch", "get_metric_data")) == 1
    assert aws.emails[0]["Subject"] == f"PROVA. Programas agendados: 1 não rodou e {len(sem_conferir)} ficaram sem conferir, em 18/01/2027"
    assert re.search(r"FICARAM SEM CONFERIR\n\n.+\n\n2\. (.+\n)*\d+\. Toque das cinco cópias\n", resultado["corpo"])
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
                     "airflow-serverless:ListWorkflows", "airflow-serverless:ListWorkflowRuns", "sns:Publish", "ssm:GetParameter"}          # o dia da troca da chave, sem decifrar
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
