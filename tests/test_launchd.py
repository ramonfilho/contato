"""Os plists de launchd/ (roadmap 1.8), conferidos sem macOS: o plistlib lê o XML em qualquer sistema.

Isto não prova que o launchd roda a rodada. Quem prova é o launchctl print e a linha em heartbeat
(docs/runbook.md, "O batimento não gravou"). O que o teste segura é o que já quebrou uma vez: às 16:27
de 22/10 o plist chamava o /bin/bash direto, o macOS negou a Mesa ao bash ("Operation not permitted",
código 126) e a rodada nunca começou."""
import plistlib
import re
from pathlib import Path

import pytest

from contato import config

RAIZ = Path(__file__).resolve().parent.parent
PLISTS = sorted((RAIZ / "launchd").glob("*.plist"))
# Os plists desligados ficam como registro e o deploy.sh não os instala, mas o formato continua conferido.
DESLIGADOS = sorted((RAIZ / "launchd" / "desligados").glob("*.plist"))
TODOS = PLISTS + DESLIGADOS
BATIMENTO = RAIZ / "launchd" / "desligados" / "com.bringdata.venda-batimento.plist"
TCE = RAIZ / "launchd" / "desligados" / "com.bringdata.venda-tce-download.plist"
ROTULO = re.compile(r"^com\.bringdata\.(?P<instancia>venda|partido)-(?P<nome>[a-z0-9]+(-[a-z0-9]+)*)$")
VARIAVEIS_SEM_SEGREDO = {"HOME", "CONTATO_JOB", "CONTATO_INSTANCIA", "CONTATO_REPO", "CONTATO_VENV", "CONTATO_LIMITE_S"}


def _le(caminho):
    return plistlib.loads(caminho.read_bytes())


def test_o_plist_do_batimento_esta_desligado_e_fora_do_deploy():
    """Desde 11/11/2026 o batimento roda no agendamento contato-venda-batimento da AWS. O plist fica versionado em
    launchd/desligados/, e o deploy.sh só instala o que está direto em launchd/."""
    assert BATIMENTO in DESLIGADOS
    assert BATIMENTO.name not in {p.name for p in PLISTS}


def test_o_batimento_roda_a_rodada_vazia_todo_dia_as_0650():
    plist = _le(BATIMENTO)
    assert plist["StartCalendarInterval"] == {"Hour": 6, "Minute": 50}
    assert plist["EnvironmentVariables"]["CONTATO_JOB"] == "vazio"
    assert plist["EnvironmentVariables"]["CONTATO_INSTANCIA"] == "venda"


def test_o_download_da_fonte_fechada_esta_pronto_desligado_e_tenta_quatro_vezes_por_dia():
    """Com o Mac desligado na hora, o launchd perde a rodada, e a hora seguinte do mesmo dia tenta de novo. O arquivo
    fica em launchd/desligados/ até o envio ser provado na nuvem. O limite cabe entre uma rodada e a seguinte e abaixo
    dos 120 minutos em que o scripts/rodada.sh joga a trava fora."""
    assert TCE in DESLIGADOS and TCE.name not in {p.name for p in PLISTS}
    plist = _le(TCE)
    assert [(h["Hour"], h["Minute"]) for h in plist["StartCalendarInterval"]] == [(10, 0), (13, 0), (16, 0), (19, 0)]
    assert plist["EnvironmentVariables"]["CONTATO_JOB"] == "tce_download"
    assert 2400 < int(plist["EnvironmentVariables"]["CONTATO_LIMITE_S"]) < 120 * 60


@pytest.mark.parametrize("caminho", TODOS, ids=lambda c: c.name)
def test_rotulo_igual_ao_nome_do_arquivo_e_ao_prefixo_da_instancia(caminho):
    plist = _le(caminho)
    assert plist["Label"] == caminho.stem
    achado = ROTULO.match(plist["Label"])
    assert achado, plist["Label"]
    assert plist["Label"].startswith(config.carregar(achado["instancia"]).prefixo_launchd + "-")
    assert plist["EnvironmentVariables"]["CONTATO_INSTANCIA"] == achado["instancia"]


@pytest.mark.parametrize("caminho", TODOS, ids=lambda c: c.name)
def test_o_programa_e_o_lancador_e_nao_o_bash(caminho):
    """O bash chamado direto pelo launchd não lê a Mesa (126). O lançador passa só o caminho do script,
    e por isso o job e a instância vão em variáveis (veja o comentário do plist)."""
    args = _le(caminho)["ProgramArguments"]
    assert len(args) == 2, args
    assert Path(args[0]).name == "linkedin-diario", args[0]
    assert args[1].endswith("/scripts/rodada.sh")
    assert (RAIZ / "scripts" / "rodada.sh").exists()


@pytest.mark.parametrize("caminho", TODOS, ids=lambda c: c.name)
def test_o_job_existe_e_nenhuma_variavel_e_segredo(caminho):
    ambiente = _le(caminho)["EnvironmentVariables"]
    assert set(ambiente) <= VARIAVEIS_SEM_SEGREDO, set(ambiente) - VARIAVEIS_SEM_SEGREDO
    assert (RAIZ / "contato" / "jobs" / f"{ambiente['CONTATO_JOB']}.py").exists()
    assert ambiente["CONTATO_INSTANCIA"] in config.INSTANCIAS
    assert ambiente["CONTATO_LIMITE_S"].isdigit()


@pytest.mark.parametrize("caminho", TODOS, ids=lambda c: c.name)
def test_agenda_sessao_e_pasta_dos_logs(caminho):
    plist = _le(caminho)
    agenda = plist["StartCalendarInterval"]
    horas = agenda if isinstance(agenda, list) else [agenda]  # o launchd aceita uma hora ou uma lista de horas
    assert horas and all(0 <= h["Hour"] <= 23 and 0 <= h["Minute"] <= 59 for h in horas)
    assert plist["RunAtLoad"] is False
    assert plist["LimitLoadToSessionType"] == "Aqua"
    instancia = plist["EnvironmentVariables"]["CONTATO_INSTANCIA"]
    for chave in ("StandardOutPath", "StandardErrorPath"):
        assert Path(plist[chave]).parent.as_posix().endswith(f"/sistemas/{instancia}/logs"), plist[chave]
