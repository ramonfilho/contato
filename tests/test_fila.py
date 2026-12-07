"""A fila de envio com nova tentativa (engenharia 3.4, roadmap 3.8 e 4.2, escopo de 13/11/2026 e decisões de 16/11/2026).

O aceite do cronograma: este arquivo prova a espera crescente, o limite, a porta falhou, o erro de conta e o aviso de
mensagem travada. A segunda passada (decisão 5a e respostas a, b, c e d de 16/11/2026) prova a pausa só do canal
bloqueado com a conferência que solta, o 131049 com 24 horas, o e-mail como canal seguinte ao WhatsApp barrado, o ciclo
inteiro da travada solta e o aviso pelo tópico do SNS. Cada teste de falha roda nos dois canais, o WhatsApp primeiro e
o e-mail depois. Nenhuma mensagem sai: o remetente é o próprio teste, o aviso é uma lista em memória ou um SNS falso, e
a conferência da conta é uma função do teste."""
import datetime as dt
import json
from pathlib import Path

import pytest

from contato import config, db, envio, nao_contatar
from contato.fontes import tse
from contato.jobs import levantamento

T0 = "2026-11-30T09:10:00-03:00"
CNPJ = "11111111000111"
ENDERECO = {"whatsapp": "31988887777", "email": "atendimento@exemplo.mg.gov.br"}
CONTA = {"email": 1, "whatsapp": 2}
OUTRO = {"whatsapp": "email", "email": "whatsapp"}
CANAIS = ("whatsapp", "email")
POLITICA = envio.Politica(esperas=(5, 30, 120), esperas_resposta=(5, 30))


def _mais(hora: str, minutos: int) -> str:
    return (dt.datetime.fromisoformat(hora) + dt.timedelta(minutes=minutos)).isoformat(timespec="seconds")


@pytest.fixture
def abrir(novo_banco_url):
    """abrir(canal) devolve a venda com a porta 10 no canal testado (ordem 1) e a porta 11 no outro canal (ordem 2),
    as duas de equipe do mesmo órgão, e uma conta ativa em cada canal."""
    abertas = []

    def abrir_(canal: str):
        con = db.conectar("venda", novo_banco_url())
        abertas.append(con)
        with db.escrever(con):
            con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3101607', 'Alfenas', 'MG')")
            con.execute(f"INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('{CNPJ}', '3101607', 'prefeitura', 'Prefeitura de Alfenas')")
            con.execute("INSERT INTO conta_envio (id, canal, identificador) VALUES (1, 'email', 'vendas@exemplo.com.br')")
            con.execute("INSERT INTO conta_envio (id, canal, identificador) VALUES (2, 'whatsapp', '31900000000')")
            for porta_id, canal_porta, ordem in ((10, canal, 1), (11, OUTRO[canal], 2)):
                con.execute(
                    "INSERT INTO porta (id, cnpj_orgao, canal, endereco, setor, origem, ordem) "
                    "VALUES (%s, %s, %s, %s, 'atendimento', 'receita', %s)",
                    (porta_id, CNPJ, canal_porta, ENDERECO[canal_porta], ordem),
                )
        return con

    yield abrir_
    for con in abertas:
        con.close()


def _enviando(con, porta_id: int = 10, passo: str = "primeira", resposta_id: int | None = None) -> int:
    canal = con.execute("SELECT canal FROM porta WHERE id = %s", (porta_id,)).fetchone()[0]
    mensagem_id = envio.registrar(con, porta_id=porta_id, passo=passo, texto="Bom dia, aqui é da Bring Data.",
                                  agendada_para=T0, resposta_id=resposta_id)
    envio.marcar_enviando(con, mensagem_id, CONTA[canal])
    return mensagem_id


def _mensagem(con, mensagem_id: int):
    return con.execute(
        "SELECT estado, agendada_para, tentativas, erro, classe_erro, enviando_em FROM mensagem WHERE id = %s", (mensagem_id,)
    ).fetchone()


def _ids(linhas) -> list[int]:
    return [int(linha["id"]) for linha in linhas]


# 1. As esperas e o limite vêm do TOML


def test_a_politica_vem_do_toml_das_duas_instancias():
    for instancia in config.INSTANCIAS:
        assert envio.politica(config.carregar(instancia)) == POLITICA


@pytest.mark.parametrize("envio_cfg", [
    {"espera_minutos": [5, 30, 120], "espera_minutos_resposta": [5, 30]},                       # sem tentativas_max
    {"tentativas_max": 3, "espera_minutos_resposta": [5, 30]},                                  # sem espera_minutos
    {"tentativas_max": 3, "espera_minutos": [5, 30], "espera_minutos_resposta": [5, 30]},       # lista menor que o limite
    {"tentativas_max": 4, "espera_minutos": [5, 30, 120, 240], "espera_minutos_resposta": [5]}, # acima do banco (0 a 3)
    {"tentativas_max": True, "espera_minutos": [5, 30, 120], "espera_minutos_resposta": [5]},
    {"tentativas_max": 3, "espera_minutos": [5, 0, 120], "espera_minutos_resposta": [5]},
    {"tentativas_max": 3, "espera_minutos": [5, 30, 120]},                                      # sem a do passo resposta
    {"tentativas_max": 3, "espera_minutos": [5, 30, 120], "espera_minutos_resposta": [1, 2, 3, 4]},
])
def test_toml_invalido_e_recusado_na_abertura(envio_cfg):
    cfg = config.Config(instancia="venda", caminho=Path("venda.toml"), dados={"envio": envio_cfg})
    with pytest.raises(config.ConfigError):
        envio.politica(cfg)


def test_trocar_o_toml_troca_a_hora_da_proxima_tentativa(abrir):
    con = abrir("whatsapp")
    cfg = config.Config(instancia="venda", caminho=Path("venda.toml"), dados={"envio": {
        "tentativas_max": 2, "espera_minutos": [1, 2, 99], "espera_minutos_resposta": [1]}})
    politica = envio.politica(cfg)
    assert politica.esperas == (1, 2)
    m = _enviando(con)
    assert envio.marcar_falha(con, m, "passageiro", "rede", politica=politica, agora=T0).agendada_para == _mais(T0, 1)


# 2. A espera crescente, a leitura da fila pela hora e o limite


