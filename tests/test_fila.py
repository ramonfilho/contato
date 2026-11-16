"""A fila de envio com nova tentativa (engenharia 3.4, roadmap 3.8 e 4.2, escopo de 13/11/2026 e decisões de 16/11/2026).

O aceite do cronograma: este arquivo prova a espera crescente, o limite, a porta falhou, o erro de conta e o aviso de
mensagem travada. Cada teste de falha roda nos dois canais, o WhatsApp primeiro e o e-mail depois. Nenhuma mensagem
sai: o remetente é o próprio teste, e o aviso é uma lista em memória no lugar do e-mail."""
import datetime as dt
import json
from pathlib import Path

import pytest

from contato import config, db, envio, nao_contatar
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


# 4. O erro de conta: detecção e aviso, com a pausa em aberto (decisão 5)


@pytest.mark.parametrize("canal", CANAIS)
def test_erro_de_conta_volta_para_a_fila_avisa_uma_vez_e_nao_pausa(abrir, canal, monkeypatch):
    con = abrir(canal)
    chamadas = []
    monkeypatch.setattr(envio, "pausar_canal", lambda con_, **kw: chamadas.append(kw))
    avisos = []
    m = _enviando(con)
    falha = envio.marcar_falha(con, m, envio.classe_da_falha(canal, "pede_codigo"), "a plataforma pediu codigo",
                               politica=POLITICA, agora=T0, avisar=avisos.append)
    linha = _mensagem(con, m)
    assert (falha.estado, falha.tentativas) == ("fila", 0)
    assert (linha["estado"], linha["tentativas"], linha["classe_erro"]) == ("fila", 0, None)
    assert linha["erro"] == "conta: a plataforma pediu codigo"
    assert [a.tipo for a in avisos] == ["conta_travada"]
    assert chamadas == [{"canal": canal, "conta_id": CONTA[canal], "sinal": "a plataforma pediu codigo", "agora": T0}]
    # sem comportamento escolhido: a conta continua ativa e nenhum bloqueio é gravado
    assert con.execute("SELECT estado FROM conta_envio WHERE id = %s", (CONTA[canal],)).fetchone()[0] == "ativa"
    assert con.execute("SELECT COUNT(*) FROM bloqueio").fetchone()[0] == 0
    assert _ids(envio.paradas_por_conta(con)) == [m]
    # a mesma conta travada de novo, na rodada seguinte, não manda outro aviso
    envio.marcar_enviando(con, m, CONTA[canal])
    envio.marcar_falha(con, m, "conta", "a plataforma pediu codigo", politica=POLITICA, agora=_mais(T0, 1),
                       avisar=avisos.append)
    assert len(avisos) == 1 and _mensagem(con, m)["tentativas"] == 0
    # decisão 6a: a primeira de WhatsApp parada pela conta abre a porta seguinte (o e-mail) na hora
    esperado = ("abre", 11) if canal == "whatsapp" else ("esperando", 10)
    assert falha.abre_porta_seguinte is (canal == "whatsapp")
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == esperado


def test_a_pausa_nao_tem_comportamento():
    assert envio.pausar_canal(None, canal="whatsapp", conta_id=2, sinal="bloqueio", agora=T0) is None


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


# 5. O resultado incerto, o pedido de sair, os dois remetentes e as recusas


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
        envio.classe_da_falha("whatsapp", "131049")  # fica para a decisão sobre o 131049 (escopo, parte 10)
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


def test_retomar_a_travada_da_uma_tentativa_e_trava_de_novo(abrir):
    con = abrir("whatsapp")
    m = _enviando(con)
    with db.escrever(con):
        con.execute("UPDATE mensagem SET tentativas = 3 WHERE id = %s", (m,))
    envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=T0)
    nao_travada = _enviando(con, porta_id=11)
    with pytest.raises(envio.EnvioRecusado):
        envio.retomar_travada(con, nao_travada)
    envio.retomar_travada(con, m, agora=_mais(T0, 180))
    assert _ids(envio.prontas(con, "whatsapp", agora=_mais(T0, 180))) == [m]
    envio.marcar_enviando(con, m, 2)
    avisos = []
    falha = envio.marcar_falha(con, m, "passageiro", "rede", politica=POLITICA, agora=_mais(T0, 181), avisar=avisos.append)
    assert falha.travou and len(avisos) == 1


def test_o_comando_lista_as_travadas_e_as_paradas_por_conta(novo_banco_url, capsys):
    url = novo_banco_url()
    con = db.conectar("venda", url)
    con.close()
    assert envio.main(["travadas", "--instancia", "venda", "--banco", url]) == 0
    assert json.loads(capsys.readouterr().out) == {"travadas": [], "paradas_por_conta": []}


# 6. A trava da venda (16/11/2026)


@pytest.mark.parametrize("papel", envio.PAPEIS_FORA_DA_VENDA)
def test_a_venda_recusa_governador_senador_e_deputados(abrir, papel):
    con = abrir("email")
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, uf, nome, papel_publico, fonte) VALUES (9, 'MG', 'Exemplo', %s, 'tse_2022')", (papel,))
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (20, 9, 'email', 'exemplo@exemplo.com.br', 'tse_2022')")
    assert envio.recusa(con, 20) == f"porta 20: a venda nao contata {papel} (trava da venda de 16/11/2026)"
    with pytest.raises(envio.EnvioRecusado):
        envio.registrar(con, porta_id=20, passo="primeira", texto="Bom dia.")