@pytest.mark.parametrize("canal", CANAIS)
def test_espera_crescente_limite_e_um_aviso_so(abrir, canal):
    con = abrir(canal)
    avisos = []
    m = _enviando(con)
    hora = T0
    for numero, espera in enumerate((5, 30, 120), start=1):
        falha = envio.marcar_falha(con, m, "passageiro", "servidor_fora_do_ar", politica=POLITICA, agora=hora,
                                   avisar=avisos.append)
        proxima = _mais(hora, espera)
        assert (falha.estado, falha.tentativas, falha.agendada_para, falha.travou) == ("fila", numero, proxima, False)
        linha = _mensagem(con, m)
        assert (linha["estado"], linha["tentativas"], linha["classe_erro"], linha["enviando_em"]) == ("fila", numero, "passageiro", None)
        # a leitura da fila não devolve a mensagem antes da hora marcada, e devolve a partir dela
        assert m not in _ids(envio.prontas(con, canal, agora=_mais(proxima, -1)))
        assert m in _ids(envio.prontas(con, canal, agora=proxima))
        envio.marcar_enviando(con, m, CONTA[canal])
        hora = proxima
    assert hora == "2026-11-30T11:45:00-03:00"  # 09:10, 09:15, 09:45 e 11:45: a primeira vez mais 3 (decisão 1b)
    falha = envio.marcar_falha(con, m, "passageiro", "servidor_fora_do_ar", politica=POLITICA, agora=hora,
                               avisar=avisos.append)
    assert (falha.estado, falha.tentativas, falha.travou) == ("falhou", 3, True)
    assert [a.tipo for a in avisos] == ["mensagem_travada"] and avisos[0].para == "ramon@bring-data.com"
    assert (_mensagem(con, m)["estado"], _mensagem(con, m)["classe_erro"]) == ("falhou", "passageiro")
    assert _ids(envio.travadas(con)) == [m]
    # a falha repetida é recusada, e o aviso não sai de novo
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=hora, avisar=avisos.append)
    assert len(avisos) == 1
    # a porta fica como está, e o levantamento segura o órgão nela (decisão 4a)
    assert con.execute("SELECT estado FROM porta WHERE id = 10").fetchone()[0] == "por_tentar"
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("esperando", 10)


def test_o_passo_resposta_espera_5_e_30_minutos(abrir):
    con = abrir("email")
    primeira = _enviando(con)
    envio.marcar_enviada(con, primeira, "<a1@exemplo>")
    with db.escrever(con):
        resposta_id = con.execute(
            "INSERT INTO resposta (mensagem_id, porta_id, conta_id, referencia, texto, recebida_em) "
            "VALUES (%s, 10, 1, '<r1@exemplo>', 'Podemos conversar?', %s) RETURNING id", (primeira, T0)
        ).fetchone()[0]
    m = _enviando(con, passo="resposta", resposta_id=resposta_id)
    avisos = []
    um = envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=T0, avisar=avisos.append)
    envio.marcar_enviando(con, m, 1)
    dois = envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=um.agendada_para, avisar=avisos.append)
    envio.marcar_enviando(con, m, 1)
    tres = envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=dois.agendada_para, avisar=avisos.append)
    assert (um.agendada_para, dois.agendada_para) == ("2026-11-30T09:15:00-03:00", "2026-11-30T09:45:00-03:00")
    assert (tres.estado, tres.travou, len(avisos)) == ("falhou", True, 1)


# 3. A falha permanente fecha a porta, e a porta seguinte abre


@pytest.mark.parametrize("canal, codigo", [("whatsapp", "131026"), ("email", "endereco_invalido")])
def test_falha_permanente_fecha_a_porta_na_primeira_vez(abrir, canal, codigo):
    con = abrir(canal)
    m = _enviando(con)
    classe = envio.classe_da_falha(canal, codigo)
    assert classe == "permanente"
    falha = envio.marcar_falha(con, m, classe, f"{codigo}: Unable to deliver message", politica=POLITICA, agora=T0)
    assert (falha.estado, falha.tentativas, falha.porta_falhou) == ("falhou", 0, True)
    assert falha.abre_porta_seguinte is (canal == "whatsapp")  # decisão 6a: o e-mail sai na hora
    assert (_mensagem(con, m)["classe_erro"], _mensagem(con, m)["tentativas"]) == ("permanente", 0)
    porta = con.execute("SELECT estado, falhou_motivo FROM porta WHERE id = 10").fetchone()
    assert tuple(porta) == ("falhou", f"{codigo}: Unable to deliver message")
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("abre", 11)
    assert envio.travadas(con) == []


# 4. A conta bloqueada pausa só o canal dela, e a conferência solta (decisão 5a)


def _bloqueios(con):
    return [tuple(linha) for linha in con.execute("SELECT conta_id, sinal, inicio, fim, acao FROM bloqueio ORDER BY id")]


def _estado_conta(con, conta_id: int) -> str:
    return con.execute("SELECT estado FROM conta_envio WHERE id = %s", (conta_id,)).fetchone()[0]


def _responder(con, porta_id: int, mensagem_id: int, classe: str | None = None) -> None:
    with db.escrever(con):
        con.execute(
            "INSERT INTO resposta (mensagem_id, porta_id, texto, recebida_em, classe) VALUES (%s, %s, 'Pode mandar.', %s, %s)",
            (mensagem_id, porta_id, T0, classe),
        )


@pytest.mark.parametrize("canal", CANAIS)
def test_conta_bloqueada_pausa_so_o_canal_dela_e_avisa_na_hora(abrir, canal):
    con = abrir(canal)
    avisos = []
    m = _enviando(con)
    classe = envio.classe_da_falha(canal, "conta_bloqueada")
    assert classe == "bloqueio"
    falha = envio.marcar_falha(con, m, classe, "Sua conta foi bloqueada", politica=POLITICA, agora=T0, avisar=avisos.append)
    # decisão 6a: a primeira de WhatsApp parada pela conta abre a porta de e-mail na hora
    esperado = ("abre", 11) if canal == "whatsapp" else ("esperando", 10)
    assert falha.abre_porta_seguinte is (canal == "whatsapp")
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == esperado
    outra = envio.registrar(con, porta_id=11, passo="primeira", texto="Bom dia.", agendada_para=T0)
    linha = _mensagem(con, m)
    assert (falha.estado, falha.tentativas) == ("fila", 0)
    assert (linha["estado"], linha["tentativas"], linha["classe_erro"]) == ("fila", 0, None)
    assert linha["erro"] == "conta: Sua conta foi bloqueada"
    # a conta do canal vai para pausada, com a linha em bloqueio sem fim, e a do outro canal fica ativa
    assert _estado_conta(con, CONTA[canal]) == "pausada" and _estado_conta(con, CONTA[OUTRO[canal]]) == "ativa"
    assert _bloqueios(con) == [(CONTA[canal], "Sua conta foi bloqueada", T0, None, "pausa_canal")]
    assert [a.tipo for a in avisos] == ["conta_travada"] and "ficou pausado" in avisos[0].corpo
    # o canal bloqueado some da leitura e o marcar_enviando recusa, e o outro canal continua saindo
    assert envio.prontas(con, canal, agora=_mais(T0, 60)) == []
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(con, m, CONTA[canal])
    assert _ids(envio.prontas(con, OUTRO[canal], agora=T0)) == [outra]
    assert _ids(envio.paradas_por_conta(con)) == [m]


def test_o_bloqueio_que_chega_com_o_canal_ja_pausado_nao_avisa_de_novo(abrir):
    con = abrir("whatsapp")
    with db.escrever(con):
        con.execute("UPDATE porta SET canal = 'whatsapp', endereco = '31977776666' WHERE id = 11")
    avisos = []
    um = _enviando(con)
    dois = _enviando(con, porta_id=11)  # as duas saindo quando o bloqueio chega
    envio.marcar_falha(con, um, "bloqueio", "bloqueada", politica=POLITICA, agora=T0, avisar=avisos.append)
    envio.marcar_falha(con, dois, "bloqueio", "bloqueada", politica=POLITICA, agora=_mais(T0, 1), avisar=avisos.append)
    assert len(avisos) == 1 and len(_bloqueios(con)) == 1


def test_bloqueio_do_chip_pausa_so_o_chip_e_o_reserva_continua(abrir):
    """Decisão de 17/11/2026 (escopo da tarefa 7, seção 11.4, item 6, opção b): o aviso de conta bloqueada no WhatsApp
    pausa só o chip bloqueado. O chip reserva fica ativo e o canal segue enviando por ele. A mensagem presa ao chip
    bloqueado espera a conferência soltar o chip, e o aviso sai uma vez por chip pausado."""
    con = abrir("whatsapp")
    with db.escrever(con):
        con.execute("INSERT INTO conta_envio (id, canal, identificador, papel) VALUES (3, 'whatsapp', '31900000001', 'reserva')")
        con.execute("UPDATE porta SET canal = 'whatsapp', endereco = '31977776666' WHERE id = 11")
    avisos = []
    m = _enviando(con)  # pelo chip 2
    envio.marcar_falha(con, m, "bloqueio", "Sua conta foi bloqueada", politica=POLITICA, agora=T0, avisar=avisos.append)
    assert (_estado_conta(con, 2), _estado_conta(con, 3), _estado_conta(con, 1)) == ("pausada", "ativa", "ativa")
    assert _bloqueios(con) == [(2, "Sua conta foi bloqueada", T0, None, "pausa_canal")]
    assert [a.tipo for a in avisos] == ["conta_travada"] and "chip reserva" in avisos[0].corpo
    # o canal continua saindo pelo reserva, e a mensagem presa ao chip bloqueado fica de fora
    outra = envio.registrar(con, porta_id=11, passo="primeira", texto="Bom dia.", agendada_para=T0)
    assert _ids(envio.prontas(con, "whatsapp", agora=_mais(T0, 60))) == [outra]
    envio.marcar_enviando(con, outra, 3)
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(con, m, 2)
    # o bloqueio do reserva depois pausa o reserva, com o aviso dele
    envio.marcar_falha(con, outra, "bloqueio", "Sua conta foi bloqueada", politica=POLITICA, agora=_mais(T0, 61),
                       avisar=avisos.append)
    assert (_estado_conta(con, 2), _estado_conta(con, 3)) == ("pausada", "pausada") and len(avisos) == 2
    # a conferência solta cada chip quando a plataforma mostra a conta dele liberada
    resultado = envio.conferir_bloqueios(con, {"whatsapp": lambda linha: linha["conta_id"] == 2}, agora=_mais(T0, 90))
    assert (resultado.soltas, resultado.seguem) == ([2], [3])
    assert (_estado_conta(con, 2), _estado_conta(con, 3)) == ("ativa", "pausada")


def test_bloqueio_sem_chip_conhecido_pausa_o_whatsapp_inteiro(abrir):
    """A mensagem que chegou ao bloqueio sem conta gravada não diz qual chip caiu: a pausa pega o canal inteiro, como
    antes de 17/11/2026, porque soltar um chip bloqueado mandaria mensagem por ele."""
    con = abrir("whatsapp")
    with db.escrever(con):
        con.execute("INSERT INTO conta_envio (id, canal, identificador, papel) VALUES (3, 'whatsapp', '31900000001', 'reserva')")
    m = envio.registrar(con, porta_id=10, passo="primeira", texto="Bom dia.", agendada_para=T0)
    envio.marcar_enviando(con, m)
    envio.marcar_falha(con, m, "bloqueio", "Sua conta foi bloqueada", politica=POLITICA, agora=T0)
    assert (_estado_conta(con, 2), _estado_conta(con, 3), _estado_conta(con, 1)) == ("pausada", "pausada", "ativa")


@pytest.mark.parametrize("canal", CANAIS)
def test_erro_comum_e_pedido_de_codigo_nao_pausam(abrir, canal):
    con = abrir(canal)
    avisos = []
    m = _enviando(con)
    envio.marcar_falha(con, m, "passageiro", "servidor_fora_do_ar", politica=POLITICA, agora=T0, avisar=avisos.append)
    assert _estado_conta(con, CONTA[canal]) == "ativa" and _bloqueios(con) == [] and avisos == []
    envio.marcar_enviando(con, m, CONTA[canal])
    falha = envio.marcar_falha(con, m, envio.classe_da_falha(canal, "pede_codigo"), "a plataforma pediu codigo",
                               politica=POLITICA, agora=_mais(T0, 5), avisar=avisos.append)
    assert (falha.estado, _mensagem(con, m)["erro"]) == ("fila", "conta: a plataforma pediu codigo")
    assert _estado_conta(con, CONTA[canal]) == "ativa" and _bloqueios(con) == []
    assert [a.tipo for a in avisos] == ["conta_travada"] and "continua ativa" in avisos[0].corpo
    # o pedido de código de novo não manda outro aviso de conta, e gasta tentativa como o erro comum
    envio.marcar_enviando(con, m, CONTA[canal])
    envio.marcar_falha(con, m, "conta", "a plataforma pediu codigo", politica=POLITICA, agora=_mais(T0, 6),
                       avisar=avisos.append)
    assert len(avisos) == 1 and _mensagem(con, m)["tentativas"] == 3
    assert _estado_conta(con, CONTA[canal]) == "ativa" and _bloqueios(con) == []


@pytest.mark.parametrize("canal", CANAIS)
def test_pedido_de_codigo_segue_o_ciclo_do_erro_comum(abrir, canal):
    """Decisão 5a: só o aviso explícito de conta bloqueada conta como bloqueio, e o pedido de código é erro comum. Ele
    espera 5, 30 e 120 minutos gastando tentativa, e a quarta falha trava a mensagem com o aviso de mensagem travada,
    em vez de voltar à fila na hora a cada rodada. O aviso de conta sai uma vez, na primeira, e o canal nunca pausa."""
    con = abrir(canal)
    avisos = []
    m = _enviando(con)
    hora = T0
    for numero, espera in enumerate((5, 30, 120), start=1):
        falha = envio.marcar_falha(con, m, envio.classe_da_falha(canal, "pede_codigo"), "a plataforma pediu codigo",
                                   politica=POLITICA, agora=hora, avisar=avisos.append)
        proxima = _mais(hora, espera)
        assert (falha.estado, falha.tentativas, falha.agendada_para, falha.travou) == ("fila", numero, proxima, False)
        assert falha.abre_porta_seguinte is (canal == "whatsapp")  # decisão 6a, como antes
        linha = _mensagem(con, m)
        assert (linha["estado"], linha["tentativas"], linha["erro"]) == ("fila", numero, "conta: a plataforma pediu codigo")
        assert _ids(envio.paradas_por_conta(con)) == [m]
        # a rodada seguinte não devolve a mensagem antes da espera, e devolve a partir dela
        assert m not in _ids(envio.prontas(con, canal, agora=_mais(proxima, -1)))
        assert m in _ids(envio.prontas(con, canal, agora=proxima))
        envio.marcar_enviando(con, m, CONTA[canal])
        hora = proxima
    assert hora == "2026-11-30T11:45:00-03:00"  # 09:10, 09:15, 09:45 e 11:45: a primeira vez mais 3 (decisão 1b)
    falha = envio.marcar_falha(con, m, "conta", "a plataforma pediu codigo", politica=POLITICA, agora=hora,
                               avisar=avisos.append)
    assert (falha.estado, falha.tentativas, falha.travou) == ("falhou", 3, True)
    assert [a.tipo for a in avisos] == ["conta_travada", "mensagem_travada"]
    assert _ids(envio.travadas(con)) == [m] and envio.paradas_por_conta(con) == []
    assert envio.prontas(con, canal, agora=_mais(hora, 24 * 60)) == []
    assert _estado_conta(con, CONTA[canal]) == "ativa" and _bloqueios(con) == []


@pytest.mark.parametrize("canal", CANAIS)
def test_a_conferencia_solta_o_canal_quando_o_bloqueio_some(abrir, canal):
    con = abrir(canal)
    m = _enviando(con)
    envio.marcar_falha(con, m, "bloqueio", "bloqueada", politica=POLITICA, agora=T0)
    respostas = iter([False, True])
    meia_hora = _mais(T0, envio.CONFERENCIA_BLOQUEIO_MIN)
    seguem = envio.conferir_bloqueios(con, {canal: lambda linha: next(respostas)}, agora=meia_hora)
    assert (seguem.soltas, seguem.seguem) == ([], [CONTA[canal]])
    assert _estado_conta(con, CONTA[canal]) == "pausada"
    uma_hora = _mais(T0, 2 * envio.CONFERENCIA_BLOQUEIO_MIN)
    soltas = envio.conferir_bloqueios(con, {canal: lambda linha: next(respostas)}, agora=uma_hora)
    assert soltas.soltas == [CONTA[canal]]
    assert _estado_conta(con, CONTA[canal]) == "ativa"
    assert _bloqueios(con) == [(CONTA[canal], "bloqueada", T0, uma_hora, "pausa_canal")]
    # o outro canal não respondeu: a mensagem volta a sair pelo canal que foi barrado
    assert _ids(envio.prontas(con, canal, agora=uma_hora)) == [m]
    envio.marcar_enviando(con, m, CONTA[canal])
    assert _mensagem(con, m)["estado"] == "enviando"


@pytest.mark.parametrize("canal", CANAIS)
def test_o_canal_solto_nao_manda_se_o_outro_canal_ja_foi_respondido(abrir, canal):
    con = abrir(canal)
    m = _enviando(con)
    envio.marcar_falha(con, m, "bloqueio", "bloqueada", politica=POLITICA, agora=T0)
    pelo_outro = _enviando(con, porta_id=11)
    envio.marcar_enviada(con, pelo_outro, "<a1@exemplo>")
    _responder(con, 11, pelo_outro, classe="devolvido")  # aviso que ninguém escreveu não conta como resposta
    assert envio.respondeu_por_outro_canal(con, 10) is False
    envio.conferir_bloqueios(con, {canal: lambda linha: True}, agora=_mais(T0, 30))
    _responder(con, 11, pelo_outro)
    assert envio.respondeu_por_outro_canal(con, 10) is True
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(con, m, CONTA[canal])
    linha = _mensagem(con, m)
    assert (linha["estado"], linha["erro"], linha["classe_erro"]) == ("falhou", envio.ERRO_RESPONDEU_POR_OUTRO_CANAL, None)
    assert envio.travadas(con) == [] and envio.paradas_por_conta(con) == []
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("respondeu", 11)


def test_a_conferencia_na_duvida_deixa_o_canal_pausado(abrir):
    con = abrir("whatsapp")
    m = _enviando(con)
    envio.marcar_falha(con, m, "bloqueio", "bloqueada", politica=POLITICA, agora=T0)

    def caiu(linha):
        raise TimeoutError("api fora do ar")

    for conferidores, motivo in (({}, "sem conferidor"), ({"whatsapp": caiu}, "TimeoutError"),
                                 ({"whatsapp": lambda linha: 1}, "fora do contrato")):
        resultado = envio.conferir_bloqueios(con, conferidores, agora=_mais(T0, 30))
        assert motivo in resultado.sem_conferencia[CONTA["whatsapp"]] and resultado.soltas == []
    assert _estado_conta(con, CONTA["whatsapp"]) == "pausada"
    with db.escrever(con), pytest.raises(RuntimeError):
        envio.conferir_bloqueios(con, {"whatsapp": lambda linha: True}, agora=_mais(T0, 30))


def test_a_conferencia_nao_solta_conta_pausada_a_mao(abrir):
    con = abrir("email")
    with db.escrever(con):
        con.execute("UPDATE conta_envio SET estado = 'pausada' WHERE id = 1")
    assert envio.conferir_bloqueios(con, {"email": lambda linha: True}, agora=T0).soltas == []
    assert _estado_conta(con, 1) == "pausada"


# 5. O 131049 da Meta: o e-mail sai na hora, e o WhatsApp tenta de novo depois de 24 horas


def test_131049_abre_o_email_e_o_whatsapp_tenta_de_novo_em_24_horas(abrir):
    con = abrir("whatsapp")
    avisos = []
    m = _enviando(con)
    classe = envio.classe_da_falha("whatsapp", "131049")
    assert classe == "espera_24h"
    falha = envio.marcar_falha(con, m, classe, "131049: message not delivered", politica=POLITICA, agora=T0,
                               avisar=avisos.append)
    amanha = _mais(T0, 24 * 60)
    assert (falha.estado, falha.tentativas, falha.agendada_para, falha.abre_porta_seguinte) == ("fila", 1, amanha, True)
    assert _mensagem(con, m)["erro"] == "espera_24h: 131049: message not delivered" and avisos == []
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("abre", 11)
    assert m not in _ids(envio.prontas(con, "whatsapp", agora=_mais(amanha, -1)))
    assert _ids(envio.prontas(con, "whatsapp", agora=amanha)) == [m]
    envio.marcar_enviando(con, m, CONTA["whatsapp"])  # o e-mail não foi respondido: o WhatsApp sai de novo
    assert _mensagem(con, m)["estado"] == "enviando"


def test_131049_nao_volta_se_o_orgao_respondeu_pelo_email(abrir):
    con = abrir("whatsapp")
    m = _enviando(con)
    envio.marcar_falha(con, m, "espera_24h", "131049", politica=POLITICA, agora=T0)
    email = _enviando(con, porta_id=11)
    envio.marcar_enviada(con, email, "<a1@exemplo>")
    _responder(con, 11, email)
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(con, m, CONTA["whatsapp"])
    assert (_mensagem(con, m)["estado"], _mensagem(con, m)["erro"]) == ("falhou", envio.ERRO_RESPONDEU_POR_OUTRO_CANAL)


def test_131049_repetido_gasta_as_tentativas_e_trava(abrir):
    con = abrir("whatsapp")
    avisos = []
    m = _enviando(con)
    hora = T0
    for numero in (1, 2, 3):
        falha = envio.marcar_falha(con, m, "espera_24h", "131049", politica=POLITICA, agora=hora, avisar=avisos.append)
        assert (falha.tentativas, falha.agendada_para) == (numero, _mais(hora, 24 * 60))
        hora = falha.agendada_para
        envio.marcar_enviando(con, m, CONTA["whatsapp"])
    falha = envio.marcar_falha(con, m, "espera_24h", "131049", politica=POLITICA, agora=hora, avisar=avisos.append)
    assert (falha.estado, falha.travou, [a.tipo for a in avisos]) == ("falhou", True, ["mensagem_travada"])


# 6. O canal seguinte ao WhatsApp barrado é sempre o e-mail


@pytest.mark.parametrize("classe, erro", [("permanente", "131026"), ("espera_24h", "131049"), ("bloqueio", "bloqueada")])
def test_depois_do_whatsapp_barrado_abre_o_email_e_nao_a_porta_seguinte_da_ordem(abrir, classe, erro):
    con = abrir("whatsapp")
    with db.escrever(con):
        con.execute("UPDATE porta SET ordem = 3 WHERE id = 11")  # o e-mail
        con.execute("INSERT INTO porta (id, cnpj_orgao, canal, endereco, setor, origem, ordem) "
                    "VALUES (12, %s, 'telefone', '3132221111', 'atendimento', 'receita', 2)", (CNPJ,))
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("abre", 10)
    m = _enviando(con)
    envio.marcar_falha(con, m, classe, erro, politica=POLITICA, agora=T0)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("abre", 11)


def test_sem_porta_de_email_vale_a_ordem(abrir):
    con = abrir("whatsapp")
    with db.escrever(con):
        con.execute("UPDATE porta SET canal = 'telefone', endereco = '3132221111' WHERE id = 11")
    m = _enviando(con)
    envio.marcar_falha(con, m, "permanente", "131026", politica=POLITICA, agora=T0)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("abre", 11)


@pytest.mark.parametrize("canal", CANAIS)
def test_conta_pausada_tira_o_canal_da_leitura_e_o_outro_continua(abrir, canal):
    con = abrir(canal)
    m = envio.registrar(con, porta_id=10, passo="primeira", texto="Bom dia.", agendada_para=T0)
    outra = envio.registrar(con, porta_id=11, passo="primeira", texto="Bom dia.", agendada_para=T0)
    with db.escrever(con):
        con.execute("UPDATE conta_envio SET estado = 'pausada' WHERE id = %s", (CONTA[canal],))
    assert envio.prontas(con, canal, agora=T0) == []
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(con, m, CONTA[canal])
    assert _ids(envio.prontas(con, OUTRO[canal], agora=T0)) == [outra]
    db.pausar(con, "teste")
    assert envio.prontas(con, OUTRO[canal], agora=T0) == []


# 7. O resultado incerto, o pedido de sair, os dois remetentes, as recusas e a travada


def test_resultado_incerto_fica_em_enviando_e_a_reconciliacao_decide(abrir):
    con = abrir("whatsapp")
    m = _enviando(con)
    enviando_em = _mensagem(con, m)["enviando_em"]
    agora = _mais(enviando_em, envio.ENVIANDO_VELHO_MIN + 1)
    resultado = envio.reconciliar(con, {"whatsapp": lambda linha: None}, agora=agora)
    assert resultado.de_volta_na_fila == [m]
    assert (_mensagem(con, m)["estado"], _mensagem(con, m)["tentativas"]) == ("fila", 0)


@pytest.mark.parametrize("canal", CANAIS)
def test_pedido_de_sair_entre_a_falha_e_a_nova_tentativa(abrir, canal):
    con = abrir(canal)
    m = _enviando(con)
    envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=T0)
    nao_contatar.gravar(con, nao_contatar.chave_endereco(ENDERECO[canal], canal), "endereco", "pediu_sair", canal=canal)
    assert (_mensagem(con, m)["estado"], _mensagem(con, m)["erro"]) == ("falhou", "nao_contatar")
    assert m not in _ids(envio.prontas(con, canal, agora=_mais(T0, 60)))
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(con, m, CONTA[canal])


def test_dois_remetentes_com_a_mesma_mensagem_so_um_leva(abrir):
    con = abrir("email")
    m = envio.registrar(con, porta_id=10, passo="primeira", texto="Bom dia.", agendada_para=T0)
    assert _ids(envio.prontas(con, "email", agora=T0)) == [m] == _ids(envio.prontas(con, "email", agora=T0))
    envio.marcar_enviando(con, m, 1)
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(con, m, 1)


def test_classe_fora_hora_sem_fuso_e_codigo_desconhecido_sao_recusados(abrir):
    con = abrir("whatsapp")
    m = _enviando(con)
    with pytest.raises(envio.FalhaDesconhecida):
        envio.marcar_falha(con, m, "talvez", "erro", politica=POLITICA, agora=T0)
    with pytest.raises(ValueError):
        envio.marcar_falha(con, m, "passageiro", "erro", politica=POLITICA, agora="2026-11-30T09:10:00")
    assert _mensagem(con, m)["estado"] == "enviando"
    with pytest.raises(envio.FalhaDesconhecida):
        envio.classe_da_falha("whatsapp", "999999")
    with pytest.raises(envio.FalhaDesconhecida):
        envio.classe_da_falha("email", "131049")  # o código da Meta só vale no WhatsApp
    with db.escrever(con), pytest.raises(RuntimeError):
        envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=T0)


def test_aviso_que_nao_sai_nao_perde_a_mensagem(abrir):
    con = abrir("email")
    m = _enviando(con)
    with db.escrever(con):
        con.execute("UPDATE mensagem SET tentativas = 3 WHERE id = %s", (m,))

    def caiu(aviso):
        raise ConnectionError("smtp fora do ar")

    falha = envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=T0, avisar=caiu)
    assert falha.travou and falha.aviso_erro == "ConnectionError: smtp fora do ar"
    assert _ids(envio.travadas(con)) == [m]


def test_retomar_a_travada_da_o_ciclo_normal_de_novo(abrir):
    con = abrir("whatsapp")
    m = _enviando(con)
    with db.escrever(con):
        con.execute("UPDATE mensagem SET tentativas = 3 WHERE id = %s", (m,))
    envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=T0)
    nao_travada = _enviando(con, porta_id=11)
    with pytest.raises(envio.EnvioRecusado):
        envio.retomar_travada(con, nao_travada)
    solta = _mais(T0, 180)
    envio.retomar_travada(con, m, agora=solta)
    assert _mensagem(con, m)["tentativas"] == 0
    assert _ids(envio.prontas(con, "whatsapp", agora=solta)) == [m]
    avisos = []
    hora = solta
    for numero, espera in enumerate((5, 30, 120), start=1):  # a primeira tentativa e mais 3, com 5, 30 e 120 minutos
        envio.marcar_enviando(con, m, 2)
        falha = envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=hora, avisar=avisos.append)
        assert (falha.estado, falha.tentativas, falha.agendada_para) == ("fila", numero, _mais(hora, espera))
        hora = falha.agendada_para
    envio.marcar_enviando(con, m, 2)
    falha = envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=hora, avisar=avisos.append)
    assert falha.travou and len(avisos) == 1


def test_o_comando_lista_as_travadas_e_as_paradas_por_conta(novo_banco_url, capsys):
    url = novo_banco_url()
    con = db.conectar("venda", url)
    con.close()
    assert envio.main(["travadas", "--instancia", "venda", "--banco", url]) == 0
    assert json.loads(capsys.readouterr().out) == {"travadas": [], "paradas_por_conta": []}


# 8. O aviso pelo tópico do SNS do alerta das cargas (resposta d de 16/11/2026)


class _SnsFalso:
    def __init__(self, erro: Exception | None = None):
        self.publicados, self.erro = [], erro

    def publish(self, **kw):
        if self.erro is not None:
            raise self.erro
        self.publicados.append(kw)


class _StsFalso:
    def get_caller_identity(self):
        return {"Account": "000000000000"}


def test_o_aviso_sai_pelo_topico_do_alerta_das_cargas(abrir):
    for instancia in config.INSTANCIAS:
        envio.avisar_por_sns(config.carregar(instancia), sns=_SnsFalso(), sts=_StsFalso())  # o TOML tem o tópico
    sns = _SnsFalso()
    avisar = envio.avisar_por_sns(config.carregar("venda"), sns=sns, sts=_StsFalso())
    con = abrir("whatsapp")
    m = _enviando(con)
    with db.escrever(con):
        con.execute("UPDATE mensagem SET tentativas = 3 WHERE id = %s", (m,))
    falha = envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=T0, avisar=avisar)
    assert falha.aviso_erro is None and len(sns.publicados) == 1
    publicado = sns.publicados[0]
    assert publicado["TopicArn"] == "arn:aws:sns:us-east-1:000000000000:carga-mapa-alerta"
    assert publicado["Subject"] == f"Mensagem travada: whatsapp, passo primeira, mensagem {m}"
    assert publicado["Message"].startswith("Para: ramon@bring-data.com\nTipo: mensagem_travada\n\n")
    assert "Prefeitura de Alfenas" in publicado["Message"]


def test_o_assunto_do_sns_fica_em_ascii_curto_e_sem_quebra():
    sns = _SnsFalso()
    avisar = envio.avisar_por_sns(config.carregar("venda"), sns=sns, sts=_StsFalso())
    avisar(envio.Aviso(tipo="conta_travada", assunto="Conta bloqueada: órgão\nde São João " + "x" * 200, corpo="c"))
    assunto = sns.publicados[0]["Subject"]
    assert assunto.startswith("Conta bloqueada: orgao de Sao Joao x") and len(assunto) == envio.LIMITE_ASSUNTO_SNS
    assert assunto.isascii() and "\n" not in assunto


def test_o_sns_fora_do_ar_nao_perde_a_mensagem_e_o_toml_sem_topico_e_recusado(abrir):
    avisar = envio.avisar_por_sns(config.carregar("venda"), sns=_SnsFalso(ConnectionError("x")), sts=_StsFalso())
    con = abrir("email")
    m = _enviando(con)
    falha = envio.marcar_falha(con, m, "bloqueio", "bloqueada", politica=POLITICA, agora=T0, avisar=avisar)
    assert falha.aviso_erro == "NuvemErro: aviso nao publicado no topico carga-mapa-alerta: ConnectionError"
    assert _ids(envio.paradas_por_conta(con)) == [m]
    for envio_cfg in ({}, {"aviso_topico": "carga-mapa-alerta"}, {"aviso_topico": " ", "aviso_regiao": "us-east-1"}):
        cfg = config.Config(instancia="venda", caminho=Path("venda.toml"), dados={"envio": envio_cfg})
        with pytest.raises(config.ConfigError):
            envio.avisar_por_sns(cfg, sns=_SnsFalso(), sts=_StsFalso())


# 9. A trava da venda (16/11/2026): uma lista de cargos só, e por enquanto em toda mensagem da venda


@pytest.mark.parametrize("papel", envio.PAPEIS_FORA_DA_VENDA)
def test_a_venda_recusa_os_eleitos_de_2022_da_trava(abrir, papel):
    con = abrir("email")
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, uf, nome, papel_publico, fonte) VALUES (9, 'MG', 'Exemplo', %s, 'tse_2022')", (papel,))
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (20, 9, 'email', 'exemplo@exemplo.com.br', 'tse_2022')")
    assert envio.recusa(con, 20) == f"porta 20: a venda nao contata {papel} (trava da venda de 16/11/2026)"
    with pytest.raises(envio.EnvioRecusado):
        envio.registrar(con, porta_id=20, passo="primeira", texto="Bom dia.")


def test_a_lista_da_trava_tem_os_oito_papeis_da_eleicao_geral_que_a_venda_guarda():
    assert set(envio.PAPEIS_FORA_DA_VENDA) == {
        "governador", "vice_governador", "senador", "deputado_federal", "deputado_estadual", "deputado_distrital",
        "presidente", "vice_presidente",
    }
    assert len(envio.PAPEIS_FORA_DA_VENDA) == len(set(envio.PAPEIS_FORA_DA_VENDA))
    # todo eleito de 2022 que a venda guarda fica fora do envio, e nenhum eleito de 2024 entra na trava
    assert set(envio.PAPEIS_FORA_DA_VENDA) == tse.PAPEIS_DA_VENDA - {"prefeito", "vice", "vereador"}


def test_a_venda_recusa_o_vice_governador_em_mensagem_de_venda_e_o_partido_nao_usa_a_trava(abrir, novo_banco_url):
    con = abrir("email")
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, uf, nome, papel_publico, fonte) VALUES (9, 'MG', 'Vice', 'vice_governador', 'tse_2022')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (20, 9, 'email', 'vice@exemplo.com.br', 'tse_2022')")
    assert envio.recusa(con, 20) == "porta 20: a venda nao contata vice_governador (trava da venda de 16/11/2026)"
    for passo in ("primeira", "cobranca_1"):
        with pytest.raises(envio.EnvioRecusado, match="trava da venda"):
            envio.registrar(con, porta_id=20, passo=passo, texto="Bom dia.")
    assert con.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 0
    # a trava é da venda: no partido o vice-governador liberado passa pela linha legal
    partido = db.conectar("partido", novo_banco_url())
    try:
        with db.escrever(partido):
            partido.execute(
                "INSERT INTO pessoa (id, uf, nome, papel_publico, fonte, liberado_em) "
                "VALUES (9, 'MG', 'Vice', 'vice_governador', 'tse_2022', '2026-01-01')")
            partido.execute(
                "INSERT INTO porta (id, pessoa_id, canal, endereco, origem) "
                "VALUES (20, 9, 'email', 'vice@exemplo.com.br', 'tse_2022')")
        assert envio.recusa(partido, 20) is None
    finally:
        partido.close()


# A grafia do papel é a do banco (minúscula, sem acento, com sublinhado), a mesma dos outros sete cargos da trava. A
# migração 0002 recusa as outras grafias em pessoa.papel_publico, então nenhuma delas chega ao envio por fora da trava.
GRAFIAS_FORA_DO_BANCO = {
    "vice_governador": ("Vice-Governador", "VICE-GOVERNADOR", "vice-governador", "vice governador", "VICE_GOVERNADOR",
                        "vicegovernador", "vice_governadora", "vice_governadór", " vice_governador"),
    "vice_presidente": ("Vice-Presidente", "VICE-PRESIDENTE", "vice-presidente", "vice presidente", "VICE_PRESIDENTE",
                        "vicepresidente", "vice_presidenta", "vice_presidênte", " vice_presidente"),
}


@pytest.mark.parametrize(("papel", "grafia"), [(p, g) for p, gs in GRAFIAS_FORA_DO_BANCO.items() for g in gs])
def test_a_grafia_fora_do_padrao_nao_entra_no_banco_e_a_do_padrao_e_recusada_pela_trava(abrir, papel, grafia):
    con = abrir("email")
    with pytest.raises(db.IntegrityError), db.escrever(con):
        con.execute("INSERT INTO pessoa (id, uf, nome, papel_publico, fonte) VALUES (8, 'MG', 'Grafia', %s, 'tse_2022')",
                    (grafia,))
    assert con.execute("SELECT COUNT(*) FROM pessoa").fetchone()[0] == 0
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, uf, nome, papel_publico, fonte) VALUES (9, 'MG', 'Certo', %s, 'tse_2022')", (papel,))
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (20, 9, 'email', 'certo@exemplo.com.br', 'tse_2022')")
    assert envio.recusa(con, 20) == f"porta 20: a venda nao contata {papel} (trava da venda de 16/11/2026)"


# 10. A trava da venda por produto (17/11/2026): a mensagem guarda o produto (migração 0005), e a trava recusa os
# oito cargos só nos produtos da lista [trava_da_venda] do catálogo. A mensagem sem produto continua recusada.

CATALOGO_CURTO = """
[produtos.camara]
nome = "Atendimento da Câmara Municipal"
quem_compra = ["camara"]

[produtos.saae]
nome = "Atendimento do SAAE (água e esgoto)"
quem_compra = ["saae"]

[produtos.central_voz]
nome = "Central de voz com IA (telefone)"
quem_compra = ["prefeitura", "camara", "saae"]
"""


@pytest.fixture
def catalogo_curto(tmp_path, monkeypatch):
    """catalogo_curto(lista) troca o catálogo por um de três produtos, com a trava valendo só nos da lista."""
    arquivo = tmp_path / "produtos.toml"
    monkeypatch.setattr(config, "CATALOGO_PRODUTOS", arquivo)

    def trocar(com_trava: list[str]) -> None:
        arquivo.write_text(f"[trava_da_venda]\nprodutos = {json.dumps(com_trava)}\n{CATALOGO_CURTO}", encoding="utf-8")

    return trocar


def _eleito(con, papel: str = "governador", pessoa_id: int = 9, porta_id: int = 20) -> None:
    """Uma pessoa da eleição geral de 2022 (sem órgão, só a UF), com uma porta de e-mail."""
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, uf, nome, papel_publico, fonte) VALUES (%s, 'MG', 'Exemplo', %s, 'tse_2022')",
                    (pessoa_id, papel))
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (%s, %s, 'email', %s, 'tse_2022')",
                    (porta_id, pessoa_id, f"exemplo{porta_id}@exemplo.com.br"))


def _produto(con, mensagem_id: int):
    return con.execute("SELECT produto FROM mensagem WHERE id = %s", (mensagem_id,)).fetchone()[0]


def test_a_mensagem_guarda_o_produto_e_sem_produto_fica_nula(abrir):
    con = abrir("email")
    com = envio.registrar(con, porta_id=10, passo="primeira", texto="Bom dia.", produto="atendimento")
    sem = envio.registrar(con, porta_id=11, passo="primeira", texto="Bom dia.")
    assert _produto(con, com) == "atendimento"
    assert _produto(con, sem) is None
    # o produto não entra na chave: a mesma porta não recebe o mesmo passo de novo por outro produto
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(con, porta_id=10, passo="primeira", texto="Bom dia.", produto="ouvidoria")


def test_a_lista_da_trava_tem_todo_o_catalogo_ate_a_confirmacao_da_lista():
    """Enquanto a lista dos sistemas de Câmara e de prefeitura não é confirmada, a trava vale em todo produto. Quando
    a lista confirmada entrar em instancias/produtos.toml, este teste passa a conferir essa lista."""
    assert set(config.produtos_com_trava()) == set(config.produtos())
    assert len(config.produtos_com_trava()) == 12  # 13 no arquivo, e a transitolandia está com ativo = false (07/12/2026)


@pytest.mark.parametrize("papel", envio.PAPEIS_FORA_DA_VENDA)
def test_a_trava_recusa_o_cargo_em_todo_produto_do_catalogo_e_sem_produto(abrir, papel):
    con = abrir("email")
    _eleito(con, papel)
    assert envio.recusa(con, 20) == f"porta 20: a venda nao contata {papel} (trava da venda de 16/11/2026)"
    for produto in config.produtos():
        assert envio.recusa(con, 20, produto=produto) == (
            f"porta 20: a venda nao contata {papel} no produto {produto} (trava da venda de 16/11/2026)")
        with pytest.raises(envio.EnvioRecusado, match="trava da venda"):
            envio.registrar(con, porta_id=20, passo="primeira", texto="Bom dia.", produto=produto)
    assert con.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 0


def test_o_produto_fora_da_lista_nao_e_recusado_pelo_cargo(abrir, catalogo_curto):
    catalogo_curto(["camara"])
    con = abrir("email")
    _eleito(con, "governador")
    assert envio.recusa(con, 20, produto="saae") is None
    assert envio.recusa(con, 20, produto="camara") == (
        "porta 20: a venda nao contata governador no produto camara (trava da venda de 16/11/2026)")
    assert envio.recusa(con, 20) == "porta 20: a venda nao contata governador (trava da venda de 16/11/2026)"
    with pytest.raises(envio.EnvioRecusado, match="trava da venda"):
        envio.registrar(con, porta_id=20, passo="primeira", texto="Bom dia.")
    with pytest.raises(envio.EnvioRecusado, match="no produto camara"):
        envio.registrar(con, porta_id=20, passo="primeira", texto="Bom dia.", produto="camara")
    mensagem_id = envio.registrar(con, porta_id=20, passo="primeira", texto="Bom dia.", produto="saae", agendada_para=T0)
    assert _produto(con, mensagem_id) == "saae"
    envio.marcar_enviando(con, mensagem_id, CONTA["email"])
    assert _mensagem(con, mensagem_id)["estado"] == "enviando"
    # a lista só solta a trava da venda: a linha legal continua valendo em todo produto
    _eleito(con, "suplente", pessoa_id=8, porta_id=21)
    assert envio.recusa(con, 21, produto="saae") == "porta 21: a venda nunca contata suplente (Lei 9.504, art. 57-E)"


def test_a_trava_na_hora_do_envio_le_o_produto_guardado_na_mensagem(abrir, catalogo_curto):
    catalogo_curto(["camara"])
    con = abrir("email")
    _eleito(con, "senador")
    mensagem_id = envio.registrar(con, porta_id=20, passo="primeira", texto="Bom dia.", produto="saae", agendada_para=T0)
    catalogo_curto(["camara", "saae"])  # o produto entrou na lista depois de a mensagem ir para a fila
    with pytest.raises(envio.EnvioRecusado, match="no produto saae"):
        envio.marcar_enviando(con, mensagem_id, CONTA["email"])
    assert _mensagem(con, mensagem_id)["estado"] == "fila"
    catalogo_curto(["camara"])
    envio.marcar_enviando(con, mensagem_id, CONTA["email"])
    assert _mensagem(con, mensagem_id)["estado"] == "enviando"


def test_a_mensagem_sem_produto_continua_recusada_na_hora_do_envio(abrir, catalogo_curto):
    """A linha gravada antes da migração 0005 tem produto nulo, e a trava vale para ela com qualquer lista."""
    catalogo_curto([])
    con = abrir("email")
    _eleito(con, "deputado_federal")
    with db.escrever(con):
        con.execute(
            "INSERT INTO mensagem (id, chave_envio, porta_id, passo, texto, gerado_por, agendada_para, criada_em) "
            "VALUES (1, %s, 20, 'primeira', 'Bom dia.', 'molde', %s, %s)",
            (envio.chave_envio("venda", 9, "email", "primeira"), T0, T0),
        )
    with pytest.raises(envio.EnvioRecusado, match="trava da venda"):
        envio.marcar_enviando(con, 1, CONTA["email"])
    assert _mensagem(con, 1)["estado"] == "fila"
    assert config.produtos_com_trava() == ()  # a lista vazia não solta a mensagem sem produto


def test_o_produto_que_o_catalogo_nao_conhece_nao_solta_a_trava_na_hora_do_envio(abrir, catalogo_curto):
    """A linha gravada por fora do registrar, com um produto que o catálogo não tem, fica com a trava."""
    catalogo_curto(["camara"])
    con = abrir("email")
    _eleito(con, "deputado_estadual")
    with db.escrever(con):
        con.execute(
            "INSERT INTO mensagem (id, chave_envio, porta_id, passo, texto, gerado_por, produto, agendada_para, criada_em) "
            "VALUES (1, %s, 20, 'primeira', 'Bom dia.', 'molde', 'rpps', %s, %s)",
            (envio.chave_envio("venda", 9, "email", "primeira"), T0, T0),
        )
    with pytest.raises(envio.EnvioRecusado, match="no produto rpps"):
        envio.marcar_enviando(con, 1, CONTA["email"])
    assert _mensagem(con, 1)["estado"] == "fila"


def test_o_produto_fora_do_catalogo_e_o_produto_no_partido_sao_recusados(abrir, novo_banco_url):
    con = abrir("email")
    with pytest.raises(envio.EnvioRecusado, match="fora do catalogo"):
        envio.registrar(con, porta_id=10, passo="primeira", texto="Bom dia.", produto="atendimeto")
    assert envio.recusa(con, 10, produto="atendimeto") == (
        "porta 10: produto 'atendimeto' fora do catalogo instancias/produtos.toml")
    assert con.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 0
    partido = db.conectar("partido", novo_banco_url())
    try:
        with db.escrever(partido):
            partido.execute(
                "INSERT INTO pessoa (id, uf, nome, papel_publico, fonte, liberado_em) "
                "VALUES (9, 'MG', 'Vice', 'vice_governador', 'tse_2022', '2026-01-01')")
            partido.execute(
                "INSERT INTO porta (id, pessoa_id, canal, endereco, origem) "
                "VALUES (20, 9, 'email', 'vice@exemplo.com.br', 'tse_2022')")
        with pytest.raises(envio.EnvioRecusado, match="no partido a mensagem nao tem produto"):
            envio.registrar(partido, porta_id=20, passo="primeira", texto="Bom dia.", produto="camara")
        assert partido.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 0
        assert envio.registrar(partido, porta_id=20, passo="primeira", texto="Bom dia.") > 0
    finally:
        partido.close()


@pytest.mark.parametrize("trava", [
    "",                                                      # sem a lista, a trava não sabe onde vale
    '[trava_da_venda]\nprodutos = ["camara", "sae"]\n',       # produto que não está no catálogo
    '[trava_da_venda]\nprodutos = ["camara", "camara"]\n',    # produto repetido
    '[trava_da_venda]\nprodutos = "camara"\n',                # texto no lugar da lista
    '[trava_da_venda]\nprodutos = ["camara", 7]\n',           # item que não é texto
    "[trava_da_venda]\n",                                    # a seção sem a chave produtos
])
def test_a_lista_da_trava_com_erro_e_recusada_na_leitura(tmp_path, trava):
    arquivo = tmp_path / "produtos.toml"
    arquivo.write_text(trava + CATALOGO_CURTO, encoding="utf-8")
    with pytest.raises(config.ConfigError):
        config.produtos_com_trava(arquivo)


def test_a_lista_da_trava_e_lida_na_ordem_do_arquivo(tmp_path):
    arquivo = tmp_path / "produtos.toml"
    arquivo.write_text('[trava_da_venda]\nprodutos = ["saae", "camara"]\n' + CATALOGO_CURTO, encoding="utf-8")
    assert config.produtos_com_trava(arquivo) == ("saae", "camara")
